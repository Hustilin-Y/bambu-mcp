"""Studio user filament presets: scan for import and export of generated BMCP presets (stage 2, task 7)."""

import dataclasses
import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from slice_agent import profiles, studio_presets
from slice_agent.app import create_app
from slice_agent.config import AgentConfig, load_config

TOKEN = "slice-secret-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
MACHINE = "Bambu Lab P2S 0.4 nozzle"
PETG = "Generic PETG @BBL P2S"
PLA = "Generic PLA @BBL P2S"
VARIANTS = ["Direct Drive Standard", "Direct Drive High Flow", "Direct Drive E3D High Flow"]
NAME = "BMCP SUNLU PETG black @P2S 0.4"


def put(folder: Path, file: str, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{file}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def build_tree(tmp_path: Path) -> Path:
    data = tmp_path / "BambuStudio"
    sysroot = data / "system" / "BBL"
    put(sysroot / "machine", MACHINE, {"name": MACHINE, "type": "machine", "printable_area": ["0x0"],
                                       "nozzle_diameter": ["0.4"], "machine_start_gcode": "p2s"})
    put(sysroot / "filament", "fdm_filament_pet", {"name": "fdm_filament_pet", "type": "filament",
                                                    "filament_type": ["PETG"], "filament_flow_ratio": ["0.95"],
                                                    "nozzle_temperature": ["240"], "filament_density": ["1.27"]})
    put(sysroot / "filament", PETG, {"name": PETG, "inherits": "fdm_filament_pet", "version": "02.08.00.10",
                                     "filament_id": "GFG99"})
    # A multi-variant base, as Studio 02.x ships for P2S.
    put(sysroot / "filament", "fdm_filament_pla", {
        "name": "fdm_filament_pla", "type": "filament", "filament_type": ["PLA"],
        "filament_extruder_variant": VARIANTS, "filament_flow_ratio": ["0.98", "0.98", "0.98"],
        "pressure_advance": ["0.02", "0.02", "0.02"], "enable_pressure_advance": ["0", "0", "0"],
        "filament_density": ["1.26"]})
    put(sysroot / "filament", PLA, {"name": PLA, "inherits": "fdm_filament_pla", "version": "02.08.00.11"})
    return data


def make_cfg(tmp_path: Path, data: Path | None = None, **kw) -> AgentConfig:
    return AgentConfig(
        studio_exe=tmp_path / "bambu-studio.exe",
        studio_data=data or build_tree(tmp_path),
        studio_resources=tmp_path / "resources",
        profiles_dir=tmp_path / "profiles",
        sliced_dir=tmp_path / "sliced",
        machine={"0.4": MACHINE},
        process_sets={},
        filaments=[PETG],
        slice_token=TOKEN,
        **kw,
    )


def user_dir(cfg: AgentConfig, account: str) -> Path:
    return cfg.studio_data / "user" / account / "filament"


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


# ---- scan


def test_scan_unwraps_values_and_splits_keys(tmp_path):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "2689387375"), "Elegoo PLA Black P2S", {
        "filament_extruder_variant": VARIANTS,
        "filament_flow_ratio": ["1.0189", "nil", "nil"],
        "filament_max_volumetric_speed": ["16.25", "nil", "nil"],
        "nozzle_temperature": ["nil", "215", "nil"],
        "pressure_advance": ["abc"],
        "fan_min_speed": ["nil", "nil", "nil"],
        "filament_density": "1.24",
        "hot_plate_temp": ["999"],
        "filament_start_gcode": ["; hello"],
        "inherits": PLA, "name": "Elegoo PLA Black P2S", "from": "User",
        "filament_settings_id": ["Elegoo PLA Black P2S"], "version": "02.08.00.11", "is_custom_defined": "0",
    })
    [preset] = studio_presets.scan(cfg)
    assert preset["name"] == "Elegoo PLA Black P2S"
    assert preset["inherits"] == PLA
    assert preset["account"] == "2689387375"
    assert preset["values"] == {
        "filament_flow_ratio": 1.0189, "filament_max_volumetric_speed": 16.25, "filament_density": 1.24,
    }
    # Unparsable or out-of-range registry values, values of another variant only, and every non-registry
    # setting by name. Identity keys left out.
    assert preset["other_keys"] == [
        "filament_start_gcode", "hot_plate_temp", "nozzle_temperature (other variant)", "pressure_advance",
    ]


def test_scan_reads_the_standard_variant_by_index(tmp_path):
    cfg = make_cfg(tmp_path)
    order = ["Direct Drive High Flow", "Direct Drive Standard", "Direct Drive E3D High Flow"]
    sysroot = cfg.studio_data / "system" / "BBL" / "filament"
    put(sysroot, "Odd base @BBL P2S", {"name": "Odd base @BBL P2S", "inherits": "fdm_filament_pla",
                                        "filament_extruder_variant": order})
    # Own variant list.
    put(user_dir(cfg, "111"), "Own", {"name": "Own", "inherits": PLA, "filament_extruder_variant": order,
                                      "nozzle_temperature": ["230", "215", "nil"],
                                      "filament_flow_ratio": ["0.97", "nil", "nil"]})
    # Variant list inherited from the base.
    put(user_dir(cfg, "111"), "Inherited", {"name": "Inherited", "inherits": "Odd base @BBL P2S",
                                            "nozzle_temperature": ["230", "215", "nil"]})
    # Base that does not resolve: index 0.
    put(user_dir(cfg, "111"), "Lost", {"name": "Lost", "inherits": "Missing @BBL P2S",
                                       "nozzle_temperature": ["230", "215", "nil"]})
    got = {p["name"]: p for p in studio_presets.scan(cfg)}
    assert got["Own"]["values"] == {"nozzle_temperature": 215}
    assert isinstance(got["Own"]["values"]["nozzle_temperature"], int)
    assert got["Own"]["other_keys"] == ["filament_flow_ratio (other variant)"]
    assert got["Inherited"]["values"] == {"nozzle_temperature": 215}
    assert got["Lost"]["values"] == {"nozzle_temperature": 230}


def test_scan_lists_every_account_and_skips_non_presets(tmp_path):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "2689387375"), "A", {"name": "A", "inherits": PLA, "filament_flow_ratio": ["0.97"]})
    put(user_dir(cfg, "default"), "B", {"name": "B", "inherits": PETG})
    put(user_dir(cfg, "default"), "root", {"name": "root", "filament_flow_ratio": ["0.97"]})  # no inherits
    put(user_dir(cfg, "default"), "odd", {"name": "odd", "inherits": ["x"]})
    (user_dir(cfg, "default") / "broken.json").write_text("{not json", encoding="utf-8")
    (user_dir(cfg, "default") / "B.info").write_text("sync_info = ", encoding="utf-8")
    put(cfg.studio_data / "user" / "default" / "process", "P", {"name": "P", "inherits": "x"})
    got = studio_presets.scan(cfg)
    assert [(p["account"], p["name"]) for p in got] == [("2689387375", "A"), ("default", "B")]
    assert got[1] == {"name": "B", "inherits": PETG, "account": "default", "values": {}, "other_keys": []}


def test_scan_without_user_folder_is_empty(tmp_path):
    assert studio_presets.scan(make_cfg(tmp_path)) == []


# ---- export


def test_export_writes_identity_and_override_keys_only(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "2689387375").mkdir(parents=True)
    (cfg.studio_data / "user" / "default").mkdir()  # not numeric: never an account candidate
    path = studio_presets.export(cfg, NAME, PETG, {"filament_flow_ratio": 0.98, "nozzle_temperature": 245})
    assert path == user_dir(cfg, "2689387375") / f"{NAME}.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "name": NAME, "inherits": PETG, "from": "User", "filament_settings_id": [NAME],
        "version": "02.08.00.10", "filament_flow_ratio": ["0.98"], "nozzle_temperature": ["245"],
    }
    assert sorted(p.name for p in path.parent.iterdir()) == [f"{NAME}.json"]  # no .info, no tmp left


def test_export_multi_variant_base_keeps_studio_shape(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "2689387375").mkdir(parents=True)
    name = "BMCP Elegoo PLA @P2S 0.4"
    path = studio_presets.export(cfg, name, PLA, {"filament_flow_ratio": 1.0189, "pressure_advance": 0.025,
                                                  "filament_density": 1.24})
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "name": name, "inherits": PLA, "from": "User", "filament_settings_id": [name], "version": "02.08.00.11",
        "filament_extruder_variant": VARIANTS,
        "filament_flow_ratio": ["1.0189", "nil", "nil"],
        "pressure_advance": ["0.025", "nil", "nil"],
        "enable_pressure_advance": ["1", "nil", "nil"],
        "filament_density": ["1.24"],  # one value in the base: not per variant
    }


def test_export_puts_the_override_at_the_standard_index(tmp_path):
    data = build_tree(tmp_path)
    order = ["Direct Drive High Flow", "Direct Drive Standard", "Direct Drive E3D High Flow"]
    base = data / "system" / "BBL" / "filament" / "fdm_filament_pla.json"
    tree = json.loads(base.read_text(encoding="utf-8"))
    base.write_text(json.dumps({**tree, "filament_extruder_variant": order}), encoding="utf-8")
    cfg = make_cfg(tmp_path, data)
    user_dir(cfg, "2689387375").mkdir(parents=True)
    path = studio_presets.export(cfg, "BMCP X", PLA, {"filament_flow_ratio": 1.0189})
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["filament_extruder_variant"] == order
    assert written["filament_flow_ratio"] == ["nil", "1.0189", "nil"]


def test_export_uses_configured_account_folder(tmp_path):
    cfg = make_cfg(tmp_path, studio_user_dir="default")
    user_dir(cfg, "111").mkdir(parents=True)
    user_dir(cfg, "222").mkdir(parents=True)
    (cfg.studio_data / "user" / "default").mkdir()
    path = studio_presets.export(cfg, NAME, PETG, {})
    assert path == user_dir(cfg, "default") / f"{NAME}.json"


def test_export_overwrites_own_bmcp_file(tmp_path):
    cfg = make_cfg(tmp_path)
    old = put(user_dir(cfg, "2689387375"), NAME, {"name": NAME, "inherits": PETG, "from": "User",
                                                  "filament_flow_ratio": ["0.9"]})
    path = studio_presets.export(cfg, NAME, PETG, {"filament_flow_ratio": 0.97})
    assert path == old
    assert json.loads(path.read_text(encoding="utf-8"))["filament_flow_ratio"] == ["0.97"]


def _refused(cfg: AgentConfig, name: str, base: str, values: dict, match: str) -> None:
    before = snapshot(cfg.studio_data)
    with pytest.raises(ValueError, match=match):
        studio_presets.export(cfg, name, base, values)
    assert snapshot(cfg.studio_data) == before


@pytest.mark.parametrize("name", ["SUNLU PETG", "bmcp x", "BMCP ", "BMCP a/b", "BMCP a:b", "BMCP a?",
                                  "BMCP a\\b", "BMCP a.", "BMCP a\x01", 7, None, "BMCP " + "x" * 200])
def test_export_refuses_bad_names(tmp_path, name):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "2689387375").mkdir(parents=True)
    _refused(cfg, name, PETG, {}, "name")


def test_export_refuses_ambiguous_account(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    user_dir(cfg, "222").mkdir(parents=True)
    _refused(cfg, NAME, PETG, {}, "111, 222")


def test_export_refuses_missing_account(tmp_path):
    cfg = make_cfg(tmp_path)
    (cfg.studio_data / "user" / "default").mkdir(parents=True)
    _refused(cfg, NAME, PETG, {}, "account")


@pytest.mark.parametrize("configured", ["999", "..", "a/b", ""])
def test_export_refuses_bad_configured_account(tmp_path, configured):
    cfg = make_cfg(tmp_path, studio_user_dir=configured)
    user_dir(cfg, "111").mkdir(parents=True)
    _refused(cfg, NAME, PETG, {}, "studio_user_dir")


def test_export_refuses_existing_non_bmcp_target(tmp_path):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "111"), NAME, {"name": "Elegoo PLA Black P2S", "inherits": PLA})
    _refused(cfg, NAME, PETG, {}, "not a BMCP preset")


def test_export_refuses_unreadable_target(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    (user_dir(cfg, "111") / f"{NAME}.json").write_text("{broken", encoding="utf-8")
    _refused(cfg, NAME, PETG, {}, "not a BMCP preset")


def test_export_refuses_same_name_in_another_file(tmp_path):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "111"), "my preset", {"name": NAME, "inherits": PETG})
    _refused(cfg, NAME, PETG, {}, "my preset.json")


def test_export_refuses_unresolvable_base(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    _refused(cfg, NAME, "SUNLU PETG @BBL P2S", {}, "base")
    _refused(cfg, NAME, "Some Other Preset", {}, "base")


def test_export_refuses_bad_values(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    _refused(cfg, NAME, PETG, {"filament_flow_ratio": 5}, "filament_flow_ratio")
    _refused(cfg, NAME, PETG, {"filament_start_gcode": 1}, "filament_start_gcode")


# ---- config


def test_config_reads_studio_user_dir(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path / "l"), "APPDATA": str(tmp_path / "r"), "USERPROFILE": str(tmp_path / "h")}
    assert load_config(tmp_path / "missing.toml", env, platform="win32").studio_user_dir is None
    toml = tmp_path / "agent.toml"
    toml.write_text('studio_user_dir = "2689387375"\n', encoding="utf-8")
    assert load_config(toml, env, platform="win32").studio_user_dir == "2689387375"


# ---- HTTP


def client(cfg: AgentConfig) -> TestClient:
    return TestClient(create_app(cfg), raise_server_exceptions=False)


def test_studio_presets_route(tmp_path):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "111"), "A", {"name": "A", "inherits": PLA, "filament_flow_ratio": ["0.97"]})
    c = client(cfg)
    assert c.get("/studio-presets").status_code == 401
    r = c.get("/studio-presets", headers=AUTH)
    assert r.status_code == 200
    assert r.json() == {"presets": [{"name": "A", "inherits": PLA, "account": "111",
                                     "values": {"filament_flow_ratio": 0.97}, "other_keys": []}]}


def test_export_route(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    c = client(cfg)
    body = {"name": NAME, "base": PETG, "values": {"filament_flow_ratio": 0.98}}
    assert c.post("/studio-presets/export", json=body).status_code == 401
    r = c.post("/studio-presets/export", json=body, headers=AUTH)
    assert r.status_code == 200
    assert r.json() == {"name": NAME, "account": "111", "file": f"{NAME}.json"}
    assert (user_dir(cfg, "111") / f"{NAME}.json").exists()


def test_export_route_refusals(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    user_dir(cfg, "222").mkdir(parents=True)
    c = client(cfg)
    r = c.post("/studio-presets/export", json={"name": NAME, "base": PETG, "values": {}}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"] == "export_refused" and "111, 222" in r.json()["detail"]
    cfg1 = dataclasses.replace(cfg, studio_user_dir="111")
    r = client(cfg1).post("/studio-presets/export", json={"name": NAME, "base": PETG,
                                                          "values": {"filament_flow_ratio": 9}}, headers=AUTH)
    assert r.status_code == 400 and "filament_flow_ratio" in r.json()["error"]
    for bad in ("not json", json.dumps([1]), json.dumps({"name": NAME, "base": PETG, "values": [1]}),
                json.dumps({"name": NAME, "values": {}})):
        r = c.post("/studio-presets/export", content=bad, headers={**AUTH, "content-type": "application/json"})
        assert r.status_code == 422, bad


# ---- robustness (review fix round 1, ruling R9)


def _strays(cfg: AgentConfig) -> None:
    """Valid JSON that is not an object and a directory named like a preset, in every kind folder."""
    for kind in ("filament", "machine", "process"):
        folder = cfg.studio_data / "user" / "111" / kind
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "list.json").write_text("[1, 2]", encoding="utf-8")
        (folder / "dir.json").mkdir()


def test_stray_entries_never_break_scan_or_export(tmp_path):
    cfg = make_cfg(tmp_path)
    _strays(cfg)
    put(user_dir(cfg, "111"), "Inherited", {"name": "Inherited", "inherits": PLA,
                                            "filament_flow_ratio": ["0.97", "nil", "nil"]})
    c = client(cfg)
    r = c.get("/studio-presets", headers=AUTH)
    assert r.status_code == 200
    assert [p["name"] for p in r.json()["presets"]] == ["Inherited"]
    r = c.post("/studio-presets/export", json={"name": NAME, "base": PLA, "values": {}}, headers=AUTH)
    assert r.status_code == 200


def test_resolve_failures_fall_back_in_scan_and_refuse_export(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "111"), "Inherited", {"name": "Inherited", "inherits": PLA,
                                            "nozzle_temperature": ["230", "215", "nil"]})

    def broken(*a, **kw):
        raise TypeError("include is not a list")

    monkeypatch.setattr(studio_presets, "_resolve", broken)
    monkeypatch.setattr(profiles, "_resolve", broken)
    c = client(cfg)
    r = c.get("/studio-presets", headers=AUTH)
    assert r.status_code == 200 and r.json()["presets"][0]["values"] == {"nozzle_temperature": 230}
    before = snapshot(cfg.studio_data)
    r = c.post("/studio-presets/export", json={"name": NAME, "base": PLA, "values": {}}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"] == "export_refused"
    assert snapshot(cfg.studio_data) == before


def test_export_refuses_a_directory_target(tmp_path):
    cfg = make_cfg(tmp_path)
    _strays(cfg)
    (user_dir(cfg, "111") / f"{NAME}.json").mkdir()
    _refused(cfg, NAME, PETG, {}, "not a BMCP preset")


def test_export_refuses_a_base_that_is_not_an_object(tmp_path):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    (cfg.studio_data / "system" / "BBL" / "filament" / "Broken @BBL P2S.json").write_text("[1]", encoding="utf-8")
    _refused(cfg, NAME, "Broken @BBL P2S", {}, "base")


def test_export_refuses_when_the_machine_preset_is_missing(tmp_path):
    cfg = dataclasses.replace(make_cfg(tmp_path), machine={"0.4": "Missing machine"})
    user_dir(cfg, "111").mkdir(parents=True)
    _refused(cfg, NAME, PLA, {}, "base")


def test_export_write_failure_is_a_refusal_without_paths(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    user_dir(cfg, "111").mkdir(parents=True)
    profiles.flatten_filament(cfg, PETG)  # cached before os.replace (global) is broken

    def denied(src, dst):
        raise PermissionError(13, "Access is denied", str(dst))

    monkeypatch.setattr(studio_presets.os, "replace", denied)
    r = client(cfg).post("/studio-presets/export", json={"name": NAME, "base": PETG, "values": {}}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"] == "export_refused"
    assert "Access is denied" in r.json()["detail"] and str(tmp_path) not in r.json()["detail"]
    assert list(user_dir(cfg, "111").iterdir()) == []


def test_bom_files_are_read(tmp_path):
    cfg = make_cfg(tmp_path)
    folder = user_dir(cfg, "111")
    folder.mkdir(parents=True)
    (folder / "A.json").write_text(json.dumps({"name": "A", "inherits": PETG, "filament_flow_ratio": ["0.97"]}),
                                   encoding="utf-8-sig")
    (folder / f"{NAME}.json").write_text(json.dumps({"name": NAME, "inherits": PETG}), encoding="utf-8-sig")
    assert studio_presets.scan(cfg)[0]["values"] == {"filament_flow_ratio": 0.97}
    studio_presets.export(cfg, NAME, PETG, {"filament_flow_ratio": 0.96})
    assert json.loads((folder / f"{NAME}.json").read_text(encoding="utf-8"))["filament_flow_ratio"] == ["0.96"]


def test_files_over_1mb_are_skipped(tmp_path):
    cfg = make_cfg(tmp_path)
    folder = user_dir(cfg, "111")
    big = {"name": "Big", "inherits": PETG, "filament_notes": "x" * (1024 * 1024)}
    put(folder, "Big", big)
    assert studio_presets.scan(cfg) == []
    put(folder, "other", {**big, "name": NAME})  # a big duplicate is not read
    assert studio_presets.export(cfg, NAME, PETG, {}).exists()
    put(folder, NAME, {**big, "name": NAME})  # a big target is not an own preset
    _refused(cfg, NAME, PETG, {}, "not a BMCP preset")


def test_duplicate_name_check_ignores_case(tmp_path):
    cfg = make_cfg(tmp_path)
    put(user_dir(cfg, "111"), "mine", {"name": NAME.upper(), "inherits": PETG})
    _refused(cfg, NAME, PETG, {}, "mine.json")
