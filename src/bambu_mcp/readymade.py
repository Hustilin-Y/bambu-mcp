"""Ready 3MF files (MakerWorld, Printables): read, refuse, clean, and turn into a manifest.

A ready file becomes an ordinary job (design 2026-11-30, approach A). From the file we keep the
geometry, which part prints with which filament, and the colour paint; the author's process
settings are dropped (``clean_3mf``), since the job prints with our sets and goals.

The file is data from the internet: the member count, each member's size and the total are
capped before reading, every text member must be UTF-8 without NUL bytes, and any XML member
with a DOCTYPE or ENTITY is refused before parsing.
"""

from __future__ import annotations

import codecs
import functools
import io
import json
import math
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from array import array
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import IO

from bambu_mcp.manifest import FilamentInfo

MAX_MEMBER_BYTES = 64 * 1024 * 1024  # uncompressed, per zip member
MAX_TOTAL_BYTES = 256 * 1024 * 1024  # uncompressed, all members together
MAX_MEMBERS = 2000
_TEXT_SUFFIXES = (".model", ".config", ".xml", ".rels", ".json", ".txt")
MAX_FILAMENTS = 16
NOZZLE_MM = 0.4

# g/cm³ for the pre-slice estimate only; the slice replaces it.
DENSITY: dict[str, float] = {
    "PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PA": 1.14, "PC": 1.20,
}
DEFAULT_DENSITY = 1.24

_CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
_PROD_PATH = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"
_MAIN = "3D/3dmodel.model"
_SETTINGS = "Metadata/model_settings.config"
_PROJECT = "Metadata/project_settings.config"
_LAYER_GCODE = "Metadata/custom_gcode_per_layer.xml"
_COLOR_CHANGE_TYPES = {"0", "2"}  # M600 colour change, tool change (Bambu CustomGCode types)
_PAUSE_TYPE = "1"  # the only per-layer entry a ready file may keep: a pause
_KEEP_META = {"name", "extruder", "matrix"}
_DROP_PROJECT = ("flush_volumes_matrix", "flush_volumes_vector")
_TRIANGLE_ATTRS_DROPPED = re.compile(r'\s(?:paint_supports|paint_seam)="[^"]*"')
_ATTR_OPENING = re.compile(r'\s(?:paint_supports|paint_seam)=\Z')  # what precedes an opening quote
_ATTR_OPENING_LEN = len(" paint_supports=")
_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}")


class ReadyError(Exception):
    """The file cannot become a job. ``text`` is Russian for the owner, ``str()`` English."""

    def __init__(self, message: str, text: str) -> None:
        super().__init__(message)
        self.text = text


@dataclass(frozen=True)
class ReadyPlate:
    index: int
    objects: tuple[dict, ...]  # {"name", "bbox_mm": [x, y, z], "volume_mm3"}
    filaments: tuple[int, ...]


@dataclass(frozen=True)
class ReadyInfo:
    plates: tuple[ReadyPlate, ...]
    filaments: tuple[FilamentInfo, ...]  # used ones only, by index
    declared: int  # filaments in the project settings


# -- paint ------------------------------------------------------------------------------


def paint_filaments(code: str) -> set[int]:
    """Leaf states of one ``paint_color`` attribute (Bambu's TriangleSelector serialisation).

    Hex nibbles are read from the end. A nibble's low 2 bits are the split count (0: a leaf);
    a split node is followed by split + 1 children. A leaf's state is the upper 2 bits; state 3
    continues in the next nibble as ``next + 3``. State 0 is the triangle's own filament.
    """
    try:
        nibbles = [int(c, 16) for c in reversed(code)]
    except ValueError:
        raise ReadyError(f"bad paint code {code[:20]!r}", "в файле испорченная покраска") from None
    pos = 0
    states: set[int] = set()

    def take() -> int:
        nonlocal pos
        if pos >= len(nibbles):
            raise ReadyError("paint code ends early", "в файле испорченная покраска")
        value = nibbles[pos]
        pos += 1
        return value

    pending = 1
    while pending:
        pending -= 1
        nib = take()
        split = nib & 0b11
        if split:
            pending += split + 1
            continue
        state = nib >> 2
        if state == 3:
            state = take() + 3
        states.add(state)
    return states


# -- reading ----------------------------------------------------------------------------

_CHUNK = 64 * 1024  # bytes per read of a zip member
_MARK_TAIL = len(b"<!DOCTYPE") - 1  # held back from the parser until the next chunk is checked
_INDEX = "i"  # array type of vertex indices: a member under 64 MB cannot hold 2**31 vertices
_FAR = 2 ** (8 * array(_INDEX).itemsize - 1) - 1  # stands in for an index the array cannot hold
_VERTEX = _CORE + "vertex"
_TRIANGLE = _CORE + "triangle"
_OBJECT = _CORE + "object"
_MESH = _CORE + "mesh"
_COMPONENT = _CORE + "component"
_ITEM = _CORE + "item"
_PAINT_CACHE_CODE_LEN = 64  # longer paint codes are decoded every time, not cached


def _open(data: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError):
        raise ReadyError("not a zip", "это не 3MF: файл не открывается как архив") from None


def _too_big(name: str) -> ReadyError:
    return ReadyError(f"{name} too big", f"файл слишком большой: {name} больше 64 МБ в распакованном виде")


def _info(z: zipfile.ZipFile, name: str, required: bool = True) -> zipfile.ZipInfo | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        if required:
            raise ReadyError(f"no {name}", f"это не проект Bambu Studio: в файле нет {name}") from None
        return None
    if info.file_size > MAX_MEMBER_BYTES:
        raise _too_big(name)
    return info


def _member(z: zipfile.ZipFile, name: str, required: bool = True) -> bytes | None:
    info = _info(z, name, required)
    if info is None:
        return None
    data = z.read(info)
    if len(data) > MAX_MEMBER_BYTES:
        raise _too_big(name)
    return data


def _not_utf8(name: str) -> ReadyError:
    return ReadyError(f"{name} is not UTF-8", f"{name} не в UTF-8: такие файлы не принимаю")


def _has_doctype(name: str) -> ReadyError:
    return ReadyError(f"{name} has a DOCTYPE", f"в {name} есть DOCTYPE: такие файлы не принимаю")


def _text(data: bytes, name: str) -> str:
    """A text member as UTF-8. Anything else (UTF-16 with or without a BOM, NUL bytes) is refused,
    so the DOCTYPE check below cannot be dodged by an encoding the parser would accept."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise _not_utf8(name)
    return text


def _scan(z: zipfile.ZipFile, name: str, sink: _ModelReader | None = None) -> None:
    """Read a text member in chunks with the checks of ``_text`` and ``_xml`` (UTF-8 without NUL
    bytes, no DOCTYPE or ENTITY); a chunk reaches ``sink`` only after it passed them. The member is
    always read to its end and the errors are raised in the order a whole-member read raises them,
    so the outcome does not depend on where in the member a problem sits."""
    info = _info(z, name)
    decoder = codecs.getincrementaldecoder("utf-8")()
    bad_text = marked = False
    held = b""
    size = 0
    with z.open(info) as f:
        while chunk := f.read(_CHUNK):
            size += len(chunk)
            if size > MAX_MEMBER_BYTES:
                raise _too_big(name)
            if not bad_text:
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError:
                    bad_text = True
                else:
                    bad_text = b"\x00" in chunk
            buf = held + chunk
            marked = marked or b"<!DOCTYPE" in buf or b"<!ENTITY" in buf
            cut = max(len(buf) - _MARK_TAIL, 0)
            if sink is not None and not (bad_text or marked):
                sink.feed(buf[:cut])
            held = buf[cut:]
    if not bad_text:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            bad_text = True
    if bad_text:
        raise _not_utf8(name)
    if marked:
        raise _has_doctype(name)
    if sink is not None:
        sink.feed(held)
        sink.close()


def _plain_name(name: str) -> str:
    """A member name as Bambu Studio looks it up: any case, either slash, no empty or "." parts."""
    return "/".join(p for p in name.replace("\\", "/").split("/") if p not in ("", ".")).lower()


_KNOWN = {_plain_name(name): name for name in (_MAIN, _SETTINGS, _PROJECT, _LAYER_GCODE)}


def _check_names(infos: list[zipfile.ZipInfo]) -> None:
    """Every member the checks and the cleaning look for is named exactly as they look for it, and
    no two members share a name. Studio matches names loosely (its CLI took the G-code of a
    ``Metadata/Custom_gcode_per_layer.xml``), so another spelling would pass them unread."""
    seen: set[str] = set()
    for info in infos:
        name, plain = info.filename, _plain_name(info.filename)
        model = plain.startswith("3d/") and plain.endswith(".model")
        misspelled = name != _KNOWN.get(plain, name) or (
            model and not (name.startswith("3D/") and name.endswith(".model"))
        )
        if misspelled or plain in seen:
            raise ReadyError(
                f"odd member name {name!r}",
                "в архиве 3MF файл с подозрительным именем (другой регистр или повтор): такие файлы не "
                "принимаю, пересохрани проект в Bambu Studio",
            )
        seen.add(plain)


def _check_members(z: zipfile.ZipFile) -> None:
    infos = z.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ReadyError("too many members", f"в архиве больше {MAX_MEMBERS} файлов: такие файлы не принимаю")
    _check_names(infos)
    total = 0
    for info in infos:
        if info.file_size > MAX_MEMBER_BYTES:
            raise _too_big(info.filename)
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise ReadyError("too big in total", "файл слишком большой: больше 256 МБ в распакованном виде")
    for info in infos:
        if info.filename.lower().endswith(_TEXT_SUFFIXES):
            _scan(z, info.filename)


def _xml(data: bytes, name: str) -> ET.Element:
    _text(data, name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise _has_doctype(name)
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        raise ReadyError(f"{name} is not XML", f"в файле испорчен {name}") from None


def _meta(el: ET.Element) -> dict[str, str]:
    return {m.get("key", ""): m.get("value", "") for m in el.findall("metadata")}


def _matrix(text: str | None) -> list[float]:
    """A 3MF 3x4 transform as 12 numbers (identity when absent)."""
    if not text:
        return [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
    try:
        vals = [float(v) for v in text.split()]
    except ValueError:
        vals = []
    if len(vals) != 12 or not all(math.isfinite(v) for v in vals):
        raise ReadyError("bad transform", "в файле испорчено положение объекта")
    return vals


def _int(text: str | None, default: int, what: str) -> int:
    """A whole number from the settings (``default`` when absent), else ``ReadyError``."""
    if not text:
        return default
    try:
        return int(text)
    except ValueError:
        raise ReadyError(f"bad {what} {text[:20]!r}", "в файле испорчены настройки объектов") from None


def _apply(m: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0] * x + m[3] * y + m[6] * z + m[9],
        m[1] * x + m[4] * y + m[7] * z + m[10],
        m[2] * x + m[5] * y + m[8] * z + m[11],
    )


def _compose(outer: list[float], inner: list[float]) -> list[float]:
    """outer ∘ inner, both as 3MF row-vector 3x4 matrices."""
    out = []
    for r in range(3):
        for c in range(3):
            out.append(sum(inner[r * 3 + k] * outer[k * 3 + c] for k in range(3)))
    t = _apply(outer, (inner[9], inner[10], inner[11]))
    return out + list(t)


@functools.lru_cache(maxsize=1024)
def _cached_paint(code: str) -> frozenset[int]:
    return frozenset(paint_filaments(code))


@dataclass
class _Mesh:
    """One object's mesh, compact: x y z per vertex, three vertex indices per triangle (kept,
    since each instance has its own transform), and the paint folded while reading: the states
    of the codes, how many triangles carry one, and the first bad code."""

    verts: array = field(default_factory=lambda: array("d"))
    tris: array = field(default_factory=lambda: array(_INDEX))
    paint_states: set[int] = field(default_factory=set)
    painted: int = 0
    paint_error: ReadyError | None = None

    def add_paint(self, code: str) -> None:
        self.painted += 1
        if self.paint_error is not None:
            return
        try:
            states = _cached_paint(code) if len(code) <= _PAINT_CACHE_CODE_LEN else paint_filaments(code)
        except ReadyError as exc:
            self.paint_error = exc
        else:
            self.paint_states |= states


@dataclass
class _Object:
    id: str
    seq: int  # position in document order, so a repeated id resolves as a tree walk would
    components: list[tuple[str, str | None, str | None]] = field(default_factory=list)  # objectid, path, transform
    mesh: _Mesh | None = None


class _ModelReader:
    """What ``read_3mf`` needs from one model member, fed in chunks: meshes by object id, each
    object's components and the build items. Every element leaves the tree as soon as it ends,
    so memory holds the compact meshes, never the XML tree. A value that does not convert is
    kept in ``error`` and raised when the member's meshes are used, as a whole-tree read did."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.objects: dict[str, _Object] = {}
        self.meshes: dict[str, _Mesh] = {}
        self.items: list[tuple[str, str | None]] = []
        self.error: ValueError | None = None
        self._parser = ET.XMLPullParser(events=("start", "end"))
        self._broken = False
        self._elems: list[ET.Element] = []
        self._frames: list[_Object | _Mesh | None] = []
        self._open_objects: list[_Object] = []
        self._open_meshes: list[_Mesh] = []
        self._mesh_seq: dict[str, int] = {}
        self._seq = 0

    def feed(self, data: bytes) -> None:
        if self._broken or not data:
            return
        try:
            self._parser.feed(data)
            self._drain()
        except ET.ParseError:
            self._broken = True

    def close(self) -> None:
        if not self._broken:
            try:
                self._parser.close()
                self._drain()
            except ET.ParseError:
                self._broken = True
        if self._broken:
            raise ReadyError(f"{self.name} is not XML", f"в файле испорчен {self.name}")

    def _drain(self) -> None:
        for event, elem in self._parser.read_events():
            if event == "start":
                self._start(elem)
            else:
                self._end()

    def _start(self, elem: ET.Element) -> None:
        tag = elem.tag
        frame: _Object | _Mesh | None = None
        if tag == _VERTEX:
            if self._open_meshes and self.error is None:
                self._vertex(elem)
        elif tag == _TRIANGLE:
            if self._open_meshes and self.error is None:
                self._triangle(elem)
        elif tag == _COMPONENT:
            comp = (elem.get("objectid", ""), elem.get(_PROD_PATH), elem.get("transform"))
            for obj in self._open_objects:
                obj.components.append(comp)
        elif tag == _OBJECT:
            frame = _Object(elem.get("id", ""), self._seq)
            self._seq += 1
            self.objects[frame.id] = frame  # objects start in document order: the last one wins
            self._open_objects.append(frame)
        elif tag == _MESH:
            parent = self._frames[-1] if self._frames else None
            if isinstance(parent, _Object) and parent.mesh is None:  # the first direct <mesh> only
                frame = parent.mesh = _Mesh()
                self._open_meshes.append(frame)
        elif tag == _ITEM:
            self.items.append((elem.get("objectid", ""), elem.get("transform")))
        self._elems.append(elem)
        self._frames.append(frame)

    def _end(self) -> None:
        self._elems.pop()
        frame = self._frames.pop()
        if self._elems:
            del self._elems[-1][-1]  # the element that just ended is its parent's last child
        if isinstance(frame, _Object):
            self._open_objects.pop()
            if frame.mesh is not None and self._mesh_seq.get(frame.id, -1) < frame.seq:
                self._mesh_seq[frame.id] = frame.seq
                self.meshes[frame.id] = frame.mesh
        elif isinstance(frame, _Mesh):
            self._open_meshes.pop()

    def _vertex(self, elem: ET.Element) -> None:
        try:
            point = (float(elem.get("x", 0)), float(elem.get("y", 0)), float(elem.get("z", 0)))
        except ValueError as exc:
            self.error = exc
            return
        if not all(math.isfinite(v) for v in point):
            self.error = ValueError("vertex is not finite")
            return
        for mesh in self._open_meshes:
            mesh.verts.extend(point)

    def _triangle(self, elem: ET.Element) -> None:
        try:
            tri = (int(elem.get("v1", 0)), int(elem.get("v2", 0)), int(elem.get("v3", 0)))
        except ValueError as exc:
            self.error = exc
            return
        a, b, c = tri
        if not (-_FAR <= a <= _FAR and -_FAR <= b <= _FAR and -_FAR <= c <= _FAR):
            tri = tuple(i if -_FAR <= i <= _FAR else _FAR for i in tri)
        paint = elem.get("paint_color")
        for mesh in self._open_meshes:
            mesh.tris.extend(tri)
            if paint:
                mesh.add_paint(paint)


def _read_model(z: zipfile.ZipFile, path: str) -> _ModelReader:
    reader = _ModelReader(path)
    _scan(z, path, reader)
    return reader


def _size(meshes: list[tuple[_Mesh, list[float]]]) -> tuple[list[float], float]:
    """Bounding box and volume of the meshes, each under its own transform. The arithmetic and its
    order are those of a per-point ``_apply`` and a per-triangle signed volume, so the numbers do
    not move; only the storage is compact."""
    lo0 = lo1 = lo2 = float("inf")
    hi0 = hi1 = hi2 = float("-inf")
    volume = 0.0
    for mesh, m in meshes:
        m0, m1, m2, m3, m4, m5, m6, m7, m8, m9, m10, m11 = m
        pts = array("d")
        it = iter(mesh.verts)
        for x, y, z in zip(it, it, it):
            p0 = m0 * x + m3 * y + m6 * z + m9
            p1 = m1 * x + m4 * y + m7 * z + m10
            p2 = m2 * x + m5 * y + m8 * z + m11
            pts.append(p0)
            pts.append(p1)
            pts.append(p2)
            # min()/max() semantics, NaN included: replace only on a strict comparison
            if p0 < lo0:
                lo0 = p0
            if p1 < lo1:
                lo1 = p1
            if p2 < lo2:
                lo2 = p2
            if p0 > hi0:
                hi0 = p0
            if p1 > hi1:
                hi1 = p1
            if p2 > hi2:
                hi2 = p2
        it = iter(mesh.tris)
        for a, b, c in zip(it, it, it):
            # 3 * index addresses the same point a list of points would, negative indices too
            a *= 3
            b *= 3
            c *= 3
            x1, y1, z1 = pts[a], pts[a + 1], pts[a + 2]
            x2, y2, z2 = pts[b], pts[b + 1], pts[b + 2]
            x3, y3, z3 = pts[c], pts[c + 1], pts[c + 2]
            volume += (x1 * (y2 * z3 - z2 * y3) - y1 * (x2 * z3 - z2 * x3) + z1 * (x2 * y3 - y2 * x3)) / 6
    if lo0 == float("inf"):
        return [0.0, 0.0, 0.0], 0.0
    return [round(hi0 - lo0, 3), round(hi1 - lo1, 3), round(hi2 - lo2, 3)], round(abs(volume), 3)


def _check_layer_changes(z: zipfile.ZipFile) -> None:
    data = _member(z, _LAYER_GCODE, required=False)
    if data is None:
        return
    root = _xml(data, _LAYER_GCODE)
    if any(layer.get("type") in _COLOR_CHANGE_TYPES for layer in root.iter("layer")):
        raise ReadyError(
            "colour change by layer",
            "в файле смена цвета по высоте (на заданном слое): такую печать я пока не запускаю, "
            "печатай её из Bambu Studio",
        )
    if any(layer.get("type") != _PAUSE_TYPE for layer in root.iter("layer")):
        raise ReadyError(
            "custom G-code by layer",
            "в файле свой G-code на слоях (шаблон или произвольный код): из чужого файла я его не печатаю, "
            "убери его в Bambu Studio или печатай оттуда",
        )


def read_3mf(data: bytes) -> ReadyInfo:
    """Plates, objects and the filaments a Bambu Studio project uses. ``ReadyError`` when unusable."""
    z = _open(data)
    _check_members(z)
    _check_layer_changes(z)
    try:
        project = json.loads(_member(z, _PROJECT) or b"{}")
    except ValueError:
        raise ReadyError("bad project settings", "в файле испорчены настройки проекта") from None
    colours = project.get("filament_colour") if isinstance(project, dict) else None
    types = project.get("filament_type") if isinstance(project, dict) else None
    if not isinstance(colours, list) or not colours or not isinstance(types, list) or len(types) != len(colours):
        raise ReadyError("no filaments", "в файле не указаны филаменты")
    if len(colours) > MAX_FILAMENTS:
        raise ReadyError("too many filaments", f"в файле больше {MAX_FILAMENTS} филаментов")
    declared = len(colours)

    settings = _xml(_member(z, _SETTINGS) or b"", _SETTINGS)
    main = _read_model(z, _MAIN)
    resources = main.objects
    items = {oid: _matrix(transform) for oid, transform in main.items}
    mesh_files: dict[str, _ModelReader] = {_MAIN: main}

    def parts_of(oid: str) -> list[tuple[str, _Mesh, list[float]]]:
        obj = resources.get(oid)
        if obj is None:
            return []
        out = []
        local = _meshes_cache(_MAIN).get(oid)
        if local is not None:
            out.append((oid, local, items.get(oid, _matrix(None))))
        for comp_id, comp_path, transform in obj.components:
            path = (comp_path or "/" + _MAIN).lstrip("/")
            mesh = _meshes_cache(path).get(comp_id)
            if mesh is not None:
                m = _compose(items.get(oid, _matrix(None)), _matrix(transform))
                out.append((comp_id, mesh, m))
        return out

    def _meshes_cache(path: str) -> dict[str, _Mesh]:
        reader = mesh_files.get(path)
        if reader is None:
            reader = mesh_files[path] = _read_model(z, path)
        if reader.error is not None:
            raise ReadyError(f"bad mesh in {path}: {reader.error}", "в файле испорчена сетка объекта")
        return reader.meshes

    object_settings = {o.get("id", ""): o for o in settings.findall("object")}
    for obj in object_settings.values():
        for ranges in obj.iter("layer_config_ranges"):
            if any(opt.get("opt_key") == "extruder" for opt in ranges.iter("option")):
                raise ReadyError(
                    "extruder by height range",
                    "в файле цвет задан через диапазон высот: такую печать я пока не запускаю",
                )

    plates: list[ReadyPlate] = []
    used_all: set[int] = set()
    for pos, plate in enumerate(settings.findall("plate"), 1):
        index = _int(_meta(plate).get("plater_id"), pos, "plater_id")
        objects, used = [], set()
        for inst in plate.findall("model_instance"):
            oid = _meta(inst).get("object_id", "")
            obj_set = object_settings.get(oid)
            meta = _meta(obj_set) if obj_set is not None else {}
            obj_ext = _int(meta.get("extruder"), 1, "extruder")
            part_ext = {
                p.get("id", ""): (_int(_meta(p).get("extruder"), obj_ext, "extruder"), p.get("subtype", "normal_part"))
                for p in (obj_set.findall("part") if obj_set is not None else [])
            }
            parts = parts_of(oid)
            solid = []
            for pid, mesh, m in parts:
                ext, subtype = part_ext.get(pid, (obj_ext, "normal_part"))
                if subtype not in ("normal_part", "modifier_part"):
                    continue
                if mesh.paint_error is not None:
                    raise mesh.paint_error
                states = set(mesh.paint_states)
                if not mesh.painted or mesh.painted < len(mesh.tris) // 3:
                    states.add(0)
                used |= {ext if s == 0 else s for s in states}
                if subtype == "normal_part":
                    solid.append((mesh, m))
            if not parts:
                continue
            bbox, volume = _size(solid)
            objects.append({"name": meta.get("name") or f"object {oid}", "bbox_mm": bbox, "volume_mm3": volume})
        if not objects:
            continue
        bad = sorted(i for i in used if not 1 <= i <= declared)
        if bad:
            raise ReadyError(
                f"filament {bad[0]} not declared",
                f"в файле используется филамент {bad[0]}, а объявлено только {declared}",
            )
        plates.append(ReadyPlate(index, tuple(objects), tuple(sorted(used))))
        used_all |= used
    if not plates:
        raise ReadyError("no plates", "в файле нет столов с объектами")
    filaments = []
    for i in sorted(used_all):
        colour = str(colours[i - 1])
        if not _COLOR_RE.fullmatch(colour[:7]):
            colour = "#808080"
        filaments.append(FilamentInfo(i, str(types[i - 1]).strip() or "PLA", colour[:7].upper()))
    return ReadyInfo(tuple(plates), tuple(filaments), declared)


# -- cleaning ---------------------------------------------------------------------------


def _clean_settings(data: bytes) -> bytes:
    root = _xml(data, _SETTINGS)
    for obj in root.findall("object"):
        for holder in [obj, *obj.findall("part")]:
            for m in list(holder.findall("metadata")):
                key = m.get("key", "")
                if key not in _KEEP_META and not key.startswith("source_"):
                    holder.remove(m)
        for ranges in list(obj.findall("layer_config_ranges")):
            obj.remove(ranges)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


def _clean_project(data: bytes) -> bytes:
    project = json.loads(data)
    for key in _DROP_PROJECT:
        project.pop(key, None)
    return json.dumps(project, indent=4, ensure_ascii=False).encode("utf-8")


def _safe_cut(text: str, cut: int) -> bool:
    """Whether ``_TRIANGLE_ATTRS_DROPPED`` cannot match across ``cut`` (a ``<``). Such a match
    would hold the ``<`` inside its quoted value, so it opened at the last quote before ``cut``."""
    quote = text.rfind('"', 0, cut)
    return quote < 0 or not _ATTR_OPENING.search(text, max(0, quote - _ATTR_OPENING_LEN), quote)


def _copy_model(src: IO[bytes], dst: IO[bytes]) -> None:
    """A model member in chunks, without support and seam paint. Each chunk is cut before its
    last ``<`` (a match never spans such a cut in XML), so the output equals one ``sub`` over
    the whole member."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    rest = ""
    while chunk := src.read(_CHUNK):
        text = rest + decoder.decode(chunk)
        cut = text.rfind("<")
        if cut <= 0 or not _safe_cut(text, cut):
            rest = text
            continue
        dst.write(_TRIANGLE_ATTRS_DROPPED.sub("", text[:cut]).encode("utf-8"))
        rest = text[cut:]
    dst.write(_TRIANGLE_ATTRS_DROPPED.sub("", rest + decoder.decode(b"", final=True)).encode("utf-8"))


def _clean(data: bytes) -> bytes:
    """``clean_3mf`` without the checks, for a file ``read_3mf`` has accepted. Members are
    streamed from the old zip into the new one; only the two settings members are read whole.
    Their zip headers are written anew: an extra field can name a member a second time."""
    z = _open(data)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for info in z.infolist():
            name = info.filename
            entry = zipfile.ZipInfo(name, info.date_time)
            entry.compress_type = zipfile.ZIP_DEFLATED
            if name == _SETTINGS:
                w.writestr(entry, _clean_settings(z.read(info)))
            elif name == _PROJECT:
                w.writestr(entry, _clean_project(z.read(info)))
            else:
                entry.file_size = info.file_size  # a hint for zip64
                with z.open(info) as src, w.open(entry, "w") as dst:
                    if name.startswith("3D/") and name.endswith(".model"):
                        _copy_model(src, dst)
                    else:
                        shutil.copyfileobj(src, dst, _CHUNK)
    return out.getvalue()


def clean_3mf(data: bytes) -> bytes:
    """The file without the author's process settings: per-object and per-part overrides,
    height ranges, support and seam paint, and the flush volumes. Geometry, filament
    assignments and colour paint are kept byte for byte."""
    read_3mf(data)  # refuses what cannot become a job, before anything is written
    return _clean(data)


def read_and_clean_3mf(data: bytes) -> tuple[ReadyInfo, bytes]:
    """``read_3mf`` and ``clean_3mf`` together, reading the file once."""
    info = read_3mf(data)
    return info, _clean(data)


# -- manifest ---------------------------------------------------------------------------

_TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ie", "ж": "zh",
    "з": "z", "и": "y", "і": "i", "ї": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ь": "", "ю": "iu", "я": "ia", "ё": "io", "ы": "y",
    "э": "e", "ъ": "", "'": "", "’": "",
})


def ascii_name(name: str) -> str:
    """A manifest-safe name (``[A-Za-z0-9._ -]``, at most 100): Cyrillic transliterated."""
    out = []
    for ch in name:
        low = ch.lower()
        t = low.translate(_TRANSLIT)
        if t != low:
            out.append(t.capitalize() if ch != low and t else t)
        else:
            out.append(ch)
    text = re.sub(r"[^A-Za-z0-9._ -]+", "-", "".join(out)).strip(" .-")[:100].strip(" .-")
    return text or "model"


def manifest_for(
    info: ReadyInfo,
    name: str,
    file: str,
    clean_sha256: str,
    original_sha256: str,
    original_name: str,
    density: Mapping[str, float],
) -> dict:
    """A schema-1 manifest for a ready file: no CAD checks, our nozzle, the filament list."""
    first = info.filaments[0].material if info.filaments else "PLA"
    plates = []
    total = 0.0
    for p in info.plates:
        grams = 0.0
        for obj in p.objects:
            grams += obj["volume_mm3"] / 1000 * density.get(first.upper(), DEFAULT_DENSITY)
        grams = round(grams, 3)
        total += grams
        plates.append({
            "index": p.index,
            "objects": [dict(o) for o in p.objects],
            "filaments": list(p.filaments),
            "estimate": {"grams": grams},
            "checks": {},
        })
    return {
        "schema": 1,
        "kind": "part" if len(plates) == 1 else "kit",
        "name": ascii_name(name),
        "file": file,
        "file_sha256": clean_sha256,
        "print_ready": True,
        "profile": {"material": first, "nozzle_mm": NOZZLE_MM},
        "checks": {},
        "hints": {},
        "estimate": {"grams": round(total, 3)},
        "plates": plates,
        "filaments": [{"index": f.index, "material": f.material, "color": f.color} for f in info.filaments],
        "source": {
            "kind": "3mf",
            "declared_filaments": info.declared,
            "original_sha256": original_sha256,
            "original_name": original_name,
        },
    }
