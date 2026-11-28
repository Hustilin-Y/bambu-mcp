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
