import asyncio
import base64
import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from starlette.testclient import TestClient

from bambu_mcp import mcp_server
from bambu_mcp.camera import CameraBusy
from bambu_mcp.config import Secrets, Settings
from bambu_mcp.events import Event, EventKind
from bambu_mcp.jobs import create_job_from_bytes
from bambu_mcp.journal import Journal
from bambu_mcp.mcp_server import build_app
from bambu_mcp.notify import LogNotifier, Press
from bambu_mcp.printer.link import LinkStatus, PrinterNotConnected, tray_setting
from bambu_mcp.printer.state import AmsDryer, Hms, NozzleKind, PrinterState, Tray
from bambu_mcp.service import ControlRefused, PrepareResult, PrintRefused, Service, StopRequest
from bambu_mcp.slicer import SliceClient, SliceOutcome
from bambu_mcp.store.db import Store

ACCESS_CODE = "87654321"
SERIAL = "01P00A000000001"
SECRETS = Secrets(
    access_code=ACCESS_CODE,
    serial=SERIAL,
    host="192.0.2.7",
    notify_token="notify-token-xyz",
    client_tokens={"pc": "pc-token-abc", "assistant": "assistant-token-def"},
)
BASE_URL = "http://127.0.0.1:8765"
KYIV = ZoneInfo("Europe/Kyiv")
JPEG = b"\xff\xd8fake-jpeg"

TOOL_NAMES = {
    "upload_to_printer",
    "printer_status",
    "ams_status",
    "camera_snapshot",
    "print_history",
    "spools",
    "plates",
    "add_spool",
    "update_spool",
    "set_spool_weight",
    "catalogue_lines",
    "catalogue_line",
    "spool_links",
    "add_catalogue_line",
    "remove_catalogue_line",
    "weigh_spool",
    "set_spool_tare",
    "spool_weighings",
    "map_slot",
    "add_plate",
    "set_default_plate",
    "set_tariff",
    "set_amortization",
    "set_currency",
    "set_country",
    "update_print",
    "create_job",
    "create_job_from_3mf",
    "propose_job",
    "slice_job",
    "evaluate_job",
    "choose_variant",
    "reset_settings",
    "job_status",
    "jobs",
    "load_spool",
    "prepare_print",
    "pause_print",
    "set_bed_temp",
    "set_print_speed",
    "request_stop",
    "dry_ams",
    "stop_drying",
    "mark_dried",
    "calibration_add",
    "record_wizard",
    "calibrations",
    "calibration_set_active",
    "calibration_resolve",
    "calibration_run_create",
    "calibration_runs",
    "calibration_run_pick",
    "calibration_run_cancel",
    "fit_results",
    "attach_scan",
    "scans",
    "print_passport",
    "studio_presets_scan",
    "studio_preset_import",
    "export_presets",
    "remember_empty_plate",
    "check_plate",
    "price_links",
    "add_price_link",
    "remove_price_link",
    "check_prices",
    "record_price",
    "price_history",
}
DESTRUCTIVE_TOOLS = {
    "prepare_print", "pause_print", "set_bed_temp", "set_print_speed", "request_stop", "load_spool", "dry_ams", "stop_drying", "remove_catalogue_line",
    "remove_price_link",
    # They replace what cannot be got back: the plate type's only reference frame, a same-named
    # BMCP preset in Studio, a same-named file on the printer's storage, the owner's explicit
    # settings of a job, a calibration run (a cancelled one never reopens).
    "remember_empty_plate", "export_presets", "upload_to_printer", "reset_settings", "calibration_run_cancel",
}
WRITE_TOOLS = TOOL_NAMES - DESTRUCTIVE_TOOLS - {
    "printer_status",
    "ams_status",
    "camera_snapshot",
    "print_history",
    "spools",
    "spool_links",
    "plates",
    "job_status",
    "jobs",
    "catalogue_lines",
    "catalogue_line",
    "spool_weighings",
    "calibrations",
    "scans",
    "print_passport",
    "calibration_resolve",
    "calibration_runs",
    "fit_results",
    "check_plate",
    "price_links",
    "price_history",
}


class FakeStudioSlicer:
    """The slice-agent calls the Studio preset tools make."""

    def __init__(self) -> None:
        self.presets: list[dict] = []
        self.exports: list[tuple] = []
        self.bases_answer: frozenset[str] | None = None
        self.refuse: str | None = None  # set: every export is refused with this reason

    async def bases(self):
        return self.bases_answer

    async def studio_presets(self) -> list[dict]:
        return self.presets

    async def export_preset(self, name: str, base: str, values: dict) -> dict:
        self.exports.append((name, base, values))
        if self.refuse is not None:
            from bambu_mcp.slicer import FetchError

            raise FetchError(self.refuse, self.refuse)
        return {"name": name, "account": "1234", "file": f"{name}.json"}


class FakeService:
    def __init__(self) -> None:
        self.state = replace(
            PrinterState.empty(),
            gcode_state="RUNNING",
            percent=42,
            remaining_min=17,
            layer=12,
            total_layers=80,
            subtask_name="bracket",
            task_id="123",
            hms=(Hms(0x03000100, 0x00010001),),
            trays=(Tray(0, 0, "PLA", "FF0000FF", 80), Tray(0, 1, "PETG", "00FF00FF", None)),
        )
        self.link_status = LinkStatus.CONNECTED
        self.trays_sent: list[dict] = []
        self.full_reports = 0
        self.set_tray_error: Exception | None = None
        self.state_fresh = True
        self.control_error: Exception | None = None
        self.calls: list[tuple] = []
        self.slicer = FakeStudioSlicer()
        self.wakes = 0
        self.low_checks = 0

    def check_low_stock(self):
        self.low_checks += 1
        return []

    async def awake_slicer(self):
        self.wakes += 1
        return self.slicer

    def known_bases(self):
        return self.slicer.bases_answer

    async def prepare_print(self, job_id: int, plate: int = 1) -> PrepareResult:
        self.calls.append(("prepare_print", job_id, plate))
        if self.control_error is not None:
            raise self.control_error
        return PrepareResult("a" * 32, "🖨 Печатать «bracket»?", ["Цвет слота другой"], self.plate_result)

    plate_result = {"status": "occupied", "reason": None, "score": 40.0, "floor": 2.0, "shift": [0, 0],
                    "blocks": [[9, 5]], "reference_at": 1.0}
    plate_error: Exception | None = None
    plate_frame: bytes | None = None

    async def remember_empty_plate(self, plate_type=None) -> dict:
        self.calls.append(("remember_empty_plate", plate_type))
        if self.plate_error is not None:
            raise self.plate_error
        return {"plate_type": plate_type or "Textured PEI Plate", "taken_at": 5.0, "replaced": False}

    async def check_plate(self, plate_type):
        from bambu_mcp.plate_check import PlateVerdict

        self.calls.append(("check_plate", plate_type))
        return PlateVerdict("occupied", None, 40.0, 2.0, (0, 0), ((9, 5),)), self.plate_frame

    async def set_print_speed(self, level: int) -> dict:
        self.calls.append(("set_print_speed", level))
        if self.control_error is not None:
            raise self.control_error
        return {"level": "standard", "was": "silent", "state": "RUNNING", "remaining_min_before": 1042}

    async def set_bed_temp(self, target: int) -> dict:
        self.calls.append(("set_bed_temp", target))
        if self.control_error is not None:
            raise self.control_error
        return {"target_c": target, "bed_c": 30.0, "state": "FINISH"}

    async def pause_print(self) -> dict:
        self.calls.append(("pause_print",))
        if self.control_error is not None:
            raise self.control_error
        return {"task_id": "123", "job_name": "bracket"}

    async def upload_to_printer(self, job_id: int, plate: int = 1) -> dict:
        self.calls.append(("upload_to_printer", job_id, plate))
        if self.control_error is not None:
            raise self.control_error
        return {"file": "bracket-5-p1.gcode.3mf", "minutes": 39.0, "grams": 19.0, "warnings": []}

    async def request_stop(self) -> StopRequest:
        self.calls.append(("request_stop",))
        if self.control_error is not None:
            raise self.control_error
        return StopRequest("b" * 32, "⏹ Остановить печать «bracket»?")

    def set_tray(self, **fields) -> dict:
        if self.set_tray_error is not None:
            raise self.set_tray_error
        self.trays_sent.append(fields)
        return tray_setting(**fields, profile=getattr(self, "profile", None))

    def request_full_report(self) -> None:
        self.full_reports += 1


class Harness:
    def __init__(self, tmp_path, camera_result: bytes | None = JPEG, printer: str = "p2s") -> None:
        self.settings = Settings(data_dir=tmp_path, printer=printer)
        self.store = Store(tmp_path / "bambu.db")
        self.store.migrate()
        self.service = FakeService()
        self.service.profile = self.settings.profile
        self.camera_calls = 0

        async def camera():
            self.camera_calls += 1
            return camera_result

        self.app = build_app(self.service, self.store, SECRETS, self.settings, camera=camera)
        self.client = TestClient(self.app, base_url=BASE_URL)
        self._id = 0

    def post(self, body: dict, token: str | None = "pc-token-abc", **headers):
        h = {"Accept": "application/json, text/event-stream", **headers}
        if token is not None:
            h["Authorization"] = f"Bearer {token}"
        return self.client.post("/mcp", json=body, headers=h)

    def rpc(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        body = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params is not None:
            body["params"] = params
        r = self.post(body)
        assert r.status_code == 200, r.text
        payload = r.json()
        assert "error" not in payload, payload
        return payload["result"]

    def call_raw(self, tool: str, /, **arguments) -> dict:
        return self.rpc("tools/call", {"name": tool, "arguments": arguments})

    def call(self, tool: str, /, **arguments) -> dict:
        result = self.call_raw(tool, **arguments)
        assert not result.get("isError"), result
        return result["structuredContent"]


@pytest.fixture
def h(tmp_path):
    harness = Harness(tmp_path)
    with harness.client:
        yield harness
    harness.store.close()


TOOLS_LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


# -- auth --------------------------------------------------------------------------


def test_rejects_missing_or_wrong_token(h, caplog):
    body = TOOLS_LIST
    caplog.set_level(logging.DEBUG)
    for token in (None, "wrong", "pc-token-ab", "pc-token-abcd", ""):
        r = h.post(body, token=token)
        assert r.status_code == 401
        assert r.headers["www-authenticate"] == "Bearer"
    r = h.post(body, token=None, Authorization="Basic pc-token-abc")
    assert r.status_code == 401
    assert h.post(body, token="pc-token-abc").status_code == 200
    assert h.post(body, token="assistant-token-def").status_code == 200
    assert "client assistant" in caplog.text
    for secret in ("pc-token-abc", "assistant-token-def", "wrong"):
        assert secret not in caplog.text


def test_rejects_foreign_host_header(h):
    r = h.post(TOOLS_LIST, Host="evil.example:8765")
    assert r.status_code == 421


def test_host_allowlist_from_ipv6_listen():
    """An IPv6 listen address appears once in brackets in the Host allowlist, never doubled."""
    allowed = mcp_server._allowed([("::1", 8765), ("192.0.2.10", 8765)])
    assert allowed.allowed_hosts == ["[::1]:8765", "localhost:8765", "192.0.2.10:8765"]
    assert "http://[::1]:8765" in allowed.allowed_origins


# -- tool list ---------------------------------------------------------------------


def test_lists_exact_tool_names(h):
    tools = h.rpc("tools/list")["tools"]
    assert {t["name"] for t in tools} == TOOL_NAMES
    for tool in tools:
        hints = tool["annotations"]
        if tool["name"] in DESTRUCTIVE_TOOLS:
            assert hints["readOnlyHint"] is False
            assert hints["destructiveHint"] is True
        elif tool["name"] in WRITE_TOOLS:
            assert hints["readOnlyHint"] is False
            assert hints["destructiveHint"] is False
        else:
            assert hints["readOnlyHint"] is True
    text = json.dumps(tools).lower()
    for word in ("access_code", "serial", "token", "host"):
        assert word not in text


# Repeating these with the same arguments changes nothing more. The rest create rows,
# start work on the PC or the printer, or send a new Telegram message on every call.
IDEMPOTENT_WRITES = {
    "update_spool", "set_spool_weight", "map_slot", "load_spool", "set_default_plate",
    "set_tariff", "set_amortization", "set_currency", "set_country", "update_print",
    "reset_settings", "pause_print", "set_bed_temp", "set_print_speed", "stop_drying", "mark_dried", "add_catalogue_line", "set_spool_tare",
    "remove_catalogue_line", "calibration_set_active", "export_presets",
    "calibration_run_cancel", "studio_presets_scan",
}
HINT_KEYS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")
# Tools that reach beyond the owner's printer, PC, database and chat: they fetch public shop pages.
OPEN_WORLD = {"add_price_link", "check_prices"}


def test_every_tool_declares_all_four_hints(h):
    for tool in h.rpc("tools/list")["tools"]:
        name, hints = tool["name"], tool["annotations"]
        for key in HINT_KEYS:
            assert isinstance(hints.get(key), bool), f"{name}: {key}"
        # The owner's printer, PC, database and Telegram chat are a closed domain, shop pages are not.
        assert hints["openWorldHint"] is (name in OPEN_WORLD), name
        if hints["readOnlyHint"]:
            assert hints["destructiveHint"] is False, name
            assert hints["idempotentHint"] is True, name
        else:
            assert hints["idempotentHint"] is (name in IDEMPOTENT_WRITES), name


def test_every_tool_is_in_the_assistant_rules_and_the_readme(h):
    """A tool the rules don't name is one the assistant uses without its owner rule."""
    root = Path(__file__).resolve().parents[1]
    for doc in ("multiclaude/addon/rules.md", "README.md"):
        text = (root / doc).read_text(encoding="utf-8")
        missing = [t["name"] for t in h.rpc("tools/list")["tools"] if not re.search(rf"`{t['name']}[`(]", text)]
        assert not missing, f"{doc} does not name {missing}"


def test_tool_list_has_no_start_print(h):
    tools = {t["name"]: t for t in h.rpc("tools/list")["tools"]}
    assert not {name for name in tools if "start" in name or "resume" in name}
    for name in DESTRUCTIVE_TOOLS:
        assert tools[name]["annotations"]["destructiveHint"] is True
    assert "Telegram" in tools["prepare_print"]["description"]
    assert "Telegram" in tools["request_stop"]["description"]
    assert "RUNNING" in tools["pause_print"]["description"]


# -- printing tools ------------------------------------------------------------------


def test_prepare_print_returns_the_confirmation_and_starts_nothing(h):
    result = h.call("prepare_print", job_id=5, plate=2)
    assert result["confirm_id"] == "a" * 32
    assert result["text"].startswith("🖨 Печатать")
    assert result["warnings"] == ["Цвет слота другой"]
    assert "Telegram" in result["note"] and "press" in result["note"]
    assert h.service.calls == [("prepare_print", 5, 2)]


def test_prepare_print_returns_plate_verdict(h):
    result = h.call("prepare_print", job_id=5)
    assert result["plate"]["status"] == "occupied" and result["plate"]["blocks"] == [[9, 5]]


def test_remember_empty_plate_tool(h):
    assert h.call("remember_empty_plate")["plate_type"] == "Textured PEI Plate"
    assert h.call("remember_empty_plate", plate_type="Cool Plate")["plate_type"] == "Cool Plate"
    assert h.service.calls[-2:] == [("remember_empty_plate", None), ("remember_empty_plate", "Cool Plate")]


def test_remember_empty_plate_refused_is_tool_error(h):
    from bambu_mcp.service import PlateRefRefused

    h.service.plate_error = PlateRefRefused(["принтер печатает"], "printer is RUNNING, not idle")
    result = h.call_raw("remember_empty_plate")
    assert result["isError"] is True and "not idle" in result["content"][0]["text"]


def test_check_plate_tool_returns_verdict_and_image(h):
    from plate_frames import plate

    h.service.plate_frame = plate(size=(320, 180))
    result = h.call_raw("check_plate")
    assert not result.get("isError")
    text, image = result["content"]
    assert json.loads(text["text"])["status"] == "occupied"
    assert image["type"] == "image" and base64.b64decode(image["data"])[:2] == b"\xff\xd8"
    assert h.service.calls[-1] == ("check_plate", None)


def test_check_plate_tool_without_a_frame_has_no_image(h):
    h.service.plate_frame = None
    result = h.call_raw("check_plate")
    assert [c["type"] for c in result["content"]] == ["text"]


def test_upload_to_printer_tool_starts_nothing(h):
    result = h.call("upload_to_printer", job_id=5)
    assert result["file"] == "bracket-5-p1.gcode.3mf"
    assert h.service.calls == [("upload_to_printer", 5, 1)]
    h.service.control_error = PrintRefused(["Принтер занят"], "the printer is busy")
    refused = h.call_raw("upload_to_printer", job_id=5)
    assert refused.get("isError") is True and "busy" in refused["content"][0]["text"]


def test_pause_and_request_stop_tools(h):
    paused = h.call("pause_print")
    assert paused["sent"] == "pause" and paused["task_id"] == "123"
    assert "resume" in paused["note"].lower()
    stop = h.call("request_stop")
    assert stop["confirm_id"] == "b" * 32 and "Остановить" in stop["text"]
    assert "nothing" in stop["note"].lower() and "Telegram" in stop["note"]
    assert h.service.calls == [("pause_print",), ("request_stop",)]


def test_set_bed_temp_tool(h):
    sent = h.call("set_bed_temp", target=55)
    assert sent == {"sent": "bed_temp", "target_c": 55, "bed_c": 30.0, "state": "FINISH"}
    assert h.service.calls == [("set_bed_temp", 55)]
    h.service.control_error = ControlRefused("the printer is RUNNING: the print's G-code sets the bed")
    refused = h.call_raw("set_bed_temp", target=55)
    assert refused.get("isError") is True and "RUNNING" in refused["content"][0]["text"]


def test_set_print_speed_tool(h):
    sent = h.call("set_print_speed", level="standard")
    assert sent == {"sent": "print_speed", "level": "standard", "was": "silent", "state": "RUNNING",
                    "remaining_min_before": 1042}
    assert h.call("set_print_speed", level="ludicrous")["sent"] == "print_speed"
    assert h.service.calls == [("set_print_speed", 2), ("set_print_speed", 4)]
    assert h.call_raw("set_print_speed", level="fast").get("isError") is True
    assert h.service.calls == [("set_print_speed", 2), ("set_print_speed", 4)]
    h.service.control_error = ControlRefused("the printer is IDLE: the speed is set only while RUNNING or PAUSE")
    refused = h.call_raw("set_print_speed", level="standard")
    assert refused.get("isError") is True and "IDLE" in refused["content"][0]["text"]


@pytest.mark.parametrize(
    ("tool", "error", "message"),
    [
        ("prepare_print", PrintRefused(["Принтер занят"], "the printer is busy"), "the printer is busy"),
        ("prepare_print", KeyError("job 9"), "job 9 not found"),
        ("prepare_print", ValueError("job 9 has no plate 3, its plates are [1]"), "no plate 3"),
        ("pause_print", ControlRefused("the printer is IDLE: pause works only while RUNNING"), "IDLE"),
        ("request_stop", ControlRefused("the printer is FINISH: there is no print to stop"), "no print to stop"),
    ],
)
def test_printing_tool_refusals_are_tool_errors(h, tool, error, message):
    h.service.control_error = error
    args = {"job_id": 9, "plate": 3} if tool == "prepare_print" else {}
    result = h.call_raw(tool, **args)
    assert result.get("isError") is True
    assert message in result["content"][0]["text"]


# -- read tools --------------------------------------------------------------------


def test_printer_status_has_no_secrets(h):
    result = h.call_raw("printer_status")
    status = result["structuredContent"]
    assert status["link"] == "connected"
    assert status["gcode_state"] == "RUNNING"
    assert status["percent"] == 42
    assert status["job_name"] == "bracket"
    assert [e["code"] for e in status["hms"]] == ["0300_0100_0001_0001"]
    assert status["nozzle_kind"] is None
    h.service.state = replace(h.service.state, nozzle_kind=NozzleKind("hardened", "standard"))
    assert h.call("printer_status")["nozzle_kind"] == {"material": "hardened", "flow": "standard"}
    raw = json.dumps(result)
    for secret in (ACCESS_CODE, SERIAL, SECRETS.host, "pc-token-abc", "notify-token-xyz"):
        assert secret not in raw


def test_ams_status_shows_mapped_spools(h):
    spool = h.call("add_spool", brand="Bambu", material="PLA", color_name="Red",
                   color_hex="#FF0000", price_uah=600, net_g=1000)
    mapped = h.call("map_slot", ams=0, slot=0, spool_id=spool["id"])
    assert mapped["spool"]["id"] == spool["id"]
    trays = h.call("ams_status")["trays"]
    assert [(t["ams"], t["slot"]) for t in trays] == [(0, 0), (0, 1)]
    assert trays[0]["spool"]["color_name"] == "Red"
    assert trays[0]["remain_pct"] == 80
    assert trays[1]["spool"] is None
    assert [t["cali_idx"] for t in trays] == [None, None]
    assert h.call("map_slot", ams=0, slot=0, spool_id=None)["spool"] is None


def test_ams_status_shows_cali_idx_and_humidity(h):
    h.service.state = replace(
        h.service.state,
        trays=(Tray(0, 0, "PLA", "FF0000FF", 80, cali_idx=7), Tray(0, 1, "PETG", None, None, cali_idx=-1)),
        dryers=(AmsDryer(0, "off", None, None, None, None, (), humidity_pct=13.0),),
    )
    result = h.call("ams_status")
    assert [t["cali_idx"] for t in result["trays"]] == [7, -1]
    assert result["dryers"][0]["humidity_pct"] == 13.0


def test_camera_snapshot_returns_jpeg_image(h):
    result = h.call_raw("camera_snapshot")
    assert not result.get("isError")
    (content,) = result["content"]
    assert content["type"] == "image"
    assert content["mimeType"] == "image/jpeg"
    assert base64.b64decode(content["data"]) == JPEG


def test_camera_snapshot_failure_is_tool_error(tmp_path):
    harness = Harness(tmp_path, camera_result=None)
    with harness.client:
        result = harness.call_raw("camera_snapshot")
    harness.store.close()
    assert result["isError"] is True
    assert "camera snapshot failed" in result["content"][0]["text"]


# -- inventory ---------------------------------------------------------------------


def test_spool_inventory(h):
    spool = h.call("add_spool", brand="Elegoo", material="PETG", color_name="Black",
                   color_hex="#000000", price_uah=550.0, net_g=1000, filament_preset="Elegoo PETG")
    assert spool["remaining_g"] == 1000
    assert spool["price_per_kg_uah"] == 550.0
    updated = h.call("update_spool", spool_id=spool["id"], price_uah=500.0, color_name="Jet")
    assert (updated["price_uah"], updated["color_name"], updated["brand"]) == (500.0, "Jet", "Elegoo")
    assert h.call("set_spool_weight", spool_id=spool["id"], remaining_g=420)["remaining_g"] == 420
    h.call("update_spool", spool_id=spool["id"], active=False)
    (listed,) = h.call("spools")["spools"]
    assert listed["active"] is False

    missing = h.call_raw("set_spool_weight", spool_id=999, remaining_g=1)
    assert missing["isError"] is True and "no spool 999" in missing["content"][0]["text"]


def _error_text(h, tool: str, **arguments) -> str:
    result = h.call_raw(tool, **arguments)
    assert result.get("isError"), result
    return result["content"][0]["text"]


def _plain_spool(h, **extra) -> dict:
    return h.call("add_spool", brand="Elegoo", material="PETG", color_name="Black",
                  color_hex="#000000", price_uah=550.0, net_g=1000, **extra)


@pytest.mark.parametrize("remaining", [1000.5, "inf", "nan", -1])
def test_set_spool_weight_stays_within_the_spool(h, remaining):
    """The grams check before a start trusts remaining_g: never above the spool's net, never inf."""
    spool = _plain_spool(h)
    assert "remaining_g" in _error_text(h, "set_spool_weight", spool_id=spool["id"], remaining_g=remaining)
    assert h.call("spools")["spools"][0]["remaining_g"] == 1000
    assert h.call("set_spool_weight", spool_id=spool["id"], remaining_g=1000)["remaining_g"] == 1000


@pytest.mark.parametrize("field, value", [
    ("price_uah", -1.0), ("price_uah", "inf"), ("price_uah", "nan"),
    ("net_g", "inf"), ("net_g", "nan"), ("net_g", 0),
])
def test_update_spool_refuses_bad_numbers(h, field, value):
    spool = _plain_spool(h)
    assert field in _error_text(h, "update_spool", spool_id=spool["id"], **{field: value})
    listed = h.call("spools")["spools"][0]
    assert (listed["price_uah"], listed["net_g"]) == (550.0, 1000)


@pytest.mark.parametrize("field, value", [
    ("price_uah", "inf"), ("price_uah", -1.0), ("net_g", "nan"), ("net_g", "inf"),
])
def test_add_spool_refuses_bad_numbers(h, field, value):
    args = {"brand": "Elegoo", "material": "PETG", "color_name": "Black", "color_hex": "#000000",
            "price_uah": 550.0, "net_g": 1000, field: value}
    assert field in _error_text(h, "add_spool", **args)
    assert h.call("spools")["spools"] == []


BAD_LABELS = ["Black\nСтоп печати", "Black\rx", "tab\there", "x" * 41, "   ", "a\u2028b"]


@pytest.mark.parametrize("field", ["brand", "color_name", "material", "seller", "batch"])
@pytest.mark.parametrize("value", BAD_LABELS)
def test_spool_text_is_one_short_line(h, field, value):
    """Text that reaches Telegram: 1..40 characters, no newline or control character."""
    spool = _plain_spool(h)
    text = _error_text(h, "update_spool", spool_id=spool["id"], **{field: value})
    assert field in text
    args = {"brand": "Elegoo", "material": "PETG", "color_name": "Black", "color_hex": "#000000",
            "price_uah": 550.0, "net_g": 1000, field: value}
    if field == "batch" and not value.strip():
        return  # add_spool takes a blank batch as none, as before
    assert field in _error_text(h, "add_spool", **args)
    assert len(h.call("spools")["spools"]) == 1


def test_spool_text_is_stripped_and_kept(h):
    spool = _plain_spool(h, seller=" Rozetka ", batch=" B-12 ")
    got = h.call("update_spool", spool_id=spool["id"], color_name="  Jet Black  ", brand="Сунлу")
    assert (got["color_name"], got["brand"]) == ("Jet Black", "Сунлу")


def _line_spool(h, **extra):
    return h.call("add_spool", line_id="sunlu-petg", spool_kind="plastic", color_name="Blue",
                  color_hex="#0000FF", price_uah=700.0, **extra)


def test_catalogue_lines_filters_case_insensitively(h):
    lines = h.call("catalogue_lines", brand="elegoo")["lines"]
    assert lines and {x["brand"] for x in lines} == {"ELEGOO"}
    petg = h.call("catalogue_lines", brand="SUNLU", material="petg")["lines"]
    summary = next(x for x in petg if x["id"] == "sunlu-petg")
    assert summary["spools"] == [{"kind": "plastic", "net_g": 1000, "tare_g": 180, "tare_source": "community"}]
    assert summary["local"] is False
    assert {"name", "tags", "verified", "researched"} <= set(summary)


def test_catalogue_line_full_and_unknown(h):
    line = h.call("catalogue_line", line_id="sunlu-petg")
    assert line["brand"] == "SUNLU" and line["nozzle_c"] == [240, 260] and line["notes"]
    assert line["tips"] and all(isinstance(t, str) for t in line["tips"])
    assert (line["effect"], line["colour_effects"], line["effect_factor"], line["abrasive"]) == (None, {}, 1.0, False)
    cf = h.call("catalogue_line", line_id="sunlu-pla-cf")
    assert (cf["effect"], cf["effect_factor"], cf["abrasive"]) == ("cf", 0.7, True)
    missing = h.call_raw("catalogue_line", line_id="nope")
    assert missing["isError"] is True and "nope" in missing["content"][0]["text"]


def test_add_spool_from_line_fills_defaults(h):
    spool = _line_spool(h, batch="B1", seller="Rozetka", bought_on="2026-11-30")
    assert (spool["brand"], spool["material"], spool["net_g"]) == ("SUNLU", "PETG", 1000)
    assert (spool["line_id"], spool["spool_kind"]) == ("sunlu-petg", "plastic")
    assert (spool["tare_g"], spool["tare_source"]) == (180, "catalogue")
    assert (spool["batch"], spool["seller"], spool["bought_on"]) == ("B1", "Rozetka", "2026-11-30")
    assert spool["remaining_g"] == 1000
    own = h.call("add_spool", line_id="sunlu-petg", spool_kind="plastic", color_name="X", color_hex="#000000",
                 price_uah=1.0, net_g=800)
    assert own["net_g"] == 800


def test_add_spool_without_line_needs_brand_material_net(h):
    r = h.call_raw("add_spool", color_name="X", color_hex="#000000", price_uah=1.0)
    assert r["isError"] is True and "line_id" in r["content"][0]["text"]
    r = h.call_raw("add_spool", line_id="sunlu-petg", spool_kind="cardboard", color_name="X",
                   color_hex="#000000", price_uah=1.0)
    assert r["isError"] is True and "plastic" in r["content"][0]["text"]


def test_update_spool_sets_line_and_rejects_unknown(h):
    spool = h.call("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                   price_uah=1.0, net_g=1000)
    got = h.call("update_spool", spool_id=spool["id"], line_id="sunlu-petg", spool_kind="plastic", batch="b")
    assert (got["line_id"], got["spool_kind"], got["batch"]) == ("sunlu-petg", "plastic", "b")
    bad = h.call_raw("update_spool", spool_id=spool["id"], line_id="nope")
    assert bad["isError"] is True and "nope" in bad["content"][0]["text"]


def test_weigh_spool_happy_path_and_history(h):
    spool = _line_spool(h)
    r = h.call("weigh_spool", spool_id=spool["id"], gross_g=1100.0)
    assert r["spool"]["remaining_g"] == 920 and r["weighing"]["gross_g"] == 1100
    assert r["weighing"]["tare_g"] == 180 and r["warn"] is True and r["note"]
    hist = h.call("spool_weighings", spool_id=spool["id"])["weighings"]
    assert len(hist) == 1 and hist[0]["remaining_g"] == 920


def test_weigh_spool_refusals_are_tool_errors(h):
    spool = _line_spool(h)
    below = h.call_raw("weigh_spool", spool_id=spool["id"], gross_g=100.0)
    assert below["isError"] is True and "below the spool tare" in below["content"][0]["text"]
    assert h.call_raw("weigh_spool", spool_id=999, gross_g=500.0)["isError"] is True
    assert h.call("spool_weighings", spool_id=spool["id"])["weighings"] == []


def test_set_spool_tare_and_line_default(h):
    spool = _line_spool(h)
    got = h.call("set_spool_tare", spool_id=spool["id"], empty_g=195.0)
    assert (got["tare_g"], got["tare_source"]) == (195, "measured")
    assert h.call("catalogue_line", line_id="sunlu-petg")["spools"][0]["tare_g"] == 180
    h.call("set_spool_tare", spool_id=spool["id"], empty_g=195.0, update_line_default=True)
    line = h.call("catalogue_line", line_id="sunlu-petg")
    assert line["local"] is True
    assert line["spools"] == [{"kind": "plastic", "net_g": 1000, "tare_g": 195, "tare_source": "measured"}]
    assert h.call("catalogue_line", line_id="sunlu-pla")["local"] is False


def test_add_catalogue_line_keeps_earlier_local_keys_and_measured_tare(h):
    spool = _line_spool(h)
    h.call("set_spool_tare", spool_id=spool["id"], empty_g=195.0, update_line_default=True)
    line = h.call("add_catalogue_line", line_id="sunlu-petg", data={"dry_c": 55})
    assert line["dry_c"] == 55
    assert line["spools"] == [{"kind": "plastic", "net_g": 1000, "tare_g": 195, "tare_source": "measured"}]
    again = h.call("add_catalogue_line", line_id="sunlu-petg", data={"nozzle_c": [230, 250]})
    assert again["dry_c"] == 55 and again["nozzle_c"] == [230, 250]
    new_kind = {"kind": "cardboard", "net_g": 1000, "tare_g": 120, "tare_source": "measured"}
    kinds = h.call("add_catalogue_line", line_id="sunlu-petg", data={"spool": [new_kind]})["spools"]
    assert {k["kind"]: k["tare_g"] for k in kinds} == {"plastic": 195, "cardboard": 120}


def test_set_spool_tare_bounds(h):
    spool = _line_spool(h)
    assert h.call("set_spool_tare", spool_id=spool["id"], empty_g=0)["tare_g"] == 0
    assert h.call("set_spool_tare", spool_id=spool["id"], empty_g=600)["tare_g"] == 600
    assert h.call_raw("set_spool_tare", spool_id=spool["id"], empty_g=600.5)["isError"] is True
    assert h.call_raw("set_spool_tare", spool_id=spool["id"], empty_g=-1)["isError"] is True


def test_set_spool_tare_line_default_needs_line_and_kind(h):
    spool = h.call("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                   price_uah=1.0, net_g=1000)
    r = h.call_raw("set_spool_tare", spool_id=spool["id"], empty_g=150.0, update_line_default=True)
    assert r["isError"] is True and "line" in r["content"][0]["text"]
    assert h.call("spools")["spools"][0]["tare_g"] is None  # refused before anything is written
    assert h.call_raw("set_spool_tare", spool_id=999, empty_g=1.0)["isError"] is True


def test_add_catalogue_line_validates_and_stores(h):
    data = {"brand": "Acme", "name": "Pro", "material": "PLA", "spool": [
        {"kind": "plastic", "net_g": 1000, "tare_g": 200, "tare_source": "measured"}]}
    line = h.call("add_catalogue_line", line_id="acme-pro", data=data)
    assert line["id"] == "acme-pro" and line["local"] is True
    assert h.call("add_catalogue_line", line_id="acme-pro", data=data) == line
    assert [x["id"] for x in h.call("catalogue_lines", brand="acme")["lines"]] == ["acme-pro"]
    override = h.call("add_catalogue_line", line_id="sunlu-petg", data={"dry_c": 55})
    assert override["dry_c"] == 55 and override["brand"] == "SUNLU" and override["local"] is True
    bad = h.call_raw("add_catalogue_line", line_id="acme-bad", data={**data, "material": "Unobtainium"})
    assert bad["isError"] is True and "acme-bad" in bad["content"][0]["text"]
    assert h.call("catalogue_lines", brand="acme")["lines"][0]["id"] == "acme-pro"
    assert h.call_raw("catalogue_line", line_id="acme-bad")["isError"] is True


def test_spool_tools_store_tray_metadata(h):
    spool = h.call("add_spool", brand="Bambu", material="PLA", color_name="Orange", color_hex="#FF8800",
                   price_uah=600, net_g=1000, tray_info_idx="GFA00", nozzle_temp_min=190, nozzle_temp_max=230)
    assert (spool["tray_info_idx"], spool["nozzle_temp_min"], spool["nozzle_temp_max"]) == ("GFA00", 190, 230)
    plain = h.call("add_spool", brand="Elegoo", material="PETG", color_name="Black", color_hex="#000000",
                   price_uah=550, net_g=1000)
    assert (plain["tray_info_idx"], plain["nozzle_temp_min"], plain["nozzle_temp_max"]) == (None, None, None)
    updated = h.call("update_spool", spool_id=plain["id"], tray_info_idx="GFG99", nozzle_temp_min=220,
                     nozzle_temp_max=260)
    assert (updated["tray_info_idx"], updated["nozzle_temp_min"], updated["nozzle_temp_max"]) == ("GFG99", 220, 260)
    assert h.call("update_spool", spool_id=plain["id"], nozzle_temp_max=250)["nozzle_temp_min"] == 220


@pytest.mark.parametrize(
    "fields",
    [
        {"tray_info_idx": "gfa00"},
        {"tray_info_idx": "GF"},
        {"tray_info_idx": "GFA00/../x"},
        {"nozzle_temp_min": 149},
        {"nozzle_temp_max": 321},
        {"nozzle_temp_min": 240, "nozzle_temp_max": 230},
        {"nozzle_temp_min": 270},  # above the stored max 260
    ],
)
def test_spool_tools_reject_bad_tray_metadata(h, fields):
    spool = h.call("add_spool", brand="Elegoo", material="PETG", color_name="Black", color_hex="#000000",
                   price_uah=550, net_g=1000, nozzle_temp_min=220, nozzle_temp_max=260)
    result = h.call_raw("update_spool", spool_id=spool["id"], **fields)
    assert result["isError"] is True
    (stored,) = h.call("spools")["spools"]
    assert (stored["tray_info_idx"], stored["nozzle_temp_min"], stored["nozzle_temp_max"]) == (None, 220, 260)
    added = h.call_raw("add_spool", brand="X", material="PLA", color_name="Y", color_hex="#FFFFFF",
                       price_uah=1, net_g=1000, **{"nozzle_temp_min": 200, "nozzle_temp_max": 220, **fields})
    assert added["isError"] is True
    assert len(h.call("spools")["spools"]) == 1


def test_spool_tools_take_the_nozzle_range_from_the_printer_profile(tmp_path):
    """The A1's nozzle goes to 300 C: a spool range above it would only fail later, at load_spool."""
    harness = Harness(tmp_path, printer="a1")
    with harness.client:
        added = harness.call_raw("add_spool", brand="X", material="PLA", color_name="Y", color_hex="#FFFFFF",
                                 price_uah=1, net_g=1000, nozzle_temp_min=200, nozzle_temp_max=310)
        assert added["isError"] is True and "150..300" in added["content"][0]["text"]
        spool = harness.call("add_spool", brand="X", material="PLA", color_name="Y", color_hex="#FFFFFF",
                             price_uah=1, net_g=1000, nozzle_temp_min=200, nozzle_temp_max=300)
        updated = harness.call_raw("update_spool", spool_id=spool["id"], nozzle_temp_max=301)
        assert updated["isError"] is True and "150..300" in updated["content"][0]["text"]
    harness.store.close()


# -- load_spool ----------------------------------------------------------------------


def _loadable_spool(h, **changes) -> dict:
    fields = dict(brand="Bambu", material="pla", color_name="Orange", color_hex="#ff8800", price_uah=600,
                  net_g=1000, filament_preset="Bambu PLA Basic @BBL P2S", tray_info_idx="GFA00",
                  nozzle_temp_min=190, nozzle_temp_max=230)
    fields.update(changes)
    return h.call("add_spool", **{k: v for k, v in fields.items() if v is not None})


def _idle(h, gcode_state: str = "IDLE") -> None:
    h.service.state = replace(h.service.state, gcode_state=gcode_state)


def test_load_spool_lists_the_tips_of_a_linked_spool(h):
    _idle(h)
    spool = _loadable_spool(h, line_id="sunlu-petg", spool_kind="plastic")
    out = h.call("load_spool", spool_id=spool["id"], ams=0, slot=0)
    tips = h.call("catalogue_line", line_id="sunlu-petg")["tips"]
    assert out["tips"] == tips and 1 <= len(tips) <= 3
    assert all("—" not in t and ";" not in t for t in out["tips"])


def test_load_spool_of_an_unlinked_spool_has_no_tips(h):
    _idle(h)
    spool = _loadable_spool(h)
    assert h.call("load_spool", spool_id=spool["id"], ams=0, slot=0)["tips"] == []


def test_load_spool_maps_slot_and_sends_once(h):
    _idle(h)
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=1)
    assert not result.get("isError"), result
    out = result["structuredContent"]
    assert h.service.trays_sent == [
        dict(ams=0, slot=1, tray_info_idx="GFA00", tray_type="PLA", color_rgba="FF8800FF",
             nozzle_temp_min=190, nozzle_temp_max=230)
    ]
    assert h.service.full_reports == 1
    assert out["sent"] == {
        "command": "ams_filament_setting",
        "ams_id": 0,
        "tray_id": 1,
        "tray_info_idx": "GFA00",
        "tray_type": "PLA",
        "tray_color": "FF8800FF",
        "nozzle_temp_min": 190,
        "nozzle_temp_max": 230,
    }
    assert out["spool"]["id"] == spool["id"]
    assert "printer screen" in out["note"]
    assert h.store.slot_spool(0, 1).id == spool["id"]
    trays = {(t["ams"], t["slot"]): t for t in h.call("ams_status")["trays"]}
    assert trays[(0, 1)]["spool"]["id"] == spool["id"]
    raw = json.dumps(result)
    for secret in (ACCESS_CODE, SERIAL, SECRETS.host, "pc-token-abc", "device/"):
        assert secret not in raw


@pytest.mark.parametrize("gcode_state", ["IDLE", "FINISH", "FAILED"])
def test_load_spool_allowed_when_the_printer_is_not_busy(h, gcode_state):
    _idle(h, gcode_state)
    spool = _loadable_spool(h, color_hex="#00FF00")
    h.call("load_spool", spool_id=spool["id"], ams=0, slot=0)
    assert h.service.trays_sent[0]["color_rgba"] == "00FF00FF"


@pytest.mark.parametrize(
    "gcode_state", ["RUNNING", "PAUSE", "PREPARE", "SLICING", "INIT", "OFFLINE", "UNKNOWN"]
)
def test_load_spool_refuses_while_printing_or_unknown(h, gcode_state):
    _idle(h, gcode_state)
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=0)
    assert result["isError"] is True
    assert gcode_state in result["content"][0]["text"]
    assert h.service.trays_sent == [] and h.store.slot_spool(0, 0) is None


@pytest.mark.parametrize("status", [LinkStatus.DISCONNECTED, LinkStatus.CONNECTING, LinkStatus.AUTH_FAILED])
def test_load_spool_refuses_without_a_connected_printer(h, status):
    _idle(h)
    h.service.link_status = status
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=0)
    assert result["isError"] is True
    assert "not connected" in result["content"][0]["text"]
    assert h.service.trays_sent == [] and h.store.slot_spool(0, 0) is None


def test_load_spool_refuses_when_the_link_drops_before_the_send(h):
    _idle(h)
    h.service.set_tray_error = PrinterNotConnected("printer link is not connected, nothing was sent")
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=0)
    assert result["isError"] is True
    assert "not connected" in result["content"][0]["text"]
    assert h.store.slot_spool(0, 0) is None and h.service.full_reports == 0


@pytest.mark.parametrize(
    ("ams", "slot", "message"),
    [(-1, 0, "0..3"), (4, 0, "0..3"), (0, -1, "0..3"), (0, 4, "0..3"), (1, 0, "no AMS unit 1")],
)
def test_load_spool_refuses_bad_or_absent_slots(h, ams, slot, message):
    _idle(h)  # the fake state has one AMS unit, 0
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=ams, slot=slot)
    assert result["isError"] is True
    assert message in result["content"][0]["text"]
    assert h.service.trays_sent == []


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tray_info_idx": None}, "tray_info_idx"),
        ({"nozzle_temp_min": None, "nozzle_temp_max": None}, "nozzle_temp_min, nozzle_temp_max"),
        ({"color_hex": ""}, "color_hex"),
        ({"material": ""}, "material"),
        ({"material": "Silk PLA+"}, "material"),
        ({"color_hex": "orange"}, "color_hex"),
        ({"color_hex": "FF8800"}, "color_hex"),
        ({"color_hex": "#FF880000"}, "color_hex"),
        ({"color_hex": "#F80"}, "color_hex"),
    ],
)
def test_load_spool_refuses_incomplete_spools(h, changes, message):
    """Rows written before the spool tools validated colours, straight into the store."""
    _idle(h)
    fields = dict(brand="Bambu", material="PLA", color_name="Orange", color_hex="#FF8800",
                  filament_preset=None, price_uah=600, net_g=1000)
    meta = dict(tray_info_idx="GFA00", nozzle_temp_min=190, nozzle_temp_max=230)
    for key, value in changes.items():
        (fields if key in fields else meta)[key] = value
    spool_id = h.store.add_spool(**fields, **meta)
    result = h.call_raw("load_spool", spool_id=spool_id, ams=0, slot=0)
    assert result["isError"] is True
    assert message in result["content"][0]["text"]
    assert h.service.trays_sent == []


def test_load_spool_refuses_until_a_fresh_report_since_connect(h):
    _idle(h)
    h.service.state_fresh = False
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=0)
    assert result["isError"] is True
    assert "first report" in result["content"][0]["text"]
    assert h.service.trays_sent == [] and h.store.slot_spool(0, 0) is None


@pytest.mark.parametrize("color_hex", ["FF8800", "#FF880000", "#F80", "orange", "", "#GG8800", " #FF8800"])
def test_spool_tools_require_rrggbb_colours(h, color_hex):
    added = h.call_raw("add_spool", brand="X", material="PLA", color_name="Y", color_hex=color_hex,
                       price_uah=1, net_g=1000)
    assert added["isError"] is True and "#RRGGBB" in added["content"][0]["text"]
    spool = h.call("add_spool", brand="X", material="PLA", color_name="Y", color_hex="#ff8800",
                   price_uah=1, net_g=1000)
    updated = h.call_raw("update_spool", spool_id=spool["id"], color_hex=color_hex)
    assert updated["isError"] is True and "#RRGGBB" in updated["content"][0]["text"]
    assert [s["color_hex"] for s in h.call("spools")["spools"]] == ["#ff8800"]


def test_load_spool_refuses_missing_and_retired_spools(h):
    _idle(h)
    missing = h.call_raw("load_spool", spool_id=999, ams=0, slot=0)
    assert missing["isError"] is True and "no spool 999" in missing["content"][0]["text"]
    spool = _loadable_spool(h)
    h.call("update_spool", spool_id=spool["id"], active=False)
    retired = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=0)
    assert retired["isError"] is True and "inactive" in retired["content"][0]["text"]
    assert h.service.trays_sent == []


def test_plates(h):
    a = h.call("add_plate", name="Textured PEI", bed_type="Textured PEI Plate")
    b = h.call("add_plate", name="Smooth", bed_type="Cool Plate")
    h.call("set_default_plate", plate_id=b["id"])
    plates = h.call("plates")["plates"]
    assert {p["id"]: p["is_default"] for p in plates} == {a["id"]: False, b["id"]: True}
    assert h.call_raw("set_default_plate", plate_id=999)["isError"] is True


# -- journal and cost ----------------------------------------------------------------


def _run_print(store: Store, settings: Settings, name: str, start: datetime, end: datetime) -> int:
    journal = Journal(store, settings)
    state = replace(PrinterState.empty(), subtask_name=name, task_id="1", gcode_start_time="s")
    identity = (name, "1", "s")
    journal.on_event(Event(EventKind.STARTED, identity, start, state))
    print_id = journal.on_event(Event(EventKind.FINISHED, identity, end, state))
    assert print_id is not None
    return print_id


def test_set_tariff_then_history_cost(h):
    tariff = h.call("set_tariff", valid_from="2027-01-01", day_uah=4.80)
    assert tariff == {"valid_from": "2027-01-01", "day_uah": 4.80, "night_uah": None, "currency": "UAH"}
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    _run_print(h.store, h.settings, "bracket", start, start.replace(hour=11))

    (row,) = h.call("print_history", part="brack")["prints"]
    # 60 min at 200 W + 0.05 kWh heat-up = 0.25 kWh at 4.80
    assert row["kwh"] == 0.25
    assert row["cost_power"] == 1.20
    assert row["cost_total"] == 1.20
    assert row["outcome"] == "finished"
    assert row["duration_min"] == 60
    assert row["ended_at"] == "2027-01-02T11:00:00+02:00"
    assert h.call("print_history", part="nothing")["prints"] == []


def test_set_currency_then_new_spool_in_eur(h):
    old = h.call("add_spool", brand="A", material="PLA", color_name="White",
                 color_hex="#FFFFFF", price_uah=700, net_g=1000)
    assert old["currency"] == "UAH"
    assert h.call("set_currency", code="eur", symbol="€") == {"currency": "EUR", "currency_symbol": "€"}
    new = h.call("add_spool", brand="B", material="PLA", color_name="Grey",
                 color_hex="#888888", price_uah=25, net_g=1000)
    assert new["currency"] == "EUR"
    assert h.call("set_tariff", valid_from="2027-01-01", day_uah=0.25)["currency"] == "EUR"
    amort = h.call("set_amortization", valid_from="2027-01-01", printer_price=600, life_hours=3000)
    assert amort["currency"] == "EUR"
    by_id = {s["id"]: s["currency"] for s in h.call("spools")["spools"]}
    assert by_id == {old["id"]: "UAH", new["id"]: "EUR"}  # nothing is converted
    assert h.call("update_spool", spool_id=old["id"], price_uah=22)["currency"] == "EUR"


def test_set_currency_validates(h):
    for code, symbol in (("EURO", "€"), ("E1R", "€"), ("", "€"), ("EUR", ""), ("EUR", "x" * 9),
                         ("EUR", "€\n")):
        result = h.call_raw("set_currency", code=code, symbol=symbol)
        assert result["isError"], (code, symbol)
    assert h.store.currency() == ("UAH", "грн")


def test_set_amortization(h):
    amort = h.call("set_amortization", valid_from="2027-01-01", printer_price=30000,
                   life_hours=5000, upkeep_per_hour=2)
    assert amort == {
        "valid_from": "2027-01-01", "printer_price": 30000, "life_hours": 5000,
        "upkeep_per_hour": 2, "rate_per_hour": 8.0, "currency": "UAH",
    }
    for bad in ({"printer_price": -1}, {"life_hours": 0}, {"upkeep_per_hour": -0.5}):
        args = {"valid_from": "2027-02-01", "printer_price": 30000, "life_hours": 5000, **bad}
        assert h.call_raw("set_amortization", **args)["isError"], bad
    assert h.store.amortization_on(datetime(2027, 3, 1).date()).valid_from.isoformat() == "2027-01-01"


def test_set_country(h):
    assert h.call("set_country", code="pl") == {
        "country": "PL", "timezone": "Europe/Warsaw", "tariff_reminder": False,
        "note": "the timezone applies after a service restart",
    }
    assert h.store.country() == "PL"
    assert h.call("set_country", code="UA") == {
        "country": "UA", "timezone": "Europe/Kyiv", "tariff_reminder": True,
    }
    assert h.call_raw("set_country", code="UKR")["isError"]
    assert h.store.country() == "UA"


def test_print_history_shows_amortization_and_currency(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "bracket", start, start.replace(hour=11))
    h.store.set_print_fields(print_id, cost_amort=8.0)
    (row,) = h.call("print_history")["prints"]
    assert (row["cost_amort"], row["currency"]) == (8.0, "UAH")
    assert row["cost_total"] == round(row["cost_power"] + 8.0, 2)


def test_print_history_says_why_grams_are_unknown(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "ring", start, start.replace(hour=11))
    h.store.set_print_fields(print_id, plan_note="no_file")
    (row,) = h.call("print_history")["prints"]
    assert row["grams"] is None and row["grams_note"] == "файла печати нет на флешке принтера"
    h.store.set_print_fields(print_id, grams=5.0)
    assert h.call("print_history")["prints"][0]["grams_note"] is None


@pytest.mark.parametrize("grams", ["inf", "nan"])
def test_update_print_refuses_grams_that_are_no_number(h, grams):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "gear", start, start.replace(hour=11))
    spool = h.call("add_spool", brand="A", material="PLA", color_name="White", color_hex="#FFFFFF", price_uah=600, net_g=1000)
    bad = h.call_raw("update_print", print_id=print_id, grams=grams, spool_id=spool["id"])
    assert bad["isError"] is True and "finite" in bad["content"][0]["text"]
    assert h.store.spools()[0].remaining_g == 1000.0 and h.store.print_by_id(print_id).grams is None


def test_update_print_deducts_and_moves_grams(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "gear", start, start.replace(hour=11))
    a = h.call("add_spool", brand="A", material="PLA", color_name="White",
               color_hex="#FFFFFF", price_uah=600, net_g=1000)
    b = h.call("add_spool", brand="B", material="PLA", color_name="Grey",
               color_hex="#888888", price_uah=500, net_g=1000)

    row = h.call("update_print", print_id=print_id, grams=14.2, spool_id=a["id"], fit="tight")
    assert (row["grams"], row["spool_id"], row["fit"]) == (14.2, a["id"], "tight")
    assert row["cost_filament"] == 8.52
    assert row["cost_total"] == round(8.52 + row["cost_power"], 2)
    remaining = {s["id"]: s["remaining_g"] for s in h.call("spools")["spools"]}
    assert remaining == {a["id"]: 985.8, b["id"]: 1000}

    h.call("update_print", print_id=print_id, grams=20)  # same spool, corrected amount
    h.call("update_print", print_id=print_id, spool_id=b["id"])  # wrong spool, move it
    remaining = {s["id"]: s["remaining_g"] for s in h.call("spools")["spools"]}
    assert remaining == {a["id"]: 1000, b["id"]: 980}
    row = h.call("print_history")["prints"][0]
    assert row["cost_filament"] == 10.0
    assert row["fit"] == "tight"

    bad = h.call_raw("update_print", print_id=print_id, fit="perfect")
    assert bad["isError"] is True
    assert h.call_raw("update_print", print_id=999, fit="ok")["isError"] is True
    assert h.call_raw("update_print", print_id=print_id, spool_id=999)["isError"] is True


def _spools_ab(h):
    a = h.call("add_spool", brand="A", material="PLA", color_name="White",
               color_hex="#FFFFFF", price_uah=600, net_g=1000)
    b = h.call("add_spool", brand="B", material="PLA", color_name="Grey",
               color_hex="#888888", price_uah=500, net_g=1000)
    return a["id"], b["id"]


def _remaining(h) -> dict[int, float]:
    return {s["id"]: s["remaining_g"] for s in h.call("spools")["spools"]}


def _press(journal: Journal, print_id: int, value: str) -> str | None:
    return journal.on_press(Press(1, "m1", f"spool:{print_id}:{value}", datetime.now(KYIV)))


def test_telegram_spool_press_then_correction_refunds_debited_spool(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "gear", start, start.replace(hour=11))
    a, b = _spools_ab(h)
    h.call("update_print", print_id=print_id, grams=14, spool_id=a)
    assert _remaining(h) == {a: 986, b: 1000}

    journal = Journal(h.store, h.settings)
    assert _press(journal, print_id, str(b)) == "Катушка: B PLA Grey"
    assert _remaining(h) == {a: 1000, b: 986}  # the press moved the deduction

    row = h.call("update_print", print_id=print_id, grams=20)
    assert _remaining(h) == {a: 1000, b: 980}
    assert (row["spool_id"], row["cost_filament"]) == (b, 10.0)

    assert _press(journal, print_id, "none") == "Катушка: не списывать"
    assert _remaining(h) == {a: 1000, b: 1000}
    assert h.call("print_history")["prints"][0]["cost_filament"] is None


def test_correction_after_floored_deduction_refunds_only_removed_grams(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "gear", start, start.replace(hour=11))
    a, _ = _spools_ab(h)
    h.call("set_spool_weight", spool_id=a, remaining_g=5)
    h.call("update_print", print_id=print_id, grams=14, spool_id=a)
    assert _remaining(h)[a] == 0
    h.call("update_print", print_id=print_id, grams=3)
    assert _remaining(h)[a] == 2


async def test_camera_busy_is_fast_tool_error(tmp_path):
    harness = Harness(tmp_path)

    async def busy():
        raise CameraBusy

    harness.app = build_app(harness.service, harness.store, SECRETS, harness.settings, camera=busy)
    harness.client = TestClient(harness.app, base_url=BASE_URL)
    with harness.client:
        result = harness.call_raw("camera_snapshot")
    harness.store.close()
    assert result["isError"] is True
    assert "camera busy" in result["content"][0]["text"]


# -- serving -----------------------------------------------------------------------


async def test_serve_without_client_tokens_does_not_listen(tmp_path, monkeypatch, caplog):
    from bambu_mcp import mcp_server

    def no_bind(listen):
        raise AssertionError("must not bind without client tokens")

    monkeypatch.setattr(mcp_server, "_bind", no_bind)
    store = Store(tmp_path / "bambu.db")
    no_tokens = replace(SECRETS, client_tokens={})
    await mcp_server.serve(FakeService(), store, no_tokens, Settings(data_dir=tmp_path))
    store.close()
    assert "MCP server not started" in caplog.text


def test_service_runs_mcp_server_in_its_loop(tmp_path):
    from bambu_mcp import service as service_module

    store = Store(tmp_path / "bambu.db")
    (coro,) = service_module.extra_coroutines(FakeService(), SECRETS, Settings(), store)
    assert coro.cr_code is service_module.mcp_server.serve.__code__
    coro.close()
    store.close()


class _FakeSocket:
    closed = False

    def getsockname(self):
        return ("127.0.0.1", 8765)

    def close(self):
        self.closed = True


async def test_serve_logs_uvicorn_crash(tmp_path, monkeypatch, caplog):
    from bambu_mcp import mcp_server

    sock = _FakeSocket()
    monkeypatch.setattr(mcp_server, "_bind", lambda listen: [sock])

    async def crash(self, sockets=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(mcp_server._Server, "serve", crash)
    store = Store(tmp_path / "bambu.db")
    with pytest.raises(RuntimeError):
        await mcp_server.serve(FakeService(), store, SECRETS, Settings(data_dir=tmp_path))
    store.close()
    assert "MCP server crashed" in caplog.text
    assert sock.closed


async def test_serve_startup_exit_does_not_stop_the_loop(tmp_path, monkeypatch, caplog):
    import asyncio
    import sys

    from bambu_mcp import mcp_server

    sock = _FakeSocket()
    monkeypatch.setattr(mcp_server, "_bind", lambda listen: [sock])

    async def exit_on_startup(self, sockets=None):
        await asyncio.sleep(0)
        sys.exit(3)  # what uvicorn does when the lifespan or a bind fails

    monkeypatch.setattr(mcp_server._Server, "serve", exit_on_startup)
    ticks = 0

    async def other_task():
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    other = asyncio.ensure_future(other_task())
    store = Store(tmp_path / "bambu.db")
    await mcp_server.serve(FakeService(), store, SECRETS, Settings(data_dir=tmp_path))
    before = ticks
    await asyncio.sleep(0.05)
    assert ticks > before and not other.done()  # the loop and its other tasks survive
    other.cancel()
    store.close()
    assert "MCP server failed to start" in caplog.text
    assert sock.closed


# -- jobs --------------------------------------------------------------------------

MANIFESTS = Path(__file__).parent / "fixtures" / "manifest"
THREE_MF = b"PK\x03\x04fake-3mf-body" + bytes(range(256))
PRESET = "Generic PETG @BBL P2S"
JOB_TRAYS = (Tray(0, 0, "PETG", "FFFFFFFF", None), Tray(0, 1, "PLA", "161616FF", None))
SLICED_PLATES = ({"index": 1, "minutes": 100.0, "grams": {"PETG": 14.0}},)


def manifest_bytes(**changes) -> bytes:
    data = json.loads((MANIFESTS / "part.print.json").read_text(encoding="utf-8"))
    data["file_sha256"] = hashlib.sha256(THREE_MF).hexdigest()
    data.update(changes)
    return json.dumps(data).encode("utf-8")


class GatedSlicer:
    """slice-agent fake; while ``hold`` (thread-safe) is set the slice keeps running."""

    def __init__(self) -> None:
        self.hold = threading.Event()
        self.requests: list = []
        self.detail: str | None = None  # set: every slice fails with this detail

    async def health(self) -> bool:
        return True

    async def slice(self, job, file_bytes):
        self.requests.append(job)
        while self.hold.is_set():
            await asyncio.sleep(0.01)
        if self.detail is not None:
            return SliceOutcome("failed", detail=self.detail)
        return SliceOutcome("ok", file=job.out_file, plates=SLICED_PLATES, slicer_version="02.08.02.61")

    async def fetch_png(self, name, plate):
        return None


class CountingWaker:
    def __init__(self) -> None:
        self.calls = 0

    async def wake_and_wait(self, budget_s: float = 120) -> bool:
        self.calls += 1
        return True


class JobHarness(Harness):
    """The MCP app on a real ``Service`` (fake slicer and waker, no printer link)."""

    def __init__(
        self, tmp_path, *, jobs_root: Path | None = None, ready_root: Path | None = None,
        scans_root: Path | None = None,
    ) -> None:
        self.settings = Settings(
            data_dir=tmp_path, power_w={"PLA": 200.0, "PETG": 230.0}, jobs_root_allowed=jobs_root,
            ready_3mf_root=ready_root, scans_root=scans_root,
        )
        self.store = Store(tmp_path / "bambu.db")
        self.store.migrate()
        self.slicer, self.waker = GatedSlicer(), CountingWaker()

        async def camera():
            return None

        self.service = Service(
            SECRETS,
            self.settings,
            self.store,
            LogNotifier(),
            lambda on_report, on_status: None,
            camera,
            slicer=self.slicer,
            waker=self.waker,
        )
        self.service._state = replace(PrinterState.empty(), trays=JOB_TRAYS)
        self.spool_id = self.store.add_spool("Elegoo", "PETG", "white", "#FFFFFF", PRESET, 550.0, 1000.0)
        self.store.map_slot(0, 0, self.spool_id)
        self.app = build_app(self.service, self.store, SECRETS, self.settings, camera=camera)
        self.client = TestClient(self.app, base_url=BASE_URL)
        self._id = 0

    def add_job(self, **changes) -> int:
        return create_job_from_bytes(self.store, self.settings, manifest_bytes(**changes), THREE_MF).id

    def wait_status(self, job_id: int, status: str) -> None:
        deadline = time.monotonic() + 5
        while self.store.job(job_id).status != status:
            assert time.monotonic() < deadline, self.store.job(job_id)
            time.sleep(0.01)

    def error(self, tool: str, /, **arguments) -> str:
        result = self.call_raw(tool, **arguments)
        assert result.get("isError") is True, result
        return result["content"][0]["text"].removeprefix(f"Error executing tool {tool}: ")


@pytest.fixture
def jh(tmp_path):
    harness = JobHarness(tmp_path)
    with harness.client:
        yield harness
    harness.store.close()


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (*_strings(k), *_strings(v))]
    if isinstance(value, list | tuple):
        return [s for v in value for s in _strings(v)]
    return []


def test_create_job_disabled_without_root(jh):
    text = jh.error("create_job", manifest_path=str(jh.settings.data_dir / "x.print.json"))
    assert "path intake is off" in text and "bambu-mcp upload" in text
    assert jh.store.jobs(10) == []


def test_create_job_from_a_path_inside_the_root(tmp_path):
    root = tmp_path / "builds"
    (root / "lamp-arm").mkdir(parents=True)
    (root / "lamp-arm" / "lamp-arm.print.json").write_bytes(manifest_bytes())
    (root / "lamp-arm" / "lamp-arm.3mf").write_bytes(THREE_MF)
    outside = tmp_path / "elsewhere.print.json"
    outside.write_bytes(manifest_bytes())
    (tmp_path / "data").mkdir()
    harness = JobHarness(tmp_path / "data", jobs_root=root)
    with harness.client:
        created = harness.call("create_job", manifest_path=str(root / "lamp-arm" / "lamp-arm.print.json"))
        relative = harness.error("create_job", manifest_path="lamp-arm/lamp-arm.print.json")
        refused = harness.error("create_job", manifest_path=str(outside))
    jobs = harness.store.jobs(10)
    harness.store.close()
    assert created == {"job_id": jobs[0].id, "name": "lamp-arm", "kind": "part", "status": "new",
                       "role_map_note": None}
    assert len(jobs) == 1
    assert "absolute" in relative
    assert "outside the allowed jobs root" in refused
    assert str(tmp_path) not in relative + refused


def test_propose_job_queues_the_proposal_and_returns_its_text(jh):
    job_id = jh.add_job()
    result = jh.call("propose_job", job_id=job_id)
    assert result["job_id"] == job_id
    assert "lamp-arm" in result["text"]
    assert jh.store.outbox_count() == 1
    assert jh.store.job(job_id).status == "new"
    assert jh.error("propose_job", job_id=999) == "job 999 not found"


def test_slice_job_validates_overrides(jh):
    job_id = jh.add_job()
    cases = {
        "wall_loops": ({"wall_loops": 99}, "1..10"),
        "layer_height": ({"layer_height": 0.3}, "0.12, 0.16, 0.2, 0.24, 0.28"),
        "curr_bed_type": ({"curr_bed_type": "Glass"}, "Textured PEI Plate"),
        "sparse_infill_density": ({"sparse_infill_density": "25%"}, "0..100"),
        "enable_support": ({"enable_support": "yes"}, "true or false"),
        "nozzle_temperature": ({"nozzle_temperature": 250}, "wall_loops"),
        "set": ({"set": "ultra"}, "standard, strong, draft"),
    }
    for settings in ({"set": ["strong"]}, {"set": 1}):
        assert "standard, strong, draft" in jh.error("slice_job", job_id=job_id, settings=settings)
    for key, (settings, allowed) in cases.items():
        text = jh.error("slice_job", job_id=job_id, settings=settings)
        assert key in text and allowed in text, (key, text)
    assert jh.error("slice_job", job_id=999) == "job 999 not found"
    assert jh.waker.calls == 0 and jh.slicer.requests == []
    assert jh.store.job(job_id).status == "new"
    assert jh.store.outbox_count() == 0


def test_slice_job_returns_at_once_and_refuses_a_second_start(jh):
    job_id = jh.add_job()
    jh.slicer.hold.set()
    started = jh.call("slice_job", job_id=job_id)
    assert started == {"job_id": job_id, "status": "slicing", "warning": None}
    assert jh.call("job_status", job_id=job_id)["status"] == "slicing"
    assert jh.error("slice_job", job_id=job_id) == f"job {job_id} is being sliced already"
    jh.slicer.hold.clear()
    jh.wait_status(job_id, "sliced")
    assert len(jh.slicer.requests) == 1 and jh.waker.calls == 1


def test_slice_job_named_set_outranks_the_last_jobs_settings(jh):
    # R6: a set the owner names is explicit, so it beats the part's frozen settings.
    first = jh.add_job(hints={})
    jh.call("slice_job", job_id=first, settings={"wall_loops": 2, "sparse_infill_density": 15})
    jh.wait_status(first, "sliced")
    second = jh.add_job(hints={})
    jh.call("slice_job", job_id=second, settings={"set": "strong"})
    jh.wait_status(second, "sliced")
    third = jh.add_job(hints={})
    jh.call("slice_job", job_id=third, settings={"set": "strong", "wall_loops": 6})
    jh.wait_status(third, "sliced")
    overrides = [dict(r.overrides) for r in jh.slicer.requests]
    assert (overrides[0]["wall_loops"], overrides[0]["sparse_infill_density"]) == (2, 15)
    assert (overrides[1]["wall_loops"], overrides[1]["sparse_infill_density"]) == (4, 25)
    assert (overrides[2]["wall_loops"], overrides[2]["sparse_infill_density"]) == (6, 25)
    assert json.loads(jh.store.job(second).result_json)["named_set"] == "strong"


def test_job_status_has_no_paths_outside_names(jh):
    job_id = jh.add_job()
    fresh = jh.call("job_status", job_id=job_id)
    assert fresh["status"] == "new" and fresh["plates"] == [] and fresh["sliced_file"] is None
    jh.call("slice_job", job_id=job_id, settings={"curr_bed_type": "Cool Plate"})
    jh.wait_status(job_id, "sliced")

    status = jh.call("job_status", job_id=job_id)
    assert status["job_id"] == job_id and status["name"] == "lamp-arm"
    assert status["status"] == "sliced" and status["error"] is None
    assert status["sliced_file"] == f"lamp-arm-{job_id}-p1.gcode.3mf"
    assert status["settings"]["curr_bed_type"] == "Cool Plate"
    assert status["settings"]["wall_loops"] == 4
    assert status["goal"] == {"primary": "balanced", "secondary": None, "source": "fallback", "reason": None}
    assert (status["plate_type"], status["nozzle"]) == ("Cool Plate", "0.4")
    assert status["slot"] == {
        "ams": 0, "slot": 0, "number": 1, "material": "PETG", "color": "white",
        "spool": "Elegoo PETG white",
    }
    (plate,) = status["plates"]
    assert (plate["index"], plate["minutes"], plate["grams"]) == (1, 100.0, 14.0)
    assert plate["cost_filament"] == 7.7
    assert plate["cost_total"] == round(plate["cost_filament"] + plate["cost_power"], 2)

    data_dir = str(jh.settings.data_dir)
    settings_values = set(_strings(status["settings"]))
    for text in _strings(status):
        assert data_dir not in text
        if text not in settings_values:
            assert "/" not in text and "\\" not in text, text
    assert jh.error("job_status", job_id=999) == "job 999 not found"


def test_jobs_lists_newest_first_with_a_capped_limit(jh):
    ids = [jh.add_job() for _ in range(3)]
    listed = jh.call("jobs")["jobs"]
    assert [j["job_id"] for j in listed] == ids[::-1]
    assert listed[0] == {
        "job_id": ids[-1], "name": "lamp-arm", "kind": "part", "status": "new",
        "created_at": listed[0]["created_at"], "sliced_file": None,
    }
    assert [j["job_id"] for j in jh.call("jobs", limit=2)["jobs"]] == ids[:0:-1]
    assert len(jh.call("jobs", limit=0)["jobs"]) == 1
    assert len(jh.call("jobs", limit=500)["jobs"]) == 3


def test_override_keys_match_the_slice_agent_whitelist():
    from bambu_mcp.mcp_server import OVERRIDE_KEYS, _allowed_values
    from bambu_mcp.proposal import NAMED_SETS
    from slice_agent.runner import Overrides

    for key in OVERRIDE_KEYS:
        with pytest.raises(ValueError, match="invalid value"):
            Overrides.parse({key: object()}, "0.4")
        assert _allowed_values(key, "0.4")
    assert {k for values in NAMED_SETS.values() for k in values} <= set(OVERRIDE_KEYS)


def test_mcp_allowed_values_from_runner():
    from bambu_mcp.mcp_server import OVERRIDE_KEYS, _allowed_values
    from slice_agent import runner

    new = ("top_shell_layers", "bottom_shell_layers", "outer_wall_speed", "seam_position", "ironing_type")
    assert set(new) <= set(OVERRIDE_KEYS)
    assert _allowed_values("top_shell_layers", "0.4") == "an integer {}..{}".format(*runner.SHELL_LAYERS_RANGE)
    assert _allowed_values("bottom_shell_layers", "0.4") == "an integer {}..{}".format(*runner.SHELL_LAYERS_RANGE)
    assert _allowed_values("outer_wall_speed", "0.4") == "a number {}..{} (mm/s)".format(*runner.OUTER_WALL_SPEED_RANGE)
    assert _allowed_values("seam_position", "0.4") == ", ".join(runner.SEAM_POSITIONS)
    assert _allowed_values("ironing_type", "0.4") == ", ".join(runner.IRONING_TYPES)
    assert _allowed_values("wall_generator", "0.4") == ", ".join(runner.WALL_GENERATORS)


def test_slice_job_settings_refuse_bad_new_values():
    from bambu_mcp.mcp_server import ToolError, explicit_settings

    explicit, _ = explicit_settings({"outer_wall_speed": 60, "seam_position": "back", "top_shell_layers": 6}, "0.4")
    assert explicit == {"outer_wall_speed": 60, "seam_position": "back", "top_shell_layers": 6}
    with pytest.raises(ToolError, match=r"seam_position: 'rear' is not allowed .*aligned, back, nearest, random"):
        explicit_settings({"seam_position": "rear"}, "0.4")
    with pytest.raises(ToolError, match=r"outer_wall_speed: 400 is not allowed .*20\.\.300"):
        explicit_settings({"outer_wall_speed": 400}, "0.4")


PATH_RUN = re.compile(r"[A-Za-z]:[\\/]|[^\s\\/<>]+[\\/]+[^\s\\/<>]+")


def test_job_status_of_a_failed_slice_hides_agent_paths(jh):
    detail = (
        r"Studio failed: C:\Users\owner\AppData\Local\bambu-mcp\profiles\x.json missing, "
        r"log in <sliced>\.work-lamp-arm-1-p1\log.txt and /home/owner/studio.log"
    )

    def agent(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "slice_failed", "detail": detail})

    http = httpx.AsyncClient(transport=httpx.MockTransport(agent))
    jh.service._slicer = SliceClient("http://192.0.2.20:11436", "slice-token", http)
    job_id = jh.add_job()
    jh.call("slice_job", job_id=job_id)
    jh.wait_status(job_id, "slice_failed")
    asyncio.run(http.aclose())

    status = jh.call("job_status", job_id=job_id)
    assert status["error"] == "Studio failed: <path> missing, log in <sliced><path> and <path>"
    assert status["sliced_file"] is None and status["plates"] == []
    settings_values = set(_strings(status["settings"]))
    for text in _strings(status):
        if text not in settings_values:
            assert not PATH_RUN.search(text), text


def test_job_status_with_an_unreadable_manifest_has_no_nozzle(jh):
    job_id = jh.add_job()
    with jh.store.transaction() as conn:
        conn.execute("UPDATE jobs SET manifest_json = '{' WHERE id = ?", (job_id,))
    status = jh.call("job_status", job_id=job_id)
    assert status["status"] == "new" and status["nozzle"] is None



def test_material_mismatch_warning_without_a_proposal(jh):
    # The part's hint says PETG, only PLA is loaded: Claude Code calls slice_job directly.
    jh.service._state = replace(PrinterState.empty(), trays=(Tray(0, 0, "PLA", "161616FF", None),))
    pla = jh.store.add_spool("Elegoo", "PLA", "black", "#161616", "Generic PLA @BBL P2S", 500.0, 1000.0)
    jh.store.map_slot(0, 0, pla)
    job_id = jh.add_job()
    warning = "⚠️ Нужен PETG, а в AMS его нет: выбран слот 1 PLA. Заправь PETG или подтверди печать из PLA"

    started = jh.call("slice_job", job_id=job_id)
    assert started == {"job_id": job_id, "status": "slicing", "warning": warning}
    jh.wait_status(job_id, "sliced")

    assert jh.call("job_status", job_id=job_id)["warning"] == warning
    assert jh.store.outbox_count() == 1  # no proposal was queued, only the summary
    (summary,) = [
        row["text"]
        for row in jh.store._conn().execute("SELECT kind, text FROM outbox WHERE kind = 'job_sliced'")
    ]
    assert summary.split("\n")[-1] == warning
    assert "слот 1 PLA" in summary


def test_job_status_without_a_mismatch_has_no_warning(jh):
    job_id = jh.add_job()
    assert jh.call("slice_job", job_id=job_id)["warning"] is None
    jh.wait_status(job_id, "sliced")
    assert jh.call("job_status", job_id=job_id)["warning"] is None


def test_job_status_shows_the_lint_or_null(jh):
    job_id = jh.add_job()
    jh.call("slice_job", job_id=job_id)
    jh.wait_status(job_id, "sliced")
    assert jh.call("job_status", job_id=job_id)["lint"] is None
    result = json.loads(jh.store.job(job_id).result_json)
    jh.store.update_job(job_id, result_json=json.dumps({**result, "lint": {"1": {"layers": 4}}}))
    assert jh.call("job_status", job_id=job_id)["lint"] == {"1": {"layers": 4}}


# -- the owner's slot choice (Task 12) --------------------------------------------------


def test_slice_job_with_a_slot_uses_its_spool_and_returns_the_mismatch(jh):
    # A PLA part printed from the blue PETG in slot 2, as the owner asked.
    jh.service._state = replace(
        PrinterState.empty(), trays=(Tray(0, 0, "PLA", "FFFFFFFF", None), Tray(0, 1, "PETG", "1E4FC8FF", None))
    )
    pla = jh.store.add_spool("Elegoo", "PLA", "white", "#FFFFFF", "Generic PLA @BBL P2S", 500.0, 1000.0)
    jh.store.map_slot(0, 0, pla)
    blue = jh.store.add_spool("Elegoo", "PETG", "синий", "#1E4FC8", "Generic PETG HF @BBL P2S", 600.0, 1000.0)
    jh.store.map_slot(0, 1, blue)
    job_id = jh.add_job(hints={}, profile={"material": "PLA", "nozzle_mm": 0.4})
    warning = "⚠️ Нужен PLA, а выбран слот 2 PETG: печать будет из PETG"

    started = jh.call("slice_job", job_id=job_id, slot=2)
    assert started == {"job_id": job_id, "status": "slicing", "warning": warning}
    jh.wait_status(job_id, "sliced")
    assert jh.slicer.requests[0].filament == "Generic PETG HF @BBL P2S"
    status = jh.call("job_status", job_id=job_id)
    assert status["chosen_slot"] == 2 and status["warning"] == warning
    assert status["slot"]["number"] == 2 and status["slot"]["spool"] == "Elegoo PETG синий"


def test_bad_slot_lists_the_usable_ones_and_wakes_nothing(jh):
    job_id = jh.add_job()
    # Slot 2 holds PLA but no spool is mapped to it, slot 3 is not in the report.
    for tool in ("slice_job", "propose_job"):
        for slot in (2, 3):
            text = jh.error(tool, job_id=job_id, slot=slot)
            assert text == (
                f"slot {slot} is empty or has no active spool with a filament preset, usable: 1 PETG white"
            )
        assert jh.error(tool, job_id=job_id, slot=17) == "slot must be 0 (external spool) or 1..16, got 17"
    assert jh.waker.calls == 0 and jh.slicer.requests == []
    assert jh.store.outbox_count() == 0
    job = jh.store.job(job_id)
    assert (job.status, job.slot) == ("new", None)


def test_propose_job_with_a_slot_is_stored_and_shown_by_job_status(jh):
    job_id = jh.add_job()
    assert jh.call("job_status", job_id=job_id)["chosen_slot"] is None
    result = jh.call("propose_job", job_id=job_id, slot=1)
    assert "слот 1 PETG white" in result["text"]
    assert jh.call("job_status", job_id=job_id)["chosen_slot"] == 1

def test_propose_and_slice_job_take_the_owners_goal(jh):
    job_id = jh.add_job(hints={})
    text = jh.call("propose_job", job_id=job_id, goal="strength")["text"]
    assert "цель: прочно (выбрал ты)" in text and "4 стенки, 40% gyroid" in text
    assert json.loads(jh.store.job(job_id).goal_json)["primary"] == "strength"
    assert jh.waker.calls == 0 and jh.slicer.requests == []
    # slice_job: explicit settings win over the goal's base point, the goal is stored.
    jh.call("slice_job", job_id=job_id, settings={"wall_loops": 6}, goal=["watertight", "quality"])
    jh.wait_status(job_id, "sliced")
    sent = dict(jh.slicer.requests[0].overrides)
    assert sent["wall_loops"] == 6 and (sent["top_shell_layers"], sent["bottom_shell_layers"]) == (6, 6)
    assert sent["layer_height"] == 0.16  # the secondary goal fills what the primary leaves
    stored = json.loads(jh.store.job(job_id).goal_json)
    assert stored == {"primary": "watertight", "secondary": "quality", "source": "owner"}
    goal = jh.call("job_status", job_id=job_id)["goal"]
    assert goal == {"primary": "watertight", "secondary": "quality", "source": "owner", "reason": None}


def test_goal_parameter_is_checked(jh):
    job_id = jh.add_job()
    for tool in ("propose_job", "slice_job"):
        for goal in ("ultra", ["fit", "fit"], ["fit", "quality", "speed"], []):
            text = jh.error(tool, job_id=job_id, goal=goal)
            assert "goal" in text and "balanced, speed, strength" in text, (tool, goal)
    tools = {t["name"]: t for t in jh.rpc("tools/list")["tools"]}
    for name in ("propose_job", "slice_job"):
        assert "goal" in tools[name]["inputSchema"]["properties"], name
    assert jh.waker.calls == 0 and jh.slicer.requests == [] and jh.store.outbox_count() == 0
    assert jh.store.job(job_id).goal_json is None


def test_slot_tool_descriptions_name_the_owners_choice(jh):
    tools = {t["name"]: t for t in jh.rpc("tools/list")["tools"]}
    for name in ("propose_job", "slice_job"):
        description = tools[name]["description"]
        assert "owner" in description and "material" in description, name
        assert "slot" in tools[name]["inputSchema"]["properties"], name


def test_set_tariff_and_amortization_refuse_non_finite_numbers(h):
    # JSON has no infinity: a client sends it as a string, which the tool's lax validation takes.
    inf, nan = "inf", "nan"
    for args in ({"day_uah": inf}, {"day_uah": "-inf"}, {"day_uah": nan}, {"day_uah": 4.32, "night_uah": inf}):
        result = h.call_raw("set_tariff", valid_from="2027-01-01", **args)
        assert result["isError"], args
    assert h.store.tariff_on(datetime(2027, 2, 1).date()).valid_from.isoformat() == "2024-06-01"
    base = {"valid_from": "2027-01-01", "printer_price": 30000, "life_hours": 5000, "upkeep_per_hour": 2}
    for bad in ({"printer_price": inf}, {"life_hours": inf}, {"upkeep_per_hour": inf},
                {"printer_price": nan}, {"printer_price": 1e308, "life_hours": 1e-300}):
        result = h.call_raw("set_amortization", **{**base, **bad})
        assert result["isError"], bad
    assert h.store.amortization_on(datetime(2027, 2, 1).date()) is None


def test_set_country_without_a_timezone_says_so(h):
    result = h.call("set_country", code="US")
    assert result["country"] == "US" and result["timezone"] == h.settings.timezone
    assert result["note"] == "no default timezone for US: set timezone in config.toml"


# -- the evaluation run (Task 6) -------------------------------------------------------

EVAL_HINTS = {"walls": 4, "infill_pct": 25, "infill_pattern": "gyroid", "material": "PETG", "goal": "strength"}


def _rows(text: str) -> list[str]:
    lines = text.split("\n")
    return lines[lines.index("📊 Варианты:") + 1:]


def test_evaluate_job_tool_returns_table(jh):
    job_id = jh.add_job(hints=EVAL_HINTS)
    result = jh.call("evaluate_job", job_id=job_id)
    assert result["job_id"] == job_id and result["status"] == "done"
    rows = _rows(result["text"])
    assert rows[0].startswith("1️⃣ ") and all("💪 ?" in r for r in rows[:6])
    # An agent without features: strength is unknown, the strength base point is kept (variant 4).
    assert result["chosen"] == 4
    assert [v["n"] for v in result["variants"]] == [1, 2, 3, 4, 5, 6]
    assert all(v["status"] == "ok" and v["minutes"] == 100.0 for v in result["variants"])
    assert len(jh.slicer.requests) == 6 and jh.waker.calls == 1
    assert jh.store.job(job_id).status == "new"
    status = jh.call("job_status", job_id=job_id)["evaluation"]
    assert status["state"] == "done" and status["chosen"] == 4 and status["table"] == rows

    chosen = jh.call("choose_variant", job_id=job_id, n=2)
    assert chosen["job_id"] == job_id and "3 стенки, 25% gyroid" in chosen["text"].split("\n")[0]
    assert json.loads(jh.store.job(job_id).variants_json)["chosen"] == 2
    assert "out of range" in jh.error("choose_variant", job_id=job_id, n=9)
    assert jh.error("choose_variant", job_id=999, n=1) == "job 999 not found"

    # A goal in the call is the owner's: stored, and the run uses it.
    again = jh.call("evaluate_job", job_id=job_id, goal="speed")
    assert "цель: быстро (выбрал ты)" in again["text"]
    assert "goal" in jh.error("evaluate_job", job_id=job_id, goal="ultra")
    raw = json.loads((MANIFESTS / "kit.print.json").read_text(encoding="utf-8"))
    raw["file_sha256"] = hashlib.sha256(THREE_MF).hexdigest()
    kit = create_job_from_bytes(jh.store, jh.settings, json.dumps(raw).encode("utf-8"), THREE_MF).id
    assert "parts only" in jh.error("evaluate_job", job_id=kit)
    tools = {t["name"]: t for t in jh.rpc("tools/list")["tools"]}
    assert set(tools["evaluate_job"]["inputSchema"]["properties"]) == {"job_id", "goal", "settings", "roles"}
    assert set(tools["choose_variant"]["inputSchema"]["properties"]) == {"job_id", "n"}


def test_evaluate_job_settings_are_explicit(jh):
    job_id = jh.add_job(hints=EVAL_HINTS)
    jh.call("evaluate_job", job_id=job_id, settings={"wall_loops": 4})
    assert {dict(r.overrides)["wall_loops"] for r in jh.slicer.requests} == {4}
    assert json.loads(jh.store.job(job_id).explicit_json) == {"wall_loops": 4}
    assert "1..10" in jh.error("evaluate_job", job_id=job_id, settings={"wall_loops": 99})


def test_evaluate_job_returns_while_the_run_goes_on(jh, monkeypatch):
    monkeypatch.setattr(mcp_server, "EVAL_WAIT_S", 0.2)
    job_id = jh.add_job(hints=EVAL_HINTS)
    jh.slicer.hold.set()
    result = jh.call("evaluate_job", job_id=job_id)
    assert result["status"] == "evaluating" and result["job_id"] == job_id
    assert jh.call("job_status", job_id=job_id)["evaluation"] == {"state": "running"}
    assert "already" in jh.error("evaluate_job", job_id=job_id)
    jh.slicer.hold.clear()
    jh.wait_status(job_id, "new")
    evaluation = jh.call("job_status", job_id=job_id)["evaluation"]
    assert evaluation["state"] == "done" and len(evaluation["table"]) == 7


def test_a_failed_background_run_shows_in_job_status(jh, monkeypatch):
    job_id = jh.add_job(hints=EVAL_HINTS)
    assert jh.call("evaluate_job", job_id=job_id)["status"] == "done"  # an earlier run's table
    monkeypatch.setattr(mcp_server, "EVAL_WAIT_S", 0.2)
    jh.slicer.hold.set()
    assert jh.call("evaluate_job", job_id=job_id)["status"] == "evaluating"
    jh.slicer.detail = "no filament preset"
    jh.slicer.hold.clear()
    jh.wait_status(job_id, "new")
    status = jh.call("job_status", job_id=job_id)
    assert status["error"] == "no filament preset"
    evaluation = status["evaluation"]
    assert (evaluation["state"], evaluation["error"]) == ("failed", "no filament preset")
    assert evaluation["failed_at"]
    # The earlier table is there, marked as not this run's.
    assert evaluation["previous"]["chosen"] == 4 and len(evaluation["previous"]["table"]) == 7
    # A first run that fails has no table at all.
    other = jh.add_job(hints=EVAL_HINTS)
    assert "no filament preset" in jh.error("evaluate_job", job_id=other)
    failed = jh.call("job_status", job_id=other)["evaluation"]
    assert failed["state"] == "failed" and "previous" not in failed


def test_rate_caps(jh):
    for args in ({"day_uah": 1000.01}, {"day_uah": 4.32, "night_uah": 1001}):
        assert "1000" in jh.error("set_tariff", valid_from="2027-01-01", **args)
    assert jh.call("set_tariff", valid_from="2027-01-01", day_uah=1000)["day_uah"] == 1000
    text = jh.error("set_amortization", valid_from="2027-01-01", printer_price=2e6, life_hours=1)
    assert "1000000" in text
    assert jh.store.amortization_on(datetime(2027, 2, 1).date()) is None


def test_reset_settings_tool(jh):
    job_id = jh.add_job()
    jh.store.update_job(job_id, explicit_json=json.dumps({"wall_loops": 2, "sparse_infill_density": 40}))
    some = jh.call("reset_settings", job_id=job_id, keys=["wall_loops"])
    assert some["explicit"] == {"sparse_infill_density": 40}
    assert (some["settings"]["wall_loops"], some["settings"]["sparse_infill_density"]) == (4, 40)
    text = jh.error("reset_settings", job_id=job_id, keys=["walls"])
    assert text.startswith("walls: unknown setting, allowed: ") and "wall_loops" in text
    assert json.loads(jh.store.job(job_id).explicit_json) == {"sparse_infill_density": 40}
    every = jh.call("reset_settings", job_id=job_id)
    assert every["explicit"] == {} and every["settings"]["sparse_infill_density"] == 25
    assert jh.store.job(job_id).explicit_json is None
    jh.store.update_job(job_id, status="slicing")
    assert "being sliced or evaluated" in jh.error("reset_settings", job_id=job_id)
    assert jh.error("reset_settings", job_id=999) == "job 999 not found"
    assert jh.waker.calls == 0 and jh.slicer.requests == []


def test_printer_status_names_profile(h):
    status = h.call("printer_status")
    assert status["printer"] == {"model": "Bambu Lab P2S", "profile": "p2s", "unverified": []}


def test_instructions_name_the_model(h):
    result = h.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert "Bambu Lab P2S" in result["instructions"]


def test_map_slot_refuses_a_slot_the_printer_does_not_have(h):
    spool = h.call("add_spool", brand="A", material="PLA", color_name="White", color_hex="#FFFFFF", price_uah=600, net_g=1000)
    for ams, slot in ((77, 99), (0, 4), (255, 0)):
        assert h.call_raw("map_slot", ams=ams, slot=slot, spool_id=spool["id"])["isError"] is True
    assert h.store.spool_slots(spool["id"]) == []


def test_map_slot_moves_a_spool_out_of_its_old_slot(h):
    spool = h.call("add_spool", brand="A", material="PLA", color_name="White", color_hex="#FFFFFF", price_uah=600, net_g=1000)
    h.call("map_slot", ams=0, slot=0, spool_id=spool["id"])
    h.call("map_slot", ams=0, slot=1, spool_id=spool["id"])
    assert h.store.spool_slots(spool["id"]) == [(0, 1)]


def test_map_slot_accepts_the_external_spool(h):
    spool = h.call("add_spool", brand="Elegoo", material="PLA", color_name="белый", color_hex="#FFFFFF",
                   price_uah=500.0, net_g=1000.0)
    out = h.call("map_slot", ams=255, slot=254, spool_id=spool["id"])
    assert out["spool"]["id"] == spool["id"]


def test_slot_zero_accepted_by_propose(h):
    from bambu_mcp.mcp_server import ToolError, _check_slot_number
    from bambu_profiles import load_profile

    _check_slot_number(16, load_profile("p2s"))
    _check_slot_number(0, load_profile("p2s"))
    _check_slot_number(0, load_profile("a1"))
    with pytest.raises(ToolError, match=r"0 \(external spool\)"):
        _check_slot_number(1, load_profile("a1"))
    with pytest.raises(ToolError, match="1..16"):
        _check_slot_number(17, load_profile("p2s"))


def test_load_spool_to_the_external_spool(tmp_path):
    from bambu_mcp.printer.state import Tray

    harness = Harness(tmp_path, printer="a1")
    with harness.client:
        _load_external(harness)
    harness.store.close()


def test_p2s_load_spool_refuses_the_external_spool(h):
    _idle(h)
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=255, slot=254)
    assert result.get("isError") and "no external spool" in result["content"][0]["text"]
    assert h.service.trays_sent == []


def _load_external(h):
    from bambu_mcp.printer.state import Tray

    _idle(h)
    h.service.state = replace(h.service.state, trays=(*h.service.state.trays, Tray(255, 254, "PLA", None, None)))
    spool = _loadable_spool(h)
    out = h.call("load_spool", spool_id=spool["id"], ams=255, slot=254)
    assert (out["sent"]["ams_id"], out["sent"]["tray_id"]) == (255, 254)
    assert h.store.slot_spool(255, 254).id == spool["id"]


def test_load_spool_external_needs_it_in_the_report(tmp_path):
    harness = Harness(tmp_path, printer="a1")
    with harness.client:
        _idle(harness)
        spool = _loadable_spool(harness)
        result = harness.call_raw("load_spool", spool_id=spool["id"], ams=255, slot=254)
        assert result.get("isError") and "no external spool" in result["content"][0]["text"]
        assert harness.service.trays_sent == []
    harness.store.close()


@pytest.mark.parametrize("ams, slot", [(4, 0), (0, 4), (255, 0), (0, 254)])
def test_load_spool_refuses_other_ids(h, ams, slot):
    _idle(h)
    spool = _loadable_spool(h)
    result = h.call_raw("load_spool", spool_id=spool["id"], ams=ams, slot=slot)
    assert result.get("isError")
    assert h.service.trays_sent == []


def test_load_spool_busy_message_keeps_the_state_order(h):
    _idle(h, "RUNNING")
    spool = _loadable_spool(h)
    text = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=0)["content"][0]["text"]
    assert "load_spool works only when it is IDLE, FINISH, FAILED, nothing was sent" in text


# -- app tokens (/v1/) ---------------------------------------------------------------


def _app_harness(tmp_path):
    from starlette.responses import JSONResponse as _JSON
    from starlette.routing import Route as _Route

    async def snap(request):
        return _JSON({"client": request.scope["state"].get("app_client")})

    secrets = replace(SECRETS, app_tokens={"miniapp": "app-token-xyz"})
    settings = Settings(data_dir=tmp_path)
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    app = build_app(FakeService(), store, secrets, settings, app_routes=[_Route("/v1/snapshot", snap)])
    return TestClient(app, base_url=BASE_URL), store


def _bearer(token):
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def test_app_token_only_reaches_v1(tmp_path, caplog):
    client, store = _app_harness(tmp_path)
    caplog.set_level(logging.DEBUG)
    with client:
        assert client.post("/mcp", json=TOOLS_LIST, headers=_bearer("app-token-xyz")).status_code == 403
        assert client.post("/jobs", headers=_bearer("app-token-xyz")).status_code == 403
        assert client.get("/v1/snapshot", headers=_bearer("pc-token-abc")).status_code == 403
        assert client.get("/v1/snapshot", headers=_bearer("nope")).status_code == 401
        r = client.get("/v1/snapshot", headers=_bearer("app-token-xyz"))
        assert r.status_code == 200 and r.json() == {"client": "miniapp"}
        assert client.post("/mcp", json=TOOLS_LIST, headers=_bearer("pc-token-abc")).status_code == 200
    store.close()
    assert "app-token-xyz" not in caplog.text


def test_no_tool_resumes(h):
    names = {t["name"] for t in h.rpc("tools/list")["tools"]}
    assert not any("resume" in name for name in names)


def test_create_job_from_3mf_off_without_root(jh):
    text = jh.error("create_job_from_3mf", path=str(jh.settings.data_dir / "x.3mf"))
    assert "ready_3mf_root" in text
    assert jh.store.jobs(10) == []


def test_create_job_from_3mf_inside_the_root(tmp_path):
    from test_readymade import build_3mf

    root = tmp_path / "prints"
    root.mkdir()
    (root / "paw.3mf").write_bytes(build_3mf(paint={0: "4"}))
    (root / "bad.3mf").write_bytes(b"nope")
    (tmp_path / "data").mkdir()
    harness = JobHarness(tmp_path / "data", ready_root=root)
    with harness.client:
        created = harness.call("create_job_from_3mf", path=str(root / "paw.3mf"))
        bad = harness.error("create_job_from_3mf", path=str(root / "bad.3mf"))
        relative = harness.error("create_job_from_3mf", path="paw.3mf")
    jobs = harness.store.jobs(10)
    harness.store.close()
    assert created == {"job_id": jobs[0].id, "name": "paw", "kind": "part", "status": "new",
                       "filaments": [{"index": 1, "material": "PLA", "color": "#FFFFFF"},
                                     {"index": 3, "material": "PLA", "color": "#792B36"}]}
    assert "это не 3MF" in bad
    assert "absolute" in relative


def test_create_job_from_3mf_parses_off_the_event_loop(tmp_path, monkeypatch):
    """A 3MF of up to 256 MB is parsed in a worker thread: presses and the start watch go on."""
    from test_readymade import build_3mf

    real = mcp_server.create_job_from_3mf_file
    in_loop = []

    def spy(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            in_loop.append(True)
        except RuntimeError:
            in_loop.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(mcp_server, "create_job_from_3mf_file", spy)
    root = tmp_path / "prints"
    root.mkdir()
    (root / "paw.3mf").write_bytes(build_3mf(paint={0: "4"}))
    (tmp_path / "data").mkdir()
    harness = JobHarness(tmp_path / "data", ready_root=root)
    with harness.client:
        assert harness.call("create_job_from_3mf", path=str(root / "paw.3mf"))["name"] == "paw"
    harness.store.close()
    assert in_loop == [False]


def test_propose_job_takes_slots_for_a_multi_colour_job(jh):
    job_id = jh.add_job(filaments=[{"index": 1, "material": "PETG", "color": "#FFFFFF"},
                                   {"index": 3, "material": "PETG", "color": "#000000"}])
    single = jh.add_job()
    assert "slots=" in jh.error("propose_job", job_id=job_id, slot=1)
    assert "one filament" in jh.error("propose_job", job_id=single, slots={"1": 1})
    assert "filament index" in jh.error("propose_job", job_id=job_id, slots={"x": 1})
    assert "slots=" in jh.error("slice_job", job_id=job_id, slot=1)


def test_print_history_and_update_print_per_filament(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "paw", start, start.replace(hour=11))
    a = h.call("add_spool", brand="A", material="PLA", color_name="White", color_hex="#FFFFFF", price_uah=600, net_g=1000)
    b = h.call("add_spool", brand="B", material="PLA", color_name="Ruby", color_hex="#D32F2F", price_uah=800, net_g=1000)
    h.store.rebook_print_spool(print_id, 1, a["id"], 7.0, 4.2)
    h.store.rebook_print_spool(print_id, 3, b["id"], 5.0, 4.0)
    (row,) = h.call("print_history")["prints"]
    assert row["grams"] == 12.0 and row["cost_filament"] == 8.2
    assert row["spools"] == [
        {"filament_index": 1, "spool_id": a["id"], "color_name": "White", "grams": 7.0},
        {"filament_index": 3, "spool_id": b["id"], "color_name": "Ruby", "grams": 5.0},
    ]
    row = h.call("update_print", print_id=print_id, filament_index=3, grams=6.0)
    assert row["grams"] == 13.0 and row["cost_filament"] == 9.0
    remaining = {s["id"]: s["remaining_g"] for s in h.call("spools")["spools"]}
    assert remaining == {a["id"]: 993.0, b["id"]: 994.0}
    refused = h.call_raw("update_print", print_id=print_id, filament_index=2, grams=1.0)
    assert refused.get("isError") and "filament_index" in json.dumps(refused, ensure_ascii=False)


def test_print_history_single_has_no_spools(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    _run_print(h.store, h.settings, "ring", start, start.replace(hour=11))
    assert "spools" not in h.call("print_history")["prints"][0]


def test_update_print_on_a_multi_colour_print_needs_the_filament(h):
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "paw", start, start.replace(hour=11))
    a = h.call("add_spool", brand="A", material="PLA", color_name="White", color_hex="#FFFFFF", price_uah=600, net_g=1000)
    h.store.rebook_print_spool(print_id, 1, a["id"], 7.0, 4.2)
    refused = h.call_raw("update_print", print_id=print_id, grams=20.0)
    assert refused.get("isError") and "filament_index" in json.dumps(refused, ensure_ascii=False)
    assert {s["id"]: s["remaining_g"] for s in h.call("spools")["spools"]} == {a["id"]: 993.0}
    assert h.call("update_print", print_id=print_id, fit="ok")["fit"] == "ok"  # fit alone is fine


_CARDBOARD = {"kind": "cardboard", "net_g": 1000, "tare_g": 120, "tare_source": "maker"}


def test_update_spool_new_kind_or_line_drops_the_catalogue_tare_snapshot(h):
    h.call("add_catalogue_line", line_id="sunlu-petg", data={"spool": [_CARDBOARD]})
    spool = _line_spool(h)
    assert (spool["tare_g"], spool["tare_source"]) == (180, "catalogue")
    got = h.call("update_spool", spool_id=spool["id"], spool_kind="cardboard")
    assert (got["tare_g"], got["tare_source"]) == (None, None)
    assert (got["effective_tare_g"], got["effective_tare_source"]) == (120, "catalogue")
    got = h.call("update_spool", spool_id=spool["id"], line_id="sunlu-pla", spool_kind="plastic")
    assert (got["effective_tare_g"], got["effective_tare_source"]) == (220, "catalogue")


def test_update_spool_keeps_a_measured_tare(h):
    h.call("add_catalogue_line", line_id="sunlu-petg", data={"spool": [_CARDBOARD]})
    spool = _line_spool(h)
    h.call("set_spool_tare", spool_id=spool["id"], empty_g=190.0)
    got = h.call("update_spool", spool_id=spool["id"], spool_kind="cardboard")
    assert (got["tare_g"], got["tare_source"]) == (190, "measured")
    same = h.call("update_spool", spool_id=spool["id"], spool_kind="cardboard", batch="b2")
    assert (same["tare_g"], same["tare_source"]) == (190, "measured")


def test_update_spool_same_line_and_kind_keeps_the_snapshot(h):
    spool = _line_spool(h)
    got = h.call("update_spool", spool_id=spool["id"], line_id="sunlu-petg", spool_kind="plastic")
    assert (got["tare_g"], got["tare_source"]) == (180, "catalogue")


def test_set_spool_tare_line_default_updates_neighbours_with_catalogue_tare(h):
    a, b, c = _line_spool(h), _line_spool(h), _line_spool(h)
    h.call("set_spool_tare", spool_id=c["id"], empty_g=170.0)  # its own weighing stays
    other = h.call("add_spool", line_id="sunlu-pla", color_name="X", color_hex="#000000", price_uah=1.0)
    got = h.call("set_spool_tare", spool_id=a["id"], empty_g=195.0, update_line_default=True)
    assert got["updated_spools"] == [b["id"]]
    by_id = {s["id"]: s for s in h.call("spools")["spools"]}
    assert (by_id[b["id"]]["tare_g"], by_id[b["id"]]["tare_source"]) == (195, "measured")
    assert (by_id[c["id"]]["tare_g"], by_id[c["id"]]["tare_source"]) == (170, "measured")
    assert by_id[other["id"]]["tare_source"] == "catalogue"
    assert h.call("set_spool_tare", spool_id=a["id"], empty_g=196.0)["updated_spools"] == []


def test_spools_report_the_effective_tare(h):
    linked = _line_spool(h)
    h.store.update_spool(linked["id"], tare_g=None, tare_source=None)  # a live fallback to the line
    legacy = h.call("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                    price_uah=1.0, net_g=1000)
    by_id = {s["id"]: s for s in h.call("spools")["spools"]}
    assert by_id[linked["id"]]["tare_g"] is None
    assert (by_id[linked["id"]]["effective_tare_g"], by_id[linked["id"]]["effective_tare_source"]) == (180, "catalogue")
    assert (by_id[legacy["id"]]["effective_tare_g"], by_id[legacy["id"]]["effective_tare_source"]) == (None, None)


def test_a_broken_local_entry_blocks_nothing_and_can_be_removed(h):
    h.store.put_local_line("sunlu-petg", {"material": "Unobtainium"})  # e.g. written by an older version
    h.store.put_local_line("acme-x", {"brand": "Acme"})
    listed = h.call("catalogue_lines", brand="SUNLU")
    assert set(listed["broken"]) == {"sunlu-petg", "acme-x"} and "Unobtainium" in listed["broken"]["sunlu-petg"]
    assert next(x for x in listed["lines"] if x["id"] == "sunlu-petg")["local"] is False  # the built-in one
    spool = _line_spool(h)  # spool tools keep working
    assert h.call("spools")["spools"][0]["id"] == spool["id"]
    data = {"brand": "Acme", "name": "Pro", "material": "PLA", "spool": [
        {"kind": "plastic", "net_g": 1000, "tare_g": 200, "tare_source": "measured"}]}
    assert h.call("add_catalogue_line", line_id="acme-pro", data=data)["local"] is True
    other = h.call("add_spool", line_id="sunlu-pla", color_name="X", color_hex="#000000", price_uah=1.0)
    got = h.call("set_spool_tare", spool_id=other["id"], empty_g=200.0, update_line_default=True)
    assert got["tare_g"] == 200
    bad = h.call_raw("add_catalogue_line", line_id="acme-x", data={"name": "X"})  # still incomplete: refused
    assert bad["isError"] is True and "acme-x" in bad["content"][0]["text"]
    gone = h.call("remove_catalogue_line", line_id="sunlu-petg")
    assert gone["removed"] is True and gone["line"]["local"] is False and gone["line"]["id"] == "sunlu-petg"
    gone = h.call("remove_catalogue_line", line_id="acme-x")
    assert gone == {"line_id": "acme-x", "removed": True, "line": None}
    assert h.call("catalogue_lines")["broken"] == {}
    assert h.call("remove_catalogue_line", line_id="acme-x")["removed"] is False


def test_add_catalogue_line_repairs_a_malformed_entry(h):
    h.store.put_local_line("sunlu-petg", {"dry_c": 55, "spool": "plastic"})
    assert "sunlu-petg" in h.call("catalogue_lines")["broken"]
    line = h.call("add_catalogue_line", line_id="sunlu-petg", data={"dry_c": 50})
    assert line["dry_c"] == 50 and line["spools"][0]["tare_g"] == 180
    assert h.call("catalogue_lines")["broken"] == {}
    h.store.put_local_line("sunlu-pla", ["not", "a", "table"])
    assert h.call("add_catalogue_line", line_id="sunlu-pla", data={"dry_c": 45})["dry_c"] == 45


def test_add_spool_from_line_fills_tray_metadata(h):
    spool = _line_spool(h)
    assert (spool["tray_info_idx"], spool["nozzle_temp_min"], spool["nozzle_temp_max"]) == ("GFSNL08", 240, 260)
    own = _line_spool(h, tray_info_idx="GFG99", nozzle_temp_max=250)
    assert (own["tray_info_idx"], own["nozzle_temp_min"], own["nozzle_temp_max"]) == ("GFG99", 240, 250)
    bad = h.call_raw("add_spool", line_id="sunlu-petg", color_name="X", color_hex="#000000", price_uah=1.0,
                     nozzle_temp_max=230)  # below the line's minimum 240
    assert bad["isError"] is True and "nozzle_temp_min" in bad["content"][0]["text"]


def test_add_spool_from_line_can_be_loaded(h):
    h.service.state = replace(h.service.state, gcode_state="IDLE")
    spool = _line_spool(h)
    r = h.call_raw("load_spool", spool_id=spool["id"], ams=0, slot=1)
    assert r["isError"] is False, r["content"][0]["text"]


# -- calibrations and Studio presets (filament KB stage 2, Task 8) ---------------------


def _err(result: dict) -> str:
    assert result.get("isError") is True, result
    return result["content"][0]["text"]


def _cal(h, **arguments):
    base = {"line_id": "sunlu-petg", "nozzle_diameter": "0.4", "values": {"filament_flow_ratio": 0.98},
            "test": "flow rate"}
    return h.call("calibration_add", **{**base, **arguments})


def test_calibration_add_supersedes_and_lists(h):
    first = _cal(h, measured_on="2026-12-01")
    assert first["active"] is True and first["scope"] == "line" and first["scope_key"] == ""
    assert first["printer_profile"] == h.settings.profile.name and first["nozzle_type"] == "standard"
    second = _cal(h, values={"filament_flow_ratio": 0.97, "pressure_advance": 0.025}, nozzle_diameter=0.4)
    assert second["nozzle_diameter"] == "0.4" and second["values"]["pressure_advance"] == 0.025
    active = h.call("calibrations", line_id="sunlu-petg")["calibrations"]
    assert [c["id"] for c in active] == [second["id"]]
    every = h.call("calibrations", include_inactive=True)["calibrations"]
    assert {c["id"]: c["active"] for c in every} == {first["id"]: False, second["id"]: True}

    back = h.call("calibration_set_active", calibration_id=first["id"], active=True)
    assert back["active"] is True
    assert [c["id"] for c in h.call("calibrations")["calibrations"]] == [first["id"]]
    assert "no calibration 999" in _err(h.call_raw("calibration_set_active", calibration_id=999, active=False))


def test_calibration_add_refuses_bad_values_and_keys(h):
    assert "filament_flow_ratio" in _err(h.call_raw(
        "calibration_add", line_id="sunlu-petg", nozzle_diameter="0.4", values={"filament_flow_ratio": 2.0},
        test="flow"))
    assert "bed_shape" in _err(h.call_raw(
        "calibration_add", line_id="sunlu-petg", nozzle_diameter="0.4", values={"bed_shape": 1}, test="x"))
    assert "values" in _err(h.call_raw(
        "calibration_add", line_id="sunlu-petg", nozzle_diameter="0.4", values={}, test="x"))
    assert "nope" in _err(h.call_raw("calibration_add", line_id="nope", nozzle_diameter="0.4",
                                     values={"filament_flow_ratio": 1.0}, test="x"))
    assert "0.3" in _err(h.call_raw("calibration_add", line_id="sunlu-petg", nozzle_diameter="0.3",
                                    values={"filament_flow_ratio": 1.0}, test="x"))
    assert "measured_on" in _err(h.call_raw("calibration_add", line_id="sunlu-petg", nozzle_diameter="0.4",
                                            values={"filament_flow_ratio": 1.0}, test="x", measured_on="1.12"))
    assert "test" in _err(h.call_raw("calibration_add", line_id="sunlu-petg", nozzle_diameter="0.4",
                                     values={"filament_flow_ratio": 1.0}, test=" "))
    assert h.call("calibrations", include_inactive=True)["calibrations"] == []


def test_calibration_add_checks_the_scope_key(h):
    args = {"line_id": "sunlu-petg", "nozzle_diameter": "0.4", "values": {"filament_flow_ratio": 1.0}, "test": "x"}
    assert "scope" in _err(h.call_raw("calibration_add", **args, scope="roll"))
    assert "scope_key" in _err(h.call_raw("calibration_add", **args, scope="line", scope_key="x"))
    assert "slug" in _err(h.call_raw("calibration_add", **args, scope="colour", scope_key="Jet Black"))
    assert "scope_key" in _err(h.call_raw("calibration_add", **args, scope="batch", scope_key=""))
    assert "scope_key" in _err(h.call_raw("calibration_add", **args, scope="batch"))
    assert "nozzle_type" in _err(h.call_raw("calibration_add", **args, nozzle_type="hardened"))
    other = h.call("add_spool", line_id="sunlu-pla", color_name="X", color_hex="#000000", price_uah=1.0)
    assert "sunlu-petg" in _err(h.call_raw("calibration_add", **args, scope="spool", scope_key=str(other["id"])))
    assert "no spool 999" in _err(h.call_raw("calibration_add", **args, scope="spool", scope_key="999"))
    assert "spool id" in _err(h.call_raw("calibration_add", **args, scope="spool", scope_key="x1"))
    own = _line_spool(h)
    assert _cal(h, scope="spool", scope_key=str(own["id"]))["scope_key"] == str(own["id"])
    assert _cal(h, scope="colour", scope_key="jet-black")["scope_key"] == "jet-black"
    assert _cal(h, scope="batch", scope_key=" L 2311 ")["scope_key"] == "L 2311"
    assert _line_spool(h, batch=" L 2311 ")["batch"] == "L 2311"
    high = _cal(h, nozzle_type="high-flow")
    assert high["nozzle_type"] == "high-flow" and "not applied yet" in high["note"]
    assert "note" not in _cal(h)


def test_spool_colour_slug_is_checked(h):
    spool = _line_spool(h, colour_slug="jet-black")
    assert spool["colour_slug"] == "jet-black"
    assert h.call("update_spool", spool_id=spool["id"], colour_slug="black")["colour_slug"] == "black"
    assert "colour_slug" in _err(h.call_raw("update_spool", spool_id=spool["id"], colour_slug="Black"))
    bad = h.call_raw("add_spool", line_id="sunlu-petg", color_name="X", color_hex="#000000", price_uah=1.0,
                     colour_slug="-x")
    assert "colour_slug" in _err(bad)


def test_calibration_resolve_shows_layers_and_sources(h):
    h.service.state = replace(h.service.state, nozzle_diameter=0.4)
    spool = _line_spool(h, colour_slug="black")
    _cal(h, values={"filament_flow_ratio": 0.98, "pressure_advance": 0.02}, measured_on="2026-12-01")
    _cal(h, scope="spool", scope_key=str(spool["id"]), values={"filament_flow_ratio": 0.96}, test="flow spool",
         measured_on="2026-12-02")
    got = h.call("calibration_resolve", spool_id=spool["id"])
    assert got["preset_name"] == f"BMCP SUNLU PETG black #{spool['id']} @P2S 0.4"
    assert got["base"] == "SUNLU PETG @BBL P2S" and got["base_fallback"] is None and got["nozzle"] == "0.4"
    assert got["values"]["filament_flow_ratio"] == {
        "value": 0.96, "layer": "spool", "source": "калибровка 02.12, flow spool"}
    assert got["values"]["pressure_advance"]["layer"] == "line"

    assert got["bases_known"] is False and "vendor base is assumed" in got["note"]
    # sunlu-petg is not verified: its catalogue values are shown, never applied (spec section 3)
    assert got["catalogue_reference"] == {
        "nozzle_temperature_range_low": 240, "nozzle_temperature_range_high": 260, "filament_density": 1.27,
    }
    assert "filament_density" not in got["values"]

    h.service.slicer.bases_answer = frozenset({"Generic PETG @BBL P2S"})
    line = h.call("calibration_resolve", line_id="sunlu-petg", colour_slug="black", nozzle_diameter="0.4")
    assert line["bases_known"] is True and "note" not in line
    assert line["preset_name"] == "BMCP SUNLU PETG black @P2S 0.4"
    assert line["base"] == "Generic PETG @BBL P2S" and line["base_fallback"] == "SUNLU PETG @BBL P2S"
    assert line["values"]["filament_flow_ratio"]["layer"] == "line"
    assert any("Generic PETG" in n for n in line["notes"])
    none = h.call("calibration_resolve", line_id="sunlu-pla")  # no calibration, the printer's nozzle
    assert "калибровки для сопла 0.4 нет" in none["notes"]

    assert "spool_id or line_id" in _err(h.call_raw("calibration_resolve"))
    assert "not both" in _err(h.call_raw("calibration_resolve", spool_id=spool["id"], line_id="sunlu-petg"))
    unlinked = h.call("add_spool", brand="X", material="PLA", net_g=1000, color_name="X", color_hex="#000000",
                      price_uah=1.0)
    assert "not linked" in _err(h.call_raw("calibration_resolve", spool_id=unlinked["id"]))
    h.service.state = replace(h.service.state, nozzle_diameter=None)
    assert "nozzle_diameter" in _err(h.call_raw("calibration_resolve", spool_id=spool["id"]))


def test_record_wizard_flow_ratio_line_scope(h):
    spool = _line_spool(h)
    got = h.call("record_wizard", spool_id=spool["id"], flow_ratio=0.97, max_volumetric_speed=18,
                 nozzle_diameter="0.4", measured_on="2026-12-05", notes="pass 2")
    cal = got["calibration"]
    assert (cal["line_id"], cal["scope"], cal["scope_key"], cal["nozzle_type"]) == ("sunlu-petg", "line", "", "standard")
    assert cal["values"] == {"filament_flow_ratio": 0.97, "filament_max_volumetric_speed": 18}
    assert cal["test"] == "Studio wizard: flow ratio, max volumetric speed"
    assert (cal["measured_on"], cal["notes"], cal["active"]) == ("2026-12-05", "pass 2", True)
    assert got["preset_name"] == "BMCP SUNLU PETG @P2S 0.4"
    assert h.call("calibrations", line_id="sunlu-petg")["calibrations"][0]["id"] == cal["id"]
    k = h.call("record_wizard", spool_id=spool["id"], pressure_advance=0.03, scope="spool", nozzle_diameter=0.4)
    assert k["calibration"]["test"] == "Studio wizard: flow dynamics"
    assert k["calibration"]["scope_key"] == str(spool["id"])
    assert k["preset_name"] == f"BMCP SUNLU PETG #{spool['id']} @P2S 0.4"


def test_record_wizard_takes_the_printer_nozzle_when_not_named(h):
    spool = _line_spool(h)
    h.service.state = replace(h.service.state, nozzle_diameter="0.4")
    got = h.call("record_wizard", spool_id=spool["id"], flow_ratio=0.97)
    assert got["calibration"]["nozzle_diameter"] == "0.4"


def test_record_wizard_without_reported_nozzle_asks_for_it(h):
    spool = _line_spool(h)
    h.service.state = replace(h.service.state, nozzle_diameter=None)
    assert "pass nozzle_diameter" in _err(h.call_raw("record_wizard", spool_id=spool["id"], flow_ratio=0.97))


def test_record_wizard_refuses_unlinked_spool(h):
    unlinked = h.call("add_spool", brand="X", material="PLA", net_g=1000, color_name="X", color_hex="#000000",
                      price_uah=1.0)
    err = _err(h.call_raw("record_wizard", spool_id=unlinked["id"], flow_ratio=0.97, nozzle_diameter="0.4"))
    assert f"spool {unlinked['id']} has no catalogue line" in err and "spool_links" in err and "line_id" in err
    assert "no spool 999" in _err(h.call_raw("record_wizard", spool_id=999, flow_ratio=0.97, nozzle_diameter="0.4"))
    assert h.call("calibrations", include_inactive=True)["calibrations"] == []


def test_record_wizard_colour_scope_needs_slug(h):
    plain = _line_spool(h)
    err = _err(h.call_raw("record_wizard", spool_id=plain["id"], flow_ratio=0.97, scope="colour",
                          nozzle_diameter="0.4"))
    assert "update_spool(colour_slug=...)" in err
    err = _err(h.call_raw("record_wizard", spool_id=plain["id"], flow_ratio=0.97, scope="batch",
                          nozzle_diameter="0.4"))
    assert "update_spool(batch=...)" in err
    full = _line_spool(h, colour_slug="black", batch="B7")
    by_colour = h.call("record_wizard", spool_id=full["id"], flow_ratio=0.97, scope="colour", nozzle_diameter="0.4")
    assert by_colour["calibration"]["scope_key"] == "black"
    by_batch = h.call("record_wizard", spool_id=full["id"], flow_ratio=0.96, scope="batch", nozzle_diameter="0.4")
    assert by_batch["calibration"]["scope_key"] == "B7"
    assert "scope" in _err(h.call_raw("record_wizard", spool_id=full["id"], flow_ratio=0.97, scope="roll",
                                      nozzle_diameter="0.4"))


def test_record_wizard_out_of_range_refused(h):
    spool = _line_spool(h)
    assert "filament_flow_ratio" in _err(h.call_raw("record_wizard", spool_id=spool["id"], flow_ratio=1.5,
                                                    nozzle_diameter="0.4"))
    assert "at least one" in _err(h.call_raw("record_wizard", spool_id=spool["id"], nozzle_diameter="0.4"))
    assert h.call("calibrations", include_inactive=True)["calibrations"] == []


def test_studio_presets_scan_lists_the_agent_answer(h):
    h.service.slicer.presets = [{"name": "Elegoo PLA Black P2S", "inherits": "Generic PLA @BBL P2S",
                                 "account": "1234", "values": {"filament_flow_ratio": 1.0189},
                                 "other_keys": ["filament_notes"]}]
    assert h.call("studio_presets_scan") == {"presets": h.service.slicer.presets}
    assert h.service.wakes == 1


def test_studio_preset_import_stores_the_registry_values(h):
    h.service.slicer.presets = [
        {"name": "Elegoo PLA Black P2S", "inherits": "Generic PLA @BBL P2S", "account": "1234",
         "values": {"filament_flow_ratio": 1.0189, "filament_max_volumetric_speed": 16.25},
         "other_keys": ["filament_start_gcode", "filament_notes"]},
        {"name": "Empty", "inherits": "Generic PLA @BBL P2S", "account": "1234", "values": {},
         "other_keys": ["filament_notes"]},
    ]
    got = h.call("studio_preset_import", name="Elegoo PLA Black P2S", line_id="elegoo-pla", nozzle_diameter="0.4",
                 scope="colour", scope_key="black")
    cal = got["calibration"]
    assert cal["values"] == {"filament_flow_ratio": 1.0189, "filament_max_volumetric_speed": 16.25}
    assert cal["test"] == "imported from Studio: Elegoo PLA Black P2S"
    assert (cal["line_id"], cal["scope"], cal["scope_key"]) == ("elegoo-pla", "colour", "black")
    assert got["not_imported"] == ["filament_start_gcode", "filament_notes"] and "warning" not in got
    petg = h.call("studio_preset_import", name="Elegoo PLA Black P2S", line_id="sunlu-petg", nozzle_diameter="0.4")
    assert "not a PETG preset" in petg["warning"]
    h.call("calibration_set_active", calibration_id=petg["calibration"]["id"], active=False)
    stored = h.call("calibrations", line_id="elegoo-pla")["calibrations"]
    assert [c["values"] for c in stored] == [cal["values"]]

    assert "no registry values" in _err(h.call_raw(
        "studio_preset_import", name="Empty", line_id="elegoo-pla", nozzle_diameter="0.4"))
    assert "no Studio preset" in _err(h.call_raw(
        "studio_preset_import", name="elegoo pla black p2s", line_id="elegoo-pla", nozzle_diameter="0.4"))
    assert len(h.call("calibrations", include_inactive=True)["calibrations"]) == 2


def test_export_presets_sends_the_bmcp_name_and_overrides(h):
    h.service.state = replace(h.service.state, nozzle_diameter=0.4)
    h.service.slicer.bases_answer = frozenset({"SUNLU PETG @BBL P2S", "Generic PETG @BBL P2S"})
    spool = _line_spool(h, colour_slug="black")
    _cal(h, values={"filament_flow_ratio": 0.98, "pressure_advance": 0.025})
    got = h.call("export_presets", spool_id=spool["id"])
    assert got["exported"] == [{"name": "BMCP SUNLU PETG black @P2S 0.4", "account": "1234",
                                "file": "BMCP SUNLU PETG black @P2S 0.4.json"}]
    assert h.service.slicer.exports == [
        ("BMCP SUNLU PETG black @P2S 0.4", "SUNLU PETG @BBL P2S",
         {"filament_flow_ratio": 0.98, "pressure_advance": 0.025}),
    ]

    h.service.slicer.exports.clear()
    h.call("export_presets", line_id="sunlu-petg")
    names = sorted(e[0] for e in h.service.slicer.exports)
    assert names == ["BMCP SUNLU PETG @P2S 0.4", "BMCP SUNLU PETG black @P2S 0.4"]
    assert "not both" in _err(h.call_raw("export_presets", spool_id=spool["id"], line_id="sunlu-petg"))
    assert _err(h.call_raw("export_presets")).endswith("give spool_id or line_id")
    h.service.state = replace(h.service.state, nozzle_diameter=None)
    assert "nozzle" in _err(h.call_raw("export_presets", spool_id=spool["id"]))

    h.service.state = replace(h.service.state, nozzle_diameter=0.4)
    h.service.slicer.refuse = "BMCP SUNLU PETG black @P2S 0.4.json is not an own BMCP preset"
    refused = h.call("export_presets", spool_id=spool["id"])
    assert refused["exported"] == [] and refused["refused"] == [
        {"name": "BMCP SUNLU PETG black @P2S 0.4", "error": h.service.slicer.refuse}]

    from bambu_mcp.slicer import OLD_AGENT_STUDIO_TEXT

    h.service.slicer.exports.clear()
    h.service.slicer.refuse = OLD_AGENT_STUDIO_TEXT  # an old agent: one error, no list of refusals
    assert OLD_AGENT_STUDIO_TEXT in _err(h.call_raw("export_presets", line_id="sunlu-petg"))
    assert len(h.service.slicer.exports) == 1


def test_studio_tools_on_the_real_service_wake_the_pc(jh):
    jh.service._slicer = None
    assert "not configured" in _err(jh.call_raw("studio_presets_scan"))

    preset = {"name": "Elegoo PLA Black P2S", "inherits": "Generic PLA @BBL P2S", "account": "1234",
              "values": {"filament_flow_ratio": 1.0189}, "other_keys": []}

    def agent(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"presets": [preset]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(agent))
    jh.service._slicer = SliceClient("http://192.0.2.20:11436", "slice-token", http)
    assert jh.call("studio_presets_scan") == {"presets": [preset]}
    assert jh.waker.calls == 1
    asyncio.run(http.aclose())


# -- low-stock notice (filament KB stage 4, task 5) ---------------------------------------------


def test_spool_tools_take_and_show_low_stock_g(h):
    spool = h.call("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                   price_uah=1.0, net_g=1000, low_stock_g=200)
    assert spool["low_stock_g"] == 200
    assert h.call("update_spool", spool_id=spool["id"], low_stock_g=0)["low_stock_g"] == 0  # 0 = off
    plain = h.call("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                   price_uah=1.0, net_g=1000)
    assert plain["low_stock_g"] is None
    assert h.call_raw("update_spool", spool_id=spool["id"], low_stock_g=-1)["isError"] is True
    assert h.call_raw("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                      price_uah=1.0, net_g=1000, low_stock_g=-5)["isError"] is True
    assert len(h.store.spools()) == 2


def test_spool_changing_tools_check_low_stock(h):
    spool = _line_spool(h)
    sid = spool["id"]
    start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
    print_id = _run_print(h.store, h.settings, "gear", start, start.replace(hour=11))
    for call in (
        ("weigh_spool", {"spool_id": sid, "gross_g": 1100.0}),
        ("set_spool_weight", {"spool_id": sid, "remaining_g": 100.0}),
        ("update_spool", {"spool_id": sid, "net_g": 900.0}),
        ("update_print", {"print_id": print_id, "grams": 10.0, "spool_id": sid}),
    ):
        before = h.service.low_checks
        h.call(call[0], **call[1])
        assert h.service.low_checks == before + 1, call[0]


def _locked_profile(layer=0.2):
    profile = json.loads((MANIFESTS / "part.print.json").read_text(encoding="utf-8"))["profile"]
    return {**profile, "layer_mm": layer, "layer_locked": ["magnet pocket depth on 0.2 mm layers"]}


def test_a_locked_layer_holds_in_every_variant_and_slice(jh):
    job_id = jh.add_job(hints=EVAL_HINTS, profile=_locked_profile())
    result = jh.call("evaluate_job", job_id=job_id, goal="fit")      # fit's own points use 0.16 and 0.12
    assert {dict(r.overrides)["layer_height"] for r in jh.slicer.requests} == {0.2}
    assert "слой 0.2 мм задан моделью" in result["text"]
    assert json.loads(jh.store.job(job_id).explicit_json or "{}") == {}   # the lock is not stored as the owner's
    jh.slicer.requests.clear()
    jh.call("slice_job", job_id=job_id, settings={"layer_height": 0.12})  # the owner's word wins
    jh.wait_status(job_id, "sliced")
    assert dict(jh.slicer.requests[-1].overrides)["layer_height"] == 0.12


def test_update_spool_clear_low_stock_g_drops_the_own_threshold(h):
    spool = h.call("add_spool", brand="X", material="PETG", color_name="X", color_hex="#000000",
                   price_uah=1.0, net_g=1000, low_stock_g=200)
    back = h.call("update_spool", spool_id=spool["id"], clear=["low_stock_g"])
    assert back["low_stock_g"] is None
    assert "low_stock_g" in _err(h.call_raw("update_spool", spool_id=spool["id"], low_stock_g=100,
                                            clear=["low_stock_g"]))


def test_update_spool_has_clear_and_no_low_stock_default_any_more(h):
    tools = {t["name"]: t for t in h.rpc("tools/list")["tools"]}
    props = tools["update_spool"]["inputSchema"]["properties"]
    assert "clear" in props and "low_stock_default" not in props


def test_update_spool_clear_empties_fields(h):
    spool = _line_spool(h, batch="B1", seller="Rozetka", bought_on="2026-11-30", colour_slug="jet-black",
                        low_stock_g=200)
    got = h.call("update_spool", spool_id=spool["id"],
                 clear=["batch", "seller", "bought_on", "colour_slug", "low_stock_g"])
    assert (got["batch"], got["seller"], got["bought_on"], got["colour_slug"], got["low_stock_g"]) == (
        None, None, None, None, None)
    assert got["line_id"] == "sunlu-petg"


def test_update_spool_clear_line_clears_kind_and_the_catalogue_tare_but_not_the_colour(h):
    spool = _line_spool(h, colour_slug="jet-black")
    got = h.call("update_spool", spool_id=spool["id"], clear=["line_id"])
    assert (got["line_id"], got["spool_kind"], got["tare_g"], got["colour_slug"]) == (None, None, None, "jet-black")


def test_update_spool_clear_refusals_save_nothing(h):
    spool = _line_spool(h, batch="B1")
    assert "brand" in _err(h.call_raw("update_spool", spool_id=spool["id"], clear=["brand"]))
    assert "batch" in _err(h.call_raw("update_spool", spool_id=spool["id"], clear=["batch"], batch="x"))
    assert "bought_on" in _err(h.call_raw("update_spool", spool_id=spool["id"], bought_on="2999-01-01",
                                          batch="B2"))
    assert h.call("spools")["spools"][0]["batch"] == "B1"


def test_attach_scan_and_scans_tools(tmp_path):
    from banding_images import png, wall

    root = tmp_path / "scans_in"
    root.mkdir()
    (root / "wall.png").write_bytes(png(wall(), dpi=25.4 * 25))
    (tmp_path / "data").mkdir()
    harness = JobHarness(tmp_path / "data", scans_root=root)
    print_id = harness.store.open_print(("coupon", "t1", "g1"), datetime(2026, 12, 4), "external")
    with harness.client:
        done = harness.call("attach_scan", print_id=print_id, path=str(root / "wall.png"), layer_height_mm=0.2)
        listed = harness.call("scans", print_id=print_id)
        no_height = harness.error("attach_scan", print_id=print_id, path=str(root / "wall.png"))
        missing = harness.error("scans", print_id=999)
    harness.store.close()
    assert done["analysed"] is True and done["report"]["kind"] == "clean"
    assert "чисто" in done["text"] and "DPI" in done["text"]
    assert [s["scan_id"] for s in listed["scans"]] == [done["scan_id"]]
    assert listed["scans"][0]["text"] == done["text"]
    assert "layer_height_mm" in no_height
    assert "999" in missing
    assert (tmp_path / "data" / "scans" / f"{done['scan_id']}.png").exists()


def test_attach_scans_analyse_one_at_a_time(tmp_path, monkeypatch):
    import threading
    import time

    from bambu_mcp import mcp_server

    root = tmp_path / "scans_in"
    root.mkdir()
    (tmp_path / "data").mkdir()
    state = {"running": 0, "peak": 0}
    guard = threading.Lock()

    def slow_attach(*args, **kwargs):
        with guard:
            state["running"] += 1
            state["peak"] = max(state["peak"], state["running"])
        time.sleep(0.15)
        with guard:
            state["running"] -= 1
        raise mcp_server.ScanError("stub")

    monkeypatch.setattr(mcp_server, "attach_scan_file", slow_attach)
    harness = JobHarness(tmp_path / "data", scans_root=root)

    with harness.client:
        first = threading.Thread(target=harness.call_raw, args=("attach_scan",), kwargs={"print_id": 1, "path": "x"})
        first.start()
        harness.call_raw("attach_scan", print_id=1, path="x")
        first.join()
    harness.store.close()
    assert state["peak"] == 1


def test_attach_scan_off_without_root(tmp_path):
    harness = JobHarness(tmp_path)
    with harness.client:
        text = harness.error("attach_scan", print_id=1, path=str(tmp_path / "x.png"))
    harness.store.close()
    assert "scans_root" in text


def test_print_passport_tool(tmp_path):
    harness = JobHarness(tmp_path)
    print_id = harness.store.open_print(("studio-thing", "t1", "g1"), datetime(2026, 12, 5), "external")
    with harness.client:
        got = harness.call("print_passport", print_id=print_id)
        missing = harness.error("print_passport", print_id=999)
    harness.store.close()
    assert got["print"]["id"] == print_id and got["model"] is None and got["k"] == "не отслеживается до KB stage 3"
    assert "999" in missing


# -- roles, copies and tower (Task 11) -------------------------------------------------------


def add_role_job(jh: JobHarness, tmp_path: Path, *, sidecar: bool = True, **changes) -> int:
    from roles_fixtures import part

    folder = tmp_path / "cad"
    folder.mkdir(exist_ok=True)
    path, roles, manifest = part(folder)
    manifest.update({"roles": "box.roles.json", **changes})
    return create_job_from_bytes(
        jh.store, jh.settings, json.dumps(manifest).encode("utf-8"), path.read_bytes(), roles if sidecar else None
    ).id


def test_job_status_says_whether_the_role_map_was_kept(jh, tmp_path):
    kept = jh.call("job_status", job_id=add_role_job(jh, tmp_path))
    assert (kept["role_map"], kept["role_map_note"]) == ("kept", None)
    unread = jh.call("job_status", job_id=add_role_job(jh, tmp_path, sidecar=False))
    assert unread["role_map"] == "unread"
    assert unread["role_map_note"] == "role map box.roles.json not kept: the role map was not sent"
    plain = jh.call("job_status", job_id=jh.add_job())
    assert (plain["role_map"], plain["role_map_note"]) == (None, None)
    tools = {t["name"]: t for t in jh.rpc("tools/list")["tools"]}
    assert "role_map" in tools["job_status"]["description"]


def test_create_job_result_carries_the_role_map_note(tmp_path):
    from roles_fixtures import part

    root = tmp_path / "builds"
    (root / "box").mkdir(parents=True)
    _path, _roles, manifest = part(root / "box")  # the sidecar is not written next to the manifest
    manifest.update({"roles": "box.roles.json"})
    (root / "box" / "box.print.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "data").mkdir()
    harness = JobHarness(tmp_path / "data", jobs_root=root)
    with harness.client:
        created = harness.call("create_job", manifest_path=str(root / "box" / "box.print.json"))
    harness.store.close()
    assert created["role_map_note"].startswith("role map box.roles.json not kept: ")


def test_mcp_slice_job_roles_flag_is_stored(jh, tmp_path):
    job_id = add_role_job(jh, tmp_path)
    assert jh.call("job_status", job_id=job_id)["compile"] is None
    assert jh.call("slice_job", job_id=job_id, roles=True)["status"] == "slicing"
    jh.wait_status(job_id, "sliced")
    assert json.loads(jh.store.job(job_id).compile_json) == {"roles": True, "copies": None, "tower": None}
    assert jh.slicer.requests[-1].compile["paint"]["enforce"] == [[10, 12]]
    status = jh.call("job_status", job_id=job_id)
    assert status["compile"] == {"roles": True, "copies": None, "tower": None}
    assert status["compiler_lines"][0] == "шов в канале"

    assert jh.error("slice_job", job_id=job_id, copies=9) == "copies must be 1..4"
    assert jh.store.job(job_id).status == "sliced"  # refused before anything changed
    jh.call("slice_job", job_id=job_id, copies=2)
    jh.wait_status(job_id, "sliced")
    assert json.loads(jh.store.job(job_id).compile_json) == {"roles": True, "copies": 2, "tower": None}
    assert jh.slicer.requests[-1].compile["copies"] == 2
    jh.call("slice_job", job_id=job_id, tower=True)  # one named: the other is reset
    jh.wait_status(job_id, "sliced")
    assert json.loads(jh.store.job(job_id).compile_json) == {"roles": True, "copies": None, "tower": True}

    readymade = jh.add_job(hints={})
    assert "cad-workshop part" in jh.error("slice_job", job_id=readymade, copies=2)
    multi = add_role_job(jh, tmp_path, filaments=[
        {"index": 1, "material": "PETG", "color": "#FFFFFF"}, {"index": 2, "material": "PETG", "color": "#000000"},
    ])
    assert "one filament" in jh.error("slice_job", job_id=multi, tower=True)
    assert jh.store.job(multi).compile_json is None
    tools = {t["name"]: t for t in jh.rpc("tools/list")["tools"]}
    assert {"roles", "copies", "tower"} <= set(tools["slice_job"]["inputSchema"]["properties"])
    for name in ("slice_job", "evaluate_job"):
        assert "roles" in tools[name]["description"]


def test_mcp_evaluate_job_roles_flag(jh, tmp_path):
    job_id = add_role_job(jh, tmp_path)
    result = jh.call("evaluate_job", job_id=job_id, roles=True)
    assert result["status"] == "done"
    assert json.loads(jh.store.job(job_id).compile_json)["roles"] is True
    assert jh.slicer.requests and all(r.compile is not None for r in jh.slicer.requests)


def test_mcp_roles_default_leaves_the_choice_unmade(jh, tmp_path):
    job_id = add_role_job(jh, tmp_path)
    jh.call("slice_job", job_id=job_id)
    jh.wait_status(job_id, "sliced")
    assert jh.store.job(job_id).compile_json is None  # roles_default (false) applies
    assert jh.slicer.requests[-1].compile is None


def test_create_job_reads_the_role_facts_off_the_event_loop(tmp_path, monkeypatch):
    import asyncio

    from roles_fixtures import part

    from bambu_mcp import rolemap

    seen: list[bool] = []
    real = rolemap.role_facts

    def recording(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append(True)
        except RuntimeError:
            seen.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(rolemap, "role_facts", recording)
    root = tmp_path / "builds"
    (root / "box").mkdir(parents=True)
    _path, sidecar, manifest = part(root / "box")
    manifest.update({"roles": "box.roles.json"})
    (root / "box" / "box.roles.json").write_bytes(sidecar)
    (root / "box" / "box.print.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "data").mkdir()
    harness = JobHarness(tmp_path / "data", jobs_root=root)
    with harness.client:
        created = harness.call("create_job", manifest_path=str(root / "box" / "box.print.json"))
    harness.store.close()
    assert created["role_map_note"] is None
    assert seen == [False]


# -- calibration runs (filament KB stage 5B) -----------------------------------------


def _run(h, kind="retraction", values=(0.2, 0.4, 0.6), status="ready", variable="filament_retraction_length",
         material="PETG", plan=None):
    spool = h.store.add_spool("SUNLU", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    h.store.update_spool(spool, line_id="sunlu-petg")
    run = h.store.add_run(kind=kind, line_id="sunlu-petg", spool_id=spool, slot=1, nozzle_diameter="0.4",
                          nozzle_type="standard", material=material, variable=variable,
                          plan=plan or {"values": list(values)}, process="0.20mm Standard @BBL P2S",
                          now=datetime(2026, 12, 6, tzinfo=timezone.utc))
    jobs = []
    for v in values if kind == "retraction" else (None,):
        job_id = h.store.add_job(f"cal-{v}", "part", "{}", "0" * 64, datetime(2026, 12, 6, tzinfo=timezone.utc))
        h.store.add_run_job(run.id, job_id, v)
        jobs.append(job_id)
    if status != "building":
        h.store.set_run_status(run.id, status, now=datetime(2026, 12, 6, tzinfo=timezone.utc))
    return run.id, jobs


def test_calibration_run_pick_writes_the_calibration_and_closes_the_run(h):
    run_id, _jobs = _run(h)
    out = h.call("calibration_run_pick", run_id=run_id, value=0.4)
    record = out["record"]
    assert record["values"] == {"filament_retraction_length": 0.4} and record["active"] is True
    assert record["test"].startswith(f"retraction run #{run_id}") and "0.20mm Standard @BBL P2S" in record["test"]
    assert out["run"]["status"] == "done" and out["run"]["winner"] == 0.4
    assert out["run"]["record"]["id"] == record["id"]
    assert out["unprinted"] == [0.2, 0.4, 0.6] and "Не печатались: 0.2, 0.4, 0.6" in out["text"]
    assert "—" not in out["text"] and ";" not in out["text"]
    (cal,) = h.call("calibrations", line_id="sunlu-petg")["calibrations"]
    assert cal["id"] == record["id"]


def test_calibration_run_pick_refuses_a_value_off_the_plan_and_a_closed_run(h):
    run_id, _ = _run(h)
    text = _err(h.call_raw("calibration_run_pick", run_id=run_id, value=0.7))
    assert "0.7" in text and "0.2, 0.4, 0.6" in text
    assert h.store.run(run_id).status == "ready"
    h.store.set_run_status(run_id, "cancelled", now=datetime(2026, 12, 6, tzinfo=timezone.utc))
    assert "отменён" in _err(h.call_raw("calibration_run_pick", run_id=run_id, value=0.4))
    assert "нет" in _err(h.call_raw("calibration_run_pick", run_id=999, value=0.4))


def test_calibration_run_pick_of_a_fit_stores_the_raw_value_and_names_the_key(h):
    run_id, _ = _run(h, kind="fit", values=(0.0, 0.05, 0.1), variable="press_fit_mm",
                     plan={"values": [0.0, 0.05, 0.1], "feature": "press"})
    out = h.call("calibration_run_pick", run_id=run_id, value=0.05)
    assert out["record"]["value"] == 0.05 and out["record"]["feature"] == "press"
    assert out["record"]["material"] == "PETG" and out["record"]["active"] is True
    assert "press_fit_mm для PETG" in out["text"] and "clearance_add_mm" in out["text"]
    (fit,) = h.call("fit_results", material="petg")["fit_results"]
    assert fit["id"] == out["record"]["id"]
    assert h.call("calibrations")["calibrations"] == []


def test_calibration_run_cancel_twice_is_fine(h):
    run_id, _ = _run(h)

    def cancel(rid):
        run = h.store.run(rid)
        if run is None:
            raise KeyError(rid)
        if run.status != "cancelled":
            if not run.open:
                raise ValueError(f"прогон #{rid} уже закрыт ({run.status}), отменять нечего")
            h.store.set_run_status(rid, "cancelled", now=datetime(2026, 12, 6, tzinfo=timezone.utc))
        return h.store.run(rid)

    h.service.cancel_calibration_run = cancel
    assert h.call("calibration_run_cancel", run_id=run_id)["status"] == "cancelled"
    assert h.call("calibration_run_cancel", run_id=run_id)["status"] == "cancelled"
    assert "нет" in _err(h.call_raw("calibration_run_cancel", run_id=999))


def test_calibration_run_create_and_list(h):
    calls = []

    def start(kind, slot, **kw):
        calls.append((kind, slot, kw))
        if kind == "nope":
            raise ValueError("kind: один из temp_tower, retraction, fit, а не 'nope'")
        run_id, _ = _run(h, status="building")
        return h.store.run(run_id)

    h.service.start_calibration_run = start
    out = h.call("calibration_run_create", kind="retraction", slot=1, values=[0.2, 0.4, 0.6])
    assert out["status"] == "building" and out["plan"] == {"values": [0.2, 0.4, 0.6]}
    assert [j["value"] for j in out["jobs"]] == [0.2, 0.4, 0.6]
    assert all(j["printed"] is False for j in out["jobs"])
    assert calls[0][2]["values"] == [0.2, 0.4, 0.6] and calls[0][2]["variable"] == "length"
    assert "kind" in _err(h.call_raw("calibration_run_create", kind="nope", slot=1))
    (listed,) = h.call("calibration_runs", open_only=True)["runs"]
    assert listed["id"] == out["id"]
    assert h.call("calibration_runs", run_id=out["id"])["runs"][0]["id"] == out["id"]
    assert "нет" in _err(h.call_raw("calibration_runs", run_id=999))


def test_spool_links_lists_only_unlinked_active_spools(h):
    cols = {"color_hex": "#FF0000", "price_uah": 600, "net_g": 1000}
    h.call("add_spool", line_id="sunlu-petg", spool_kind="plastic", color_name="Blue", **cols)
    unlinked = h.call("add_spool", brand="Sunlu", material="PETG", color_name="Grey", **cols)
    retired = h.call("add_spool", brand="Sunlu", material="PETG", color_name="Old", **cols)
    h.call("update_spool", spool_id=retired["id"], active=False)
    odd = h.call("add_spool", brand="555", material="PETG", color_name="Black", **cols)
    result = h.call("spool_links")
    assert result["linked"] == 1
    by_id = {e["spool"]["id"]: e for e in result["unlinked"]}
    assert set(by_id) == {unlinked["id"], odd["id"]}
    assert any(c["line_id"] == "sunlu-petg" for c in by_id[unlinked["id"]]["candidates"])
    assert "hint" not in by_id[unlinked["id"]]
    assert by_id[odd["id"]]["candidates"] == []
    assert "add_catalogue_line" in by_id[odd["id"]]["hint"] and "555" in by_id[odd["id"]]["hint"]
    assert {sp.id: sp.line_id for sp in h.store.spools(active_only=False)}[unlinked["id"]] is None  # read only
    known_brand = h.call("add_spool", brand="Sunlu", material="PVA", color_name="Red", **cols)
    hint = {e["spool"]["id"]: e for e in h.call("spool_links")["unlinked"]}[known_brand["id"]]["hint"]
    assert hint == "У Sunlu в каталоге нет линейки из PVA. Можно создать свою через add_catalogue_line."
