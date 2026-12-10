"""Compile a part's work copy: the slice job's `compile` directive applied to a cad-workshop 3MF.

A part with copies (cad-workshop COPIES: an object per copy, each the same mesh in the same triangle
order, its build item moved to its place) gets the paint and the modifier boxes on every copy, each copy
its own object placed where cad-workshop laid it (the slice runs with `--arrange 0`). The directive
describes one copy; its own `copies` and `tower` stay off for such a part.

The directive comes from bambu_mcp.compiler (`plan_roles`):
{"file_sha256": hex, "triangles": int | null, "paint": {"enforce": [[s, e], ...], "block": [[s, e], ...]},
 "modifiers": [{"min": [x, y, z], "max": [x, y, z], "wall_loops": int}], "copies": int,
 "tower": null | {"size_mm": float, "height_mm": float}}
`triangles` is null only without paint and modifiers.

The work copy uses the layout the print quality spike proved through the pinned Studio CLI
(docs/print-quality-spike.md, "Encoding found"): the meshes in `3D/Objects/object_1.model`, reached from
the root model through `<component p:path=...>` and `3D/_rels/3dmodel.model.rels`, whole-triangle seam
paint `paint_seam="4"` (enforce) and `"8"` (block), parts and modifiers in
`Metadata/model_settings.config`. `Application` stays the input's (never `BambuStudio-...`), so the CLI
slices it like today's core 3MFs. The object carries no print key: role settings travel as global CLI
overrides, only a modifier part has its `wall_loops`. The input mesh is streamed, never held whole.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from xml.sax.saxutils import escape, quoteattr

from bambu_mcp.readymade import ReadyError, _scan
from slice_agent.runner import WALL_LOOPS_RANGE

COMPILED_NAME = "compiled.3mf"  # the work copy in the slice's work dir
MAX_PAINT_RANGES = 12  # enforce and block together
MAX_MODIFIERS = 64
MAX_COPIES = 4
MAX_TRIANGLES = 2**31 - 1
MAX_PART_COPIES = 50  # objects of a part with copies (bambu_mcp.manifest.MAX_COPIES)
COORD_LIMIT_MM = 1000.0
TOWER_SIZE_MM = (5.0, 30.0)
TOWER_HEIGHT_MM = (1.0, 400.0)
COPY_GAP_MM = 5.0  # between copies along x (`--arrange 1` places them anyway)
PAINT_ENFORCE = "4"
PAINT_BLOCK = "8"

SUB_MODEL = "3D/Objects/object_1.model"
_MAIN = "3D/3dmodel.model"
_TYPES = "[Content_Types].xml"
_NS_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
_NS_PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
_NS_BBS = "http://schemas.bambulab.com/package/2021"
_REL_MODEL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
_CORE = "{" + _NS_CORE + "}"
_STUDIO_APP = "BambuStudio-"
_KEYS = ("file_sha256", "triangles", "paint", "modifiers", "copies", "tower")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_IDENTITY = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
_FLUSH = 256 * 1024  # characters buffered before a write to the zip member
_MODEL_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
    f'xmlns="{_NS_CORE}" xmlns:BambuStudio="{_NS_BBS}" xmlns:p="{_NS_PROD}" requiredextensions="p">\n'
)
_DEFAULT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
    'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
    'relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.'
    '3dmanufacturing-3dmodel+xml"/><Default Extension="config" ContentType="text/xml"/></Types>\n'
)
_CONFIG_TYPE = '<Default Extension="config" ContentType="text/xml"/>'


class DirectiveError(ValueError):
    """A compile directive that is malformed, out of limits or does not fit the uploaded part."""


@dataclass(frozen=True)
class Paint:
    enforce: tuple[tuple[int, int], ...] = ()
    block: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class Modifier:
    min: tuple[float, float, float]
    max: tuple[float, float, float]
    wall_loops: int


@dataclass(frozen=True)
class Tower:
    size_mm: float
    height_mm: float


@dataclass(frozen=True)
class Directive:
    file_sha256: str
    triangles: int | None
    paint: Paint
    modifiers: tuple[Modifier, ...]
    copies: int
    tower: Tower | None


# -- parsing ----------------------------------------------------------------------------------------


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _fields(raw: object, keys: tuple[str, ...], what: str) -> dict:
    if not isinstance(raw, dict):
        raise DirectiveError(f"{what} must be a JSON object")
    unknown = sorted(str(k) for k in raw if k not in keys)
    if unknown:
        raise DirectiveError(f"unknown {what} field: {unknown[0]}")
    missing = [k for k in keys if k not in raw]
    if missing:
        raise DirectiveError(f"missing {what} field: {missing[0]}")
    return raw


def _ranges(raw: object, what: str, triangles: int | None) -> tuple[tuple[int, int], ...]:
    if not isinstance(raw, list):
        raise DirectiveError(f"compile paint {what} must be a list of [start, end]")
    out = []
    for r in raw:
        if not (isinstance(r, list) and len(r) == 2 and _is_int(r[0]) and _is_int(r[1])):
            raise DirectiveError(f"compile paint {what} must be a list of [start, end]")
        if triangles is None:
            raise DirectiveError("compile triangles must be given with paint or modifiers")
        if not 0 <= r[0] < r[1] <= triangles:
            raise DirectiveError(f"compile paint {what} range {r} must lie within 0..{triangles}, start before end")
        out.append((r[0], r[1]))
    return tuple(out)


def _point(raw: object, what: str) -> tuple[float, float, float]:
    if not (isinstance(raw, list) and len(raw) == 3 and all(_is_number(v) for v in raw)):
        raise DirectiveError(f"compile modifier {what} must be 3 finite numbers")
    if any(abs(v) > COORD_LIMIT_MM for v in raw):
        raise DirectiveError(f"compile modifier {what} must lie within ±{COORD_LIMIT_MM:g} mm")
    return (float(raw[0]), float(raw[1]), float(raw[2]))


def _modifier(raw: object) -> Modifier:
    data = _fields(raw, ("min", "max", "wall_loops"), "compile modifier")
    lo, hi = _point(data["min"], "min"), _point(data["max"], "max")
    if not all(a < b for a, b in zip(lo, hi)):
        raise DirectiveError("compile modifier min must be below max on every axis")
    loops = data["wall_loops"]
    if not (_is_int(loops) and WALL_LOOPS_RANGE[0] <= loops <= WALL_LOOPS_RANGE[1]):
        raise DirectiveError(f"compile modifier wall_loops must be {WALL_LOOPS_RANGE[0]}..{WALL_LOOPS_RANGE[1]}")
    return Modifier(lo, hi, loops)


def _tower(raw: object) -> Tower | None:
    if raw is None:
        return None
    data = _fields(raw, ("size_mm", "height_mm"), "compile tower")
    size, height = data["size_mm"], data["height_mm"]
    if not (_is_number(size) and TOWER_SIZE_MM[0] <= size <= TOWER_SIZE_MM[1]):
        raise DirectiveError(f"compile tower size_mm must be {TOWER_SIZE_MM[0]:g}..{TOWER_SIZE_MM[1]:g}")
    if not (_is_number(height) and TOWER_HEIGHT_MM[0] <= height <= TOWER_HEIGHT_MM[1]):
        raise DirectiveError(f"compile tower height_mm must be {TOWER_HEIGHT_MM[0]:g}..{TOWER_HEIGHT_MM[1]:g}")
    return Tower(float(size), float(height))


def parse_directive(raw: object) -> Directive:
    """Validate a `compile` directive. ``DirectiveError`` with a short, client-safe text."""
    data = _fields(raw, _KEYS, "compile")
    sha = data["file_sha256"]
    if not isinstance(sha, str) or not _SHA_RE.fullmatch(sha):
        raise DirectiveError("compile file_sha256 must be 64 lower-case hex digits")
    triangles = data["triangles"]
    if triangles is not None and not (_is_int(triangles) and 0 < triangles <= MAX_TRIANGLES):
        raise DirectiveError("compile triangles must be a positive integer or null")
    paint_raw = _fields(data["paint"], ("enforce", "block"), "compile paint")
    paint = Paint(_ranges(paint_raw["enforce"], "enforce", triangles), _ranges(paint_raw["block"], "block", triangles))
    ranges = sorted(paint.enforce + paint.block)
    if len(ranges) > MAX_PAINT_RANGES:
        raise DirectiveError(f"compile paint has more than {MAX_PAINT_RANGES} ranges")
    if any(a[1] > b[0] for a, b in itertools.pairwise(ranges)):
        raise DirectiveError("compile paint ranges overlap")
    mods_raw = data["modifiers"]
    if not isinstance(mods_raw, list):
        raise DirectiveError("compile modifiers must be a list")
    if len(mods_raw) > MAX_MODIFIERS:
        raise DirectiveError(f"compile has more than {MAX_MODIFIERS} modifiers")
    modifiers = tuple(_modifier(m) for m in mods_raw)
    if modifiers and triangles is None:
        raise DirectiveError("compile triangles must be given with paint or modifiers")
    copies = data["copies"]
    if not (_is_int(copies) and 1 <= copies <= MAX_COPIES):
        raise DirectiveError(f"compile copies must be 1..{MAX_COPIES}")
    return Directive(sha, triangles, paint, modifiers, copies, _tower(data["tower"]))


# -- the input part ---------------------------------------------------------------------------------


class _Writer:
    """Text to a zip member in large writes."""

    def __init__(self, out: IO[bytes]) -> None:
        self.out, self.parts, self.size = out, [], 0

    def write(self, text: str) -> None:
        self.parts.append(text)
        self.size += len(text)
        if self.size >= _FLUSH:
            self.flush()

    def flush(self) -> None:
        self.out.write("".join(self.parts).encode("utf-8"))
        self.parts, self.size = [], 0


@dataclass
class _Part:
    name: str = "part"
    application: str | None = None
    objects: int = 0
    vertices: int = 0
    triangles: int = 0
    lo: list[float] | None = None
    hi: list[float] | None = None
    oid: str | None = None  # the input's object id
    mesh_id: int = 1  # the object's id in the work copy's sub-model


def _paint_runs(paint: Paint) -> list[tuple[int, int, str]]:
    runs = [(s, e, PAINT_ENFORCE) for s, e in paint.enforce] + [(s, e, PAINT_BLOCK) for s, e in paint.block]
    return sorted(runs)


class _PartReader:
    """A sink for ``readymade._scan``: copies the part's mesh from the input model into object 1 of the
    sub-model, painting the ranges. ``_scan`` feeds it only chunks that passed its checks (UTF-8 without
    NUL bytes, no DOCTYPE or ENTITY, the member size cap). Every element leaves the tree once handled,
    so memory holds neither the mesh nor the XML. Stops as soon as the part has more triangles than
    ``max_triangles``."""

    def __init__(self, out: _Writer, paint: Paint, max_triangles: int | None, ids_per_copy: int = 1) -> None:
        self.out, self.max_triangles = out, max_triangles
        self.part = _Part()
        self.parts: list[_Part] = []  # one per input object: a part with copies has several
        self.items: dict[str, str | None] = {}  # input object id -> its build item's transform
        self.ids_per_copy = ids_per_copy  # sub-model ids a copy takes: its mesh and its modifier boxes
        self.runs, self.run = _paint_runs(paint), 0
        self.parser = ET.XMLPullParser(events=("start", "end"))
        self.stack: list[ET.Element] = []
        self.in_mesh = False

    def feed(self, data: bytes) -> None:
        try:
            self.parser.feed(data)
        except ET.ParseError:
            raise DirectiveError("the part's model is not valid XML") from None
        self._handle()

    def close(self) -> None:
        try:
            self.parser.close()
        except ET.ParseError:
            raise DirectiveError("the part's model is not valid XML") from None
        self._handle()

    def _handle(self) -> None:
        part, out = self.part, self.out
        for event, elem in self.parser.read_events():
            tag = elem.tag
            if event == "start":
                self.stack.append(elem)
                if tag == _CORE + "object":
                    if len(self.parts) >= MAX_PART_COPIES:
                        raise DirectiveError(f"the part's model has more than {MAX_PART_COPIES} objects")
                    if self.parts and self.parts[-1].triangles == 0:
                        raise DirectiveError("the part's model has an object without a mesh")
                    self.part = part = _Part(application=part.application, oid=elem.get("id"),
                                             mesh_id=1 + len(self.parts) * self.ids_per_copy)
                    self.parts.append(part)
                    part.objects = len(self.parts)
                    part.name = elem.get("name") or part.name
                    self.run = 0
                elif tag == _CORE + "component":
                    raise DirectiveError("the part's model has components, not a mesh")
                elif tag == _CORE + "item":
                    self._item(elem)
                elif tag == _CORE + "mesh":
                    self.in_mesh = True
                    out.write(f'  <object id="{part.mesh_id}" type="model">\n   <mesh>\n')
                elif tag == _CORE + "vertices" and self.in_mesh:
                    out.write("    <vertices>\n")
                elif tag == _CORE + "triangles" and self.in_mesh:
                    out.write("    <triangles>\n")
                continue
            self.stack.pop()
            parent = self.stack[-1] if self.stack else None
            if tag == _CORE + "vertex" and self.in_mesh:
                _vertex(elem, part, out)
            elif tag == _CORE + "triangle" and self.in_mesh:
                self._triangle(elem)
            elif tag == _CORE + "vertices" and self.in_mesh:
                out.write("    </vertices>\n")
            elif tag == _CORE + "triangles" and self.in_mesh:
                out.write("    </triangles>\n")
            elif tag == _CORE + "mesh":
                self.in_mesh = False
                out.write("   </mesh>\n  </object>\n")
            elif tag == _CORE + "metadata" and len(self.stack) == 1 and elem.get("name") == "Application":
                part.application = (elem.text or "").strip()
                for other in self.parts:
                    other.application = part.application
            if parent is not None:
                del parent[:]  # the handled element leaves the tree

    def _item(self, elem: ET.Element) -> None:
        """One object: its build item places it as written (cad-workshop places a part in model
        coordinates). Several (a part with copies): each item moves its copy, never turns it."""
        transform = elem.get("transform")
        if len(self.parts) <= 1:
            _check_item(elem)
        elif not _moves_only(transform):
            raise DirectiveError("a copy's build item has a transform that turns it, a cad-workshop copy is only moved")
        oid = elem.get("objectid") or ""
        if oid in self.items:
            raise DirectiveError("the part's model places an object by two build items")
        self.items[oid] = transform

    def _triangle(self, elem: ET.Element) -> None:
        runs, i = self.runs, self.part.triangles
        while self.run < len(runs) and runs[self.run][1] <= i:
            self.run += 1
        code = runs[self.run][2] if self.run < len(runs) and runs[self.run][0] <= i else None
        _triangle(elem, self.part, self.out, code)
        if self.max_triangles is not None and self.part.triangles > self.max_triangles:
            raise DirectiveError(f"the part has more than {self.max_triangles} triangles, the directive {self.max_triangles}")


def _check_item(elem: ET.Element) -> None:
    """cad-workshop places the part in model coordinates: a build item that moves it would be lost."""
    transform = elem.get("transform")
    if transform is None:
        return
    try:
        values = [float(v) for v in transform.split()]
    except ValueError:
        values = []
    if values != _IDENTITY:
        raise DirectiveError("the part's build item has a transform, a cad-workshop part has none")


def _moves_only(transform: str | None) -> bool:
    """A build item's transform that only moves (the identity's rotation, finite offsets)."""
    if transform is None:
        return True
    try:
        values = [float(v) for v in transform.split()]
    except ValueError:
        return False
    return len(values) == 12 and values[:9] == _IDENTITY[:9] and all(math.isfinite(v) for v in values[9:])


def _vertex(elem: ET.Element, part: _Part, out: _Writer) -> None:
    texts = (elem.get("x", ""), elem.get("y", ""), elem.get("z", ""))
    try:
        point = [float(t) for t in texts]
    except ValueError:
        raise DirectiveError("the part's model has a bad vertex") from None
    if not all(math.isfinite(v) for v in point):
        raise DirectiveError("the part's model has a bad vertex")
    if part.lo is None or part.hi is None:
        part.lo, part.hi = list(point), list(point)
    else:
        for i, v in enumerate(point):
            if v < part.lo[i]:
                part.lo[i] = v
            elif v > part.hi[i]:
                part.hi[i] = v
    part.vertices += 1
    # The input's own number text: the mesh reaches Studio exactly as cad-workshop wrote it.
    out.write(f"     <vertex x={quoteattr(texts[0])} y={quoteattr(texts[1])} z={quoteattr(texts[2])}/>\n")


def _triangle(elem: ET.Element, part: _Part, out: _Writer, code: str | None) -> None:
    try:
        a, b, c = (int(elem.get(k, "")) for k in ("v1", "v2", "v3"))
    except ValueError:
        raise DirectiveError("the part's model has a bad triangle") from None
    if not all(0 <= v < part.vertices for v in (a, b, c)):
        raise DirectiveError("the part's model has a triangle with an unknown vertex")
    part.triangles += 1
    extra = f' paint_seam="{code}"' if code else ""
    out.write(f'     <triangle v1="{a}" v2="{b}" v3="{c}"{extra}/>\n')


# -- the work copy ----------------------------------------------------------------------------------


def _num(v: float) -> str:
    return repr(float(v))


def _box_xml(obj_id: int, lo: tuple[float, float, float], hi: tuple[float, float, float]) -> str:
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    verts = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    # outward-facing (counter-clockwise seen from outside)
    tris = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
            (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    out = [f'  <object id="{obj_id}" type="model">\n   <mesh>\n    <vertices>\n']
    out += [f'     <vertex x="{_num(x)}" y="{_num(y)}" z="{_num(z)}"/>\n' for x, y, z in verts]
    out.append("    </vertices>\n    <triangles>\n")
    out += [f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in tris]
    out.append("    </triangles>\n   </mesh>\n  </object>\n")
    return "".join(out)


def _check_copies(parts: list[_Part], items: dict[str, str | None], d: Directive) -> None:
    """A part with copies: every object placed by one build item, no compile copies or tower on top."""
    if d.copies != 1:
        raise DirectiveError(f"the part holds {len(parts)} copies already: compile copies must be 1")
    if d.tower is not None:
        raise DirectiveError("the part holds copies: no cooling tower beside them")
    if sorted(items) != sorted(p.oid or "" for p in parts):
        raise DirectiveError("each copy of the part needs one build item")


def _moved(transform: str | None) -> str:
    values = [float(v) for v in transform.split()] if transform is not None else _IDENTITY
    return " ".join(_num(v) if i >= 9 else ("1" if v == 1.0 else "0") for i, v in enumerate(values))


def _translate(x: float, y: float) -> str:
    return f"1 0 0 0 1 0 0 0 1 {_num(x)} {_num(y)} 0"


def _component(obj_id: int) -> str:
    return f'    <component p:path="/{SUB_MODEL}" objectid="{obj_id}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'


def _rels(target: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/'
        f'package/2006/relationships"><Relationship Target="/{target}" Id="rel-1" Type="{_REL_MODEL}"/>'
        "</Relationships>\n"
    )


def _content_types(z: zipfile.ZipFile) -> str:
    """The input's content types, plus the `config` extension the settings file needs."""
    try:
        text = z.read(_TYPES).decode("utf-8")
    except (KeyError, UnicodeDecodeError):
        return _DEFAULT_TYPES
    if 'Extension="config"' in text:
        return text
    if "</Types>" not in text:
        return _DEFAULT_TYPES
    return text.replace("</Types>", _CONFIG_TYPE + "</Types>", 1)


def _meta(key: str, value: str, indent: str) -> str:
    return f"{indent}<metadata key={quoteattr(key)} value={quoteattr(value)}/>\n"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def write_work_copy(src: Path, d: Directive, dest: Path) -> None:
    """Write the compiled copy of the part ``src`` to ``dest``. ``DirectiveError`` when the directive
    does not fit the part; nothing is left at ``dest`` then."""
    if _sha256(src) != d.file_sha256:
        raise DirectiveError("compile: not the uploaded file (sha256 differs)")
    try:
        _write(src, d, dest)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def _write(src: Path, d: Directive, dest: Path) -> None:
    try:
        zin = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, OSError):
        raise DirectiveError("the part is not a 3MF archive") from None
    with zin, zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zout:
        if _MAIN not in zin.namelist():
            raise DirectiveError(f"the part has no {_MAIN}")
        with zout.open(SUB_MODEL, "w", force_zip64=True) as fout:
            out = _Writer(fout)
            out.write(_MODEL_HEAD + " <resources>\n")
            reader = _PartReader(out, d.paint, d.triangles, 1 + len(d.modifiers))
            try:
                # readymade's checks: UTF-8 without NUL bytes, no DOCTYPE or ENTITY, the member size cap
                _scan(zin, _MAIN, reader)
            except ReadyError as e:
                raise DirectiveError(f"the part's model: {e}") from None
            except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
                raise DirectiveError("the part is not a readable 3MF") from None
            parts, part = reader.parts, reader.part
            if not parts or any(p.lo is None for p in parts):
                raise DirectiveError("the part's model has no mesh object")
            if part.application and part.application.startswith(_STUDIO_APP):
                raise DirectiveError("the part is a Bambu Studio project, not a cad-workshop part")
            for p in parts:
                if d.triangles is not None and p.triangles != d.triangles:
                    raise DirectiveError(f"the part has {p.triangles} triangles, the directive {d.triangles}")
            if len(parts) > 1:
                _check_copies(parts, reader.items, d)
            # Sub-model ids: per copy its mesh, then its modifiers (one copy: 1, then 2, 3, ...); then the
            # tower's box. Root ids follow.
            mod_ids = {p.mesh_id: list(range(p.mesh_id + 1, p.mesh_id + 1 + len(d.modifiers))) for p in parts}
            for p in parts:
                for oid, m in zip(mod_ids[p.mesh_id], d.modifiers):
                    out.write(_box_xml(oid, m.min, m.max))
            last = len(parts) * (1 + len(d.modifiers))
            tower_mesh = tower_id = None
            if d.tower is not None:
                tower_mesh = last = last + 1
                size = d.tower.size_mm
                out.write(_box_xml(tower_mesh, (0.0, 0.0, 0.0), (size, size, d.tower.height_mm)))
            out.write(" </resources>\n <build/>\n</model>\n")
            out.flush()
        root_ids = [last + 1 + k for k in range(len(parts))]
        root_id = root_ids[0]
        if d.tower is not None:
            tower_id = root_ids[-1] + 1

        assert part.lo is not None and part.hi is not None
        step = part.hi[0] - part.lo[0] + COPY_GAP_MM
        root = [_MODEL_HEAD]
        if part.application:
            root.append(f' <metadata name="Application">{escape(part.application)}</metadata>\n')
        root.append(' <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n')
        for rid, p in zip(root_ids, parts):
            root.append(f'  <object id="{rid}" type="model">\n   <components>\n')
            root += [_component(oid) for oid in [p.mesh_id, *mod_ids[p.mesh_id]]]
            root.append("   </components>\n  </object>\n")
        if tower_id is not None and tower_mesh is not None:
            root.append(f'  <object id="{tower_id}" type="model">\n   <components>\n')
            root.append(_component(tower_mesh))
            root.append("   </components>\n  </object>\n")
        root.append(" </resources>\n <build>\n")
        if len(parts) > 1:   # each copy where cad-workshop placed it
            root += [f'  <item objectid="{rid}" transform="{_moved(reader.items[p.oid or ""])}" printable="1"/>\n'
                     for rid, p in zip(root_ids, parts)]
        else:
            root += [f'  <item objectid="{root_id}" transform="{_translate(i * step, 0.0)}" printable="1"/>\n'
                     for i in range(d.copies)]
        if tower_id is not None:
            x = part.lo[0] + d.copies * step
            root.append(f'  <item objectid="{tower_id}" transform="{_translate(x, part.lo[1])}" printable="1"/>\n')
        root.append(" </build>\n</model>\n")

        # No print key on the objects (owner decision D1): role settings are global CLI overrides.
        cfg = ['<?xml version="1.0" encoding="UTF-8"?>\n<config>\n']
        for rid, p in zip(root_ids, parts):
            cfg += [f'  <object id="{rid}">\n', _meta("name", p.name, "    "), _meta("extruder", "1", "    "),
                    f'    <part id="{p.mesh_id}" subtype="normal_part">\n', _meta("name", p.name, "      "),
                    "    </part>\n"]
            for n, (oid, m) in enumerate(zip(mod_ids[p.mesh_id], d.modifiers), 1):
                cfg += [f'    <part id="{oid}" subtype="modifier_part">\n', _meta("name", f"zone-{n}", "      "),
                        _meta("wall_loops", str(m.wall_loops), "      "), "    </part>\n"]
            cfg.append("  </object>\n")
        if tower_id is not None:
            cfg += [f'  <object id="{tower_id}">\n', _meta("name", "tower", "    "), _meta("extruder", "1", "    "),
                    f'    <part id="{tower_mesh}" subtype="normal_part">\n', _meta("name", "tower", "      "),
                    "    </part>\n", "  </object>\n"]
        if len(parts) > 1:
            # Studio lists the copies in slice_info.config, the printer's list of objects it can skip,
            # only when they stand on a plate of the settings file (as cad-workshop's own file has them).
            cfg += ["  <plate>\n", _meta("plater_id", "1", "    "), _meta("plater_name", "", "    "),
                    _meta("locked", "false", "    ")]
            for rid in root_ids:
                cfg += ["    <model_instance>\n", _meta("object_id", str(rid), "      "),
                        _meta("instance_id", "0", "      "), _meta("identify_id", str(rid), "      "),
                        "    </model_instance>\n"]
            cfg.append("  </plate>\n")
        cfg.append("</config>\n")

        zout.writestr(_TYPES, _content_types(zin))
        zout.writestr("_rels/.rels", _rels(_MAIN))
        zout.writestr(_MAIN, "".join(root))
        zout.writestr("3D/_rels/3dmodel.model.rels", _rels(SUB_MODEL))
        zout.writestr("Metadata/model_settings.config", "".join(cfg))
