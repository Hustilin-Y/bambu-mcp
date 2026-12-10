import json
import os
from pathlib import Path

import pytest

from bambu_mcp.manifest import ManifestError, load_manifest, parse_manifest, verify_file

FIX = Path(__file__).parent / "fixtures" / "manifest"


@pytest.fixture
def part_manifest() -> dict:
    return json.loads((FIX / "part.print.json").read_text(encoding="utf-8"))


def _mutated(tmp_path: Path, name: str, **changes) -> Path:
    data = json.loads((FIX / name).read_text(encoding="utf-8"))
    for key, value in changes.items():
        if value is KeyError:
            del data[key]
        else:
            data[key] = value
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_part_manifest():
    m = load_manifest(FIX / "part.print.json")
    assert (m.schema, m.kind, m.name, m.file) == (1, "part", "lamp-arm", "lamp-arm.3mf")
    assert m.print_ready is True
    assert m.material == "PETG" and m.nozzle_mm == 0.4
    assert m.estimate_g == 14.2
    assert m.checks["failed"] is False
    assert m.hints["walls"] == 4 and m.hints["infill_pattern"] == "gyroid"
    assert m.source["overrides"] == {"WIDTH": "45"}
    (plate,) = m.plates
    assert plate.index == 1 and plate.objects[0]["name"] == "lamp-arm"
    # a part plate without its own data inherits the manifest level values
    assert plate.hints == m.hints and plate.estimate_g == 14.2 and plate.checks == m.checks


def test_load_kit_manifest_plates():
    m = load_manifest(FIX / "kit.print.json")
    assert m.kind == "kit" and len(m.plates) == 2
    p1, p2 = m.plates
    assert [o["name"] for o in p1.objects] == ["clip#1", "clip#2"]
    assert p1.hints == {"walls": 3} and p1.estimate_g == 3.1
    assert p2.checks["islands"] == 2 and p2.checks["supports_suggested"] is True
    assert p2.hints == {} and p2.estimate_g == 18.0
    assert m.checks["supports_suggested"] is True


def test_rejects_schema_2(tmp_path):
    with pytest.raises(ManifestError, match="schema"):
        load_manifest(_mutated(tmp_path, "part.print.json", schema=2))


def test_rejects_not_print_ready(tmp_path):
    with pytest.raises(ManifestError, match="--print-ready"):
        load_manifest(_mutated(tmp_path, "part.print.json", print_ready=False))


def test_sha_mismatch_rejected():
    m = load_manifest(FIX / "part.print.json")
    verify_file(m, b"part-3mf-bytes")
    with pytest.raises(ManifestError, match="sha256"):
        verify_file(m, b"changed after the build")


def test_unknown_hint_key_rejected(tmp_path):
    with pytest.raises(ManifestError, match="wall"):
        load_manifest(_mutated(tmp_path, "part.print.json", hints={"wall": 3}))


def test_bad_hint_value_rejected(tmp_path):
    with pytest.raises(ManifestError, match="supports"):
        load_manifest(_mutated(tmp_path, "part.print.json", hints={"supports": "yes"}))


def test_missing_required_field_rejected(tmp_path):
    with pytest.raises(ManifestError, match="file_sha256"):
        load_manifest(_mutated(tmp_path, "part.print.json", file_sha256=KeyError))


def test_unreadable_or_non_json(tmp_path):
    bad = tmp_path / "x.print.json"
    bad.write_text("{nope", encoding="utf-8")
    with pytest.raises(ManifestError):
        load_manifest(bad)
    with pytest.raises(ManifestError):
        load_manifest(tmp_path / "missing.print.json")


def test_file_name_must_be_bare(tmp_path):
    with pytest.raises(ManifestError, match="file"):
        load_manifest(_mutated(tmp_path, "part.print.json", file="../evil.3mf"))


def _raw(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "raw.print.json"
    path.write_text(text, encoding="utf-8")
    return path


def _part(**changes) -> dict:
    data = json.loads((FIX / "part.print.json").read_text(encoding="utf-8"))
    data.update(changes)
    return data


def test_deeply_nested_json_is_manifest_error(tmp_path):
    with pytest.raises(ManifestError):
        load_manifest(_raw(tmp_path, "[" * 100000))


def test_huge_numbers_are_manifest_error(tmp_path):
    big = 10**400
    bad_profile = {"material": "PETG", "nozzle_mm": big}
    with pytest.raises(ManifestError):
        load_manifest(_raw(tmp_path, json.dumps(_part(profile=bad_profile))))
    with pytest.raises(ManifestError):
        load_manifest(_raw(tmp_path, json.dumps(_part(estimate={"grams": big}))))


def test_oversized_manifest_rejected(tmp_path):
    with pytest.raises(ManifestError, match="large"):
        load_manifest(_raw(tmp_path, json.dumps(_part(pad="x" * (1024 * 1024)))))


def test_name_and_file_length_caps(tmp_path):
    with pytest.raises(ManifestError, match="name"):
        load_manifest(_raw(tmp_path, json.dumps(_part(name="a" * 101))))
    with pytest.raises(ManifestError, match="file"):
        load_manifest(_raw(tmp_path, json.dumps(_part(file="a" * 101 + ".3mf"))))


def test_plate_and_object_count_caps(tmp_path):
    obj = {"name": "o", "bbox_mm": [1, 1, 1], "volume_mm3": 1.0}
    many_plates = [{"index": i + 1, "objects": [obj]} for i in range(51)]
    kit = json.loads((FIX / "kit.print.json").read_text(encoding="utf-8"))
    kit["plates"] = [dict(p, estimate={"grams": 1}) for p in many_plates]
    with pytest.raises(ManifestError, match="plates"):
        load_manifest(_raw(tmp_path, json.dumps(kit)))
    kit["plates"] = [{"index": 1, "objects": [obj] * 201, "estimate": {"grams": 1}}]
    with pytest.raises(ManifestError, match="objects"):
        load_manifest(_raw(tmp_path, json.dumps(kit)))


@pytest.mark.parametrize(
    "name", ["../../evil", "a/b", "a\b", "a\x00b", ".hidden", "", "caf\u00e9", "a\nb"]
)
def test_unsafe_name_rejected(tmp_path, name):
    with pytest.raises(ManifestError, match="name"):
        load_manifest(_raw(tmp_path, json.dumps(_part(name=name))))


@pytest.mark.parametrize("file", ["a\x00b.3mf", "a b/c.3mf", "x\n.3mf", ""])
def test_unsafe_file_rejected(tmp_path, file):
    with pytest.raises(ManifestError, match="file"):
        load_manifest(_raw(tmp_path, json.dumps(_part(file=file))))


def test_safe_name_with_space_and_dots_ok(tmp_path):
    m = load_manifest(_raw(tmp_path, json.dumps(_part(name="lamp arm v1.2_b-3"))))
    assert m.name == "lamp arm v1.2_b-3"


def test_kit_plate_hint_conflicts_kept():
    m = load_manifest(FIX / "kit.print.json")
    p1, p2 = m.plates
    assert p1.hint_conflicts == () and p2.hint_conflicts == ("walls",)


@pytest.mark.parametrize("conflicts", ["walls", ["colour"], [1], [["walls"]]])
def test_bad_hint_conflicts_rejected(tmp_path, conflicts):
    data = json.loads((FIX / "kit.print.json").read_text(encoding="utf-8"))
    data["plates"][1]["hint_conflicts"] = conflicts
    path = tmp_path / "kit.print.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ManifestError, match="hint_conflicts"):
        load_manifest(path)


def test_manifest_accepts_goal_hints_and_rejects_unknown_goal(tmp_path):
    from bambu_mcp.manifest import parse_manifest

    for goal in ("strength", ["fit", "quality"], ["watertight"]):
        hints = {"goal": goal, "goal_reason": "несущий кронштейн"}
        assert parse_manifest(_part(hints=hints)).hints == hints
    assert parse_manifest(_part(hints={"goal_reason": "x" * 200})).hints["goal_reason"] == "x" * 200
    for bad in ("ultra", ["fit", "ultra"], ["fit", "fit"], ["fit", "quality", "speed"], [], 3, None):
        with pytest.raises(ManifestError, match="hint 'goal' must be"):
            parse_manifest(_part(hints={"goal": bad}))
    for bad in ("x" * 201, 5):
        with pytest.raises(ManifestError, match="hint 'goal_reason' must be"):
            parse_manifest(_part(hints={"goal_reason": bad}))


def test_manifest_accepts_loads_hint():
    from bambu_mcp.manifest import parse_manifest

    assert parse_manifest(_part(hints={"loads": True})).hints["loads"] is True
    assert parse_manifest(_part(hints={"loads": False})).hints["loads"] is False
    for bad in ("yes", 1, None):
        with pytest.raises(ManifestError, match="hint 'loads' must be"):
            parse_manifest(_part(hints={"loads": bad}))


# -- filaments (multi-colour) -------------------------------------------------------

from bambu_mcp.manifest import FilamentInfo, is_multi, used_filaments  # noqa: E402

_TWO = [{"index": 1, "material": "PLA", "color": "#ffffff"}, {"index": 3, "material": "PLA", "color": "#792b36"}]


def _fixture(name: str = "part.print.json") -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_filaments_absent_is_single():
    m = load_manifest(FIX / "part.print.json")
    assert m.filaments == ()
    assert is_multi(m) is False
    assert m.plates[0].filaments == ()


def test_filaments_parsed():
    m = parse_manifest(_fixture() | {"filaments": _TWO})
    assert m.filaments[0] == FilamentInfo(1, "PLA", "#FFFFFF", None)
    assert m.filaments[1] == FilamentInfo(3, "PLA", "#792B36", None)
    assert is_multi(m) is True
    assert m.plates[0].filaments == (1, 3)  # a plate without its own list uses them all
    assert used_filaments(m, 1) == m.filaments


def test_plate_filaments():
    raw = _fixture("kit.print.json")
    raw["filaments"] = _TWO
    raw["plates"][0]["filaments"] = [1]
    raw["plates"][1]["filaments"] = [1, 3]
    m = parse_manifest(raw)
    assert is_multi(m, 1) is False
    assert is_multi(m, 2) is True
    assert used_filaments(m, 1) == (FilamentInfo(1, "PLA", "#FFFFFF", None),)


@pytest.mark.parametrize(
    "filaments, plate_list",
    [
        ([_TWO[0], _TWO[0]], None),  # duplicate index
        ([{"index": 0, "material": "PLA", "color": "#FFFFFF"}], None),
        ([{"index": 17, "material": "PLA", "color": "#FFFFFF"}], None),
        ([{"index": i, "material": "PLA", "color": "#FFFFFF"} for i in range(1, 18)], None),
        ([{"index": 1, "material": "PLA", "color": "red"}], None),
        ([{"index": 1, "material": " ", "color": "#FFFFFF"}], None),
        ([{"index": 1, "material": "PLA", "color": "#FFFFFF", "name": 5}], None),
        ("PLA", None),
        (_TWO, [2]),  # a plate naming an index the root does not list
    ],
)
def test_filaments_rejected(filaments, plate_list):
    raw = _fixture() | {"filaments": filaments}
    if plate_list is not None:
        raw["plates"][0]["filaments"] = plate_list
    with pytest.raises(ManifestError):
        parse_manifest(raw)


# --- the CAD part's layer and its lock ---------------------------------------------------------

def _profile(tmp_path: Path, **profile_changes) -> Path:
    data = json.loads((FIX / "part.print.json").read_text(encoding="utf-8"))
    data["profile"].update(profile_changes)
    path = tmp_path / "part.print.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_layer_fields_are_optional_and_read(tmp_path):
    data = json.loads((FIX / "part.print.json").read_text(encoding="utf-8"))
    for key in ("layer_mm", "layer_locked"):
        del data["profile"][key]  # an older CAD build wrote neither
    path = tmp_path / "part.print.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    old = load_manifest(path)
    assert old.layer_mm is None and old.layer_locked == ()


# Every manifest fixture as cad-workshop writes it now: the real parser takes each one, the layer
# fields included. part and kit are copies of cad-workshop's tests/fixtures/manifest.
FIXTURE_NAMES = sorted(p.name for p in FIX.glob("*.print.json"))


def test_fixture_set_is_complete():
    assert FIXTURE_NAMES == [
        "coupon_press.print.json", "kit.print.json", "part.print.json",
        "retraction.print.json", "temp_tower.print.json",
    ]


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_every_fixture_loads_with_its_layer_fields(name):
    raw = json.loads((FIX / name).read_text(encoding="utf-8"))
    assert {"layer_mm", "layer_locked"} <= raw["profile"].keys()
    m = load_manifest(FIX / name)
    assert m.layer_mm == raw["profile"]["layer_mm"] == 0.2
    assert m.layer_locked == tuple(raw["profile"]["layer_locked"]) == ()


CAD_WORKSHOP_FIXTURES = os.environ.get("CAD_WORKSHOP_DIR")


@pytest.mark.skipif(not CAD_WORKSHOP_FIXTURES, reason="set CAD_WORKSHOP_DIR to a cad-workshop checkout")
@pytest.mark.parametrize("name", ["part.print.json", "kit.print.json"])
def test_shared_fixtures_match_cad_workshop(name):
    """Run by hand with CAD_WORKSHOP_DIR: our copies of cad-workshop's fixtures have not drifted."""
    theirs = Path(CAD_WORKSHOP_FIXTURES) / "tests" / "fixtures" / "manifest" / name
    assert json.loads(theirs.read_text(encoding="utf-8")) == json.loads((FIX / name).read_text(encoding="utf-8"))


def test_layer_lock_is_read(tmp_path):
    m = load_manifest(_profile(tmp_path, layer_mm=0.2, layer_locked=["magnet pocket depth on 0.2 mm layers"]))
    assert m.layer_mm == 0.2 and m.layer_locked == ("magnet pocket depth on 0.2 mm layers",)
    m = load_manifest(_profile(tmp_path, layer_mm=0.2, layer_locked=[]))
    assert m.layer_mm == 0.2 and m.layer_locked == ()


@pytest.mark.parametrize("changes, match", [
    ({"layer_mm": 0}, "layer_mm"),
    ({"layer_mm": "0.2"}, "layer_mm"),
    ({"layer_mm": 0.2, "layer_locked": "magnets"}, "layer_locked"),
    ({"layer_mm": 0.2, "layer_locked": [""]}, "layer_locked"),
    ({"layer_mm": None, "layer_locked": ["magnets"]}, "layer_mm"),
])
def test_bad_layer_fields_are_refused(tmp_path, changes, match):
    with pytest.raises(ManifestError, match=match):
        load_manifest(_profile(tmp_path, **changes))


def test_manifest_reads_roles_and_rules(part_manifest):
    m = parse_manifest({**part_manifest, "roles": "box.roles.json",
                        "rules": {"bed_chamfer": {"edges": 4}, "teardrop": {"holes": 2}}})
    assert m.roles == "box.roles.json"
    assert m.rules == {"bed_chamfer": {"edges": 4}, "teardrop": {"holes": 2}}


def test_manifest_without_roles_is_as_before(part_manifest):
    m = parse_manifest(part_manifest)
    assert m.roles is None and m.rules == {}


@pytest.mark.parametrize("bad", ["../x.roles.json", "box.json", "", 5, ".a.roles.json"])
def test_manifest_refuses_a_bad_roles_name(part_manifest, bad):
    with pytest.raises(ManifestError, match="roles"):
        parse_manifest({**part_manifest, "roles": bad})


def test_manifest_drops_rule_counts_that_are_not_positive_ints(part_manifest):
    m = parse_manifest({**part_manifest, "rules": {"bed_chamfer": {"edges": 0}, "x": {"n": "2"}, "teardrop": {"holes": 1}}})
    assert m.rules == {"teardrop": {"holes": 1}}


# -- the calibration block (filament KB stage 5B) -----------------------------------------------------

from bambu_mcp.manifest import CAL_TESTS, FIT_KEYS, CalibrationInfo  # noqa: E402


def _cal(tmp_path: Path, name: str, calibration) -> Path:
    return _mutated(tmp_path, name, calibration=calibration)


def _block(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))["calibration"]


def test_calibration_constants():
    assert CAL_TESTS == ("temp_tower", "retraction", "fit")
    assert FIT_KEYS == ("hole_clearance_mm", "press_fit_mm", "slide_fit_mm", "magnet_fit_mm", "thread_clearance_mm")


def test_temp_tower_fixture_parses():
    m = load_manifest(FIX / "temp_tower.print.json")
    assert m.calibration == CalibrationInfo(
        test="temp_tower",
        variable="nozzle_temperature",
        sections=(
            (0.0, 11.0, 250), (11.0, 21.0, 245), (21.0, 31.0, 240), (31.0, 41.0, 235),
            (41.0, 51.0, 230), (51.0, 61.0, 225), (61.0, 71.0, 220),
        ),
    )
    assert all(isinstance(v, int) for _, _, v in m.calibration.sections)


def test_retraction_fixture_parses():
    m = load_manifest(FIX / "retraction.print.json")
    assert m.calibration == CalibrationInfo("retraction", "filament_retraction_length", value=0.8)


def test_retraction_speed_is_an_int():
    block = {"test": "retraction", "variable": "filament_retraction_speed", "value": 30}
    m = parse_manifest(_part(calibration=block))
    assert m.calibration.value == 30 and isinstance(m.calibration.value, int)


def test_coupon_fixture_parses():
    m = load_manifest(FIX / "coupon_press.print.json")
    assert m.calibration.test == "fit" and m.calibration.variable == "press_fit_mm"
    assert m.calibration.samples == ((".00", 0.0), (".05", 0.05), (".10", 0.1), (".15", 0.15), (".20", 0.2), (".25", 0.25))


def test_plain_part_has_no_calibration():
    assert load_manifest(FIX / "part.print.json").calibration is None


def test_shaft_coupon_block_parses():
    # cad-workshop's shaft coupon writes a fit block too: it parses, runs only take the FIT_KEYS ones
    block = {"test": "fit", "variable": "shaft_press_mm", "samples": [{"label": ".00", "value": 0.0},
                                                                     {"label": ".45", "value": 0.45}]}
    m = parse_manifest(_part(calibration=block))
    assert m.calibration.variable == "shaft_press_mm" and m.calibration.variable not in FIT_KEYS


@pytest.mark.parametrize(
    "mutate, match",
    [
        (lambda b: b["sections"][0].update(value=400), "nozzle_temperature"),
        (lambda b: b["sections"][1].update(z_from_mm=12.0), "contiguous"),
        (lambda b: b["sections"][0].update(z_from_mm=1.0), "start at 0"),
        (lambda b: b["sections"][2].update(z_to_mm=20.0), "above"),
        (lambda b: b["sections"][0].update(value=250.5), "nozzle_temperature"),
        (lambda b: b.update(variable="fan_max_speed"), "variable"),
        (lambda b: b.update(value=0.8), "only sections"),
        (lambda b: b.update(sections=[]), "sections"),
        (lambda b: b.update(sections=[{"z_from_mm": float(i), "z_to_mm": float(i + 1), "value": 200}
                                      for i in range(21)]), "sections"),
        (lambda b: b.update(test="flow"), "test"),
    ],
)
def test_bad_tower_blocks(tmp_path, mutate, match):
    block = _block("temp_tower.print.json")
    mutate(block)
    with pytest.raises(ManifestError, match=match):
        load_manifest(_cal(tmp_path, "temp_tower.print.json", block))


@pytest.mark.parametrize(
    "block, match",
    [
        ({"test": "retraction", "variable": "filament_retraction_length",
          "sections": [{"z_from_mm": 0.0, "z_to_mm": 5.0, "value": 1}]}, "only value"),
        ({"test": "retraction", "variable": "filament_retraction_length", "value": 11}, "filament_retraction_length"),
        ({"test": "retraction", "variable": "filament_retraction_speed", "value": 30.5}, "integer"),
        ({"test": "retraction", "variable": "z_hop", "value": 0.4}, "variable"),
        ({"test": "fit", "variable": "infill", "samples": [{"label": "a", "value": 0.1}]}, "variable"),
        ({"test": "fit", "variable": "press_fit_mm", "samples": [{"label": "a", "value": 2.5}]}, "0..2"),
        ({"test": "fit", "variable": "press_fit_mm", "samples": [{"label": "", "value": 0.1}]}, "label"),
        ({"test": "fit", "variable": "press_fit_mm", "samples": []}, "samples"),
        ({"test": "fit", "variable": "press_fit_mm",
          "samples": [{"label": str(i), "value": 0.01 * i} for i in range(31)]}, "samples"),
        ({"test": "fit", "variable": "press_fit_mm", "value": 0.1}, "only samples"),
        ("tower", "object"),
    ],
)
def test_bad_calibration_blocks(block, match):
    with pytest.raises(ManifestError, match=match):
        parse_manifest(_part(calibration=block))


def test_null_calibration_is_none():
    assert parse_manifest(_part(calibration=None)).calibration is None


# -- copies: a part laid out N times on its plate, an object per copy (cad-workshop COPIES) -----------


def _copies(part_manifest: dict, n: int, copies: object) -> dict:
    (obj,) = part_manifest["plates"][0]["objects"]
    part_manifest["plates"][0]["objects"] = [{**obj, "name": f"lamp-arm #{k}"} for k in range(1, n + 1)]
    part_manifest["copies"] = copies
    return part_manifest


def test_copies_of_a_part(part_manifest):
    m = parse_manifest(_copies(part_manifest, 3, 3))
    assert m.copies == 3 and len(m.plates[0].objects) == 3


def test_no_copies_is_one(part_manifest):
    assert parse_manifest(part_manifest).copies == 1


@pytest.mark.parametrize("value", [0, 51, True, "3", 2.5, None])
def test_bad_copies_are_refused(part_manifest, value):
    data = _copies(part_manifest, 3, value)
    if value is None:
        assert parse_manifest(data).copies == 1  # null reads as absent, like the other optional keys
        return
    with pytest.raises(ManifestError, match="copies"):
        parse_manifest(data)


def test_copies_must_match_the_plates_objects(part_manifest):
    with pytest.raises(ManifestError, match="copies 4 .*3 objects"):
        parse_manifest(_copies(part_manifest, 3, 4))


def test_copies_are_for_a_part_not_a_kit():
    data = json.loads((FIX / "kit.print.json").read_text(encoding="utf-8"))
    data["copies"] = 2
    with pytest.raises(ManifestError, match="copies"):
        parse_manifest(data)
