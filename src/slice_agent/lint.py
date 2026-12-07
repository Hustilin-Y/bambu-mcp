"""G-code linter v1: outer wall slowdowns and over-limit flow of one plate in a sliced file.

Slowdowns: the first layer (initial_layer_speed) and the first `slow_down_layers` layers are left out of
the plate median and of the slowed count. Flow: measured over a running window of at least 1 mm of
extruding path of one role (a role change, travel, retract or layer change starts a new window), because a
single short move is rounding noise in X/Y/E. `over_flow_moves` counts those windows over 1.05 x the limit
and `max_flow_mm3_s` is the highest window.

Cooling: a layer's time is the sum of length / F over its moves, travel included (F modal). A layer is
slowed for cooling when its outer wall runs under SLOW_BELOW x the speed the settings ask for
(`outer_wall_speed`, capped by the flow limit over the outer wall's line width x layer height) and either it
takes at least COOLING_TIME_SHARE x the filament's `slow_down_layer_time`, or its outer wall is at the
filament's `slow_down_min_speed` floor (within MIN_SPEED_SHARE): there Studio stops slowing and does not
dwell, so the layer stays shorter than the target time. The first layers left out of the slowdowns are
left out here too. `layer_time_s` is the median layer time. Settings missing: no cooling layers.

`lint_plate` streams `Metadata/plate_<n>.gcode` once, with the same bounds as the feature scan in
slice_agent.output (MAX_GCODE_BYTES, MAX_GCODE_LINE, over-long lines skipped) and layers found as in
slice_agent.toolpath (layer markers, Z from `; Z_HEIGHT:` or the first Z move after the marker).
Memory stays small: per layer a count of the F values of its outer wall moves, folded to one speed when
the layer ends. A file over the cap, a missing member or a bad zip gives None, never an error.
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from slice_agent.output import (
    _MOVES,
    _ROLE_RE,
    MAX_GCODE_BYTES,
    MAX_GCODE_LINE,
    MAX_XML_BYTES,
    PROJECT_SETTINGS,
    SLICE_INFO,
    OutputError,
    _number,
    _positive,
    _read,
)
from slice_agent.toolpath import _LAYER_MARKERS, _Z_RE

SLOW_BELOW = 0.9  # a layer is slowed when its outer wall speed is under this share of the plate median
FLOW_OVER = 1.05  # a move is over when its flow is above this multiple of the limit
MAX_RANGES = 10
FLOW_WINDOW_MM = 1.0  # flow is measured over this much path of one role: single moves are rounding noise
MAX_DISTINCT_F = 1000  # per layer: further new F values are not counted (a median of the rest is close enough)
MAX_LAYER_TIME_S = 1e6  # a longer median layer time is junk G-code: reported as unknown (the server's cap too)
COOLING_TIME_SHARE = 0.95  # a cooling-slowed layer is stretched to slow_down_layer_time: allow rounding
MIN_SPEED_SHARE = 1.05  # a wall at most this multiple of slow_down_min_speed sits on the cooling floor
_OUTER_WALL = b"outer wall"  # not "overhang wall": the slicer slows those on purpose


def _median(values: list[float]) -> float:
    values = sorted(values)
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def _median_f(counts: dict[float, int]) -> float:
    """Median of a multiset given as {value: count}."""
    items = sorted(counts.items())
    total = sum(counts.values())
    low, high = (total - 1) // 2, total // 2  # 0-based positions of the middle one or two
    seen, found = 0, []
    for value, n in items:
        for pos in (low, high):
            if seen <= pos < seen + n:
                found.append(value)
        seen += n
    return sum(found) / 2


def _arc_length(x0: float, y0: float, x1: float, y1: float, i: float, j: float, clockwise: bool) -> float:
    cx, cy = x0 + i, y0 + j
    r = math.hypot(i, j)
    sweep = math.atan2(y1 - cy, x1 - cx) - math.atan2(y0 - cy, x0 - cx)
    if clockwise:
        sweep = sweep if sweep < 0 else sweep - 2 * math.pi
    else:
        sweep = sweep if sweep > 0 else sweep + 2 * math.pi
    length = r * abs(sweep)
    return length if r > 0 and math.isfinite(length) else math.hypot(x1 - x0, y1 - y0)


class _Linter:
    def __init__(self, area: float | None, limit: float | None):
        self.area, self.limit = area, limit  # filament cross-section mm², volumetric limit mm³/s
        self.x = self.y = self.z = self.e = self.f = 0.0
        self.has_f = False
        self.rel_e = self.rel_xy = False
        self.outer = False
        self.pending_z = False
        self.in_layer = False
        self.counts: dict[float, int] = {}
        self.layer_z = 0.0
        self.layer_z_list: list[float] = []
        self.layer_speeds: list[float | None] = []
        self.layer_time = 0.0
        self.layer_times: list[float] = []
        self.over = 0
        self.max_flow: float | None = None
        self.role = b""
        self.w_len = self.w_vol = self.w_time = 0.0  # the running flow window

    def end_layer(self) -> None:
        if self.in_layer:
            self.layer_speeds.append(_median_f(self.counts) / 60 if self.counts else None)
            self.layer_times.append(self.layer_time)
        self.counts = {}
        self.layer_time = 0.0

    def comment(self, text: bytes) -> None:
        stripped = text.strip()
        if stripped in _LAYER_MARKERS:
            self.end_layer()
            self.w_len = self.w_vol = self.w_time = 0.0
            self.in_layer = self.pending_z = True
            self.layer_z_list.append(self.z)
            return
        match = _ROLE_RE.match(text)
        if match:
            self.role = match.group(1).lower()
            self.outer = self.role == _OUTER_WALL
            self.w_len = self.w_vol = self.w_time = 0.0
            return
        match = _Z_RE.match(text)
        if match and self.pending_z:
            z = _number(match.group(1))
            if z is not None:
                self.layer_z_list[-1] = self.z = z
                self.pending_z = False

    def move(self, cmd: bytes, words: list[bytes]) -> None:
        vals: dict[bytes, float] = {}
        for word in words[1:]:
            n = _number(word[1:])
            if n is not None:
                vals[word[:1].upper()] = n
        if b"F" in vals and vals[b"F"] > 0:
            self.f, self.has_f = vals[b"F"], True
        x, y, pz = self.x, self.y, self.z
        if b"X" in vals:
            x = x + vals[b"X"] if self.rel_xy else vals[b"X"]
        if b"Y" in vals:
            y = y + vals[b"Y"] if self.rel_xy else vals[b"Y"]
        if b"Z" in vals:
            self.z = self.z + vals[b"Z"] if self.rel_xy else vals[b"Z"]
            if self.pending_z:
                self.layer_z_list[-1] = self.z  # no Z_HEIGHT comment: the first Z move after the marker
                self.pending_z = False
        delta = 0.0
        if b"E" in vals:
            delta = vals[b"E"] if self.rel_e or self.rel_xy else vals[b"E"] - self.e
            self.e += delta
        px, py = self.x, self.y
        self.x, self.y = x, y
        if cmd in (b"G2", b"G3") and (b"I" in vals or b"J" in vals):
            length = _arc_length(px, py, x, y, vals.get(b"I", 0.0), vals.get(b"J", 0.0), cmd == b"G2")
        else:
            length = math.hypot(x - px, y - py)
        if self.in_layer and self.has_f:
            path = math.hypot(length, self.z - pz)
            if math.isfinite(path):
                self.layer_time += path / (self.f / 60)
        if not (self.in_layer and self.has_f and delta > 0 and (b"X" in vals or b"Y" in vals)):
            self.w_len = self.w_vol = self.w_time = 0.0  # a travel, a retract or an unretract ends the window
            return
        if length <= 1e-9:
            return
        if self.outer:
            if len(self.counts) < MAX_DISTINCT_F or self.f in self.counts:
                self.counts[self.f] = self.counts.get(self.f, 0) + 1
        if self.area is not None and self.limit is not None:
            self.w_len += length
            self.w_vol += delta * self.area
            self.w_time += length / (self.f / 60)
            if self.w_len >= FLOW_WINDOW_MM:
                flow = self.w_vol / self.w_time
                self.w_len = self.w_vol = self.w_time = 0.0
                if math.isfinite(flow):
                    self.max_flow = flow if self.max_flow is None else max(self.max_flow, flow)
                    if flow > FLOW_OVER * self.limit:
                        self.over += 1

    def line(self, line: bytes) -> None:
        code, _, comment = line.partition(b";")
        words = code.split()
        if not words:
            if comment:
                self.comment(comment)
            return
        cmd = words[0].upper()
        if cmd in _MOVES:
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

    def read(self, f) -> bool:
        """False when the plate is over MAX_GCODE_BYTES."""
        total, skipping = 0, False
        while True:
            line = f.readline(MAX_GCODE_LINE + 1)
            if not line:
                self.end_layer()
                return True
            total += len(line)
            if total > MAX_GCODE_BYTES:
                return False
            complete = line.endswith(b"\n")
            if skipping or (len(line) > MAX_GCODE_LINE and not complete):
                skipping = not complete
                continue
            self.line(line)


def _filament_index(z: zipfile.ZipFile, plate: int) -> int:
    """0-based index of the plate's first filament (its id in slice_info.config), 0 when unknown."""
    try:
        raw = _read(z, SLICE_INFO, MAX_XML_BYTES)
        root = ET.fromstring(raw) if raw else None
    except (OutputError, ET.ParseError):
        return 0
    if root is None:
        return 0
    for el in root.iter("plate"):
        meta = {m.get("key"): m.get("value") for m in el.findall("metadata")}
        if meta.get("index") == str(plate):
            first = el.find("filament")
            try:
                return max(0, int(first.get("id")) - 1) if first is not None else 0
            except (TypeError, ValueError):
                return 0
    return 0


def _setting(settings: dict, key: str, index: int, upper: float) -> float | None:
    value = settings.get(key)
    if isinstance(value, list):
        value = value[index] if index < len(value) else value[0] if value else None
    return _positive(value, upper)


@dataclass(frozen=True)
class _Inputs:
    area: float | None = None  # filament cross-section, mm2
    limit: float | None = None  # volumetric limit, mm3/s
    skip: int = 1  # layers printed slower on purpose
    cool_time: float | None = None  # the filament's slow_down_layer_time, s
    wall_speed: float | None = None  # the outer wall speed the settings ask for, mm/s (capped by the flow limit)
    min_speed: float | None = None  # the filament's slow_down_min_speed, mm/s


def _flow_inputs(z: zipfile.ZipFile, plate: int) -> _Inputs:
    """What the plate's settings say. `area` and `limit` are None when the settings lack them, `cool_time`
    and `wall_speed` too (then no layer counts as slowed for cooling). `skip` is at least 1 (the first
    layer runs at initial_layer_speed) and `slow_down_layers` when the settings give more."""
    try:
        raw = _read(z, PROJECT_SETTINGS, MAX_XML_BYTES)
        settings = json.loads(raw) if raw else None
    except (OutputError, ValueError, RecursionError):
        return _Inputs()
    if not isinstance(settings, dict):
        return _Inputs()
    index = _filament_index(z, plate)
    diameter = _setting(settings, "filament_diameter", index, 5.0)
    limit = _setting(settings, "filament_max_volumetric_speed", index, 1000.0)
    area = math.pi * (diameter / 2) ** 2 if diameter is not None else None
    ramp = _setting(settings, "slow_down_layers", 0, 1000.0)
    wall = _setting(settings, "outer_wall_speed", 0, 10000.0)
    width = _setting(settings, "outer_wall_line_width", 0, 10.0)
    height = _setting(settings, "layer_height", 0, 10.0)
    wall_speed = None
    if wall is not None and width is not None and height is not None and limit is not None:
        wall_speed = min(wall, limit / (width * height))
    return _Inputs(area, limit, max(1, int(ramp)) if ramp is not None else 1,
                   _setting(settings, "slow_down_layer_time", index, 1000.0), wall_speed,
                   _setting(settings, "slow_down_min_speed", index, 10000.0))


def _cooling(speeds: list[float | None], times: list[float], inputs: _Inputs) -> tuple[int, float | None]:
    """Layers slowed for cooling and the median layer time, the first `skip` layers left out."""
    speeds, times = speeds[inputs.skip:], times[inputs.skip:]
    median = _median(times) if times else None
    if inputs.wall_speed is None:
        return 0, median
    slow = SLOW_BELOW * inputs.wall_speed
    # Either branch is off without its setting: no target time, or no speed floor.
    floor = COOLING_TIME_SHARE * inputs.cool_time if inputs.cool_time is not None else math.inf
    at_min = MIN_SPEED_SHARE * inputs.min_speed if inputs.min_speed is not None else -math.inf
    count = sum(1 for s, t in zip(speeds, times, strict=True)
                if s is not None and s < slow and (t >= floor or s <= at_min))
    return count, median


def _slowed(speeds: list[float | None], zs: list[float],
            skip: int = 1) -> tuple[float | None, int, list[list[float]]]:
    """Plate median, slowed layer count and Z ranges. The first `skip` layers are left out of both."""
    speeds, zs = speeds[skip:], zs[skip:]
    known = [s for s in speeds if s is not None]
    if not known:
        return None, 0, []
    median = _median(known)
    threshold = SLOW_BELOW * median
    count, ranges, start = 0, [], None
    for i, speed in enumerate([*speeds, None]):  # the sentinel closes a run at the top layer
        slow = speed is not None and speed < threshold
        if slow:
            count += 1
            if start is None:
                start = i
        elif start is not None:
            if len(ranges) < MAX_RANGES:
                ranges.append([round(zs[start], 3), round(zs[i - 1], 3)])
            start = None
    return median, count, ranges


def lint_plate(sliced: Path, plate: int) -> dict | None:
    """Lint plate `plate` of the sliced file, None when its G-code cannot be read (not a zip, no such
    member, over MAX_GCODE_BYTES, damaged)."""
    try:
        z = zipfile.ZipFile(sliced)
    except (zipfile.BadZipFile, OSError):
        return None
    try:
        with z:
            try:
                info = z.getinfo(f"Metadata/plate_{int(plate)}.gcode")
            except KeyError:
                return None
            if info.file_size > MAX_GCODE_BYTES:
                return None
            inputs = _flow_inputs(z, plate)
            linter = _Linter(inputs.area, inputs.limit)
            with z.open(info) as f:
                if not linter.read(f):
                    return None
    except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, zlib.error):
        return None
    median, slowed, ranges = _slowed(linter.layer_speeds, linter.layer_z_list, inputs.skip)
    cooling, layer_time = _cooling(linter.layer_speeds, linter.layer_times, inputs)
    return {
        "layers": len(linter.layer_speeds),
        "outer_wall_mm_s": None if median is None else round(median, 2),
        "slowed_layers": slowed,
        "slowed_ranges_mm": ranges,
        "flow_limit_mm3_s": inputs.limit,
        "max_flow_mm3_s": None if linter.max_flow is None else round(linter.max_flow, 2),
        "over_flow_moves": linter.over,
        "cooling_layers": cooling,
        "layer_time_s": round(layer_time, 2) if layer_time is not None and layer_time <= MAX_LAYER_TIME_S else None,
    }
