"""The Mini App tab's API (/v1/): snapshot, capabilities, endpoints. Spec 2026-11-28 sections 6.1 and 6.5."""

import json
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import pytest

from bambu_mcp.app_api import SNAPSHOT_MAX, build_capabilities, build_snapshot
from bambu_mcp.config import Secrets, Settings
from bambu_mcp.mcp_server import build_mcp
from bambu_mcp.printer.link import LinkStatus
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY, PrinterState, Tray
from bambu_mcp.models import Catalog
from bambu_mcp.store.db import Store

NOW = 1_800_000_000.0
T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
SERIAL, HOST, ACCESS_CODE = "01P00SERIAL77", "192.0.2.55", "87654321"
CLIENT_TOKEN, APP_TOKEN = "client-token-123", "app-token-456"
SECRETS = Secrets(
    access_code=ACCESS_CODE, serial=SERIAL, host=HOST,
    client_tokens={"assistant": CLIENT_TOKEN}, app_tokens={"miniapp": APP_TOKEN},
)


@dataclass
class StubService:
    state: PrinterState
    link_status: LinkStatus = LinkStatus.CONNECTED
    app_notes: list = field(default_factory=list)


@dataclass
class Env:
    service: StubService
    store: Store
    settings: Settings

    def __iter__(self):
        return iter((self.service, self.store, self.settings))


def _env(tmp_path, printer="p2s", **state) -> Env:
    settings = Settings(data_dir=tmp_path, printer=printer)
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    base = replace(PrinterState.empty(), gcode_state="RUNNING", task_id="777", subtask_name="bracket", **state)
    return Env(StubService(base), store, settings)


@pytest.fixture
def api_env(tmp_path):
    env = _env(tmp_path, trays=(Tray(0, 0, "PLA", "FF0000FF", 80), Tray(0, 1, "PETG", "00FF00FF", None)))
    yield env
    env.store.close()


def test_snapshot_has_no_secrets(api_env):
    api_env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    blob = json.dumps(build_snapshot(*api_env, now=NOW), ensure_ascii=False)
    for secret in (SERIAL, HOST, ACCESS_CODE, CLIENT_TOKEN, APP_TOKEN, str(api_env.settings.data_dir)):
        assert secret not in blob


def test_snapshot_shape(api_env):
    snap = build_snapshot(*api_env, now=NOW)
    assert snap["status"]["gcode_state"] == "RUNNING"
    assert snap["printer"]["ams_units"] == 4 and "PAUSE" in snap["printer"]["stoppable_states"]
    assert [s["slot"] for s in snap["slots"]] == [1, 2]
    assert snap["slots"][0]["tray_type"] == "PLA"
    assert snap["currency"] == {"code": "UAH", "symbol": "грн"}
    assert snap["truncated"] is False and snap["pending"] == [] and snap["notes"] == []


def test_snapshot_cut_to_limit(tmp_path):
    env = _env(tmp_path)
    for i in range(300):
        env.store.add_job(f"job-{i:03d}-" + "x" * 120, "part", "{}", "a" * 64, T0)
    for i in range(30):
        env.store.open_print((f"print-{i}-" + "y" * 200, str(i), None), T0, "external")
    snap = build_snapshot(*env, now=NOW)
    assert len(json.dumps(snap, ensure_ascii=False).encode()) <= SNAPSHOT_MAX
    assert snap["jobs"][0]["name"].startswith("job-299-")
    env.store.close()


def test_snapshot_truncates_when_over_limit(tmp_path, monkeypatch):
    env = _env(tmp_path)
    for i in range(20):
        env.store.add_job(f"job-{i:03d}-" + "x" * 400, "part", "{}", "a" * 64, T0)
    monkeypatch.setattr("bambu_mcp.app_api.SNAPSHOT_MAX", 6 * 1024)
    snap = build_snapshot(*env, now=NOW)
    assert snap["truncated"] is True
    assert len(json.dumps(snap, ensure_ascii=False).encode()) <= 6 * 1024
    assert snap["jobs"][0]["name"].startswith("job-019-")
    env.store.close()


def test_a1_profile_one_external_slot(tmp_path):
    env = _env(tmp_path, printer="a1")
    assert [s["slot"] for s in build_snapshot(*env, now=NOW)["slots"]] == ["external"]
    env.store.close()


def test_a1_reported_external_tray(tmp_path):
    env = _env(tmp_path, printer="a1", trays=(Tray(EXTERNAL_AMS, EXTERNAL_TRAY, "PLA", "FFFFFFFF", None),))
    slots = build_snapshot(*env, now=NOW)["slots"]
    assert [(s["slot"], s["tray_type"]) for s in slots] == [("external", "PLA")]
    env.store.close()


def test_pending_lists_sent_unexpired_confirmations(api_env):
    store = api_env.store
    c = store.add_confirmation(None, "start", job_id=None, plate=1, gate_hash="h", payload_json="{}", now=NOW)
    store.record_sent(f"confirm:{c.id}", "4242", "🖨 Печатать «bracket»?", NOW)
    (pending,) = build_snapshot(*api_env, now=NOW + 1)["pending"]
    assert pending == {
        "message_id": "4242", "kind": "start", "text": "🖨 Печатать «bracket»?",
        "labels": ["Стол чистый, печатать", "Отмена"], "expires_at": c.expires_at,
    }
    assert c.id not in json.dumps(build_snapshot(*api_env, now=NOW + 1))


def test_pending_skips_unsent(api_env):
    api_env.store.add_confirmation(None, "stop", job_id=None, plate=None, gate_hash=None, payload_json="{}", now=NOW)
    assert build_snapshot(*api_env, now=NOW + 1)["pending"] == []


def test_pending_control_follows_the_state(api_env):
    api_env.store.record_sent("control:777", "m9", "▶️ Печать началась", NOW)
    (control,) = build_snapshot(*api_env, now=NOW)["pending"]
    assert control["kind"] == "control" and control["labels"] == ["⏸ Пауза", "Остановить…"]
    api_env.service.state = replace(api_env.service.state, gcode_state="PAUSE")
    assert build_snapshot(*api_env, now=NOW)["pending"][0]["labels"][0] == "▶️ Продолжить"
    api_env.service.state = replace(api_env.service.state, gcode_state="FINISH")
    assert build_snapshot(*api_env, now=NOW)["pending"] == []


def test_notes_are_listed(api_env):
    api_env.service.app_notes = [{"at": NOW, "text": "Печать не подготовлена: принтер занят"}]
    assert build_snapshot(*api_env, now=NOW)["notes"] == [{"at": NOW, "text": "Печать не подготовлена: принтер занят"}]


async def test_capabilities_lists_every_tool(api_env):
    _service, store, settings = api_env
    mcp = build_mcp(api_env.service, store, settings, camera=None)
    caps = await build_capabilities(mcp, settings)
    registered = await mcp.list_tools()
    assert {t["name"] for t in caps["tools"]} == {t.name for t in registered}
    assert {t["class"] for t in caps["tools"]} == {"read", "change", "destructive"}
    by_name = {t["name"]: t for t in caps["tools"]}
    assert by_name["printer_status"]["class"] == "read" and by_name["pause_print"]["class"] == "destructive"
    assert by_name["printer_status"]["summary"].startswith("Current printer state")
    assert any(b["label"] == "▶️ Продолжить" for b in caps["buttons"])
    assert caps["printer"]["model"] == settings.profile.model_name


# -- endpoints (6.1) ---------------------------------------------------------------

from starlette.testclient import TestClient  # noqa: E402

from bambu_mcp.mcp_server import build_app  # noqa: E402
from bambu_mcp.service import ControlRefused, StopRequest  # noqa: E402

APP = {"Authorization": f"Bearer {APP_TOKEN}"}
BASE_URL = "http://127.0.0.1:8765"


class EndpointService(StubService):
    def __init__(self, state):
        super().__init__(state)
        self.calls = []
        self.control_error = None
        self.preparing = False
        self.snapshot_queued = False

    async def pause_print(self):
        self.calls.append("pause")
        if self.control_error:
            raise self.control_error
        return {"task_id": "777", "job_name": "bracket"}

    async def request_stop(self):
        self.calls.append("request_stop")
        if self.control_error:
            raise self.control_error
        return StopRequest("b" * 32, "stop?")

    def start_prepare(self, job_id, plate):
        self.calls.append(("prepare", job_id, plate))
        if self.preparing:
            return False
        self.preparing = True
        return True

    def send_snapshot(self):
        self.calls.append("snapshot")
        if self.snapshot_queued:
            return False
        self.snapshot_queued = True
        return True


@pytest.fixture
def app_client(tmp_path):
    env = _env(tmp_path)
    service = EndpointService(env.service.state)
    shots = {"result": b"\xff\xd8camera"}

    async def camera():
        if isinstance(shots["result"], Exception):
            raise shots["result"]
        return shots["result"]

    app = build_app(service, env.store, SECRETS, env.settings, camera=camera)
    with TestClient(app, base_url=BASE_URL) as client:
        client.service, client.shots, client.settings, client.store = service, shots, env.settings, env.store
        yield client
    env.store.close()


def test_snapshot_endpoint(app_client):
    r = app_client.get("/v1/snapshot", headers=APP)
    assert r.status_code == 200 and r.json()["status"]["gcode_state"] == "RUNNING"
    assert app_client.get("/v1/snapshot", headers={"Authorization": f"Bearer {CLIENT_TOKEN}"}).status_code == 403


def test_capabilities_endpoint(app_client):
    r = app_client.get("/v1/capabilities", headers=APP)
    assert r.status_code == 200 and any(t["name"] == "printer_status" for t in r.json()["tools"])


def test_pause_endpoint(app_client):
    r = app_client.post("/v1/pause", headers=APP)
    assert r.status_code == 200 and r.json() == {"sent": "pause"}


def test_pause_refused_when_not_connected(app_client):
    app_client.service.control_error = ControlRefused("the printer is not connected (link disconnected), nothing was sent")
    r = app_client.post("/v1/pause", headers=APP)
    assert r.status_code == 409 and "not connected" in r.json()["error"]


def test_request_stop_endpoint(app_client):
    r = app_client.post("/v1/request-stop", headers=APP)
    assert r.status_code == 202 and r.json() == {"asked": True}
    assert "b" * 32 not in r.text


def test_prepare_runs_in_background(app_client):
    r = app_client.post("/v1/prepare", json={"job_id": 7, "plate": 1}, headers=APP)
    assert r.status_code == 202 and r.json() == {"pending": True}
    assert app_client.service.calls[-1] == ("prepare", 7, 1)
    assert app_client.post("/v1/prepare", json={"job_id": 7, "plate": 1}, headers=APP).status_code == 409


@pytest.mark.parametrize("body", [None, {}, {"job_id": "7"}, {"job_id": 7, "plate": 0}, {"job_id": True, "plate": 1}, [1]])
def test_prepare_bad_body(app_client, body):
    r = app_client.post("/v1/prepare", json=body, headers=APP)
    assert r.status_code == 422
    assert not any(isinstance(c, tuple) for c in app_client.service.calls)


def test_snapshot_to_telegram(app_client):
    assert app_client.post("/v1/snapshot-to-telegram", headers=APP).status_code == 202
    assert app_client.post("/v1/snapshot-to-telegram", headers=APP).status_code == 409


def test_v1_has_no_start_resume_stop_route(app_client):
    paths = {getattr(r, "path", "") for r in app_client.app.router.routes}
    assert {"/v1/snapshot", "/v1/pause", "/v1/prepare"} <= paths
    assert not any(word in p for p in paths if p.startswith("/v1/") for word in ("start", "resume", "confirm"))
    assert "/v1/stop" not in paths


# -- files (phase 2, section 7) ---------------------------------------------------------

from bambu_mcp.camera import CameraBusy  # noqa: E402
from bambu_mcp.jobs import job_dir  # noqa: E402


def test_camera_jpeg(app_client):
    r = app_client.get("/v1/camera.jpg", headers=APP)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == b"\xff\xd8camera"


def test_camera_busy_or_failed(app_client):
    app_client.shots["result"] = CameraBusy()
    r = app_client.get("/v1/camera.jpg", headers=APP)
    assert r.status_code == 409 and r.json()["error"] == "камера занята"
    app_client.shots["result"] = None
    assert app_client.get("/v1/camera.jpg", headers=APP).status_code == 503


def test_plate_png(app_client):
    folder = job_dir(app_client.settings, 7)
    folder.mkdir(parents=True)
    (folder / "plate-1.png").write_bytes(b"\x89PNGplate")
    r = app_client.get("/v1/jobs/7/plates/1.png", headers=APP)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content == b"\x89PNGplate"
    missing = app_client.get("/v1/jobs/7/plates/2.png", headers=APP)
    assert missing.status_code == 404 and "нарежь заново" in missing.json()["error"]
    assert str(app_client.settings.data_dir) not in missing.text


@pytest.mark.parametrize("path", ["/v1/jobs/x/plates/1.png", "/v1/jobs/7/plates/0.png", "/v1/jobs/-1/plates/1.png",
                                  "/v1/jobs/7/plates/..%2F..%2Fbambu.png"])
def test_plate_png_bad_values(app_client, path):
    assert app_client.get(path, headers=APP).status_code == 404


def test_files_need_the_app_token(app_client):
    assert app_client.get("/v1/camera.jpg", headers={"Authorization": f"Bearer {CLIENT_TOKEN}"}).status_code == 403



def test_snapshot_says_which_plates_have_a_picture(tmp_path):
    env = _env(tmp_path)
    job_id = env.store.add_job("bracket", "kit", "{}", "a" * 64, T0)
    env.store._conn().execute(
        "UPDATE jobs SET result_json = ? WHERE id = ?",
        (json.dumps({"plates": [{"index": 1, "minutes": 5, "grams": {"PLA": 1}}, {"index": 2, "minutes": 5, "grams": {"PLA": 1}}]}), job_id),
    )
    env.store._conn().commit()
    folder = job_dir(env.settings, job_id)
    folder.mkdir(parents=True)
    (folder / "plate-1.png").write_bytes(b"png")
    (job,) = build_snapshot(*env, now=NOW)["jobs"]
    assert [(p["index"], p["picture"]) for p in job["plates"]] == [(1, True), (2, False)]
    env.store.close()



# -- the 3D catalog (phase 3, section 8.2) --------------------------------------------------


def test_models_endpoints(app_client):
    root = app_client.settings.data_dir / "cad"
    out = root / "parts" / "lamp" / "out"
    out.mkdir(parents=True)
    (out / "lamp.preview.bin").write_bytes(b"CWPVlamp")
    app_client.service.catalog = Catalog(replace(app_client.settings, models_root=root), app_client.store)
    listed = app_client.get("/v1/models", headers=APP)
    assert listed.status_code == 200
    (entry,) = listed.json()["models"]
    assert entry["name"] == "lamp" and entry["source"] == "server" and str(root) not in listed.text
    preview = app_client.get(f"/v1/models/{entry['id']}/preview.bin", headers=APP)
    assert preview.status_code == 200 and preview.content == b"CWPVlamp"
    assert preview.headers["content-type"] == "application/octet-stream"
    assert app_client.get(f"/v1/models/{entry['id']}/png", headers=APP).status_code == 404
    assert app_client.get("/v1/models/p-..%2F..%2Fx/preview.bin", headers=APP).status_code == 404


def test_snapshot_names_a_job_model(app_client):
    store, settings = app_client.store, app_client.settings
    job_id = store.add_job("lamp", "part", "{}", "a" * 64, T0)
    folder = job_dir(settings, job_id)
    folder.mkdir(parents=True)
    (folder / "preview.bin").write_bytes(b"CWPV")
    app_client.service.catalog = Catalog(settings, store)
    (job,) = app_client.get("/v1/snapshot", headers=APP).json()["jobs"]
    assert job["model_id"] == f"j-{job_id}"
