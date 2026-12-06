"""A small cad-workshop style part (core 3MF plus role map sidecar), shared by the role map tests."""

import hashlib
import json
import zipfile
from pathlib import Path

ROLES = ("bed", "mating", "thread", "cosmetic", "hidden", "seam")

_MANIFEST = Path(__file__).parent / "fixtures" / "manifest" / "part.print.json"
_VERTS = [(0, 0, 0), (20, 0, 0), (20, 20, 0), (0, 20, 0), (0, 0, 30), (20, 0, 30), (20, 20, 30), (0, 20, 30)]
# face index -> (name, outward triangles). A 20 x 20 x 30 box: faces are 400 or 600 mm2.
_FACES = {
    0: ("bottom", [(0, 2, 1), (0, 3, 2)]),
    1: ("top", [(4, 5, 6), (4, 6, 7)]),
    2: ("-y", [(0, 1, 5), (0, 5, 4)]),
    3: ("+x", [(1, 2, 6), (1, 6, 5)]),
    4: ("+y", [(2, 3, 7), (2, 7, 6)]),
    5: ("-x", [(3, 0, 4), (3, 4, 7)]),
}
_AREA = {0: 400.0, 1: 400.0, 2: 600.0, 3: 600.0, 4: 600.0, 5: 600.0}

_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
    'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
    "</Relationships>"
)


def part(tmp: Path, *, seam_side: bool = True, cosmetic_bottom: bool = False) -> tuple[Path, bytes, dict]:
    """(3MF path, sidecar bytes, manifest dict) of a 20 x 20 x 30 box, triangles in role order.

    The bottom is `bed` (`cosmetic` with `cosmetic_bottom`), the -Y side `seam` (`cosmetic` without
    `seam_side`), the rest `cosmetic`. The manifest has no `roles` key.
    """
    role_of = {0: "cosmetic" if cosmetic_bottom else "bed", 1: "cosmetic", 2: "seam" if seam_side else "cosmetic",
               3: "cosmetic", 4: "cosmetic", 5: "cosmetic"}
    order = sorted(_FACES, key=lambda f: (ROLES.index(role_of[f]), f))
    tris = [t for f in order for t in _FACES[f][1]]
    verts = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in _VERTS)
    body = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        '<metadata name="Application">cad-workshop</metadata>'
        f'<resources><object id="1" name="box" type="model"><mesh><vertices>{verts}</vertices>'
        f'<triangles>{body}</triangles></mesh></object></resources><build><item objectid="1"/></build></model>'
    )
    path = tmp / "box.3mf"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("3D/3dmodel.model", xml)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()

    faces = []
    areas = {role: 0.0 for role in ROLES}
    start = 0
    for f in order:
        end = start + len(_FACES[f][1])
        faces.append({"face": f, "start": start, "end": end, "role": role_of[f], "fit": None,
                      "area_mm2": _AREA[f], "reason": f"{_FACES[f][0]} side"})
        areas[role_of[f]] += _AREA[f]
        start = end
    sidecar = json.dumps({
        "schema": 1, "file": "box.3mf", "file_sha256": sha, "triangles": len(tris), "faces": faces,
        "areas_mm2": areas,
        "zones": [{"role": "mating", "fit": "press", "bbox_mm": [[4, 4, 0], [10, 10, 30]], "touches_cosmetic": False}],
        "notes": [],
    }, indent=1, sort_keys=True, ensure_ascii=False).encode("utf-8")

    manifest = json.loads(_MANIFEST.read_text(encoding="utf-8"))
    manifest.update(name="box", file="box.3mf", file_sha256=sha)
    manifest.pop("roles", None)
    return path, sidecar, manifest
