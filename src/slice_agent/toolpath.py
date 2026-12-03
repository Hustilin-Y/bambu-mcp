"""Toolpaths of a sliced file, in a compact form the Mini App draws (CWTP, version 2).

Each `Metadata/plate_<n>.gcode` is read line by line. Every extruding move in X or Y becomes a segment of
its layer and feature (output.FEATURES). Travels, retracts and retracting wipes are left out, and arcs
are cut into chords. Moves before the first layer marker (start gcode, the purge line) are left out too.

The file, little-endian:
- header: b"CWTP", u16 version (2), u16 flags (bit 0: thinned), u16 plate count;
- per plate: u16 plate index, u32 layer count, then per layer f32 z, u32 layer number (1-based, in the
  G-code: thinning leaves gaps, the top layer always stays so the last number is the plate's height in
  layers) and 8 x u32 segment counts, one per feature in FEATURES order;
- then every segment, plate by plate, layer by layer, feature by feature: 4 x u16 (x0, y0, x1, y1) in
  0.01 mm, clamped to 0..655.35 mm.

A file over `max_bytes` is thinned in steps until it fits: collinear neighbours merge and short segments
go, then sparse infill stays on every other layer only, then every other layer goes, again and again. The first and the top layer of a plate always stay.
"""

from __future__ import annotations

import logging
import math
import os
import re
import struct
import time
import zipfile
import zlib
from array import array
from pathlib import Path

from slice_agent.output import _ROLE_RE, _ROLES, FEATURES, MAX_GCODE_BYTES, MAX_GCODE_LINE, _number

log = logging.getLogger(__name__)

MAGIC = b"CWTP"
VERSION = 2
FLAG_THINNED = 1
MAX_BYTES = 4 * 1024 * 1024
MAX_SEGMENTS = 8_000_000  # about 64 MB of coordinates in memory: above it the file is not written
ARC_STEP = math.radians(10)  # an arc is cut into chords of at most 10 degrees
MERGE_TOLERANCE = 0.05  # mm off the line: neighbours closer than this merge into one segment
MIN_LENGTH = 0.4  # mm: shorter segments go when thinning
UNIT = 100  # 0.01 mm
LIMIT = 65535
SPARSE = FEATURES.index("sparse_infill")
_PLATE_RE = re.compile(r"Metadata/plate_(\d+)\.gcode")
_LAYER_MARKERS = (b"CHANGE_LAYER", b"LAYER_CHANGE")
_Z_RE = re.compile(rb"\s*(?:Z_HEIGHT|Z)\s*:\s*([-+0-9.eE]+)\s*$")
_HEADER = struct.Struct("<4sHHH")
_PLATE = struct.Struct("<HI")
_LAYER = struct.Struct("<fI8I")


class _TooMany(Exception):
    pass


class _Late(Exception):
    pass


class _Layer:
    __slots__ = ("z", "segs")

    def __init__(self, z: float):
        self.z = z
        self.segs = [array("H") for _ in FEATURES]


def _q(v: float) -> int:
    return min(LIMIT, max(0, round(v * UNIT)))


class _Reader:
    """Streams one plate's gcode into layers of quantised segments."""

    def __init__(self, budget: list[int], until: float | None = None):
        self.until = until  # time.monotonic() past which the build gives up
        self.layers: list[_Layer] = []
        self.budget = budget  # [segments left], shared across plates
        self.x = self.y = self.z = 0.0
        self.e = 0.0
        self.rel_e = False  # M83: E relative, M82: absolute
        self.rel_xy = False  # G91: every axis relative, E too, whatever M82/M83 said; G90 gives E back to them
        self.role = FEATURES.index("other")
        self.pending_layer = False

    def add(self, x0: float, y0: float, x1: float, y1: float) -> None:
        if not self.layers:
            return
        a, b, c, d = _q(x0), _q(y0), _q(x1), _q(y1)
        if a == c and b == d:
            return
        self.budget[0] -= 1
        if self.budget[0] < 0:
            raise _TooMany
        self.layers[-1].segs[self.role].extend((a, b, c, d))

    def comment(self, text: bytes) -> None:
        stripped = text.strip()
        if stripped in _LAYER_MARKERS:
            self.layers.append(_Layer(self.z))
            self.pending_layer = True
            return
        match = _ROLE_RE.match(text)
        if match:
            self.role = FEATURES.index(_ROLES.get(match.group(1).lower(), "other"))
            return
        match = _Z_RE.match(text)
        if match and self.pending_layer and self.layers:
            z = _number(match.group(1))
            if z is not None:
                self.layers[-1].z = z
                self.pending_layer = False

    def move(self, cmd: bytes, words: list[bytes]) -> None:
        vals: dict[bytes, float] = {}
        for word in words[1:]:
            n = _number(word[1:])
            if n is not None:
                vals[word[:1].upper()] = n
        x, y = self.x, self.y
        if b"X" in vals:
            x = x + vals[b"X"] if self.rel_xy else vals[b"X"]
        if b"Y" in vals:
            y = y + vals[b"Y"] if self.rel_xy else vals[b"Y"]
        if b"Z" in vals:
            self.z = self.z + vals[b"Z"] if self.rel_xy else vals[b"Z"]
            if self.pending_layer and self.layers:
                self.layers[-1].z = self.z  # no z comment: the first Z move after the marker, not a z hop
                self.pending_layer = False
        delta = 0.0
        if b"E" in vals:
            delta = vals[b"E"] if self.rel_e or self.rel_xy else vals[b"E"] - self.e
            self.e += delta
        moved = b"X" in vals or b"Y" in vals
        if moved and delta > 0:
            if cmd in (b"G2", b"G3") and (b"I" in vals or b"J" in vals):
                self.arc(cmd == b"G2", x, y, vals.get(b"I", 0.0), vals.get(b"J", 0.0))
            else:
                self.add(self.x, self.y, x, y)
        self.x, self.y = x, y

    def arc(self, clockwise: bool, x: float, y: float, i: float, j: float) -> None:
        cx, cy = self.x + i, self.y + j
        r = math.hypot(i, j)
        a0 = math.atan2(self.y - cy, self.x - cx)
        a1 = math.atan2(y - cy, x - cx)
        sweep = a1 - a0
        if clockwise:
            sweep = sweep if sweep < 0 else sweep - 2 * math.pi
        else:
            sweep = sweep if sweep > 0 else sweep + 2 * math.pi
        if r == 0 or not math.isfinite(sweep):
            self.add(self.x, self.y, x, y)
            return
        steps = max(1, math.ceil(abs(sweep) / ARC_STEP))
        px, py = self.x, self.y
        for k in range(1, steps):
            a = a0 + sweep * k / steps
            nx, ny = cx + r * math.cos(a), cy + r * math.sin(a)
            self.add(px, py, nx, ny)
            px, py = nx, ny
        self.add(px, py, x, y)

    def read(self, f) -> bool:
        """False when the plate is over MAX_GCODE_BYTES."""
        total, skipping, count = 0, False, 0
        while True:
            if self.until is not None and count % 4096 == 0 and time.monotonic() >= self.until:
                raise _Late
            count += 1
            line = f.readline(MAX_GCODE_LINE + 1)
            if not line:
                return True
            total += len(line)
            if total > MAX_GCODE_BYTES:
                return False
            complete = line.endswith(b"\n")
            if skipping or (len(line) > MAX_GCODE_LINE and not complete):
                skipping = not complete
                continue
            code, _, comment = line.partition(b";")
            words = code.split()
            if not words:
                if comment:
                    self.comment(comment)
                continue
            cmd = words[0].upper()
            if cmd in (b"G0", b"G1", b"G2", b"G3"):
                self.move(cmd, words)
            elif cmd == b"M82":
                self.rel_e = False
            elif cmd == b"M83":
                self.rel_e = True
            elif cmd == b"G90":
                self.rel_xy = False
            elif cmd == b"G91":
                self.rel_xy = True
            elif cmd == b"G92":
                if len(words) == 1:
                    self.e = 0.0
                for word in words[1:]:
                    if word[:1].upper() == b"E":
                        n = _number(word[1:])
                        if n is not None:
                            self.e = n


def _off_line(ax: int, ay: int, bx: int, by: int, px: int, py: int) -> float:
    """Distance of p from the line a-b, in 0.01 mm."""
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length == 0:
        return math.hypot(px - ax, py - ay)
    return abs(dx * (ay - py) - dy * (ax - px)) / length


def _merge(segs: array) -> array:
    """Join chained collinear neighbours, then drop what is still shorter than MIN_LENGTH."""
    out = array("H")
    tol, short = MERGE_TOLERANCE * UNIT, MIN_LENGTH * UNIT
    for k in range(0, len(segs), 4):
        a, b, c, d = segs[k : k + 4]
        if out and out[-2] == a and out[-1] == b:
            sa, sb = out[-4], out[-3]
            # the joint must lie on the joined line, and the new end must not turn back
            if _off_line(sa, sb, c, d, a, b) <= tol and (c - sa) * (a - sa) + (d - sb) * (b - sb) >= 0:
                out[-2], out[-1] = c, d
                continue
        out.extend((a, b, c, d))
    kept = array("H")
    for k in range(0, len(out), 4):
        a, b, c, d = out[k : k + 4]
        if math.hypot(c - a, d - b) >= short:
            kept.extend((a, b, c, d))
    return kept


def _pick(plates: list[tuple[int, list[_Layer]]], layer_stride: int, infill_stride: int):
    """The layers and segments kept at one thinning level, as (index, [(number, z, [array per feature])])."""
    out = []
    for index, layers in plates:
        chosen = list(range(0, len(layers), layer_stride))
        if chosen and chosen[-1] != len(layers) - 1:
            chosen.append(len(layers) - 1)  # the top layer always stays
        kept = []
        for n, i in enumerate(chosen):
            segs = list(layers[i].segs)
            if n % infill_stride:
                segs[SPARSE] = array("H")
            kept.append((i + 1, layers[i].z, segs))
        out.append((index, kept))
    return out


def _size(picked) -> int:
    size = _HEADER.size
    for _, layers in picked:
        size += _PLATE.size + _LAYER.size * len(layers)
        size += sum(len(s) * 2 for _, _, segs in layers for s in segs)
    return size


def _write(dest: Path, picked, thinned: bool) -> None:
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(_HEADER.pack(MAGIC, VERSION, FLAG_THINNED if thinned else 0, len(picked)))
            for index, layers in picked:
                f.write(_PLATE.pack(index, len(layers)))
                for number, z, segs in layers:
                    f.write(_LAYER.pack(z, number, *(len(s) // 4 for s in segs)))
            for _, layers in picked:
                for _, _, segs in layers:
                    for s in segs:
                        if s:
                            f.write(s.tobytes() if _LITTLE else _le(s))
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


_LITTLE = array("H", [1]).tobytes() == b"\x01\x00"


def _le(s: array) -> bytes:
    swapped = array("H", s)
    swapped.byteswap()
    return swapped.tobytes()


def _read_plates(sliced: Path, until: float | None = None,
                 max_segments: int | None = None) -> list[tuple[int, list[_Layer]]] | None:
    try:
        z = zipfile.ZipFile(sliced)
    except (zipfile.BadZipFile, OSError):
        return None
    budget = [MAX_SEGMENTS if max_segments is None else max_segments]
    plates = []
    with z:
        found = sorted(int(m.group(1)) for n in z.namelist() if (m := _PLATE_RE.fullmatch(n)))
        for index in found:
            info = z.getinfo(f"Metadata/plate_{index}.gcode")
            if info.file_size > MAX_GCODE_BYTES or index > LIMIT:
                log.warning("toolpaths: plate %s skipped, gcode over the cap", index)
                continue
            reader = _Reader(budget, until)
            try:
                with z.open(info) as f:
                    ok = reader.read(f)
            except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, zlib.error) as e:
                log.warning("toolpaths: plate %s unreadable: %s", index, type(e).__name__)
                continue
            if ok:
                plates.append((index, reader.layers))
            else:
                log.warning("toolpaths: plate %s skipped, gcode over the cap", index)
    return plates


def build_toolpaths(sliced: Path, dest: Path, max_bytes: int = MAX_BYTES, deadline_s: float | None = None,
                    max_segments: int | None = None) -> dict | None:
    """Write the CWTP file of `sliced` to `dest`. Returns {"plates", "layers", "segments", "simplified"},
    or None when there is nothing to draw (no plate gcode, not a zip, more than `max_segments` segments read
    (default `MAX_SEGMENTS`), past `deadline_s` seconds of reading). The service passes a lower `max_segments` for a print
    started elsewhere: it builds in its own process, under a tighter memory limit than the slice agent."""
    until = None if deadline_s is None else time.monotonic() + deadline_s
    try:
        plates = _read_plates(sliced, until, max_segments)
    except _TooMany:
        log.warning("toolpaths: over %s segments, not written", MAX_SEGMENTS if max_segments is None else max_segments)
        return None
    except _Late:
        log.warning("toolpaths: not done in %s s, not written", deadline_s)
        return None
    if not plates or not any(len(s) for _, layers in plates for layer in layers for s in layer.segs):
        return None
    picked = _pick(plates, 1, 1)
    thinned = False
    if _size(picked) > max_bytes:
        thinned = True
        for _, layers in plates:
            for layer in layers:
                layer.segs = [_merge(s) for s in layer.segs]
        layer_stride, infill_stride = 1, 1
        tallest = max(len(layers) for _, layers in plates)
        picked = _pick(plates, layer_stride, infill_stride)
        while _size(picked) > max_bytes:
            if infill_stride == 1:
                infill_stride = 2
            elif layer_stride >= tallest - 1:  # every plate is down to its first and top layer
                log.warning("toolpaths: cannot fit %s bytes, not written", max_bytes)
                return None
            else:
                layer_stride *= 2
            picked = _pick(plates, layer_stride, infill_stride)
    _write(dest, picked, thinned)
    return {
        "plates": len(picked),
        "layers": sum(len(layers) for _, layers in picked),
        "segments": sum(len(s) // 4 for _, layers in picked for _, _, segs in layers for s in segs),
        "simplified": thinned,
    }
