"""slice-agent builds a cad-workshop model for print (design 2026-11-28, section 14.4)."""

import asyncio
import json
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from slice_agent.app import create_app
from slice_agent.build import BuildBusy, BuildRunner, run_process
from slice_agent.config import load_config
from slice_agent.models import scan_models
from test_app import AUTH, PcAgent, make_cfg

SHA = "c" * 64


def _model(root: Path, folder: str, name: str, *, manifest: dict | None = None, kit: bool = False) -> Path:
    out = root / folder / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.preview.bin").write_bytes(b"CWPV" + name.encode())
    (out / f"{name}.3mf").write_bytes(b"PK3MF" + name.encode())
    if manifest is not None:
        (out / f"{name}.print.json").write_text(json.dumps(manifest), encoding="utf-8")
    if kit:
        (root / folder / "kit.py").write_text("# kit\n", encoding="utf-8")
    return out


class FakeRun:
    """``run_process`` stand-in: records the call, writes the manifest or not, returns a code."""

    def __init__(self, code: int | None = 0, write_manifest: bool = True, output: str = "ok\n", gate=None):
        self.code, self.write_manifest, self.output, self.gate = code, write_manifest, output, gate
        self.calls: list[tuple[list[str], Path, float]] = []
        self.started = threading.Event()

    def __call__(self, argv, cwd, timeout_s):
        self.calls.append((list(argv), Path(cwd), timeout_s))
        self.started.set()
        if self.gate is not None:
            assert self.gate.wait(10)
        if self.write_manifest:
            folder = Path(cwd) / argv[4]
            for preview in (folder / "out").glob("*.preview.bin"):
                name = preview.name[: -len(".preview.bin")]
                (folder / "out" / f"{name}.print.json").write_text(
                    json.dumps({"file": f"{name}.3mf", "file_sha256": SHA}), encoding="utf-8")
        return self.code, self.output


async def _finished(runner: BuildRunner, build_id: str) -> dict:
    for _ in range(500):
        status = runner.status(build_id)
        if status["state"] != "running":
            return status
        await asyncio.sleep(0.01)
    raise AssertionError("the build never finished")


def _only(root: Path):
    (model,) = scan_models(root)
    return model


async def test_a_part_builds_print_ready(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    run = FakeRun()
    runner = BuildRunner(tmp_path, "uv", run=run)
    status = await _finished(runner, runner.start(_only(tmp_path)))
    assert status["state"] == "done" and status["model"] == _only(tmp_path).id
    ((argv, cwd, timeout),) = run.calls
    assert argv == ["uv", "run", "cad.py", "build", "parts/bracket", "--print-ready"]
    assert cwd == tmp_path and timeout == 600


async def test_a_kit_builds_with_kit(tmp_path):
    _model(tmp_path, "parts/fish-ruler", "fish-ruler", kit=True)
    run = FakeRun()
    runner = BuildRunner(tmp_path, "C:/tools/uv.exe", run=run)
    await _finished(runner, runner.start(_only(tmp_path)))
    assert run.calls[0][0] == ["C:/tools/uv.exe", "run", "cad.py", "kit", "parts/fish-ruler"]


async def test_exit_zero_without_a_manifest_failed(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    runner = BuildRunner(tmp_path, "uv", run=FakeRun(write_manifest=False))
    status = await _finished(runner, runner.start(_only(tmp_path)))
    assert status["state"] == "failed" and status["detail"] == "no print manifest"


async def test_a_failed_build_carries_the_redacted_tail(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    output = "".join(f"line {i}\n" for i in range(30)) + f"FAIL: wall too thin in {tmp_path}\n"
    runner = BuildRunner(tmp_path, "uv", run=FakeRun(code=1, write_manifest=False, output=output),
                         redact=lambda text: text.replace(str(tmp_path), "<models>"))
    status = await _finished(runner, runner.start(_only(tmp_path)))
    assert status["state"] == "failed" and status["detail"] == "exit code 1"
    lines = status["log_tail"].splitlines()
    assert len(lines) == 20 and lines[-1] == "FAIL: wall too thin in <models>"


async def test_a_build_past_its_timeout_failed(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    runner = BuildRunner(tmp_path, "uv", run=FakeRun(code=None, write_manifest=False), timeout_s=5)
    status = await _finished(runner, runner.start(_only(tmp_path)))
    assert status["state"] == "failed" and status["detail"] == "timeout"


async def test_one_build_at_a_time(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    gate = threading.Event()
    runner = BuildRunner(tmp_path, "uv", run=FakeRun(gate=gate))
    first = runner.start(_only(tmp_path))
    with pytest.raises(BuildBusy):
        runner.start(_only(tmp_path))
    gate.set()
    await _finished(runner, first)
    second = runner.start(_only(tmp_path))
    await _finished(runner, second)


async def test_a_build_holds_the_lease(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    events = []

    class Lease:
        async def __aenter__(self):
            events.append("take")

        async def __aexit__(self, *exc):
            events.append("drop")

    def run(argv, cwd, timeout_s):
        events.append("run")
        return 0, ""

    runner = BuildRunner(tmp_path, "uv", run=run, lease=Lease)
    await _finished(runner, runner.start(_only(tmp_path)))
    assert events == ["take", "run", "drop"]


def test_unknown_build_has_no_status(tmp_path):
    assert BuildRunner(tmp_path, "uv").status("0" * 16) is None


@pytest.mark.skipif(sys.platform != "win32" and not Path("/bin/sh").exists(), reason="needs a shell")
def test_run_process_kills_a_build_past_its_timeout(tmp_path):
    started = time.monotonic()
    code, _output = run_process([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, 1)
    assert code is None and time.monotonic() - started < 15


def test_run_process_kills_through_the_runners_kill_tree(tmp_path, monkeypatch):
    """One kill path for slices and builds: runner.kill_tree, which runs taskkill by absolute path."""
    from slice_agent import runner

    killed = []
    real = runner.kill_tree
    monkeypatch.setattr(runner, "kill_tree", lambda proc: (killed.append(proc.pid), real(proc)))
    code, _output = run_process([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, 1)
    assert code is None and len(killed) == 1


def test_run_process_returns_code_and_output(tmp_path):
    code, output = run_process([sys.executable, "-c", "print('built'); raise SystemExit(3)"], tmp_path, 30)
    assert code == 3 and "built" in output


def test_scan_reports_the_manifest(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket", manifest={"file": "bracket.3mf", "file_sha256": SHA})
    _model(tmp_path, "parts/hook", "hook")
    _model(tmp_path, "parts/bad", "bad")
    (tmp_path / "parts/bad/out/bad.print.json").write_text("{not json", encoding="utf-8")
    found = {m.name: m for m in scan_models(tmp_path)}
    assert found["bracket"].manifest is not None and found["bracket"].file_sha256 == SHA
    assert found["hook"].manifest is None and found["hook"].file_sha256 is None
    assert found["bad"].manifest is None


def test_uv_path_from_the_config(tmp_path):
    path = tmp_path / "slice-agent.toml"
    path.write_text('studio_exe = "/x/bs"\nstudio_resources = "/x/res"\nuv_path = "/opt/uv"\n', encoding="utf-8")
    assert load_config(path, env={"HOME": str(tmp_path)}, platform="linux").uv_path == "/opt/uv"
    path.write_text('studio_exe = "/x/bs"\nstudio_resources = "/x/res"\n', encoding="utf-8")
    assert load_config(path, env={"HOME": str(tmp_path)}, platform="linux").uv_path == "uv"


# -- routes ----------------------------------------------------------------------------------


def _client(tmp_path, root, run=None):
    cfg = replace(make_cfg(tmp_path), models_dir=root)
    app = create_app(cfg, pc_agent=PcAgent().client(), build_run=run or FakeRun())
    return TestClient(app, raise_server_exceptions=False)


def test_build_routes(tmp_path):
    root = tmp_path / "cad"
    _model(root, "parts/bracket", "bracket")
    with _client(tmp_path, root) as client:
        (entry,) = client.get("/models", headers=AUTH).json()["models"]
        assert entry["printable"] is False and entry["file_sha256"] is None
        started = client.post(f"/models/{entry['id']}/build", headers=AUTH)
        assert started.status_code == 202
        build_id = started.json()["build_id"]
        for _ in range(500):
            status = client.get(f"/builds/{build_id}", headers=AUTH).json()
            if status["state"] != "running":
                break
            time.sleep(0.01)
        assert status["state"] == "done"
        (entry,) = client.get("/models", headers=AUTH).json()["models"]
        assert entry["printable"] is True and entry["file_sha256"] == SHA
        assert client.post(f"/models/{entry['id']}/build", headers=AUTH).status_code == 409  # printable already
        assert client.post("/models/0000000000000000/build", headers=AUTH).status_code == 404
        assert client.get("/builds/0000000000000000", headers=AUTH).status_code == 404
        assert client.post(f"/models/{entry['id']}/build").status_code == 401


def test_derived_previews_are_not_buildable(tmp_path):
    """`cad.py build <folder>` writes <NAME>.print.json only: a piece, an assembly, a name list or a probe
    preview never becomes printable by it, so they are listed with what they are and refused a build."""
    root = tmp_path / "cad"
    out = _model(root, "parts/drawer", "drawer-base")
    for name in ("drawer-base-a", "drawer-base-b", "drawer-base.assembly", "drawer-base-probe"):
        _model(root, "parts/drawer", name)
    _model(root, "parts/tags", "tag-names")
    _model(root, "parts/hook", "hook-probe")  # no hook preview beside it: still a probe
    assert (out / "drawer-base.preview.bin").is_file()
    found = {m.name: m.derived for m in scan_models(root)}
    assert found == {"drawer-base": None, "drawer-base-a": "piece", "drawer-base-b": "piece",
                     "drawer-base.assembly": "assembly", "drawer-base-probe": "probe", "tag-names": "names",
                     "hook-probe": "probe"}
    run = FakeRun()
    with _client(tmp_path, root, run) as client:
        listed = {m["name"]: m for m in client.get("/models", headers=AUTH).json()["models"]}
        assert listed["drawer-base"]["derived"] is None and listed["drawer-base-a"]["derived"] == "piece"
        refused = client.post(f"/models/{listed['drawer-base-a']['id']}/build", headers=AUTH)
        assert refused.status_code == 409 and refused.json()["error"] == "not_buildable"
        assert "piece" in refused.json()["detail"]
        assert client.post(f"/models/{listed['drawer-base']['id']}/build", headers=AUTH).status_code == 202
    assert len(run.calls) == 1


def test_a_kit_folder_never_has_pieces(tmp_path):
    """`cad.py kit` builds every kit of the folder: a kit named like another plus a dash is a kit of its own."""
    root = tmp_path / "cad"
    _model(root, "kits/desk", "desk-kit", kit=True)
    _model(root, "kits/desk", "desk-kit-small")
    assert {m.name: m.derived for m in scan_models(root)} == {"desk-kit": None, "desk-kit-small": None}


def test_a_manifest_up_to_the_services_cap_is_printable(tmp_path):
    """The agent reads manifests up to the size bambu-service takes at intake (1 MiB), not less."""
    from bambu_mcp.manifest import MAX_MANIFEST_BYTES

    root = tmp_path / "cad"
    big = {"file": "kit.3mf", "file_sha256": SHA, "padding": "x" * (200 * 1024)}
    _model(root, "parts/kit", "kit", manifest=big)
    over = {"file": "huge.3mf", "file_sha256": SHA, "padding": "x" * MAX_MANIFEST_BYTES}
    _model(root, "parts/huge", "huge", manifest=over)
    found = {m.name: m for m in scan_models(root)}
    assert found["kit"].manifest is not None and found["huge"].manifest is None
    with _client(tmp_path, root) as client:
        models = {m["name"]: m["id"] for m in client.get("/models", headers=AUTH).json()["models"]}
        served = client.get(f"/models/{models['kit']}/manifest", headers=AUTH)
        assert served.status_code == 200 and len(served.content) > 200 * 1024


def test_a_second_build_route_call_is_409(tmp_path):
    root = tmp_path / "cad"
    _model(root, "parts/bracket", "bracket")
    _model(root, "parts/hook", "hook")
    gate = threading.Event()
    with _client(tmp_path, root, FakeRun(gate=gate)) as client:
        ids = [m["id"] for m in client.get("/models", headers=AUTH).json()["models"]]
        assert client.post(f"/models/{ids[0]}/build", headers=AUTH).status_code == 202
        busy = client.post(f"/models/{ids[1]}/build", headers=AUTH)
        assert busy.status_code == 409 and busy.json()["error"] == "busy"
        gate.set()


def test_model_manifest_and_file_routes(tmp_path):
    root = tmp_path / "cad"
    _model(root, "parts/bracket", "bracket", manifest={"file": "bracket.3mf", "file_sha256": SHA})
    _model(root, "parts/hook", "hook")
    with _client(tmp_path, root) as client:
        models = {m["name"]: m["id"] for m in client.get("/models", headers=AUTH).json()["models"]}
        manifest = client.get(f"/models/{models['bracket']}/manifest", headers=AUTH)
        assert manifest.status_code == 200 and manifest.json()["file"] == "bracket.3mf"
        body = client.get(f"/models/{models['bracket']}/file", headers=AUTH)
        assert body.status_code == 200 and body.content == b"PK3MFbracket"
        assert client.get(f"/models/{models['hook']}/manifest", headers=AUTH).status_code == 404
        assert client.get(f"/models/{models['hook']}/file", headers=AUTH).status_code == 404


@pytest.mark.parametrize("name", ["../bracket.3mf", "../../secret.3mf", "sub/../../x.3mf", "C:/x.3mf"])
def test_model_file_stays_in_its_out_folder(tmp_path, name):
    root = tmp_path / "cad"
    _model(root, "parts/bracket", "bracket", manifest={"file": name, "file_sha256": SHA})
    (root / "parts" / "bracket" / "bracket.3mf").write_bytes(b"outside out")
    (root / "secret.3mf").write_bytes(b"secret")
    with _client(tmp_path, root) as client:
        (entry,) = client.get("/models", headers=AUTH).json()["models"]
        assert client.get(f"/models/{entry['id']}/file", headers=AUTH).status_code == 404


def test_model_file_over_the_cap_is_413(tmp_path, monkeypatch):
    import slice_agent.app as app_module

    monkeypatch.setattr(app_module, "MODEL_FILE_MAX", 4)
    root = tmp_path / "cad"
    _model(root, "parts/bracket", "bracket", manifest={"file": "bracket.3mf", "file_sha256": SHA})
    with _client(tmp_path, root) as client:
        (entry,) = client.get("/models", headers=AUTH).json()["models"]
        assert client.get(f"/models/{entry['id']}/file", headers=AUTH).status_code == 413


def test_a_kit_folder_with_a_printable_kit_is_not_built(tmp_path):
    root = tmp_path / "cad"
    _model(root, "parts/fish-ruler", "fish-ruler-a", kit=True, manifest={"file": "fish-ruler-a.3mf", "file_sha256": SHA})
    _model(root, "parts/fish-ruler", "fish-ruler-b", kit=True)
    with _client(tmp_path, root) as client:
        models = {m["name"]: m["id"] for m in client.get("/models", headers=AUTH).json()["models"]}
        refused = client.post(f"/models/{models['fish-ruler-b']}/build", headers=AUTH)
        assert refused.status_code == 409 and refused.json()["error"] == "printable"


# -- calibration builds (filament KB stage 5B) -------------------------------------------------------

from slice_agent.build import calibration_command  # noqa: E402
from slice_agent.models import model_id  # noqa: E402

PRINTER_TOML = """
[printer]
nozzle_mm = 0.4

[nozzles."0.4"]
min_wall_mm = 1.2

[nozzles."0.6"]
min_wall_mm = 1.8

[materials.PLA]
x = 1

[materials.PETG]
x = 1
"""


def _cad_root(tmp_path: Path) -> Path:
    root = tmp_path / "cad"
    root.mkdir()
    (root / "printer.toml").write_text(PRINTER_TOML, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    "body, argv, out",
    [
        ({"kind": "model", "folder": "temp-tower", "set": {"START_C": 250, "STEP_C": 5, "BLOCKS": 7}},
         ["build", "calibration/temp-tower", "--print-ready", "--set", "START_C=250", "--set", "STEP_C=5",
          "--set", "BLOCKS=7"], "calibration/temp-tower/out"),
        ({"kind": "model", "folder": "retraction", "set": {"VARIABLE": "length", "VALUE": 0.6}},
         ["build", "calibration/retraction", "--print-ready", "--set", "VARIABLE=length", "--set", "VALUE=0.6"],
         "calibration/retraction/out"),
        ({"kind": "model", "folder": "retraction", "set": {"VARIABLE": "speed", "VALUE": 30}},
         ["build", "calibration/retraction", "--print-ready", "--set", "VARIABLE=speed", "--set", "VALUE=30"],
         "calibration/retraction/out"),
        ({"kind": "coupon", "feature": "press", "material": "PETG", "nozzle": 0.4, "from": 0.0, "to": 0.25, "step": 0.05},
         ["coupon", "press", "--print-ready", "--material", "PETG", "--nozzle", "0.4", "--from", "0", "--to", "0.25",
          "--step", "0.05"], "calibration/coupons/out"),
        ({"kind": "coupon", "feature": "hole", "material": "petg", "nozzle": 0.4},
         ["coupon", "hole", "--print-ready", "--material", "PETG", "--nozzle", "0.4"], "calibration/coupons/out"),
    ],
)
def test_calibration_command(tmp_path, body, argv, out):
    root = _cad_root(tmp_path)
    got, out_dir = calibration_command(body, root, "uv")
    assert got == ["uv", "run", "cad.py", *argv]
    assert out_dir == root / out


@pytest.mark.parametrize(
    "body, match",
    [
        ({"kind": "model", "folder": "temp-tower", "set": {"START_C": 250, "BASE_H": 2}}, "BASE_H"),
        ({"kind": "model", "folder": "temp-tower", "set": {"BLOCKS": 13}}, "BLOCKS"),
        ({"kind": "model", "folder": "temp-tower", "set": {"START_C": 250.5}}, "START_C"),
        ({"kind": "model", "folder": "../parts", "set": {}}, "folder"),
        ({"kind": "model", "folder": "retraction", "set": {"VARIABLE": "z_hop", "VALUE": 1}}, "VARIABLE"),
        ({"kind": "model", "folder": "retraction", "set": {"VARIABLE": "length", "VALUE": 121}}, "VALUE"),
        ({"kind": "coupon", "feature": "press", "material": "PLA-CF", "nozzle": 0.4}, "PETG, PLA"),
        ({"kind": "coupon", "feature": "shaft", "material": "PLA", "nozzle": 0.4}, "feature"),
        ({"kind": "coupon", "feature": "press", "material": "PLA", "nozzle": 0.8}, "nozzle"),
        ({"kind": "coupon", "feature": "press", "material": "PLA", "nozzle": 0.4, "step": 0}, "step"),
        ({"kind": "coupon", "feature": "press", "material": "PLA", "nozzle": 0.4, "from": 0.3, "to": 0.1}, "from"),
        ({"kind": "coupon", "feature": "press", "material": "PLA", "nozzle": 0.4, "to": 3}, "to"),
        ({"kind": "coupon", "feature": "press", "material": "PLA", "nozzle": 0.4, "x": 1}, "x"),
        ({"kind": "script", "argv": ["rm"]}, "kind"),
        ("x", "object"),
    ],
)
def test_calibration_command_refuses(tmp_path, body, match):
    with pytest.raises(ValueError, match=match):
        calibration_command(body, _cad_root(tmp_path), "uv")


class CalRun:
    """``run_process`` stand-in for a calibration build: writes the model's files into out_dir."""

    def __init__(self, out_rel: str, name: str, *, write: bool = True, gate=None):
        self.out_rel, self.name, self.write, self.gate = out_rel, name, write, gate
        self.calls = []

    def __call__(self, argv, cwd, timeout_s):
        self.calls.append(list(argv))
        if self.gate is not None:
            assert self.gate.wait(10)
        if self.write:
            out = Path(cwd) / self.out_rel
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{self.name}.preview.bin").write_bytes(b"CWPV")
            (out / f"{self.name}.3mf").write_bytes(b"PK")
            (out / f"{self.name}.print.json").write_text(json.dumps({"file": f"{self.name}.3mf", "file_sha256": SHA}))
        return 0, "ok\n"


async def test_a_calibration_build_names_the_new_model(tmp_path):
    root = _cad_root(tmp_path)
    run = CalRun("calibration/coupons/out", "coupon-press-d5")
    runner = BuildRunner(root, "uv", run=run)
    argv, out_dir = calibration_command({"kind": "coupon", "feature": "press", "material": "pla", "nozzle": 0.4}, root, "uv")
    status = await _finished(runner, runner.start_calibration(argv, out_dir))
    assert status["state"] == "done"
    assert status["material"] == "PLA"  # the printer.toml key the coupon was built in
    assert status["model"] == model_id("calibration/coupons/out/coupon-press-d5.preview.bin")
    assert any(m.id == status["model"] and m.manifest is not None for m in scan_models(root))


async def test_a_calibration_build_with_a_stale_manifest_failed(tmp_path):
    root = _cad_root(tmp_path)
    out = root / "calibration/temp-tower/out"
    out.mkdir(parents=True)
    old = out / "temp-tower.print.json"
    old.write_text("{}")
    import os

    os.utime(old, (time.time() - 3600, time.time() - 3600))
    runner = BuildRunner(root, "uv", run=CalRun("calibration/temp-tower/out", "temp-tower", write=False))
    argv, out_dir = calibration_command({"kind": "model", "folder": "temp-tower", "set": {}}, root, "uv")
    status = await _finished(runner, runner.start_calibration(argv, out_dir))
    assert status["state"] == "failed" and status["detail"] == "no print manifest"
    assert "model" not in status


async def test_a_calibration_build_shares_the_one_slot(tmp_path):
    root = _cad_root(tmp_path)
    _model(root, "parts/bracket", "bracket")
    gate = threading.Event()
    runner = BuildRunner(root, "uv", run=CalRun("calibration/temp-tower/out", "temp-tower", gate=gate))
    argv, out_dir = calibration_command({"kind": "model", "folder": "temp-tower", "set": {}}, root, "uv")
    first = runner.start_calibration(argv, out_dir)
    with pytest.raises(BuildBusy):
        runner.start_calibration(argv, out_dir)
    with pytest.raises(BuildBusy):
        runner.start(_only(root))
    gate.set()
    await _finished(runner, first)


def test_calibration_build_route(tmp_path):
    root = _cad_root(tmp_path)
    run = CalRun("calibration/retraction/out", "retraction")
    with _client(tmp_path, root, run) as client:
        body = {"kind": "model", "folder": "retraction", "set": {"VARIABLE": "length", "VALUE": 0.6}}
        assert client.post("/calibration-builds", json=body).status_code == 401
        started = client.post("/calibration-builds", json=body, headers=AUTH)
        assert started.status_code == 202, started.text
        build_id = started.json()["build_id"]
        for _ in range(500):
            status = client.get(f"/builds/{build_id}", headers=AUTH).json()
            if status["state"] != "running":
                break
            time.sleep(0.01)
        assert status["state"] == "done" and status["model"] == model_id("calibration/retraction/out/retraction.preview.bin")
        assert run.calls[0][-4:] == ["--set", "VARIABLE=length", "--set", "VALUE=0.6"]
        manifest = client.get(f"/models/{status['model']}/manifest", headers=AUTH)
        assert manifest.status_code == 200
        bad = client.post("/calibration-builds", json={**body, "folder": "../parts"}, headers=AUTH)
        assert bad.status_code == 400 and bad.json()["error"] == "bad_request" and "folder" in bad.json()["detail"]
        assert client.post("/calibration-builds", content=b"{x", headers=AUTH).status_code == 400


def test_calibration_build_route_busy(tmp_path):
    root = _cad_root(tmp_path)
    gate = threading.Event()
    with _client(tmp_path, root, CalRun("calibration/temp-tower/out", "temp-tower", gate=gate)) as client:
        body = {"kind": "model", "folder": "temp-tower", "set": {"START_C": 250}}
        assert client.post("/calibration-builds", json=body, headers=AUTH).status_code == 202
        busy = client.post("/calibration-builds", json=body, headers=AUTH)
        assert busy.status_code == 409 and busy.json()["error"] == "busy"
        gate.set()


def test_calibration_build_route_without_models_dir(tmp_path):
    cfg = replace(make_cfg(tmp_path), models_dir=None)
    with TestClient(create_app(cfg, pc_agent=PcAgent().client())) as client:
        r = client.post("/calibration-builds", json={"kind": "model", "folder": "temp-tower", "set": {}}, headers=AUTH)
        assert r.status_code == 404
