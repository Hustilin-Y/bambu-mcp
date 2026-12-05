"""Ready 3MF reading on big meshes: bounded memory, and the same numbers as a plain whole-tree
computation."""

from __future__ import annotations

import gc
import io
import json
import math
import tracemalloc
import xml.etree.ElementTree as ET
import zipfile

from bambu_mcp.jobs import ready_job_parts
from bambu_mcp.manifest import FilamentInfo
from bambu_mcp.readymade import (
    ReadyInfo,
    ReadyPlate,
    clean_3mf,
    paint_filaments,
    read_3mf,
)

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
_COLOURS = ["#FFFFFF", "#424379", "#792B36", "#000000"]


def _sphere(rings: int, segments: int, radius: float, paint_every: int, supports_every: int) -> str:
    """A closed UV sphere as a 3MF <object> body, with digits enough to look like a real export,
    colour paint on every ``paint_every``-th triangle and support paint on every
    ``supports_every``-th one (0: none)."""
    verts = [(0.0, 0.0, radius)]
    for r in range(1, rings):
        theta = math.pi * r / rings
        for s in range(segments):
            phi = 2 * math.pi * s / segments
            verts.append((
                radius * math.sin(theta) * math.cos(phi),
                radius * math.sin(theta) * math.sin(phi),
                radius * math.cos(theta),
            ))
    verts.append((0.0, 0.0, -radius))
    south = len(verts) - 1

    def ring(r: int, s: int) -> int:
        return 1 + (r - 1) * segments + s % segments

    tris = []
    for s in range(segments):
        tris.append((0, ring(1, s), ring(1, s + 1)))
    for r in range(1, rings - 1):
        for s in range(segments):
            a, b, c, d = ring(r, s), ring(r + 1, s), ring(r + 1, s + 1), ring(r, s + 1)
            tris.append((a, b, c))
            tris.append((a, c, d))
    for s in range(segments):
        tris.append((south, ring(rings - 1, s + 1), ring(rings - 1, s)))

    out = ["<mesh><vertices>"]
    out.extend(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>\n' for x, y, z in verts)
    out.append("</vertices><triangles>")
    for i, (a, b, c) in enumerate(tris):
        extra = ""
        if paint_every and i % paint_every == 0:
            extra += f' paint_color="{"481" if i % 2 else "8"}"'
        if supports_every and i % supports_every == 0:
            extra += ' paint_supports="4"'
        out.append(f'<triangle v1="{a}" v2="{b}" v3="{c}"{extra}/>\n')
    out.append("</triangles></mesh>")
    return "".join(out)


def _build(
    spheres: list[tuple[int, int, float]],
    instances: list[tuple[int, list[tuple[int, str]], str]],
    paint_every: int = 7,
    supports_every: int = 11,
    extruders: dict[int, int] | None = None,
) -> tuple[bytes, int]:
    """(3MF bytes, biggest uncompressed member). ``spheres``: one object file each (object id
    k + 1 in ``3D/Objects/object_<k+1>.model``). ``instances``: (main object id, [(mesh object
    id, component transform)], build item transform), all on one plate."""
    files = {}
    for k, (rings, segments, radius) in enumerate(spheres, 1):
        body = _sphere(rings, segments, radius, paint_every, supports_every)
        files[f"3D/Objects/object_{k}.model"] = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xmlns="{NS}"><resources>'
            f'<object id="{k}" type="model">{body}</object></resources><build/></model>'
        )
    objects, items, obj_settings = [], [], []
    extruders = extruders or {}
    for oid, comps, transform in instances:
        objects.append(
            f'<object id="{oid}" type="model"><components>'
            + "".join(
                f'<component p:path="/3D/Objects/object_{mid}.model" objectid="{mid}" transform="{t}"/>'
                for mid, t in comps
            )
            + "</components></object>"
        )
        items.append(f'<item objectid="{oid}" transform="{transform}"/>')
        parts = "".join(
            f'<part id="{mid}" subtype="normal_part"><metadata key="extruder" value="{extruders.get(mid, 1)}"/></part>'
            for mid, _ in comps
        )
        obj_settings.append(
            f'<object id="{oid}"><metadata key="name" value="ball {oid}"/>'
            f'<metadata key="extruder" value="1"/>{parts}</object>'
        )
    files["3D/3dmodel.model"] = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xmlns="{NS}" xmlns:p="{PROD}">'
        f'<resources>{"".join(objects)}</resources><build>{"".join(items)}</build></model>'
    )
    plate = "".join(
        f'<model_instance><metadata key="object_id" value="{oid}"/></model_instance>' for oid, _, _ in instances
    )
    files["Metadata/model_settings.config"] = (
        f'<?xml version="1.0" encoding="UTF-8"?><config>{"".join(obj_settings)}'
        f'<plate><metadata key="plater_id" value="1"/>{plate}</plate></config>'
    )
    files["Metadata/project_settings.config"] = json.dumps(
        {"filament_colour": _COLOURS, "filament_type": ["PLA"] * 4, "flush_volumes_matrix": ["0"] * 16}
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue(), max(len(t.encode()) for t in files.values())


_ROT = "0 1 0 -1 0 0 0 0 1 5 -3 2"  # 90 degrees about z, moved
_SCALE = "2 0 0 0 0.5 0 0 0 1.5 0 0 0"
_IDENTITY = "1 0 0 0 1 0 0 0 1 0 0 0"


def big_3mf() -> tuple[bytes, int]:
    """Four spheres of 37.5k triangles each (~2.8 MB of XML per object member), one of them used
    twice under different transforms: a big MakerWorld-like project."""
    spheres = [(76, 250, 20.0 + k) for k in range(4)]
    instances = [
        (101, [(1, _IDENTITY)], "1 0 0 0 1 0 0 0 1 50 50 0"),
        (102, [(2, _ROT)], "1 0 0 0 1 0 0 0 1 120 50 0"),
        (103, [(3, _SCALE), (1, _ROT)], "1 0 0 0 1 0 0 0 1 50 120 0"),
        (104, [(4, _IDENTITY)], "1 0 0 0 1 0 0 0 1 120 120 0"),
    ]
    return _build(spheres, instances)


# Peak traced allocations of one ready_job_parts call, as a multiple of the biggest uncompressed
# member (2.75 MB here). The whole-tree reader, parsing the file twice, peaked at ~22x (61 MB: an
# Element per vertex and triangle, then tuples per point); the streaming one peaks at ~1.8x
# (5 MB: compact arrays of every mesh, one instance's transformed points, the cleaned zip being
# written). 3x leaves room for Python versions without letting a tree back in.
PEAK_FACTOR = 3


def test_ready_job_parts_peak_memory_is_bounded():
    data, member = big_3mf()
    gc.collect()
    tracemalloc.start()
    try:
        manifest, clean = ready_job_parts(data, "balls.3mf")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert json.loads(manifest)["plates"][0]["objects"]
    assert zipfile.ZipFile(io.BytesIO(clean)).testzip() is None
    assert peak < PEAK_FACTOR * member, f"peak {peak / 1e6:.1f} MB for a {member / 1e6:.1f} MB member"


# -- the same numbers as a whole-tree computation ---------------------------------------------


def _numbers(text: str) -> list[float]:
    return [float(v) for v in text.split()]


def _reference(data: bytes) -> ReadyInfo:
    """What read_3mf must give for a ``_build`` file, computed the plain way: whole trees,
    a list of points per instance, every triangle's signed volume."""
    z = zipfile.ZipFile(io.BytesIO(data))
    core = f"{{{NS}}}"
    main = ET.fromstring(z.read("3D/3dmodel.model"))
    settings = ET.fromstring(z.read("Metadata/model_settings.config"))
    items = {i.get("objectid"): _numbers(i.get("transform")) for i in main.iter(core + "item")}

    def compose(outer, inner):
        rot = [sum(inner[r * 3 + k] * outer[k * 3 + c] for k in range(3)) for r in range(3) for c in range(3)]
        x, y, zz = inner[9:]
        return rot + [
            outer[0] * x + outer[3] * y + outer[6] * zz + outer[9],
            outer[1] * x + outer[4] * y + outer[7] * zz + outer[10],
            outer[2] * x + outer[5] * y + outer[8] * zz + outer[11],
        ]

    objects, used = [], set()
    for obj in main.iter(core + "object"):
        oid = obj.get("id")
        obj_set = next(o for o in settings.iter("object") if o.get("id") == oid)
        part_ext = {
            p.get("id"): int(p.find("metadata[@key='extruder']").get("value")) for p in obj_set.iter("part")
        }
        lo, hi, volume = [math.inf] * 3, [-math.inf] * 3, 0.0
        for comp in obj.iter(core + "component"):
            mid = comp.get("objectid")
            sub = ET.fromstring(z.read(comp.get(f"{{{PROD}}}path").lstrip("/")))
            mesh = sub.find(f"{core}resources/{core}object/{core}mesh")
            m = compose(items[oid], _numbers(comp.get("transform")))
            pts = []
            for v in mesh.iter(core + "vertex"):
                x, y, zz = float(v.get("x")), float(v.get("y")), float(v.get("z"))
                p = (
                    m[0] * x + m[3] * y + m[6] * zz + m[9],
                    m[1] * x + m[4] * y + m[7] * zz + m[10],
                    m[2] * x + m[5] * y + m[8] * zz + m[11],
                )
                pts.append(p)
                lo = [min(a, b) for a, b in zip(lo, p)]
                hi = [max(a, b) for a, b in zip(hi, p)]
            tris = list(mesh.iter(core + "triangle"))
            for t in tris:
                (x1, y1, z1), (x2, y2, z2), (x3, y3, z3) = (pts[int(t.get(k))] for k in ("v1", "v2", "v3"))
                volume += (x1 * (y2 * z3 - z2 * y3) - y1 * (x2 * z3 - z2 * x3) + z1 * (x2 * y3 - y2 * x3)) / 6
            codes = [t.get("paint_color") for t in tris if t.get("paint_color")]
            states = set().union(*(paint_filaments(c) for c in codes)) if codes else set()
            if len(codes) < len(tris):
                states.add(0)
            used |= {part_ext[mid] if s == 0 else s for s in states}
        objects.append({
            "name": f"ball {oid}",
            "bbox_mm": [round(h - lo_, 3) for h, lo_ in zip(hi, lo)],
            "volume_mm3": round(abs(volume), 3),
        })
    filaments = tuple(FilamentInfo(i, "PLA", _COLOURS[i - 1]) for i in sorted(used))
    return ReadyInfo((ReadyPlate(1, tuple(objects), tuple(sorted(used))),), filaments, len(_COLOURS))


def test_streamed_reading_matches_a_whole_tree_computation():
    """Small spheres, a mesh used by two objects under different transforms (rotation, scale,
    offset), a part on its own extruder and colour paint on a few triangles."""
    data, _ = _build(
        [(6, 9, 10.0), (5, 7, 4.5), (4, 5, 3.25)],
        [
            (11, [(1, _ROT)], "1 0 0 0 1 0 0 0 1 30 40 0"),
            (12, [(2, _SCALE), (1, "0.7 0 0.7 0 1 0 -0.7 0 0.7 1.5 2.5 -0.5")], "1 0 0 0 1 0 0 0 1 80 40 1"),
            (13, [(3, _IDENTITY)], "0 -1 0 1 0 0 0 0 1 60 90 0"),
        ],
        paint_every=4,
        supports_every=3,
        extruders={3: 4},
    )
    expected = _reference(data)
    assert {f.index for f in expected.filaments} == {1, 2, 4}  # paint 481: 1 and 2, part 3 on 4
    assert read_3mf(data) == expected
    assert read_3mf(clean_3mf(data)) == expected
