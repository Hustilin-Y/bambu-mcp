"""Ready 3MF files (MakerWorld and the like): reading, refusing, cleaning, manifest."""

from __future__ import annotations

import hashlib
import io
import json
import struct
import zipfile
import zlib

import pytest

from bambu_mcp.manifest import FilamentInfo, is_multi, parse_manifest
from bambu_mcp.readymade import (
    DENSITY,
    ReadyError,
    clean_3mf,
    manifest_for,
    paint_filaments,
    read_3mf,
)

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"

# A 10 x 10 x 2 mm box as 8 vertices and 12 triangles (outward normals).
_V = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0), (0, 0, 2), (10, 0, 2), (10, 10, 2), (0, 10, 2)]
_T = [
    (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
    (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
]


def _mesh(paint: dict[int, str] | None = None, extra_attr: str = "") -> str:
    verts = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in _V)
    tris = []
    for i, (a, b, c) in enumerate(_T):
        p = f' paint_color="{paint[i]}"' if paint and i in paint else ""
        tris.append(f'<triangle v1="{a}" v2="{b}" v3="{c}"{p}{extra_attr}/>')
    return f"<mesh><vertices>{verts}</vertices><triangles>{''.join(tris)}</triangles></mesh>"


def build_3mf(
    *,
    colours: tuple[str, ...] = ("#FFFFFF", "#424379", "#792B36", "#000000"),
    types: tuple[str, ...] = ("PLA", "PLA", "PLA", "PLA"),
    object_extruder: int = 3,
    part_extruder: int | None = None,
    paint: dict[int, str] | None = None,
    plates: tuple[tuple[int, ...], ...] = ((2,),),
    custom_gcode: str | None = None,
    layer_ranges: str = "",
    object_meta: str = "",
    extra_attr: str = "",
    settings_extra: dict | None = None,
    doctype: bool = False,
) -> bytes:
    """A minimal Bambu Studio project: object 2 with one part (object 1 in object_1.model)."""
    sub = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<model unit="millimeter" xmlns="{NS}"><resources>'
        f'<object id="1" type="model">{_mesh(paint, extra_attr)}</object>'
        f"</resources><build/></model>"
    )
    if doctype:
        sub = sub.replace("<model", '<!DOCTYPE m [<!ENTITY a "aaaa">]><model', 1)
    items = "".join(
        f'<item objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 {20 * oid} 0 0"/>' for p in plates for oid in p
    )
    objects = "".join(
        f'<object id="{oid}" type="model"><components>'
        f'<component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
        f"</components></object>"
        for oid in sorted({o for p in plates for o in p})
    )
    main = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<model unit="millimeter" xmlns="{NS}" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06">'
        f"<resources>{objects}</resources><build>{items}</build></model>"
    )
    part_meta = f'<metadata key="extruder" value="{part_extruder}"/>' if part_extruder else ""
    obj_settings = "".join(
        f'<object id="{oid}"><metadata key="name" value="paw {oid}"/>'
        f'<metadata key="extruder" value="{object_extruder}"/>{object_meta}'
        f'<part id="1" subtype="normal_part"><metadata key="name" value="paw.stl"/>'
        f'<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>'
        f'<metadata key="wall_loops" value="5"/>{part_meta}</part>{layer_ranges}</object>'
        for oid in sorted({o for p in plates for o in p})
    )
    plate_xml = "".join(
        f'<plate><metadata key="plater_id" value="{n}"/>'
        + "".join(f'<model_instance><metadata key="object_id" value="{oid}"/></model_instance>' for oid in p)
        + "</plate>"
        for n, p in enumerate(plates, 1)
    )
    settings = f'<?xml version="1.0" encoding="UTF-8"?><config>{obj_settings}{plate_xml}</config>'
    project = {
        "filament_colour": list(colours),
        "filament_type": list(types),
        "flush_volumes_matrix": ["0"] * (len(colours) ** 2),
        "flush_volumes_vector": ["140"] * (2 * len(colours)),
        "wall_loops": "5",
        **(settings_extra or {}),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("3D/3dmodel.model", main)
        z.writestr("3D/Objects/object_1.model", sub)
        z.writestr("Metadata/model_settings.config", settings)
        z.writestr("Metadata/project_settings.config", json.dumps(project))
        z.writestr("Metadata/plate_1.png", b"\x89PNG fake")
        if custom_gcode is not None:
            z.writestr("Metadata/custom_gcode_per_layer.xml", custom_gcode)
    return buf.getvalue()


def _with_extra_member(data: bytes, name: str, text: str) -> bytes:
    """``data`` with one more member, whatever is in it already."""
    buf = io.BytesIO(data)
    with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, text)
    return buf.getvalue()


# -- paint decoding ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "code, states",
    [
        ("4", {1}),
        ("8", {2}),
        ("0C", {3}),
        ("1C", {4}),
        # split into 2 (nibble 1 at the end): children "8" and "4"
        ("481", {1, 2}),
        # split into 4: four unpainted children
        ("00003", {0}),
    ],
)
def test_paint_filaments_known_codes(code, states):
    assert paint_filaments(code) == states


def test_paint_filaments_paw_codes():
    """Two codes from the dog-paw ornament: read from the end, '3' splits in 4, '6' in 3 ...;
    the leaves are unpainted (0) or filament 1, never another filament."""
    assert paint_filaments("004006003003") <= {0, 1}
    assert paint_filaments("0000C0CA20C0CA0000C0CA20C0CA00C00C00600C560C00200A23") <= {0, 1, 2, 3}


def test_paint_filaments_rejects_garbage():
    with pytest.raises(ReadyError):
        paint_filaments("zz")
    with pytest.raises(ReadyError):
        paint_filaments("3")  # a split with no children


# -- reading --------------------------------------------------------------------------


def test_read_paw_like():
    info = read_3mf(build_3mf(object_extruder=3, paint={0: "4", 1: "4", 2: "0C"}))
    assert info.declared == 4
    assert info.filaments == (FilamentInfo(1, "PLA", "#FFFFFF"), FilamentInfo(3, "PLA", "#792B36"))
    (plate,) = info.plates
    assert plate.index == 1 and plate.filaments == (1, 3)
    (obj,) = plate.objects
    assert obj["name"] == "paw 2"
    assert obj["bbox_mm"] == [10.0, 10.0, 2.0]
    assert obj["volume_mm3"] == pytest.approx(200.0)


def test_part_extruder_wins_over_object():
    info = read_3mf(build_3mf(object_extruder=3, part_extruder=2))
    assert [f.index for f in info.filaments] == [2]


def test_unpainted_state_is_the_part_filament():
    info = read_3mf(build_3mf(object_extruder=2, paint={0: "00003"}))
    assert [f.index for f in info.filaments] == [2]


def test_unused_declared_left_out():
    info = read_3mf(build_3mf(object_extruder=1))
    assert info.declared == 4
    assert [f.index for f in info.filaments] == [1]


def test_per_plate_filaments():
    data = build_3mf(plates=((2,), (3,)), object_extruder=1)
    info = read_3mf(data)
    assert [p.index for p in info.plates] == [1, 2]
    assert all(p.filaments == (1,) for p in info.plates)


@pytest.mark.parametrize(
    "kwargs, words",
    [
        (
            {"custom_gcode": '<custom_gcodes_per_layer><plate><layer top_z="1.4" type="2" extruder="2"/></plate></custom_gcodes_per_layer>'},
            "смена цвета по высоте",
        ),
        (
            {"custom_gcode": '<custom_gcodes_per_layer><plate><layer top_z="1.4" type="0" extruder="1"/></plate></custom_gcodes_per_layer>'},
            "смена цвета по высоте",
        ),
        (
            {"layer_ranges": '<layer_config_ranges><range min_z="0" max_z="1"><option opt_key="extruder">2</option></range></layer_config_ranges>'},
            "диапазон высот",
        ),
        ({"plates": ()}, "столов"),
        ({"doctype": True}, "DOCTYPE"),
        ({"object_extruder": 9}, "филамент 9"),
    ],
)
def test_refusals(kwargs, words):
    with pytest.raises(ReadyError) as e:
        read_3mf(build_3mf(**kwargs))
    assert words in e.value.text


def _patched(member: str, old: str, new: str) -> bytes:
    """``build_3mf`` with ``old`` replaced by ``new`` in one member."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(build_3mf())) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == member:
                assert old.encode() in data
                data = data.replace(old.encode(), new.encode())
            dst.writestr(info, data)
    return out.getvalue()


@pytest.mark.parametrize(
    "member, old, new",
    [
        ("3D/3dmodel.model", 'transform="1 0 0 0 1 0 0 0 1 40 0 0"', 'transform="1 0 0 0 1 0 0 0 1 4O 0 0"'),
        ("3D/3dmodel.model", 'transform="1 0 0 0 1 0 0 0 1 40 0 0"', 'transform="1 0 0 0 1 0 0 0 1 nan 0 0"'),
        ("3D/3dmodel.model", 'transform="1 0 0 0 1 0 0 0 1 0 0 0"', 'transform="1 0 0 0 1 0 0 0 1 x 0 0"'),
        ("3D/Objects/object_1.model", 'x="10"', 'x="1O"'),
        ("3D/Objects/object_1.model", 'v1="0"', 'v1="O"'),
        ("Metadata/model_settings.config", '<metadata key="plater_id" value="1"/>', '<metadata key="plater_id" value="one"/>'),
        ("Metadata/model_settings.config", '<metadata key="extruder" value="3"/>', '<metadata key="extruder" value="three"/>'),
    ],
)
def test_bad_numbers_are_ready_errors(member, old, new):
    """A malformed number anywhere in the file is a ReadyError (a clear refusal), never a bare ValueError."""
    with pytest.raises(ReadyError) as e:
        read_3mf(_patched(member, old, new))
    assert e.value.text and str(e.value)


@pytest.mark.parametrize("kind", ["3", "4"])
def test_refuses_custom_layer_gcode(kind):
    gcode = f'<custom_gcodes_per_layer><plate><layer top_z="1.4" type="{kind}" extruder="1" extra="M104 S300"/></plate></custom_gcodes_per_layer>'
    with pytest.raises(ReadyError) as e:
        read_3mf(build_3mf(custom_gcode=gcode))
    assert "G-code" in e.value.text


def test_pause_layer_is_fine():
    gcode = '<custom_gcodes_per_layer><plate><layer top_z="1.4" type="1" extruder="1"/></plate></custom_gcodes_per_layer>'
    assert read_3mf(build_3mf(custom_gcode=gcode)).filaments


OWN_GCODE = '<custom_gcodes_per_layer><plate><layer top_z="1" type="4" extra="M104 S300"/></plate></custom_gcodes_per_layer>'


# Bambu Studio finds a member whatever the case and slashes of its name (checked with its CLI, 2026-12-24).
@pytest.mark.parametrize(
    "name",
    [
        "Metadata/Custom_gcode_per_layer.xml",
        "METADATA/CUSTOM_GCODE_PER_LAYER.XML",
        "/Metadata/custom_gcode_per_layer.xml",
        "Metadata//custom_gcode_per_layer.xml",
        "./Metadata/custom_gcode_per_layer.xml",
        "metadata/project_settings.config",
        "Metadata/Model_Settings.config",
        "3d/3dmodel.model",
        "3D/Objects/extra.MODEL",
    ],
)
def test_refuses_a_known_member_spelled_another_way(name):
    with pytest.raises(ReadyError) as exc:
        clean_3mf(_with_extra_member(build_3mf(), name, OWN_GCODE))
    assert "именем" in exc.value.text


def test_refuses_a_known_member_with_backslashes():
    # Patched in the bytes: zipfile writes "/" for a backslash on Windows.
    data = _with_extra_member(build_3mf(), "Metadata/Custom_gcode_per_layer.xml", OWN_GCODE)
    data = data.replace(b"Metadata/Custom_gcode_per_layer.xml", b"Metadata\\Custom_gcode_per_layer.xml")
    with pytest.raises(ReadyError):
        clean_3mf(data)


@pytest.mark.filterwarnings("ignore:Duplicate name")
@pytest.mark.parametrize("names", [("Metadata/a.txt", "Metadata/a.txt"), ("Metadata/a.txt", "metadata/A.txt")])
def test_refuses_two_members_with_one_name(names):
    data = build_3mf()
    for name in names:
        data = _with_extra_member(data, name, "x")
    with pytest.raises(ReadyError) as exc:
        clean_3mf(data)
    assert "именем" in exc.value.text


def test_clean_drops_the_zip_extra_fields():
    """An extra field can carry a second name for the member (Info-ZIP Unicode Path, 0x7075). Python
    ignores one with a wrong CRC, another reader may not."""
    other = b"Metadata/custom_gcode_per_layer.xml"
    info = zipfile.ZipInfo("Metadata/note.txt")
    body = b"\x01" + struct.pack("<I", zlib.crc32(b"Metadata/note.txt") ^ 1) + other
    info.extra = struct.pack("<HH", 0x7075, len(body)) + body
    buf = io.BytesIO(build_3mf())
    with zipfile.ZipFile(buf, "a") as z:
        z.writestr(info, OWN_GCODE)
    assert other in buf.getvalue()
    cleaned = clean_3mf(buf.getvalue())
    assert "Metadata/note.txt" in zipfile.ZipFile(io.BytesIO(cleaned)).namelist()
    assert other not in cleaned


@pytest.mark.parametrize("broken", ["index", "crc", "json"])
def test_a_broken_file_is_a_refusal_never_a_traceback(broken):
    from bambu_mcp.jobs import JobError, ready_job_parts

    if broken == "index":
        data = _patched("3D/Objects/object_1.model", 'v3="7"', 'v3="700"')
    elif broken == "json":
        data = _with_member(build_3mf(), "Metadata/project_settings.config", b'{"a":' + b"[" * 200_000)
    else:
        data = bytearray(build_3mf())
        info = zipfile.ZipFile(io.BytesIO(bytes(data))).getinfo("Metadata/project_settings.config")
        start = info.header_offset + 30 + len(info.filename)
        data[start + 5:start + 25] = b"\xff" * 20
        data = bytes(data)
    with pytest.raises(JobError) as exc:
        ready_job_parts(data, "x.3mf")
    assert "испорчен" in str(exc.value)


def test_refuses_not_3mf():
    with pytest.raises(ReadyError) as e:
        read_3mf(b"not a zip at all")
    assert "3MF" in e.value.text


def test_refuses_too_big_member(monkeypatch):
    import bambu_mcp.readymade as rm

    monkeypatch.setattr(rm, "MAX_MEMBER_BYTES", 100)
    with pytest.raises(ReadyError) as e:
        read_3mf(build_3mf())
    assert "слишком" in e.value.text


def _with_member(data: bytes, name: str, body: bytes) -> bytes:
    """The file with one member replaced (or added)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for info in src.infolist():
            if info.filename != name:
                w.writestr(info, src.read(info))
        w.writestr(name, body)
    return out.getvalue()


_UTF16_DOCTYPE = (
    '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE m [<!ENTITY x "y">]>'
    f'<model xmlns="{NS}"><resources/></model>'
).encode("utf-16")


@pytest.mark.parametrize("name", ["3D/Objects/object_1.model", "Metadata/model_settings.config", "Metadata/extra.xml"])
def test_refuses_a_utf16_member(name):
    with pytest.raises(ReadyError) as e:
        read_3mf(_with_member(build_3mf(), name, _UTF16_DOCTYPE))
    assert "UTF-8" in e.value.text
    with pytest.raises(ReadyError):
        clean_3mf(_with_member(build_3mf(), name, _UTF16_DOCTYPE))


def test_refuses_a_text_member_with_nul_bytes():
    body = '<?xml version="1.0"?><model/>'.encode("utf-16-le")  # no BOM: valid UTF-8, full of NULs
    with pytest.raises(ReadyError) as e:
        read_3mf(_with_member(build_3mf(), "Metadata/extra.xml", body))
    assert "UTF-8" in e.value.text


def test_binary_members_are_not_checked_as_text():
    png = bytes([0x89, 0x50, 0x4E, 0x47]) + bytes(range(256))
    assert read_3mf(_with_member(build_3mf(), "Metadata/plate_1.png", png)).declared == 4


def test_refuses_too_many_members(monkeypatch):
    import bambu_mcp.readymade as rm

    monkeypatch.setattr(rm, "MAX_MEMBERS", 3)
    with pytest.raises(ReadyError) as e:
        read_3mf(build_3mf())
    assert "файлов" in e.value.text


def test_refuses_too_big_in_total(monkeypatch):
    import bambu_mcp.readymade as rm

    data = build_3mf()
    biggest = max(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist())
    monkeypatch.setattr(rm, "MAX_TOTAL_BYTES", biggest + 1)  # every member fits, the sum does not
    with pytest.raises(ReadyError) as e:
        read_3mf(data)
    assert "слишком" in e.value.text


# -- cleaning -------------------------------------------------------------------------


def test_clean_strips_author_settings():
    ranges = '<layer_config_ranges><range min_z="0" max_z="1"><option opt_key="wall_loops">4</option></range></layer_config_ranges>'
    data = build_3mf(
        paint={0: "4"},
        layer_ranges=ranges,
        object_meta='<metadata key="sparse_infill_density" value="80%"/>',
        extra_attr=' paint_supports="4" paint_seam="8"',
    )
    clean = clean_3mf(data)
    z = zipfile.ZipFile(io.BytesIO(clean))
    settings = z.read("Metadata/model_settings.config").decode()
    assert "wall_loops" not in settings and "sparse_infill_density" not in settings
    assert "layer_config_ranges" not in settings
    assert 'key="extruder"' in settings and 'key="matrix"' in settings and 'subtype="normal_part"' in settings
    sub = z.read("3D/Objects/object_1.model").decode()
    assert "paint_supports" not in sub and "paint_seam" not in sub
    assert 'paint_color="4"' in sub
    project = json.loads(z.read("Metadata/project_settings.config"))
    assert "flush_volumes_matrix" not in project and "flush_volumes_vector" not in project
    assert project["filament_colour"] == ["#FFFFFF", "#424379", "#792B36", "#000000"]
    original = zipfile.ZipFile(io.BytesIO(data))
    assert z.read("3D/3dmodel.model") == original.read("3D/3dmodel.model")
    assert read_3mf(clean).filaments == read_3mf(data).filaments


def test_clean_keeps_member_names():
    data = build_3mf()
    assert sorted(zipfile.ZipFile(io.BytesIO(clean_3mf(data))).namelist()) == sorted(
        zipfile.ZipFile(io.BytesIO(data)).namelist()
    )


# -- manifest -------------------------------------------------------------------------


def test_manifest_for_parses():
    data = build_3mf(paint={0: "4"})
    clean = clean_3mf(data)
    info = read_3mf(clean)
    sha_c = hashlib.sha256(clean).hexdigest()
    sha_o = hashlib.sha256(data).hexdigest()
    raw = manifest_for(info, "Чукі", "chuki.3mf", sha_c, sha_o, "Чукі.3mf", DENSITY)
    m = parse_manifest(raw)
    assert m.name == "Chuki"
    assert m.kind == "part" and m.file == "chuki.3mf" and m.file_sha256 == sha_c
    assert is_multi(m) and m.plates[0].filaments == (1, 3)
    assert m.material == "PLA" and m.nozzle_mm == 0.4
    assert m.estimate_g == pytest.approx(200 / 1000 * DENSITY["PLA"], rel=1e-3)
    assert m.source["kind"] == "3mf"
    assert m.source["declared_filaments"] == 4
    assert m.source["original_sha256"] == sha_o
    assert m.source["original_name"] == "Чукі.3mf"


def test_manifest_for_kit():
    info = read_3mf(build_3mf(plates=((2,), (3,)), object_extruder=1))
    m = parse_manifest(manifest_for(info, "kit", "kit.3mf", "a" * 64, "b" * 64, "kit.3mf", DENSITY))
    assert m.kind == "kit" and [p.index for p in m.plates] == [1, 2]
    assert not is_multi(m)
