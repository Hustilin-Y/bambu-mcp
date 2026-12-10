"""The role map sidecar of a cad-workshop part (`<name>.roles.json`) and facts from its 3MF.

cad-workshop writes the 3MF's triangles in role order, so each role is one `[start, end)` run of
triangle indices. `parse_sidecar` checks the sidecar against the job's manifest, `role_facts` derives a
few geometric facts from the 3MF in one streaming pass (never the whole model text, never a Python
object per triangle: bambu-service runs under a 200 MB memory limit, `MemoryMax` in deploy/bambu-service.service), `save` and `load` keep both
beside the job.
"""

from __future__ import annotations

import json
import math
import os
import xml.etree.ElementTree as ET
import zipfile
from array import array
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from bambu_mcp.manifest import Manifest
from bambu_mcp.readymade import ReadyError, _scan

ROLES = ("bed", "mating", "thread", "cosmetic", "hidden", "seam")
FITS = ("press", "slide", "free")
ZONE_ROLES = ("mating", "thread")
SIDECAR_MAX_BYTES = 2 * 1024 * 1024
MAX_ZONES_READ = 1000
SCHEMA = 1

ROLES_FILE = "roles.json"
FACTS_FILE = "roles-facts.json"

_MODEL = "3D/3dmodel.model"
_CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
_VERTEX, _TRIANGLE, _MESH, _COMPONENTS, _COMPONENT, _ITEM = (
    _CORE + t for t in ("vertex", "triangle", "mesh", "components", "component", "item"))

_FLAT = 0.99  # |n_z| of a face that lies flat (bed or top side)
_ON_PLANE_MM = 0.05  # how far from the bed or the top a flat face may sit and still count as on it
_SEAM_WALL = 0.5  # a seam triangle counts for the seam cover when |n_z| is below this
_COVER_STEP_MM = 0.01  # z resolution of the seam cover
_COVER_MAX_STEPS = 100_000


FIT_ROLES = ("mating", "thread")  # cad-workshop roles whose faces meet another part


def part_has_fits(manifest, load) -> bool:
    """A part (not a kit, not a calibration coupon) with mating or thread faces in its role map, or whose
    goal names fit. ``load`` reads the job's kept role map (``load(folder)``), called only when needed."""
    if manifest.kind == "kit" or getattr(manifest, "calibration", None) is not None:
        return False
    goal = (manifest.hints or {}).get("goal") if isinstance(manifest.hints, dict) else None
    goals = goal if isinstance(goal, (list, tuple)) else [goal]
    if "fit" in goals:
        return True
    if manifest.roles is None:
        return False
    loaded = load()
    if loaded is None:
        return False
    rm = loaded[0]
    return any(rm.ranges.get(role) for role in FIT_ROLES) or any(z.role in FIT_ROLES for z in rm.zones)


class RoleMapError(ValueError):
    """The role map or the model it describes is not usable. The message is safe to show."""


@dataclass(frozen=True)
class Zone:
    role: str
    fit: str | None
    lo: tuple[float, float, float]
    hi: tuple[float, float, float]
    touches_cosmetic: bool


@dataclass(frozen=True)
class RoleMap:
    triangles: int
    ranges: dict[str, tuple[int, int]]  # one [start, end) run per role present
    areas_mm2: dict[str, float]  # every role, summed from the faces
    zones: tuple[Zone, ...]


@dataclass(frozen=True)
class RoleFacts:
    height_mm: float
    cosmetic_share: float
    seam_cover: float
    cosmetic_bed_mm2: float
    cosmetic_top_mm2: float
    cosmetic_topmost_mm2: float


# -- the sidecar ------------------------------------------------------------------------------

def _int(value: Any, what: str, low: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise RoleMapError(f"role map {what} must be an integer of at least {low}")
    return value


def _num(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RoleMapError(f"role map {what} must be a finite number")
    return float(value)


def _point(value: Any, what: str) -> tuple[float, float, float]:
    if not isinstance(value, list) or len(value) != 3:
        raise RoleMapError(f"role map {what} must be three numbers")
    x, y, z = (_num(v, what) for v in value)
    return x, y, z


def _fit(value: Any) -> str | None:
    if value is not None and value not in FITS:
        raise RoleMapError(f"role map fit must be one of {', '.join(FITS)} or null")
    return value


def _zone(raw: Any) -> Zone:
    if not isinstance(raw, dict):
        raise RoleMapError("role map zone must be an object")
    role = raw.get("role")
    if role not in ZONE_ROLES:
        raise RoleMapError(f"role map zone role must be one of {', '.join(ZONE_ROLES)}")
    box = raw.get("bbox_mm")
    if not isinstance(box, list) or len(box) != 2:
        raise RoleMapError("role map zone bbox_mm must be two points")
    lo, hi = _point(box[0], "zone bbox_mm"), _point(box[1], "zone bbox_mm")
    if any(a > b for a, b in zip(lo, hi)):
        raise RoleMapError("role map zone bbox_mm must run from the low corner to the high corner")
    touches = raw.get("touches_cosmetic")
    if not isinstance(touches, bool):
        raise RoleMapError("role map zone touches_cosmetic must be true or false")
    return Zone(role, _fit(raw.get("fit")), lo, hi, touches)


def _build(doc: dict) -> RoleMap:
    """The RoleMap of a sidecar document, structure only (the manifest checks come before)."""
    if doc.get("schema") != SCHEMA or isinstance(doc.get("schema"), bool):
        raise RoleMapError(f"unsupported role map schema {doc.get('schema')!r}, this service reads schema {SCHEMA}")
    triangles = _int(doc.get("triangles"), "triangles", 1)
    faces = doc.get("faces")
    if not isinstance(faces, list) or not faces:
        raise RoleMapError("role map faces must be a non-empty list")
    ranges: dict[str, tuple[int, int]] = {}
    areas = {role: 0.0 for role in ROLES}
    at, last_rank, last_face = 0, -1, -1
    for raw in faces:
        if not isinstance(raw, dict):
            raise RoleMapError("role map face must be an object")
        start, end = _int(raw.get("start"), "face start"), _int(raw.get("end"), "face end")
        face = _int(raw.get("face"), "face index")
        role = raw.get("role")
        if role not in ROLES:
            raise RoleMapError(f"role map face role must be one of {', '.join(ROLES)}")
        _fit(raw.get("fit"))
        area = _num(raw.get("area_mm2"), "face area_mm2")
        if area < 0:
            raise RoleMapError("role map face area_mm2 must not be negative")
        if start != at or end <= start or end > triangles:
            raise RoleMapError("role map faces must cover the triangles in order, without gap or overlap")
        rank = ROLES.index(role)
        if rank < last_rank or (rank == last_rank and face <= last_face):
            raise RoleMapError("role map faces must be in role order, then by face index")
        last_rank, last_face, at = rank, face, end
        ranges[role] = (ranges[role][0], end) if role in ranges else (start, end)
        areas[role] += area
    if at != triangles:
        raise RoleMapError("role map faces must cover all triangles")
    raw_zones = doc.get("zones", [])
    if not isinstance(raw_zones, list) or len(raw_zones) > MAX_ZONES_READ:
        raise RoleMapError(f"role map zones must be a list of at most {MAX_ZONES_READ}")
    return RoleMap(triangles, ranges, areas, tuple(_zone(z) for z in raw_zones))


def _document(data: bytes) -> dict:
    if len(data) > SIDECAR_MAX_BYTES:
        raise RoleMapError(f"role map is larger than {SIDECAR_MAX_BYTES // 1024} KiB")
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise RoleMapError("role map is not UTF-8 JSON") from None
    if not isinstance(doc, dict):
        raise RoleMapError("role map must be a JSON object")
    return doc


def parse_sidecar(data: bytes, manifest: Manifest) -> RoleMap:
    doc = _document(data)
    if doc.get("file") != manifest.file or doc.get("file_sha256") != manifest.file_sha256:
        raise RoleMapError("the role map is from another build than the manifest's file")
    return _build(doc)


# -- facts from the 3MF -----------------------------------------------------------------------

_IDENTITY = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def _identity(transform: str | None, *, move: bool = False) -> bool:
    """Whether a build item's ``transform`` leaves the part where cad-workshop wrote it: none or the
    identity matrix (the rule of slice_agent's ``compile._check_item``). ``move``: a translation is
    allowed too (each copy of a part with copies is moved to its place, never turned)."""
    if transform is None:
        return True
    try:
        values = [float(v) for v in transform.split()]
    except ValueError:
        return False
    if move and len(values) == 12 and all(math.isfinite(v) for v in values[9:]):
        return values[:9] == _IDENTITY[:9]
    return values == _IDENTITY


class _FactsReader:
    """Feeds on the model's chunks (see `readymade._scan`): vertices go into three arrays, each
    triangle is measured as it streams and dropped, every element leaves the tree as it ends."""

    def __init__(self, rm: RoleMap, copies: int = 1) -> None:
        self.rm, self.copies = rm, copies
        self.copy_vertices = self.copy_triangles = 0  # of the copy being read past the first
        self.runs = sorted((start, end, role) for role, (start, end) in rm.ranges.items())
        self.run = 0
        self.xs, self.ys, self.zs = array("d"), array("d"), array("d")
        self.parser = ET.XMLPullParser(events=("start", "end"))
        self.stack: list[ET.Element] = []
        self.broken = False
        self.meshes = 0
        self.count = 0
        self.height = 0.0
        self.total = self.cosmetic = 0.0
        self.bed = self.top = self.topmost = 0.0
        self.cover = bytearray()
        self.step = _COVER_STEP_MM

    def feed(self, data: bytes) -> None:
        if self.broken or not data:
            return
        try:
            self.parser.feed(data)
            self._drain()
        except ET.ParseError:
            self.broken = True

    def close(self) -> None:
        if not self.broken:
            try:
                self.parser.close()
                self._drain()
            except ET.ParseError:
                self.broken = True
        if self.broken:
            raise RoleMapError(f"{_MODEL} is not XML")

    def _drain(self) -> None:
        for event, elem in self.parser.read_events():
            if event == "start":
                self.stack.append(elem)
                self._start(elem)
            else:
                self.stack.pop()
                if self.stack:
                    # One child of the parent goes per ended child, so the tree stays small. The
                    # parser runs ahead of the events read here, so the last child may be a later
                    # sibling, not this element: the queued events still hold that sibling, and its
                    # start and end are still seen (each child is removed once, the count matches).
                    del self.stack[-1][-1]

    def _start(self, elem: ET.Element) -> None:
        tag = elem.tag
        if tag == _VERTEX:
            self._vertex(elem) if self.meshes <= 1 else self._copy_vertex()
        elif tag == _TRIANGLE:
            self._triangle(elem) if self.meshes <= 1 else self._copy_triangle(elem)
        elif tag in (_COMPONENTS, _COMPONENT):
            raise RoleMapError("the model has components: roles need one plain mesh")
        elif tag == _MESH:
            self._end_copy()
            self.meshes += 1
            if self.meshes > self.copies:
                if self.copies == 1:
                    raise RoleMapError("the model has more than one mesh: roles need exactly one")
                raise RoleMapError(f"the model has more meshes than the manifest's {self.copies} copies")
        elif tag == _ITEM and not _identity(elem.get("transform"), move=self.copies > 1):
            raise RoleMapError("the model's build item is transformed: roles need the part as written")

    def _copy_vertex(self) -> None:
        """A vertex of a copy past the first: only counted, the first copy stands for all."""
        if self.copy_triangles:
            raise RoleMapError("the model lists a vertex after its triangles")
        self.copy_vertices += 1

    def _copy_triangle(self, elem: ET.Element) -> None:
        self.copy_triangles += 1
        if self.copy_triangles > self.rm.triangles:
            raise RoleMapError(f"a copy has more triangles than the role map's {self.rm.triangles}")
        try:
            ids = [int(elem.get(a, -1)) for a in ("v1", "v2", "v3")]
        except ValueError:
            raise RoleMapError("the model has a triangle that is not a vertex index") from None
        if any(not 0 <= i < self.copy_vertices for i in ids):
            raise RoleMapError("the model has a triangle with a vertex index out of range")

    def _end_copy(self) -> None:
        """Check the copy read so far (past the first) has the role map's triangles, then start the next."""
        if self.meshes > 1 and self.copy_triangles != self.rm.triangles:
            raise RoleMapError(f"a copy has {self.copy_triangles} triangles, the role map {self.rm.triangles}")
        self.copy_vertices = self.copy_triangles = 0

    def _vertex(self, elem: ET.Element) -> None:
        if self.count:
            raise RoleMapError("the model lists a vertex after its triangles")
        try:
            x, y, z = (float(elem.get(a, 0)) for a in "xyz")
        except ValueError:
            raise RoleMapError("the model has a vertex that is not a number") from None
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise RoleMapError("the model has a vertex that is not finite")
        self.xs.append(x)
        self.ys.append(y)
        self.zs.append(z)

    def _begin_triangles(self) -> None:
        self.height = max(self.zs, default=0.0)
        steps = min(max(math.ceil(self.height / _COVER_STEP_MM), 1), _COVER_MAX_STEPS)
        self.step = self.height / steps if self.height > 0 else _COVER_STEP_MM
        self.cover = bytearray(steps)

    def _triangle(self, elem: ET.Element) -> None:
        if self.count == 0:
            self._begin_triangles()
        index = self.count
        if index >= self.rm.triangles:
            raise RoleMapError(f"the model has more triangles than the role map's {self.rm.triangles}")
        self.count += 1
        try:
            ids = [int(elem.get(a, -1)) for a in ("v1", "v2", "v3")]
        except ValueError:
            raise RoleMapError("the model has a triangle that is not a vertex index") from None
        n = len(self.zs)
        if any(not 0 <= i < n for i in ids):
            raise RoleMapError("the model has a triangle with a vertex index out of range")
        while self.run < len(self.runs) and index >= self.runs[self.run][1]:
            self.run += 1
        role = self.runs[self.run][2]
        a, b, c = ids
        ux, uy, uz = self.xs[b] - self.xs[a], self.ys[b] - self.ys[a], self.zs[b] - self.zs[a]
        vx, vy, vz = self.xs[c] - self.xs[a], self.ys[c] - self.ys[a], self.zs[c] - self.zs[a]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        twice = math.sqrt(nx * nx + ny * ny + nz * nz)
        area = twice / 2
        self.total += area
        if area <= 1e-12:
            return
        nz /= twice
        z0, z1, z2 = self.zs[a], self.zs[b], self.zs[c]
        if role == "cosmetic":
            self.cosmetic += area
            if nz < -_FLAT and max(z0, z1, z2) <= _ON_PLANE_MM:
                self.bed += area
            if nz > _FLAT:
                self.top += area
                if min(z0, z1, z2) >= self.height - _ON_PLANE_MM:
                    self.topmost += area
        elif role == "seam" and abs(nz) < _SEAM_WALL and self.height > 0:
            lo = max(math.floor(min(z0, z1, z2) / self.step + 1e-6), 0)
            hi = min(math.ceil(max(z0, z1, z2) / self.step - 1e-6), len(self.cover))
            if hi > lo:
                self.cover[lo:hi] = b"\x01" * (hi - lo)

    def facts(self) -> RoleFacts:
        if self.count != self.rm.triangles:
            raise RoleMapError(f"the model has {self.count} triangles, the role map {self.rm.triangles}")
        self._end_copy()
        if self.copies > 1 and self.meshes != self.copies:
            raise RoleMapError(f"the model has {self.meshes} meshes for the manifest's {self.copies} copies")
        covered = sum(self.cover) * self.step
        return RoleFacts(
            height_mm=self.height,
            cosmetic_share=self.cosmetic / self.total if self.total > 0 else 0.0,
            seam_cover=min(covered / self.height, 1.0) if self.height > 0 else 0.0,
            cosmetic_bed_mm2=self.bed,
            cosmetic_top_mm2=self.top,
            cosmetic_topmost_mm2=self.topmost,
        )


def role_facts(model_3mf: Path, rm: RoleMap, copies: int = 1) -> RoleFacts:
    """Height, cosmetic share, seam cover and the cosmetic areas on the bed and on top, in one pass.

    Raises RoleMapError for a model with components, more than one mesh, or a triangle count other
    than the role map's. The seam cover is on a z grid of 0.01 mm (coarser above 1000 mm of height).
    ``copies`` (the manifest's): the model holds that many meshes, one per copy, each with the role
    map's triangle count and its build item only moved; the facts are the first copy's (one copy's).
    """
    reader = _FactsReader(rm, copies)
    try:
        with zipfile.ZipFile(model_3mf) as z:
            _scan(z, _MODEL, reader)
    except ReadyError as exc:
        raise RoleMapError(str(exc)) from None
    except (zipfile.BadZipFile, OSError):
        raise RoleMapError("the 3MF cannot be opened as an archive") from None
    return reader.facts()


# -- keeping it with the job ------------------------------------------------------------------

def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save(folder: Path, sidecar: bytes, facts: RoleFacts) -> None:
    """The sidecar bytes as they are and the facts as JSON, each replaced atomically."""
    folder.mkdir(parents=True, exist_ok=True)
    _write(folder / ROLES_FILE, sidecar)
    _write(folder / FACTS_FILE, json.dumps(asdict(facts), indent=1, sort_keys=True).encode("utf-8"))


def load(folder: Path) -> tuple[RoleMap, RoleFacts] | None:
    """What `save` kept, or None when it is absent or unreadable. Never raises."""
    try:
        rm = _build(_document((folder / ROLES_FILE).read_bytes()))
        raw = json.loads((folder / FACTS_FILE).read_text(encoding="utf-8"))
        names = RoleFacts.__dataclass_fields__
        if not isinstance(raw, dict) or set(raw) != set(names):
            return None
        return rm, RoleFacts(**{k: _num(raw[k], k) for k in names})
    except (OSError, ValueError, RecursionError):
        return None
