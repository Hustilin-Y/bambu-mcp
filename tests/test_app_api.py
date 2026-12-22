"""The Mini App tab's API (/v1/): snapshot, capabilities, endpoints. Spec 2026-11-28 sections 6.1 and 6.5."""

import json
import os
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import pytest

from bambu_mcp.app_api import MODELS_BYTES, MODELS_SHOWN, SNAPSHOT_MAX, build_capabilities, build_snapshot, models_page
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
    local_key: str | None = None
    low_checks: int = 0

    def check_low_stock(self):
        self.low_checks += 1
        return []

    def print_key(self, state: PrinterState) -> str | None:
        return self.local_key or state.task_id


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
        "labels": ["Стол чистый, печатать", "Отмена"], "expires_at": c.expires_at, "facts": None,
    }
    assert c.id not in json.dumps(build_snapshot(*api_env, now=NOW + 1))


FACTS = {"job_id": 0, "name": "bracket", "plate": 1, "slot": 2, "material": "PETG", "color": "синий",
         "color_hex": "#0000FF", "grams": 28.0, "spool_grams": 994, "minutes": 85, "cost": 30.99,
         "plate_type": "Textured PEI Plate"}


def _start(store, job_id, facts=True):
    payload = {"file": "x.gcode.3mf", "plate": 1, **({"facts": {**FACTS, "job_id": job_id}} if facts else {})}
    c = store.add_confirmation(None, "start", job_id=job_id, plate=1, gate_hash="h", payload_json=json.dumps(payload), now=NOW)
    store.record_sent(f"confirm:{c.id}", "4242", "🖨 Печатать «bracket»?", NOW)
    return c


def test_pending_start_carries_the_checklist_facts(api_env):
    store = api_env.store
    job_id = store.add_job("bracket", "part", "{}", "a" * 64, T0)
    store.update_job(job_id, status="sliced", sliced_file="bracket-1-p1.gcode.3mf", result_json="{}")
    _start(store, job_id)
    (pending,) = build_snapshot(*api_env, now=NOW + 1)["pending"]
    assert pending["facts"] == {**FACTS, "job_id": job_id, "on_server": False}
    cache = api_env.settings.data_dir / "print-cache"
    cache.mkdir(parents=True)
    (cache / "bracket-1-p1.gcode.3mf").write_bytes(b"sliced")
    assert build_snapshot(*api_env, now=NOW + 1)["pending"][0]["facts"]["on_server"] is True


def test_pending_start_without_facts_gives_null(api_env):
    store = api_env.store
    job_id = store.add_job("bracket", "part", "{}", "a" * 64, T0)
    _start(store, job_id, facts=False)  # sent before the service kept them
    c = store.add_confirmation(None, "start", job_id=job_id, plate=1, gate_hash="h", payload_json="not json", now=NOW)
    store.record_sent(f"confirm:{c.id}", "4243", "🖨 Печатать?", NOW)
    assert [p["facts"] for p in build_snapshot(*api_env, now=NOW + 1)["pending"]] == [None, None]


def test_pending_stop_has_no_facts(api_env):
    c = api_env.store.add_confirmation(None, "stop", job_id=None, plate=None, gate_hash=None, payload_json="{}", now=NOW)
    api_env.store.record_sent(f"confirm:{c.id}", "77", "⏹ Остановить?", NOW)
    (pending,) = build_snapshot(*api_env, now=NOW + 1)["pending"]
    assert "facts" not in pending


def test_snapshot_names_the_apps_prepare_in_flight(api_env):
    assert build_snapshot(*api_env, now=NOW)["preparing"] is None
    api_env.service.app_preparing = lambda: {"job_id": 7, "plate": 2}
    assert build_snapshot(*api_env, now=NOW)["preparing"] == {"job_id": 7, "plate": 2}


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


def test_pending_control_by_the_print_key(api_env):
    # a print started on the printer screen reports task id 0: its control message has a local key
    api_env.service.state = replace(api_env.service.state, task_id="0")
    api_env.service.local_key = "l0123456789ab"
    api_env.store.record_sent("control:l0123456789ab", "m9", "▶️ Печать началась", NOW)
    (control,) = build_snapshot(*api_env, now=NOW)["pending"]
    assert control["message_id"] == "m9" and control["labels"] == ["⏸ Пауза", "Остановить…"]


def test_notes_are_listed_until_their_time_is_over(api_env):
    note = {"at": NOW - 60, "until": NOW + 1, "text": "Печать не подготовлена: принтер занят"}
    api_env.service.app_notes = [{"at": NOW - 200, "until": NOW, "text": "Печать началась"}, note]
    assert build_snapshot(*api_env, now=NOW)["notes"] == [note]
    assert build_snapshot(*api_env, now=NOW + 1)["notes"] == []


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

    plate_error = None
    frames: dict = {}

    async def remember_empty_plate(self, plate_type=None):
        self.calls.append(("remember", plate_type))
        if self.plate_error is not None:
            raise self.plate_error
        return {"plate_type": plate_type or "Textured PEI Plate", "taken_at": 5.0, "replaced": True}

    def start_frame(self, message_id):
        return self.frames.get(message_id)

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


def test_plate_reference_endpoint_ok(app_client):
    r = app_client.post("/v1/plate-reference", json={"plate_type": "Cool Plate"}, headers=APP)
    assert r.status_code == 200 and r.json() == {"plate_type": "Cool Plate", "taken_at": 5.0, "replaced": True}
    r = app_client.post("/v1/plate-reference", json={}, headers=APP)
    assert r.status_code == 200 and app_client.service.calls[-1] == ("remember", None)


def test_plate_reference_endpoint_refused_409(app_client):
    from bambu_mcp.service import PlateRefRefused

    app_client.service.plate_error = PlateRefRefused(["принтер печатает", "ещё"], "busy")
    r = app_client.post("/v1/plate-reference", json={}, headers=APP)
    assert r.status_code == 409 and r.json()["error"] == "Принтер печатает. Ещё."


@pytest.mark.parametrize("body", [{"plate_type": 3}, {"plate_type": ""}, {"plate_type": "x" * 65}, [1]])
def test_plate_reference_endpoint_bad_body(app_client, body):
    assert app_client.post("/v1/plate-reference", json=body, headers=APP).status_code == 422
    assert not any(isinstance(c, tuple) and c[0] == "remember" for c in app_client.service.calls)


def test_plate_frame_endpoint(app_client):
    app_client.service.frames = {"901": b"\xff\xd8judged"}
    r = app_client.get("/v1/plate-frame/901.jpg", headers=APP)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == b"\xff\xd8judged"
    missing = app_client.get("/v1/plate-frame/902.jpg", headers=APP)
    assert missing.status_code == 404 and missing.json()["error"]
    assert app_client.get("/v1/plate-frame/x1.jpg", headers=APP).status_code == 404


def test_plate_routes_need_the_app_token(app_client):
    mcp_token = {"Authorization": f"Bearer {CLIENT_TOKEN}"}
    assert app_client.post("/v1/plate-reference", json={}, headers=mcp_token).status_code == 403
    assert app_client.get("/v1/plate-frame/901.jpg", headers=mcp_token).status_code == 403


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
    assert listed.json()["total"] == 1


def _entries(count, name="m"):
    return [{"id": f"s-{i:016x}", "name": name, "built_at": 10_000 - i} for i in range(count)]


def test_models_list_has_total():
    assert models_page(_entries(3)) == {"models": _entries(3), "total": 3}


def test_models_list_caps_count():
    page = models_page(_entries(350))
    assert MODELS_SHOWN == 300 and len(page["models"]) == 300 and page["total"] == 350
    assert page["models"][0]["id"] == "s-0000000000000000"  # the newest first, the oldest cut


def test_models_list_caps_bytes():
    page = models_page(_entries(300, name="модель" * 90))  # about 1.2 KB each
    size = len(json.dumps(page["models"], ensure_ascii=False).encode())
    assert MODELS_BYTES == 192 * 1024 and size <= MODELS_BYTES and page["total"] == 300
    assert 100 < len(page["models"]) < 300 and page["models"][0]["id"] == "s-0000000000000000"


def test_snapshot_names_a_job_model(app_client):
    store, settings = app_client.store, app_client.settings
    job_id = store.add_job("lamp", "part", "{}", "a" * 64, T0)
    folder = job_dir(settings, job_id)
    folder.mkdir(parents=True)
    (folder / "preview.bin").write_bytes(b"CWPV")
    app_client.service.catalog = Catalog(settings, store)
    (job,) = app_client.get("/v1/snapshot", headers=APP).json()["jobs"]
    assert job["model_id"] == f"j-{job_id}"


def test_snapshot_says_whether_the_sliced_file_is_on_the_server(tmp_path):
    env = _env(tmp_path)
    kept = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    gone = env.store.add_job("hook", "part", "{}", "b" * 64, T0)
    for job_id, name in ((kept, "bracket-1-p1.gcode.3mf"), (gone, "hook-2-p1.gcode.3mf")):
        env.store.update_job(job_id, status="sliced", sliced_file=name, result_json="{}")
    cache = env.settings.data_dir / "print-cache"
    cache.mkdir(parents=True)
    (cache / "bracket-1-p1.gcode.3mf").write_bytes(b"sliced")
    jobs = {j["id"]: j["on_server"] for j in build_snapshot(*env, now=NOW)["jobs"]}
    assert jobs == {kept: True, gone: False}
    env.store.close()



# -- toolpaths (spec 18.4) ------------------------------------------------------------------


def test_toolpath_route(app_client):
    job_id = app_client.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    app_client.store.update_job(job_id, status="sliced", sliced_file="bracket-1-p1.gcode.3mf", result_json="{}")
    assert job_id != 8
    folder = job_dir(app_client.settings, job_id)
    folder.mkdir(parents=True)
    (folder / "toolpath.bin").write_bytes(b"CWTPdata")
    r = app_client.get(f"/v1/jobs/{job_id}/toolpath.bin", headers=APP)
    assert r.status_code == 200 and r.content == b"CWTPdata"
    assert r.headers["content-type"] == "application/octet-stream" and r.headers["cache-control"] == "no-store"
    missing = app_client.get("/v1/jobs/8/toolpath.bin", headers=APP)
    assert missing.status_code == 404 and missing.json()["error"] == "траекторий нет, нарежь заново"
    assert str(app_client.settings.data_dir) not in missing.text
    assert app_client.get("/v1/jobs/0/toolpath.bin", headers=APP).status_code == 404
    assert app_client.get(f"/v1/jobs/{job_id}/toolpath.bin", headers={"Authorization": f"Bearer {CLIENT_TOKEN}"}).status_code == 403


def test_toolpath_route_needs_a_sliced_file(app_client):
    """The snapshot shows no toolpaths for a job without its sliced file: the route serves none either."""
    job_id = app_client.store.add_job("hook", "part", "{}", "b" * 64, T0)
    folder = job_dir(app_client.settings, job_id)
    folder.mkdir(parents=True)
    (folder / "toolpath.bin").write_bytes(b"CWTPdata")
    r = app_client.get(f"/v1/jobs/{job_id}/toolpath.bin", headers=APP)
    assert r.status_code == 404 and r.json()["error"] == "траекторий нет, нарежь заново"
    assert app_client.get("/v1/jobs/9999/toolpath.bin", headers=APP).status_code == 404  # no such job


def test_snapshot_says_whether_a_job_has_toolpaths(tmp_path):
    env = _env(tmp_path)
    drawn = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    old = env.store.add_job("hook", "part", "{}", "b" * 64, T0)
    for job_id, name in ((drawn, "bracket-1-p1.gcode.3mf"), (old, "hook-2-p1.gcode.3mf")):
        env.store.update_job(job_id, status="sliced", sliced_file=name, result_json="{}")
    folder = job_dir(env.settings, drawn)
    folder.mkdir(parents=True)
    (folder / "toolpath.bin").write_bytes(b"CWTP")
    os.utime(folder / "toolpath.bin", (1_700_000_000.25, 1_700_000_000.25))
    jobs = {j["id"]: j["toolpath"] for j in build_snapshot(*env, now=NOW)["jobs"]}
    assert jobs == {drawn: 1_700_000_000_250, old: None}  # a version: a new file is a new number
    env.store.close()


def test_snapshot_says_when_the_toolpaths_of_a_slice_failed(tmp_path):
    env = _env(tmp_path)
    failed = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    old = env.store.add_job("hook", "part", "{}", "b" * 64, T0)
    unsliced = env.store.add_job("clip", "part", "{}", "c" * 64, T0)
    for job_id, name in ((failed, "bracket-1-p1.gcode.3mf"), (old, "hook-2-p1.gcode.3mf")):
        env.store.update_job(job_id, status="sliced", sliced_file=name, result_json="{}")
    for job_id in (failed, unsliced):
        folder = job_dir(env.settings, job_id)
        folder.mkdir(parents=True)
        (folder / "toolpath.failed").write_bytes(b"")
    jobs = {j["id"]: (j["toolpath"], j["toolpath_failed"]) for j in build_snapshot(*env, now=NOW)["jobs"]}
    assert jobs == {failed: (None, True), old: (None, False), unsliced: (None, False)}
    env.store.close()

# -- from a model to a print (phase 4, section 14) ----------------------------------------------

from bambu_mcp.jobs import JobBusy, JobError  # noqa: E402
from bambu_mcp.proposal import SlotUnusable  # noqa: E402


class FlowService(EndpointService):
    def __init__(self, state):
        super().__init__(state)
        self.raise_next: Exception | None = None
        self.job_answer: int | None = 5

    def _maybe_raise(self):
        if self.raise_next is not None:
            error, self.raise_next = self.raise_next, None
            raise error

    def start_build(self, model_id):
        self.calls.append(("build", model_id))
        self._maybe_raise()

    async def start_model_job(self, model_id):
        self.calls.append(("job", model_id))
        self._maybe_raise()
        return self.job_answer

    def start_slice(self, job_id, explicit=None, *, slot=None, goal=None):
        self.calls.append(("slice", job_id, slot, goal))
        self._maybe_raise()

    def start_evaluate(self, job_id, goal=None, explicit=None, slot=None):
        self.calls.append(("evaluate", job_id, goal, slot))
        self._maybe_raise()

    async def choose_variant(self, job_id, n):
        self.calls.append(("variant", job_id, n))
        self._maybe_raise()
        return "proposal"

    def model_tasks(self):
        return {"p-" + "a" * 16: {"kind": "build", "state": "running", "started_at": 1.0, "elapsed_s": 4.0}}

    def eval_progress(self, job_id):
        return {"done": 2, "total": 6, "variants": []} if job_id == 1 else None


@pytest.fixture
def flow_client(tmp_path):
    env = _env(tmp_path)
    service = FlowService(env.service.state)
    app = build_app(service, env.store, SECRETS, env.settings)
    with TestClient(app, base_url=BASE_URL) as client:
        client.service, client.store, client.settings = service, env.store, env.settings
        yield client
    env.store.close()


MODEL = "p-" + "a" * 16


def test_build_route(flow_client):
    r = flow_client.post(f"/v1/models/{MODEL}/build", headers=APP)
    assert r.status_code == 202 and r.json() == {"pending": True}
    assert flow_client.service.calls[-1] == ("build", MODEL)


@pytest.mark.parametrize("error, code", [
    (KeyError("no model"), 404), (ValueError("модель уже готова к печати"), 422), (JobBusy("на ПК уже идёт сборка"), 409),
])
def test_build_route_errors(flow_client, error, code):
    flow_client.service.raise_next = error
    r = flow_client.post(f"/v1/models/{MODEL}/build", headers=APP)
    assert r.status_code == code and r.json()["error"]


@pytest.mark.parametrize("model", ["j-5", "x-" + "a" * 16, "p-" + "a" * 15, "p-" + "A" * 16])
def test_model_routes_refuse_odd_ids(flow_client, model):
    assert flow_client.post(f"/v1/models/{model}/build", headers=APP).status_code == 404
    assert flow_client.post(f"/v1/models/{model}/job", headers=APP).status_code == 404
    assert flow_client.service.calls == []


def test_job_route(flow_client):
    r = flow_client.post(f"/v1/models/{MODEL}/job", headers=APP)
    assert r.status_code == 200 and r.json() == {"job_id": 5}
    flow_client.service.job_answer = None
    r = flow_client.post(f"/v1/models/{MODEL}/job", headers=APP)
    assert r.status_code == 202 and r.json() == {"pending": True}
    flow_client.service.raise_next = JobError("manifest: bad")
    r = flow_client.post(f"/v1/models/{MODEL}/job", headers=APP)
    assert r.status_code == 422 and "задание не создано" in r.json()["error"]


def test_slice_route(flow_client):
    r = flow_client.post("/v1/jobs/3/slice", json={"slot": 0, "goal": "strength"}, headers=APP)
    assert r.status_code == 202
    assert flow_client.service.calls[-1] == ("slice", 3, 0, "strength")
    r = flow_client.post("/v1/jobs/3/slice", json={}, headers=APP)
    assert r.status_code == 202 and flow_client.service.calls[-1] == ("slice", 3, None, None)


@pytest.mark.parametrize("body", [{"slot": -1}, {"slot": "1"}, {"slot": True}, {"goal": 5}, {"goal": "x" * 200}, [1]])
def test_slice_route_bad_body(flow_client, body):
    assert flow_client.post("/v1/jobs/3/slice", json=body, headers=APP).status_code == 422
    assert flow_client.service.calls == []


@pytest.mark.parametrize("error, code", [
    (KeyError("no job"), 404), (JobBusy("busy"), 409), (SlotUnusable(3, ()), 422), (ValueError("unknown goal"), 422),
])
def test_slice_route_errors(flow_client, error, code):
    flow_client.service.raise_next = error
    r = flow_client.post("/v1/jobs/3/slice", json={}, headers=APP)
    assert r.status_code == code and r.json()["error"]


def test_evaluate_route_passes_the_slot_with_the_run(flow_client):
    r = flow_client.post("/v1/jobs/3/evaluate", json={"slot": 2, "goal": "speed"}, headers=APP)
    assert r.status_code == 202
    assert flow_client.service.calls == [("evaluate", 3, "speed", 2)]


def test_a_slot_out_of_range_is_said_in_russian(flow_client):
    flow_client.service.raise_next = ValueError("slot must be 0 (external spool) or 1..16")
    r = flow_client.post("/v1/jobs/3/slice", json={"slot": 40}, headers=APP)
    assert r.status_code == 422 and r.json()["error"] == "такого слота у принтера нет"


def test_evaluate_route_refuses_a_kit_in_russian(flow_client):
    flow_client.service.raise_next = ValueError("job 3 is a kit: the evaluation runs for parts only")
    r = flow_client.post("/v1/jobs/3/evaluate", json={}, headers=APP)
    assert r.status_code == 422 and "набор" in r.json()["error"]


def test_variant_route_chooses_then_slices(flow_client):
    r = flow_client.post("/v1/jobs/3/variant", json={"n": 2}, headers=APP)
    assert r.status_code == 202
    assert flow_client.service.calls[-2:] == [("variant", 3, 2), ("slice", 3, None, None)]
    for bad in ({}, {"n": 0}, {"n": "2"}):
        assert flow_client.post("/v1/jobs/3/variant", json=bad, headers=APP).status_code == 422


def test_flow_routes_need_the_app_token(flow_client):
    client_auth = {"Authorization": f"Bearer {CLIENT_TOKEN}"}
    for path in (f"/v1/models/{MODEL}/build", f"/v1/models/{MODEL}/job", "/v1/jobs/3/slice",
                 "/v1/jobs/3/evaluate", "/v1/jobs/3/variant"):
        assert flow_client.post(path, json={}, headers=client_auth).status_code == 403
        assert flow_client.post(path, json={}).status_code == 401
    assert flow_client.service.calls == []


def test_snapshot_shows_tasks_goals_and_job_choices(tmp_path):
    env = _env(tmp_path)
    service = FlowService(env.service.state)
    job_id = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    variants = {"state": "done", "chosen": 2, "variants": [
        {"n": 1, "status": "ok", "minutes": 70.0, "grams": 18.04, "cost": 9.123, "settings": {}},
        {"n": 2, "status": "ok", "minutes": 52.0, "grams": 15.0, "cost": 7.0, "settings": {}},
        {"n": 3, "status": "failed", "settings": {}, "error": "x"},
    ]}
    env.store.update_job(job_id, slot=2, goal_json=json.dumps({"primary": "speed", "secondary": None, "source": "owner"}),
                         variants_json=json.dumps(variants))
    snapshot = build_snapshot(service, env.store, env.settings, now=NOW)
    assert snapshot["tasks"][MODEL]["state"] == "running"
    assert {"key": "speed", "label": "Быстро"} in snapshot["goals"]
    (job,) = snapshot["jobs"]
    assert (job["slot"], job["goal"]) == (2, "speed")
    assert job["progress"] == {"done": 2, "total": 6, "variants": []}
    assert job["variants"] == [
        {"n": 1, "minutes": 70.0, "grams": 18.0, "cost": 9.12, "ok": True, "chosen": False},
        {"n": 2, "minutes": 52.0, "grams": 15.0, "cost": 7.0, "ok": True, "chosen": True},
        {"n": 3, "minutes": None, "grams": None, "cost": None, "ok": False, "chosen": False},
    ]
    env.store.close()


def test_snapshot_without_the_new_service_parts(api_env):
    snapshot = build_snapshot(*api_env, now=NOW)
    assert snapshot["tasks"] == {} and snapshot["goals"]


def test_snapshot_stays_under_its_cap_with_many_variants(tmp_path, monkeypatch):
    env = _env(tmp_path)
    many = {"state": "done", "chosen": 1, "variants": [
        {"n": n, "status": "ok", "minutes": 70.0, "grams": 18.0, "cost": 9.0, "settings": {}} for n in range(1, 7)]}
    for i in range(20):
        job_id = env.store.add_job(f"part-{i}-" + "x" * 80, "part", "{}", "a" * 64, T0)
        env.store.update_job(job_id, variants_json=json.dumps(many))
    import bambu_mcp.app_api as app_api

    monkeypatch.setattr(app_api, "SNAPSHOT_MAX", 6000)
    snapshot = build_snapshot(env.service, env.store, env.settings, now=NOW)
    assert len(json.dumps(snapshot, ensure_ascii=False).encode()) <= 6000
    assert snapshot["jobs"]  # variants go before jobs
    env.store.close()


# -- UX step 2: the hero's facts (design 15.4) -----------------------------------------------

from bambu_mcp.printer.state import Hms  # noqa: E402


@pytest.mark.parametrize("tray, slot", [(3, 4), (0, 1), (254, "external"), (255, None), (None, None), (40, None)])
def test_snapshot_names_the_slot_in_use(tmp_path, tray, slot):
    env = _env(tmp_path, tray_now=tray, plate=2)
    status = build_snapshot(*env, now=NOW)["status"]
    assert status["slot_in_use"] == slot and status["plate"] == 2
    env.store.close()


def test_snapshot_hms_carries_the_service_text(tmp_path):
    env = _env(tmp_path, hms=(Hms(0x03000100, 0x00010007),))
    env.service.hms_text = lambda code: f"text for {code}"
    (entry,) = build_snapshot(*env, now=NOW)["status"]["hms"]
    assert entry["text"] == f"text for {entry['code']}"
    del env.service.hms_text
    (entry,) = build_snapshot(*env, now=NOW)["status"]["hms"]
    assert entry["text"] is None
    env.store.close()


def test_snapshot_lists_the_filaments_of_a_multi_colour_job(tmp_path):
    env = _env(tmp_path)
    manifest = {"filaments": [{"index": 1, "material": "PLA", "color": "#FFFFFF"},
                              {"index": 3, "material": "PLA", "color": "#792B36"}]}
    multi = env.store.add_job("paw", "part", json.dumps(manifest), "a" * 64, T0)
    env.store.update_job(multi, slots_json='{"3": 4}')
    single = env.store.add_job("hook", "part", "{}", "b" * 64, T0)
    jobs = {j["id"]: j for j in build_snapshot(*env, now=NOW)["jobs"]}
    assert jobs[multi]["filaments"] == [
        {"index": 1, "material": "PLA", "color": "#FFFFFF", "slot": None},
        {"index": 3, "material": "PLA", "color": "#792B36", "slot": 4},
    ]
    assert "filaments" not in jobs[single]
    env.store.close()


# -- the visual step's data (plan 2026-12-03-print-tab-visual, Task 2) -------------------------

from bambu_mcp.mcp_server import _status  # noqa: E402

TELEMETRY_KEYS = {"nozzle", "nozzle_target", "bed", "bed_target", "chamber", "fan_part", "fan_aux",
                  "fan_chamber", "speed_level", "speed_percent"}


def test_snapshot_carries_the_telemetry(tmp_path):
    env = _env(tmp_path, nozzle_temp=254.6, nozzle_target=255.0, bed_temp=70.0, bed_target=70.0,
               chamber_temp=39.0, fan_part=90, fan_aux=50, fan_chamber=50, speed_level=2, speed_percent=100)
    assert build_snapshot(*env, now=NOW)["status"]["telemetry"] == {
        "nozzle": 255, "nozzle_target": 255, "bed": 70, "bed_target": 70, "chamber": 39, "fan_part": 90,
        "fan_aux": 50, "fan_chamber": 50, "speed_level": 2, "speed_percent": 100}
    env.store.close()


def test_snapshot_telemetry_is_null_before_a_report(api_env):
    telemetry = build_snapshot(*api_env, now=NOW)["status"]["telemetry"]
    assert set(telemetry) == TELEMETRY_KEYS and all(v is None for v in telemetry.values())


def test_the_mcp_status_shape_has_no_telemetry(api_env):
    assert "telemetry" not in _status(api_env.service.state, LinkStatus.CONNECTED)


def test_snapshot_names_the_running_job_and_plate(tmp_path):
    env = _env(tmp_path, gcode_start_time="1700000000")
    job_id = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    other = env.store.open_print(("bracket", "776", "1700000000"), T0, "job")
    env.store.set_print_fields(other, job_id=job_id, plate=1)
    status = build_snapshot(*env, now=NOW)["status"]
    assert (status["job_id"], status["job_plate"]) == (None, None)  # another print's row
    row = env.store.open_print(("bracket", "777", "1700000000"), T0, "job")
    env.store.set_print_fields(row, job_id=job_id, plate=2)
    status = build_snapshot(*env, now=NOW)["status"]
    assert (status["job_id"], status["job_plate"]) == (job_id, 2)
    env.store.close()


def test_snapshot_running_job_is_null_for_a_print_started_elsewhere(tmp_path):
    env = _env(tmp_path)
    env.store.open_print(("bracket", "777", None), T0, "external")
    status = build_snapshot(*env, now=NOW)["status"]
    assert (status["job_id"], status["job_plate"]) == (None, None)
    env.store.close()


# -- toolpaths of a print started elsewhere (plan 2026-12-03-print-tab-visual, Task 13) -----------------------

FOREIGN_CWTP = b"CWTP" + (2).to_bytes(2, "little") + bytes(2) + (1).to_bytes(2, "little") + (3).to_bytes(2, "little") + b"rest"


def _foreign_file(settings, print_id, data=FOREIGN_CWTP):
    from bambu_mcp.foreign import FOREIGN_DIR, toolpath_file

    path = toolpath_file(settings.data_dir / FOREIGN_DIR, print_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_snapshot_gives_a_foreign_print_its_toolpaths(tmp_path):
    env = _env(tmp_path, gcode_start_time="1700000000")
    row = env.store.open_print(("bracket", "777", "1700000000"), T0, "external")
    status = build_snapshot(*env, now=NOW)["status"]
    assert not {"toolpath", "toolpath_kb", "toolpath_plate", "toolpath_print"} & set(status)  # not built yet
    path = _foreign_file(env.settings, row)
    status = build_snapshot(*env, now=NOW)["status"]
    assert status["toolpath_print"] == row and status["toolpath_plate"] == 3 and status["toolpath_kb"] == 1
    assert status["toolpath"] == round(path.stat().st_mtime * 1000) and status["job_id"] is None
    assert str(env.settings.data_dir) not in json.dumps(status)
    env.store.close()


def test_snapshot_shows_no_foreign_toolpaths_for_our_job_or_another_print(tmp_path):
    env = _env(tmp_path, gcode_start_time="1700000000")
    job_id = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    old = env.store.open_print(("bracket", "776", "1700000000"), T0, "external")
    _foreign_file(env.settings, old)  # an earlier print's file, not the running one's
    row = env.store.open_print(("bracket", "777", "1700000000"), T0, "job")
    env.store.set_print_fields(row, job_id=job_id, plate=1)
    _foreign_file(env.settings, row)
    assert "toolpath" not in build_snapshot(*env, now=NOW)["status"]
    env.store.close()


def test_snapshot_ignores_a_foreign_file_that_is_not_toolpaths(tmp_path):
    env = _env(tmp_path, gcode_start_time="1700000000")
    row = env.store.open_print(("bracket", "777", "1700000000"), T0, "external")
    _foreign_file(env.settings, row, b"CW")
    assert "toolpath" not in build_snapshot(*env, now=NOW)["status"]
    env.store.close()


def test_foreign_toolpath_route_serves_only_a_foreign_prints_file(app_client, monkeypatch):
    from slice_agent import toolpath

    built = []
    monkeypatch.setattr(toolpath, "build_toolpaths", lambda *a, **k: built.append(a))
    row = app_client.store.open_print(("bracket", "777", None), T0, "external")
    missing = app_client.get(f"/v1/prints/{row}/toolpath.bin", headers=APP)
    assert missing.status_code == 404 and missing.json()["error"] == "траекторий этой печати нет"
    assert str(app_client.settings.data_dir) not in missing.text
    assert not any((app_client.settings.data_dir / "foreign").glob("*.toolpath.bin")) and built == []  # never built here
    _foreign_file(app_client.settings, row)
    r = app_client.get(f"/v1/prints/{row}/toolpath.bin", headers=APP)
    assert r.status_code == 200 and r.content == FOREIGN_CWTP and r.headers["cache-control"] == "no-store"
    assert app_client.get("/v1/prints/0/toolpath.bin", headers=APP).status_code == 404
    assert app_client.get("/v1/prints/9999/toolpath.bin", headers=APP).status_code == 404
    assert app_client.get(f"/v1/prints/{row}/toolpath.bin",
                          headers={"Authorization": f"Bearer {CLIENT_TOKEN}"}).status_code == 403
    job_id = app_client.store.add_job("hook", "part", "{}", "b" * 64, T0)
    ours = app_client.store.open_print(("hook", "778", None), T0, "job")
    app_client.store.set_print_fields(ours, job_id=job_id)
    _foreign_file(app_client.settings, ours)
    assert app_client.get(f"/v1/prints/{ours}/toolpath.bin", headers=APP).status_code == 404  # our job: its own route


def test_snapshot_gives_the_toolpath_size(tmp_path):
    env = _env(tmp_path)
    drawn = env.store.add_job("bracket", "part", "{}", "a" * 64, T0)
    bare = env.store.add_job("hook", "part", "{}", "b" * 64, T0)
    for job_id, name in ((drawn, "bracket-1-p1.gcode.3mf"), (bare, "hook-2-p1.gcode.3mf")):
        env.store.update_job(job_id, status="sliced", sliced_file=name, result_json="{}")
    folder = job_dir(env.settings, drawn)
    folder.mkdir(parents=True)
    (folder / "toolpath.bin").write_bytes(b"CWTP" + b"\0" * 2048)
    jobs = {j["id"]: j["toolpath_kb"] for j in build_snapshot(*env, now=NOW)["jobs"]}
    assert jobs == {drawn: 3, bare: None}  # 2052 bytes: rounded up
    env.store.close()


def test_snapshot_slot_spool_has_its_net_grams(api_env):
    spool = api_env.store.add_spool("SUNLU", "PETG", "синий", "#3C74C9", None, 500.0, 1000.0)
    api_env.store.map_slot(0, 1, spool)
    slots = {s["slot"]: s for s in build_snapshot(*api_env, now=NOW)["slots"]}
    assert slots[2]["spool"]["net_g"] == 1000 and slots[2]["spool"]["remaining_g"] == 1000


# -- the printer's step within a print (stg_cur) ---------------------------------------------------------------


def test_snapshot_names_the_printers_step(tmp_path):
    for code, want in ((11, {"code": 11, "text": "Определение пластины"}), (0, {"code": 0, "text": "Печать"}),
                       (2, {"code": 2, "text": "Нагрев стола"}), (99, {"code": 99, "text": "Подготовка"}),
                       (-1, None), (255, None), (None, None)):
        env = _env(tmp_path / str(code), stage=code)
        assert build_snapshot(*env, now=NOW)["status"]["stage"] == want, code
        env.store.close()


def test_stage_texts_have_no_dash_or_semicolon():
    from bambu_mcp.app_api import STAGE_TEXTS

    assert all("—" not in t and ";" not in t and t for t in STAGE_TEXTS.values())
