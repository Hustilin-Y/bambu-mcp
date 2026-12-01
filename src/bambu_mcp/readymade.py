"""Ready 3MF files (MakerWorld, Printables): read, refuse, clean, and turn into a manifest.

A ready file becomes an ordinary job (design 2026-11-30, approach A). From the file we keep the
geometry, which part prints with which filament, and the colour paint; the author's process
settings are dropped (``clean_3mf``), since the job prints with our sets and goals.

The file is data from the internet: the member count, each member's size and the total are
capped before reading, every text member must be UTF-8 without NUL bytes, and any XML member
with a DOCTYPE or ENTITY is refused before parsing.
"""

from __future__ import annotations

import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass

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


def _open(data: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError):
        raise ReadyError("not a zip", "это не 3MF: файл не открывается как архив") from None


def _member(z: zipfile.ZipFile, name: str, required: bool = True) -> bytes | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        if required:
            raise ReadyError(f"no {name}", f"это не проект Bambu Studio: в файле нет {name}") from None
        return None
    if info.file_size > MAX_MEMBER_BYTES:
        raise ReadyError(f"{name} too big", f"файл слишком большой: {name} больше 64 МБ в распакованном виде")
    data = z.read(info)
    if len(data) > MAX_MEMBER_BYTES:
        raise ReadyError(f"{name} too big", f"файл слишком большой: {name} больше 64 МБ в распакованном виде")
    return data


def _text(data: bytes, name: str) -> str:
    """A text member as UTF-8. Anything else (UTF-16 with or without a BOM, NUL bytes) is refused,
    so the DOCTYPE check below cannot be dodged by an encoding the parser would accept."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise ReadyError(f"{name} is not UTF-8", f"{name} не в UTF-8: такие файлы не принимаю")
    return text


def _check_members(z: zipfile.ZipFile) -> None:
    infos = z.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ReadyError("too many members", f"в архиве больше {MAX_MEMBERS} файлов: такие файлы не принимаю")
    total = 0
    for info in infos:
        if info.file_size > MAX_MEMBER_BYTES:
            raise ReadyError(f"{info.filename} too big", f"файл слишком большой: {info.filename} больше 64 МБ в распакованном виде")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise ReadyError("too big in total", "файл слишком большой: больше 256 МБ в распакованном виде")
    for info in infos:
        if info.filename.lower().endswith(_TEXT_SUFFIXES):
            text = _text(_member(z, info.filename) or b"", info.filename)
            if "<!DOCTYPE" in text or "<!ENTITY" in text:
                raise ReadyError(f"{info.filename} has a DOCTYPE", f"в {info.filename} есть DOCTYPE: такие файлы не принимаю")


def _xml(data: bytes, name: str) -> ET.Element:
    _text(data, name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ReadyError(f"{name} has a DOCTYPE", f"в {name} есть DOCTYPE: такие файлы не принимаю")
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
    vals = [float(v) for v in text.split()]
    if len(vals) != 12:
        raise ReadyError("bad transform", "в файле испорчено положение объекта")
    return vals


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


@dataclass
class _Mesh:
    verts: list[tuple[float, float, float]]
    tris: list[tuple[int, int, int]]
    paints: list[str]


def _meshes(z: zipfile.ZipFile, path: str) -> dict[str, _Mesh]:
    root = _xml(_member(z, path) or b"", path)
    out: dict[str, _Mesh] = {}
    for obj in root.iter(_CORE + "object"):
        mesh = obj.find(_CORE + "mesh")
        if mesh is None:
            continue
        verts = [(float(v.get("x", 0)), float(v.get("y", 0)), float(v.get("z", 0))) for v in mesh.iter(_CORE + "vertex")]
        tris, paints = [], []
        for t in mesh.iter(_CORE + "triangle"):
            tris.append((int(t.get("v1", 0)), int(t.get("v2", 0)), int(t.get("v3", 0))))
            p = t.get("paint_color")
            if p:
                paints.append(p)
        out[obj.get("id", "")] = _Mesh(verts, tris, paints)
    return out


def _size(meshes: list[tuple[_Mesh, list[float]]]) -> tuple[list[float], float]:
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    volume = 0.0
    for mesh, m in meshes:
        pts = [_apply(m, v) for v in mesh.verts]
        for p in pts:
            for i in range(3):
                lo[i] = min(lo[i], p[i])
                hi[i] = max(hi[i], p[i])
        for a, b, c in mesh.tris:
            (x1, y1, z1), (x2, y2, z2), (x3, y3, z3) = pts[a], pts[b], pts[c]
            volume += (x1 * (y2 * z3 - z2 * y3) - y1 * (x2 * z3 - z2 * x3) + z1 * (x2 * y3 - y2 * x3)) / 6
    if lo[0] == float("inf"):
        return [0.0, 0.0, 0.0], 0.0
    return [round(hi[i] - lo[i], 3) for i in range(3)], round(abs(volume), 3)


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
    main = _xml(_member(z, _MAIN) or b"", _MAIN)
    resources = {o.get("id", ""): o for o in main.iter(_CORE + "object")}
    items = {i.get("objectid", ""): _matrix(i.get("transform")) for i in main.iter(_CORE + "item")}
    mesh_files: dict[str, dict[str, _Mesh]] = {}

    def parts_of(oid: str) -> list[tuple[str, _Mesh, list[float]]]:
        obj = resources.get(oid)
        if obj is None:
            return []
        out = []
        local = _meshes_cache(_MAIN).get(oid)
        if local is not None:
            out.append((oid, local, items.get(oid, _matrix(None))))
        for comp in obj.iter(_CORE + "component"):
            path = (comp.get(_PROD_PATH) or "/" + _MAIN).lstrip("/")
            mesh = _meshes_cache(path).get(comp.get("objectid", ""))
            if mesh is not None:
                m = _compose(items.get(oid, _matrix(None)), _matrix(comp.get("transform")))
                out.append((comp.get("objectid", ""), mesh, m))
        return out

    def _meshes_cache(path: str) -> dict[str, _Mesh]:
        if path not in mesh_files:
            mesh_files[path] = _meshes(z, path)
        return mesh_files[path]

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
        index = int(_meta(plate).get("plater_id") or pos)
        objects, used = [], set()
        for inst in plate.findall("model_instance"):
            oid = _meta(inst).get("object_id", "")
            obj_set = object_settings.get(oid)
            meta = _meta(obj_set) if obj_set is not None else {}
            obj_ext = int(meta.get("extruder") or 1)
            part_ext = {
                p.get("id", ""): (int(_meta(p).get("extruder") or obj_ext), p.get("subtype", "normal_part"))
                for p in (obj_set.findall("part") if obj_set is not None else [])
            }
            parts = parts_of(oid)
            solid = []
            for pid, mesh, m in parts:
                ext, subtype = part_ext.get(pid, (obj_ext, "normal_part"))
                if subtype not in ("normal_part", "modifier_part"):
                    continue
                states = set()
                for code in mesh.paints:
                    states |= paint_filaments(code)
                if not mesh.paints or len(mesh.paints) < len(mesh.tris):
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


def clean_3mf(data: bytes) -> bytes:
    """The file without the author's process settings: per-object and per-part overrides,
    height ranges, support and seam paint, and the flush volumes. Geometry, filament
    assignments and colour paint are kept byte for byte."""
    read_3mf(data)  # refuses what cannot become a job, before anything is written
    z = _open(data)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for info in z.infolist():
            body = z.read(info)
            name = info.filename
            if name == _SETTINGS:
                body = _clean_settings(body)
            elif name == _PROJECT:
                body = _clean_project(body)
            elif name.startswith("3D/") and name.endswith(".model"):
                text = body.decode("utf-8")
                if "paint_supports" in text or "paint_seam" in text:
                    body = _TRIANGLE_ATTRS_DROPPED.sub("", text).encode("utf-8")
            w.writestr(info, body)
    return out.getvalue()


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
