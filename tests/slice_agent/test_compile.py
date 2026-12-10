"""slice-agent compiles a part's work copy: seam paint, modifier boxes, copies, a cooling tower."""

import hashlib
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from bambu_mcp import readymade
from bambu_mcp.readymade import read_3mf
from slice_agent import app as app_mod
from slice_agent.compile import DirectiveError, parse_directive, write_work_copy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/: the shared role map fixture
from roles_fixtures import part

CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
PATH = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"
SUB = "3D/Objects/object_1.model"
OK = {"file_sha256": "a" * 64, "triangles": 12, "paint": {"enforce": [], "block": []}, "modifiers": [],
      "copies": 1, "tower": None}
BOX = {"min": [4, 4, 0], "max": [10, 10, 30], "wall_loops": 4}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def directive_for(src: Path, *, enforce=(), block=(), modifiers=(), copies=1, tower=None, triangles=12) -> dict:
    return {"file_sha256": sha(src), "triangles": triangles,
            "paint": {"enforce": [list(r) for r in enforce], "block": [list(r) for r in block]},
            "modifiers": list(modifiers), "copies": copies, "tower": tower}


def compiled(tmp_path: Path, **kw) -> Path:
    src, _, _ = part(tmp_path)
    dest = tmp_path / "c.3mf"
    write_work_copy(src, parse_directive(directive_for(src, **kw)), dest)
    return dest


def xml(path: Path, member: str) -> ET.Element:
    with zipfile.ZipFile(path) as z:
        return ET.fromstring(z.read(member))


def objects(root: ET.Element) -> dict[str, ET.Element]:
    return {o.get("id"): o for o in root.iter(CORE + "object")}


def triangles_of(path: Path, oid: str = "1") -> list[tuple]:
    obj = objects(xml(path, SUB))[oid]
    return [(t.get("v1"), t.get("v2"), t.get("v3"), t.get("paint_seam")) for t in obj.iter(CORE + "triangle")]


def bbox(path: Path, oid: str) -> tuple[list[float], list[float]]:
    pts = [[float(v.get(a)) for a in "xyz"] for v in objects(xml(path, SUB))[oid].iter(CORE + "vertex")]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


# -- parse_directive --------------------------------------------------------------------------------


def test_directive_parses_the_compiler_shape():
    d = parse_directive({**OK, "paint": {"enforce": [[10, 12]], "block": [[2, 10]]}, "modifiers": [BOX],
                         "copies": 2, "tower": {"size_mm": 15.0, "height_mm": 30}})
    assert d.file_sha256 == "a" * 64 and d.triangles == 12 and d.copies == 2
    assert d.paint.enforce == ((10, 12),) and d.paint.block == ((2, 10),)
    (m,) = d.modifiers
    assert m.min == (4.0, 4.0, 0.0) and m.max == (10.0, 10.0, 30.0) and m.wall_loops == 4
    assert d.tower is not None and d.tower.size_mm == 15.0 and d.tower.height_mm == 30.0
    plain = parse_directive({**OK, "triangles": None, "copies": 3})
    assert plain.triangles is None and plain.tower is None and plain.modifiers == ()


def test_directive_limits():
    box = dict(BOX)
    bad = [
        {"file_sha256": "x"},
        "not an object",
        {**OK, "file_sha256": "A" * 64},
        {**OK, "copies": 9}, {**OK, "copies": 0}, {**OK, "copies": True}, {**OK, "copies": 1.0},
        {**OK, "modifiers": [{**box, "wall_loops": 11}]},
        {**OK, "modifiers": [{**box, "wall_loops": 0}]},
        {**OK, "modifiers": [{**box, "min": [0, 0, float("nan")]}]},
        {**OK, "modifiers": [{**box, "max": [10, 10, 1001]}]},
        {**OK, "modifiers": [{**box, "min": [10, 4, 0]}]},  # empty along x
        {**OK, "modifiers": [{**box, "min": [4, 4]}]},
        {**OK, "modifiers": [{**box, "extra": 1}]},
        {**OK, "modifiers": [box] * 65},
        {**OK, "paint": {"enforce": [[4, 2]], "block": []}},
        {**OK, "paint": {"enforce": [[0, 13]], "block": []}},
        {**OK, "paint": {"enforce": [[-1, 2]], "block": []}},
        {**OK, "paint": {"enforce": [[0, 4]], "block": [[2, 6]]}},  # overlapping
        {**OK, "paint": {"enforce": [[i, i + 1] for i in range(13)], "block": []}},
        {**OK, "paint": {"enforce": []}},
        {**OK, "triangles": None, "paint": {"enforce": [[0, 2]], "block": []}},
        {**OK, "triangles": None, "modifiers": [box]},
        {**OK, "triangles": 0},
        {**OK, "tower": {"size_mm": 4, "height_mm": 10}},
        {**OK, "tower": {"size_mm": 15, "height_mm": 401}},
        {**OK, "tower": {"size_mm": 15}},
        {**OK, "unknown": 1},
    ]
    for raw in bad:
        with pytest.raises(DirectiveError):
            parse_directive(raw)


# -- write_work_copy --------------------------------------------------------------------------------


def test_paint_lands_on_the_ranges(tmp_path):
    out = compiled(tmp_path, enforce=[[10, 12]], block=[[2, 10]])
    tris = triangles_of(out)
    assert [t[3] for t in tris] == [None, None] + ["8"] * 8 + ["4", "4"]
    src_tris = [(t.get("v1"), t.get("v2"), t.get("v3")) for t in xml(tmp_path / "box.3mf", "3D/3dmodel.model")
                .iter(CORE + "triangle")]
    assert [t[:3] for t in tris] == src_tris  # the mesh itself is unchanged


def test_modifier_and_settings_config(tmp_path):
    out = compiled(tmp_path, modifiers=[BOX])
    sub = objects(xml(out, SUB))
    assert sorted(sub) == ["1", "2"]
    assert len(triangles_of(out, "2")) == 12
    assert bbox(out, "2") == ([4.0, 4.0, 0.0], [10.0, 10.0, 30.0])

    root = xml(out, "3D/3dmodel.model")
    meta = {m.get("name"): m.text for m in root.iter(CORE + "metadata")}
    assert meta["Application"] == "cad-workshop"
    (part_obj,) = [o for o in objects(root).values() if o.find(CORE + "components") is not None]
    comps = part_obj.findall(f"{CORE}components/{CORE}component")
    assert [(c.get("objectid"), c.get(PATH)) for c in comps] == [("1", "/" + SUB), ("2", "/" + SUB)]
    assert [i.get("objectid") for i in root.iter(CORE + "item")] == [part_obj.get("id")]

    cfg = xml(out, "Metadata/model_settings.config")
    (obj,) = cfg.findall("object")
    assert obj.get("id") == part_obj.get("id")
    assert {m.get("key"): m.get("value") for m in obj.findall("metadata")} == {"name": "box", "extruder": "1"}  # D1
    parts = {p.get("id"): (p.get("subtype"), {m.get("key"): m.get("value") for m in p.findall("metadata")})
             for p in obj.findall("part")}
    assert parts["1"] == ("normal_part", {"name": "box"})
    assert parts["2"][0] == "modifier_part" and parts["2"][1]["wall_loops"] == "4"
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert {"3D/_rels/3dmodel.model.rels", "_rels/.rels", "[Content_Types].xml"} <= names
        assert "/" + SUB in z.read("3D/_rels/3dmodel.model.rels").decode()
        assert 'Extension="config"' in z.read("[Content_Types].xml").decode()


def test_copies_and_tower(tmp_path):
    out = compiled(tmp_path, copies=3, tower={"size_mm": 15, "height_mm": 30})
    root = xml(out, "3D/3dmodel.model")
    objs = objects(root)
    items = [i.get("objectid") for i in root.iter(CORE + "item")]
    cfg = {o.get("id"): {m.get("key"): m.get("value") for m in o.findall("metadata")}
           for o in xml(out, "Metadata/model_settings.config").findall("object")}
    tower_id = next(oid for oid, meta in cfg.items() if meta["name"] == "tower")
    part_id = next(oid for oid, meta in cfg.items() if meta["name"] == "box")
    assert items == [part_id] * 3 + [tower_id]
    xs = [float(i.get("transform").split()[9]) for i in root.iter(CORE + "item")]
    assert xs[:3] == [0.0, 25.0, 50.0] and xs[3] >= 75.0  # the part is 20 mm wide, 5 mm apart
    (comp,) = objs[tower_id].findall(f"{CORE}components/{CORE}component")
    lo, hi = bbox(out, comp.get("objectid"))
    assert [h - lo_ for lo_, h in zip(lo, hi)] == [15.0, 15.0, 30.0] and lo[2] == 0.0
    assert triangles_of(out) and all(t[3] is None for t in triangles_of(out))


def test_wrong_file_or_triangle_count_is_refused(tmp_path):
    src, _, _ = part(tmp_path)
    dest = tmp_path / "c.3mf"
    wrong = {**directive_for(src), "file_sha256": "0" * 64}
    with pytest.raises(DirectiveError, match="not the uploaded file"):
        write_work_copy(src, parse_directive(wrong), dest)
    with pytest.raises(DirectiveError, match="triangles"):
        write_work_copy(src, parse_directive(directive_for(src, triangles=14)), dest)
    assert not dest.exists()  # nothing half-written is left to slice


def test_a_studio_project_or_odd_part_is_refused(tmp_path):
    src, _, _ = part(tmp_path)
    with zipfile.ZipFile(src) as z:
        model = z.read("3D/3dmodel.model").decode()
    second = '<object id="2" type="model"><mesh><vertices/><triangles/></mesh></object></resources>'
    for changed in (
        model.replace(">cad-workshop<", ">BambuStudio-02.08.02.61<"),
        model.replace("</resources>", second),
        '<!DOCTYPE m [<!ENTITY a "b">]>' + model.split("?>", 1)[1],
    ):
        odd = tmp_path / "odd.3mf"
        with zipfile.ZipFile(odd, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("3D/3dmodel.model", changed)
        with pytest.raises(DirectiveError):
            write_work_copy(odd, parse_directive({**OK, "file_sha256": sha(odd)}), tmp_path / "c.3mf")


def test_compiled_copy_reads_as_today(tmp_path):
    out = compiled(tmp_path, enforce=[[10, 12]], block=[[2, 10]], modifiers=[BOX])
    # read_3mf reads Studio projects only: give the copy the filament list and the plate a project has.
    with zipfile.ZipFile(out) as z:
        members = {n: z.read(n) for n in z.namelist()}
    cfg = members["Metadata/model_settings.config"].decode()
    oid = xml(out, "Metadata/model_settings.config").find("object").get("id")
    plate = f'<plate><model_instance><metadata key="object_id" value="{oid}"/></model_instance></plate>'
    members["Metadata/model_settings.config"] = cfg.replace("</config>", plate + "</config>").encode()
    members["Metadata/project_settings.config"] = json.dumps(
        {"filament_colour": ["#FFFFFF"], "filament_type": ["PLA"]}).encode()
    project = tmp_path / "project.3mf"
    with zipfile.ZipFile(project, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    info = read_3mf(project.read_bytes())
    (plate_info,) = info.plates
    (obj,) = plate_info.objects
    assert obj["name"] == "box"
    assert all(abs(a - b) < 0.01 for a, b in zip(obj["bbox_mm"], [20.0, 20.0, 30.0]))


def test_compile_subcommand(tmp_path, capsys):
    src, _, _ = part(tmp_path)
    directive = tmp_path / "d.json"
    directive.write_text(json.dumps(directive_for(src, enforce=[[10, 12]])), encoding="utf-8")
    out = tmp_path / "out.3mf"
    assert app_mod.main(["compile", str(src), str(directive), str(out)]) == 0
    assert [t[3] for t in triangles_of(out)][-2:] == ["4", "4"]
    directive.write_text(json.dumps({**OK, "copies": 9}), encoding="utf-8")
    assert app_mod.main(["compile", str(src), str(directive), str(tmp_path / "x.3mf")]) == 1
    assert "copies" in capsys.readouterr().err
    assert app_mod.main(["compile", str(src)]) == 2


def _with_model(tmp_path: Path, model: bytes, name: str = "odd.3mf") -> Path:
    odd = tmp_path / name
    with zipfile.ZipFile(odd, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("3D/3dmodel.model", model)
    return odd


def _model_text(tmp_path: Path) -> str:
    src, _, _ = part(tmp_path)
    with zipfile.ZipFile(src) as z:
        return z.read("3D/3dmodel.model").decode()


def _refused(src: Path, dest: Path, match: str, triangles=12) -> None:
    with pytest.raises(DirectiveError, match=match):
        write_work_copy(src, parse_directive({**OK, "file_sha256": sha(src), "triangles": triangles}), dest)
    assert not dest.exists()


def test_a_utf16_model_with_entities_is_refused(tmp_path):
    model = _model_text(tmp_path).split("?>", 1)[1]
    model = model.replace('name="box"', 'name="&a;"')
    text = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE m [<!ENTITY a "expanded">]>' + model
    _refused(_with_model(tmp_path, text.encode("utf-16")), tmp_path / "c.3mf", "UTF-8")


def test_the_model_size_is_capped(tmp_path, monkeypatch):
    src, _, _ = part(tmp_path)
    monkeypatch.setattr(readymade, "MAX_MEMBER_BYTES", 500)
    _refused(src, tmp_path / "c.3mf", "too big")


def test_more_triangles_than_the_directive_stop_the_read(tmp_path):
    model = _model_text(tmp_path)
    extra = '<triangle v1="0" v2="1" v3="2"/>' * 5000
    src = _with_model(tmp_path, model.replace("</triangles>", extra + "</triangles>").encode())
    _refused(src, tmp_path / "c.3mf", "more than 12 triangles")


def test_a_corrupt_member_is_not_a_readable_3mf(tmp_path, capsys):
    model = _model_text(tmp_path) + "<!-- " + "padding " * 2000 + "-->"
    src = _with_model(tmp_path, model.encode())
    with zipfile.ZipFile(src) as z:
        info = z.getinfo("3D/3dmodel.model")
    data = bytearray(src.read_bytes())
    start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
    for i in range(start + 20, start + info.compress_size - 20, 7):
        data[i] ^= 0x55
    src.write_bytes(bytes(data))
    _refused(src, tmp_path / "c.3mf", "not a readable 3MF")
    directive = tmp_path / "d.json"
    directive.write_text(json.dumps({**OK, "file_sha256": sha(src)}), encoding="utf-8")
    assert app_mod.main(["compile", str(src), str(directive), str(tmp_path / "x.3mf")]) == 1
    err = capsys.readouterr().err
    assert "not a readable 3MF" in err and "Traceback" not in err


def test_a_build_item_that_moves_the_part_is_refused(tmp_path):
    model = _model_text(tmp_path)
    moved = model.replace('<item objectid="1"/>', '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 10 0 0"/>')
    _refused(_with_model(tmp_path, moved.encode()), tmp_path / "c.3mf", "transform")
    same = model.replace('<item objectid="1"/>', '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
    src = _with_model(tmp_path, same.encode(), "same.3mf")
    write_work_copy(src, parse_directive({**OK, "file_sha256": sha(src)}), tmp_path / "c.3mf")
    assert (tmp_path / "c.3mf").is_file()


# -- a part with copies (cad-workshop COPIES): an object per copy, each painted and reinforced ---------


def _copies_src(tmp_path: Path, n: int) -> Path:
    from roles_fixtures import copies_part

    return copies_part(tmp_path, n)[0]


def _copies_compiled(tmp_path: Path, n: int, **kw) -> Path:
    src = _copies_src(tmp_path, n)
    dest = tmp_path / "c.3mf"
    write_work_copy(src, parse_directive(directive_for(src, **kw)), dest)
    return dest


def test_each_copy_gets_the_paint_and_the_modifiers(tmp_path):
    out = _copies_compiled(tmp_path, 3, enforce=[[10, 12]], block=[[2, 10]], modifiers=[BOX])
    root = xml(out, "3D/3dmodel.model")
    roots = objects(root)
    items = list(root.iter(CORE + "item"))
    assert len(items) == 3
    moves = [[float(v) for v in i.get("transform").split()] for i in items]
    assert moves == [[1, 0, 0, 0, 1, 0, 0, 0, 1, 30.0 * k, 50.0, 0] for k in (1, 2, 3)]  # placed as cad-workshop laid them
    cfg = {o.get("id"): o for o in xml(out, "Metadata/model_settings.config").findall("object")}
    seen_meshes = set()
    for k, item in enumerate(items, 1):
        comps = roots[item.get("objectid")].findall(f"{CORE}components/{CORE}component")
        mesh_id, mod_id = (c.get("objectid") for c in comps)
        seen_meshes.add(mesh_id)
        assert [t[3] for t in triangles_of(out, mesh_id)] == [None, None] + ["8"] * 8 + ["4", "4"]
        assert bbox(out, mod_id) == ([4.0, 4.0, 0.0], [10.0, 10.0, 30.0])   # in the copy's own coordinates
        obj = cfg[item.get("objectid")]
        assert {m.get("key"): m.get("value") for m in obj.findall("metadata")}["name"] == f"box #{k}"
        parts = {p.get("id"): p.get("subtype") for p in obj.findall("part")}
        assert parts == {mesh_id: "normal_part", mod_id: "modifier_part"}
    assert len(seen_meshes) == 3
    # Studio lists the objects in slice_info.config (the printer's skip list) only for objects on a plate.
    (plate,) = xml(out, "Metadata/model_settings.config").findall("plate")
    on_plate = [{m.get("key"): m.get("value") for m in inst.findall("metadata")}["object_id"]
                for inst in plate.findall("model_instance")]
    assert on_plate == [i.get("objectid") for i in items]


def test_copies_without_paint_keep_their_places(tmp_path):
    src = _copies_src(tmp_path, 2)
    dest = tmp_path / "c.3mf"
    write_work_copy(src, parse_directive({**OK, "file_sha256": sha(src), "triangles": None}), dest)
    items = list(xml(dest, "3D/3dmodel.model").iter(CORE + "item"))
    assert [float(i.get("transform").split()[9]) for i in items] == [30.0, 60.0]


def test_copies_refuse_compile_copies_and_a_tower(tmp_path):
    src = _copies_src(tmp_path, 2)
    for kw, match in (({"copies": 2}, "copies"), ({"tower": {"size_mm": 15, "height_mm": 30}}, "tower")):
        with pytest.raises(DirectiveError, match=match):
            write_work_copy(src, parse_directive(directive_for(src, **kw)), tmp_path / "c.3mf")
        assert not (tmp_path / "c.3mf").exists()


def test_copies_refuse_a_copy_that_differs_or_is_turned(tmp_path):
    src = _copies_src(tmp_path, 2)
    with zipfile.ZipFile(src) as z:
        model = z.read("3D/3dmodel.model").decode()
    last = model.rindex("</triangles>")
    longer = _with_model(tmp_path, model[:last] + '<triangle v1="0" v2="1" v3="2"/>' + model[last:], "longer.3mf")
    _refused(longer, tmp_path / "c.3mf", "triangles")
    turned = _with_model(tmp_path, model.replace('transform="1 0 0 0 1 0 0 0 1 60', 'transform="0 1 0 -1 0 0 0 0 1 60'),
                         "turned.3mf")
    _refused(turned, tmp_path / "c.3mf", "transform")
    unplaced = _with_model(tmp_path, model.replace('<item objectid="2"', '<item objectid="1"'), "unplaced.3mf")
    _refused(unplaced, tmp_path / "c.3mf", "item")
