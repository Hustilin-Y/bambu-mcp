"""Filament bases on demand, per-filament overrides and GET /filament-bases (filament KB stage 2)."""

import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from bambu_mcp.materials import preset_suffix as service_suffix
from bambu_profiles import PROFILE_NAMES, load_profile
from slice_agent import profiles, runner
from slice_agent.app import create_app
from slice_agent.config import AgentConfig
from slice_agent.runner import Overrides, SliceRun, build_command, slice_isolated

TOKEN = "slice-secret-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
MACHINE = "Bambu Lab P2S 0.4 nozzle"
PROCESS = "0.20mm Standard @BBL P2S"
PETG = "Generic PETG @BBL P2S"
SUNLU = "SUNLU PETG @BBL P2S"
X1C = "Generic PLA @BBL X1C"
BED = ["0x0", "256x0", "256x256", "0x256"]


def put(root: Path, kind: str, name: str, file: str | None = None, **keys) -> None:
    d = root / kind
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{file or name}.json").write_text(json.dumps({"name": name, **keys}), encoding="utf-8")


def make_cfg(tmp_path: Path) -> AgentConfig:
    data = tmp_path / "BambuStudio"
    sysroot = data / "system" / "BBL"
    put(sysroot, "machine", MACHINE, type="machine", printable_area=BED, printable_height="256",
        nozzle_diameter=["0.4"], retraction_length="0.8")
    put(sysroot, "process", PROCESS, type="process", wall_loops="3")
    put(sysroot, "filament", "fdm_filament_pet", type="filament", filament_type=["PETG"],
        nozzle_temperature=["240"], filament_flow_ratio=["0.95"], retraction_length=["7"])
    put(sysroot, "filament", PETG, inherits="fdm_filament_pet", nozzle_temperature=["250"])
    put(sysroot, "filament", SUNLU, inherits="fdm_filament_pet", nozzle_temperature=["245"], filament_id="GFSNL")
    put(sysroot, "filament", X1C, inherits="fdm_filament_pet")
    put(sysroot, "filament", "Broken @BBL P2S", inherits="missing parent")
    return AgentConfig(
        studio_exe=Path("C:/BS/bambu-studio.exe"),
        studio_data=data,
        studio_resources=tmp_path / "res",
        profiles_dir=tmp_path / "profiles",
        sliced_dir=tmp_path / "sliced",
        slice_token=TOKEN,
        machine={"0.4": MACHINE},
        process_sets={"standard": PROCESS},
        filaments=[PETG],
    )


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# -- profiles ------------------------------------------------------------------------------


def test_suffix_matches_the_services():
    for name in PROFILE_NAMES:
        assert profiles.preset_suffix(load_profile(name)) == service_suffix(load_profile(name))


def test_flatten_on_demand_writes_once_and_reuses(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    calls = []
    real = profiles._index
    monkeypatch.setattr(profiles, "_index", lambda roots: (calls.append(1), real(roots))[1])
    path = profiles.flatten_filament(cfg, SUNLU)
    assert path == profiles.base_file(cfg, SUNLU)
    data = load(path)
    assert data["inherits"] == SUNLU and data["from"] == "User"
    assert data["filament_settings_id"] == [SUNLU]
    assert data["nozzle_temperature"] == ["245"] and data["filament_flow_ratio"] == ["0.95"]
    assert "retraction_length" not in data  # a machine key, as flatten_all drops it
    assert profiles.flatten_filament(cfg, SUNLU) == path
    assert calls == [1]  # the second call reused the cached file


def test_cached_file_of_another_preset_is_not_reused(tmp_path):
    cfg = make_cfg(tmp_path)
    cfg.profiles_dir.mkdir(parents=True)
    path = profiles.base_file(cfg, SUNLU)
    path.write_text(json.dumps({"inherits": "Sunlu-PETG @BBL P2S"}), encoding="utf-8")  # same slug
    assert load(profiles.flatten_filament(cfg, SUNLU))["inherits"] == SUNLU


TOUGH, TOUGH_PLUS = "Bambu PLA Tough @BBL P2S", "Bambu PLA Tough+ @BBL P2S"
SILK, SILK_PLUS = "Bambu PLA Silk @BBL P2S", "Bambu PLA Silk+ @BBL P2S"


def _colliding_cfg(tmp_path) -> AgentConfig:
    """Real Studio names whose slugs collide: Tough and Tough+, Silk and Silk+."""
    cfg = make_cfg(tmp_path)
    sysroot = cfg.studio_data / "system" / "BBL"
    for name, temp in ((TOUGH, "220"), (TOUGH_PLUS, "230"), (SILK, "225"), (SILK_PLUS, "235")):
        put(sysroot, "filament", name, inherits="fdm_filament_pet", nozzle_temperature=[temp])
    return replace(cfg, filaments=[PETG, TOUGH, SILK])


def test_names_with_one_slug_get_their_own_files(tmp_path):
    cfg = _colliding_cfg(tmp_path)
    assert profiles._slug(TOUGH) == profiles._slug(TOUGH_PLUS) and profiles._slug(SILK) == profiles._slug(SILK_PLUS)
    profiles.flatten_all(cfg)
    for configured, other in ((TOUGH, TOUGH_PLUS), (SILK, SILK_PLUS)):
        assert profiles.base_file(cfg, configured) != profiles.base_file(cfg, other)
        on_demand = runner.base_path(cfg, other)
        assert load(on_demand)["inherits"] == other
        assert load(runner.base_path(cfg, configured))["inherits"] == configured  # not overwritten
    assert load(runner.base_path(cfg, TOUGH))["nozzle_temperature"] == ["220"]


def test_configured_base_keeps_its_older_slug_only_file(tmp_path):
    """A configured base flattened by an older agent (slug-only file name) keeps the values the
    owner pinned then: the file moves to the new name, Studio's current presets are not read."""
    cfg = _colliding_cfg(tmp_path)
    cfg.profiles_dir.mkdir(parents=True)
    old = cfg.profiles_dir / f"filament-{profiles._slug(TOUGH)}.json"  # an older agent's name
    old.write_text(json.dumps({"inherits": TOUGH, "nozzle_temperature": ["218"]}), encoding="utf-8")
    path = runner.base_path(cfg, TOUGH)
    assert path == profiles.base_file(cfg, TOUGH) and load(path)["nozzle_temperature"] == ["218"]
    profiles.flatten_all(cfg)
    assert not old.exists()  # the next deliberate flatten clears it
    assert load(path)["nozzle_temperature"] == ["220"]


def test_configured_base_never_takes_an_older_file_of_another_preset(tmp_path):
    """The older slug-only file may hold the colliding preset (the bug this naming fixes): the
    configured base is flattened from Studio instead."""
    cfg = _colliding_cfg(tmp_path)
    cfg.profiles_dir.mkdir(parents=True)
    old = cfg.profiles_dir / f"filament-{profiles._slug(TOUGH)}.json"
    old.write_text(json.dumps({"inherits": TOUGH_PLUS, "nozzle_temperature": ["230"]}), encoding="utf-8")
    path = runner.base_path(cfg, TOUGH)
    assert load(path)["inherits"] == TOUGH and load(path)["nozzle_temperature"] == ["220"]


@pytest.mark.parametrize("name", ["Nope PETG @BBL P2S", "Broken @BBL P2S"])
def test_unknown_base_names_it(tmp_path, name):
    cfg = make_cfg(tmp_path)
    with pytest.raises(profiles.UnknownFilament, match=name):
        profiles.flatten_filament(cfg, name)
    assert not (cfg.profiles_dir / f"filament-{profiles._slug(name)}.json").exists()


def test_filament_bases_lists_only_resolvable_suffix_names(tmp_path):
    assert profiles.filament_bases(make_cfg(tmp_path)) == [PETG, SUNLU]


def test_flatten_all_drops_stale_on_demand_bases(tmp_path):
    cfg = make_cfg(tmp_path)
    on_demand = profiles.flatten_filament(cfg, SUNLU)
    profiles.flatten_all(cfg)
    assert not on_demand.exists()  # rebuilt from the current Studio presets on the next use
    assert (profiles.base_file(cfg, PETG)).is_file()


# -- runner --------------------------------------------------------------------------------


def cmd(cfg, **kw):
    args = dict(
        input_3mf=Path("C:/in/part.3mf"), out_name="part-j1-p1", nozzle="0.4", process_set="standard",
        filament=PETG, plate_type="Textured PEI Plate", kit=False, overrides=Overrides.parse({}, "0.4"),
    )
    args.update(kw)
    return build_command(cfg, **args)


def recorded_argv(cfg):
    """Today's single-filament argv, as test_runner.test_build_command_matches_recipe records it."""
    prof = cfg.profiles_dir
    return [
        str(cfg.studio_exe), "--slice", "0", "--arrange", "1", "--orient", "0",
        "--curr-bed-type", "Textured PEI Plate",
        "--load-settings", f"{prof / 'machine-0.4.json'};{prof / 'process-standard.json'}",
        "--load-filaments", str(profiles.base_file(cfg, PETG)),
        "--export-3mf", "part-j1-p1.gcode.3mf", "--outputdir", str(cfg.sliced_dir), str(Path("C:/in/part.3mf")),
    ]


def test_without_the_new_fields_the_argv_is_todays(tmp_path):
    cfg = make_cfg(tmp_path)
    assert cmd(cfg) == recorded_argv(cfg)
    assert cmd(cfg, filament_overrides=(None,), filament_names=(None,)) == recorded_argv(cfg)


def test_single_with_override_loads_the_work_copy(tmp_path):
    cfg = make_cfg(tmp_path)
    work = tmp_path / "work"
    argv = cmd(cfg, out_dir=work, filament_overrides=({"filament_flow_ratio": 0.98},), filament_names=("BMCP X",))
    assert argv[argv.index("--load-filaments") + 1] == str(work / "filament-1.json")
    assert argv[argv.index("--load-settings") + 1] == recorded_argv(cfg)[10]  # today's process file


def test_any_suffix_base_passes_the_name_check(tmp_path):
    cfg = make_cfg(tmp_path)
    argv = cmd(cfg, filament=SUNLU)
    assert argv[argv.index("--load-filaments") + 1] == str(profiles.base_file(cfg, SUNLU))
    for bad in ("Other", X1C):
        with pytest.raises(ValueError, match="unknown filament"):
            cmd(cfg, filament=bad)


def test_override_copy_has_studio_values_and_the_bmcp_name(tmp_path):
    cfg = make_cfg(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    (path,) = runner.write_filament_copies(
        cfg, [SUNLU], [{"filament_flow_ratio": 0.98, "pressure_advance": 0.04, "nozzle_temperature": 250}],
        ["BMCP SUNLU PETG black @P2S 0.4"], [], work,
    )
    data = load(path)
    assert path == work / "filament-1.json"
    assert data["filament_flow_ratio"] == ["0.98"]
    assert data["pressure_advance"] == ["0.04"] and data["enable_pressure_advance"] == ["1"]
    assert data["nozzle_temperature"] == ["250"]
    assert data["name"] == "BMCP SUNLU PETG black @P2S 0.4"
    assert data["filament_settings_id"] == ["BMCP SUNLU PETG black @P2S 0.4"]
    assert data["inherits"] == SUNLU and data["from"] == "User"
    assert "filament_colour" not in data


def test_multi_with_a_null_entry_keeps_the_plain_base(tmp_path):
    cfg = make_cfg(tmp_path)
    profiles.flatten_all(cfg)
    work = tmp_path / "work"
    work.mkdir()
    one, two = runner.write_filament_copies(
        cfg, [PETG, SUNLU], [None, {"filament_flow_ratio": 0.9}], [None, "BMCP S"], ["#ffffff", "#792B36"], work,
    )
    plain = load(profiles.base_file(cfg, PETG))
    assert load(one) == {**plain, "filament_colour": ["#FFFFFF"]}
    second = load(two)
    assert second["filament_flow_ratio"] == ["0.9"] and second["name"] == "BMCP S"
    assert second["filament_colour"] == ["#792B36"]


def test_copies_refuse_bad_values(tmp_path):
    cfg = make_cfg(tmp_path)
    with pytest.raises(ValueError, match="filament_flow_ratio"):
        runner.write_filament_copies(cfg, [PETG], [{"filament_flow_ratio": 5}], [None], [], tmp_path)


class FakePopen:
    def __init__(self, out_dir: Path):
        self.out_dir, self.argv, self.copies = out_dir, None, {}
        self.pid, self.returncode = 1, 0

    def __call__(self, argv, **kw):
        self.argv = argv
        self.copies = {p.name: load(p) for p in self.out_dir.glob("filament-*.json")}
        (self.out_dir / "part-j1-p1.gcode.3mf").write_bytes(b"x")
        (self.out_dir / "result.json").write_text(json.dumps({"return_code": 0}))
        return self

    def wait(self, timeout=None):
        return 0


def test_slice_isolated_writes_the_single_copy(tmp_path):
    cfg = make_cfg(tmp_path)
    profiles.flatten_all(cfg)
    fake = FakePopen(cfg.sliced_dir / ".work-part-j1-p1")
    run, final = slice_isolated(
        cfg, out_name="part-j1-p1", popen=fake, killer=lambda p: None,
        input_3mf=Path("C:/in/part.3mf"), nozzle="0.4", process_set="standard", filament=SUNLU,
        plate_type="Textured PEI Plate", kit=False, overrides=Overrides.parse({}, "0.4"),
        filament_overrides=({"filament_flow_ratio": 0.97},), filament_names=("BMCP S",),
    )
    assert final is not None
    assert fake.copies["filament-1.json"]["filament_flow_ratio"] == ["0.97"]
    assert fake.copies["filament-1.json"]["inherits"] == SUNLU


# -- HTTP ----------------------------------------------------------------------------------


class Slicer:
    """slice_isolated stand-in: records the call and stops (the Studio is never run)."""

    def __init__(self):
        self.calls = []

    def __call__(self, cfg, **kw):
        self.calls.append(kw)
        return SliceRun(1, "stop here"), None


def client(cfg, slicer):
    lease = httpx.MockTransport(lambda r: httpx.Response(201, json={"id": "l"}))
    pc = httpx.AsyncClient(base_url="http://127.0.0.1:1", transport=lease)
    return TestClient(create_app(cfg, slicer=slicer, pc_agent=pc), raise_server_exceptions=False)


def job(**kw):
    data = {"job_id": 7, "name": "bracket", "kit": False, "plates": [1], "nozzle": "0.4",
            "process_set": "standard", "filament": PETG, "plate_type": "Textured PEI Plate"}
    data.update(kw)
    return {"job": (None, json.dumps(data), "application/json"),
            "file": ("m.3mf", b"PK\x03\x04model", "application/octet-stream")}


def test_filament_bases_route(tmp_path):
    cfg = make_cfg(tmp_path)
    c = client(cfg, Slicer())
    assert c.get("/filament-bases").status_code == 401
    r = c.get("/filament-bases", headers=AUTH)
    assert r.status_code == 200 and r.json() == {"bases": [PETG, SUNLU]}


@pytest.mark.parametrize(
    "fields, key",
    [
        ({"filament_overrides": {"filament_flow_ratio": 5}}, "filament_flow_ratio"),
        ({"filament_overrides": {"bed_temperature": 60}}, "bed_temperature"),
        ({"filament_overrides": {"filament_flow_ratio": "0.9"}}, "filament_flow_ratio"),
        ({"filaments": [PETG, PETG], "colors": ["#FFFFFF", "#000000"],
          "filament_overrides": [None, {"nozzle_temperature": 400}]}, "nozzle_temperature"),
        ({"filament_overrides": [{"filament_flow_ratio": 0.9}]}, "filament_overrides"),
        ({"filaments": [PETG, PETG], "colors": ["#FFFFFF", "#000000"], "filament_overrides": [None]},
         "filament_overrides"),
        ({"filament_names": ["BMCP X"]}, "filament_names"),
        ({"filament_names": ""}, "filament_names"),
    ],
)
def test_bad_override_400_and_no_studio_call(tmp_path, fields, key):
    slicer = Slicer()
    r = client(make_cfg(tmp_path), slicer).post("/slice", files=job(**fields), headers=AUTH)
    assert r.status_code == 400, r.text
    assert r.json()["error"].startswith("bad filament override: ")
    assert key in r.json()["error"] and key in r.json()["detail"]
    assert slicer.calls == []


def test_unknown_base_400_names_it(tmp_path):
    slicer = Slicer()
    c = client(make_cfg(tmp_path), slicer)
    r = c.post("/slice", files=job(filament="Nope PETG @BBL P2S"), headers=AUTH)
    assert r.status_code == 400, r.text
    assert "Nope PETG @BBL P2S" in r.json()["error"] and "Nope PETG @BBL P2S" in r.json()["detail"]
    r = c.post("/slice", files=job(filaments=[PETG, "Broken @BBL P2S"], colors=["#FFFFFF", "#000000"]), headers=AUTH)
    assert r.status_code == 400 and "Broken @BBL P2S" in r.json()["error"]
    assert slicer.calls == []


def test_on_demand_base_and_overrides_reach_the_slicer(tmp_path):
    cfg = make_cfg(tmp_path)
    slicer = Slicer()
    r = client(cfg, slicer).post("/slice", files=job(
        filament=SUNLU, filament_overrides={"filament_flow_ratio": 0.97}, filament_names="BMCP S"), headers=AUTH)
    assert r.status_code == 500  # the fake slicer stops after the call
    (call,) = slicer.calls
    assert call["filament"] == SUNLU
    assert call["filament_overrides"] == ({"filament_flow_ratio": 0.97},)
    assert call["filament_names"] == ("BMCP S",)
    assert (profiles.base_file(cfg, SUNLU)).is_file()


def test_without_the_new_fields_the_slicer_call_is_todays(tmp_path):
    slicer = Slicer()
    client(make_cfg(tmp_path), slicer).post("/slice", files=job(), headers=AUTH)
    (call,) = slicer.calls
    assert "filament_overrides" not in call and "filament_names" not in call
    multi = Slicer()
    client(make_cfg(tmp_path), multi).post(
        "/slice", files=job(filaments=[PETG, PETG], colors=["#FFFFFF", "#000000"],
                            filament_overrides=[None, None], filament_names=[None, None]), headers=AUTH)
    (call,) = multi.calls
    assert "filament_overrides" not in call and "filament_names" not in call


# -- multi-variant bases (final review finding 1) ------------------------------------------

VARIANTS = ["Direct Drive Standard", "Direct Drive High Flow", "Direct Drive E3D High Flow"]
PLA = "Generic PLA @BBL P2S"


def add_multi_variant_base(cfg: AgentConfig, variants: list[str] = VARIANTS) -> None:
    """A base shaped like Studio 02.x P2S Generic presets: per-variant keys are 3-element lists."""
    sysroot = cfg.studio_data / "system" / "BBL"
    put(sysroot, "filament", "fdm_filament_pla", type="filament", filament_type=["PLA"],
        filament_extruder_variant=variants, filament_flow_ratio=["0.98", "0.97", "0.96"],
        filament_max_volumetric_speed=["21", "40", "35"], nozzle_temperature=["220", "230", "225"],
        pressure_advance=["0.02", "0.03", "0.04"], enable_pressure_advance=["0", "0", "1"],
        filament_density=["1.26"])
    put(sysroot, "filament", PLA, inherits="fdm_filament_pla")


def test_copy_over_multi_variant_base_puts_the_override_at_standard(tmp_path):
    cfg = make_cfg(tmp_path)
    add_multi_variant_base(cfg)
    work = tmp_path / "work"
    work.mkdir()
    (path,) = runner.write_filament_copies(
        cfg, [PLA], [{"filament_flow_ratio": 1.0189, "pressure_advance": 0.025, "filament_density": 1.24}],
        ["BMCP PLA"], [], work,
    )
    data = load(path)
    assert data["filament_extruder_variant"] == VARIANTS
    assert data["filament_flow_ratio"] == ["1.0189", "0.97", "0.96"]
    assert data["pressure_advance"] == ["0.025", "0.03", "0.04"]
    assert data["enable_pressure_advance"] == ["1", "0", "1"]
    assert data["filament_max_volumetric_speed"] == ["21", "40", "35"]  # not overridden: the base's
    assert data["filament_density"] == ["1.24"]  # one value in the base: not per variant


def test_multi_colour_copies_over_multi_variant_bases(tmp_path):
    cfg = make_cfg(tmp_path)
    order = ["Direct Drive High Flow", "Direct Drive Standard", "Direct Drive E3D High Flow"]
    add_multi_variant_base(cfg, order)
    profiles.flatten_all(cfg)
    work = tmp_path / "work"
    work.mkdir()
    one, two = runner.write_filament_copies(
        cfg, [PLA, PETG], [{"filament_flow_ratio": 1.01, "nozzle_temperature": 215}, {"filament_flow_ratio": 0.9}],
        ["BMCP A", "BMCP B"], ["#ffffff", "#000000"], work,
    )
    first = load(one)
    assert first["filament_flow_ratio"] == ["0.98", "1.01", "0.96"]  # Standard is index 1 here
    assert first["nozzle_temperature"] == ["220", "215", "225"]
    assert first["filament_colour"] == ["#FFFFFF"]
    assert load(two)["filament_flow_ratio"] == ["0.9"]  # a single-variant base stays one element


def test_filament_bases_skips_a_damaged_preset(tmp_path):
    cfg = make_cfg(tmp_path)
    sysroot = cfg.studio_data / "system" / "BBL"
    put(sysroot, "filament", "Odd PETG @BBL P2S", include="not-a-list-of-names")  # TypeError shape
    put(sysroot, "filament", "Odder PETG @BBL P2S", include=[{"x": 1}])
    assert profiles.filament_bases(cfg) == [PETG, SUNLU]


def test_bom_presets_resolve_and_flatten(tmp_path):
    cfg = make_cfg(tmp_path)
    path = cfg.studio_data / "system" / "BBL" / "filament" / f"{SUNLU}.json"
    path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert load(profiles.flatten_filament(cfg, SUNLU))["nozzle_temperature"] == ["245"]
    cached = profiles.base_file(cfg, SUNLU)
    cached.write_text(cached.read_text(encoding="utf-8"), encoding="utf-8-sig")
    stamp = cached.stat().st_mtime_ns
    assert profiles.flatten_filament(cfg, SUNLU) == cached and cached.stat().st_mtime_ns == stamp  # reused
    assert SUNLU in profiles.filament_bases(cfg)


def test_outer_wall_acceleration_is_an_override():
    o = Overrides.parse({"outer_wall_acceleration": 2000}, "0.4")
    assert o.args() == ["--outer-wall-acceleration=2000"]


@pytest.mark.parametrize("bad", [100, 50000, 2000.5, True, "2000"])
def test_outer_wall_acceleration_bounds(bad):
    with pytest.raises(ValueError):
        Overrides.parse({"outer_wall_acceleration": bad}, "0.4")


def test_scarf_brings_its_switch():
    assert Overrides.parse({"seam_slope_type": "all"}, "0.4").args() == [
        "--seam-slope-type=all", "--override-filament-scarf-seam-setting=1"]


def test_no_scarf_sends_no_switch():
    assert Overrides.parse({"seam_slope_type": "none"}, "0.4").args() == ["--seam-slope-type=none"]
