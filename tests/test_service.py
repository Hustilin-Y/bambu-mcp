import asyncio
import copy
import hashlib
import io
import json
import logging
import os
import threading
import re
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from bambu_mcp import jobs as jobs_module
from bambu_mcp import app_api, mcp_server
from bambu_mcp import service as service_module
from bambu_mcp.compiler import Small
from bambu_mcp.config import Secrets, Settings
from bambu_mcp.evaluation import GOALS
from bambu_mcp.messages import md_literal, render_cost, render_proposal, render_sliced, unseen_end_question
from bambu_mcp.names import slug
from bambu_mcp.notify import Button, LogNotifier, Press, SendError, ServiceNotifyClient
from bambu_mcp.printer.ftps import StorageReadError, UploadError
from bambu_mcp.printer.link import LinkStatus, PrinterNotConnected, tray_setting
from bambu_mcp.printer.state import PrinterState, Tray
from bambu_mcp.passport import passport
from bambu_mcp.printgate import gate_hash
from bambu_mcp.proposal import SlotChoice, SlotUnusable, predict_cost
from bambu_mcp.service import (
    AUTH_FAILED_TEXT,
    CHANGE_TEXT,
    TARIFF_META_KEY,
    sliced_on_server,
    ControlRefused,
    JobBusy,
    OLD_AGENT_COMPILE_TEXT,
    OLD_AGENT_COPIES_TEXT,
    PlateRefRefused,
    PrepareResult,
    PrintRefused,
    Service,
    build_notifier,
    notify_dedupe,
    roles_on,
)
from bambu_mcp.slicer import FetchError, SliceOutcome, WakeError
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import SentRef
from roles_fixtures import part as role_part

FIXTURES = Path(__file__).parent / "fixtures" / "p2s"
T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
SECRETS = Secrets(access_code="12345678", serial="SERIALX", host="192.0.2.1")
JPEG = b"\xff\xd8fake-jpeg"


def report(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


class FakeLink:
    def __init__(self, on_report, on_status) -> None:
        self.on_report = on_report
        self.on_status = on_status
        self.started = False
        self.stopped = False
        self.trays: list[dict] = []
        self.full_reports = 0

    def start(self) -> None:
        self.started = True

    def set_tray(self, **fields) -> dict:
        self.trays.append(fields)
        return tray_setting(**fields)

    def request_full_report(self) -> None:
        self.full_reports += 1

    def stop(self) -> None:
        self.stopped = True


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.edits: list[tuple[str, str | None]] = []
        self.edit_buttons: list[list[list[Button]] | None] = []
        self.edit_ok = True
        self.press_queue: asyncio.Queue[Press] = asyncio.Queue()
        self.fail = False
        self.attempts = 0

    async def send(self, text, buttons=None, files=None, dedupe=None, expires_in=None, silent=False, once=True):
        self.attempts += 1
        if self.fail:
            raise SendError(503, "telegram_unreachable")
        self.sent.append(
            {
                "text": text,
                "buttons": buttons or [],
                "files": files or [],
                "dedupe": dedupe,
                "expires_in": expires_in,
                "once": once,
            }
        )
        return f"m{len(self.sent)}"

    async def edit(self, message_id, text=None, buttons=None):
        self.edits.append((message_id, text))
        self.edit_buttons.append(buttons)
        return self.edit_ok

    async def presses(self):
        while True:
            yield await self.press_queue.get()

    def button_ids(self, index: int) -> list[str]:
        return [b.id for row in self.sent[index]["buttons"] for b in row]


async def until(predicate, timeout: float = 2.0) -> None:
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


class Harness:
    def __init__(self, store: Store, clock: Clock, notifier: RecordingNotifier, tmp: Path) -> None:
        self.store, self.clock, self.notifier = store, clock, notifier
        self.links: list[FakeLink] = []
        self.settings = Settings(data_dir=tmp, ask_fit=True)  # most tests count the fit question
        self.service: Service | None = None
        self.task: asyncio.Task | None = None
        self.sleep = asyncio.sleep
        self.slicer = None
        self.waker = None
        self.link_class = FakeLink
        self.service_kwargs: dict = {}
        self.camera_image: bytes | None = JPEG  # what the fake camera returns
        self.camera_delay = 0.0

    def _factory(self, on_report, on_status) -> FakeLink:
        link = self.link_class(on_report, on_status)
        self.links.append(link)
        return link

    async def start(self) -> Service:
        async def camera() -> bytes | None:
            if self.camera_delay:
                await asyncio.sleep(self.camera_delay)
            return self.camera_image

        self.service = Service(
            SECRETS,
            self.settings,
            self.store,
            self.notifier,
            self._factory,
            camera,
            clock=self.clock,
            sleep=self.sleep,
            slicer=self.slicer,
            waker=self.waker,
            **self.service_kwargs,
        )
        count = len(self.links)
        self.task = asyncio.create_task(self.service.run())
        await until(lambda: len(self.links) > count and self.links[-1].started)
        return self.service

    async def feed(self, *names: str, minutes: float = 1, deliver: bool = True) -> None:
        for name in names:
            await self.feed_report(report(name), minutes=minutes, deliver=deliver)

    async def feed_report(self, payload: dict, minutes: float = 1, deliver: bool = True) -> None:
        self.clock.advance(minutes=minutes)
        # The real link calls back from paho's network thread.
        await asyncio.to_thread(self.links[-1].on_report, payload)
        await self.service.settle()
        if deliver:
            await until(lambda: self.store.outbox_count() == 0)

    async def stop(self) -> None:
        await self.service.stop()
        await self.task


@pytest.fixture
async def harness(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    clock = Clock(T0)
    # Tariff reminder already sent today, so it stays out of these tests.
    store.set_meta(TARIFF_META_KEY, T0.date().isoformat())
    h = Harness(store, clock, RecordingNotifier(), tmp_path)
    yield h
    if h.task is not None and not h.task.done():
        await h.stop()
    store.close()


def row_of(store: Store, name: str = "cube", task_id: str = "1795385329"):
    """The newest journal row of a print by name and task id. The P2S reports no start time, so the
    third part of the identity is the service's own stamp (``svc:...``), different for each print."""
    return next((r for r in store.history(None, 100) if r.identity[:2] == (name, task_id)), None)


def texts(notifier: RecordingNotifier) -> list[str]:
    return [m["text"] for m in notifier.sent]


async def drain(service: Service) -> None:
    """Send every outbox message that is due now."""
    while await service.send_next() == 0:
        pass


async def test_lifecycle_notifies_once_each(harness):
    spool = harness.store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    await harness.start()
    await harness.feed("pushall_idle", "version", "running_layer0", "gcode_line")
    await harness.feed("running_layer1", "running_layer2", "running_layer2", minutes=10)
    await harness.feed("running_mid", minutes=60)
    await harness.feed("finish", "finish", minutes=59)

    # the captures were taken apart: slot 4 got a spool between pushall_idle and running_layer0
    sent = [m for m in harness.notifier.sent if "вставили филамент" not in m["text"]]
    assert len(sent) == 5, texts(harness.notifier)
    started, first_layer, finished, fit, which_spool = sent

    assert started["text"].startswith("▶️ Печать началась\ncube, ")
    assert started["files"] == []
    assert first_layer["text"].startswith("🧱 Первый слой готов")
    assert first_layer["files"] == [("snapshot.jpg", JPEG)]
    assert finished["text"].startswith("✅ Печать завершена")
    assert "Длительность: 2 ч 30 мин" in finished["text"]  # layer0 -> finish: 1+30+60+59
    assert "\n⚡ свет " in finished["text"] and "\n💰 итого " in finished["text"]
    assert finished["files"] == [("snapshot.jpg", JPEG)]
    for message in (started, first_layer, finished):
        assert message["dedupe"] and message["dedupe"].startswith("cube|1795385329|")

    row = row_of(harness.store)
    assert row.source == "external"
    assert row.outcome == "finished"
    assert row.actual_min == pytest.approx(150)
    assert row.kwh == pytest.approx(150 / 60 * 0.2 + 0.05)
    assert row.cost_power_uah == pytest.approx(row.kwh * 4.32)
    assert row.started_at.tzinfo is not None and row.ended_at.tzinfo is not None

    def ids(message):
        return [b.id for line in message["buttons"] for b in line]

    assert ids(fit) == [
        f"fit:{row.id}:ok",
        f"fit:{row.id}:tight",
        f"fit:{row.id}:loose",
        f"fit:{row.id}:failed",
    ]
    assert fit["dedupe"] and which_spool["dedupe"] and fit["dedupe"] != which_spool["dedupe"]
    assert ids(which_spool) == [f"spool:{row.id}:none", f"spool:{row.id}:{spool}"]
    assert which_spool["buttons"][0][0].text == "🚫 Не списывать"
    assert harness.store.spools()[0].remaining_g == 1000.0  # nothing deducted in phase 1


async def test_restart_mid_print(harness):
    spool = harness.store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    harness.store.map_slot(0, 2, spool)  # running reports have tray_now 2: AMS 0, slot 2
    first = await harness.start()
    await harness.feed("running_layer0", "running_layer1", "running_layer2")
    await harness.stop()
    assert harness.links[0].stopped
    assert [m["text"].splitlines()[0] for m in harness.notifier.sent] == [
        "▶️ Печать началась",
        "🧱 Первый слой готов",
    ]

    second = await harness.start()
    assert second is not first
    await harness.feed("running_layer2", "finish")

    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert heads.count("▶️ Печать началась") == 1
    assert heads.count("🧱 Первый слой готов") == 1
    assert heads[2] == "✅ Печать завершена"
    # The slot's spool is known: only the fit question, no spool question.
    assert len(harness.notifier.sent) == 4
    assert harness.notifier.button_ids(3)[0].startswith("fit:")

    rows = harness.store.history(None, 10)
    assert len(rows) == 1
    assert rows[0].outcome == "finished" and rows[0].ended_at is not None
    assert rows[0].spool_id == spool
    assert rows[0].actual_min == pytest.approx(4)


async def test_auth_failed_message_once(harness):
    service = await harness.start()
    link = harness.links[-1]
    await asyncio.to_thread(link.on_status, LinkStatus.CONNECTING)
    await asyncio.to_thread(link.on_status, LinkStatus.AUTH_FAILED)
    await asyncio.to_thread(link.on_status, LinkStatus.AUTH_FAILED)
    await until(lambda: service.link_status is LinkStatus.AUTH_FAILED)
    await service.settle()
    await until(lambda: harness.store.outbox_count() == 0)
    await asyncio.sleep(0.05)
    assert texts(harness.notifier) == [AUTH_FAILED_TEXT]
    assert harness.notifier.sent[0]["dedupe"]
    assert AUTH_FAILED_TEXT == "Принтер отклонил код доступа: проверь, не сменился ли он"


async def test_fit_press_updates_journal_and_edits_message(harness):
    spool = harness.store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    row = row_of(harness.store)
    fit_mid = f"m{len(harness.notifier.sent) - 1}"
    spool_mid = f"m{len(harness.notifier.sent)}"
    queue = harness.notifier.press_queue

    harness.notifier.edits.clear()  # the print's control buttons came off at its end
    await queue.put(Press(1, fit_mid, f"fit:{row.id}:tight", T0))
    await until(lambda: len(harness.notifier.edits) == 1)
    assert harness.store.print_by_identity(row.identity).fit == "tight"
    assert harness.notifier.edits[0] == (fit_mid, "Посадка: 🔒 Туго")

    await queue.put(Press(2, spool_mid, f"spool:{row.id}:{spool}", T0))
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.store.print_by_identity(row.identity).spool_id == spool
    assert harness.notifier.edits[1] == (spool_mid, "Катушка: Elegoo PETG Black")

    # Malformed, unknown or foreign presses change nothing and edit nothing.
    for seq, button in enumerate(
        ("fit:x:ok", f"fit:{row.id}:great", "fit:999:ok", f"spool:{row.id}:999", "other:1:2"), 3
    ):
        await queue.put(Press(seq, "m1", button, T0))
    await queue.put(Press(9, spool_mid, f"spool:{row.id}:none", T0))
    await until(lambda: len(harness.notifier.edits) == 3)
    assert harness.notifier.edits[2] == (spool_mid, "Катушка: не списывать")
    final = harness.store.print_by_identity(row.identity)
    assert final.fit == "tight" and final.spool_id is None  # "не списывать" clears the spool


async def test_tariff_reminder_quarterly(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    clock = Clock(T0)
    notifier = RecordingNotifier()

    async def camera():
        return None

    service = Service(
        SECRETS, Settings(data_dir=tmp_path), store, notifier, FakeLink, camera, clock=clock
    )
    expected = "Проверь тариф на электроэнергию: сейчас 4.32 грн/кВт·ч с 01.06.2024"

    assert await service.check_tariff() is True
    await drain(service)
    assert texts(notifier) == [expected]
    assert notifier.sent[0]["dedupe"] == f"tariff-reminder|{T0.date().isoformat()}"
    assert await service.check_tariff() is False  # same day
    clock.advance(days=90)
    assert await service.check_tariff() is False
    clock.advance(days=1)
    assert await service.check_tariff() is True
    await drain(service)
    assert texts(notifier) == [expected, expected]
    assert store.get_meta(TARIFF_META_KEY) == (T0 + timedelta(days=91)).date().isoformat()

    # Current values: a newer two-zone tariff shows up in the next reminder.
    store.add_tariff(date(2026, 12, 1), 4.8, 2.4)
    clock.advance(days=91)
    assert await service.check_tariff() is True
    await drain(service)
    assert texts(notifier)[-1] == (
        "Проверь тариф на электроэнергию: сейчас день 4.80 / ночь 2.40 грн/кВт·ч с 01.12.2026"
    )
    store.close()


async def test_country_ua_keeps_reminder_other_disables(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    notifier = RecordingNotifier()

    async def camera():
        return None

    service = Service(
        SECRETS, Settings(data_dir=tmp_path), store, notifier, FakeLink, camera, clock=Clock(T0)
    )
    assert store.country() == "UA"
    store.set_country("PL")
    assert await service.check_tariff() is False
    assert store.get_meta(TARIFF_META_KEY) is None
    store.set_country("UA")
    assert await service.check_tariff() is True
    store.close()


async def test_tariff_reminder_is_queued_and_retried_by_the_outbox(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    notifier = RecordingNotifier()
    notifier.fail = True
    clock = Clock(T0)

    async def camera():
        return None

    service = Service(
        SECRETS, Settings(data_dir=tmp_path), store, notifier, FakeLink, camera, clock=clock
    )
    assert await service.check_tariff() is True
    assert store.get_meta(TARIFF_META_KEY) == T0.date().isoformat()
    assert await service.send_next() == 30
    assert store.outbox_count() == 1
    notifier.fail = False
    clock.advance(seconds=30)
    await drain(service)
    assert len(notifier.sent) == 1 and store.outbox_count() == 0
    store.close()


async def test_undelivered_event_logs_warning_without_text(harness, caplog):
    harness.notifier.fail = True
    await harness.start()
    with caplog.at_level(logging.WARNING, logger="bambu_mcp.service"):
        await harness.feed("running_layer0", deliver=False)
        await until(lambda: harness.notifier.attempts >= 1)
        await asyncio.sleep(0.01)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("started" in w and "not delivered" in w for w in warnings)
    assert harness.store.outbox_count() == 1  # kept for the next attempt
    assert not any("cube" in w for w in warnings)


async def test_missing_hms_file_warns_once(tmp_path, caplog):
    store = Store(tmp_path / "bambu.db")
    store.migrate()

    async def camera():
        return None

    with caplog.at_level(logging.WARNING, logger="bambu_mcp.service"):
        Service(SECRETS, Settings(data_dir=tmp_path), store, LogNotifier(), FakeLink, camera)
    assert sum("HMS" in r.getMessage() for r in caplog.records) == 1

    caplog.clear()
    (tmp_path / "hms_en_22E.json").write_text('{"hms": {}, "errors": {}}', encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="bambu_mcp.service"):
        Service(SECRETS, Settings(data_dir=tmp_path), store, LogNotifier(), FakeLink, camera)
    assert not caplog.records
    store.close()


TRAY_FIELDS = dict(
    ams=0, slot=2, tray_info_idx="GFA00", tray_type="PLA", color_rgba="FF8800FF",
    nozzle_temp_min=190, nozzle_temp_max=230,
)


async def test_set_tray_goes_through_the_running_link_only(harness):
    store = harness.store

    async def camera():
        return None

    idle = Service(SECRETS, harness.settings, store, LogNotifier(), FakeLink, camera)
    with pytest.raises(PrinterNotConnected):
        idle.set_tray(**TRAY_FIELDS)
    with pytest.raises(PrinterNotConnected):
        idle.request_full_report()

    service = await harness.start()
    assert service.set_tray(**TRAY_FIELDS) == tray_setting(**TRAY_FIELDS)
    service.request_full_report()
    link = harness.links[-1]
    assert link.trays == [TRAY_FIELDS] and link.full_reports == 1
    await harness.stop()
    with pytest.raises(PrinterNotConnected):
        service.set_tray(**TRAY_FIELDS)
    assert link.trays == [TRAY_FIELDS]


async def _status(harness, status: LinkStatus) -> None:
    await asyncio.to_thread(harness.links[-1].on_status, status)
    await harness.service.settle()


async def test_load_spool_waits_for_a_fresh_report_after_a_reconnect(harness):
    """A drop makes the state UNKNOWN; after CONNECTED, load_spool waits for the next report."""
    store = harness.store
    spool_id = store.add_spool(
        "Bambu", "PLA", "Orange", "#FF8800", None, 600, 1000,
        tray_info_idx="GFA00", nozzle_temp_min=190, nozzle_temp_max=230,
    )

    async def camera():
        return None

    service = await harness.start()
    mcp = mcp_server.build_mcp(service, store, harness.settings, camera)
    link = harness.links[-1]

    async def load() -> str | None:
        """None when sent, else the refusal text."""
        try:
            result = await mcp.call_tool("load_spool", {"spool_id": spool_id, "ams": 0, "slot": 1})
        except ToolError as exc:  # MCPServer.call_tool raises the tool's refusal
            return str(exc)
        assert not result.is_error
        return None

    assert not service.state_fresh
    await _status(harness, LinkStatus.CONNECTED)
    assert "first report" in await load()  # connected, no report yet
    await harness.feed("pushall_idle")  # FINISH, one AMS unit
    assert service.state.gcode_state == "FINISH" and service.state_fresh
    assert await load() is None
    assert len(link.trays) == 1 and link.full_reports == 1

    await _status(harness, LinkStatus.DISCONNECTED)
    assert service.state.gcode_state == "UNKNOWN" and not service.state_fresh
    assert service.state.trays  # only gcode_state is forgotten
    await _status(harness, LinkStatus.CONNECTING)
    await _status(harness, LinkStatus.CONNECTED)
    refused = await load()
    assert "first report" in refused and "nothing was sent" in refused
    await harness.feed_report({"info": {"command": "get_version", "sequence_id": "0"}})
    assert "first report" in await load()  # not a state report
    assert len(link.trays) == 1

    await harness.feed("pushall_idle")
    assert service.state_fresh and service.state.gcode_state == "FINISH"
    assert await load() is None
    assert len(link.trays) == 2


async def test_link_drop_forgets_sdcard(harness):
    """Pre-flight trusts sdcard only from a report since the last CONNECTED."""
    service = await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report({"print": {"gcode_state": "IDLE", "sdcard": True, "task_id": "42"}})
    assert service.state.sdcard is True and service.state.task_id == "42"
    for status in (LinkStatus.CONNECTING, LinkStatus.DISCONNECTED, LinkStatus.AUTH_FAILED):
        await _status(harness, LinkStatus.CONNECTED)
        await harness.feed_report({"print": {"gcode_state": "IDLE", "sdcard": True, "task_id": "42"}})
        await _status(harness, status)
        assert service.state.sdcard is None, status
        assert service.state.task_id == "42"  # kept: see the next test
    await _status(harness, LinkStatus.CONNECTED)
    assert service.state.sdcard is None  # CONNECTED alone says nothing about the stick
    await harness.feed_report({"print": {"gcode_state": "IDLE", "sdcard": False}})
    assert service.state.sdcard is False


async def test_reconnect_report_without_task_id_does_not_announce_a_start(harness):
    """The job identity survives a drop: a first report without task_id is not a new job."""
    await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed("running_mid")
    await until(lambda: harness.store.outbox_count() == 0)
    sent = len(harness.notifier.sent)
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report({"print": {"gcode_state": "RUNNING", "mc_percent": 62}})
    await until(lambda: harness.store.outbox_count() == 0)
    assert len(harness.notifier.sent) == sent


async def test_disconnect_does_not_announce_events(harness):
    """UNKNOWN on a drop is not a state change for the event detector (phase 1 logic)."""
    service = await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed("running_mid")
    sent = len(harness.notifier.sent)
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed("running_mid")
    await until(lambda: harness.store.outbox_count() == 0)
    assert len(harness.notifier.sent) == sent
    assert service.state.gcode_state == "RUNNING"


def test_notify_dedupe_fits_the_api_limit():
    assert notify_dedupe("cube|1|2|started") == "cube|1|2|started"
    long_key = "x" * 200 + "|started"
    short = notify_dedupe(long_key)
    assert len(short) <= 128
    assert short == notify_dedupe(long_key)
    assert short != notify_dedupe("y" * 200 + "|started")


async def test_build_notifier():
    with_url = Settings(notify_url="http://127.0.0.1:8790")
    tokened = Secrets(access_code="a", serial="s", host="h", notify_token="tok")
    assert isinstance(build_notifier(SECRETS, with_url), LogNotifier)
    assert isinstance(build_notifier(tokened, Settings()), LogNotifier)
    client = build_notifier(tokened, with_url)
    assert isinstance(client, ServiceNotifyClient)
    await client.aclose()


# -- outbox ----------------------------------------------------------------------


class Camera:
    def __init__(self, image: bytes | None = JPEG, error: Exception | None = None) -> None:
        self.calls = 0
        self.image, self.error = image, error

    async def __call__(self) -> bytes | None:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.image


def bare_service(tmp_path, notifier, clock, camera=None, settings=None) -> tuple[Service, Store]:
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    service = Service(
        SECRETS,
        settings or Settings(data_dir=tmp_path),
        store,
        notifier,
        FakeLink,
        camera or Camera(),
        clock=clock,
    )
    return service, store


async def test_outbox_backoff_is_capped_and_gives_up_after_a_day(tmp_path, caplog):
    notifier = RecordingNotifier()
    notifier.fail = True
    clock = Clock(T0)
    service, store = bare_service(tmp_path, notifier, clock)
    store.outbox_add("finished", "secret job text", "k1", now=clock().timestamp())
    store.outbox_add("fit", "next", "k2", now=clock().timestamp())

    delays = []
    with caplog.at_level(logging.WARNING, logger="bambu_mcp.service"):
        for _ in range(9):
            delay = await service.send_next()
            delays.append(delay)
            assert await service.send_next() == delay  # not due yet: no new attempt
            clock.advance(seconds=delay)
        assert delays == [30, 60, 120, 240, 480, 960, 1800, 1800, 1800]
        assert notifier.attempts == 9

        clock.now = T0 + timedelta(hours=24, seconds=1)
        assert await service.send_next() == 0  # gives up on k1, k2 is next
    head = store.outbox_head()
    assert head.dedupe == "k2"
    assert any("given up" in r.getMessage() and "finished" in r.getMessage() for r in caplog.records)
    assert "secret job text" not in caplog.text
    store.close()


async def test_outbox_sends_keep_buttons_with_once_false(tmp_path):
    clock = Clock(T0)
    notifier = RecordingNotifier()
    service, store = bare_service(tmp_path, notifier, clock)
    store.outbox_add("halfway", "t", "k1", now=clock().timestamp(), keep_buttons=True)
    store.outbox_add("started", "t", "k2", now=clock().timestamp())
    assert await service.send_next() == 0
    assert await service.send_next() == 0
    assert [m["once"] for m in notifier.sent] == [False, True]
    store.close()


async def test_outbox_429_waits_at_least_retry_after(tmp_path):
    clock = Clock(T0)

    class RateLimited(RecordingNotifier):
        async def send(self, *args, **kwargs):
            self.attempts += 1
            raise SendError(429, "rate_limited", retry_after=90)

    service, store = bare_service(tmp_path, RateLimited(), clock)
    store.outbox_add("started", "t", "k", now=clock().timestamp())
    assert await service.send_next() == 90
    store.close()


async def test_outbox_drops_non_retryable_and_continues_in_order(tmp_path, caplog):
    clock = Clock(T0)

    class Refusing(RecordingNotifier):
        async def send(self, text, buttons=None, files=None, dedupe=None, **kwargs):
            if dedupe == "bad":
                raise SendError(400, "bad_request", detail="text")
            return await super().send(text, buttons, files, dedupe)

    notifier = Refusing()
    service, store = bare_service(tmp_path, notifier, clock)
    for key in ("bad", "good1", "good2"):
        store.outbox_add("started", key, key, now=clock().timestamp())
    with caplog.at_level(logging.WARNING, logger="bambu_mcp.service"):
        await drain(service)
    assert [m["dedupe"] for m in notifier.sent] == ["good1", "good2"]
    assert store.outbox_count() == 0
    assert any("400" in r.getMessage() and "dropped" in r.getMessage() for r in caplog.records)
    store.close()


async def test_outbox_buttons_and_snapshot_taken_once_at_first_attempt(tmp_path):
    clock = Clock(T0)
    notifier = RecordingNotifier()
    notifier.fail = True
    camera = Camera()
    service, store = bare_service(tmp_path, notifier, clock, camera=camera)
    store.outbox_add(
        "finished",
        "t",
        "k",
        snapshot=True,
        now=clock().timestamp(),
        buttons=[[{"id": "fit:1:ok", "text": "OK"}]],
    )
    assert camera.calls == 0  # not at enqueue
    await service.send_next()
    clock.advance(seconds=30)
    notifier.fail = False
    await service.send_next()
    assert camera.calls == 1
    assert notifier.sent[0]["files"] == [("snapshot.jpg", JPEG)]
    assert notifier.button_ids(0) == ["fit:1:ok"]
    store.close()


async def test_outbox_failed_snapshot_sends_without_picture(tmp_path):
    notifier = RecordingNotifier()
    service, store = bare_service(
        tmp_path, notifier, Clock(T0), camera=Camera(error=RuntimeError("camera down"))
    )
    store.outbox_add("first_layer_done", "t", "k", snapshot=True, now=T0.timestamp())
    await drain(service)
    assert notifier.sent[0]["files"] == []
    store.close()


async def test_log_notifier_drains_the_outbox(tmp_path):
    service, store = bare_service(tmp_path, LogNotifier(), Clock(T0))
    store.outbox_add("started", "t", "k", now=T0.timestamp())
    await drain(service)
    assert store.outbox_count() == 0
    store.close()


class BlockingNotifier(RecordingNotifier):
    def __init__(self) -> None:
        super().__init__()
        self.release = asyncio.Event()

    async def send(self, *args, **kwargs):
        await self.release.wait()
        return await super().send(*args, **kwargs)


async def test_reports_are_processed_while_delivery_is_stuck_and_survive_restart(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    store.set_meta(TARIFF_META_KEY, T0.date().isoformat())
    clock = Clock(T0)
    stuck = BlockingNotifier()
    h = Harness(store, clock, stuck, tmp_path)
    await h.start()
    await h.feed("running_layer0", "running_layer2", "finish", deliver=False)
    # The journal kept up although nothing was delivered.
    row = row_of(store)
    assert row.outcome == "finished"
    assert store.outbox_count() == 4  # no spools, so no spool question
    await h.stop()  # a restart in the middle of delivery
    assert stuck.sent == []

    h.notifier = RecordingNotifier()
    await h.start()
    await until(lambda: store.outbox_count() == 0)
    heads = [m["text"].splitlines()[0] for m in h.notifier.sent]
    assert heads[:3] == ["▶️ Печать началась", "🧱 Первый слой готов", "✅ Печать завершена"]
    assert len(h.notifier.sent) == 4
    assert all(m["dedupe"] for m in h.notifier.sent)
    await h.stop()
    store.close()


# -- journal failures --------------------------------------------------------------


async def test_journal_failure_does_not_block_notifications(harness, monkeypatch, caplog):
    from bambu_mcp import journal as journal_module

    def broken(self, event, slot=None, first_seen=None):
        raise RuntimeError("journal broken")

    monkeypatch.setattr(journal_module.Journal, "on_event", broken)
    await harness.start()
    with caplog.at_level(logging.ERROR, logger="bambu_mcp.service"):
        await harness.feed("running_layer2")  # started + first layer in one report
    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert heads == ["▶️ Печать началась", "🧱 Первый слой готов"]
    assert "journal" in caplog.text


async def test_cost_failure_still_sends_finished_and_questions(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    store.set_meta(TARIFF_META_KEY, T0.date().isoformat())
    h = Harness(store, Clock(T0), RecordingNotifier(), tmp_path)
    h.settings = Settings(data_dir=tmp_path, power_w={"ABS": 250.0})  # no PLA, no PETG (tray)
    await h.start()
    await h.feed("running_layer0", "running_layer2", "finish")
    heads = [m["text"].splitlines()[0] for m in h.notifier.sent]
    assert "✅ Печать завершена" in heads
    finished = next(m for m in h.notifier.sent if m["text"].startswith("✅"))
    assert "Длительность" in finished["text"] and "итого" not in finished["text"]
    assert not any(m["text"].startswith("Как села деталь") for m in h.notifier.sent)  # ask_fit is off
    await h.stop()
    store.close()


# -- prints that end unseen ----------------------------------------------------------


IDLE_NO_JOB = {
    "print": {"command": "push_status", "gcode_state": "IDLE", "subtask_name": "", "task_id": "0"}
}


async def _start_print_then_restart(harness) -> None:
    await harness.start()
    await harness.feed("running_layer0", "running_layer2")
    await harness.stop()


async def test_finish_while_service_was_down_is_reported_once(harness):
    await _start_print_then_restart(harness)
    await harness.start()
    await harness.feed("finish", minutes=60)
    await harness.feed("finish")
    finished = [m for m in harness.notifier.sent if m["text"].startswith("✅ Печать завершена")]
    assert len(finished) == 1
    assert "Точное время окончания неизвестно" in finished[0]["text"]
    row = row_of(harness.store)
    assert row.identity[2].startswith("svc:")
    assert finished[0]["dedupe"] == notify_dedupe(f"cube|1795385329|{row.identity[2]}|finished")
    assert row.outcome == "finished" and row.ended_at is not None and row.actual_min is None
    assert harness.store.open_prints() == []


UNSEEN_QUESTION = "Печать «cube»: не видел, чем закончилась. Допечаталась или прервана?"


def unseen_questions(notifier: RecordingNotifier) -> list[int]:
    """Indexes of the sent «не видел, чем закончилась» questions."""
    return [i for i, m in enumerate(notifier.sent) if "не видел, чем закончилась" in m["text"]]


async def test_power_loss_while_service_was_down_closes_the_row_and_asks(harness):
    """IDLE after a restart: closed as interrupted (grams back), and the owner is asked how it ended."""
    await _start_print_then_restart(harness)
    await harness.start()
    await harness.feed_report(IDLE_NO_JOB)
    await harness.feed_report(IDLE_NO_JOB)
    (asked,) = unseen_questions(harness.notifier)
    assert harness.notifier.sent[asked]["text"] == UNSEEN_QUESTION
    row = row_of(harness.store)
    assert harness.notifier.button_ids(asked) == [f"end:{row.id}:finished", f"end:{row.id}:interrupted"]
    assert [b.text for b in harness.notifier.sent[asked]["buttons"][0]] == ["Допечаталась", "Прервана"]
    assert row.outcome == "failed" and row.actual_min is None
    assert not any("пока сервис не видел" in m["text"] for m in harness.notifier.sent)


async def test_new_job_after_downtime_closes_the_old_row(harness):
    await _start_print_then_restart(harness)
    other = report("running_layer2")
    other["print"].update(subtask_name="bracket", task_id="999")
    await harness.start()
    await harness.feed_report(other)
    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert heads[-3:] == [
        UNSEEN_QUESTION,
        "▶️ Печать началась",
        "🧱 Первый слой готов",
    ]
    assert row_of(harness.store).outcome == "failed"
    assert [r.identity[0] for r in harness.store.open_prints()] == ["bracket"]


def screen(fixture: str) -> dict:
    """A fixture report as a print from the printer screen: task id "0", no start time (the P2S)."""
    payload = report(fixture)
    payload["print"]["task_id"] = "0"
    return payload


def heads_of(notifier: RecordingNotifier) -> list[str]:
    return [m["text"].splitlines()[0] for m in notifier.sent]


async def test_restart_mid_print_keeps_the_print_identity(harness):
    """The service's start stamp comes back from the open row: no second start, no second row."""
    await harness.start()
    await harness.feed_report(screen("running_layer0"))
    await harness.feed_report(screen("running_layer2"))
    (row,) = harness.store.history(None, 10)
    stamp = row.identity[2]
    assert stamp.startswith("svc:")
    await harness.stop()
    service = await harness.start()
    await harness.feed_report(screen("running_mid"), minutes=5)
    assert service.state.gcode_start_time == stamp
    await harness.feed_report(screen("finish"))
    heads = heads_of(harness.notifier)
    assert heads.count("▶️ Печать началась") == 1 and heads.count("✅ Печать завершена") == 1
    (row,) = harness.store.history(None, 10)
    assert row.identity[2] == stamp and row.outcome == "finished" and row.actual_min is not None


def screen_at(fixture: str, percent: int, layer: int, remaining: int) -> dict:
    payload = screen(fixture)
    payload["print"].update(mc_percent=percent, layer_num=layer, mc_remaining_time=remaining)
    return payload


async def test_a_reprint_during_a_restart_is_another_print(harness):
    """The print from the screen ended while the service was down and the same file runs again: it
    is further back than the open row's print was, so it gets its own start and the row is asked about."""
    await harness.start()
    await harness.feed_report(screen("running_layer0"))
    await harness.feed_report(screen("running_mid"))
    (old,) = harness.store.history(None, 10)
    await harness.stop()
    service = await harness.start()
    await harness.feed_report(screen("running_layer2"), minutes=40)
    assert service.state.gcode_start_time.startswith("svc:")
    assert service.state.gcode_start_time != old.identity[2]
    rows = harness.store.history(None, 10)
    assert len(rows) == 2
    closed = next(r for r in rows if r.id == old.id)
    assert closed.ended_at is not None
    assert [r.identity[2] for r in harness.store.open_prints()] == [service.state.gcode_start_time]
    heads = heads_of(harness.notifier)
    assert heads.count("▶️ Печать началась") == 2 and UNSEEN_QUESTION in heads


async def test_a_reprint_that_got_further_during_a_restart_is_another_print(harness):
    """The reprint is past the old print's last seen percent, but by its percent and remaining minutes
    it started long after the old print should have ended."""
    await harness.start()
    await harness.feed_report(screen("running_layer0"))  # 0 %, 28 min left
    (old,) = harness.store.history(None, 10)
    await harness.stop()
    service = await harness.start()
    await harness.feed_report(screen("running_mid"), minutes=180)  # 61 %, 10 min left: started ~16 min ago
    assert service.state.gcode_start_time != old.identity[2]
    assert len(harness.store.history(None, 10)) == 2
    assert UNSEEN_QUESTION in heads_of(harness.notifier)


async def test_the_same_print_after_a_restart_keeps_its_row_whatever_its_progress(harness):
    await harness.start()
    await harness.feed_report(screen("running_layer0"))
    (old,) = harness.store.history(None, 10)
    await harness.stop()
    service = await harness.start()
    await harness.feed_report(screen("running_mid"), minutes=20)  # started ~4 min after the row: the same
    assert service.state.gcode_start_time == old.identity[2]
    assert len(harness.store.history(None, 10)) == 1
    assert UNSEEN_QUESTION not in heads_of(harness.notifier)


async def test_a_pause_after_a_restart_is_not_judged_by_its_remaining_time(harness):
    """Paused, the printer's percent and remaining minutes say nothing of when the print started."""
    await harness.start()
    await harness.feed_report(screen("running_layer0"))
    (old,) = harness.store.history(None, 10)
    await harness.stop()
    service = await harness.start()
    paused = screen_at("running_mid", 61, 50, 10)
    paused["print"]["gcode_state"] = "PAUSE"
    await harness.feed_report(paused, minutes=180)
    assert service.state.gcode_start_time == old.identity[2]
    assert len(harness.store.history(None, 10)) == 1


async def test_a_reprint_after_a_link_drop_is_another_print(harness):
    service = await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(screen("running_mid"))
    stamp = service.state.gcode_start_time
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(screen("running_layer2"), minutes=40)
    assert service.state.gcode_start_time != stamp
    assert len(harness.store.history(None, 10)) == 2


async def test_link_drop_mid_print_keeps_the_print_identity(harness):
    service = await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(screen("running_layer0"))
    await harness.feed_report(screen("running_layer2"))
    stamp = service.state.gcode_start_time
    assert stamp.startswith("svc:")
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(screen("running_mid"), minutes=5)
    assert service.state.gcode_start_time == stamp
    await harness.feed_report(screen("finish"))
    heads = heads_of(harness.notifier)
    assert heads.count("▶️ Печать началась") == 1 and heads.count("✅ Печать завершена") == 1
    (row,) = harness.store.history(None, 10)
    assert row.identity[2] == stamp and row.outcome == "finished"


async def test_print_open_before_the_start_stamp_keeps_its_identity_and_dedupe_keys(harness):
    """A print running when the stamp was deployed: its row and 30-day dedupe keys have an empty
    start, and it keeps them, so nothing is announced again and no second row opens."""
    store = harness.store
    store.open_print(("cube", "0", None), T0 - timedelta(hours=1), "external")
    for kind in ("started", "first_layer_done"):
        store.seen_add(f"cube|0||{kind}")
    service = await harness.start()
    await harness.feed_report(screen("running_layer2"))
    assert service.state.gcode_start_time is None
    await harness.feed_report(screen("finish"))
    heads = heads_of(harness.notifier)
    assert "▶️ Печать началась" not in heads and "🧱 Первый слой готов" not in heads
    finished = [m for m in harness.notifier.sent if m["text"].startswith("✅ Печать завершена")]
    assert len(finished) == 1 and finished[0]["dedupe"] == notify_dedupe("cube|0||finished")
    (row,) = store.history(None, 10)
    assert row.identity == ("cube", "0", "") and row.outcome == "finished"


async def test_print_finished_before_the_start_stamp_is_not_announced_again(harness):
    store = harness.store
    row_id = store.open_print(("cube", "0", None), T0 - timedelta(hours=2), "external")
    store.close_print(row_id, "finished", T0 - timedelta(hours=1), 60.0)
    for kind in ("started", "first_layer_done", "finished", "plate_cooled"):
        store.seen_add(f"cube|0||{kind}")
    await harness.start()
    await harness.feed_report(screen("finish"))
    await harness.feed_report(screen("finish"))
    assert harness.notifier.sent == []
    assert len(store.history(None, 10)) == 1


async def _start_print_then_drop_link(harness) -> None:
    """A print seen running, then an MQTT drop and a reconnect without a report yet."""
    await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed("running_layer0", "running_layer2")
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)


async def test_idle_after_a_link_drop_is_closed_as_after_a_restart(harness):
    """IDLE found after a drop: lost unseen (as after a restart), no live failure or its question."""
    await _start_print_then_drop_link(harness)
    await harness.feed_report(IDLE_NO_JOB, minutes=60)
    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert "❌ Печать прервана ошибкой" not in heads
    assert heads.count(UNSEEN_QUESTION) == 1
    assert not any(
        b.startswith("fail:") for i in range(len(harness.notifier.sent)) for b in harness.notifier.button_ids(i)
    )
    row = row_of(harness.store)
    assert row.outcome == "failed" and row.actual_min is None
    assert harness.store.open_prints() == []


async def test_finish_after_a_link_drop_has_no_duration(harness):
    """FINISH found after a drop: finished once, its end unknown, the drop not counted as print time."""
    await _start_print_then_drop_link(harness)
    await harness.feed("finish", minutes=60)
    await harness.feed("finish")
    finished = [m for m in harness.notifier.sent if m["text"].startswith("✅ Печать завершена")]
    assert len(finished) == 1
    assert "Точное время окончания неизвестно" in finished[0]["text"]
    row = row_of(harness.store)
    assert row.outcome == "finished" and row.actual_min is None
    assert harness.store.open_prints() == []


async def test_new_job_after_a_link_drop_closes_the_old_row(harness):
    """Another print found running after a drop: the old row is closed now, not when the new one ends."""
    await _start_print_then_drop_link(harness)
    other = report("running_layer2")
    other["print"].update(subtask_name="bracket", task_id="999")
    sent = len(harness.notifier.sent)
    await harness.feed_report(other, minutes=60)
    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent[sent:]]
    assert heads == [UNSEEN_QUESTION, "▶️ Печать началась"]
    old = row_of(harness.store)
    assert old.outcome == "failed" and old.actual_min is None
    assert [r.identity[0] for r in harness.store.open_prints()] == ["bracket"]


async def test_running_after_a_link_drop_keeps_the_print_open(harness):
    """The same print still running after a drop: nothing announced, its row stays open."""
    await _start_print_then_drop_link(harness)
    sent = len(harness.notifier.sent)
    await harness.feed("running_mid", minutes=10)
    assert len(harness.notifier.sent) == sent
    assert [r.identity[0] for r in harness.store.open_prints()] == ["cube"]


def _sliced_lamp_arm(store: Store) -> tuple[int, int, str]:
    """(spool id, job id, file name) of a sliced single-colour part of 12.5 g on a 1000 g spool."""
    spool = store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    job_id = store.add_job("Lamp Arm", "part", "{}", "a" * 64, T0)
    plates = [{"index": 1, "minutes": 150.0, "grams": {"PETG": 12.5}}]
    store.update_job(job_id, status="sliced", result_json=json.dumps({"plates": plates, "slot": {"spool_id": spool}}))
    return spool, job_id, f"lamp-arm-{job_id}-p1"


def _named(fixture: str, name: str) -> dict:
    payload = report(fixture)
    payload["print"]["subtask_name"] = name
    return payload


async def _sliced_print_lost_after_restart(harness) -> tuple[int, int]:
    """A sliced job's print seen running, the service restarted, the printer found IDLE.
    Returns (spool id, index of the question message)."""
    spool, _job_id, name = _sliced_lamp_arm(harness.store)
    await harness.start()
    await harness.feed_report(_named("running_layer0", name))
    await harness.feed_report(_named("running_layer2", name))
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5)  # booked at the start
    await harness.stop()
    await harness.start()
    await harness.feed_report(IDLE_NO_JOB, minutes=60)
    (asked,) = unseen_questions(harness.notifier)
    return spool, asked


async def test_unseen_end_finished_press_books_the_print_as_finished(harness):
    spool, asked = await _sliced_print_lost_after_restart(harness)
    (row,) = harness.store.history(None, 10)
    # No answer yet: interrupted, the grams given back to the spool (as before the question).
    assert row.outcome == "failed" and row.spool_id is None and row.deducted_g is None
    assert harness.store.spools()[0].remaining_g == pytest.approx(1000.0)
    mid = f"m{asked + 1}"
    sent = len(harness.notifier.sent)
    queue = harness.notifier.press_queue
    harness.notifier.edits.clear()

    await queue.put(Press(1, mid, f"end:{row.id}:finished", T0))
    await until(lambda: len(harness.notifier.edits) == 1)
    assert harness.notifier.edits[0][1].endswith("допечаталась")
    row = harness.store.print_by_id(row.id)
    assert (row.outcome, row.spool_id, row.grams) == ("finished", spool, pytest.approx(12.5))
    assert row.cost_filament_uah is not None and row.actual_min is None  # no duration: no power cost
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5)
    await until(lambda: harness.store.outbox_count() == 0)
    new = harness.notifier.sent[sent:]
    assert not any(b.id.startswith("spool:") for m in new for r in m["buttons"] for b in r)  # spool known

    # A second press, of either button, changes nothing.
    await queue.put(Press(2, mid, f"end:{row.id}:interrupted", T0))
    await queue.put(Press(3, mid, f"end:{row.id}:finished", T0))
    await queue.put(Press(4, "m1", f"fit:{row.id}:tight", T0))  # a marker: handled after both
    await until(lambda: harness.store.print_by_id(row.id).fit == "tight")
    assert len(harness.notifier.edits) == 2  # only the marker's
    assert harness.store.print_by_id(row.id).outcome == "finished"
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5)


async def test_unseen_end_interrupted_press_keeps_it_interrupted_and_asks_why(harness):
    spool, asked = await _sliced_print_lost_after_restart(harness)
    (row,) = harness.store.history(None, 10)
    mid = f"m{asked + 1}"
    sent = len(harness.notifier.sent)
    queue = harness.notifier.press_queue
    harness.notifier.edits.clear()

    await queue.put(Press(1, mid, f"end:{row.id}:interrupted", T0))
    await until(lambda: len(harness.notifier.edits) == 1)
    assert harness.notifier.edits[0][1].endswith("прервана")
    await until(lambda: harness.store.outbox_count() == 0)
    new = harness.notifier.sent[sent:]
    (why,) = [m for m in new if m["text"].startswith("Почему")]
    assert all(b.id.startswith(f"fail:{row.id}:") for r in why["buttons"] for b in r)
    assert not any(b.id.startswith("spool:") for m in new for r in m["buttons"] for b in r)
    after = harness.store.print_by_id(row.id)
    assert (after.outcome, after.spool_id, after.deducted_g) == ("failed", None, None)
    assert harness.store.spools()[0].remaining_g == pytest.approx(1000.0)

    await queue.put(Press(2, mid, f"end:{row.id}:finished", T0))
    await queue.put(Press(3, "m1", f"fail:{row.id}:spaghetti", T0))  # a marker: handled after it
    await until(lambda: harness.store.print_by_id(row.id).failure == "spaghetti")
    assert len(harness.notifier.edits) == 2  # only the marker's
    assert harness.store.print_by_id(row.id).outcome == "failed"
    assert harness.store.spools()[0].remaining_g == pytest.approx(1000.0)


async def test_unseen_end_finished_press_asks_the_spool_of_a_foreign_print(harness):
    """A print started elsewhere, its spool unknown: «Допечаталась» asks which spool, as a FINISH does."""
    spool = harness.store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    await _start_print_then_restart(harness)
    await harness.start()
    await harness.feed_report(IDLE_NO_JOB)
    (asked,) = unseen_questions(harness.notifier)
    row = row_of(harness.store)
    sent = len(harness.notifier.sent)
    await harness.notifier.press_queue.put(Press(1, f"m{asked + 1}", f"end:{row.id}:finished", T0))
    await until(lambda: harness.store.print_by_id(row.id).outcome == "finished")
    await until(lambda: harness.store.outbox_count() == 0 and len(harness.notifier.sent) > sent)
    ids = [b.id for m in harness.notifier.sent[sent:] for r in m["buttons"] for b in r]
    assert f"spool:{row.id}:{spool}" in ids


async def test_unseen_end_press_without_a_question_is_ignored(harness):
    """Only a print the service asked about takes the answer: a finished print, a made-up id."""
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    row = row_of(harness.store)
    queue = harness.notifier.press_queue
    harness.notifier.edits.clear()
    for seq, button in enumerate(
        (f"end:{row.id}:interrupted", "end:999:finished", f"end:{row.id}:maybe", "end:x:finished"), 1
    ):
        await queue.put(Press(seq, "m1", button, T0))
    await queue.put(Press(9, "m1", f"fit:{row.id}:ok", T0))  # a marker: handled after them
    await until(lambda: harness.store.print_by_id(row.id).fit == "ok")
    assert len(harness.notifier.edits) == 1
    assert harness.store.print_by_id(row.id).outcome == "finished"


@pytest.mark.parametrize("state", ["FINISH", "FAILED"])
async def test_finish_or_failed_after_a_restart_asks_nothing_new(harness, state):
    """The printer still names the job: its own end tells the outcome, no «Допечаталась?» question."""
    await _start_print_then_restart(harness)
    await harness.start()
    payload = report("finish")
    payload["print"]["gcode_state"] = state
    await harness.feed_report(payload, minutes=60)
    assert unseen_questions(harness.notifier) == []
    assert not any(b.startswith("end:") for i in range(len(harness.notifier.sent)) for b in harness.notifier.button_ids(i))
    row = row_of(harness.store)
    assert row.outcome == ("finished" if state == "FINISH" else "failed") and row.actual_min is None


# -- link drops over a print with booked grams: one row each, the right message, no double booking --


async def _sliced_print_then_drop_link(harness) -> tuple[int, str]:
    """A sliced job's print (12.5 g booked at its start) seen running, then an MQTT drop and a
    reconnect without a report yet. Returns (spool id, the print's file name)."""
    spool, _job_id, name = _sliced_lamp_arm(harness.store)
    await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(_named("running_layer0", name))
    await harness.feed_report(_named("running_layer2", name))
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5)
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)
    return spool, name


def _spool_buttons(notifier: RecordingNotifier, start: int = 0) -> list[str]:
    return [b.id for m in notifier.sent[start:] for r in m["buttons"] for b in r if b.id.startswith("spool:")]


async def test_sliced_print_idle_after_a_link_drop_gives_its_grams_back_once(harness):
    spool, name = await _sliced_print_then_drop_link(harness)
    sent = len(harness.notifier.sent)
    await harness.feed_report(IDLE_NO_JOB, minutes=60)
    await harness.feed_report(IDLE_NO_JOB)
    new = harness.notifier.sent[sent:]
    assert [m["text"] for m in new] == [unseen_end_question(name)]
    (row,) = harness.store.history(None, 10)
    assert (row.outcome, row.actual_min, row.spool_id, row.deducted_g) == ("failed", None, None, None)
    assert harness.store.spools()[0].remaining_g == pytest.approx(1000.0)

    await harness.notifier.press_queue.put(Press(1, f"m{sent + 1}", f"end:{row.id}:finished", T0))
    await until(lambda: harness.store.print_by_id(row.id).outcome == "finished")
    await until(lambda: harness.store.outbox_count() == 0)
    assert harness.store.print_by_id(row.id).spool_id == spool
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5)  # booked once again, not twice
    assert _spool_buttons(harness.notifier, sent) == []


async def test_sliced_print_finish_after_a_link_drop_keeps_its_one_booking(harness):
    spool, name = await _sliced_print_then_drop_link(harness)
    sent = len(harness.notifier.sent)
    await harness.feed_report(_named("finish", name), minutes=60)
    await harness.feed_report(_named("finish", name))
    heads = heads_of(harness.notifier)[sent:]
    assert heads.count("✅ Печать завершена") == 1
    assert unseen_questions(harness.notifier) == [] and _spool_buttons(harness.notifier) == []
    (row,) = harness.store.history(None, 10)
    assert (row.outcome, row.actual_min, row.spool_id) == ("finished", None, spool)
    assert row.grams == pytest.approx(12.5)
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5)
    assert harness.store.open_prints() == []


@pytest.mark.parametrize(
    "change",
    [{"task_id": "999"}, {"subtask_name": "bracket"}],
    ids=["same-file-other-task-id", "other-file-same-task-id"],
)
async def test_another_print_after_a_link_drop_closes_the_old_row_and_books_only_its_own(harness, change):
    spool, name = await _sliced_print_then_drop_link(harness)
    other = _named("running_layer2", name)
    other["print"].update(change)
    sent = len(harness.notifier.sent)
    await harness.feed_report(other, minutes=60)
    assert heads_of(harness.notifier)[sent:] == [unseen_end_question(name), "▶️ Печать началась"]
    old = row_of(harness.store, name)
    assert (old.outcome, old.actual_min, old.spool_id, old.deducted_g) == ("failed", None, None, None)
    (new,) = harness.store.open_prints()
    assert new.id != old.id and new.identity[:2] == (other["print"]["subtask_name"], other["print"]["task_id"])
    same_job = "subtask_name" not in change  # the job's file again: its grams booked at this start
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5 if same_job else 1000.0)

    done = _named("finish", name)
    done["print"].update(change)
    await harness.feed_report(done, minutes=30)
    await harness.feed_report(done)
    assert heads_of(harness.notifier)[sent:].count("✅ Печать завершена") == 1
    assert len(harness.store.history(None, 10)) == 2
    assert harness.store.print_by_id(old.id).outcome == "failed"
    assert harness.store.print_by_id(new.id).outcome == "finished"
    assert harness.store.spools()[0].remaining_g == pytest.approx(987.5 if same_job else 1000.0)
    # Only the print with no known spool is asked about, and only for its own row.
    asked = _spool_buttons(harness.notifier, sent)
    assert asked == ([] if same_job else [f"spool:{new.id}:none", f"spool:{new.id}:{spool}"])


# -- spools: the one in the slot at the start, a multi-colour question, a reprint from the screen --


async def test_spool_swapped_after_slicing_is_the_one_checked_and_booked(harness):
    """map_slot after the slice, no re-slice: the pre-flight shows the spool in the slot now, and
    the start books that spool, the sliced one keeps its grams."""
    service, job, _printer = await print_harness(harness)
    sliced_for = harness.spool
    now_in_slot = harness.store.add_spool("Elegoo", "petg", "чёрный", "#000000", PRESET, 800.0, 1000.0)
    harness.store.map_slot(0, 0, now_in_slot)
    result = await service.prepare_print(job.id)
    lines = result.text.split("\n")
    assert lines[1].startswith("слот 1 PETG чёрный")
    assert "🧵 пластик 11.20 грн (14 г × 800 грн/кг)" in lines
    assert any(w.startswith("Цвет в слоте 1 не тот, что при нарезке (белый)") for w in result.warnings)
    await until(lambda: harness.store.outbox_count() == 0)
    await press(harness, f"start:{result.confirm_id}:go")
    assert await pressed_to_the_end(harness, result.confirm_id) == "started"
    (row,) = harness.store.history(None, 10)
    assert (row.spool_id, row.deducted_spool_id) == (now_in_slot, now_in_slot)
    assert row.cost_filament_uah == pytest.approx(14 * 0.8)
    left = {s.id: s.remaining_g for s in harness.store.spools()}
    assert left == {sliced_for: pytest.approx(1000.0), now_in_slot: pytest.approx(986.0)}


async def test_multi_print_spool_question_books_only_the_filament_without_a_spool(harness):
    """Filament 1's spool was retired after the slice: the finish asks once, the answer books its
    7 g only, filament 3 keeps its 5 g. A second answer moves those 7 g, «Не списывать» gives them back."""
    store = harness.store
    white = store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)
    red = store.add_spool("Elegoo", "PLA", "Ruby", "#D32F2F", None, 800.0, 1000.0)
    job_id = store.add_job("Paw", "part", "{}", "a" * 64, T0)
    result = {
        "plates": [{"index": 1, "minutes": 30.0, "grams": {"1": 7.0, "3": 5.0}}],
        "slot": {"ams": 0, "slot": 2, "spool_id": white, "tray_type": "PLA", "color": "white"},
        "slots": {"1": {"ams": 0, "slot": 2, "spool_id": white, "tray_type": "PLA"},
                  "3": {"ams": 0, "slot": 3, "spool_id": red, "tray_type": "PLA"}},
        "declared": 4,
    }
    store.update_job(job_id, status="sliced", result_json=json.dumps(result))
    store.update_spool(white, active=False)
    black = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    name = f"paw-{job_id}-p1"
    await harness.start()
    for fixture in ("running_layer0", "running_layer2", "finish"):
        await harness.feed_report(_named(fixture, name))
    (row,) = store.history(None, 10)
    (asked,) = [i for i, m in enumerate(harness.notifier.sent) if m["text"].startswith("С какой катушки")]
    assert f"spool:{row.id}:{black}" in harness.notifier.button_ids(asked)
    assert f"spool:{row.id}:{white}" not in harness.notifier.button_ids(asked)  # retired

    def left() -> dict[int, float]:
        return {s.id: s.remaining_g for s in store.spools(active_only=False)}

    assert left() == {white: 1000.0, red: pytest.approx(995.0), black: 1000.0}
    queue = harness.notifier.press_queue
    await queue.put(Press(1, f"m{asked + 1}", f"spool:{row.id}:{black}", T0))
    await until(lambda: store.print_spools(row.id)[0].spool_id == black)
    assert left() == {white: 1000.0, red: pytest.approx(995.0), black: pytest.approx(993.0)}
    await queue.put(Press(2, f"m{asked + 1}", f"spool:{row.id}:{red}", T0))  # a second answer
    await queue.put(Press(3, "m1", f"fit:{row.id}:ok", T0))  # a marker: handled after it
    await until(lambda: store.print_by_id(row.id).fit == "ok")
    assert [(p.filament_index, p.spool_id) for p in store.print_spools(row.id)] == [(1, red), (3, red)]
    assert left() == {white: 1000.0, red: pytest.approx(988.0), black: 1000.0}
    edits = len(harness.notifier.edits)
    await queue.put(Press(4, f"m{asked + 1}", f"spool:{row.id}:none", T0))
    await until(lambda: len(harness.notifier.edits) > edits)
    assert harness.notifier.edits[-1] == (f"m{asked + 1}", "Катушка: не списывать")
    assert [(p.filament_index, p.spool_id) for p in store.print_spools(row.id)] == [(1, None), (3, red)]
    assert left() == {white: 1000.0, red: pytest.approx(995.0), black: 1000.0}
    after = store.print_by_id(row.id)
    assert after.grams == pytest.approx(12.0) and after.cost_filament_uah is None


async def test_print_of_a_sliced_job_books_its_spool_without_a_question(harness):
    store = harness.store
    spool = store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 1000.0)
    job_id = store.add_job("Lamp Arm", "part", "{}", "a" * 64, T0)
    plates = [{"index": 1, "minutes": 150.0, "grams": {"PETG": 12.5}}]
    result = {"plates": plates, "slot": {"spool_id": spool}}
    store.update_job(job_id, status="sliced", result_json=json.dumps(result))
    name = f"lamp-arm-{job_id}-p1"

    def renamed(fixture: str) -> dict:
        payload = report(fixture)
        payload["print"]["subtask_name"] = name
        return payload

    await harness.start()
    await harness.feed_report(renamed("running_layer0"))
    await harness.feed_report(renamed("running_layer2"))
    await harness.stop()
    await harness.start()  # a restart mid-print sees the start again
    await harness.feed_report(renamed("running_layer2"))
    await harness.feed_report(renamed("finish"), minutes=60)

    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert heads.count("▶️ Печать началась") == 1
    assert heads[-2] == "✅ Печать завершена"
    assert harness.notifier.button_ids(len(heads) - 1)[0].startswith("fit:")  # no spool question
    (row,) = store.history(None, 10)
    assert (row.source, row.job_id, row.plate, row.spool_id) == ("job", job_id, 1, spool)
    assert store.spools()[0].remaining_g == pytest.approx(987.5)


async def test_running_to_idle_is_reported_as_failed(harness):
    await harness.start()
    await harness.feed("running_layer0", "running_layer2")
    await harness.feed_report(IDLE_NO_JOB)
    failed = [m for m in harness.notifier.sent if m["text"].startswith("❌ Печать прервана ошибкой")]
    assert len(failed) == 1 and "cube" in failed[0]["text"]
    row = row_of(harness.store)
    assert row.outcome == "failed" and row.actual_min is not None
    # A failed print has no part to fit: no fit question (the spool question may still come).
    assert not any(b.startswith("fit:") for i in range(len(harness.notifier.sent)) for b in harness.notifier.button_ids(i))


async def test_cooled_plate_is_announced_once_after_a_finish(harness):
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    count = len(harness.notifier.sent)
    for bed in (62.0, 48.0, 34.0, 31.0):
        await harness.feed_report({"print": {"bed_temper": bed}})
    (cooled,) = harness.notifier.sent[count:]
    assert cooled["text"].startswith("🧊 Стол остыл, можно снимать") and "34 °C" in cooled["text"]


async def test_normal_finish_then_restart_sends_nothing_more(harness):
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    count = len(harness.notifier.sent)
    await harness.stop()
    await harness.start()
    await harness.feed("finish", "finish")
    assert len(harness.notifier.sent) == count


# -- presses, time zone, escaping ----------------------------------------------------


async def test_press_consumer_is_restarted_after_a_crash(harness, caplog):
    class FlakyPresses(RecordingNotifier):
        def __init__(self) -> None:
            super().__init__()
            self.runs = 0

        async def presses(self):
            self.runs += 1
            if self.runs == 1:
                raise TypeError("'NoneType' object is not iterable")
            async for press in super().presses():
                yield press

    harness.notifier = FlakyPresses()

    async def no_wait(_s: float) -> None:
        await asyncio.sleep(0)

    harness.sleep = no_wait
    with caplog.at_level(logging.ERROR, logger="bambu_mcp.service"):
        await harness.start()
        await harness.feed("running_layer0", "running_layer2", "finish")
        row = row_of(harness.store)
        await harness.notifier.press_queue.put(Press(1, "m4", f"fit:{row.id}:ok", T0))
        await until(lambda: harness.notifier.edits)
    assert harness.notifier.runs >= 2
    assert "press" in caplog.text


async def test_times_follow_the_configured_timezone(harness):
    harness.settings = Settings(data_dir=harness.settings.data_dir, timezone="UTC")
    await harness.start()
    await harness.feed("running_layer0")
    assert harness.notifier.sent[0]["text"].splitlines()[1].endswith(", 10:01")


async def test_job_name_is_escaped_in_questions(harness):
    harness.settings = Settings(data_dir=harness.settings.data_dir, ask_fit=True)
    await harness.start()
    for name in ("running_layer0", "running_layer2", "finish"):
        payload = report(name)
        payload["print"]["subtask_name"] = "cube_v2"
        await harness.feed_report(payload)
    fit = next(m for m in harness.notifier.sent if m["text"].startswith("Как села"))
    assert fit["text"] == r"Как села деталь «cube\_v2»?"


# -- jobs: proposal, slicing, presses ----------------------------------------------------

MANIFESTS = Path(__file__).parent / "fixtures" / "manifest"
THREE_MF = b"PK\x03\x04fake-3mf-body" + bytes(range(256))
PNG = b"\x89PNG\r\n\x1a\nplate-1"
PRESET = "Generic PETG @BBL P2S"
TRAYS = (
    Tray(0, 0, "PETG", "FFFFFFFF", None),
    Tray(0, 1, "PETG", "057748FF", None),
    Tray(0, 2, "PETG", "161616FF", None),
    Tray(0, 3, None, None, None),
)
PLATES = ({"index": 1, "minutes": 100.0, "grams": {"PETG": 14.0}},)
OVERRIDES = {"wall_loops": 4, "sparse_infill_density": 25, "sparse_infill_pattern": "gyroid", "enable_support": False}
FALLBACK_GOAL = ("balanced", None, "fallback", None)


def ok(file: str = "lamp-arm-1-p1.gcode.3mf", plates=PLATES) -> SliceOutcome:
    return SliceOutcome("ok", file=file, plates=plates, slicer_version="02.08.02.61")


class FakeSlicer:
    def __init__(
        self, *outcomes: SliceOutcome, png: bytes | None = PNG, gate: asyncio.Event | None = None,
        bases: frozenset[str] | None = None,
    ):
        self.outcomes = list(outcomes) or [ok()]
        self.png, self.gate = png, gate
        self.requests: list = []
        self.files: list[bytes] = []
        self.png_requests: list[tuple[str, int]] = []
        self.answer_bases, self.cached = bases, None
        self.bases_calls = 0
        self.forgotten = 0

    def known_bases(self):
        return self.cached

    def forget_bases(self) -> None:
        self.forgotten += 1
        self.cached = None

    async def bases(self):
        self.bases_calls += 1
        self.cached = self.answer_bases
        return self.answer_bases

    async def health(self) -> bool:
        return True

    async def slice(self, job, file_bytes):
        self.requests.append(job)
        self.files.append(file_bytes)
        if self.gate is not None:
            await self.gate.wait()
        return self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]

    async def fetch_png(self, name, plate):
        self.png_requests.append((name, plate))
        return self.png


class FakeWaker:
    def __init__(self, result: bool | WakeError = True) -> None:
        self.result = result
        self.budgets: list[float] = []

    async def wake_and_wait(self, budget_s: float = 120) -> bool:
        self.budgets.append(budget_s)
        if isinstance(self.result, WakeError):
            raise self.result
        return self.result


class Sleeps:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def manifest_for(body: bytes = THREE_MF, kind: str = "part", **changes) -> bytes:
    data = json.loads((MANIFESTS / f"{kind}.print.json").read_text(encoding="utf-8"))
    data["file_sha256"] = hashlib.sha256(body).hexdigest()
    data.update(changes)
    return json.dumps(data).encode("utf-8")


def add_job(store: Store, settings: Settings, **changes):
    return jobs_module.create_job_from_bytes(store, settings, manifest_for(**changes), THREE_MF)


def add_spool(store: Store, *, material="petg", preset: str | None = PRESET, slot=(0, 0)) -> int:
    spool = store.add_spool("Elegoo", material, "белый", "#FFFFFF", preset, 550.0, 1000.0)
    store.map_slot(*slot, spool)
    return spool


def job_settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, power_w={"PLA": 200.0, "PETG": 230.0})


def job_service(tmp_path, slicer=None, waker=None, *, configured=True, sleep=None):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    notifier = RecordingNotifier()
    service = Service(
        SECRETS,
        job_settings(tmp_path),
        store,
        notifier,
        FakeLink,
        Camera(),
        clock=Clock(T0),
        sleep=sleep or Sleeps(),
        slicer=(slicer or FakeSlicer()) if configured else None,
        waker=(waker or FakeWaker()) if configured else None,
    )
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    return service, store, notifier


async def test_propose_sends_the_summary_with_slice_and_change_buttons(tmp_path):
    service, store, notifier = job_service(tmp_path)
    spool = add_spool(store)
    store.update_spool(spool, last_dried_on=T0.date().isoformat())  # no drying line in the proposal
    job = add_job(store, service._settings)
    await service.propose(job.id)
    await drain(service)
    choice = SlotChoice(0, 0, spool, None, tray_type="PETG", color_name="белый", remaining_g=1000.0)
    spool_row = next(s for s in store.spools() if s.id == spool)
    cost = predict_cost(14.2, None, spool_row, "PETG", store.tariff_on(T0.date()), None, service._settings, T0,
                        currency="UAH")
    assert notifier.sent[0]["text"] == render_proposal(
        job, OVERRIDES, choice, "Textured PEI Plate", None, cost, goal=FALLBACK_GOAL
    ) + f"\nРучной пресет {PRESET}, без калибровки из базы"
    goals = [f"job:{job.id}:goal:{key}" for key in GOALS]
    assert notifier.button_ids(0) == [
        f"job:{job.id}:slice", f"job:{job.id}:change", f"job:{job.id}:slot:1", *goals, f"job:{job.id}:eval"
    ]
    # Only slot 1 has a spool with a preset: slots 2 and 3 are loaded but not mapped.
    assert notifier.sent[0]["buttons"][1] == [Button(f"job:{job.id}:slot:1", "✅ 1️⃣ petg белый")]
    assert store.job(job.id).status == "new"
    store.close()


async def test_proposal_summary_and_confirmation_show_breakdown(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    store.add_amortization(date(2026, 1, 1), 30000.0, 5000.0, 2.0)  # 8.00 an hour
    job = add_job(store, service._settings)

    proposal = (await service.propose(job.id)).split("\n")
    # The manifest's 14.2 g at the slot spool's 550 a kg, and no time before the first slice.
    assert proposal[1:4] == ["🧵 пластик 7.81 грн (14 г × 550 грн/кг)", "⏱ время неизвестно до нарезки", "💰 итого 7.81 грн"]

    await service.slice_job(job.id)
    await drain(service)
    summary = notifier.sent[-1]["text"].split("\n")
    # 100 min at 230 W + 0.05 kWh heat-up = 0.43 kWh at 4.32, 100 min at 8.00 an hour.
    assert summary[1:] == [
        "🧵 пластик 7.70 грн (14 г × 550 грн/кг)",
        "⚡ свет 1.87 грн (0.43 кВт·ч × 4.32)",
        "🛠 амортизация 13.33 грн (100 мин × 8.00 грн/ч)",
        "💰 итого 22.91 грн",
    ]
    assert json.loads(store.job(job.id).result_json)["costs"][0]["amort"] == pytest.approx(100 / 60 * 8)

    # A proposal after a slice takes the minutes of the last one.
    again = (await service.propose(job.id)).split("\n")
    assert again[1:5] == [
        "🧵 пластик 7.81 грн (14 г × 550 грн/кг)",
        "⚡ свет 1.87 грн (0.43 кВт·ч × 4.32)",
        "🛠 амортизация 13.33 грн (100 мин × 8.00 грн/ч)",
        "💰 итого 23.02 грн",
    ]
    store.close()


async def test_costs_use_the_current_currency_symbol(tmp_path):
    service, store, notifier = job_service(tmp_path)
    store.set_currency("EUR", "<€>")
    store.add_tariff(date(2026, 1, 1), 0.25, None)
    store.add_spool("Elegoo", "petg", "белый", "#FFFFFF", PRESET, 25.0, 1000.0)
    store.map_slot(0, 0, store.spools()[-1].id)
    job = add_job(store, service._settings)
    text = await service.propose(job.id)
    assert "&lt;€&gt; (14 г × 25 &lt;€&gt;/кг)" in text and "<€>" not in text
    store.close()


async def test_proposal_says_when_a_price_is_in_another_currency(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)  # priced in UAH
    store.set_currency("EUR", "€")
    store.add_tariff(date(2026, 1, 1), 0.25, None)
    job = add_job(store, service._settings)
    text = await service.propose(job.id)
    assert "Стоимость не посчитана: катушка 1 в UAH" in text
    store.close()


async def test_propose_warns_when_the_spool_has_no_filament_preset(tmp_path):
    service, store, notifier = job_service(tmp_path)
    store.update_spool(add_spool(store, preset=None), last_dried_on=T0.date().isoformat())  # no drying line
    job = add_job(store, service._settings)
    await service.propose(job.id)
    await drain(service)
    assert "пресет" in notifier.sent[0]["text"].splitlines()[-1]
    store.close()


async def test_slice_job_happy_path_stores_result_and_enqueues_summary(tmp_path):
    slicer, waker = FakeSlicer(), FakeWaker()
    service, store, notifier = job_service(tmp_path, slicer, waker)
    spool_id = add_spool(store)
    job = add_job(store, service._settings)

    done = await service.slice_job(job.id)

    assert waker.budgets == [120]
    req = slicer.requests[0]
    assert (req.job_id, req.name, req.kit, req.plates) == (job.id, "lamp-arm", False, (1,))
    assert (req.nozzle, req.process_set, req.filament, req.plate_type) == (
        "0.4", "standard", PRESET, "Textured PEI Plate"
    )
    assert dict(req.overrides) == OVERRIDES
    assert slicer.files == [THREE_MF]
    assert slicer.png_requests == [("lamp-arm-1-p1.gcode.3mf", 1)]

    assert done.status == "sliced" and done.error is None
    assert done.sliced_file == "lamp-arm-1-p1.gcode.3mf"
    assert json.loads(done.settings_json) == OVERRIDES
    result = json.loads(done.result_json)
    spool = next(s for s in store.spools() if s.id == spool_id)
    # Canonical material: the spool says "petg", the power table has "PETG".
    cost = predict_cost(14.0, 100.0, spool, "PETG", store.tariff_on(T0.date()), None, service._settings, T0,
                        currency="UAH")
    assert result["plates"] == list(PLATES)
    assert result["costs"] == [{
        "index": 1, "filament_uah": cost.plastic.amount, "power_uah": cost.power.amount, "amort": None,
        "kwh": cost.kwh, "total_uah": cost.total.amount, "currency": "UAH",
    }]
    assert result["slot"]["spool_id"] == spool_id and (result["slot"]["ams"], result["slot"]["slot"]) == (0, 0)
    assert result["slot"]["color"] == "белый"
    assert (result["plate_type"], result["nozzle"], result["process_set"], result["filament"]) == (
        "Textured PEI Plate", "0.4", "standard", PRESET
    )
    assert result["material"] == "PETG" and result["slicer_version"] == "02.08.02.61"

    await drain(service)
    choice = SlotChoice(0, 0, spool_id, None, tray_type="PETG", color_name="белый", remaining_g=1000.0)
    expected = render_sliced(
        done, list(PLATES), [cost], settings=OVERRIDES, slot_choice=choice, plate_type="Textured PEI Plate"
    )
    assert notifier.sent[0]["text"] == expected
    assert notifier.sent[0]["files"] == [("plate-1.png", PNG)]
    assert store.outbox_count() == 0
    assert not any((tmp_path / "outbox-files").glob("*"))  # the picture goes once it is sent
    store.close()


async def test_slice_job_records_the_sliced_file_sha256(tmp_path):
    """The agent's sha256 goes into result_json: pre-flight compares the fetched file with it."""
    sha = "ab" * 32
    service, store, _ = job_service(tmp_path, FakeSlicer(replace(ok(), sha256=sha)))
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert json.loads(job.result_json)["file_sha256"] == sha
    store.close()


async def test_slice_job_from_an_older_agent_records_no_sha256(tmp_path):
    service, store, _ = job_service(tmp_path, FakeSlicer(ok()))
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert json.loads(job.result_json)["file_sha256"] is None  # the print asks for a re-slice
    store.close()


async def test_sliced_summary_picture_survives_a_failed_attempt(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    notifier.fail = True
    await service.send_next()
    service._clock.advance(seconds=60)
    notifier.fail = False
    await drain(service)
    assert notifier.sent[0]["files"] == [("plate-1.png", PNG)]
    store.close()


async def test_missing_png_sends_the_text_alone(tmp_path):
    service, store, notifier = job_service(tmp_path, FakeSlicer(png=None))
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert notifier.sent[0]["files"] == []
    assert notifier.sent[0]["text"].startswith("🖨 lamp-arm, пластина 1:")
    store.close()


async def test_kit_sends_every_plate(tmp_path):
    raw = json.loads((MANIFESTS / "kit.print.json").read_text(encoding="utf-8"))
    indexes = tuple(p["index"] for p in raw["plates"])
    plates = tuple({"index": i, "minutes": 30.0 * i, "grams": {"PETG": 2.5 * i}} for i in indexes)
    slicer = FakeSlicer(ok(f"{raw['name']}-1-kit.gcode.3mf", plates))
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, kind="kit")
    done = await service.slice_job(job.id)
    req = slicer.requests[0]
    assert req.kit is True and req.plates == indexes
    assert done.status == "sliced"
    assert [c["index"] for c in json.loads(done.result_json)["costs"]] == list(indexes)
    store.close()


async def test_name_sent_to_the_agent_is_the_slug(tmp_path):
    slicer = FakeSlicer(ok("lamp-arm-v2-1-p1.gcode.3mf"))
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, name="Lamp Arm v2")
    await service.slice_job(job.id)
    assert slicer.requests[0].name == "lamp-arm-v2"
    store.close()


async def test_pc_not_woken_marks_failed_and_tells_owner(tmp_path):
    slicer = FakeSlicer()
    service, store, notifier = job_service(tmp_path, slicer, FakeWaker(False))
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed"
    assert done.error == "the PC did not wake within 2 minutes"
    assert slicer.requests == []
    await drain(service)
    assert len(notifier.sent) == 1
    assert "ПК не проснулся" in notifier.sent[0]["text"] and "lamp-arm" in notifier.sent[0]["text"]
    store.close()


async def test_slice_agent_busy_retries_once_after_30s(tmp_path):
    sleeps = Sleeps()
    slicer = FakeSlicer(SliceOutcome("busy"), ok())
    service, store, _ = job_service(tmp_path, slicer, sleep=sleeps)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert sleeps.calls == [30.0]
    assert len(slicer.requests) == 2
    assert done.status == "sliced"
    store.close()


async def test_a_held_sliced_file_says_so_not_another_slice(tmp_path):
    sleeps = Sleeps()
    slicer = FakeSlicer(SliceOutcome("busy", detail="sliced_file"))
    service, store, notifier = job_service(tmp_path, slicer, sleep=sleeps)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert sleeps.calls == [30.0] and len(slicer.requests) == 2
    assert done.status == "slice_failed" and "earlier sliced file" in done.error
    await drain(service)
    assert "прошлый нарезанный файл" in notifier.sent[0]["text"]
    assert "другой нарезкой" not in notifier.sent[0]["text"]
    store.close()


async def test_slice_agent_busy_twice_fails(tmp_path):
    sleeps = Sleeps()
    slicer = FakeSlicer(SliceOutcome("busy"))
    service, store, notifier = job_service(tmp_path, slicer, sleep=sleeps)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert sleeps.calls == [30.0] and len(slicer.requests) == 2
    assert done.status == "slice_failed" and done.error == "slice-agent is busy with another slice"
    await drain(service)
    assert "занят" in notifier.sent[0]["text"]
    store.close()


async def test_slice_failure_detail_in_message(tmp_path):
    detail = "plate 2 is not in the sliced file (bad_plate)"
    slicer = FakeSlicer(SliceOutcome("failed", detail=detail))
    service, store, notifier = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed" and done.error == detail
    assert done.sliced_file is None and done.result_json is None
    await drain(service)
    text = notifier.sent[0]["text"]
    assert text.startswith("❌ Нарезка «lamp-arm» не удалась")
    assert r"plate 2 is not in the sliced file (bad\_plate)" in text
    store.close()


async def test_unreachable_slice_agent_fails_without_retry(tmp_path):
    slicer = FakeSlicer(SliceOutcome("unreachable", detail="ConnectError"))
    sleeps = Sleeps()
    service, store, notifier = job_service(tmp_path, slicer, sleep=sleeps)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed" and len(slicer.requests) == 1 and sleeps.calls == []
    await drain(service)
    assert "не ответил" in notifier.sent[0]["text"]
    store.close()


async def test_damaged_stored_file_is_never_sliced(tmp_path):
    slicer, waker = FakeSlicer(), FakeWaker()
    service, store, notifier = job_service(tmp_path, slicer, waker)
    add_spool(store)
    job = add_job(store, service._settings)
    stored = jobs_module.job_dir(service._settings, job.id) / "lamp-arm.3mf"
    stored.write_bytes(THREE_MF[:-1])
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed" and done.error == "stored file is damaged, upload again"
    assert waker.budgets == [] and slicer.requests == []
    await drain(service)
    assert "загрузи" in notifier.sent[0]["text"]
    store.close()


async def test_no_filament_preset_fails_before_waking(tmp_path):
    waker = FakeWaker()
    service, store, notifier = job_service(tmp_path, waker=waker)
    spool = add_spool(store, preset=None)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed"
    assert done.error == f"spool {spool} in slot 1 has no filament preset"
    assert waker.budgets == []
    await drain(service)
    text = notifier.sent[0]["text"]
    assert text.endswith(f"у катушки {spool} (Elegoo petg белый) в слоте 1 не указан пресет филамента")
    store.close()


async def test_no_spool_mapped_to_the_slot_names_the_slot(tmp_path):
    service, store, notifier = job_service(tmp_path)
    job = add_job(store, service._settings)  # no spool mapped: slot 1 (first PETG tray) is chosen
    await service.propose(job.id)
    done = await service.slice_job(job.id)
    assert done.error == "slot 1 has no spool mapped, so there is no filament preset"
    await drain(service)
    assert notifier.sent[0]["text"].splitlines()[-1] == (
        "⚠️ Слот 1 не привязан к катушке, нет пресета филамента: нарезка не начнётся"
    )
    assert notifier.sent[1]["text"].endswith("слот 1 не привязан к катушке, нет пресета филамента")
    store.close()


async def test_slicer_not_configured_fails(tmp_path):
    service, store, _ = job_service(tmp_path, configured=False)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed" and done.error == "slice-agent is not configured"
    store.close()


async def test_slice_job_refusals_leave_the_job_alone(tmp_path):
    service, store, _ = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    with pytest.raises(KeyError):
        await service.slice_job(999)
    with pytest.raises(ValueError, match="wall_loops"):
        await service.slice_job(job.id, {"wall_loops": 99})
    assert store.job(job.id).status == "new"
    store.update_job(job.id, status="slicing")
    with pytest.raises(JobBusy):
        await service.slice_job(job.id)
    assert store.outbox_count() == 0
    store.close()


async def test_explicit_settings_win_and_are_stored(tmp_path):
    slicer = FakeSlicer()
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id, {"wall_loops": 6, "curr_bed_type": "Cool Plate"})
    req = slicer.requests[0]
    assert req.overrides["wall_loops"] == 6 and req.plate_type == "Cool Plate"
    assert json.loads(done.settings_json)["wall_loops"] == 6
    assert json.loads(done.result_json)["plate_type"] == "Cool Plate"
    store.close()


async def test_default_plate_from_the_store(tmp_path):
    slicer = FakeSlicer()
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    store.set_default_plate(store.add_plate("smooth", "Smooth PEI Plate"))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    assert slicer.requests[0].plate_type == "Smooth PEI Plate"
    store.close()


async def test_slice_press_starts_job_once(harness):
    gate = asyncio.Event()
    harness.slicer, harness.waker = FakeSlicer(gate=gate), FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    add_spool(harness.store)
    job = add_job(harness.store, harness.settings)
    queue = harness.notifier.press_queue

    await queue.put(Press(1, "m7", f"job:{job.id}:slice", T0))
    await until(lambda: len(harness.notifier.edits) == 1 and harness.slicer.requests)
    assert harness.notifier.edits[0] == ("m7", "✂️ Режу «lamp-arm», пришлю результат")
    assert harness.store.job(job.id).status == "slicing"

    await queue.put(Press(2, "m7", f"job:{job.id}:slice", T0))
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.notifier.edits[1] == ("m7", "Уже режу «lamp-arm»")
    assert len(harness.slicer.requests) == 1

    gate.set()
    await until(lambda: harness.store.job(job.id).status == "sliced")
    await until(lambda: harness.store.outbox_count() == 0)
    assert harness.notifier.sent[-1]["text"].startswith("🖨 lamp-arm, пластина 1:")
    assert len(harness.slicer.requests) == 1


async def test_change_press_edits_the_message(harness):
    await harness.start()
    job = add_job(harness.store, harness.settings)
    queue = harness.notifier.press_queue
    for seq, button in enumerate(("job:999:change", "job:x:slice", f"job:{job.id}:print", "job:999:slice"), 1):
        await queue.put(Press(seq, "m1", button, T0))
    await queue.put(Press(9, "m3", f"job:{job.id}:change", T0))
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m3", CHANGE_TEXT)]
    assert CHANGE_TEXT == "Скажи ассистенту, что поменять: слот, стенки, заполнение, поддержки, пластину"
    assert harness.store.job(job.id).status == "new"


async def test_stuck_slicing_job_failed_at_startup(harness):
    job = add_job(harness.store, harness.settings)
    other = add_job(harness.store, harness.settings)
    harness.store.update_job(job.id, status="slicing")
    await harness.start()
    await until(lambda: harness.store.outbox_count() == 0 and harness.notifier.sent)
    stuck = harness.store.job(job.id)
    assert stuck.status == "slice_failed" and stuck.error == "interrupted by a service restart"
    assert harness.store.job(other.id).status == "new"
    assert len(harness.notifier.sent) == 1
    assert "прервано перезапуском" in harness.notifier.sent[0]["text"]


async def test_stop_while_slicing_marks_the_job_failed(harness):
    harness.slicer, harness.waker = FakeSlicer(gate=asyncio.Event()), FakeWaker()
    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    add_spool(harness.store)
    job = add_job(harness.store, harness.settings)
    await harness.notifier.press_queue.put(Press(1, "m7", f"job:{job.id}:slice", T0))
    await until(lambda: harness.slicer.requests)
    await harness.stop()
    stopped = harness.store.job(job.id)
    assert stopped.status == "slice_failed" and stopped.error == "interrupted by a service stop"


async def test_build_slicer(tmp_path, caplog):
    from bambu_mcp.service import build_slicer
    from bambu_mcp.slicer import GatewayWaker, SliceClient

    async with httpx.AsyncClient() as http:
        with caplog.at_level(logging.WARNING, logger="bambu_mcp.service"):
            assert build_slicer(SECRETS, Settings(data_dir=tmp_path), http) == (None, None)
        full = Secrets(**{**SECRETS.__dict__, "gateway_key": "gw-key", "slice_agent_token": "agent-token"})
        settings = Settings(
            data_dir=tmp_path, gateway_url="http://192.0.2.11:8780", slice_agent_url="http://192.0.2.20:11436"
        )
        client, waker = build_slicer(full, settings, http)
        assert isinstance(client, SliceClient) and isinstance(waker, GatewayWaker)
    assert "jobs cannot be sliced" in caplog.text
    assert "agent-token" not in caplog.text



async def test_named_set_reaches_the_agent_as_standard_plus_overrides(tmp_path):
    slicer = FakeSlicer()
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, hints={})
    done = await service.slice_job(job.id, named_set="strong")
    req = slicer.requests[0]
    assert req.process_set == "standard"
    assert req.overrides["wall_loops"] == 4 and req.overrides["sparse_infill_density"] == 25
    result = json.loads(done.result_json)
    assert result["process_set"] == "standard" and result["named_set"] == "strong"
    store.close()


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (WakeError("refused", "the gateway refused the wake request (HTTP 401)"),
         "шлюз отклонил запрос пробуждения ПК"),
        (WakeError("unreachable", "the gateway did not answer the wake request (ConnectError)"),
         "шлюз не ответил на запрос пробуждения ПК"),
        (WakeError("not_configured", "the PC is down and no gateway is configured to wake it"),
         "ПК выключен, а шлюз для пробуждения не настроен"),
    ],
)
async def test_gateway_failure_has_its_own_message(tmp_path, error, text):
    slicer = FakeSlicer()
    service, store, notifier = job_service(tmp_path, slicer, FakeWaker(error))
    add_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "slice_failed" and done.error == str(error)
    assert slicer.requests == []
    await drain(service)
    assert notifier.sent[0]["text"].endswith(text)
    assert "2 минуты" not in notifier.sent[0]["text"]
    store.close()


async def test_orphan_attachment_folders_removed_at_startup(harness):
    root = harness.settings.data_dir / "outbox-files"
    orphan = root / ("0" * 64)
    orphan.mkdir(parents=True)
    (orphan / "plate-1.png").write_bytes(PNG)
    stray_file = root / "stray.txt"
    stray_file.write_text("x")
    harness.notifier.fail = True  # the queued summary stays in the outbox
    harness.store.outbox_add("job_sliced", "summary", "job|1|sliced|abc", now=T0.timestamp())
    service = await harness.start()
    kept = service._attachments_dir("job|1|sliced|abc")
    assert not orphan.exists() and not stray_file.exists()
    kept.mkdir(parents=True)
    (kept / "plate-1.png").write_bytes(PNG)
    service._sweep_attachments()
    assert kept.is_dir()


async def test_press_with_an_unexpected_error_answers_the_owner(harness, caplog, monkeypatch):
    service = await harness.start()
    job = add_job(harness.store, harness.settings)

    def broken(*args, **kwargs):
        raise RuntimeError("corrupt row")

    monkeypatch.setattr(service, "_plan", broken)
    with caplog.at_level(logging.ERROR, logger="bambu_mcp.service"):
        await harness.notifier.press_queue.put(Press(1, "m5", f"job:{job.id}:slice", T0))
        await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m5", "Не получилось начать нарезку «lamp-arm»: внутренняя ошибка сервиса")]
    assert "corrupt row" in caplog.text
    assert harness.store.job(job.id).status == "new"


def long_kit(plates: int) -> dict:
    raw = json.loads((MANIFESTS / "kit.print.json").read_text(encoding="utf-8"))
    first = raw["plates"][0]
    raw["plates"] = [{**first, "index": i} for i in range(1, plates + 1)]
    return raw


async def test_long_summary_sends_the_picture_then_the_text(tmp_path):
    raw = long_kit(30)
    plates = tuple({"index": i, "minutes": 61.0, "grams": {"PETG": 3.0}} for i in range(1, 31))
    slicer = FakeSlicer(ok("desk-kit-1-kit.gcode.3mf", plates))
    service, store, notifier = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, kind="kit", plates=raw["plates"])
    done = await service.slice_job(job.id)
    assert done.status == "sliced"
    await drain(service)
    assert len(notifier.sent) == 2
    picture, summary = notifier.sent
    assert picture["files"] == [("plate-1.png", PNG)]
    assert len(picture["text"]) <= 1024 and picture["text"] == "desk-kit: пластина 1"
    assert summary["files"] == [] and len(summary["text"]) > 1024
    assert summary["text"].startswith("🖨 desk-kit, 30 пластин:")
    assert not any((tmp_path / "outbox-files").glob("*"))
    store.close()


async def test_short_summary_is_the_picture_caption(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert len(notifier.sent) == 1 and notifier.sent[0]["files"] == [("plate-1.png", PNG)]
    store.close()


# -- the owner's slot choice (Task 12) --------------------------------------------------

BLUE_PRESET = "Generic PETG HF @BBL P2S"


def add_blue_spool(store: Store) -> int:
    """A second PETG spool with its own preset in slot 2 (ams 0, slot 1)."""
    spool = store.add_spool("Elegoo", "PETG", "синий", "#1E4FC8", BLUE_PRESET, 600.0, 1000.0)
    store.map_slot(0, 1, spool)
    return spool


def flat_buttons(rows) -> list[Button]:
    return [b for row in rows or [] for b in row]


async def test_propose_with_a_slot_stores_it_and_marks_its_button(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_job(store, service._settings)
    text = await service.propose(job.id, slot=2)
    assert store.job(job.id).slot == 2
    assert "слот 2 PETG синий" in text
    await drain(service)
    assert notifier.sent[0]["text"] == text
    assert [b.text for b in flat_buttons(notifier.sent[0]["buttons"][1:]) if ":slot:" in b.id] == [
        "1️⃣ petg белый", "✅ 2️⃣ PETG синий"
    ]
    # A later proposal without a slot keeps the stored one.
    assert "слот 2 PETG синий" in await service.propose(job.id)
    store.close()


async def test_propose_with_a_slot_is_refused_while_slicing(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_job(store, service._settings)
    store.update_job(job.id, status="slicing")
    with pytest.raises(JobBusy):
        await service.propose(job.id, slot=2)
    assert store.job(job.id).slot is None
    assert notifier.sent == []
    store.close()


async def test_slice_job_with_a_slot_stores_it_and_uses_its_preset(tmp_path):
    slicer, waker = FakeSlicer(), FakeWaker()
    service, store, _ = job_service(tmp_path, slicer, waker)
    add_spool(store)
    blue = add_blue_spool(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id, slot=2)
    assert done.slot == 2 and done.status == "sliced"
    assert slicer.requests[0].filament == BLUE_PRESET
    slot = json.loads(done.result_json)["slot"]
    assert (slot["ams"], slot["slot"], slot["spool_id"], slot["warning"]) == (0, 1, blue, None)
    store.close()


async def test_unusable_slot_refused_before_anything_changes(tmp_path):
    waker = FakeWaker()
    service, store, _ = job_service(tmp_path, waker=waker)
    add_spool(store)
    job = add_job(store, service._settings)
    for number in (2, 4):  # 2: loaded, no spool mapped; 4: empty tray
        with pytest.raises(SlotUnusable, match=f"slot {number} .*usable: 1 petg белый"):
            await service.slice_job(job.id, slot=number)
        with pytest.raises(SlotUnusable):
            await service.propose(job.id, slot=number)
    after = store.job(job.id)
    assert (after.status, after.slot) == ("new", None)
    assert waker.budgets == [] and store.outbox_count() == 0
    store.close()


async def slot_harness(harness, **slicer_kwargs):
    harness.slicer, harness.waker = FakeSlicer(**slicer_kwargs), FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    add_spool(harness.store)
    blue = add_blue_spool(harness.store)
    job = add_job(harness.store, harness.settings)
    return service, job, blue


async def test_slot_press_edits_the_proposal_and_a_later_slice_press_uses_it(harness):
    service, job, blue = await slot_harness(harness)
    queue = harness.notifier.press_queue

    await queue.put(Press(1, "m4", f"job:{job.id}:slot:2", T0))
    await until(lambda: harness.notifier.edits)
    message_id, text = harness.notifier.edits[0]
    assert message_id == "m4" and "слот 2 PETG синий" in text
    rows = harness.notifier.edit_buttons[0]
    assert [b.id for b in rows[0]] == [f"job:{job.id}:slice", f"job:{job.id}:change"]
    assert [(b.id, b.text) for b in flat_buttons(rows[1:]) if ":slot:" in b.id] == [
        (f"job:{job.id}:slot:1", "1️⃣ petg белый"),
        (f"job:{job.id}:slot:2", "✅ 2️⃣ PETG синий"),
    ]
    assert harness.store.job(job.id).slot == 2
    assert harness.store.outbox_count() == 0  # edited in place, nothing new sent

    await queue.put(Press(2, "m4", f"job:{job.id}:slice", T0))
    await until(lambda: harness.store.job(job.id).status == "sliced")
    assert harness.slicer.requests[0].filament == BLUE_PRESET
    assert json.loads(harness.store.job(job.id).result_json)["slot"]["spool_id"] == blue


async def test_slot_press_sends_a_new_proposal_when_the_edit_fails(harness):
    _service, job, _blue = await slot_harness(harness)
    harness.notifier.edit_ok = False
    await harness.notifier.press_queue.put(Press(1, "m4", f"job:{job.id}:slot:2", T0))
    await until(lambda: harness.notifier.sent)
    sent = harness.notifier.sent[0]
    assert sent["text"] == harness.notifier.edits[0][1]
    assert "✅ 2️⃣ PETG синий" in [b.text for b in flat_buttons(sent["buttons"])]
    assert harness.store.job(job.id).slot == 2


async def test_unusable_slot_press_is_answered_and_changes_nothing(harness):
    _service, job, _blue = await slot_harness(harness)
    queue = harness.notifier.press_queue
    # Malformed slot buttons are ignored like any unknown button.
    for seq, button in enumerate((f"job:{job.id}:slot:x", f"job:{job.id}:slot:17", f"job:{job.id}:slot:"), 1):
        await queue.put(Press(seq, "m4", button, T0))
    await queue.put(Press(9, "m4", f"job:{job.id}:slot:4", T0))  # empty tray
    await until(lambda: harness.notifier.sent)
    assert texts(harness.notifier) == ["Слот 4 пустой или без катушки с пресетом, выбери другой"]
    assert harness.notifier.edits == []
    assert harness.store.job(job.id).slot is None


async def test_slot_press_while_slicing_is_ignored_like_the_slice_button(harness):
    _service, job, _blue = await slot_harness(harness)
    harness.store.update_job(job.id, status="slicing")
    await harness.notifier.press_queue.put(Press(1, "m4", f"job:{job.id}:slot:2", T0))
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m4", "Уже режу «lamp-arm»")]
    assert harness.store.job(job.id).slot is None
    assert harness.store.outbox_count() == 0


# -- goals and base points (evaluation Task 5) -----------------------------------------

GOAL_LABELS = ["⚖️ Обычно", "⚡ Быстро", "💪 Прочно", "✨ Красиво", "💸 Дёшево", "🪶 Легко", "🎯 Точно", "💧 Герметично"]
STRENGTH_BASE = {
    "wall_loops": 4, "sparse_infill_density": 40, "sparse_infill_pattern": "gyroid",
    "top_shell_layers": 7, "bottom_shell_layers": 5,
}


def goal_rows(rows) -> list[list[tuple[str, str]]]:
    return [[(b.id, b.text) for b in row] for row in rows or [] if any(":goal:" in b.id for b in row)]


async def test_proposal_names_the_goal_and_its_source(tmp_path):
    service, store, _ = job_service(tmp_path)
    add_spool(store)
    fallback = add_job(store, service._settings)
    assert "цель: обычно (по умолчанию)" in await service.propose(fallback.id)
    hinted = add_job(store, service._settings, hints={
        "goal": ["strength", "quality"], "goal_reason": "несущий кронштейн_1", "material": "PETG",
    })
    text = await service.propose(hinted.id)
    assert r"цель: прочно, затем красиво (от ассистента: несущий кронштейн\_1)" in text
    assert "4 стенки, 40% gyroid" in text  # the assistant's goal applies its base point
    owner = await service.propose(hinted.id, goal="speed")
    assert "цель: быстро (выбрал ты)" in owner
    assert json.loads(store.job(hinted.id).goal_json) == {"primary": "speed", "secondary": None, "source": "owner"}
    store.close()


async def test_fallback_goal_keeps_the_hints(tmp_path):
    # No goal in PRINT_HINTS: no base point, hints walls 4 / 25 % slice as 4 / 25 %.
    slicer = FakeSlicer()
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings)
    text = await service.propose(job.id)
    assert "цель: обычно (по умолчанию)" in text and "4 стенки, 25% gyroid" in text
    await service.slice_job(job.id)
    sent = dict(slicer.requests[0].overrides)
    assert (sent["wall_loops"], sent["sparse_infill_density"]) == (4, 25)
    store.close()


async def test_explicit_setting_breaking_the_goal_rule_is_warned(tmp_path):
    service, store, notifier = job_service(tmp_path)
    store.update_spool(add_spool(store), last_dried_on=T0.date().isoformat())  # no drying line in the proposal
    job = add_job(store, service._settings)
    assert "⚠️" not in await service.propose(job.id, goal="fit")
    await drain(service)
    await service.slice_job(job.id, {"wall_loops": 2})  # the owner's words win over the base point
    await drain(service)
    summary = notifier.sent[-1]["text"]
    assert "⚠️ Цель «Точно» требует: стенок не меньше 3" in summary
    store.close()


async def test_goal_press_sets_base_point_no_slice(harness):
    service, job, _blue = await slot_harness(harness)
    queue = harness.notifier.press_queue
    harness.store.update_job(job.id, variant_json=json.dumps({"wall_loops": 2}))

    await queue.put(Press(1, "m4", f"job:{job.id}:goal:strength", T0))
    await until(lambda: harness.notifier.edits)
    message_id, text = harness.notifier.edits[0]
    assert message_id == "m4" and "цель: прочно (выбрал ты)" in text
    assert "4 стенки, 40% gyroid" in text and "верх/низ 7/5" in text
    rows = goal_rows(harness.notifier.edit_buttons[0])
    assert [len(r) for r in rows] == [4, 4]
    assert [t for r in rows for _, t in r] == [("✅ " if t == "💪 Прочно" else "") + t for t in GOAL_LABELS]
    assert rows[0][2][0] == f"job:{job.id}:goal:strength"
    stored = harness.store.job(job.id)
    assert json.loads(stored.goal_json) == {"primary": "strength", "secondary": None, "source": "owner"}
    assert stored.variant_json is None  # the old variant no longer hides the new base point
    # No slice, no wake, nothing new sent: the proposal is edited in place.
    assert harness.slicer.requests == [] and harness.waker.budgets == []
    assert harness.store.outbox_count() == 0 and stored.status == "new"

    await queue.put(Press(2, "m4", f"job:{job.id}:slice", T0))
    await until(lambda: harness.store.job(job.id).status == "sliced")
    sent = dict(harness.slicer.requests[0].overrides)
    assert {k: sent[k] for k in STRENGTH_BASE} == STRENGTH_BASE


async def test_goal_press_while_slicing_or_unknown_changes_nothing(harness):
    _service, job, _blue = await slot_harness(harness)
    queue = harness.notifier.press_queue
    for seq, button in enumerate((f"job:{job.id}:goal:ultra", f"job:{job.id}:goal:", "job:x:goal:speed"), 1):
        await queue.put(Press(seq, "m4", button, T0))
    harness.store.update_job(job.id, status="slicing")
    await queue.put(Press(9, "m4", f"job:{job.id}:goal:speed", T0))
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m4", "Уже режу «lamp-arm»")]
    assert harness.store.job(job.id).goal_json is None
    assert harness.slicer.requests == [] and harness.waker.budgets == []


async def test_kit_has_no_podobrat_button(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    part = add_job(store, service._settings)
    kit = add_job(store, service._settings, kind="kit")
    await service.propose(part.id)
    await service.propose(kit.id)
    await drain(service)
    part_ids, kit_ids = notifier.button_ids(0), notifier.button_ids(1)
    assert part_ids[-1] == f"job:{part.id}:eval"
    assert notifier.sent[0]["buttons"][-1] == [Button(f"job:{part.id}:eval", "🔍 Подобрать")]
    assert not any(i.endswith(":eval") for i in kit_ids)
    # The goal buttons still set the kit's goal for the record.
    assert sum(":goal:" in i for i in kit_ids) == 8
    store.close()


async def test_button_count_within_24(tmp_path):
    service, store, notifier = job_service(tmp_path)
    trays = []
    for number in range(1, 17):
        ams, slot = divmod(number - 1, 4)
        trays.append(Tray(ams, slot, "PETG", "FFFFFFFF", None))
        spool = store.add_spool("Elegoo", "PETG", f"цвет{number}", "#FFFFFF", PRESET, 550.0, 1000.0)
        store.map_slot(ams, slot, spool)
    service._state = replace(PrinterState.empty(), trays=tuple(trays))
    part = add_job(store, service._settings)
    kit = add_job(store, service._settings, kind="kit")
    await service.propose(part.id, slot=16)
    await service.propose(kit.id)
    await drain(service)
    for index in (0, 1):
        ids = notifier.button_ids(index)
        assert len(ids) <= 24, len(ids)
        assert sum(":goal:" in i for i in ids) == 8
        assert ids[:2][1].endswith(":change")
    part_slots = [i for i in notifier.button_ids(0) if ":slot:" in i]
    assert f"job:{part.id}:slot:16" in part_slots  # the chosen slot is always shown
    assert len(notifier.button_ids(0)) == 24 and notifier.button_ids(0)[-1].endswith(":eval")
    store.close()


# -- the evaluation run: «Подобрать» (evaluation Task 6) -------------------------------

STRENGTH_HINTS = {
    "infill_pattern": "gyroid", "infill_pct": 25, "material": "PETG", "walls": 4, "goal": "strength",
}
EVAL_FEATURE_KEYS = (
    "outer_wall", "inner_wall", "top_surface", "bottom_surface", "sparse_infill", "internal_solid_infill",
    "support", "other",
)
# A strength run on the fixture: the balanced baseline (3 walls, 15 %), then the strength grid.
STRENGTH_RUN = [(3, 15), (3, 25), (4, 30), (4, 40), (5, 50), (6, 60)]


class EvalSlicer:
    """slice-agent fake for evaluation runs: the result follows the overrides.

    minutes = 40 + 10 x walls + infill %, grams = 4 + walls + infill / 10, and the features give
    S = 100 x walls + 50 + k x 10 x infill %. Each answer has its own sha256.
    """

    def __init__(self, *, fail=None, features=True, gate: asyncio.Event | None = None) -> None:
        self.fail = fail or (lambda overrides: None)
        self.features, self.gate = features, gate
        self.requests: list = []
        self.shas: list[str | None] = []
        self.active = self.max_active = 0

    async def health(self) -> bool:
        return True

    async def slice(self, job, file_bytes):
        self.requests.append(job)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.gate is not None:
                await self.gate.wait()
            await asyncio.sleep(0)
            o = dict(job.overrides)
            reason = self.fail(o)
            if reason:
                self.shas.append(None)
                return SliceOutcome("failed", detail=reason)
            walls, infill = o.get("wall_loops", 3), o.get("sparse_infill_density", 15)
            minutes = float(40 + 10 * walls + infill)
            plate = {"index": 1, "minutes": minutes, "grams": {"PETG": 4 + walls + infill / 10}}
            if self.features:
                volumes = dict.fromkeys(EVAL_FEATURE_KEYS, 0.0)
                volumes.update(
                    outer_wall=100.0, inner_wall=100.0 * (walls - 1), top_surface=20.0, bottom_surface=20.0,
                    internal_solid_infill=10.0, sparse_infill=10.0 * infill,
                )
                plate["features"] = volumes
            sha = f"{len(self.requests):064x}"
            self.shas.append(sha)
            return SliceOutcome("ok", file=job.out_file, plates=(plate,), slicer_version="02.08.02.61", sha256=sha)
        finally:
            self.active -= 1

    async def fetch_png(self, name, plate):
        return None


def table(text: str) -> list[str]:
    lines = text.split("\n")
    return lines[lines.index("📊 Варианты:") + 1:]


def variant_ids(rows) -> list[tuple[str, str]]:
    return [(b.id, b.text) for row in rows or [] for b in row if ":variant:" in b.id]


def walls_infill(requests) -> list[tuple[int, int]]:
    return [(dict(r.overrides)["wall_loops"], dict(r.overrides)["sparse_infill_density"]) for r in requests]


async def eval_harness(harness, slicer):
    harness.slicer, harness.waker = slicer, FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    add_spool(harness.store)
    job = add_job(harness.store, harness.settings, hints=STRENGTH_HINTS)
    return service, job


async def test_evaluation_slices_baseline_then_variants_sequentially(tmp_path):
    slicer, waker = EvalSlicer(), FakeWaker()
    service, store, notifier = job_service(tmp_path, slicer, waker)
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)

    text = await service.evaluate(job.id)

    assert waker.budgets == [120]  # woken once for the whole run
    assert slicer.max_active == 1  # one slice at a time
    # The balanced base point first (spec 5.1), then the strength grid with its base point.
    assert walls_infill(slicer.requests) == STRENGTH_RUN
    sent = [dict(r.overrides) for r in slicer.requests]
    assert {k: sent[3][k] for k in STRENGTH_BASE} == STRENGTH_BASE
    assert all(r.name == "lamp-arm" and r.job_id == job.id for r in slicer.requests)
    rows = table(text)
    assert len(rows) == 6
    assert rows[0].startswith("1️⃣ 3 стенки 15% gyroid · ⏱ 85 мин · ⚖️ 8 г · 💰 ")
    assert rows[0].endswith(" · 💪 1.0×")
    assert rows[3].startswith("4️⃣ 4 стенки 40% gyroid, верх/низ 7/5 · ⏱ 120 мин · ⚖️ 12 г · 💰 ")
    assert rows[3].endswith(" · 💪 1.7×")  # 850 / 500: against the balanced baseline
    # The strongest within 2.5 x the baseline's time wins, and is shown as the proposal.
    assert rows[5].startswith("6️⃣ ✅ 6 стенок 60% gyroid, верх/низ 7/5 · ⏱ 160 мин · ⚖️ 16 г · 💰 ")
    assert rows[5].endswith(" грн · 💪 2.5×")  # 1250 / 500
    assert text.startswith("🖨 lamp-arm, пластина 1: ") and "6 стенок, 60% gyroid" in text.split("\n")[0]
    stored = store.job(job.id)
    assert stored.status == "new"  # the run gives the job back as it was
    assert json.loads(stored.variant_json)["wall_loops"] == 6
    variants = json.loads(stored.variants_json)
    assert [v["n"] for v in variants["variants"]] == [1, 2, 3, 4, 5, 6] and variants["chosen"] == 6
    await drain(service)
    assert notifier.sent[-1]["text"] == text
    assert variant_ids(notifier.sent[-1]["buttons"]) == [
        (f"job:{job.id}:variant:{n}", f"{'✅ ' if n == 6 else ''}{n}\ufe0f\u20e3") for n in range(1, 7)
    ]
    store.close()


async def test_explicit_walls_stay_in_every_variant(harness):
    # «4 стенки» (the owner's words through slice_job), then «Подобрать»: every variant has 4 walls.
    slicer = EvalSlicer()
    service, job = await eval_harness(harness, slicer)
    await service.slice_job(job.id, {"wall_loops": 4})
    stored = harness.store.job(job.id)
    assert json.loads(stored.explicit_json) == {"wall_loops": 4}
    await until(lambda: harness.store.outbox_count() == 0)

    await harness.notifier.press_queue.put(Press(1, "m7", f"job:{job.id}:eval", T0))
    await until(lambda: len(slicer.requests) == 7 and harness.store.job(job.id).status == "new")
    run = slicer.requests[1:]
    assert len(run) == 6 and {dict(r.overrides)["wall_loops"] for r in run} == {4}
    assert [dict(r.overrides)["sparse_infill_density"] for r in run] == [15, 25, 30, 40, 50, 60]
    # The explicit layer still wins after the run, and in a later slice.
    await service.slice_job(job.id)
    assert dict(slicer.requests[-1].overrides)["wall_loops"] == 4


async def test_failed_variant_skipped_failed_baseline_restores(harness):
    slicer = EvalSlicer(fail=lambda o: "boom" if o["wall_loops"] == 5 else None)
    service, job = await eval_harness(harness, slicer)

    text = await service.evaluate(job.id)
    rows = table(text)
    assert rows[4] == "5️⃣ ❌ 5 стенок 50% adaptivecubic, верх/низ 7/5 · не нарезан"
    assert len(slicer.requests) == 6  # the run went on after the failure
    await until(lambda: harness.store.outbox_count() == 0)
    assert f"job:{job.id}:variant:5" not in [i for i, _ in variant_ids(harness.notifier.sent[-1]["buttons"])]

    # A failed baseline fails the run: the proposal goes back to its text, nothing is stored.
    other = add_job(harness.store, harness.settings, hints=STRENGTH_HINTS)
    slicer.fail = lambda o: "агент: no preset" if o["sparse_infill_density"] == 15 else None
    before = await service.propose(other.id)
    await until(lambda: harness.store.outbox_count() == 0)
    count = len(slicer.requests)
    await harness.notifier.press_queue.put(Press(1, "m9", f"job:{other.id}:eval", T0))
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.notifier.edits[0][1].endswith("🔍 Подбираю варианты…")
    assert harness.notifier.edits[1] == ("m9", before)
    assert len(slicer.requests) == count + 1  # nothing after the baseline
    stored = harness.store.job(other.id)
    assert stored.status == "new" and stored.variant_json is None and stored.error == "агент: no preset"
    # The failure is recorded for job_status: no table, state failed with the reason.
    assert json.loads(stored.variants_json) == {
        "state": "failed", "error": "агент: no preset", "failed_at": T0.isoformat()
    }
    await until(lambda: harness.store.outbox_count() == 0)
    assert harness.notifier.sent[-1]["text"] == "❌ Подбор вариантов для «lamp-arm» не удался: агент: no preset"


async def test_all_variants_fail_baseline_only(tmp_path):
    slicer = EvalSlicer(fail=lambda o: None if o["sparse_infill_density"] == 15 else "boom")
    service, store, notifier = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    rows = table(await service.evaluate(job.id))
    assert rows[0].startswith("1️⃣ ✅ 3 стенки 15% gyroid · ⏱ 85 мин")
    assert all(r.endswith("не нарезан") for r in rows[1:6])
    assert rows[6] == "Нарезался только базовый вариант, остальные не нарезались"
    await drain(service)
    assert variant_ids(notifier.sent[-1]["buttons"]) == [(f"job:{job.id}:variant:1", "✅ 1️⃣")]
    store.close()


async def test_no_features_strength_unknown(tmp_path):
    service, store, _ = job_service(tmp_path, EvalSlicer(features=False))
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    rows = table(await service.evaluate(job.id))
    assert len(rows) == 7 and all(r.endswith(" · 💪 ?") for r in rows[:6])
    # Strength unknown: the strength goal keeps its base point, not the fastest variant.
    assert rows[3].startswith("4️⃣ ✅ 4 стенки 40% gyroid")
    assert rows[6] == "Прочность неизвестна: агент на ПК её не измерил, выбран базовый вариант цели"
    assert json.loads(store.job(job.id).variants_json)["chosen"] == 4
    store.close()


async def test_evaluation_is_for_parts_only(tmp_path):
    slicer = EvalSlicer()
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    kit = add_job(store, service._settings, kind="kit")
    with pytest.raises(ValueError, match="parts only"):
        await service.evaluate(kit.id)
    assert slicer.requests == [] and store.job(kit.id).status == "new"
    store.close()


async def test_second_press_and_goal_press_during_run_refused(harness):
    gate = asyncio.Event()
    service, job = await eval_harness(harness, EvalSlicer(gate=gate))
    queue = harness.notifier.press_queue

    await queue.put(Press(1, "m4", f"job:{job.id}:eval", T0))
    await until(lambda: harness.notifier.edits and harness.slicer.requests)
    assert harness.notifier.edits[0][0] == "m4"
    assert harness.notifier.edits[0][1].endswith("\n🔍 Подбираю варианты…")
    busy = "Уже подбираю варианты для «lamp-arm»"
    presses = (f"job:{job.id}:eval", f"job:{job.id}:goal:speed", f"job:{job.id}:slice",
               f"job:{job.id}:slot:1", f"job:{job.id}:variant:1")
    for seq, button in enumerate(presses, 2):
        await queue.put(Press(seq, "m4", button, T0))
        await until(lambda seq=seq: len(harness.notifier.edits) == seq)
        assert harness.notifier.edits[-1] == ("m4", busy), button
    with pytest.raises(JobBusy):
        await service.evaluate(job.id)
    assert harness.store.job(job.id).goal_json is None
    assert len(harness.slicer.requests) == 1

    gate.set()
    await until(lambda: len(harness.notifier.edits) == 7)
    message_id, text = harness.notifier.edits[-1]
    assert message_id == "m4" and "Варианты:" in text
    assert len(variant_ids(harness.notifier.edit_buttons[-1])) == 6
    assert harness.store.job(job.id).status == "new"
    assert len(harness.slicer.requests) == 6


async def test_choose_variant_then_slice_slices_it_fresh(harness):
    # Ruling R5: no file reuse, «Резать» after «Вариант N» always slices that variant.
    slicer = EvalSlicer()
    service, job = await eval_harness(harness, slicer)
    await service.evaluate(job.id)
    queue = harness.notifier.press_queue

    await queue.put(Press(1, "m5", f"job:{job.id}:variant:5", T0))
    await until(lambda: harness.notifier.edits)
    message_id, text = harness.notifier.edits[0]
    assert message_id == "m5" and "5 стенок, 50% adaptivecubic" in text.split("\n")[0]
    assert table(text)[4].startswith("5️⃣ ✅ ")
    assert "✅ 5️⃣" in [t for _, t in variant_ids(harness.notifier.edit_buttons[0])]
    stored = harness.store.job(job.id)
    assert json.loads(stored.variant_json)["wall_loops"] == 5 and stored.goal_json is None
    assert json.loads(stored.variants_json)["chosen"] == 5

    # Even «Вариант 6», the last one sliced, is sliced again.
    for seq, n in ((2, 6), (4, 5)):
        await queue.put(Press(seq, "m5", f"job:{job.id}:variant:{n}", T0))
        await until(lambda seq=seq: len(harness.notifier.edits) == seq)
        count = len(slicer.requests)
        await queue.put(Press(seq + 1, "m5", f"job:{job.id}:slice", T0))
        await until(lambda count=count: len(slicer.requests) == count + 1)
        await until(lambda: harness.store.job(job.id).status == "sliced")
        assert dict(slicer.requests[-1].overrides)["wall_loops"] == n
        result = json.loads(harness.store.job(job.id).result_json)
        assert result["file_sha256"] == slicer.shas[-1]


async def test_evaluating_a_sliced_job_drops_its_result_and_expires_its_confirmations(harness):
    slicer = EvalSlicer()
    service, job = await eval_harness(harness, slicer)
    await service.slice_job(job.id)
    assert harness.store.job(job.id).status == "sliced"
    confirm = harness.store.add_confirmation(
        None, "start", job_id=job.id, plate=1, gate_hash="x", payload_json="{}", now=T0.timestamp()
    )
    other_job = add_job(harness.store, harness.settings)
    other = harness.store.add_confirmation(
        None, "start", job_id=other_job.id, plate=1, gate_hash="x", payload_json="{}", now=T0.timestamp()
    )

    await service.evaluate(job.id)

    stored = harness.store.job(job.id)
    assert stored.status == "new" and stored.result_json is None and stored.sliced_file is None
    expired = harness.store.confirmation(confirm.id)
    assert (expired.state, expired.outcome) == ("expired", "reevaluated")
    assert harness.store.confirmation(other.id).state == "pending"  # another job's stays
    await harness.notifier.press_queue.put(Press(1, "m8", f"start:{confirm.id}:go", T0))
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits[-1] == ("m8", "⌛ Настройки подбираются заново, подготовь печать после подбора")


async def test_chosen_variant_is_inherited_by_the_next_job_with_the_same_goal(harness):
    # Ruling R4: the same primary goal inherits the last job's settings over the base point.
    service, job = await eval_harness(harness, EvalSlicer())
    await service.evaluate(job.id)
    await service.choose_variant(job.id, 5)  # 5 walls, 50 % adaptivecubic
    await service.slice_job(job.id)
    assert json.loads(harness.store.job(job.id).settings_json)["wall_loops"] == 5

    again = add_job(harness.store, harness.settings, hints=STRENGTH_HINTS)
    text = await service.propose(again.id)
    assert "5 стенок, 50% adaptivecubic" in text and "цель: прочно (от ассистента)" in text
    # Another goal: its base point wins over the last job, as before.
    speed = add_job(harness.store, harness.settings, hints={**STRENGTH_HINTS, "goal": "speed"})
    assert "2 стенки, 10% grid" in await service.propose(speed.id)


async def test_goal_change_after_a_sliced_variant_applies_the_new_base_point(harness):
    # Live bug on job 1: strength, «Вариант 1», «Резать», «Герметично», «Резать» sliced variant 1
    # again. The job's own earlier slice must never be its "last job" layer.
    slicer = EvalSlicer()
    service, job = await eval_harness(harness, slicer)
    await service.evaluate(job.id)
    await service.choose_variant(job.id, 1)  # the balanced baseline: 3 walls, 15 %
    await service.slice_job(job.id)
    assert dict(slicer.requests[-1].overrides)["wall_loops"] == 3

    queue = harness.notifier.press_queue
    await queue.put(Press(1, "m4", f"job:{job.id}:goal:watertight", T0))
    await until(lambda: harness.notifier.edits)
    proposal = harness.notifier.edits[0][1]
    assert "цель: герметично (выбрал ты)" in proposal and "требует" not in proposal
    count = len(slicer.requests)
    await queue.put(Press(2, "m4", f"job:{job.id}:slice", T0))
    await until(lambda: len(slicer.requests) == count + 1)
    await until(lambda: harness.store.job(job.id).status == "sliced")
    sent = dict(slicer.requests[-1].overrides)
    assert sent["wall_loops"] >= 4
    assert sent["top_shell_layers"] >= 5 and sent["bottom_shell_layers"] >= 5
    await until(lambda: harness.store.outbox_count() == 0)
    summary = harness.notifier.sent[-1]["text"]
    assert summary.startswith("🖨 lamp-arm, пластина 1:") and "требует" not in summary


async def test_choose_variant_refusals(tmp_path):
    slicer = EvalSlicer(fail=lambda o: "boom" if o["wall_loops"] == 5 else None)
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    with pytest.raises(ValueError, match="no evaluation"):
        await service.choose_variant(job.id, 1)
    await service.evaluate(job.id)
    for n in (0, 7, 5):  # out of range, and the failed one
        with pytest.raises(ValueError, match="variant"):
            await service.choose_variant(job.id, n)
    assert json.loads(store.job(job.id).variants_json)["chosen"] == 6
    store.close()


async def test_chosen_variant_prices_the_proposal_header(tmp_path):
    service, store, _ = job_service(tmp_path, EvalSlicer())
    spool_id = add_spool(store)
    store.add_amortization(date(2026, 1, 1), 30000.0, 5000.0, 2.0)  # 8.00 an hour
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    await service.evaluate(job.id)
    text = await service.choose_variant(job.id, 2)  # 3 walls, 25 %: 95 min, 9.5 g
    lines = text.split("\n")
    spool = next(s for s in store.spools() if s.id == spool_id)
    cost = predict_cost(9.5, 95.0, spool, "PETG", store.tariff_on(T0.date()), store.amortization_on(T0.date()),
                        service._settings, T0, currency="UAH")
    assert lines[1:5] == render_cost(cost, "грн", start_now=True)
    assert lines[3] == "🛠 амортизация 12.67 грн (95 мин × 8.00 грн/ч)"
    assert "⏱ время неизвестно до нарезки" not in text and "по прошлой нарезке" not in text
    store.close()


async def test_goal_change_drops_the_evaluation(tmp_path):
    service, store, _ = job_service(tmp_path, EvalSlicer())
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    await service.evaluate(job.id)
    text = await service.propose(job.id, goal="speed")
    assert "Варианты:" not in text
    stored = store.job(job.id)
    assert stored.variants_json is None and stored.variant_json is None
    store.close()


async def test_button_count_within_24_after_an_evaluation(tmp_path):
    service, store, notifier = job_service(tmp_path, EvalSlicer())
    trays = []
    for number in range(1, 17):
        ams, slot = divmod(number - 1, 4)
        trays.append(Tray(ams, slot, "PETG", "FFFFFFFF", None))
        spool = store.add_spool("Elegoo", "PETG", f"цвет{number}", "#FFFFFF", PRESET, 550.0, 1000.0)
        store.map_slot(ams, slot, spool)
    service._state = replace(PrinterState.empty(), trays=tuple(trays))
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    await service.propose(job.id, slot=16)
    await service.evaluate(job.id)
    await drain(service)
    ids = notifier.button_ids(-1)
    assert len(ids) == 24, len(ids)
    assert not any(":goal:" in i for i in ids)  # the variant row replaces the goal rows (spec 5.8)
    assert sum(":variant:" in i for i in ids) == 6
    assert f"job:{job.id}:slot:16" in ids and f"job:{job.id}:eval" in ids
    store.close()
    # With one AMS everything fits: the goal rows stay.
    (tmp_path / "one").mkdir()
    small, small_store, small_notifier = job_service(tmp_path / "one", EvalSlicer())
    add_spool(small_store)
    other = add_job(small_store, small._settings, hints=STRENGTH_HINTS)
    await small.evaluate(other.id)
    await drain(small)
    ids = small_notifier.button_ids(-1)
    assert sum(":goal:" in i for i in ids) == 8 and sum(":variant:" in i for i in ids) == 6
    assert len(ids) <= 24
    small_store.close()


def _running_marker(job_id: int, previous: str | None) -> str:
    marker = {
        "state": "running", "prev_status": "new", "message_id": "m4", "previous": previous,
        "before_text": "BEFORE", "before_buttons": [[{"id": f"job:{job_id}:eval", "text": "🔍 Подобрать"}]],
    }
    return json.dumps(marker, ensure_ascii=False)


INTERRUPTED_NOTICE = (
    "Подбор вариантов для «lamp-arm» не закончен: подбор прерван перезапуском сервиса. "
    "Нажми «🔍 Подобрать» ещё раз"
)


async def test_interrupted_evaluation_is_restored_at_startup(harness):
    harness.slicer, harness.waker = EvalSlicer(), FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    harness.service_kwargs = {"restore_wait_s": 0.3}
    add_spool(harness.store)
    job = add_job(harness.store, harness.settings, hints=STRENGTH_HINTS)
    entry = {"n": 1, "status": "ok", "settings": {"wall_loops": 3}, "minutes": 85.0, "grams": 8.5,
             "cost": 5.0, "currency": "UAH", "strength": None, "strength_ratio": None}
    previous = json.dumps({"state": "done", "chosen": 1, "variants": [entry]})
    # The run was started with the owner's new goal: the restored proposal must name it.
    harness.store.update_job(
        job.id, status="slicing", variants_json=_running_marker(job.id, previous),
        goal_json=json.dumps({"primary": "speed", "secondary": None, "source": "owner"}),
    )

    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    await until(lambda: harness.notifier.edits)
    await until(lambda: harness.store.outbox_count() == 0 and harness.notifier.sent)

    stored = harness.store.job(job.id)
    assert stored.status == "new" and stored.error == "evaluation interrupted by a service restart"
    record = json.loads(stored.variants_json)
    # The earlier table is kept, but the state says this run failed: it is not the result.
    assert (record["state"], record["error"], record["chosen"]) == (
        "failed", "evaluation interrupted by a service restart", 1
    )
    status = mcp_server._job_evaluation(harness.store, stored)
    assert status["state"] == "failed" and status["error"] == "evaluation interrupted by a service restart"
    assert status["previous"]["chosen"] == 1 and len(status["previous"]["table"]) == 1
    # The proposal is rendered from the job as it is now (its goal), not the old text.
    message_id, text = harness.notifier.edits[0]
    assert message_id == "m4" and text != "BEFORE"
    assert text.startswith("🖨 lamp-arm, пластина 1:") and "цель: быстро (выбрал ты)" in text
    assert texts(harness.notifier) == [INTERRUPTED_NOTICE]


async def test_one_failed_recovery_does_not_leave_other_jobs_running(harness, monkeypatch):
    harness.slicer, harness.waker = EvalSlicer(), FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    harness.service_kwargs = {"restore_wait_s": 0.1}
    add_spool(harness.store)
    broken = add_job(harness.store, harness.settings, hints=STRENGTH_HINTS)
    fine = add_job(harness.store, harness.settings, hints=STRENGTH_HINTS)
    for job in (broken, fine):
        harness.store.update_job(job.id, status="slicing", variants_json=_running_marker(job.id, None))
    original = Service._recover_evaluation

    def recover(self, job):
        if job.id == broken.id:
            raise RuntimeError("store error")
        return original(self, job)

    monkeypatch.setattr(Service, "_recover_evaluation", recover)
    await harness.start()
    await until(lambda: harness.store.outbox_count() == 0 and len(harness.notifier.sent) == 2)

    assert harness.store.job(fine.id).status == "new"
    stuck = harness.store.job(broken.id)
    # _fail_interrupted_jobs marks it, and drops the running marker: never "running" forever.
    assert stuck.status == "slice_failed"
    assert json.loads(stuck.variants_json)["state"] == "failed"
    assert mcp_server._job_evaluation(harness.store, stuck)["state"] == "failed"
    assert INTERRUPTED_NOTICE in texts(harness.notifier)


async def test_a_failed_edit_after_the_run_is_not_reported_as_a_failure(harness):
    gate = asyncio.Event()
    service, job = await eval_harness(harness, EvalSlicer(gate=gate))
    await harness.notifier.press_queue.put(Press(1, "m4", f"job:{job.id}:eval", T0))
    await until(lambda: harness.notifier.edits and harness.slicer.requests)

    async def broken_edit(message_id, text=None, buttons=None):
        raise RuntimeError("telegram is down")

    harness.notifier.edit = broken_edit
    gate.set()
    await until(lambda: harness.store.job(job.id).status == "new")
    await until(lambda: harness.store.outbox_count() == 0 and len(harness.notifier.sent) >= 1)
    sent = texts(harness.notifier)
    assert not any("не удался" in t for t in sent)
    assert "Варианты:" in sent[-1]
    assert json.loads(harness.store.job(job.id).variants_json)["chosen"] == 6


async def test_proposal_marks_minutes_from_an_older_slice(tmp_path):
    service, store, _ = job_service(tmp_path, EvalSlicer())
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    same = await service.propose(job.id)
    assert "по прошлой нарезке" not in same
    changed = await service.propose(job.id, goal="strength")
    assert "⚡ свет " in changed and "время и свет по прошлой нарезке, настройки с тех пор изменились" in changed
    store.close()


async def test_finished_print_with_a_currency_refusal_says_so(harness):
    harness.store.set_currency("EUR", "€")  # the tariff stays in UAH: the close refuses the cost
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    finished = next(t for t in texts(harness.notifier) if t.startswith("✅ Печать завершена"))
    assert finished.split("\n")[-1] == "Стоимость не посчитана: тариф с 01.06.2024 в UAH, а печать в EUR"


# -- resetting the owner's explicit settings ------------------------------------------


def reset_ids(rows) -> list[tuple[str, str]]:
    return [(b.id, b.text) for row in rows or [] for b in row if b.id.endswith(":reset")]


async def test_proposal_names_the_explicit_settings_and_offers_a_reset(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    assert "твои настройки" not in await service.propose(job.id)
    store.update_job(job.id, explicit_json=json.dumps({"wall_loops": 2, "sparse_infill_density": 25}))
    text = await service.propose(job.id)
    assert "твои настройки: 2 стенки, 25% заполнение" in text
    await drain(service)
    assert reset_ids(notifier.sent[0]["buttons"]) == []
    assert reset_ids(notifier.sent[1]["buttons"]) == [(f"job:{job.id}:reset", "♻️ Сбросить мои настройки")]
    store.close()


async def test_reset_press_clears_the_layer_without_slicing(harness):
    _service, job, _blue = await slot_harness(harness)
    harness.store.update_job(job.id, explicit_json=json.dumps({"wall_loops": 2}))
    await harness.notifier.press_queue.put(Press(1, "m4", f"job:{job.id}:reset", T0))
    await until(lambda: harness.notifier.edits)
    message_id, text = harness.notifier.edits[0]
    assert message_id == "m4" and "твои настройки" not in text
    assert "4 стенки, 25% gyroid" in text  # the hints again, not the owner's 2 walls
    assert reset_ids(harness.notifier.edit_buttons[0]) == []
    assert harness.store.job(job.id).explicit_json is None
    assert harness.slicer.requests == [] and harness.waker.budgets == []
    assert harness.store.outbox_count() == 0 and harness.store.job(job.id).status == "new"
    # While the job is slicing the press changes nothing.
    harness.store.update_job(job.id, explicit_json=json.dumps({"wall_loops": 2}), status="slicing")
    await harness.notifier.press_queue.put(Press(2, "m4", f"job:{job.id}:reset", T0))
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.notifier.edits[1] == ("m4", "Уже режу «lamp-arm»")
    assert json.loads(harness.store.job(job.id).explicit_json) == {"wall_loops": 2}


async def test_reset_settings_all_or_some_keys(tmp_path):
    service, store, _ = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    store.update_job(job.id, explicit_json=json.dumps({"wall_loops": 2, "sparse_infill_density": 40}))
    settings = await service.reset_settings(job.id, ["wall_loops"])
    assert json.loads(store.job(job.id).explicit_json) == {"sparse_infill_density": 40}
    assert (settings["wall_loops"], settings["sparse_infill_density"]) == (4, 40)
    settings = await service.reset_settings(job.id)
    assert store.job(job.id).explicit_json is None
    assert (settings["wall_loops"], settings["sparse_infill_density"]) == (4, 25)
    store.update_job(job.id, status="slicing")
    with pytest.raises(JobBusy):
        await service.reset_settings(job.id)
    store.close()


async def test_reset_button_takes_a_goal_place_with_16_slots(tmp_path):
    service, store, notifier = job_service(tmp_path, EvalSlicer())
    trays = []
    for number in range(1, 17):
        ams, slot = divmod(number - 1, 4)
        trays.append(Tray(ams, slot, "PETG", "FFFFFFFF", None))
        spool = store.add_spool("Elegoo", "PETG", f"цвет{number}", "#FFFFFF", PRESET, 550.0, 1000.0)
        store.map_slot(ams, slot, spool)
    service._state = replace(PrinterState.empty(), trays=tuple(trays))
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    store.update_job(job.id, explicit_json=json.dumps({"wall_loops": 4}))
    await service.propose(job.id, slot=16)
    await drain(service)
    ids = notifier.button_ids(-1)
    assert len(ids) == 24 and f"job:{job.id}:reset" in ids and f"job:{job.id}:slot:16" in ids
    goals = [i for i in ids if ":goal:" in i]
    assert len(goals) == 7 and f"job:{job.id}:goal:strength" in goals  # the current goal stays
    # After an evaluation the variant row replaces the goal rows, the reset button stays.
    await service.evaluate(job.id)
    await drain(service)
    ids = notifier.button_ids(-1)
    assert len(ids) <= 24 and f"job:{job.id}:reset" in ids and not any(":goal:" in i for i in ids)
    assert sum(":variant:" in i for i in ids) == 6
    store.close()


# -- phase 3: prepare, confirm and start a print -------------------------------------------

MD5_1 = "DD49CB18BFA49DB2DCDC78948AEFBA81"  # Bambu Studio writes it in upper case
MD5_2 = "0123456789ABCDEF0123456789ABCDEF"
CA_NAME = "ca.pem"
GO_TEXT = "Стол чистый, печатать"
UPLOADING = "⏳ Загружаю на принтер…"


def _slice_info(plates) -> str:
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>"]
    for idx, secs, filaments in plates:
        parts += ["  <plate>", f'    <metadata key="index" value="{idx}"/>', f'    <metadata key="prediction" value="{secs}"/>']
        for fid, kind, grams in filaments:
            parts.append(f'    <filament id="{fid}" type="{kind}" color="#FFFFFF" used_m="1.7" used_g="{grams}"/>')
        parts.append("  </plate>")
    parts.append("</config>")
    return "\n".join(parts)


PART_PLATES = ((1, 6000, (("1", "PETG", "14.0"),)),)
KIT_PLATES = ((1, 6000, (("1", "PETG", "14.0"),)), (2, 1200, (("1", "PETG", "5.0"),)))


def sliced_bytes(plates=PART_PLATES) -> bytes:
    """A sliced file shaped like slice-agent output (as in tests/test_printgate.py)."""
    settings = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "printer_model": "Bambu Lab P2S",
                "nozzle_diameter": ["0.4"]}
    md5 = {1: MD5_1, 2: MD5_2}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Metadata/slice_info.config", _slice_info(plates))
        z.writestr("Metadata/project_settings.config", json.dumps(settings))
        for idx, _, _ in plates:
            z.writestr(f"Metadata/plate_{idx}.gcode", f"; plate {idx}\nG1 X0\n")
            z.writestr(f"Metadata/plate_{idx}.gcode.md5", md5[idx] + "\n")
    return buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PrintSlicer(FakeSlicer):
    """Serves one sliced file. Never a network call."""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.data = data
        self.fetched: list[tuple[str, Path]] = []
        self.error: Exception | None = None

    async def fetch_file(self, name, dest, max_bytes=50 * 2**20):
        self.fetched.append((name, dest))
        if self.error is not None:
            raise self.error
        dest.write_bytes(self.data)
        return sha(self.data)


class PrintLink(FakeLink):
    """A printer that answers a pushall with ``printer`` and a project_file with ``answer``."""

    def __init__(self, on_report, on_status) -> None:
        super().__init__(on_report, on_status)
        self.printer: dict | None = None
        self.projects: list[dict] = []
        self.answer: str | None = "RUNNING"
        self.refuse = False
        self.after_send: Exception | None = None  # raised once the project_file is out
        self.echo = False  # answer a project_file with its echo first, as the printer does
        self.finish_push = False  # then a status push still in FINISH naming the new job (2026-12-06)
        self.events: list[str] = []

    def request_full_report(self) -> None:
        super().request_full_report()
        if self.printer is not None:
            self.on_report(copy.deepcopy(self.printer))

    def pause(self) -> None:
        if self.refuse:
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        self.events.append("pause")

    def set_speed(self, level: int) -> dict:
        if self.refuse:
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        from bambu_mcp.printer.link import speed_setting

        payload = speed_setting(level)  # ValueError out of range, as the real link
        self.events.append(f"speed:{level}")
        return payload

    def set_bed_temp(self, target: int) -> dict:
        if self.refuse:
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        from bambu_mcp.printer.link import bed_temp_setting

        payload = bed_temp_setting(target)  # ValueError out of range, as the real link
        self.events.append(f"bed:{target}")
        return payload

    def resume(self) -> None:
        if self.refuse:
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        self.events.append("resume")

    def stop_print(self) -> None:
        if self.refuse:
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        self.events.append("stop")
        if self.after_send is not None:
            raise self.after_send

    def start_project(self, **fields) -> None:
        if self.refuse:
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        self.events.append("project_file")
        self.projects.append(fields)
        if self.echo:
            self.on_report({"print": {
                "command": "project_file", "sequence_id": "1", "result": "success", "param": "Metadata/plate_1.gcode",
                "subtask_name": fields["subtask_name"], "task_id": fields["task_id"],
            }})
        if self.finish_push:
            self.on_report({"print": {
                "command": "push_status", "gcode_state": "FINISH",
                "task_id": fields["task_id"], "subtask_name": fields["subtask_name"],
            }})
        if self.answer is not None:
            self.on_report({"print": {
                "gcode_state": self.answer, "task_id": fields["task_id"], "subtask_name": fields["subtask_name"],
                "mc_percent": 0, "layer_num": 0, "total_layer_num": 50,
            }})
        if self.after_send is not None:
            raise self.after_send


class FakeUploader:
    """``ftps.upload`` stand-in, called in a worker thread."""

    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.calls: list[dict] = []
        self.error: Exception | None = None
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def __call__(self, host, serial, access_code, ca_file, local, remote_name) -> None:
        self.entered.set()
        if self.gate is not None:
            assert self.gate.wait(5)
        self.events.append("upload")
        self.calls.append({
            "host": host, "serial": serial, "access_code": access_code, "ca_file": ca_file,
            "remote": remote_name, "sha": sha(Path(local).read_bytes()),
        })
        if self.error is not None:
            raise self.error


def idle_printer() -> dict:
    payload = report("pushall_idle")  # one AMS unit: slot 1 white PETG
    payload["print"].update(gcode_state="IDLE", sdcard=True, subtask_name="", task_id="0")
    return payload


def sliced_job(store: Store, settings: Settings, data: bytes, spool: int, *, kit: bool = False, **result):
    job = add_job(store, settings, kind="kit") if kit else add_job(store, settings)
    name = f"{slug(job.name)}-{job.id}-{'kit' if kit else 'p1'}.gcode.3mf"
    plates = [{"index": 1, "minutes": 100.0, "grams": {"PETG": 14.0}}]
    if kit:
        plates.append({"index": 2, "minutes": 20.0, "grams": {"PETG": 5.0}})
    body = {
        "plates": plates,
        "slot": {"ams": 0, "slot": 0, "spool_id": spool, "tray_type": "PETG", "color": "белый", "warning": None},
        "material": "PETG", "plate_type": "Textured PEI Plate", "nozzle": "0.4", "file_sha256": sha(data),
        **result,
    }
    store.update_job(job.id, status="sliced", sliced_file=name, result_json=json.dumps(body, ensure_ascii=False))
    return store.job(job.id)


async def connect_printer(harness, printer: dict) -> PrintLink:
    link = harness.links[-1]
    link.printer = printer
    link.events = harness.events
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(printer)
    return link


async def print_harness(harness, *, kit: bool = False, watch_s: float = 2.0, plates=None):
    data = sliced_bytes(plates or (KIT_PLATES if kit else PART_PLATES))
    tmp = harness.settings.data_dir
    harness.events = []
    harness.slicer, harness.waker = PrintSlicer(data), FakeWaker()
    harness.uploader = FakeUploader(harness.events)
    harness.link_class = PrintLink
    harness.settings = Settings(data_dir=tmp, ca_file=tmp / CA_NAME, power_w={"PLA": 200.0, "PETG": 230.0})
    harness.service_kwargs = {"uploader": harness.uploader, "watch_s": watch_s, "report_wait_s": 1.0}
    service = await harness.start()
    printer = idle_printer()
    await connect_printer(harness, printer)
    spool = add_spool(harness.store)
    job = sliced_job(harness.store, harness.settings, data, spool, kit=kit)
    harness.data, harness.spool = data, spool
    return service, job, printer


def confirmations(store: Store) -> int:
    return store._conn().execute("SELECT COUNT(*) FROM confirmations").fetchone()[0]


async def press(harness, button: str, message_id: str = "m1") -> None:
    harness.seq = getattr(harness, "seq", 0) + 1
    await harness.notifier.press_queue.put(Press(harness.seq, message_id, button, T0))


async def pressed_to_the_end(harness, cid: str) -> str:
    await until(lambda: harness.store.confirmation(cid).outcome is not None, timeout=5)
    await until(lambda: harness.store.outbox_count() == 0)
    return harness.store.confirmation(cid).outcome


def plain(rows) -> list[list[tuple[str, str]]]:
    return [[(b.id, b.text) for b in row] for row in rows]


async def test_prepare_sends_confirmation_and_starts_nothing(harness):
    service, job, _printer = await print_harness(harness)
    link = harness.links[-1]
    reports = link.full_reports

    result = await service.prepare_print(job.id)

    assert isinstance(result, PrepareResult)
    cid = result.confirm_id
    assert len(cid) == 32 and int(cid, 16) >= 0
    assert result.warnings == []
    await until(lambda: harness.store.outbox_count() == 0)
    (message,) = harness.notifier.sent
    assert message["text"] == result.text
    assert "lamp-arm" in result.text and "Textured PEI Plate" in result.text and "слот 1" in result.text
    assert "—" not in result.text and ";" not in result.text
    assert plain(message["buttons"]) == [[(f"start:{cid}:go", GO_TEXT), (f"start:{cid}:cancel", "Отмена")]]
    conf = harness.store.confirmation(cid)
    assert (conf.kind, conf.state, conf.job_id, conf.plate, conf.outcome) == ("start", "pending", job.id, 1, None)
    assert conf.expires_at - conf.created_at == 600
    assert conf.created_at == harness.clock().timestamp()
    assert conf.gate_hash == gate_hash(
        sha(harness.data), 1, 0, 0, SECRETS.serial, "0.4", "Textured PEI Plate", spools={0: harness.spool}
    )
    cache = harness.settings.data_dir / "print-cache"
    assert harness.slicer.fetched == [(job.sliced_file, cache / job.sliced_file)]
    assert (cache / job.sliced_file).read_bytes() == harness.data
    assert harness.waker.budgets == [120]
    assert link.full_reports == reports + 1  # the checks ran on a fresh report
    assert link.projects == [] and harness.uploader.calls == []


async def test_upload_to_printer_checks_uploads_and_starts_nothing(harness):
    service, job, printer = await print_harness(harness)
    link = harness.links[-1]

    result = await service.upload_to_printer(job.id)

    assert result["file"] == job.sliced_file and result["warnings"] == []
    assert result["minutes"] > 0 and result["grams"] > 0
    (upload,) = harness.uploader.calls
    assert (upload["remote"], upload["sha"]) == (job.sliced_file, sha(harness.data))
    assert link.projects == [] and confirmations(harness.store) == 0

    await running(harness, printer)
    with pytest.raises(PrintRefused):
        await service.upload_to_printer(job.id)
    assert len(harness.uploader.calls) == 1


async def test_upload_to_printer_refuses_while_a_start_runs(harness):
    service, job, _printer = await print_harness(harness)
    await service._start_lock.acquire()  # a start press is uploading
    try:
        with pytest.raises(PrintRefused) as info:
            await service.upload_to_printer(job.id)
    finally:
        service._start_lock.release()
    assert "start" in str(info.value) and harness.uploader.calls == []


async def test_a_start_press_waits_out_upload_to_printer(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    harness.uploader.gate = threading.Event()
    upload = asyncio.create_task(service.upload_to_printer(job.id))
    await until(lambda: harness.uploader.entered.is_set())

    await press(harness, f"start:{cid}:go")  # while upload_to_printer writes the same file
    await until(lambda: len(harness.notifier.edits) == 1)
    assert harness.notifier.edits[0] == ("m1", "⏳ Уже запускаю печать")
    harness.uploader.gate.set()
    await upload
    assert len(harness.uploader.calls) == 1 and harness.links[-1].projects == []
    assert harness.store.confirmation(cid).state == "pending"  # the owner can press it again
    assert not service._start_lock.locked()


async def test_print_confirmation_shows_breakdown(harness):
    service, job, _printer = await print_harness(harness)
    result = await service.prepare_print(job.id)
    lines = result.text.split("\n")
    start = lines.index("🧵 пластик 7.70 грн (14 г × 550 грн/кг)")
    assert lines[start:start + 4] == [
        "🧵 пластик 7.70 грн (14 г × 550 грн/кг)",
        "⚡ свет 1.87 грн (0.43 кВт·ч × 4.32)",
        "🛠 амортизация: не задана",
        "💰 итого 9.57 грн",
    ]
    assert lines[-1].startswith("Проверить стол не удалось: нет снимка пустого стола")  # no reference here


async def test_prepare_refused_lists_reasons_and_sends_nothing(harness):
    service, job, printer = await print_harness(harness)
    printer["print"].update(gcode_state="RUNNING", sdcard=False)  # the next pushall says so
    with pytest.raises(PrintRefused) as info:
        await service.prepare_print(job.id)
    lines = info.value.lines
    assert len(lines) == 2 and "занят" in lines[0] and "флешки" in lines[1]
    assert "занят" in str(info.value)  # Claude sees the same reasons
    await until(lambda: harness.store.outbox_count() == 0)  # the phase 1 "started" news only
    assert confirmations(harness.store) == 0
    # only the running print's own control buttons, no start button
    assert not any(b.id.startswith("start:") for m in harness.notifier.sent for row in m["buttons"] for b in row)
    assert not any("Печатать" in m["text"] for m in harness.notifier.sent)
    assert harness.links[-1].projects == [] and harness.uploader.calls == []


@pytest.mark.parametrize("case", ["not_sliced", "tls_pin", "no_ca_file", "kit_plate_missing", "part_plate_2"])
async def test_prepare_refuses_before_waking_the_pc(harness, case):
    service, job, _printer = await print_harness(harness, kit=case == "kit_plate_missing")
    plate = 1
    if case == "not_sliced":
        harness.store.update_job(job.id, status="slice_failed")
    elif case == "tls_pin":
        service._settings = replace(service._settings, tls_mode="pin", cert_sha256="ab" * 32)
    elif case == "no_ca_file":
        service._settings = replace(service._settings, ca_file=None)
    else:
        plate = 3 if case == "kit_plate_missing" else 2
    with pytest.raises((PrintRefused, ValueError)) as info:
        await service.prepare_print(job.id, plate)
    if case in ("tls_pin", "no_ca_file"):
        assert isinstance(info.value, PrintRefused)
        assert "tls_mode" in str(info.value) and "ca_file" in str(info.value)  # English, for Claude
        assert "TLS" in info.value.lines[0]  # Russian, for Telegram
    if case == "not_sliced":
        assert isinstance(info.value, PrintRefused) and "не нарезано" in info.value.lines[0]
    assert harness.waker.budgets == [] and harness.slicer.fetched == []
    assert confirmations(harness.store) == 0 and harness.store.outbox_count() == 0


async def test_press_starts_once_then_started_message(harness):
    service, job, _printer = await print_harness(harness)
    link = harness.links[-1]
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)

    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"

    assert harness.notifier.edits[0] == ("m1", UPLOADING)
    assert harness.store.confirmation(cid).state == "used"
    assert harness.events == ["upload", "project_file"]
    (upload,) = harness.uploader.calls
    assert upload == {
        "host": SECRETS.host, "serial": SECRETS.serial, "access_code": SECRETS.access_code,
        "ca_file": harness.settings.data_dir / CA_NAME, "remote": job.sliced_file, "sha": sha(harness.data),
    }
    (project,) = link.projects
    task_id = project["task_id"]
    assert task_id.isascii() and task_id.isdigit() and task_id != "0"
    assert project == {
        "file": job.sliced_file, "plate": 1, "md5": MD5_1.lower(),
        "subtask_name": job.sliced_file.removesuffix(".gcode.3mf"), "task_id": task_id, "ams": 0, "slot": 0,
    }
    started = [m for m in harness.notifier.sent if "Печать началась" in m["text"]]
    assert len(started) == 1
    assert plain(started[0]["buttons"])[0] == [(f"pause:{task_id}", "⏸ Пауза"), (f"stop:ask:{task_id}", "Остановить…")]


async def test_a_start_after_a_finished_print_is_announced_once(harness):
    # 2026-11-28: from FINISH, the echo of project_file (new name and task id) came before
    # PREPARE, so the start was held a report and the fallback message went out as well.
    service, job, printer = await print_harness(harness)
    printer["print"].update(gcode_state="FINISH", subtask_name="last-job-1-p1", task_id="1795858419")
    link = harness.links[-1]
    link.echo, link.answer = True, "PREPARE"
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)

    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"

    task_id = link.projects[0]["task_id"]
    name = link.projects[0]["subtask_name"]
    await harness.feed_report({"print": {
        "command": "push_status", "gcode_state": "RUNNING", "subtask_name": name, "task_id": task_id,
        "mc_percent": 0, "layer_num": 0, "total_layer_num": 50,
    }})
    await until(lambda: harness.store.outbox_count() == 0)
    started = [m for m in harness.notifier.sent if "Печать началась" in m["text"]]
    assert len(started) == 1
    assert plain(started[0]["buttons"])[0] == [(f"pause:{task_id}", "⏸ Пауза"), (f"stop:ask:{task_id}", "Остановить…")]


async def test_a_new_job_named_in_a_finish_push_is_announced_once(harness):
    # 2026-12-06, job 58: a status push still in FINISH already named the new job, then PREPARE came.
    # The detector held the start a report, so the press fallback announced it and the event did too.
    service, job, printer = await print_harness(harness)
    printer["print"].update(gcode_state="FINISH", subtask_name="last-job-1-p1", task_id="1795858419")
    link = harness.links[-1]
    link.finish_push, link.answer = True, "PREPARE"
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)

    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"

    task_id = link.projects[0]["task_id"]
    name = link.projects[0]["subtask_name"]
    await harness.feed_report({"print": {
        "command": "push_status", "gcode_state": "RUNNING", "subtask_name": name, "task_id": task_id,
        "mc_percent": 0, "layer_num": 0, "total_layer_num": 50,
    }})
    await until(lambda: harness.store.outbox_count() == 0)
    started = [m for m in harness.notifier.sent if "Печать началась" in m["text"]]
    assert len(started) == 1
    assert plain(started[0]["buttons"])[0] == [(f"pause:{task_id}", "⏸ Пауза"), (f"stop:ask:{task_id}", "Остановить…")]


async def test_double_press_and_restart_replay_start_once(harness):
    service, job, printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    harness.uploader.gate = threading.Event()

    await press(harness, f"start:{cid}:go")
    await until(lambda: harness.uploader.entered.is_set())
    await press(harness, f"start:{cid}:go")  # while the first one uploads
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.notifier.edits[1] == ("m1", "⏳ Уже запускаю печать")
    harness.uploader.gate.set()
    assert await pressed_to_the_end(harness, cid) == "started"

    await press(harness, f"start:{cid}:go")  # after it started
    await until(lambda: len(harness.notifier.edits) == 3)
    assert "уже нажата" in harness.notifier.edits[2][1]

    (project,) = harness.links[-1].projects
    await harness.stop()
    await harness.start()
    printer["print"].update(gcode_state="RUNNING", task_id=project["task_id"], subtask_name=project["subtask_name"])
    await connect_printer(harness, printer)
    await press(harness, f"start:{cid}:go")  # the add-in replays the press after the restart
    await until(lambda: len(harness.notifier.edits) == 4)
    assert "уже нажата" in harness.notifier.edits[3][1]
    assert sum(len(link.projects) for link in harness.links) == 1
    assert len(harness.uploader.calls) == 1
    assert harness.store.confirmation(cid).outcome == "started"


@pytest.mark.parametrize("change", ["printer_busy", "plate_type", "cached_file"])
async def test_press_after_state_changed_refuses(harness, change):
    service, job, printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    if change == "printer_busy":  # the owner started another print from Bambu Studio
        printer["print"].update(gcode_state="RUNNING", subtask_name="other", task_id="555")
        await harness.feed_report(printer)
        expected = "занят"
    elif change == "plate_type":  # sliced again for another plate
        result = json.loads(job.result_json)
        result["plate_type"] = "Smooth PEI Plate"
        harness.store.update_job(job.id, result_json=json.dumps(result))
        expected = "изменилось"
    else:
        (harness.settings.data_dir / "print-cache" / job.sliced_file).write_bytes(b"something else")
        expected = "изменился"
    sent = len(harness.notifier.sent)

    await press(harness, f"start:{cid}:go")
    outcome = await pressed_to_the_end(harness, cid)

    assert outcome.startswith("refused:")
    assert harness.store.confirmation(cid).state == "used"
    assert harness.uploader.calls == [] and harness.links[-1].projects == []
    (refusal,) = harness.notifier.sent[sent:]
    assert "не запущена" in refusal["text"] and expected in refusal["text"]
    assert "—" not in refusal["text"] and ";" not in refusal["text"]
    await press(harness, f"start:{cid}:go")  # the confirmation stays used
    await until(lambda: len(harness.notifier.edits) == 2)
    assert "уже нажата" in harness.notifier.edits[1][1]
    assert harness.uploader.calls == [] and harness.links[-1].projects == []


async def test_press_after_expiry_refuses(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    harness.clock.advance(minutes=10)  # valid for 10 minutes, so this moment is too late
    await press(harness, f"start:{cid}:go")
    await until(lambda: harness.notifier.edits)
    assert "истекло" in harness.notifier.edits[0][1]
    assert harness.store.confirmation(cid).state == "expired"
    assert harness.uploader.calls == [] and harness.links[-1].projects == []


async def test_unconfirmed_tells_owner_and_never_resends(harness):
    service, job, printer = await print_harness(harness, watch_s=0.3)
    link = harness.links[-1]
    link.answer = None  # the printer stays silent about our task
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "unconfirmed"

    (project,) = link.projects
    unconfirmed = harness.notifier.sent[-1]["text"]
    assert "не подтвердил" in unconfirmed and "IDLE" in unconfirmed and "повторно" in unconfirmed
    assert "—" not in unconfirmed and ";" not in unconfirmed

    # A later report of our task is still a print of the job.
    printer["print"].update(gcode_state="RUNNING", task_id=project["task_id"], subtask_name=project["subtask_name"])
    await harness.feed_report(printer)
    (row,) = harness.store.history(None, 10)
    assert (row.source, row.job_id) == ("job", job.id)
    await press(harness, f"start:{cid}:go")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert len(link.projects) == 1 and len(harness.uploader.calls) == 1
    assert harness.store.confirmation(cid).outcome == "unconfirmed"


async def test_press_answers_when_the_upload_or_the_send_fails(harness):
    service, job, _printer = await print_harness(harness)
    link = harness.links[-1]
    harness.uploader.error = UploadError(
        "printer cannot store the file (553): no USB storage in the printer?",
        "принтер не может сохранить файл, вставлена ли флешка?",
    )
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "refused:upload"
    assert link.projects == []
    refusal = harness.notifier.sent[-1]["text"]
    assert "не загрузился" in refusal and "флешка" in refusal and "USB storage" not in refusal

    harness.uploader.error = None
    link.refuse = True
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "refused:not_connected"
    assert link.projects == []
    assert "не на связи" in harness.notifier.sent[-1]["text"]


async def test_cancel(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:cancel")
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m1", "Печать отменена")]
    conf = harness.store.confirmation(cid)
    assert (conf.state, conf.outcome) == ("cancelled", "cancelled")
    await press(harness, f"start:{cid}:go")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert "отменена" in harness.notifier.edits[1][1]
    assert harness.uploader.calls == [] and harness.links[-1].projects == []


async def test_malformed_start_buttons_are_ignored(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    for button in (f"start:{cid}:resume", f"start:{cid.upper()}:go", f"start:{cid}", "start::go", f"start:{cid}:go:1"):
        await press(harness, button)
    await press(harness, f"job:{job.id}:change", "m9")  # handled after the ones above
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m9", CHANGE_TEXT)]
    assert harness.store.confirmation(cid).state == "pending"


async def test_part_print_button_prepares_plate_one(harness):
    _service, job, _printer = await print_harness(harness)
    await press(harness, f"job:{job.id}:print", "m5")
    await until(lambda: any(b.id.startswith("start:") for m in harness.notifier.sent for row in m["buttons"] for b in row))
    (message,) = harness.notifier.sent
    cid = message["buttons"][0][0].id.split(":")[1]
    assert harness.store.confirmation(cid).plate == 1
    assert harness.notifier.edits == []  # the sliced summary stays as it was


async def test_kit_print_button_asks_for_plate(harness):
    _service, job, _printer = await print_harness(harness, kit=True)
    await press(harness, f"job:{job.id}:print", "m5")
    await until(lambda: harness.notifier.sent)
    (question,) = harness.notifier.sent
    assert "desk-kit" in question["text"]
    assert [b.id for row in question["buttons"] for b in row] == [f"job:{job.id}:print:1", f"job:{job.id}:print:2"]
    assert harness.slicer.fetched == []  # nothing prepared before the owner picks a plate

    await press(harness, f"job:{job.id}:print:2", "m6")
    await until(lambda: len(harness.notifier.sent) == 2)
    confirmation = harness.notifier.sent[1]
    cid = confirmation["buttons"][0][0].id.split(":")[1]
    assert harness.store.confirmation(cid).plate == 2
    assert "пластина 2" in confirmation["text"]
    assert harness.notifier.edits[0][0] == "m6"

    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"
    (project,) = harness.links[-1].projects
    assert (project["plate"], project["md5"]) == (2, MD5_2.lower())


async def test_one_plate_kit_print_button_asks_nothing(harness):
    _service, job, _printer = await print_harness(harness, kit=True, plates=PART_PLATES)
    result = json.loads(job.result_json)
    result["plates"] = result["plates"][:1]
    harness.store._conn().execute("UPDATE jobs SET result_json = ? WHERE id = ?", (json.dumps(result), job.id))
    harness.store._conn().commit()
    await press(harness, f"job:{job.id}:print", "m5")
    await until(lambda: any(b.id.startswith("start:") for m in harness.notifier.sent for row in m["buttons"] for b in row))
    (confirmation,) = harness.notifier.sent  # straight to the confirmation, no plate question
    cid = confirmation["buttons"][0][0].id.split(":")[1]
    assert harness.store.confirmation(cid).plate == 1


@pytest.mark.parametrize(
    ("result", "text"),
    [(False, "не проснулся"), (WakeError("unreachable", "the gateway did not answer"), "шлюз не ответил")],
)
async def test_pc_asleep_wake_fails_no_confirmation(harness, result, text):
    service, job, _printer = await print_harness(harness)
    harness.waker.result = result
    with pytest.raises(PrintRefused) as info:
        await service.prepare_print(job.id)
    assert text in info.value.lines[0]
    assert harness.slicer.fetched == []
    assert confirmations(harness.store) == 0 and harness.store.outbox_count() == 0

    await press(harness, f"job:{job.id}:print", "m5")  # the same from the button
    await until(lambda: harness.notifier.sent)
    (message,) = harness.notifier.sent
    assert "не подготовлена" in message["text"] and text in message["text"] and message["buttons"] == []
    assert confirmations(harness.store) == 0


async def test_started_print_matched_by_journal(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"
    (row,) = harness.store.history(None, 10)
    assert (row.source, row.job_id, row.plate, row.spool_id) == ("job", job.id, 1, harness.spool)
    assert row.grams == pytest.approx(14.0)
    assert harness.store.spools()[0].remaining_g == pytest.approx(986.0)


VERSION_REPORT = {"info": {"command": "get_version", "module": [{"name": "ota", "sw_ver": "01.03.00.00"}]}}


async def start_print(harness, service, job) -> None:
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"


async def test_a_start_is_bound_to_the_spool_the_owner_confirmed(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    add_spool(harness.store)  # another PETG spool mapped to the same slot since
    await press(harness, f"start:{cid}:go")
    assert (await pressed_to_the_end(harness, cid)).startswith("refused:")
    assert "project_file" not in harness.events


async def test_a_start_with_a_warning_the_owner_did_not_see_is_refused(harness):
    service, job, printer = await print_harness(harness)
    result = await service.prepare_print(job.id)
    assert not any("Цвет" in w for w in result.warnings)
    harness.store.update_spool(harness.spool, color_name="красный", color_hex="#FF0000")  # the owner corrected it
    printer["print"]["ams"]["ams"][0]["tray"][0]["tray_color"] = "FF0000FF"
    await harness.feed_report(printer)
    await press(harness, f"start:{result.confirm_id}:go")
    assert (await pressed_to_the_end(harness, result.confirm_id)) == "refused:warnings"
    assert "project_file" not in harness.events
    assert any("Цвет" in m["text"] and "не запущена" in m["text"] for m in harness.notifier.sent)


async def test_start_records_flags_and_firmware(harness):
    service, job, _printer = await print_harness(harness)
    await harness.feed_report(VERSION_REPORT)
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    assert row.firmware == "01.03.00.00"
    assert json.loads(row.start_flags) == harness.settings.profile.print_flags


async def test_start_without_firmware_records_null(harness):
    service, job, _printer = await print_harness(harness)
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    assert row.firmware is None
    assert json.loads(row.start_flags) == harness.settings.profile.print_flags


def _task_stamp(task_id: str) -> str:
    return "task:" + datetime.fromtimestamp(int(task_id), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def test_our_print_takes_its_start_time_from_its_task_id(harness):
    """The service's task id is the start's epoch second: the printer's own report carries the start."""
    service, job, _printer = await print_harness(harness)
    await start_print(harness, service, job)
    task_id = harness.links[-1].projects[-1]["task_id"]
    assert service.state.gcode_start_time == _task_stamp(task_id)
    (row,) = harness.store.history(None, 10)
    assert row.identity == (row.identity[0], task_id, _task_stamp(task_id))


async def test_restart_mid_print_of_ours_keeps_the_identity_from_the_report_alone(harness, monkeypatch):
    service, job, printer = await print_harness(harness)
    await start_print(harness, service, job)
    project = harness.links[-1].projects[-1]
    await harness.stop()

    def no_lookup(self, state):
        raise AssertionError("our print needs no open-row lookup")

    monkeypatch.setattr(service_module.Service, "_open_start", no_lookup)
    printer["print"].update(gcode_state="RUNNING", task_id=project["task_id"], subtask_name=project["subtask_name"])
    service = await harness.start()
    await connect_printer(harness, printer)
    await harness.feed_report(printer)
    assert service.state.gcode_start_time == _task_stamp(project["task_id"])
    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert sum(h.startswith("▶️ Печать") for h in heads) == 1
    assert len(harness.store.history(None, 10)) == 1 and len(harness.store.open_prints()) == 1


async def test_a_studio_print_with_a_cloud_task_id_is_stamped_by_the_service(harness):
    """A 10-digit task id the service did not issue (Bambu cloud, Studio) is no start time."""
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id="1473955007", name="studio-part")
    assert service.state.gcode_start_time.startswith("svc:")
    assert row_of(harness.store, "studio-part", "1473955007").identity[2].startswith("svc:")


def _set_result(harness, job, **extra):
    result = json.loads(harness.store.job(job.id).result_json)
    harness.store.update_job(job.id, result_json=json.dumps({**result, **extra}))


async def test_start_records_the_printed_slice_and_a_reslice_does_not_change_the_passport(harness):
    service, job, _printer = await print_harness(harness)
    _set_result(harness, job, slicer_version="02.08.02.61", process_set="bmcp-process",
                filament_presets=[{"index": 1, "name": "BMCP PETG"}], lint={"1": {"layers": 5}})
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    snap = json.loads(row.slice_json)
    assert snap["plate"] == 1 and snap["lint"] == {"layers": 5} and snap["slicer_version"] == "02.08.02.61"
    assert snap["file_sha256"] == job.file_sha256 and snap["nozzle"] == "0.4"
    assert {"settings", "explicit", "named_set", "plate_type"} <= set(snap)
    before = passport(harness.store, row.id)
    _set_result(harness, job, slicer_version="99.0", filament_presets=[{"index": 1, "name": "NEW"}],
                lint={"1": {"layers": 99}})
    after = passport(harness.store, row.id)
    assert after == before and after["slice_source"] == "print"
    assert after["slicer"]["version"] == "02.08.02.61" and after["lint"] == {"layers": 5}


async def test_kit_print_snapshot_holds_only_its_plates_lint(harness):
    service, job, _printer = await print_harness(harness, kit=True)
    _set_result(harness, job, lint={"1": {"layers": 5}, "2": {"layers": 7}})
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    assert json.loads(row.slice_json)["lint"] == {"layers": 5}
    assert passport(harness.store, row.id)["lint"] == {"layers": 5}


async def test_kit_print_started_on_plate_two_snapshots_plate_two(harness):
    service, job, _printer = await print_harness(harness, kit=True)
    _set_result(harness, job, lint={"1": {"layers": 5}, "2": {"layers": 7}})
    cid = (await service.prepare_print(job.id, plate=2)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "started"
    (row,) = harness.store.history(None, 10)
    snap = json.loads(row.slice_json)
    assert snap["plate"] == 2 and snap["lint"] == {"layers": 7}


async def test_kit_print_with_an_unknown_plate_has_no_lint_until_the_journal_learns_it(harness):
    service, job, _printer = await print_harness(harness, kit=True)
    _set_result(harness, job, lint={"1": {"layers": 5}, "2": {"layers": 7}})
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    harness.store.set_print_fields(row.id, plate=None)  # the printer never said which plate
    snap = service._slice_snapshot(row.id)  # no plate from the printer, none sent known
    harness.store.set_print_fields(row.id, slice_json=json.dumps(snap))
    row = harness.store.print_by_id(row.id)
    assert snap["plate"] is None and snap["lint"] is None and snap["nozzle"] == "0.4"
    assert passport(harness.store, row.id)["lint"] is None
    service._journal._fill_snapshot_plate(row, harness.store.job(job.id), 2)  # learnt at the end
    snap = json.loads(harness.store.print_by_id(row.id).slice_json)
    assert snap["plate"] == 2 and snap["lint"] == {"layers": 7}


async def test_start_survives_a_failing_snapshot_and_keeps_the_flags(harness, monkeypatch):
    service, job, _printer = await print_harness(harness)
    real = harness.store.set_print_fields

    def failing(print_id, **fields):
        if "slice_json" in fields:
            raise RuntimeError("disk")
        return real(print_id, **fields)

    monkeypatch.setattr(harness.store, "set_print_fields", failing)
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    assert row.slice_json is None and json.loads(row.start_flags) == harness.settings.profile.print_flags


async def test_start_survives_a_failing_passport_write(harness, monkeypatch):
    service, job, _printer = await print_harness(harness)
    real = harness.store.set_print_fields

    def failing(print_id, **fields):
        if "start_flags" in fields or "firmware" in fields:
            raise RuntimeError("disk")
        return real(print_id, **fields)

    monkeypatch.setattr(harness.store, "set_print_fields", failing)
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    assert (row.source, row.job_id) == ("job", job.id)
    assert (row.firmware, row.start_flags) == (None, None)


async def test_print_cache_keeps_twenty_files_and_a_pending_ones(harness):
    service, job, _printer = await print_harness(harness)
    cache = harness.settings.data_dir / "print-cache"
    cache.mkdir()
    names = [f"m{i:02d}-{i}-p1.gcode.3mf" for i in range(25)]
    for age, name in enumerate(names):
        (cache / name).write_bytes(b"old")
        stamp = T0.timestamp() - 1000 * (age + 1)
        os.utime(cache / name, (stamp, stamp))
    (cache / ".a-1-p1.gcode.3mf.0011223344556677.part").write_bytes(b"partial")
    harness.store.add_confirmation(
        None, "start", job_id=job.id, plate=1, gate_hash="0" * 64,
        payload_json=json.dumps({"file": names[-1], "plate": 1}), now=T0.timestamp(),
    )
    await service.prepare_print(job.id)
    assert sorted(p.name for p in cache.iterdir()) == sorted(
        [job.sliced_file, *names[:19], names[-1], ".a-1-p1.gcode.3mf.0011223344556677.part"]
    )


async def test_slice_keeps_the_sliced_file_on_the_server(tmp_path):
    data = sliced_bytes(PART_PLATES)
    slicer = PrintSlicer(data)
    slicer.outcomes = [replace(ok(), sha256=sha(data))]
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert job.status == "sliced"
    kept = service._settings.data_dir / "print-cache" / job.sliced_file
    assert kept.read_bytes() == data
    assert sliced_on_server(service._settings, job)
    store.close()


async def test_keeping_the_sliced_file_fails_quietly(tmp_path):
    data = sliced_bytes(PART_PLATES)
    slicer = PrintSlicer(data)
    slicer.outcomes = [replace(ok(), sha256=sha(data))]
    slicer.error = FetchError("gone", "ПК не отдал нарезанный файл")
    service, store, notifier = job_service(tmp_path, slicer)
    add_spool(store)
    stale = service._settings.data_dir / "print-cache" / ok().file
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"the previous slice")
    job = await service.slice_job(add_job(store, service._settings).id)
    assert not stale.exists()
    assert job.status == "sliced"
    assert not sliced_on_server(service._settings, job)
    store.close()


async def test_keeping_refuses_a_file_with_another_sha(tmp_path):
    data = sliced_bytes(PART_PLATES)
    slicer = PrintSlicer(data)
    slicer.outcomes = [replace(ok(), sha256="ab" * 32)]
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert not (service._settings.data_dir / "print-cache" / job.sliced_file).exists()
    store.close()


async def test_prepare_uses_the_kept_file_without_waking_the_pc(harness):
    service, job, _printer = await print_harness(harness)
    cache = harness.settings.data_dir / "print-cache"
    cache.mkdir()
    (cache / job.sliced_file).write_bytes(harness.data)
    harness.slicer.error = AssertionError("the PC must not be asked")
    result = await service.prepare_print(job.id)
    assert result.confirm_id
    assert harness.waker.budgets == [] and harness.slicer.fetched == []


async def test_prepare_wakes_the_pc_when_the_kept_file_differs(harness):
    service, job, _printer = await print_harness(harness)
    cache = harness.settings.data_dir / "print-cache"
    cache.mkdir()
    (cache / job.sliced_file).write_bytes(b"another file")
    await service.prepare_print(job.id)
    assert harness.waker.budgets and harness.slicer.fetched
    assert (cache / job.sliced_file).read_bytes() == harness.data


async def test_sliced_summary_has_a_print_button(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert plain(notifier.sent[0]["buttons"]) == [[(f"job:{job.id}:print", "Печатать…")]]
    store.close()


async def test_long_summary_puts_the_print_button_on_the_text(tmp_path):
    raw = long_kit(30)
    plates = tuple({"index": i, "minutes": 61.0, "grams": {"PETG": 3.0}} for i in range(1, 31))
    service, store, notifier = job_service(tmp_path, FakeSlicer(ok("desk-kit-1-kit.gcode.3mf", plates)))
    add_spool(store)
    job = add_job(store, service._settings, kind="kit", plates=raw["plates"])
    await service.slice_job(job.id)
    await drain(service)
    picture, summary = notifier.sent
    assert picture["buttons"] == []
    assert plain(summary["buttons"]) == [[(f"job:{job.id}:print", "Печатать…")]]
    store.close()


# -- pause and the confirmed stop (Task 6) -----------------------------------------------

STOP_GO_TEXT = "Да, остановить"


async def running(harness, printer: dict, *, task_id: str = "777", name: str = "other-print", state: str = "RUNNING"):
    printer["print"].update(gcode_state=state, task_id=task_id, subtask_name=name)
    await harness.feed_report(printer)


def _bed_notes(harness):
    return [m for m in harness.notifier.sent if m["text"].startswith("🔥")]


async def test_a_bed_left_heating_is_told_every_hour_with_a_button(harness):
    service, _job, printer = await print_harness(harness)
    await service.set_bed_temp(60)
    printer["print"].update(bed_target_temper=60, bed_temper=58)
    await harness.feed_report(printer, minutes=50)
    service.check_bed_left_on()
    assert _bed_notes(harness) == [] and harness.store.outbox_count() == 0
    await harness.feed_report(printer, minutes=15)
    service.check_bed_left_on()
    service.check_bed_left_on()
    await until(lambda: harness.store.outbox_count() == 0)
    (note,) = _bed_notes(harness)
    assert note["text"] == "🔥 Стол греется до 60 °C уже 1 ч, печати нет."
    ((button,),) = note["buttons"]
    harness.clock.advance(hours=1)
    service.check_bed_left_on()
    await until(lambda: len(_bed_notes(harness)) == 2)

    await press(harness, button.id)
    await until(lambda: "bed:0" in harness.events)
    await until(lambda: any("Нагрев стола выключен" in (t or "") for _m, t in harness.notifier.edits))
    harness.clock.advance(hours=2)
    service.check_bed_left_on()
    assert harness.store.outbox_count() == 0 and len(_bed_notes(harness)) == 2


@pytest.mark.parametrize("how", ["print", "screen"])
async def test_a_bed_taken_over_is_not_told(harness, how):
    service, _job, printer = await print_harness(harness)
    await service.set_bed_temp(60)
    printer["print"].update(bed_target_temper=60)
    await harness.feed_report(printer)
    if how == "print":
        await running(harness, printer)
        await running(harness, printer, state="FINISH")
    else:
        printer["print"].update(bed_target_temper=0)
        await harness.feed_report(printer)
    await until(lambda: harness.store.outbox_count() == 0)
    harness.clock.advance(hours=3)
    service.check_bed_left_on()
    assert harness.store.outbox_count() == 0 and _bed_notes(harness) == []


async def test_the_bed_button_never_touches_a_running_print(harness):
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    await press(harness, "bed:off")
    await until(lambda: any("стол не трогаю" in (t or "") for _m, t in harness.notifier.edits))
    assert "bed:0" not in harness.events


async def test_bed_temp_only_while_no_print_runs(harness):
    service, _job, printer = await print_harness(harness)
    link = harness.links[-1]
    result = await service.set_bed_temp(55)  # IDLE
    assert result["target_c"] == 55 and result["state"] == "IDLE"
    assert harness.events.count("bed:55") == 1
    with pytest.raises(ControlRefused) as info:
        await service.set_bed_temp(111)
    assert "nothing was sent" in str(info.value)
    for state in ("RUNNING", "PAUSE"):
        await running(harness, printer, state=state)
        with pytest.raises(ControlRefused) as info:
            await service.set_bed_temp(0)
        assert state in str(info.value) and "nothing was sent" in str(info.value)
    assert "bed:0" not in harness.events
    await running(harness, printer, state="FINISH")
    assert (await service.set_bed_temp(0))["target_c"] == 0
    link.refuse = True
    with pytest.raises(ControlRefused) as info:
        await service.set_bed_temp(55)
    assert "not connected" in str(info.value)
    assert harness.events.count("bed:55") == 1


async def test_print_speed_only_while_a_print_runs_or_pauses(harness):
    service, _job, printer = await print_harness(harness)
    link = harness.links[-1]
    for state in ("IDLE", "PREPARE", "FINISH"):
        await running(harness, printer, state=state)
        with pytest.raises(ControlRefused) as info:
            await service.set_print_speed(2)
        assert state in str(info.value) and "nothing was sent" in str(info.value)
    assert not any(event.startswith("speed:") for event in harness.events)
    printer["print"].update(spd_lvl=1, spd_mag=50, mc_remaining_time=1042)
    await running(harness, printer)
    result = await service.set_print_speed(2)
    assert result == {"level": "standard", "was": "silent", "state": "RUNNING", "remaining_min_before": 1042}
    await running(harness, printer, state="PAUSE")
    assert (await service.set_print_speed(1))["level"] == "silent"
    assert [e for e in harness.events if e.startswith("speed:")] == ["speed:2", "speed:1"]
    with pytest.raises(ControlRefused) as info:
        await service.set_print_speed(5)
    assert "nothing was sent" in str(info.value)
    link.refuse = True
    with pytest.raises(ControlRefused) as info:
        await service.set_print_speed(2)
    assert "not connected" in str(info.value)
    assert harness.events.count("speed:2") == 1


async def test_print_speed_reads_the_printer_again_after_a_reconnect(harness):
    """A RUNNING seen before a link drop is not trusted: the print may have finished meanwhile."""
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    await _status(harness, LinkStatus.DISCONNECTED)
    printer["print"]["gcode_state"] = "FINISH"  # the printer's answer to the next pushall
    await _status(harness, LinkStatus.CONNECTED)
    assert not service.state_fresh
    with pytest.raises(ControlRefused) as info:
        await service.set_print_speed(2)
    assert "nothing was sent" in str(info.value)
    assert not any(event.startswith("speed:") for event in harness.events)


async def test_bed_temp_refused_outside_the_idle_states(harness):
    """Only the profile's idle states let the bed command out: a state the service does not know
    (a new firmware state, SLICING, INIT) or a stale one after a reconnect may hide a print."""
    service, _job, printer = await print_harness(harness)
    for state in ("SLICING", "INIT", "HEATBED_PREHEATING"):  # the last one is not known: UNKNOWN
        await running(harness, printer, state=state)
        assert service.state_fresh
        with pytest.raises(ControlRefused) as info:
            await service.set_bed_temp(0)
        assert service.state.gcode_state in str(info.value) and "nothing was sent" in str(info.value)
    assert service.state.gcode_state == "UNKNOWN"
    await _status(harness, LinkStatus.DISCONNECTED)
    await _status(harness, LinkStatus.CONNECTED)
    assert not service.state_fresh  # no report since the reconnect
    with pytest.raises(ControlRefused) as info:
        await service.set_bed_temp(0)
    assert "nothing was sent" in str(info.value)
    assert not any(event.startswith("bed:") for event in harness.events)
    await running(harness, printer, state="IDLE")
    assert (await service.set_bed_temp(0))["target_c"] == 0


async def test_pause_only_while_running(harness):
    service, _job, printer = await print_harness(harness)
    link = harness.links[-1]
    with pytest.raises(ControlRefused) as info:
        await service.pause_print()  # IDLE
    assert "IDLE" in str(info.value) and "nothing was sent" in str(info.value)
    await running(harness, printer, state="PAUSE")
    with pytest.raises(ControlRefused):
        await service.pause_print()
    assert "pause" not in harness.events

    await running(harness, printer)
    result = await service.pause_print()
    assert result == {"task_id": "777", "job_name": "other-print"}
    assert harness.events.count("pause") == 1

    link.refuse = True  # the link dropped between the check and the send
    with pytest.raises(ControlRefused) as info:
        await service.pause_print()
    assert "not connected" in str(info.value)
    await _status(harness, LinkStatus.DISCONNECTED)
    with pytest.raises(ControlRefused):
        await service.pause_print()
    assert harness.events.count("pause") == 1
    assert "resume" not in harness.events and "stop" not in harness.events


async def test_request_stop_sends_button_stops_nothing(harness):
    service, _job, printer = await print_harness(harness)
    with pytest.raises(ControlRefused) as info:
        await service.request_stop()  # nothing is printing
    assert "IDLE" in str(info.value)
    assert confirmations(harness.store) == 0
    await running(harness, printer)
    sent = len(harness.notifier.sent)

    result = await service.request_stop()

    cid = result.confirm_id
    assert len(cid) == 32
    await until(lambda: harness.store.outbox_count() == 0)
    (message,) = harness.notifier.sent[sent:]
    assert message["text"] == result.text
    assert "Остановить печать «other-print»?" in result.text
    assert "—" not in result.text and ";" not in result.text
    assert plain(message["buttons"]) == [[(f"stop:{cid}:go", STOP_GO_TEXT), (f"stop:{cid}:cancel", "Отмена")]]
    assert cid not in message["dedupe"]
    conf = harness.store.confirmation(cid)
    assert (conf.kind, conf.state, conf.outcome) == ("stop", "pending", None)
    assert conf.expires_at - conf.created_at == 600
    assert "stop" not in harness.events and "pause" not in harness.events


async def test_stop_ask_button_sends_the_confirmation(harness):
    _service, _job, printer = await print_harness(harness)
    await running(harness, printer, task_id="888")
    sent = len(harness.notifier.sent)
    await press(harness, "stop:ask:777", "m3")  # an old print's button: nothing to stop
    await until(lambda: len(harness.notifier.sent) == sent + 1)
    assert "уже не идёт" in harness.notifier.sent[-1]["text"]
    assert confirmations(harness.store) == 0

    await press(harness, "stop:ask:888", "m4")
    await until(lambda: len(harness.notifier.sent) == sent + 2)
    message = harness.notifier.sent[-1]
    cid = message["buttons"][0][0].id.split(":")[1]
    assert plain(message["buttons"]) == [[(f"stop:{cid}:go", STOP_GO_TEXT), (f"stop:{cid}:cancel", "Отмена")]]
    assert harness.store.confirmation(cid).kind == "stop"
    sent_texts = {f"m{i + 1}": m["text"] for i, m in enumerate(harness.notifier.sent)}
    assert all(text == sent_texts[mid] for mid, text in harness.notifier.edits)  # the start message keeps its text
    assert "stop" not in harness.events


async def test_stop_press_sends_stop_once(harness):
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    cid = (await service.request_stop()).confirm_id

    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits[0] == ("m7", "⏹ Команда остановки отправлена")
    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert "уже нажата" in harness.notifier.edits[1][1]
    assert harness.events.count("stop") == 1
    conf = harness.store.confirmation(cid)
    assert (conf.state, conf.outcome) == ("used", "sent")

    await harness.stop()  # the add-in replays the press after a restart
    await harness.start()
    await connect_printer(harness, printer)
    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: len(harness.notifier.edits) == 3)
    assert "уже нажата" in harness.notifier.edits[2][1]
    assert harness.events.count("stop") == 1


async def test_stop_send_that_raises_is_never_repeated(harness):
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    cid = (await service.request_stop()).confirm_id
    harness.links[-1].after_send = RuntimeError("paho broke after the publish")
    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: harness.notifier.edits)
    assert "Не знаю" in harness.notifier.edits[0][1]
    assert harness.store.confirmation(cid).outcome == "unconfirmed"
    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.events.count("stop") == 1


@pytest.mark.parametrize("change", ["finished", "other_print", "disconnected", "expired"])
async def test_stop_press_after_print_changed_refuses(harness, change):
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    cid = (await service.request_stop()).confirm_id
    if change == "finished":
        await running(harness, printer, state="FINISH")
        expected = "уже не идёт"
    elif change == "other_print":
        await running(harness, printer, task_id="999", name="next-print")
        expected = "другая"
    elif change == "disconnected":
        await _status(harness, LinkStatus.DISCONNECTED)
        expected = "не на связи"
    else:
        harness.clock.advance(minutes=10)
        expected = "истекло"

    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: any(mid == "m7" for mid, _ in harness.notifier.edits))
    answer = next(text for mid, text in harness.notifier.edits if mid == "m7")
    assert expected in answer
    assert "—" not in answer and ";" not in answer
    assert "stop" not in harness.events
    assert harness.store.confirmation(cid).state in ("used", "expired")
    await press(harness, f"stop:{cid}:go", "m7")  # spent, whatever happens next
    await until(lambda: len(harness.notifier.edits) == 2)
    assert "stop" not in harness.events


async def test_stop_cancel_and_malformed_stop_buttons(harness):
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    cid = (await service.request_stop()).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    sent = len(harness.notifier.sent)
    for button in (f"stop:{cid}:resume", f"stop:{cid.upper()}:go", f"stop:{cid}", "stop:ask:", "stop:ask:7x7",
                   f"stop:{cid}:go:1", "stop:ask:777:go", "stop:ask:" + "1" * 20):
        await press(harness, button)
    await press(harness, f"stop:{cid}:cancel", "m8")
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m8", "Остановка отменена")]
    assert len(harness.notifier.sent) == sent
    conf = harness.store.confirmation(cid)
    assert (conf.state, conf.outcome) == ("cancelled", "cancelled")
    await press(harness, f"stop:{cid}:go", "m8")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert "отменена" in harness.notifier.edits[1][1]
    assert "stop" not in harness.events


async def test_start_and_stop_confirmations_do_not_cross(harness):
    service, job, printer = await print_harness(harness)
    start_cid = (await service.prepare_print(job.id)).confirm_id
    await running(harness, printer)
    stop_cid = (await service.request_stop()).confirm_id
    await press(harness, f"stop:{start_cid}:go", "m1")
    await press(harness, f"start:{stop_cid}:go", "m2")
    await press(harness, f"job:{job.id}:change", "m9")  # handled after the ones above
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits == [("m9", CHANGE_TEXT)]
    assert harness.store.confirmation(start_cid).state == "pending"
    assert harness.store.confirmation(stop_cid).state == "pending"
    assert harness.events == []


# -- Task X1: confirmation buttons expire in the add-in ---------------------------------------

START_EXPIRED = "⌛ Подтверждение истекло, подготовь печать заново"
STOP_EXPIRED = "⌛ Подтверждение истекло, остановка не отправлена. Запроси её заново, если нужно"


async def _confirm(harness, service, job, printer, kind: str) -> str:
    """Ask for a start or stop confirmation (a stop needs a running print), return its id."""
    if kind == "start":
        return (await service.prepare_print(job.id)).confirm_id
    return (await service.request_stop()).confirm_id


@pytest.mark.parametrize("kind", ["start", "stop"])
async def test_confirmation_sent_with_expires_in(harness, kind):
    service, job, printer = await print_harness(harness)
    if kind == "stop":
        await running(harness, printer)
    sent = len(harness.notifier.sent)
    attempts = harness.notifier.attempts
    harness.notifier.fail = True  # the first attempt fails, the retry goes out 3 minutes later
    cid = await _confirm(harness, service, job, printer, kind)
    await until(lambda: harness.notifier.attempts > attempts)
    assert harness.store.outbox_head().expires_at == harness.store.confirmation(cid).expires_at
    harness.clock.advance(minutes=3)
    harness.notifier.fail = False
    await drain(service)
    (message,) = harness.notifier.sent[sent:]
    assert message["expires_in"] == 420
    assert [b.id for row in message["buttons"] for b in row] == [f"{kind}:{cid}:go", f"{kind}:{cid}:cancel"]


async def test_other_messages_have_no_expires_in(harness):
    _service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    assert harness.notifier.sent
    assert all(m["expires_in"] is None for m in harness.notifier.sent)


@pytest.mark.parametrize("kind", ["start", "stop"])
async def test_late_outbox_send_drops_buttons_and_says_expired(harness, kind):
    service, job, printer = await print_harness(harness)
    if kind == "stop":
        await running(harness, printer)
    sent = len(harness.notifier.sent)
    attempts = harness.notifier.attempts
    harness.notifier.fail = True
    cid = await _confirm(harness, service, job, printer, kind)
    await until(lambda: harness.notifier.attempts > attempts)
    text = harness.store.outbox_head().text
    harness.clock.advance(seconds=596)  # 4 s left, under the 5 s minimum
    harness.notifier.fail = False
    await drain(service)
    (message,) = harness.notifier.sent[sent:]
    expired = START_EXPIRED if kind == "start" else STOP_EXPIRED
    assert message["text"] == f"{text}\n\n{expired}"
    assert message["buttons"] == [] and message["expires_in"] is None
    assert harness.store.confirmation(cid).state == "pending"  # nothing else is marked
    assert harness.store.outbox_count() == 0


async def test_outbox_send_with_five_seconds_left_keeps_the_buttons(harness):
    service, job, _printer = await print_harness(harness)
    sent = len(harness.notifier.sent)
    attempts = harness.notifier.attempts
    harness.notifier.fail = True
    await service.prepare_print(job.id)
    await until(lambda: harness.notifier.attempts > attempts)
    harness.clock.advance(seconds=595.5)  # 4.5 s left: ceil gives 5
    harness.notifier.fail = False
    await drain(service)
    (message,) = harness.notifier.sent[sent:]
    assert message["expires_in"] == 5 and message["buttons"]


@pytest.mark.parametrize("kind", ["start", "stop"])
async def test_expired_press_edit_failure_sends_new_message(harness, kind, caplog):
    service, job, printer = await print_harness(harness)
    if kind == "stop":
        await running(harness, printer)
    cid = await _confirm(harness, service, job, printer, kind)
    await until(lambda: harness.store.outbox_count() == 0)
    sent = len(harness.notifier.sent)
    harness.clock.advance(minutes=10)
    harness.notifier.edit_ok = False
    with caplog.at_level(logging.INFO, logger="bambu_mcp"):
        await press(harness, f"{kind}:{cid}:go", "m7")
        await until(lambda: len(harness.notifier.sent) > sent)
    expired = START_EXPIRED if kind == "start" else STOP_EXPIRED
    assert harness.notifier.edits == [("m7", expired)]
    (message,) = harness.notifier.sent[sent:]
    assert message["text"] == expired and message["buttons"] == []
    assert harness.store.confirmation(cid).state == "expired"
    assert cid not in caplog.text and "m7" not in caplog.text
    assert "spent" in caplog.text or "new message" in caplog.text
    assert harness.uploader.calls == [] and "stop" not in harness.events


async def test_spent_press_edit_that_raises_sends_new_message(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    sent = len(harness.notifier.sent)
    harness.clock.advance(minutes=10)

    async def broken(message_id, text=None, buttons=None):
        raise RuntimeError("add-in client bug")

    harness.notifier.edit = broken
    await press(harness, f"start:{cid}:go", "m7")
    await until(lambda: len(harness.notifier.sent) > sent)
    assert harness.notifier.sent[-1]["text"] == START_EXPIRED


# -- Task 5 review fixes -------------------------------------------------------------------


async def test_failure_after_the_send_is_unconfirmed_never_not_started(harness):
    service, job, _printer = await print_harness(harness, watch_s=0.3)
    link = harness.links[-1]
    link.answer = None
    link.after_send = RuntimeError("paho broke after the publish")
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "unconfirmed"
    assert len(link.projects) == 1
    text = harness.notifier.sent[-1]["text"]
    assert "не подтвердил" in text and "не запущена" not in text


async def test_store_failure_in_the_watch_is_unconfirmed(harness, monkeypatch):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    real = service._store.set_confirmation_outcome

    def flaky(confirm_id, outcome):
        if outcome == "started":
            raise RuntimeError("disk full")
        real(confirm_id, outcome)

    monkeypatch.setattr(service._store, "set_confirmation_outcome", flaky)
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "unconfirmed"
    assert len(harness.links[-1].projects) == 1
    assert not any("не запущена" in m["text"] for m in harness.notifier.sent)


async def test_upload_deadline_refuses_and_sends_nothing(harness):
    service, job, _printer = await print_harness(harness)
    service._upload_timeout_s = 0.2
    harness.uploader.gate = threading.Event()  # a transfer that trickles on
    cid = (await service.prepare_print(job.id)).confirm_id
    try:
        await press(harness, f"start:{cid}:go")
        assert await pressed_to_the_end(harness, cid) == "refused:upload_timeout"
    finally:
        harness.uploader.gate.set()
    assert harness.links[-1].projects == []
    assert "не уложилась в 5 минут" in harness.notifier.sent[-1]["text"]
    assert harness.store.confirmation(cid).state == "used"
    await press(harness, f"start:{cid}:go")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.links[-1].projects == []


async def test_prepare_press_refusals_are_russian(harness):
    _service, job, _printer = await print_harness(harness, kit=True)
    await press(harness, f"job:{job.id}:print:3", "m5")  # the kit has plates 1 and 2
    await until(lambda: harness.notifier.sent)
    text = harness.notifier.sent[-1]["text"]
    assert "не подготовлена" in text and "пластины 3" in text
    assert "has no plate" not in text and "job" not in text


async def test_press_refuses_a_retired_spool(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    harness.store.update_spool(harness.spool, active=False)
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "refused:preflight"
    assert "списана" in harness.notifier.sent[-1]["text"]
    assert harness.uploader.calls == [] and harness.links[-1].projects == []


async def test_press_refuses_a_multi_filament_plate(harness):
    service, job, _printer = await print_harness(harness)
    data = sliced_bytes(((1, 6000, (("1", "PETG", "10.0"), ("2", "PETG", "4.0"))),))
    harness.store.update_job(job.id, result_json=job.result_json.replace(sha(harness.data), sha(data)))
    cache = harness.settings.data_dir / "print-cache"
    cache.mkdir()
    (cache / job.sliced_file).write_bytes(data)
    target = service._print_target(harness.store.job(job.id), 1)
    confirmation = harness.store.add_confirmation(  # as a prepare of an older build would have stored it
        None, "start", job_id=job.id, plate=1, gate_hash=service._gate(target, sha(data)),
        payload_json=json.dumps({"file": job.sliced_file, "plate": 1}), now=harness.clock().timestamp(),
    )
    await press(harness, f"start:{confirmation.id}:go")
    assert await pressed_to_the_end(harness, confirmation.id) == "refused:preflight"
    assert "несколько филаментов" in harness.notifier.sent[-1]["text"]
    assert harness.uploader.calls == [] and harness.links[-1].projects == []


async def test_start_lock_covers_another_confirmation(harness):
    service, job, _printer = await print_harness(harness)
    first = (await service.prepare_print(job.id)).confirm_id
    second = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    harness.uploader.gate = threading.Event()
    await press(harness, f"start:{first}:go", "m1")
    await until(lambda: harness.uploader.entered.is_set())
    await press(harness, f"start:{second}:go", "m2")
    await until(lambda: len(harness.notifier.edits) == 2)
    assert harness.notifier.edits[1] == ("m2", "⏳ Уже запускаю печать")
    assert harness.store.confirmation(second).state == "pending"
    harness.uploader.gate.set()
    assert await pressed_to_the_end(harness, first) == "started"
    assert len(harness.links[-1].projects) == 1


async def test_confirmation_id_stays_out_of_logs_and_dedupe(harness, caplog):
    caplog.set_level(logging.DEBUG)
    service, job, _printer = await print_harness(harness)
    harness.uploader.error = UploadError("printer cannot store the file (553)")
    cid = (await service.prepare_print(job.id)).confirm_id
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "refused:upload"
    assert all(cid not in (m["dedupe"] or "") for m in harness.notifier.sent)
    assert cid not in caplog.text
    with pytest.raises(KeyError) as info:
        harness.store.set_confirmation_outcome("ab" * 16, "started")
    assert "ab" * 16 not in str(info.value)


# -- final review fixes ----------------------------------------------------------------------


@pytest.mark.parametrize("entry", ["request_stop", "button"])
async def test_stop_during_prepare(harness, entry):
    """Heating and levelling: the owner may notice a wrong plate there, so the stop works."""
    service, _job, printer = await print_harness(harness)
    await running(harness, printer, task_id="777", state="PREPARE")
    if entry == "request_stop":
        cid = (await service.request_stop()).confirm_id
    else:
        sent = len(harness.notifier.sent)
        await press(harness, "stop:ask:777", "m3")
        await until(lambda: len(harness.notifier.sent) == sent + 1)
        cid = harness.notifier.sent[-1]["buttons"][0][0].id.split(":")[1]
    assert harness.store.confirmation(cid).kind == "stop"
    assert "stop" not in harness.events

    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: any(mid == "m7" for mid, _ in harness.notifier.edits))
    assert [e for e in harness.notifier.edits if e[0] == "m7"] == [("m7", "⏹ Команда остановки отправлена")]
    await press(harness, f"stop:{cid}:go", "m7")
    await until(lambda: len([e for e in harness.notifier.edits if e[0] == "m7"]) == 2)
    assert harness.events.count("stop") == 1


async def test_start_interrupted_by_a_restart_is_unconfirmed(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    waiting = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    # The press claimed it, then the service stopped before the start was decided.
    assert harness.store.claim_confirmation(cid, harness.clock().timestamp()) is not None
    await harness.stop()
    sent = len(harness.notifier.sent)

    await harness.start()
    await until(lambda: harness.store.confirmation(cid).outcome is not None)
    await until(lambda: harness.store.outbox_count() == 0)

    assert harness.store.confirmation(cid).outcome == "unconfirmed"
    (message,) = harness.notifier.sent[sent:]
    text = message["text"]
    assert "перезапуск" in text and "Не знаю" in text and "экран" in text and "lamp-arm" in text
    assert "—" not in text and ";" not in text
    assert cid not in message["dedupe"]
    conf = harness.store.confirmation(waiting)
    assert (conf.state, conf.outcome) == ("pending", None)
    assert sum(len(link.projects) for link in harness.links) == 0 and harness.uploader.calls == []

    await harness.stop()  # told once
    await harness.start()
    await harness.service.settle()
    await until(lambda: harness.store.outbox_count() == 0)
    assert len(harness.notifier.sent) == sent + 1


async def test_fetch_refusal_is_russian_for_the_owner_english_for_claude(harness):
    service, job, _printer = await print_harness(harness)
    harness.slicer.error = FetchError(
        "slice-agent answered HTTP 404 for the sliced file", "ПК не отдал нарезанный файл (HTTP 404)"
    )
    with pytest.raises(PrintRefused) as info:
        await service.prepare_print(job.id)
    assert "HTTP 404" in str(info.value) and "slice-agent" in str(info.value)
    (line,) = info.value.lines
    assert "ПК не отдал" in line and "slice-agent" not in line


def test_tray_now_254_is_the_external_spool():
    from bambu_mcp.service import _tray_slot

    assert _tray_slot({"print": {"ams": {"tray_now": "254"}}}) == (255, 254)
    assert _tray_slot({"print": {"ams": {"tray_now": "255"}}}) is None  # nothing feeding
    assert _tray_slot({"print": {"ams": {"tray_now": "2"}}}) == (0, 2)


async def test_send_records_the_message_of_a_ref(tmp_path):
    clock = Clock(T0)
    notifier = RecordingNotifier()
    service, store = bare_service(tmp_path, notifier, clock)
    service._enqueue("stop_confirm", "stop?", "stop|x", ref="confirm:abc")
    service._enqueue("started", "go", "started|x")
    await service.send_next()
    await service.send_next()
    assert store.sent_message("confirm:abc") == SentRef("m1", "stop?")
    store.close()



# -- pause and resume buttons (Mini App design 6.2) ---------------------------------


def _control_message(harness, task_id: str = "777") -> tuple[str, dict]:
    for i, message in enumerate(harness.notifier.sent):
        if any(b.id == f"pause:{task_id}" for row in message["buttons"] for b in row):
            return f"m{i + 1}", message
    raise AssertionError("no control message")


async def _printing(harness, printer, **kw):
    await running(harness, printer, **kw)
    await until(lambda: harness.store.outbox_count() == 0)


async def test_started_gets_control_buttons(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    assert plain(message["buttons"]) == [
        [("pause:777", "⏸ Пауза"), ("stop:ask:777", "Остановить…")],
        [("snap:777", "📷 Снимок сейчас")],
    ]
    assert harness.store.sent_message("control:777") == SentRef(message_id, message["text"])


def _local_key(harness) -> str:
    for message in harness.notifier.sent:
        for row in message["buttons"]:
            for b in row:
                if re.fullmatch(r"pause:l[0-9a-f]{12}", b.id):
                    return b.id.split(":")[1]
    raise AssertionError("no control message with a local key")


@pytest.mark.parametrize("task_id", ["0", "", "x12"])
async def test_started_without_a_usable_task_id_gets_a_local_key(harness, task_id):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id=task_id, name="screen-print")
    key = _local_key(harness)
    message_id, message = _control_message(harness, key)
    assert plain(message["buttons"])[0] == [(f"pause:{key}", "⏸ Пауза"), (f"stop:ask:{key}", "Остановить…")]
    assert harness.store.sent_message(f"control:{key}") == SentRef(message_id, message["text"])
    assert service.print_key(service.state) == key
    assert harness.store.sent_message(f"control:{task_id}") is None


async def test_stop_ask_for_a_print_from_the_printer_screen(harness):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id="0", name="screen-print")
    key = _local_key(harness)
    message_id, _message = _control_message(harness, key)
    sent = len(harness.notifier.sent)
    await press(harness, f"stop:ask:{key}", message_id)
    await until(lambda: len(harness.notifier.sent) > sent)
    cid = harness.notifier.sent[-1]["buttons"][0][0].id.split(":")[1]
    assert harness.store.confirmation(cid).kind == "stop"
    assert "stop" not in harness.events
    await press(harness, f"stop:{cid}:go", "m99")
    assert await pressed_to_the_end(harness, cid) == "sent"
    assert harness.events.count("stop") == 1


async def test_reprint_of_a_screen_file_is_another_print_and_the_old_stop_is_refused(harness):
    """The P2S sends no start time and task_id "0" tells no two prints apart: the service's own start
    stamp makes the reprint of the same file a new print, with its row, its start message and a stop
    confirmation of its own."""
    service, _job, printer = await print_harness(harness)
    assert "gcode_start_time" not in printer["print"]
    await _printing(harness, printer, task_id="0", name="screen-print")
    first = service.state.gcode_start_time
    assert first is not None and first.startswith("svc:")
    cid = (await service.request_stop()).confirm_id
    assert json.loads(harness.store.confirmation(cid).payload_json)["gcode_start_time"] == first
    await running(harness, printer, task_id="0", name="screen-print", state="FINISH")
    harness.notifier.sent.clear()
    await _printing(harness, printer, task_id="0", name="screen-print")  # the same file again
    await _printing(harness, printer, task_id="0", name="screen-print")  # the start waits one report
    assert service.state.gcode_start_time not in (None, first)
    heads = [m["text"].splitlines()[0] for m in harness.notifier.sent]
    assert heads.count("▶️ Печать началась") == 1
    rows = [r for r in harness.store.history(None, 10) if r.identity[:2] == ("screen-print", "0")]
    assert len(rows) == 2 and rows[1].outcome == "finished" and rows[0].ended_at is None
    assert rows[0].identity[2] == service.state.gcode_start_time
    await press(harness, f"stop:{cid}:go", "m99")
    assert await pressed_to_the_end(harness, cid) == "refused:print_changed"
    assert "stop" not in harness.events


async def test_stop_press_on_the_same_screen_print_still_stops(harness):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id="0", name="screen-print")
    cid = (await service.request_stop()).confirm_id
    payload = json.loads(harness.store.confirmation(cid).payload_json)
    assert payload["gcode_start_time"].startswith("svc:") and payload["key"] == service.print_key()
    await press(harness, f"stop:{cid}:go", "m99")
    assert await pressed_to_the_end(harness, cid) == "sent"
    assert harness.events.count("stop") == 1


async def test_reprint_of_a_screen_file_books_its_grams_on_its_own_row(harness):
    """The same file from the printer screen twice (task id "0"): two rows, each with its own start
    stamp and its own 20 g from the file, never merged into the first row."""
    service, _job, printer = await print_harness(harness)
    service._fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_bytes(((1, 600, (("1", "PETG", "20.0"),)),))})
    printer["print"]["ams"]["tray_now"] = "0"  # slot 1, the harness spool
    rows = []
    for again in (False, True):
        printer["print"].update(sdcard=True, mc_percent=10)
        await _printing(harness, printer, task_id="0", name="Spool Ring")
        if again:
            await _printing(harness, printer, task_id="0", name="Spool Ring")  # the start waits one report
        row = harness.store.history(None, 1)[0]
        await until(lambda: harness.store.print_by_id(row.id).plan_g is not None)
        await until(lambda: not service._plan_tasks)
        printer["print"].update(mc_percent=100)
        await running(harness, printer, task_id="0", name="Spool Ring", state="FINISH")
        await until(lambda: harness.store.outbox_count() == 0)
        rows.append(harness.store.print_by_id(row.id))
    first, second = rows
    assert first.id != second.id and len(harness.store.history(None, 10)) == 2
    assert first.identity[:2] == second.identity[:2] == ("Spool Ring", "0")
    assert first.identity[2].startswith("svc:") and second.identity[2].startswith("svc:")
    assert first.identity[2] != second.identity[2]
    for row in rows:
        row = harness.store.print_by_id(row.id)
        assert (row.outcome, row.spool_id) == ("finished", harness.spool)
        assert row.grams == pytest.approx(20.0)
    assert harness.store.spools()[0].remaining_g == pytest.approx(960.0)
    heads = heads_of(harness.notifier)
    assert heads.count("▶️ Печать началась") == 2 and heads.count("✅ Печать завершена") == 2


async def test_printer_start_time_is_kept(harness):
    """A printer that reports gcode_start_time (A1, newer firmware): its value, never a stamp."""
    service, _job, printer = await print_harness(harness)
    printer["print"]["gcode_start_time"] = "1764000000"
    await _printing(harness, printer, task_id="0", name="screen-print")
    assert service.state.gcode_start_time == "1764000000"
    assert row_of(harness.store, "screen-print", "0").identity[2] == "1764000000"


@pytest.mark.parametrize(("task_id", "outcome"), [("0", "refused:print_unverified"), ("777", "sent")])
async def test_stop_confirmation_stored_before_the_print_start_was_kept(harness, task_id, outcome):
    """A confirmation from before this change: a screen print cannot be told from a reprint, refused."""
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id=task_id, name="screen-print")
    old = harness.store.add_confirmation(
        None, "stop", job_id=None, plate=None, gate_hash=None,
        payload_json=json.dumps({"task_id": task_id, "subtask_name": "screen-print"}),
        now=harness.clock().timestamp(),
    )
    await press(harness, f"stop:{old.id}:go", "m99")
    assert await pressed_to_the_end(harness, old.id) == outcome
    assert harness.events.count("stop") == (1 if outcome == "sent" else 0)


async def test_an_old_local_key_never_reaches_the_next_print(harness):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id="0", name="screen-print")
    old = _local_key(harness)
    await running(harness, printer, task_id="0", name="screen-print", state="FINISH")
    harness.notifier.sent.clear()
    await _printing(harness, printer, task_id="0", name="screen-print-2")
    new = _local_key(harness)
    assert new != old and service.print_key(service.state) == new
    sent = len(harness.notifier.sent)
    await press(harness, f"stop:ask:{old}", "m1")
    await until(lambda: len(harness.notifier.sent) > sent)
    assert "уже не идёт" in harness.notifier.sent[-1]["text"]
    assert confirmations(harness.store) == 0
    await press(harness, f"pause:{old}", "m1")
    await until(lambda: len(harness.notifier.sent) > sent + 1)
    assert "pause" not in harness.events


async def test_local_key_survives_a_restart(harness):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id="0", name="screen-print")
    key = _local_key(harness)
    other = Service(SECRETS, harness.settings, harness.store, RecordingNotifier(), FakeLink, Camera(), clock=harness.clock)
    assert other.print_key(service.state) == key


@pytest.mark.parametrize("task_id", ["777", "0"])
async def test_control_buttons_follow_the_printer_after_a_restart_mid_print(harness, task_id):
    """The control message is found again after a restart: a pause from the screen shows Resume,
    the end takes the buttons away."""
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer, task_id=task_id, name="screen-print")
    key = task_id if task_id != "0" else _local_key(harness)
    message_id, message = _control_message(harness, key)
    await harness.stop()
    service = await harness.start()
    await connect_printer(harness, printer)  # still RUNNING: the start is not announced again
    await until(lambda: harness.store.outbox_count() == 0)
    assert service.print_key() == key
    assert sum(m["text"].startswith("▶️ Печать началась") for m in harness.notifier.sent) == 1
    edits = len(harness.notifier.edits)
    await running(harness, printer, task_id=task_id, name="screen-print", state="PAUSE")
    await until(lambda: len(harness.notifier.edits) > edits)
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert plain(harness.notifier.edit_buttons[-1])[0] == [(f"resume:{key}", "▶️ Продолжить"), (f"stop:ask:{key}", "Остановить…")]
    edits = len(harness.notifier.edits)
    await running(harness, printer, task_id=task_id, name="screen-print", state="FINISH")
    await until(lambda: len(harness.notifier.edits) > edits)
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert harness.notifier.edit_buttons[-1] == []


async def test_pause_press_pauses_and_buttons_follow_the_printer(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    await press(harness, "pause:777", message_id)
    await until(lambda: "pause" in harness.events and harness.notifier.edits)
    assert harness.events.count("pause") == 1
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    # the printer still says RUNNING: the buttons say what is true, not what was asked
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "pause:777"
    await running(harness, printer, state="PAUSE")
    await until(lambda: len(harness.notifier.edits) >= 2)
    assert plain(harness.notifier.edit_buttons[-1])[0] == [("resume:777", "▶️ Продолжить"), ("stop:ask:777", "Остановить…")]


async def test_resume_press_sends_once(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, _message = _control_message(harness)
    await running(harness, printer, state="PAUSE")
    await press(harness, "resume:777", message_id)
    await press(harness, "resume:777", message_id)
    await until(lambda: len(harness.notifier.edits) >= 3)
    await until(lambda: harness.store.outbox_count() == 0)
    assert harness.events.count("resume") == 1
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "resume:777"  # the second press: still paused
    await running(harness, printer, state="RUNNING")
    await press(harness, "resume:777", message_id)
    await until(lambda: len(harness.notifier.edits) >= 4)
    assert harness.events.count("resume") == 1  # running again: nothing to resume


async def test_resume_press_refused_while_running(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    sent = len(harness.notifier.sent)
    await press(harness, "resume:777", message_id)
    await until(lambda: harness.notifier.edits and len(harness.notifier.sent) > sent)
    assert "resume" not in harness.events
    assert "не на паузе" in harness.notifier.sent[-1]["text"]
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "pause:777"


async def test_buttons_restored_after_refused_pause(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    await running(harness, printer, state="PAUSE")
    await until(lambda: harness.notifier.edits)
    edits = len(harness.notifier.edits)
    await press(harness, "pause:777", message_id)
    await until(lambda: len(harness.notifier.edits) > edits)
    assert "pause" not in harness.events
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "resume:777"


async def test_pause_seen_in_report_switches_buttons(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    await running(harness, printer, state="PAUSE")
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "resume:777"
    await running(harness, printer, state="RUNNING")
    await until(lambda: len(harness.notifier.edits) >= 2)
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "pause:777"


async def test_control_buttons_off_when_the_print_ends(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    await running(harness, printer, state="FINISH")
    await until(lambda: harness.notifier.edits)
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert harness.notifier.edit_buttons[-1] == []


async def test_stop_ask_keeps_control_buttons(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, message = _control_message(harness)
    sent = len(harness.notifier.sent)
    await press(harness, "stop:ask:777", message_id)
    await until(lambda: len(harness.notifier.sent) > sent and harness.notifier.edits)
    assert harness.notifier.sent[-1]["buttons"][0][0].id.endswith(":go")
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert plain(harness.notifier.edit_buttons[-1])[0][0][0] == "pause:777"
    assert "stop" not in harness.events


# -- Mini App background prepare and snapshot (design 6.1) --------------------------


async def test_start_prepare_refusal_becomes_note(harness):
    service, job, printer = await print_harness(harness)
    await running(harness, printer)  # busy: the pre-flight refuses
    assert service.start_prepare(job.id, 1) is True
    assert service.start_prepare(job.id, 1) is False  # one at a time
    await until(lambda: service.app_notes)
    (note,) = service.app_notes
    assert note["text"].startswith("Печать не подготовлена:") and "занят" in note["text"]
    assert "\\" not in note["text"] and ";" not in note["text"]
    assert service.start_prepare(job.id, 1) is True  # the first one is over


async def test_start_prepare_unknown_job_becomes_note(harness):
    service, _job, _printer = await print_harness(harness)
    assert service.start_prepare(9999, 1) is True
    await until(lambda: service.app_notes)
    assert "не найдено" in service.app_notes[-1]["text"]


async def test_send_snapshot_queues_once_a_minute(tmp_path):
    clock = Clock(T0)
    notifier = RecordingNotifier()
    service, store = bare_service(tmp_path, notifier, clock)
    assert service.send_snapshot() is True
    assert service.send_snapshot() is False
    await service.send_next()
    assert notifier.sent[0]["files"] == [("snapshot.jpg", JPEG)]
    store.close()



# -- final review fixes (2026-11-28) -----------------------------------------------------


async def test_a_lost_resume_can_be_pressed_again(harness):
    _service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, _message = _control_message(harness)
    await running(harness, printer, state="PAUSE")
    await press(harness, "resume:777", message_id)
    await until(lambda: "resume" in harness.events)
    # the printer never left PAUSE: the buttons still offer Resume, a second press soon is refused
    await until(lambda: plain(harness.notifier.edit_buttons[-1])[0][0][0] == "resume:777")
    await press(harness, "resume:777", message_id)
    await until(lambda: harness.store.outbox_count() == 0 and any("уже отправлена" in m["text"] for m in harness.notifier.sent))
    assert harness.events.count("resume") == 1
    harness.clock.advance(seconds=61)
    await press(harness, "resume:777", message_id)
    await until(lambda: harness.events.count("resume") == 2)


async def test_tab_press_refusal_becomes_a_note(harness):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, _message = _control_message(harness)
    harness.seq = getattr(harness, "seq", 0) + 1
    await harness.notifier.press_queue.put(Press(harness.seq, message_id, "resume:777", T0, "miniapp"))
    await until(lambda: service.app_notes)
    assert "не на паузе" in service.app_notes[-1]["text"]


async def test_telegram_press_refusal_makes_no_note(harness):
    service, _job, printer = await print_harness(harness)
    await _printing(harness, printer)
    message_id, _message = _control_message(harness)
    await press(harness, "resume:777", message_id)
    await until(lambda: any("не на паузе" in m["text"] for m in harness.notifier.sent))
    assert not service.app_notes


async def test_tab_stop_outcome_becomes_a_note(harness):
    service, _job, printer = await print_harness(harness)
    await running(harness, printer)
    cid = (await service.request_stop()).confirm_id
    harness.seq = getattr(harness, "seq", 0) + 1
    await harness.notifier.press_queue.put(Press(harness.seq, "m7", f"stop:{cid}:go", T0, "miniapp"))
    await until(lambda: service.app_notes)
    assert "остановки отправлена" in service.app_notes[-1]["text"]


def _app_press(at: datetime) -> Press:
    return Press(1, "m1", "start:x:go", at, "miniapp")


def _tab_notes(service: Service, store: Store, clock: Clock) -> list[str]:
    """The notes the tab gets now."""
    snapshot = app_api.build_snapshot(service, store, Settings(data_dir=Path(".")), clock().timestamp())
    return [n["text"] for n in snapshot["notes"]]


async def test_start_notes_do_not_pile_up_in_the_tab(harness):
    """2026-12-22: five «Печать началась», one per print started from the app, over an idle printer."""
    service, job, printer = await print_harness(harness)
    for n in range(1, 4):
        cid = (await service.prepare_print(job.id)).confirm_id
        await until(lambda: harness.store.outbox_count() == 0)
        await harness.notifier.press_queue.put(Press(n, "m1", f"start:{cid}:go", harness.clock(), "miniapp"))
        assert await pressed_to_the_end(harness, cid) == "started"
        await until(lambda: not service._start_lock.locked())
        assert _tab_notes(service, harness.store, harness.clock) == ["Печать началась"]
        harness.clock.advance(seconds=30)
        printer["print"].update(gcode_state="FINISH", task_id=harness.links[-1].projects[-1]["task_id"])
        await harness.feed_report(copy.deepcopy(printer))
    harness.clock.advance(minutes=2)
    assert _tab_notes(service, harness.store, harness.clock) == []  # gone, whenever the tab is opened again


async def test_a_failure_note_stays_long_and_once(tmp_path):
    clock = Clock(T0)
    service, store = bare_service(tmp_path, RecordingNotifier(), clock)
    service._note_press(_app_press(clock()), "Печать не началась: принтер занят")
    clock.advance(minutes=30)
    service._note_press(_app_press(clock()), "Печать не началась: принтер занят")
    clock.advance(minutes=59)
    assert _tab_notes(service, store, clock) == ["Печать не началась: принтер занят"]
    clock.advance(minutes=2)
    assert _tab_notes(service, store, clock) == []
    store.close()


async def test_a_start_takes_down_only_the_failures_from_before_its_press(tmp_path):
    clock = Clock(T0)
    service, store = bare_service(tmp_path, RecordingNotifier(), clock)
    service._app_note("Печать не подготовлена: старая")
    clock.advance(minutes=1)
    pressed = clock()
    clock.advance(minutes=3)  # the upload; meanwhile another prepare is refused
    service._app_note("Печать не подготовлена: принтер занят")
    clock.advance(seconds=1)
    service._note_press(_app_press(pressed), "Печать началась", done=True)
    assert _tab_notes(service, store, clock) == ["Печать не подготовлена: принтер занят", "Печать началась"]
    service._note_press(_app_press(clock()), "Печать не идёт, ставить на паузу нечего")
    assert _tab_notes(service, store, clock) == [
        "Печать не подготовлена: принтер занят", "Печать не идёт, ставить на паузу нечего"]
    store.close()


@pytest.mark.parametrize("confirmed", [True, False])
async def test_tab_start_outcome_becomes_a_note(harness, confirmed):
    """A confirmed start is a short note, one nobody confirmed stays like a failure."""
    service, job, _printer = await print_harness(harness, watch_s=2.0 if confirmed else 0.05)
    if not confirmed:
        harness.links[-1].answer = None
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    await harness.notifier.press_queue.put(Press(1, "m1", f"start:{cid}:go", T0, "miniapp"))
    await until(lambda: service.app_notes, timeout=5)
    (note,) = service.app_notes
    assert note["text"] == ("Печать началась" if confirmed else "Старт не подтвердился, проверь принтер")
    assert note["until"] - note["at"] == (120 if confirmed else 3600)


async def test_tab_start_refusal_becomes_a_note(harness):
    service, job, printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    await running(harness, printer)  # busy now: the start's own re-check refuses
    harness.seq = getattr(harness, "seq", 0) + 1
    await harness.notifier.press_queue.put(Press(harness.seq, "m1", f"start:{cid}:go", T0, "miniapp"))
    await until(lambda: harness.store.confirmation(cid).outcome is not None, timeout=5)
    assert harness.store.confirmation(cid).outcome.startswith("refused")
    await until(lambda: service.app_notes)
    assert service.app_notes[-1]["text"].startswith("Печать не началась")


async def test_slice_keeps_the_plate_picture_with_the_job(tmp_path):
    """The Mini App shows a job's plate (design 2026-11-28, section 7): the picture stays after it was sent."""
    from bambu_mcp.jobs import job_dir
    service, store, notifier = job_service(tmp_path, FakeSlicer())
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert (job_dir(service._settings, job.id) / "plate-1.png").read_bytes() == PNG
    store.close()


async def test_evaluation_variants_are_not_kept_on_the_server(tmp_path):
    """Each variant overwrites the job's one PC file: none is fetched (spec 14.3)."""
    slicer = EvalSlicer()
    fetched = []

    async def fetch_file(name, dest, max_bytes=0):
        fetched.append(name)
        raise AssertionError("an evaluation must not fetch")

    slicer.fetch_file = fetch_file
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    await service.evaluate(job.id)
    assert fetched == []
    store.close()


async def test_an_old_confirmation_never_starts_a_newer_kept_slice(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    newer = sliced_bytes(KIT_PLATES)  # another slice under the same file name
    result = json.loads(harness.store.job(job.id).result_json)
    result["file_sha256"] = sha(newer)
    harness.store.update_job(job.id, result_json=json.dumps(result))
    (harness.settings.data_dir / "print-cache" / job.sliced_file).write_bytes(newer)  # kept by the re-slice
    await press(harness, f"start:{cid}:go")
    assert (await pressed_to_the_end(harness, cid)).startswith("refused:")
    assert harness.links[-1].projects == []


# -- the external strand left in the head (2026-11-29, job 7 plate 5) ----------------------


def tray_report(name: str, tray_now: str, *, state: str | None = None, task: str | None = None) -> dict:
    payload = report(name)
    payload["print"].setdefault("ams", {})["tray_now"] = tray_now
    if state is not None:
        payload["print"]["gcode_state"] = state
    if task is not None:
        payload["print"].update(task_id=task, subtask_name=f"part-{task}")
    return payload


def external_feed(store: Store, at: int = 1000) -> None:
    from bambu_mcp.service import FEED_META_KEY

    store.set_meta(FEED_META_KEY, json.dumps({"ams": 255, "slot": 254, "at": at}))


async def test_feed_source_stays_external_until_an_ams_print_finishes(harness):
    service = await harness.start()
    await harness.feed("pushall_idle")
    assert service.last_feed is None

    await harness.feed_report(tray_report("running_layer0", "254"))
    assert service.last_feed == (255, 254)
    # The end-of-print unload cuts the external strand and reports nothing loaded: it stays in the head.
    await harness.feed_report(tray_report("finish", "255"))
    assert service.last_feed == (255, 254)

    # An AMS print stopped at once (the external strand fed it) proves nothing was swapped.
    await harness.feed_report(tray_report("running_layer0", "2", task="2001"))
    await harness.feed_report(tray_report("running_layer0", "255", state="FAILED", task="2001"))
    assert service.last_feed == (255, 254)

    await harness.stop()  # kept across a restart
    service = await harness.start()
    assert service.last_feed == (255, 254)

    await harness.feed_report(tray_report("running_layer0", "2", task="2002"))
    await harness.feed_report(tray_report("running_layer0", "255", state="FINISH", task="2002"))
    assert service.last_feed == (0, 2)


async def test_prepare_after_an_external_print_asks_to_pull_the_strand_out(harness):
    from bambu_mcp.messages import UNLOAD_ASK_TEXT, UNLOAD_BUTTON_TEXT, UNLOAD_DONE_TEXT, UNLOAD_STALE_TEXT

    service, job, _printer = await print_harness(harness)
    external_feed(harness.store)

    for _ in range(2):
        with pytest.raises(PrintRefused) as info:
            await service.prepare_print(job.id)
        assert any("внешней катушки" in line and "руками" in line for line in info.value.lines)
    await until(lambda: harness.store.outbox_count() == 0)
    asks = [m for m in harness.notifier.sent if m["text"] == UNLOAD_ASK_TEXT]
    assert asks and {m["dedupe"] for m in asks} == {"feed-unload|1000"}  # service-notify drops the repeat
    assert plain(asks[0]["buttons"]) == [[("feed:unloaded:1000", UNLOAD_BUTTON_TEXT)]]
    assert confirmations(harness.store) == 0 and harness.links[-1].projects == []

    await press(harness, "feed:unloaded:999", "m-old")  # another record's button
    await until(lambda: ("m-old", UNLOAD_STALE_TEXT) in harness.notifier.edits)
    assert service.last_feed == (255, 254)

    await press(harness, "feed:unloaded:1000", "m-ask")
    await until(lambda: ("m-ask", UNLOAD_DONE_TEXT) in harness.notifier.edits)
    assert service.last_feed is None
    await service.prepare_print(job.id)
    assert confirmations(harness.store) == 1


async def test_start_press_after_an_external_print_sends_nothing(harness):
    from bambu_mcp.messages import UNLOAD_ASK_TEXT

    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    await until(lambda: harness.store.outbox_count() == 0)
    external_feed(harness.store)  # an external print ran between the confirmation and the press

    await press(harness, f"start:{cid}:go")
    outcome = await pressed_to_the_end(harness, cid)

    assert outcome == "refused:preflight"
    assert harness.uploader.calls == [] and harness.links[-1].projects == []
    assert any(m["text"] == UNLOAD_ASK_TEXT for m in harness.notifier.sent)


async def test_external_job_after_an_external_print_is_not_blocked(harness):
    service, job, printer = await print_harness(harness)
    printer["print"]["vir_slot"][0]["tray_type"] = "PETG"  # the next pushall: PETG on the holder
    harness.store.map_slot(255, 254, harness.spool)
    result = json.loads(job.result_json)
    result["slot"].update(ams=255, slot=254)
    harness.store.update_job(job.id, result_json=json.dumps(result))
    external_feed(harness.store)
    await service.prepare_print(job.id)
    assert confirmations(harness.store) == 1


async def test_tray_changes_are_logged_once(harness, caplog):
    await harness.start()
    caplog.set_level(logging.INFO, logger="bambu_mcp.service")
    await harness.feed("pushall_idle", "pushall_idle")
    await harness.feed_report({"print": {"ams": {"tray_tar": "2"}}})
    await harness.feed_report({"print": {"ams": {"tray_tar": "2"}}})
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("tray_now")]
    assert lines == ["tray_now 255 tray_tar 255 (FINISH)", "tray_now 255 tray_tar 2 (FINISH)"]


def test_unload_press_parsing():
    from bambu_mcp.service import _unload_press

    assert _unload_press("feed:unloaded:1795956448") == 1795956448
    for bad in ("feed:unloaded:", "feed:unloaded:-1", "feed:unloaded:1:2", "feed:loaded:1", "feed:unloaded:" + "9" * 19):
        assert _unload_press(bad) is None


# -- the tab's start checklist (design 15.6) ---------------------------------------------------


async def test_prepare_keeps_the_checklist_facts_with_the_confirmation(harness):
    service, job, _printer = await print_harness(harness)
    cid = (await service.prepare_print(job.id)).confirm_id
    facts = json.loads(harness.store.confirmation(cid).payload_json)["facts"]
    assert facts.pop("plate_check")["reason"] == "no_reference"  # the empty-plate check's verdict
    assert facts == {
        "job_id": job.id, "name": job.name, "plate": 1, "slot": 1, "material": facts["material"],
        "color": "белый", "color_hex": "#FFFFFF", "grams": 14.0, "spool_grams": 1000,
        "minutes": 100, "cost": 9.57, "plate_type": "Textured PEI Plate",
    }
    assert facts["material"]


async def test_a_kit_plate_keeps_its_own_numbers(harness):
    service, job, _printer = await print_harness(harness, kit=True)
    cid = (await service.prepare_print(job.id, plate=2)).confirm_id
    facts = json.loads(harness.store.confirmation(cid).payload_json)["facts"]
    assert (facts["plate"], facts["grams"], facts["minutes"]) == (2, 5.0, 20)


async def test_the_apps_prepare_in_flight_is_named_until_it_ends(harness):
    service, job, printer = await print_harness(harness)
    await running(harness, printer)  # busy: the pre-flight refuses, the prepare ends
    assert service.app_preparing() is None
    assert service.start_prepare(job.id, 1) is True
    assert service.app_preparing() == {"job_id": job.id, "plate": 1}
    await until(lambda: service.app_notes)
    await until(lambda: service.app_preparing() is None)


async def test_a_failing_checklist_never_blocks_the_start(harness, monkeypatch):
    service, job, _printer = await print_harness(harness)
    def boom(*_args):
        raise ValueError("odd spool")
    monkeypatch.setattr(service, "_start_facts", boom)
    cid = (await service.prepare_print(job.id)).confirm_id
    assert json.loads(harness.store.confirmation(cid).payload_json)["facts"] is None


# -- slot presence: filament inserted into an empty slot (design 2026-11-28, 16.5a) ------


def _ams(bits: str) -> dict:
    """An AMS report: unit 0 with four trays, ``tray_exist_bits`` as given."""
    return {"print": {"ams": {"tray_exist_bits": bits, "ams": [
        {"id": "0", "tray": [{"id": str(i), "tray_type": "PETG"} for i in range(4)]}]}}}


async def test_first_report_only_records(harness):
    await harness.start()
    await harness.feed_report(_ams("7"))
    assert harness.store.slot_questions() == {}
    assert not any("вставили" in t for t in texts(harness.notifier))


async def test_insertion_asks_and_sends_one_text(harness):
    await harness.start()
    await harness.feed_report(_ams("5"))  # slots 1 and 3 loaded, 2 and 4 empty
    await harness.feed_report(_ams("7"))  # slot 2 loaded
    assert list(harness.store.slot_questions()) == [(0, 1)]
    inserted = [t for t in texts(harness.notifier) if "вставили" in t]
    assert len(inserted) == 1 and "слот 2" in inserted[0]


async def test_repeated_reports_send_once(harness):
    await harness.start()
    await harness.feed_report(_ams("5"))
    for _ in range(3):
        await harness.feed_report(_ams("7"))
    assert len([t for t in texts(harness.notifier) if "вставили" in t]) == 1


async def test_insertion_across_restart_is_asked(harness):
    harness.store.record_presence(0, 1, False, 1.0)
    await harness.start()
    await harness.feed_report(_ams("2"))
    assert list(harness.store.slot_questions()) == [(0, 1)]
    assert len([t for t in texts(harness.notifier) if "вставили" in t]) == 1


async def test_removal_keeps_mapping(harness):
    spool = harness.store.add_spool("SUNLU", "PETG", "синий", "#1E4FC8", "Generic PETG @BBL P2S", 700, 1000)
    harness.store.map_slot(0, 1, spool)
    await harness.start()
    await harness.feed_report(_ams("7"))
    await harness.feed_report(_ams("5"))
    assert harness.store.slot_spool(0, 1).id == spool
    assert harness.store.slot_questions() == {}


async def test_reports_without_exist_bits_change_nothing(harness):
    await harness.start()
    await harness.feed_report(_ams("5"))
    await harness.feed_report({"print": {"ams": {"ams": [{"id": "0", "tray": [{"id": "1", "tray_type": "PLA"}]}]}}})
    assert harness.store.slot_questions() == {}


# -- prints started elsewhere: grams from the file on the printer (2026-11-29) --------


class FakeFetcher:
    """``ftps.download`` stand-in: the stick holds ``files``."""

    def __init__(self, files: dict[str, bytes], error: Exception | None = None) -> None:
        self.files, self.error = files, error
        self.calls: list[dict] = []

    def __call__(self, host, serial, access_code, ca_file, pick, dest) -> str:
        name = pick(list(self.files))
        self.calls.append({"host": host, "serial": serial, "access_code": access_code, "picked": name})
        if self.error is not None:
            raise self.error
        if name is None:
            raise StorageReadError("no_file", "no match")
        Path(dest).write_bytes(self.files[name])
        return name


async def _foreign_print(harness, fetcher, *, sdcard=True, name="Spool Ring", percent=100, state="FINISH"):
    service, _job, printer = await print_harness(harness)
    service._fetcher = fetcher
    printer["print"].update(sdcard=sdcard, mc_percent=10)
    printer["print"]["ams"]["tray_now"] = "0"  # slot 1, the harness spool
    await _printing(harness, printer, task_id="5693", name=name)
    row = harness.store.history(None, 1)[0]
    await until(lambda: harness.store.print_by_id(row.id).plan_note is not None or harness.store.print_by_id(row.id).plan_g is not None)
    await until(lambda: not service._plan_tasks)  # its toolpaths too: the file goes after them
    printer["print"].update(mc_percent=percent)
    await running(harness, printer, task_id="5693", name=name, state=state)
    await until(lambda: harness.store.outbox_count() == 0)
    return service, harness.store.print_by_id(row.id)


async def test_a_foreign_file_that_did_not_read_at_the_start_is_read_at_the_end(harness):
    files = {"Spool Ring.gcode.3mf": sliced_bytes(((1, 600, (("1", "PETG", "20.0"),)),))}

    class Flaky(FakeFetcher):
        def __call__(self, *args):
            self.error = None if self.calls else RuntimeError("the printer was busy")
            return super().__call__(*args)

    fetcher = Flaky(files)
    service, row = await _foreign_print(harness, fetcher)
    await until(lambda: not service._plan_tasks)
    row = harness.store.print_by_id(row.id)
    assert len(fetcher.calls) == 2
    assert (row.grams, row.plan_note, row.spool_id) == (pytest.approx(20.0), None, harness.spool)


async def test_a_refill_is_told_with_the_share_of_each_spool(harness):
    service, job, printer = await print_harness(harness)
    other = add_spool(harness.store, slot=(0, 1))
    name = job.sliced_file.removesuffix(".gcode.3mf")
    printer["print"].update(mc_percent=1, layer_num=2)
    printer["print"]["ams"]["tray_now"] = "0"
    await _printing(harness, printer, name=name)
    printer["print"].update(mc_percent=50)
    printer["print"]["ams"]["tray_now"] = "1"
    await _printing(harness, printer, name=name)
    await running(harness, printer, name=name, state="FINISH")
    await until(lambda: harness.store.outbox_count() == 0)
    (told,) = [m["text"] for m in harness.notifier.sent if "другую катушку" in m["text"]]
    assert f"№{harness.spool} белый: 7 г" in told and f"№{other} белый: 7 г" in told
    assert f"Если катушка №{harness.spool} кончилась" in told


async def test_foreign_print_books_grams_and_cost_from_its_file(harness):
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_bytes(((1, 600, (("1", "PETG", "20.0"),)),))})
    _service, row = await _foreign_print(harness, fetcher)
    assert fetcher.calls[0]["picked"] == "Spool Ring.gcode.3mf"
    assert row.source == "external" and row.plan_g == 20.0 and row.grams == pytest.approx(20.0)
    assert row.spool_id == harness.spool
    assert harness.store.spools()[0].remaining_g == pytest.approx(980.0)
    finished = next(m["text"] for m in harness.notifier.sent if m["text"].startswith("✅"))
    assert "пластик" in finished
    assert not any((harness.settings.data_dir / "foreign").glob("*"))  # the copy is gone


async def test_foreign_print_failed_halfway_books_the_share(harness):
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_bytes(((1, 600, (("1", "PETG", "20.0"),)),))})
    _service, row = await _foreign_print(harness, fetcher, percent=50, state="FAILED")
    assert row.grams == pytest.approx(10.0)


async def test_foreign_print_without_usb_says_so(harness):
    fetcher = FakeFetcher({})
    _service, row = await _foreign_print(harness, fetcher, sdcard=False)
    assert fetcher.calls == [] and row.plan_note == "no_usb" and row.grams is None
    finished = next(m["text"] for m in harness.notifier.sent if m["text"].startswith("✅"))
    assert "пластик: граммы неизвестны, в принтере нет флешки" in finished


async def test_foreign_print_without_its_file_says_so(harness):
    fetcher = FakeFetcher({"other.gcode.3mf": b"x"})
    _service, row = await _foreign_print(harness, fetcher)
    assert row.plan_note == "no_file" and row.grams is None
    assert harness.store.spools()[0].remaining_g == pytest.approx(1000.0)


async def test_foreign_print_fetch_error_keeps_secrets_out(harness, caplog):
    fetcher = FakeFetcher({}, error=RuntimeError(f"boom {SECRETS.access_code}"))
    with caplog.at_level(logging.DEBUG):
        _service, row = await _foreign_print(harness, fetcher)
    assert row.plan_note == "ftps_failed"
    assert SECRETS.access_code not in caplog.text


async def test_our_own_print_never_reads_the_stick(harness):
    service, job, printer = await print_harness(harness)
    fetcher = FakeFetcher({})
    service._fetcher = fetcher
    name = f"{slug(job.name)}-{job.id}-p1"
    await _printing(harness, printer, task_id="5693", name=name)
    await asyncio.sleep(0.05)
    assert fetcher.calls == []


# -- toolpaths of a print started elsewhere (plan 2026-12-03-print-tab-visual, Task 13) --------------------

PATHS_GCODE = """; HEADER_BLOCK_START
G90
M83
; CHANGE_LAYER
; Z_HEIGHT: 0.2
G1 Z0.2
; FEATURE: Outer wall
G1 X20 Y10 E0.5
G1 X20 Y20 E0.5
"""


def sliced_with_paths(gcode: str = PATHS_GCODE) -> bytes:
    """sliced_bytes' one-plate file with G-code that draws."""
    src = zipfile.ZipFile(io.BytesIO(sliced_bytes(((1, 600, (("1", "PETG", "20.0"),)),))))
    buf = io.BytesIO()
    with src, zipfile.ZipFile(buf, "w") as z:
        for name in src.namelist():
            z.writestr(name, gcode if name == "Metadata/plate_1.gcode" else src.read(name))
    return buf.getvalue()


def _paths_of(harness, print_id: int) -> Path:
    return harness.settings.data_dir / "foreign" / f"print-{print_id}.toolpath.bin"


async def test_foreign_print_gets_its_toolpaths_from_the_same_file(harness):
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_with_paths()})
    harness.settings.data_dir.joinpath("foreign").mkdir(parents=True, exist_ok=True)
    old = _paths_of(harness, 999)
    old.write_bytes(b"CWTPold")  # an earlier print started elsewhere
    service, row = await _foreign_print(harness, fetcher, state="RUNNING")
    assert row.plan_g == 20.0 and len(fetcher.calls) == 1  # one fetch for the grams and the toolpaths
    assert _paths_of(harness, row.id).read_bytes()[:4] == b"CWTP"
    assert not old.exists()  # only the current print's file stays
    assert sorted(p.name for p in (harness.settings.data_dir / "foreign").iterdir()) == [f"print-{row.id}.toolpath.bin"]
    status = app_api.build_snapshot(service, harness.store, harness.settings, harness.clock.now.timestamp())["status"]
    assert status["toolpath_print"] == row.id and status["toolpath_plate"] == 1 and status["job_id"] is None


async def test_foreign_toolpaths_are_built_once_per_print(harness, monkeypatch):
    calls = []
    real = service_module.foreign_toolpaths

    def counted(*a):
        calls.append(a[2])
        return real(*a)

    monkeypatch.setattr(service_module, "foreign_toolpaths", counted)
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_with_paths()})
    service, row = await _foreign_print(harness, fetcher, state="RUNNING")
    await service._build_foreign_paths(row.id, Path("never-read"), harness.settings.data_dir / "foreign")
    assert calls == [row.id]


async def test_a_foreign_file_read_at_the_end_draws_no_toolpaths(harness):
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_with_paths()})
    service, _job, printer = await print_harness(harness)
    service._fetcher = fetcher
    printer["print"].update(mc_percent=10)
    printer["print"]["ams"]["tray_now"] = "0"
    await _printing(harness, printer, task_id="5693", name="Spool Ring")
    row = harness.store.history(None, 1)[0]
    await until(lambda: not service._plan_tasks and harness.store.print_by_id(row.id).plan_g is not None)
    _paths_of(harness, row.id).unlink()
    service._paths_for = None  # as after a restart mid-print
    harness.store.set_print_fields(row.id, plan_g=None)
    printer["print"].update(mc_percent=100)
    await running(harness, printer, task_id="5693", name="Spool Ring", state="FINISH")
    await until(lambda: harness.store.print_by_id(row.id).grams is not None)
    await until(lambda: not service._plan_tasks)
    assert len(fetcher.calls) == 2 and not _paths_of(harness, row.id).exists()


async def test_foreign_toolpaths_over_the_file_cap_are_skipped_and_logged_once(harness, monkeypatch, caplog):
    from bambu_mcp import foreign

    monkeypatch.setattr(foreign, "TOOLPATH_MAX_FILE", 100)
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_with_paths()})
    with caplog.at_level(logging.WARNING):
        _service, row = await _foreign_print(harness, fetcher)
    assert row.plan_g == 20.0  # the grams do not wait on the toolpaths
    assert not _paths_of(harness, row.id).exists()
    assert caplog.text.count(f"print {row.id}: toolpaths not written") == 1


async def test_foreign_toolpaths_over_the_segment_cap_are_not_written(harness, monkeypatch):
    from bambu_mcp import foreign

    monkeypatch.setattr(foreign, "TOOLPATH_SEGMENTS", 1)
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_with_paths()})
    _service, row = await _foreign_print(harness, fetcher)
    assert row.plan_g == 20.0 and not _paths_of(harness, row.id).exists()


async def test_foreign_fetch_failure_builds_no_toolpaths(harness):
    fetcher = FakeFetcher({}, error=RuntimeError("boom"))
    service, row = await _foreign_print(harness, fetcher, state="RUNNING")
    assert row.plan_note == "ftps_failed"
    assert not any((harness.settings.data_dir / "foreign").glob("*.toolpath.bin"))
    status = app_api.build_snapshot(service, harness.store, harness.settings, harness.clock.now.timestamp())["status"]
    assert "toolpath" not in status  # the stage stays on the camera frame


# -- mid-print progress and "📷 Снимок сейчас" (2026-11-29) -------------------------


async def _halfway(harness, *, left=60, settings=None):
    service, _job, printer = await print_harness(harness)
    if settings is not None:
        service._settings = settings
    printer["print"].update(mc_percent=10, mc_remaining_time=120)
    await _printing(harness, printer, task_id="5693", name="Spool Ring")
    printer["print"].update(mc_percent=50, mc_remaining_time=left)
    await running(harness, printer, task_id="5693", name="Spool Ring")
    await until(lambda: harness.store.outbox_count() == 0)
    return service, printer


def _halfway_messages(harness) -> list[dict]:
    return [m for m in harness.notifier.sent if m["text"].startswith("🕐")]


async def test_halfway_message_with_a_frame_and_a_snapshot_button(harness):
    await _halfway(harness)
    (message,) = _halfway_messages(harness)
    assert "Готово 50%, осталось 1 ч 00 мин" in message["text"]
    assert message["files"] == [("snapshot.jpg", JPEG)]
    assert plain(message["buttons"]) == [[("snap:5693", "📷 Снимок сейчас")]]
    assert message["once"] is False and message["expires_in"] is not None


async def test_halfway_skipped_for_a_short_print(harness):
    await _halfway(harness, left=10)
    assert _halfway_messages(harness) == []


async def test_halfway_off_in_settings(harness):
    settings = replace(Settings(data_dir=harness.settings.data_dir), halfway_message=False)
    await _halfway(harness, settings=replace(harness.settings, halfway_message=False))
    assert _halfway_messages(harness) == [] and settings


async def test_first_layer_message_carries_the_snapshot_button(harness):
    _service, _job, printer = await print_harness(harness)
    printer["print"].update(layer_num=1)
    await _printing(harness, printer, task_id="5693", name="Spool Ring")
    printer["print"].update(layer_num=2)
    await running(harness, printer, task_id="5693", name="Spool Ring")
    await until(lambda: harness.store.outbox_count() == 0)
    (message,) = [m for m in harness.notifier.sent if m["text"].startswith("🧱")]
    assert plain(message["buttons"]) == [[("snap:5693", "📷 Снимок сейчас")]] and message["once"] is False


async def test_snap_press_sends_a_frame_at_most_once_a_minute(harness):
    service, printer = await _halfway(harness)
    sent = len(harness.notifier.sent)
    await press(harness, "snap:5693", "m9")
    await until(lambda: len(harness.notifier.sent) == sent + 1)
    frame = harness.notifier.sent[-1]
    assert frame["files"] == [("snapshot.jpg", JPEG)] and "Spool Ring" in frame["text"] and "50%" in frame["text"]
    await press(harness, "snap:5693", "m9")
    await asyncio.sleep(0.05)
    await until(lambda: harness.store.outbox_count() == 0)
    assert len(harness.notifier.sent) == sent + 1  # the same minute
    harness.clock.advance(seconds=61)
    await press(harness, "snap:5693", "m9")
    await until(lambda: len(harness.notifier.sent) == sent + 2)


async def test_snap_press_on_the_started_message_puts_its_buttons_back(harness):
    _service, _printer = await _halfway(harness)
    message_id, message = _control_message(harness, "5693")
    edits = len(harness.notifier.edits)
    await press(harness, "snap:5693", message_id)
    await until(lambda: len(harness.notifier.edits) > edits)
    assert harness.notifier.edits[-1] == (message_id, message["text"])
    assert plain(harness.notifier.edit_buttons[-1])[1] == [("snap:5693", "📷 Снимок сейчас")]


async def test_snap_press_after_the_print_still_sends_a_frame(harness):
    _service, printer = await _halfway(harness)
    await running(harness, printer, task_id="5693", name="Spool Ring", state="FINISH")
    await until(lambda: harness.store.outbox_count() == 0)
    sent = len(harness.notifier.sent)
    harness.clock.advance(seconds=61)
    await press(harness, "snap:5693", "m9")
    await until(lambda: len(harness.notifier.sent) == sent + 1)
    assert harness.notifier.sent[-1]["files"] == [("snapshot.jpg", JPEG)]
    assert "snap" not in "".join(harness.events)  # never a printer command


async def test_foreign_print_whose_start_was_missed_reads_its_file_at_the_end(harness):
    fetcher = FakeFetcher({"Spool Ring.gcode.3mf": sliced_bytes(((1, 600, (("1", "PETG", "20.0"),)),))})
    service, _job, printer = await print_harness(harness)
    service._fetcher = fetcher
    printer["print"].update(mc_percent=10)
    printer["print"]["ams"]["tray_now"] = "0"
    await _printing(harness, printer, task_id="5693", name="Spool Ring")
    row = harness.store.history(None, 1)[0]
    await until(lambda: harness.store.print_by_id(row.id).plan_g is not None)
    await until(lambda: not service._plan_tasks)
    harness.store.set_print_fields(row.id, plan_g=None)  # as if the service restarted before reading
    printer["print"].update(mc_percent=100)
    await running(harness, printer, task_id="5693", name="Spool Ring", state="FINISH")
    await until(lambda: harness.store.print_by_id(row.id).grams is not None)
    assert harness.store.print_by_id(row.id).grams == pytest.approx(20.0)
    assert len(fetcher.calls) == 2
# -- toolpaths (spec 18.4) ------------------------------------------------------------------


class ToolpathSlicer(PrintSlicer):
    def __init__(self, data: bytes, toolpath: bytes | Exception | None = b"CWTPfresh") -> None:
        super().__init__(data)
        self.toolpath = toolpath
        self.toolpath_fetches: list[tuple[str, Path]] = []
        self.on_fetch = None

    async def fetch_toolpath(self, name, dest, max_bytes=5 * 2**20):
        self.toolpath_fetches.append((name, dest))
        if self.on_fetch is not None:
            self.on_fetch()
        if isinstance(self.toolpath, Exception):
            raise self.toolpath
        dest.write_bytes(self.toolpath)


def _toolpath_service(tmp_path, toolpath=b"CWTPfresh", name="lamp-arm-1-p1.toolpath.bin"):
    data = sliced_bytes(PART_PLATES)
    slicer = ToolpathSlicer(data, toolpath)
    slicer.outcomes = [replace(ok(), sha256=sha(data), toolpath=name)]
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    return service, store, slicer


async def test_slice_fetches_the_toolpaths_with_the_job(tmp_path):
    from bambu_mcp.jobs import job_dir
    service, store, slicer = _toolpath_service(tmp_path)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert job.status == "sliced"
    path = job_dir(service._settings, job.id) / "toolpath.bin"
    assert path.read_bytes() == b"CWTPfresh"
    assert slicer.toolpath_fetches == [("lamp-arm-1-p1.toolpath.bin", path)]
    store.close()


async def test_a_reslice_without_toolpaths_removes_the_old_file(tmp_path):
    from bambu_mcp.jobs import job_dir
    service, store, slicer = _toolpath_service(tmp_path, name=None)
    job = add_job(store, service._settings)
    old = job_dir(service._settings, job.id) / "toolpath.bin"
    old.write_bytes(b"CWTPold")
    job = await service.slice_job(job.id)
    assert job.status == "sliced"
    assert not old.exists() and slicer.toolpath_fetches == []
    store.close()


async def test_a_failed_toolpath_fetch_keeps_the_slice(tmp_path):
    from bambu_mcp.jobs import job_dir
    service, store, slicer = _toolpath_service(tmp_path, toolpath=FetchError("gone", "ПК не отдал траектории"))
    job = add_job(store, service._settings)
    old = job_dir(service._settings, job.id) / "toolpath.bin"
    old.write_bytes(b"CWTPold")
    job = await service.slice_job(job.id)
    assert job.status == "sliced"
    assert not old.exists()
    assert (job_dir(service._settings, job.id) / "toolpath.failed").is_file()  # the tab tells it from an older slice
    store.close()


async def test_kept_toolpaths_clear_an_earlier_failure(tmp_path):
    from bambu_mcp.jobs import job_dir
    service, store, slicer = _toolpath_service(tmp_path)
    job = add_job(store, service._settings)
    failed = job_dir(service._settings, job.id) / "toolpath.failed"
    failed.write_bytes(b"")
    job = await service.slice_job(job.id)
    assert job.status == "sliced" and not failed.exists()
    store.close()


async def test_a_slice_without_a_toolpath_name_is_no_failure(tmp_path):
    """An agent that names no toolpaths (older than them): the tab still says they come with a new slice."""
    from bambu_mcp.jobs import job_dir
    service, store, slicer = _toolpath_service(tmp_path, name=None)
    job = add_job(store, service._settings)
    failed = job_dir(service._settings, job.id) / "toolpath.failed"
    failed.write_bytes(b"")
    job = await service.slice_job(job.id)
    assert job.status == "sliced" and not failed.exists()
    store.close()


async def test_a_failed_slice_removes_the_old_toolpaths(tmp_path):
    from bambu_mcp.jobs import job_dir
    service, store, slicer = _toolpath_service(tmp_path)
    slicer.outcomes = [SliceOutcome("failed", detail="object outside the plate")]
    job = add_job(store, service._settings)
    old = job_dir(service._settings, job.id) / "toolpath.bin"
    old.write_bytes(b"CWTPold")
    await service.slice_job(job.id)
    assert not old.exists()
    store.close()



async def test_toolpaths_are_fetched_before_the_job_is_sliced(tmp_path):
    """A re-slice claimed right after FINISH must never meet this slice's fetch still running."""
    service, store, slicer = _toolpath_service(tmp_path)
    job = add_job(store, service._settings)
    seen = []
    slicer.on_fetch = lambda: seen.append(store.job(job.id).status)
    job = await service.slice_job(job.id)
    assert seen == ["slicing"] and job.status == "sliced"
    store.close()


# -- multi-colour jobs ------------------------------------------------------------------

MULTI = [
    {"index": 1, "material": "PETG", "color": "#FFFFFF"},
    {"index": 3, "material": "PETG", "color": "#1E4FC8"},
]


def add_multi_job(store: Store, settings: Settings):
    return add_job(store, settings, filaments=MULTI, source={"kind": "3mf", "declared_filaments": 4})


async def test_multi_proposal_lists_each_colour_with_its_slot(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    text = await service.propose(job.id)
    await drain(service)
    assert "Цвет 1" in text and "Цвет 3" in text
    assert "слот 1" in text and "слот 2" in text
    ids = notifier.button_ids(0)
    assert f"job:{job.id}:fpick:1" in ids and f"job:{job.id}:fpick:3" in ids
    assert not [i for i in ids if ":slot:" in i]
    store.close()


async def test_multi_plan_presets_and_colours_per_declared_filament(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert {i: (c.ams, c.slot) for i, c in plan.choices.items()} == {1: (0, 0), 3: (0, 1)}
    assert plan.presets == (PRESET, PRESET, BLUE_PRESET, PRESET)
    assert plan.colors == ("#FFFFFF", "#FFFFFF", "#1E4FC8", "#FFFFFF")
    store.close()


async def test_multi_propose_with_slots_stores_them(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    await service.propose(job.id, slots={3: 1, 1: 2})
    assert json.loads(store.job(job.id).slots_json) == {"1": 2, "3": 1}
    plan = service._plan(store.job(job.id), None, "standard")
    assert {i: c.slot for i, c in plan.choices.items()} == {1: 1, 3: 0}
    store.close()


async def test_slot_and_slots_are_not_mixed_up(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    multi = add_multi_job(store, service._settings)
    single = add_job(store, service._settings)
    with pytest.raises(ValueError, match="slots="):
        await service.propose(multi.id, slot=2)
    with pytest.raises(ValueError, match="one filament"):
        await service.propose(single.id, slots={1: 2})
    store.close()


async def test_single_job_plan_has_no_choices(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.choices == {} and plan.presets == () and plan.colors == ()
    store.close()


async def test_fpick_and_fslot_presses_change_one_colour(harness):
    harness.slicer, harness.waker = FakeSlicer(), FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    add_spool(harness.store)
    add_blue_spool(harness.store)
    job = add_multi_job(harness.store, harness.settings)
    queue = harness.notifier.press_queue
    await queue.put(Press(1, "m4", f"job:{job.id}:fpick:3", T0))
    await until(lambda: harness.notifier.sent)
    picker = harness.notifier.sent[0]
    assert "Цвет 3" in picker["text"]
    assert [b.id for b in flat_buttons(picker["buttons"])] == [f"job:{job.id}:fslot:3:1", f"job:{job.id}:fslot:3:2"]
    await queue.put(Press(2, "m5", f"job:{job.id}:fslot:3:1", T0))
    await until(lambda: harness.store.job(job.id).slots_json is not None)
    assert json.loads(harness.store.job(job.id).slots_json) == {"3": 1}
    await until(lambda: len(harness.notifier.sent) >= 2 or harness.notifier.edits)


@pytest.mark.parametrize("bad", ["синий", "#1E4FC", "1E4FC8"])
async def test_multi_plan_refuses_a_spool_colour_that_is_not_hex(tmp_path, bad):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    blue = add_blue_spool(store)
    store.update_spool(blue, color_hex=bad)
    job = add_multi_job(store, service._settings)
    with pytest.raises(ValueError) as e:
        service._plan(job, None, "standard")
    assert f"№{blue}" in str(e.value) and "update_spool" in str(e.value) and "#RRGGBB" in str(e.value)
    store.close()


async def test_multi_plan_takes_a_lower_case_spool_colour(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    blue = add_blue_spool(store)
    store.update_spool(blue, color_hex="#1e4fc8")
    job = add_multi_job(store, service._settings)
    assert service._plan(job, None, "standard").colors[2] == "#1E4FC8"
    store.close()


async def test_multi_proposal_keeps_within_max_buttons(tmp_path):
    from bambu_mcp.service import MAX_BUTTONS

    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    many = {i: plan.choices[1] for i in range(1, 17)}  # MAX_FILAMENTS colours
    _text, rows = service._proposal(job, replace(plan, choices=many))
    ids = [b.id for row in rows for b in row]
    assert len(ids) <= MAX_BUTTONS
    assert [i for i in ids if ":fpick:" in i] == [f"job:{job.id}:fpick:{n}" for n in range(1, 17)]
    store.close()


async def test_multi_proposal_with_two_colours_keeps_the_goal_rows(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    _text, rows = service._proposal(job, service._plan(job, None, "standard"))
    assert len([b for row in rows for b in row if ":goal:" in b.id]) == 8
    store.close()


async def _multi_press_harness(harness):
    harness.slicer, harness.waker = FakeSlicer(), FakeWaker()
    harness.settings = job_settings(harness.settings.data_dir)
    service = await harness.start()
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    add_spool(harness.store)
    add_blue_spool(harness.store)
    return service, add_multi_job(harness.store, harness.settings)


@pytest.mark.parametrize("button", ["fpick:3", "fslot:3:1"])
async def test_a_refused_colour_press_tells_the_owner(harness, button):
    service, job = await _multi_press_harness(harness)

    def refuse(*_a, **_k):
        raise ValueError("job manifest is broken")

    service._plan = refuse
    await harness.notifier.press_queue.put(Press(1, "m4", f"job:{job.id}:{button}", T0))
    await until(lambda: harness.notifier.sent)
    text = harness.notifier.sent[0]["text"]
    assert "Не получилось выбрать слот для цвета 3" in text and "job manifest is broken" in text
    assert harness.store.job(job.id).slots_json is None


async def test_a_press_for_a_colour_the_job_does_not_use_tells_the_owner(harness):
    _service, job = await _multi_press_harness(harness)
    await harness.notifier.press_queue.put(Press(1, "m4", f"job:{job.id}:fpick:2", T0))
    await until(lambda: harness.notifier.sent)
    assert "Цвет 2 в «" in harness.notifier.sent[0]["text"] and "не печатается" in harness.notifier.sent[0]["text"]


async def test_multi_slice_sends_a_preset_and_colour_per_declared_filament(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    await service.slice_job(job.id)
    (req,) = service._slicer.requests
    assert req.filaments == (PRESET, PRESET, BLUE_PRESET, PRESET)
    assert req.colors == ("#FFFFFF", "#FFFFFF", "#1E4FC8", "#FFFFFF")
    assert req.filament == PRESET
    store.close()


async def test_single_slice_sends_no_filament_list(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    (req,) = service._slicer.requests
    assert req.filaments == () and req.colors == ()
    store.close()


async def test_an_old_agent_is_named_when_it_refuses_the_filament_list(tmp_path):
    old = FakeSlicer(SliceOutcome("failed", detail="422: unknown job field: colors"))
    service, store, notifier = job_service(tmp_path, slicer=old)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert store.job(job.id).status == "slice_failed"
    assert any("обнови slice-agent на ПК" in m["text"] for m in notifier.sent)
    store.close()


MULTI_PLATES = ((1, 6000, (("1", "PETG", "9.0"), ("3", "PETG", "5.0"))),)


def multi_sliced(harness, blue: int):
    job = add_multi_job(harness.store, harness.settings)
    name = f"{slug(job.name)}-{job.id}-p1.gcode.3mf"
    body = {
        "plates": [{"index": 1, "minutes": 100.0, "grams": {"1": 9.0, "3": 5.0}}],
        "slot": {"ams": 0, "slot": 0, "spool_id": harness.spool, "tray_type": "PETG", "color": "белый", "warning": None},
        "slots": {
            "1": {"ams": 0, "slot": 0, "spool_id": harness.spool, "tray_type": "PETG"},
            "3": {"ams": 0, "slot": 1, "spool_id": blue, "tray_type": "PETG"},
        },
        "declared": 4,
        "material": "PETG", "plate_type": "Textured PEI Plate", "nozzle": "0.4", "file_sha256": sha(harness.data),
    }
    harness.store.update_job(job.id, status="sliced", sliced_file=name, result_json=json.dumps(body, ensure_ascii=False))
    return harness.store.job(job.id)


async def test_multi_prepare_binds_the_mapping_and_the_start_maps_each_filament(harness):
    service, _single, _printer = await print_harness(harness, plates=MULTI_PLATES)
    blue = add_blue_spool(harness.store)
    job = multi_sliced(harness, blue)
    link = harness.links[-1]
    result = await service.prepare_print(job.id)
    assert not any("Многоцветная печать ещё не проверена" in w for w in result.warnings)
    assert "🎨 Цвет 1" in result.text and "🎨 Цвет 3" in result.text and "слот 2" in result.text
    assert "⚠️ ⚠️" not in result.text
    conf = harness.store.confirmation(result.confirm_id)
    assert conf.gate_hash == gate_hash(
        sha(harness.data), 1, 0, 0, SECRETS.serial, "0.4", "Textured PEI Plate", slots={1: 1, 3: 2},
        spools={i: harness.store.slot_spool(0, s).id for i, s in ((1, 0), (3, 1))},
    )
    await until(lambda: harness.store.outbox_count() == 0)
    await press(harness, f"start:{result.confirm_id}:go")
    assert await pressed_to_the_end(harness, result.confirm_id) == "started"
    assert link.projects[0]["feeds"] == [(0, 0), None, (0, 1), None]


async def test_multi_prepare_refuses_a_wrong_material_in_one_slot(harness):
    service, _single, printer = await print_harness(harness, plates=MULTI_PLATES)
    blue = add_blue_spool(harness.store)
    job = multi_sliced(harness, blue)
    printer["print"]["ams"]["ams"][0]["tray"][1]["tray_type"] = "PLA"
    with pytest.raises(PrintRefused) as e:
        await service.prepare_print(job.id)
    assert any(line.startswith("Цвет 3: ") for line in e.value.lines)


async def test_multi_slice_records_the_slot_of_each_filament(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    await service.slice_job(job.id)
    result = json.loads(store.job(job.id).result_json)
    assert {k: (v["ams"], v["slot"]) for k, v in result["slots"].items()} == {"1": (0, 0), "3": (0, 1)}
    assert result["declared"] == 4
    store.close()


async def test_one_filament_that_is_not_the_first_is_mapped(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings, filaments=[{"index": 3, "material": "PETG", "color": "#FFFFFF"}],
                  source={"kind": "3mf", "declared_filaments": 4})
    plan = service._plan(job, None, "standard")
    assert set(plan.choices) == {3}
    assert plan.presets == (PRESET,) * 4
    store.close()


def test_an_invalid_catalogue_fails_the_start_before_anything_opens(monkeypatch, tmp_path):
    from bambu_mcp import service as service_module
    from bambu_mcp.catalogue import CatalogueError

    def bad_catalogue():
        raise CatalogueError("sunlu.toml: sunlu-petg: missing key 'brand'")

    def no_store(*args, **kwargs):
        raise AssertionError("the store opened before the catalogue was checked")

    monkeypatch.setattr(service_module, "load_builtin", bad_catalogue)
    monkeypatch.setattr(service_module, "Store", no_store)
    with pytest.raises(CatalogueError, match="sunlu.toml: sunlu-petg"):
        asyncio.run(service_module._amain(Secrets(access_code="x", serial="y", host="z"), Settings(data_dir=str(tmp_path))))


# -- linked spools: generated filament presets (filament KB stage 2) ---------------------

SUNLU = "SUNLU PETG @BBL P2S"
GENERIC = "Generic PETG @BBL P2S"
OLD_AGENT_KB = "обнови slice-agent на ПК: он не знает пресеты из базы"


def link_spool(store: Store, spool: int, colour: str | None = "black") -> None:
    store.update_spool(spool, line_id="sunlu-petg", colour_slug=colour)


def calibrate(store: Store, scope: str = "line", key: str = "", **values) -> None:
    store.add_calibration(
        "sunlu-petg", scope, key, "p2s", "0.4", "standard", values or {"filament_flow_ratio": 0.97},
        "flow", date(2026, 12, 3), None, T0,
    )


async def test_linked_spool_slices_with_its_generated_preset(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU, GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    calibrate(store)
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "sliced"
    (req,) = slicer.requests
    assert req.filament == SUNLU
    assert req.filament_overrides == ({"filament_flow_ratio": 0.97},)
    assert req.filament_names == ("BMCP SUNLU PETG black @P2S 0.4",)
    body = json.loads(req.to_json())
    assert body["filament_overrides"] == {"filament_flow_ratio": 0.97}
    assert body["filament_names"] == "BMCP SUNLU PETG black @P2S 0.4"
    assert json.loads(store.job(job.id).result_json)["filament"] == SUNLU
    store.close()


async def test_sliced_result_records_presets(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU, GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    calibrate(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    (entry,) = json.loads(job.result_json)["filament_presets"]
    assert entry["index"] == 1 and entry["name"] == "BMCP SUNLU PETG black @P2S 0.4"
    assert re.fullmatch(r"[0-9a-f]{64}", entry["values_sha256"])
    (res,) = service._plan(job, None, "standard").resolutions
    canonical = json.dumps({"base": res.base, "values": res.overrides()}, sort_keys=True, separators=(",", ":"))
    assert entry["values_sha256"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    store.close()


async def test_sliced_result_records_unlinked_presets_as_null(tmp_path):
    service, store, _notifier = job_service(tmp_path, slicer=FakeSlicer())
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert json.loads(job.result_json)["filament_presets"] == [{"index": 1, "name": None, "values_sha256": None}]
    store.close()


async def test_multi_sliced_result_records_a_preset_per_filament(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU, GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    add_spool(store)
    link_spool(store, add_blue_spool(store), "blue")
    job = await service.slice_job(add_multi_job(store, service._settings).id)
    presets = json.loads(job.result_json)["filament_presets"]
    assert [p["index"] for p in presets] == [1, 2, 3, 4]
    assert [p["name"] for p in presets] == [None, None, "BMCP SUNLU PETG blue @P2S 0.4", None]
    assert presets[2]["values_sha256"] and presets[0]["values_sha256"] is None
    store.close()


async def test_linked_plan_carries_its_resolution(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    (res,) = plan.resolutions
    assert res is not None and res.preset_name == "BMCP SUNLU PETG black @P2S 0.4"
    assert plan.filament == SUNLU  # no bases known yet: the vendor base
    store.close()


def today_json(job_id: int, settings: dict, **multi) -> bytes:
    """The request JSON as the service sent it before filament KB stage 2."""
    from bambu_mcp.service import PROCESS_SET

    return json.dumps({
        "job_id": job_id, "name": "lamp-arm", "kit": False, "plates": [1], "nozzle": "0.4",
        "process_set": PROCESS_SET, "filament": PRESET, "plate_type": "Textured PEI Plate",
        "overrides": settings, **multi,
    }).encode("utf-8")


async def test_unlinked_spool_request_is_as_today(tmp_path):
    slicer = FakeSlicer(bases=frozenset({GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    add_spool(store)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.resolutions == (None,)
    await service.slice_job(job.id)
    (req,) = slicer.requests
    assert req.to_json() == today_json(job.id, plan.settings)
    assert req.filament == PRESET and not req.has_copy
    assert slicer.bases_calls == 0  # an unlinked job never asks: an older agent keeps working
    store.close()


async def test_unlinked_multi_spools_request_is_as_today(tmp_path):
    slicer = FakeSlicer(bases=frozenset({GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    add_spool(store)
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.resolutions == (None, None, None, None)
    await service.slice_job(job.id)
    (req,) = slicer.requests
    assert req.to_json() == today_json(
        job.id, plan.settings,
        filaments=[PRESET, PRESET, BLUE_PRESET, PRESET], colors=["#FFFFFF", "#FFFFFF", "#1E4FC8", "#FFFFFF"],
    )
    assert slicer.bases_calls == 0
    store.close()


async def test_multi_colour_with_two_linked_spools_of_different_colours(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU, GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store), "black")
    link_spool(store, add_blue_spool(store), "blue")
    calibrate(store, "colour", "black", filament_flow_ratio=0.95)
    calibrate(store, "colour", "blue", filament_flow_ratio=0.99)
    job = add_multi_job(store, service._settings)
    await service.slice_job(job.id)
    (req,) = slicer.requests
    assert req.filaments == (SUNLU, SUNLU, SUNLU, SUNLU)
    assert req.filament_overrides == ({"filament_flow_ratio": 0.95}, None, {"filament_flow_ratio": 0.99}, None)
    assert req.filament_names == (
        "BMCP SUNLU PETG black @P2S 0.4", None, "BMCP SUNLU PETG blue @P2S 0.4", None,
    )
    body = json.loads(req.to_json())
    assert body["filament_overrides"][0] != body["filament_overrides"][2]
    store.close()


async def test_multi_colour_mixes_a_linked_and_an_unlinked_spool(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU, GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store), "black")
    add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    await service.slice_job(job.id)
    (req,) = slicer.requests
    assert req.filaments == (SUNLU, SUNLU, BLUE_PRESET, SUNLU)
    assert req.filament_names == ("BMCP SUNLU PETG black @P2S 0.4", None, None, None)
    store.close()


async def test_a_missing_vendor_base_falls_back_to_the_generic_one(tmp_path):
    slicer = FakeSlicer(bases=frozenset({GENERIC, "Generic PLA @BBL P2S"}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    (req,) = slicer.requests
    assert req.filament == GENERIC
    assert req.filament_names == ("BMCP SUNLU PETG black @P2S 0.4",)
    assert json.loads(store.job(job.id).result_json)["filament"] == GENERIC
    store.close()


async def test_bases_are_asked_once_awake_for_each_linked_slice_and_feed_the_next_plan(tmp_path):
    slicer = FakeSlicer(bases=frozenset({GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await service.slice_job(job.id)
    assert slicer.bases_calls == 2  # the fake keeps no cache of its own: SliceClient does
    assert service._plan(store.job(job.id), None, "standard").filament == GENERIC  # the cache serves the plan
    store.close()


@pytest.mark.parametrize("detail", [
    "422: unknown job field: filament_overrides", "unknown job field: filament_names",
])
async def test_an_old_agent_fails_a_linked_spool_and_slices_an_unlinked_one(tmp_path, detail):
    old = FakeSlicer(SliceOutcome("failed", detail=detail), ok())
    service, store, notifier = job_service(tmp_path, slicer=old)  # bases: None (no route)
    spool = add_spool(store)
    link_spool(store, spool)
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert store.job(job.id).status == "slice_failed"
    assert any(OLD_AGENT_KB in m["text"] for m in notifier.sent)
    assert old.requests[0].filament == SUNLU  # no bases list: the vendor base
    store.update_spool(spool, line_id=None)
    old.outcomes = [ok()]
    done = await service.slice_job(job.id)
    assert done.status == "sliced" and not old.requests[-1].has_copy
    store.close()


async def test_an_unknown_base_drops_the_cached_bases(tmp_path):
    slicer = FakeSlicer(SliceOutcome("failed", detail="unknown filament base: 'SUNLU PETG @BBL P2S'"),
                        bases=frozenset({SUNLU}))
    service, store, notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert store.job(job.id).status == "slice_failed"
    assert slicer.forgotten == 1
    assert not any(OLD_AGENT_KB in m["text"] for m in notifier.sent)
    store.close()


async def test_a_bad_override_is_named_not_blamed_on_an_old_agent(tmp_path):
    slicer = FakeSlicer(SliceOutcome("failed", detail="bad filament override: filament_flow_ratio out of range"),
                        bases=frozenset({SUNLU}))
    service, store, notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    texts = " ".join(m["text"] for m in notifier.sent)
    assert "filament" in texts and OLD_AGENT_KB not in texts
    store.close()


async def test_a_linked_spool_without_its_own_preset_still_slices(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store, preset=None))
    job = add_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "sliced" and slicer.requests[0].filament == SUNLU
    store.close()


async def test_an_agent_updated_after_a_404_slices_the_linked_spool_with_the_generic_base(tmp_path):
    slicer = FakeSlicer(SliceOutcome("failed", detail="422: unknown job field: filament_overrides"), ok())
    service, store, notifier = job_service(tmp_path, slicer=slicer)  # old agent: no bases
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    assert store.job(job.id).status == "slice_failed"
    assert any(OLD_AGENT_KB in m["text"] for m in notifier.sent)
    slicer.answer_bases, slicer.outcomes = frozenset({GENERIC}), [ok()]  # the owner updated slice-agent
    done = await service.slice_job(job.id)
    assert done.status == "sliced"
    assert slicer.requests[-1].filament == GENERIC
    assert slicer.requests[-1].filament_names == ("BMCP SUNLU PETG black @P2S 0.4",)
    store.close()


class LinkedEvalSlicer(EvalSlicer):
    def __init__(self, bases: frozenset[str]) -> None:
        super().__init__()
        self.answer = bases

    def known_bases(self):
        return None

    def forget_bases(self) -> None:
        pass

    async def bases(self):
        return self.answer


async def test_every_evaluation_variant_carries_the_generated_preset(tmp_path):
    slicer = LinkedEvalSlicer(frozenset({GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer, FakeWaker())
    link_spool(store, add_spool(store))
    calibrate(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    await service.evaluate(job.id)
    assert len(slicer.requests) == 6
    assert {r.filament for r in slicer.requests} == {GENERIC}
    assert [r.filament_overrides for r in slicer.requests] == [({"filament_flow_ratio": 0.97},)] * 6
    assert {r.filament_names for r in slicer.requests} == {("BMCP SUNLU PETG black @P2S 0.4",)}
    store.close()


async def test_a_resolution_that_fails_once_awake_tells_the_owner_why(tmp_path, monkeypatch):
    import bambu_mcp.service as service_module

    real = service_module.resolve

    def refuse(spool, catalogue, calibrations, profile, nozzle, bases):
        if bases is not None:
            raise ValueError("no Generic preset for material 'XYZ' of line sunlu-petg")
        return real(spool, catalogue, calibrations, profile, nozzle, bases)

    monkeypatch.setattr(service_module, "resolve", refuse)
    slicer = FakeSlicer(bases=frozenset({GENERIC}))
    service, store, notifier = job_service(tmp_path, slicer=slicer)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    await service.slice_job(job.id)
    await drain(service)
    stored = store.job(job.id)
    assert stored.status == "slice_failed" and "no Generic preset" in stored.error
    texts = " ".join(m["text"] for m in notifier.sent)
    assert "no Generic preset" in texts and "внутренняя ошибка сервиса" not in texts
    assert slicer.requests == []
    store.close()


async def test_a_linked_spool_without_its_own_preset_gets_a_slot_button(tmp_path):
    service, store, notifier = job_service(tmp_path)
    add_spool(store)
    linked = add_spool(store, preset=None, slot=(0, 1))
    link_spool(store, linked)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert linked in [u.spool.id for u in plan.usable]
    await service.propose(job.id)
    await drain(service)
    assert f"job:{job.id}:slot:2" in notifier.button_ids(0)
    store.close()


async def test_multi_picks_a_linked_spool_without_its_own_preset(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    blue = add_blue_spool(store)
    store.update_spool(blue, filament_preset=None)
    link_spool(store, blue, "blue")
    job = add_multi_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.choices[3].slot == 1 and plan.spools_by_filament[3].id == blue
    assert plan.presets == (PRESET, PRESET, SUNLU, PRESET)
    assert plan.resolutions[2] is not None
    store.close()


async def test_multi_slice_of_a_linked_spool_without_its_own_preset_sends_its_copy(tmp_path):
    slicer = FakeSlicer(bases=frozenset({SUNLU, GENERIC}))
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    add_spool(store)
    blue = add_blue_spool(store)
    store.update_spool(blue, filament_preset=None)
    link_spool(store, blue, "blue")
    calibrate(store, "colour", "blue", filament_flow_ratio=0.99, pressure_advance=0.03)
    job = add_multi_job(store, service._settings)
    done = await service.slice_job(job.id)
    assert done.status == "sliced"
    (req,) = slicer.requests
    assert req.filaments == (PRESET, PRESET, SUNLU, PRESET)
    assert req.filament_overrides == (None, None, {"filament_flow_ratio": 0.99, "pressure_advance": 0.03}, None)
    assert req.filament_names == (None, None, "BMCP SUNLU PETG blue @P2S 0.4", None)
    assert req.has_copy
    body = json.loads(req.to_json())
    assert body["filaments"] == [PRESET, PRESET, SUNLU, PRESET]
    assert body["filament_overrides"] == [None, None, {"filament_flow_ratio": 0.99, "pressure_advance": 0.03}, None]
    assert body["filament_names"] == [None, None, "BMCP SUNLU PETG blue @P2S 0.4", None]
    store.close()


# -- the proposal says where each filament's settings come from (Task 6) -------------------

async def test_linked_proposal_says_where_values_come_from(tmp_path):
    service, store, _notifier = job_service(tmp_path, slicer=FakeSlicer(bases=frozenset({SUNLU, GENERIC})))
    link_spool(store, add_spool(store))
    calibrate(store, filament_flow_ratio=0.98, pressure_advance=0.025)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    text, _rows = service._proposal(job, plan)
    assert "Пресет BMCP SUNLU PETG black @P2S 0.4: поток 0.98 и K 0.025 из калибровки 03.12" in text
    mine = text.split("Пресет BMCP", 1)[1].split("\n")[0]
    assert "—" not in mine and ";" not in mine


async def test_linked_proposal_without_nozzle_calibration_says_so(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert "Калибровки для сопла 0.4 нет" in text


async def test_linked_proposal_names_the_fallback_base(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    plan = service._resolved(service._plan(job, None, "standard"), lambda: frozenset({GENERIC}))
    text, _rows = service._proposal(job, plan)
    assert "всё из Generic PETG" in text
    assert "Базового пресета SUNLU для P2S нет, беру Generic PETG" in text


async def test_unlinked_proposal_text_is_unchanged(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    store.update_spool(add_spool(store), last_dried_on=T0.date().isoformat())  # no drying line in the proposal
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.resolutions == (None,)
    text, rows = service._proposal(job, plan)
    today, today_rows = service._proposal(job, replace(plan, resolutions=()))
    assert rows == today_rows
    assert text == f"{today}\nРучной пресет {PRESET}, без калибровки из базы"


async def test_multi_proposal_mixes_linked_and_manual_presets(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    blue = add_blue_spool(store)
    link_spool(store, blue, "blue")
    job = add_multi_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert "Цвет 3: пресет BMCP SUNLU PETG blue @P2S 0.4" in text
    assert "Цвет 1: ручной пресет Generic PETG @BBL P2S, без калибровки из базы" in text
    store.close()


# -- low-stock notice (filament KB stage 4, task 5) ---------------------------------------------


def _low_spool(store, remaining, *, price=750.0, seller=None, **fields):
    sid = store.add_spool("SUNLU", "PETG", "белый клей", "#FFFFFF", None, price, 1000.0, seller=seller)
    store.update_spool(sid, remaining_g=remaining, **fields)
    return sid


async def _low_check(harness, service):
    """Run the check, deliver the outbox, return (ids notified, texts sent)."""
    before = len(harness.notifier.sent)
    ids = service.check_low_stock()
    await until(lambda: harness.store.outbox_count() == 0)
    return ids, [m["text"] for m in harness.notifier.sent[before:]]


def _take(store: Store, spool_id: int, grams: float) -> None:
    left = next(s.remaining_g for s in store.spools(active_only=False) if s.id == spool_id)
    store.update_spool(spool_id, remaining_g=max(left - grams, 0.0))


async def test_low_stock_notifies_once_with_the_last_purchase(harness):
    service = await harness.start()  # its loop has run already: spools come after
    sid = _low_spool(harness.store, 140, seller="Rozetka")
    ids, sent = await _low_check(harness, service)
    assert ids == [sid]
    assert sent == [f"Катушка №{sid} SUNLU PETG белый клей: осталось 140 г. Последняя покупка 750 грн, продавец Rozetka."]
    stamp = harness.store.spools()[0].low_notified_at
    assert stamp == harness.clock.now.isoformat()
    assert await _low_check(harness, service) == ([], [])  # once
    assert harness.store.spools()[0].low_notified_at == stamp


async def test_low_stock_dedupe_key_carries_the_notified_stamp(harness):
    service = await harness.start()  # its loop has run already: spools come after
    sid = _low_spool(harness.store, 100)
    assert service.check_low_stock() == [sid]
    stamp = harness.store.spools()[0].low_notified_at
    assert harness.store.outbox_dedupes() == {f"low|{sid}|{stamp}"}


async def test_low_stock_without_seller_or_price_drops_that_part(harness):
    service = await harness.start()  # its loop has run already: spools come after
    plain = _low_spool(harness.store, 100)
    free = _low_spool(harness.store, 90, price=0.0, seller="Rozetka")
    _ids, sent = await _low_check(harness, service)
    assert sent == [
        f"Катушка №{plain} SUNLU PETG белый клей: осталось 100 г. Последняя покупка 750 грн.",
        f"Катушка №{free} SUNLU PETG белый клей: осталось 90 г.",
    ]


async def test_low_stock_shows_the_spool_currency(harness):
    service = await harness.start()  # its loop has run already: spools come after
    harness.store.set_currency("EUR", "€")
    _low_spool(harness.store, 100)
    harness.store.set_currency("UAH", "грн")  # the spool keeps the currency it was bought in
    _ids, sent = await _low_check(harness, service)
    assert sent[0].endswith("Последняя покупка 750 EUR.")


async def test_low_stock_threshold_per_spool_zero_off_and_default(harness):
    service = await harness.start()  # its loop has run already: spools come after
    above = _low_spool(harness.store, 140, low_stock_g=100)  # own threshold below the stock
    off = _low_spool(harness.store, 5, low_stock_g=0)
    own = _low_spool(harness.store, 300, low_stock_g=300)  # at the threshold counts
    default = _low_spool(harness.store, 150)  # config default 150, at it counts
    fine = _low_spool(harness.store, 151)
    ids, _sent = await _low_check(harness, service)
    assert ids == [own, default]
    assert {s.id for s in harness.store.spools() if s.low_notified_at} == {own, default}
    assert above not in ids and off not in ids and fine not in ids


async def test_low_stock_uses_the_config_default(harness):
    harness.settings = replace(harness.settings, low_stock_g=50)
    service = await harness.start()  # its loop has run already: spools come after
    sid = _low_spool(harness.store, 100)
    assert service.check_low_stock() == []
    harness.store.update_spool(sid, remaining_g=50)
    assert service.check_low_stock() == [sid]


async def test_low_stock_inactive_never_notifies(harness):
    service = await harness.start()  # its loop has run already: spools come after
    sid = _low_spool(harness.store, 10)
    harness.store.update_spool(sid, active=False)
    assert await _low_check(harness, service) == ([], [])
    assert harness.store.spools(active_only=False)[0].low_notified_at is None


async def test_low_stock_weighed_back_up_then_low_again_notifies_again(harness):
    service = await harness.start()  # its loop has run already: spools come after
    sid = _low_spool(harness.store, 100)
    assert (await _low_check(harness, service))[0] == [sid]
    harness.store.update_spool(sid, remaining_g=600)  # a weighing or a correction
    assert await _low_check(harness, service) == ([], [])
    assert harness.store.spools()[0].low_notified_at is None  # cleared
    harness.clock.advance(hours=1)
    _take(harness.store, sid, 500)  # a print books it below again
    ids, sent = await _low_check(harness, service)
    assert ids == [sid] and len(sent) == 1


async def test_low_stock_multicolour_print_notifies_each_crossing_spool_once(harness):
    service = await harness.start()  # its loop has run already: spools come after
    a = _low_spool(harness.store, 120)
    b = _low_spool(harness.store, 130)
    c = _low_spool(harness.store, 900)
    ids, sent = await _low_check(harness, service)
    assert ids == [a, b] and len(sent) == 2
    _take(harness.store, a, 10)  # a rebook of the same print: still low, no new message
    _take(harness.store, c, 10)
    assert await _low_check(harness, service) == ([], [])


async def test_low_stock_text_has_no_dash_or_semicolon(harness):
    service = await harness.start()  # its loop has run already: spools come after
    _low_spool(harness.store, 100, seller="Rozetka")
    _ids, sent = await _low_check(harness, service)
    assert "—" not in sent[0] and ";" not in sent[0]


async def test_low_stock_checked_after_the_spool_press_books_grams(harness):
    spool = harness.store.add_spool("Elegoo", "PETG", "Black", "#000000", None, 600.0, 200.0)
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    row = row_of(harness.store)
    harness.store.set_print_fields(row.id, grams=120.0)
    spool_mid = f"m{len(harness.notifier.sent)}"
    before = len(harness.notifier.sent)
    await harness.notifier.press_queue.put(Press(2, spool_mid, f"spool:{row.id}:{spool}", T0))
    await until(lambda: any("осталось 80 г" in m["text"] for m in harness.notifier.sent[before:]))
    assert harness.store.spools()[0].low_notified_at


def test_low_stock_loop_runs_every_ten_minutes():
    from bambu_mcp.service import LOW_STOCK_CHECK_INTERVAL_S

    assert LOW_STOCK_CHECK_INTERVAL_S == 600


# -- low-stock notice: fix round 1 --------------------------------------------------------------


async def test_low_stock_first_run_stamps_low_spools_silently(harness):
    old = _low_spool(harness.store, 100)  # already low before the service ever ran
    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    assert harness.store.outbox_count() == 0 and harness.notifier.sent == []
    assert harness.store.spools()[0].low_notified_at  # stamped, so it does not notify later
    assert service.check_low_stock() == []
    harness.store.update_spool(old, remaining_g=600)  # weighed above
    assert service.check_low_stock() == []
    _take(harness.store, old, 500)  # printed below again
    ids, sent = await _low_check(harness, service)
    assert ids == [old] and len(sent) == 1


async def test_low_stock_baseline_runs_once(harness):
    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    sid = _low_spool(harness.store, 100)  # added after the baseline: a real crossing
    assert service.check_low_stock() == [sid]


async def test_low_stock_check_failure_is_swallowed_and_rolled_back(harness, monkeypatch, caplog):
    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    sid = _low_spool(harness.store, 100)

    def boom(*args, **kwargs):
        raise RuntimeError("outbox down")

    monkeypatch.setattr(service, "_enqueue", boom)
    assert service.check_low_stock() == []
    assert "low-stock check failed" in caplog.text
    assert harness.store.spools()[0].low_notified_at is None  # nothing half done: it retries later
    monkeypatch.undo()
    assert service.check_low_stock() == [sid]


async def test_spool_tool_succeeds_when_the_low_stock_check_fails(harness, monkeypatch):
    sid = harness.store.add_spool("SUNLU", "PETG", "белый", "#FFFFFF", None, 700.0, 1000.0)

    async def camera():
        return None

    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    mcp = mcp_server.build_mcp(service, harness.store, harness.settings, camera)
    monkeypatch.setattr(service, "_enqueue", lambda *a, **k: 1 / 0)
    result = await mcp.call_tool("set_spool_weight", {"spool_id": sid, "remaining_g": 50.0})
    assert not result.is_error
    assert harness.store.spools()[0].remaining_g == 50.0  # the write stands, no error to retry


def _multi_job(store, a, b):
    job_id = store.add_job("Paw", "part", "{}", "a" * 64, T0)
    result = {
        "plates": [{"index": 1, "minutes": 30.0, "grams": {"1": 40.0, "3": 30.0}}],
        "slot": {"ams": 0, "slot": 0, "spool_id": a, "tray_type": "PLA", "color": "white"},
        "slots": {"1": {"ams": 0, "slot": 0, "spool_id": a, "tray_type": "PLA"},
                  "3": {"ams": 0, "slot": 1, "spool_id": b, "tray_type": "PLA"}},
        "declared": 4,
    }
    store.update_job(job_id, status="sliced", result_json=json.dumps(result))
    return job_id


def _job_event(kind, name, at):
    from bambu_mcp.events import Event

    state = replace(PrinterState.empty(), subtask_name=name, task_id="77", gcode_state="RUNNING", plate=1)
    return Event(kind, (name, "77", ""), at, state)


async def test_low_stock_multicolour_print_booking_notifies_each_crossing_spool_once(harness):
    from bambu_mcp.events import EventKind
    from bambu_mcp.journal import rebook_grams

    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    store = harness.store
    a = store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)
    b = store.add_spool("Elegoo", "PLA", "Ruby", "#D32F2F", None, 800.0, 1000.0)
    ok = store.add_spool("Elegoo", "PLA", "Grey", "#888888", None, 500.0, 1000.0)
    store.update_spool(a, remaining_g=170.0)  # 40 g leaves 130
    store.update_spool(b, remaining_g=160.0)  # 30 g leaves 130
    job_id = _multi_job(store, a, b)
    name = f"paw-{job_id}-p1"
    service._process(_job_event(EventKind.STARTED, name, T0))  # the real booking path
    await until(lambda: store.outbox_count() == 0)
    low = [m["text"] for m in harness.notifier.sent if m["text"].startswith("Катушка №")]
    assert sorted(low) == sorted([
        f"Катушка №{a} Elegoo PLA White: осталось 130 г. Последняя покупка 600 грн.",
        f"Катушка №{b} Elegoo PLA Ruby: осталось 130 г. Последняя покупка 800 грн.",
    ])
    assert next(s for s in store.spools() if s.id == ok).low_notified_at is None
    # The same print rebooked (grams corrected, a repeat event): still low, no second message.
    print_id = store.print_by_identity((name, "77", "")).id
    rebook_grams(store, print_id, next(s for s in store.spools() if s.id == a), 41.0)
    service._process(_job_event(EventKind.STARTED, name, T0 + timedelta(minutes=1)))
    service.check_low_stock()
    await until(lambda: store.outbox_count() == 0)
    assert len([m for m in harness.notifier.sent if m["text"].startswith("Катушка №")]) == 2


@pytest.mark.parametrize("gone", ["first", "second", "none"])
async def test_a_multicolour_print_asks_for_the_filament_without_a_spool(harness, gone):
    from bambu_mcp.events import EventKind

    service = await harness.start()
    store = harness.store
    a = store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)
    b = store.add_spool("Elegoo", "PLA", "Ruby", "#D32F2F", None, 800.0, 1000.0)
    store.add_spool("Elegoo", "PLA", "Grey", "#888888", None, 500.0, 1000.0)
    name = f"paw-{_multi_job(store, a, b)}-p1"
    if gone != "none":
        store.update_spool(a if gone == "first" else b, active=False)  # retired after the slice
    service._process(_job_event(EventKind.STARTED, name, T0))
    service._process(_job_event(EventKind.FINISHED, name, T0 + timedelta(hours=1)))
    await until(lambda: store.outbox_count() == 0)
    asked = [m for m in harness.notifier.sent if any(b.id.startswith("spool:") for r in m["buttons"] for b in r)]
    assert len(asked) == (0 if gone == "none" else 1)


async def test_low_stock_notice_comes_after_the_event_message(harness):
    from bambu_mcp.events import EventKind

    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    store = harness.store
    a = store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)
    b = store.add_spool("Elegoo", "PLA", "Ruby", "#D32F2F", None, 800.0, 1000.0)
    store.update_spool(a, remaining_g=170.0)
    store.update_spool(b, remaining_g=160.0)
    job_id = _multi_job(store, a, b)
    service._process(_job_event(EventKind.STARTED, f"paw-{job_id}-p1", T0))
    await until(lambda: store.outbox_count() == 0)
    order = [m["text"].startswith("Катушка №") for m in harness.notifier.sent]
    assert True in order and False in order
    assert order.index(False) < order.index(True)


async def test_low_stock_weigh_above_then_print_below_notifies_again(harness):
    from bambu_mcp.events import EventKind

    service = await harness.start()
    await until(lambda: harness.store.get_meta("low_stock_baseline") is not None)
    store = harness.store
    sid = store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0, line_id=None)
    store.update_spool(sid, tare_g=200.0, tare_source="measured", remaining_g=140.0)
    assert service.check_low_stock() == [sid]  # first crossing
    await until(lambda: store.outbox_count() == 0)
    # A real weighing above the threshold (gross 800 - tare 200 = 600 g) clears the mark.
    mcp = mcp_server.build_mcp(service, store, harness.settings, None)
    result = await mcp.call_tool("weigh_spool", {"spool_id": sid, "gross_g": 800.0})
    assert not result.is_error
    assert store.spools()[0].remaining_g == 600.0 and store.spools()[0].low_notified_at is None
    # A print booked from it takes it below the threshold again: a second message.
    store.update_spool(sid, remaining_g=190.0)
    job_id = store.add_job("Paw", "part", "{}", "a" * 64, T0)
    result_json = {
        "plates": [{"index": 1, "minutes": 30.0, "grams": {"PLA": 60.0}}],
        "slot": {"ams": 0, "slot": 0, "spool_id": sid, "tray_type": "PLA", "color": "white"},
    }
    store.update_job(job_id, status="sliced", result_json=json.dumps(result_json))
    harness.clock.advance(hours=1)
    service._process(_job_event(EventKind.STARTED, f"paw-{job_id}-p1", harness.clock.now))
    await until(lambda: store.outbox_count() == 0)
    low = [m["text"] for m in harness.notifier.sent if m["text"].startswith("Катушка №")]
    assert len(low) == 2 and low[1].startswith(f"Катушка №{sid} Elegoo PLA White: осталось 130 г.")


# -- owner tips in the proposal (stage 4, Task 6) ------------------------------------------

SUNLU_PETG_TIP = "Если открыта дольше 48 часов, посуши 4-6 часов перед печатью."


async def test_proposal_adds_the_first_tip_of_the_spools_line(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert text.count("Совет:") == 1
    assert f"Совет: {md_literal(SUNLU_PETG_TIP)}" in text.split("\n")
    assert "посуши" in text and "дольше 48" in text and "проскальзывает" not in text  # only the first tip
    mine = next(line for line in text.split("\n") if line.startswith("Совет:"))
    assert "—" not in mine and ";" not in mine


async def test_proposal_has_no_tip_for_an_unlinked_spool(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert "Совет" not in text


async def test_proposal_has_no_tip_for_a_line_that_left_the_catalogue(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    spool = add_spool(store)
    link_spool(store, spool)
    store.update_spool(spool, line_id="gone-line")
    job = add_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert "Совет" not in text


async def test_multi_proposal_shows_a_line_s_tip_once(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    link_spool(store, add_spool(store))
    blue = add_blue_spool(store)
    link_spool(store, blue, "blue")  # the same line as the first spool
    job = add_multi_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert text.count("Совет:") == 1


async def test_multi_proposal_tips_only_for_filaments_with_a_line(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)  # unlinked, filaments 1, 2 and 4
    link_spool(store, add_blue_spool(store), "blue")  # filament 3
    job = add_multi_job(store, service._settings)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert text.count("Совет:") == 1


async def test_proposal_goes_out_without_tips_when_the_catalogue_fails(tmp_path, monkeypatch, caplog):
    service, store, _notifier = job_service(tmp_path)
    link_spool(store, add_spool(store))
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")

    def broken(_store):
        raise RuntimeError("corrupt local catalogue")

    monkeypatch.setattr("bambu_mcp.service.catalogue_for", broken)
    text, rows = service._proposal(job, plan)
    assert "Совет" not in text and rows
    assert "tips failed" in caplog.text


# -- the empty-plate check (plan 2026-12-04-plate-check) -------------------------------------------

from plate_frames import plate as plate_frame  # noqa: E402

from bambu_mcp.plate_check import PlateCheckSettings  # noqa: E402
from bambu_mcp.plate_refs import PlateRefs  # noqa: E402

PART_ON_BED = (0.45, 0.40, 0.08, 0.10, 200)


def with_reference(harness, plate_type="Textured PEI Plate", **kw):
    PlateRefs.for_settings(harness.settings).save(plate_type, plate_frame(seed=1, **kw), T0.timestamp() - 3600)


async def sent_question(harness, service, job):
    result = await service.prepare_print(job.id)
    await until(lambda: harness.store.outbox_count() == 0)
    (message,) = [m for m in harness.notifier.sent if "Печатать" in m["text"]]
    return result, message


async def test_prepare_empty_plate_says_empty_without_frame(harness):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    harness.camera_image = plate_frame(seed=2)
    result, message = await sent_question(harness, service, job)
    assert result.text.split("\n")[-1] == "Стол пуст ✓ (по снимку). Кнопка действует 10 минут."
    assert message["files"] == []
    assert result.plate["status"] == "empty" and result.plate["reason"] is None


async def test_prepare_part_on_plate_warns_with_frame(harness):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    frame = plate_frame(seed=2, part=PART_ON_BED)
    harness.camera_image = frame
    result, message = await sent_question(harness, service, job)
    assert result.text.split("\n")[-1].startswith("⚠️ На столе что-то есть")
    assert message["files"] == [("plate.jpg", frame)]
    assert plain(message["buttons"])[0][0] == (f"start:{result.confirm_id}:go", GO_TEXT)
    assert result.plate["status"] == "occupied" and result.plate["blocks"]


async def test_prepare_without_reference_is_unsure_with_frame(harness):
    service, job, _printer = await print_harness(harness)
    frame = plate_frame(seed=2)
    harness.camera_image = frame
    result, message = await sent_question(harness, service, job)
    assert "нет снимка пустого стола для Textured PEI" in result.text
    assert message["files"] == [("plate.jpg", frame)]
    assert result.plate["reason"] == "no_reference"


async def test_prepare_camera_none_is_unsure_without_frame(harness):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    harness.camera_image = None
    result, message = await sent_question(harness, service, job)
    assert "камера не ответила. Посмотри на стол сам" in result.text
    assert message["files"] == [] and result.plate["reason"] == "camera"


async def test_prepare_camera_slow_times_out(harness):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    harness.settings.plate_check = PlateCheckSettings(timeout_s=0.05)
    harness.camera_delay = 1.0
    result, _message = await sent_question(harness, service, job)
    assert result.plate["reason"] == "camera" and "камера не ответила" in result.text


async def test_prepare_check_exception_never_blocks(harness, monkeypatch):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    harness.camera_image = plate_frame(seed=2)

    def boom(*_a, **_kw):
        raise RuntimeError("bug in the check")

    monkeypatch.setattr(service_module, "judge", boom)
    result, message = await sent_question(harness, service, job)
    assert result.plate["status"] == "unsure" and result.plate["reason"] == "error"
    assert plain(message["buttons"])[0][0][1] == GO_TEXT


async def test_prepare_light_off_is_unsure(harness):
    service, job, printer = await print_harness(harness)
    with_reference(harness)
    harness.camera_image = plate_frame(seed=2)
    printer["print"]["lights_report"] = [{"node": "chamber_light", "mode": "off"}]
    result, _message = await sent_question(harness, service, job)
    assert result.plate["reason"] == "light_off" and "свет в камере выключен" in result.text


async def test_prepare_check_disabled_keeps_old_line(harness):
    service, job, _printer = await print_harness(harness)
    harness.settings.plate_check = PlateCheckSettings(enabled=False)
    result, message = await sent_question(harness, service, job)
    assert result.text.split("\n")[-1] == "Проверь, что стол чистый и пустой. Кнопка действует 10 минут."
    assert result.plate is None and message["files"] == []


async def test_occupied_warning_does_not_change_the_press(harness):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    harness.camera_image = plate_frame(seed=2, part=PART_ON_BED)
    result, message = await sent_question(harness, service, job)
    assert message["files"]  # the question went out as a message with the bed frame

    await press(harness, f"start:{result.confirm_id}:go")
    assert await pressed_to_the_end(harness, result.confirm_id) == "started"
    assert harness.events == ["upload", "project_file"]
    assert len(harness.links[-1].projects) == 1
    # The photo question is edited by its message id like a text one (service-notify keeps its picture),
    # then «▶️ Печать началась» follows as its own message with the print's buttons and no picture.
    assert harness.notifier.edits == [("m1", UPLOADING)]
    started = [m for m in harness.notifier.sent if m["text"].startswith("▶️ Печать началась")]
    assert len(started) == 1 and started[0]["files"] == []


async def test_refused_prepare_takes_no_frame(harness):
    service, job, printer = await print_harness(harness)
    calls = []

    async def counting_camera():
        calls.append(1)
        return JPEG

    service._camera = counting_camera
    printer["print"].update(gcode_state="RUNNING")
    with pytest.raises(PrintRefused):
        await service.prepare_print(job.id)
    assert calls == []


async def test_plate_frame_removed_with_the_row(harness):
    service, job, _printer = await print_harness(harness)
    harness.camera_image = plate_frame(seed=2)
    await sent_question(harness, service, job)
    root = harness.settings.data_dir / service_module.ATTACHMENTS_DIR
    assert not root.exists() or not any(root.iterdir())


async def test_facts_carry_the_verdict_and_the_frame_is_kept_for_the_tab(harness):
    service, job, _printer = await print_harness(harness)
    with_reference(harness)
    frame = plate_frame(seed=2)
    harness.camera_image = frame
    result, _message = await sent_question(harness, service, job)
    payload = json.loads(harness.store.confirmation(result.confirm_id).payload_json)
    check = payload["facts"]["plate_check"]
    assert check["status"] == "empty" and check["plate_type"] == "Textured PEI Plate"
    assert check["frame"] is True and check["checked_at"] == harness.clock().timestamp()
    assert service.start_frame("m1") == frame
    assert service.start_frame("m999") is None


async def test_start_frame_gone_after_the_confirmation_ends(harness):
    service, job, _printer = await print_harness(harness)
    harness.camera_image = plate_frame(seed=2)
    result, _message = await sent_question(harness, service, job)
    await press(harness, f"start:{result.confirm_id}:cancel")
    await until(lambda: harness.store.confirmation(result.confirm_id).state != "pending")
    assert service.start_frame("m1") is None


async def test_old_start_frames_are_swept(harness):
    service, job, _printer = await print_harness(harness)
    frames = harness.settings.data_dir / service_module.PLATE_FRAMES_DIR
    frames.mkdir(parents=True, exist_ok=True)
    old = frames / ("0" * 32 + ".jpg")
    old.write_bytes(b"x")
    os.utime(old, (T0.timestamp() - 7200, T0.timestamp() - 7200))
    harness.camera_image = plate_frame(seed=2)
    await sent_question(harness, service, job)
    assert not old.exists()


async def test_remember_saves_and_replaces(harness):
    service, _job, _printer = await print_harness(harness)
    harness.camera_image = plate_frame(seed=3)
    first = await service.remember_empty_plate()
    assert first == {"plate_type": "Textured PEI Plate", "taken_at": harness.clock().timestamp(), "replaced": False}
    assert PlateRefs.for_settings(harness.settings).load("Textured PEI Plate")[0] == plate_frame(seed=3)
    second = await service.remember_empty_plate("Textured PEI Plate")
    assert second["replaced"] is True


async def test_remember_refuses_while_printing(harness):
    service, _job, printer = await print_harness(harness)
    harness.camera_image = plate_frame(seed=3)
    printer["print"].update(gcode_state="RUNNING")
    await harness.feed_report(printer)
    with pytest.raises(PlateRefRefused) as info:
        await service.remember_empty_plate()
    assert "печатает" in " ".join(info.value.lines)
    assert PlateRefs.for_settings(harness.settings).load("Textured PEI Plate") is None


async def test_remember_refuses_dark_frame(harness):
    service, _job, _printer = await print_harness(harness)
    harness.camera_image = plate_frame(light=0.2)
    with pytest.raises(PlateRefRefused) as info:
        await service.remember_empty_plate()
    assert "темно" in " ".join(info.value.lines)


async def test_remember_refuses_without_a_frame(harness):
    service, _job, _printer = await print_harness(harness)
    harness.camera_image = None
    with pytest.raises(PlateRefRefused) as info:
        await service.remember_empty_plate()
    assert "камера" in " ".join(info.value.lines)


async def test_remember_refuses_unknown_plate_type(harness):
    service, _job, _printer = await print_harness(harness)
    harness.camera_image = plate_frame()
    with pytest.raises(PlateRefRefused) as info:
        await service.remember_empty_plate("Glass Plate")
    assert "Glass Plate" in " ".join(info.value.lines)


async def test_remember_refuses_during_a_start_press(harness):
    service, _job, _printer = await print_harness(harness)
    harness.camera_image = plate_frame()
    await service._start_lock.acquire()
    try:
        with pytest.raises(PlateRefRefused):
            await service.remember_empty_plate()
    finally:
        service._start_lock.release()


async def test_sliced_result_records_lint_and_the_summary_warns(tmp_path):
    lint = {"1": {"layers": 40, "outer_wall_mm_s": 60.0, "slowed_layers": 3, "slowed_ranges_mm": [[8.0, 15.0]],
                  "flow_limit_mm3_s": 12.0, "max_flow_mm3_s": 10.0, "over_flow_moves": 0}}
    outcome = replace(ok(), lint=lint)
    service, store, notifier = job_service(tmp_path, slicer=FakeSlicer(outcome))
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert json.loads(job.result_json)["lint"] == lint
    await drain(service)
    assert any("3 из 40 слоёв" in m["text"] for m in notifier.sent), notifier.sent
    store.close()


async def test_sliced_result_lint_is_null_from_an_older_agent(tmp_path):
    service, store, _notifier = job_service(tmp_path, slicer=FakeSlicer())
    add_spool(store)
    job = await service.slice_job(add_job(store, service._settings).id)
    assert json.loads(job.result_json)["lint"] is None
    store.close()


# -- the part compiler: role plan, directive, summary line -------------------------------------

_TODAY_KEYS = {"job_id", "name", "kit", "plates", "nozzle", "process_set", "filament", "plate_type", "overrides"}


def add_role_job(store: Store, settings: Settings, tmp_path: Path, *, sidecar: bool = True, **changes):
    """The roles fixture box as a job: its manifest names the role map (sent with it unless ``sidecar`` is False)."""
    folder = tmp_path / "cad"
    folder.mkdir(exist_ok=True)
    path, roles, manifest = role_part(folder)
    manifest.update({"roles": "box.roles.json", **changes})
    if manifest["roles"] is None:
        del manifest["roles"]
    return jobs_module.create_job_from_bytes(
        store, settings, json.dumps(manifest).encode("utf-8"), path.read_bytes(), roles if sidecar else None
    )


def role_service(tmp_path, *, roles_default: bool, slicer=None):
    service, store, notifier = job_service(tmp_path, slicer=slicer)
    service._settings = replace(service._settings, roles_default=roles_default)
    add_spool(store)
    return service, store, notifier


def test_roles_on_takes_the_jobs_choice_over_the_default(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=False)
    job = add_role_job(store, service._settings, tmp_path)
    assert roles_on(job, service._settings) is False
    assert roles_on(job, replace(service._settings, roles_default=True)) is True
    store.update_job(job.id, compile_json=json.dumps({"roles": True, "copies": None, "tower": None}))
    assert roles_on(store.job(job.id), service._settings) is True
    store.update_job(job.id, compile_json=json.dumps({"roles": False, "copies": None, "tower": None}))
    assert roles_on(store.job(job.id), replace(service._settings, roles_default=True)) is False
    store.update_job(job.id, compile_json=json.dumps({"roles": None, "copies": 2, "tower": None}))
    assert roles_on(store.job(job.id), replace(service._settings, roles_default=True)) is True
    store.update_job(job.id, compile_json="not json")
    assert roles_on(store.job(job.id), service._settings) is False
    store.close()


async def test_roles_off_sends_todays_job(tmp_path):  # Review Focus 4
    service, store, notifier = role_service(tmp_path, roles_default=False)
    job = add_role_job(store, service._settings, tmp_path)
    plain = add_role_job(store, service._settings, tmp_path, roles=None)  # the same part as before roles existed
    await service.slice_job(job.id)
    await service.slice_job(plain.id)
    sent, today = (json.loads(r.to_json()) for r in service._slicer.requests)
    assert set(sent) == _TODAY_KEYS and "outer_wall_acceleration" not in sent["overrides"]
    assert {**sent, "job_id": None} == {**today, "job_id": None}
    assert sent["overrides"] == json.loads(store.job(job.id).settings_json)
    await drain(service)
    summary = next(m["text"] for m in notifier.sent if f"job:{job.id}:print" in str(m.get("buttons")))
    assert "🧩 Компилятор: роли детали не применены (выключены)" in summary
    assert json.loads(store.job(job.id).result_json)["compiler"]["roles"] is False
    assert json.loads(store.job(plain.id).result_json)["compiler"] is None
    store.close()


async def test_roles_on_sends_the_directive_and_keeps_settings_clean(tmp_path):
    service, store, notifier = role_service(tmp_path, roles_default=True)
    job = add_role_job(store, service._settings, tmp_path, rules={"bed_chamfer": {"edges": 4}})
    await service.slice_job(job.id)
    (req,) = service._slicer.requests
    sent = json.loads(req.to_json())
    assert sent["compile"]["paint"]["enforce"] == [[10, 12]]
    assert sent["compile"]["file_sha256"] == job.file_sha256 and sent["compile"]["triangles"] == 12
    assert sent["overrides"]["outer_wall_acceleration"] == 2000
    done = store.job(job.id)
    assert "outer_wall_acceleration" not in json.loads(done.settings_json)
    compiler = json.loads(done.result_json)["compiler"]
    assert compiler["roles"] is True and compiler["role_map"] == "kept"
    assert compiler["overrides"] == {"outer_wall_acceleration": 2000}
    assert compiler["directive"] == sent["compile"] and compiler["rules"] == {"bed_chamfer": {"edges": 4}}
    assert compiler["lines"][0] == "шов в канале"
    await drain(service)
    summary = next(m["text"] for m in notifier.sent if f"job:{job.id}:print" in str(m.get("buttons")))
    assert "🧩 Компилятор: шов в канале, " in summary and "фаска по низу (4)" in summary
    store.close()


def _set_bed_area(service, job, mm2):
    from bambu_mcp.rolemap import FACTS_FILE

    path = jobs_module.job_dir(service._settings, job.id) / FACTS_FILE
    facts = json.loads(path.read_text(encoding="utf-8"))
    facts["cosmetic_bed_mm2"] = mm2
    path.write_text(json.dumps(facts), encoding="utf-8")


@pytest.mark.parametrize("roles_default", [False, True])
async def test_proposal_suggests_a_smooth_plate_with_roles_on_or_off(tmp_path, roles_default):
    service, store, _notifier = role_service(tmp_path, roles_default=roles_default)
    store.add_plate("Гладкая", "Smooth PEI Plate")
    job = add_role_job(store, service._settings, tmp_path)
    _set_bed_area(service, job, 400.0)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert "Совет: Низ детали виден: на пластине «Гладкая» он выйдет гладким." in text
    _set_bed_area(service, job, 10.0)
    text, _rows = service._proposal(job, service._plan(job, None, "standard"))
    assert "Низ детали" not in text
    store.close()


async def test_proposal_has_no_plate_tip_when_the_owner_chose_the_plate_or_there_are_no_facts(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=False)
    job = add_role_job(store, service._settings, tmp_path)
    _set_bed_area(service, job, 400.0)
    chosen = service._plan(job, {"curr_bed_type": "Textured PEI Plate"}, "standard")
    store.update_job(job.id, explicit_json=json.dumps({"curr_bed_type": "Textured PEI Plate"}))
    text, _rows = service._proposal(store.job(job.id), chosen)
    assert "Низ детали" not in text
    plain = add_job(store, service._settings)  # a readymade job has no facts
    text, _rows = service._proposal(plain, service._plan(plain, None, "standard"))
    assert "Низ детали" not in text
    store.close()


async def test_an_explicit_setting_beats_the_role_default(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id, {"outer_wall_acceleration": 5000})
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["overrides"]["outer_wall_acceleration"] == 5000 and "compile" in sent
    assert "outer_wall_acceleration" not in json.loads(store.job(job.id).result_json)["compiler"]["overrides"]
    store.close()


async def test_old_agent_gets_a_clear_line(tmp_path):  # Review Focus 3
    old = FakeSlicer(SliceOutcome("failed", detail="422: unknown job field: compile"))
    service, store, notifier = role_service(tmp_path, roles_default=True, slicer=old)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    assert store.job(job.id).status == "slice_failed"
    assert any(OLD_AGENT_COMPILE_TEXT in m["text"] for m in notifier.sent)
    store.close()


@pytest.mark.parametrize("key", ["outer_wall_acceleration", "seam_slope_type"])
async def test_old_agent_refusing_a_role_override_gets_the_clear_line(tmp_path, monkeypatch, key):
    # An overrides-only role plan (no directive) reaches an agent that predates the role keys.
    from bambu_mcp.compiler import RolePlan

    old = FakeSlicer(SliceOutcome("failed", detail=f"422: unknown override: {key}"))
    service, store, notifier = role_service(tmp_path, roles_default=True, slicer=old)
    monkeypatch.setattr(service, "_role_plan", lambda *_a: RolePlan({key: "x"}, None, ("x",)))
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    assert "compile" not in json.loads(old.requests[-1].to_json())
    assert store.job(job.id).status == "slice_failed"
    assert any(OLD_AGENT_COMPILE_TEXT in m["text"] for m in notifier.sent)
    assert not any("unknown override" in m["text"] for m in notifier.sent)
    store.close()


async def test_an_unknown_override_outside_the_role_plan_stays_raw(tmp_path):
    old = FakeSlicer(SliceOutcome("failed", detail="422: unknown override: wall_loops"))
    service, store, notifier = role_service(tmp_path, roles_default=True, slicer=old)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    assert not any(OLD_AGENT_COMPILE_TEXT in m["text"] for m in notifier.sent)
    assert any("unknown override: wall\\_loops" in m["text"] or "unknown override: wall_loops" in m["text"]
               for m in notifier.sent)
    store.close()


# -- layering: no role key replaces a layer above role defaults ------------------------------------

async def test_a_variant_key_beats_the_role_override(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_role_job(store, service._settings, tmp_path)
    store.update_job(job.id, variant_json=json.dumps({"outer_wall_acceleration": 5000}))
    await service.slice_job(job.id)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["overrides"]["outer_wall_acceleration"] == 5000 and "compile" in sent
    assert "outer_wall_acceleration" not in json.loads(store.job(job.id).result_json)["compiler"]["overrides"]
    store.close()


async def test_a_goal_base_key_beats_the_role_override(tmp_path, monkeypatch):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_role_job(store, service._settings, tmp_path)
    plan = service._plan(job, None, "standard", goal=("quality", None))
    assert plan.role_plan.overrides["ironing_type"] == "topmost"  # the role default when no layer names it
    monkeypatch.setitem(GOALS["quality"].base, "ironing_type", "no ironing")
    plan = service._plan(job, None, "standard", goal=("quality", None))
    assert plan.settings["ironing_type"] == "no ironing" and "ironing_type" in plan.fixed
    assert "ironing_type" not in plan.role_plan.overrides
    store.close()


async def test_a_layer_lock_key_beats_the_role_override(tmp_path, monkeypatch):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    profile = {"material": "PETG", "nozzle_mm": 0.4, "layer_mm": 0.2, "layer_locked": ["magnets"]}
    job = add_role_job(store, service._settings, tmp_path, profile=profile)
    plan = service._plan(job, None, "standard")
    assert plan.settings["layer_height"] == 0.2 and "layer_height" in plan.fixed
    lock = {"layer_height": 0.2, "outer_wall_acceleration": 1000}
    monkeypatch.setattr(service_module, "layer_lock", lambda _m: dict(lock))
    plan = service._plan(job, None, "standard")
    assert plan.settings["outer_wall_acceleration"] == 1000 and "outer_wall_acceleration" in plan.fixed
    assert "outer_wall_acceleration" not in plan.role_plan.overrides
    store.close()


async def test_readymade_job_never_compiles(tmp_path):  # spec item 9
    service, store, notifier = role_service(tmp_path, roles_default=True)
    job = add_job(store, service._settings)  # no `roles` in the manifest
    await service.slice_job(job.id)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert set(sent) == _TODAY_KEYS
    assert json.loads(store.job(job.id).result_json)["compiler"] is None
    await drain(service)
    assert not any("Компилятор" in m["text"] for m in notifier.sent)
    store.close()


async def test_a_kit_never_gets_a_role_plan(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_job(store, service._settings, kind="kit", roles="desk.roles.json")  # no sidecar: a note
    await service.slice_job(job.id)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert "compile" not in sent and set(sent["overrides"]) == set(json.loads(store.job(job.id).settings_json))
    assert json.loads(store.job(job.id).result_json)["compiler"] is None
    store.close()


async def test_a_role_map_not_kept_says_so_in_the_summary(tmp_path):
    service, store, notifier = role_service(tmp_path, roles_default=True)
    job = add_role_job(store, service._settings, tmp_path, sidecar=False)
    assert (jobs_module.job_dir(service._settings, job.id) / jobs_module.ROLES_NOTE_FILE).exists()
    await service.slice_job(job.id)
    assert "compile" not in json.loads(service._slicer.requests[-1].to_json())
    await drain(service)
    summary = next(m["text"] for m in notifier.sent if f"job:{job.id}:print" in str(m.get("buttons")))
    assert "🧩 Компилятор: роли детали не прочитаны" in summary
    store.close()


async def test_print_snapshot_carries_the_compiler(harness):
    service, job, _printer = await print_harness(harness)
    compiler = {"roles": True, "role_map": "kept", "overrides": {}, "directive": None, "lines": ["шов в канале"],
                "rules": {}}
    _set_result(harness, job, compiler=compiler)
    await start_print(harness, service, job)
    (row,) = harness.store.history(None, 10)
    assert json.loads(row.slice_json)["compiler"] == compiler
    assert passport(harness.store, row.id)["compiler"] == compiler


# -- the small-part offer: copies or a tower -----------------------------------------------------

def _cooling_lint(cooling: int, layers: int = 100) -> dict:
    return {"1": {"layers": layers, "outer_wall_mm_s": 20.0, "slowed_layers": 0, "slowed_ranges_mm": [],
                  "flow_limit_mm3_s": 21.0, "max_flow_mm3_s": 10.0, "over_flow_moves": 0,
                  "cooling_layers": cooling, "layer_time_s": 8.1}}


def _summary(notifier: RecordingNotifier, job_id: int) -> dict:
    return [m for m in notifier.sent if f"job:{job_id}:print" in str(m.get("buttons"))][-1]


def _button_ids(message: dict) -> list[list[str]]:
    return [[b.id for b in row] for row in message["buttons"]]


async def _settle(service: Service) -> None:
    while service._slice_tasks:
        await asyncio.gather(*list(service._slice_tasks))
    await drain(service)


def small_service(tmp_path, cooling: int = 64, *, layers: int = 100):
    slicer = FakeSlicer(replace(ok(), lint=_cooling_lint(cooling, layers)))
    return role_service(tmp_path, roles_default=False, slicer=slicer)


async def test_small_part_offer(tmp_path):
    service, store, notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    summary = _summary(notifier, job.id)
    assert "Мелкая деталь: 64 % слоёв замедлены для охлаждения" in summary["text"]
    assert _button_ids(summary) == [
        [f"job:{job.id}:print"], [f"job:{job.id}:copies:2", f"job:{job.id}:copies:4", f"job:{job.id}:tower"],
    ]
    assert store.job(job.id).compile_json is None  # an offer, nothing applied unasked
    assert "compile" not in json.loads(service._slicer.requests[-1].to_json())
    store.close()


async def test_offer_press_reslices_with_the_choice(tmp_path):
    service, store, notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    text = service._on_job_press(Press(1, "m1", f"job:{job.id}:copies:4", T0))
    assert text == "✂️ Режу «box» заново: 4 копии на пластине. Пришлю результат"
    assert json.loads(store.job(job.id).compile_json) == {"roles": None, "copies": 4, "tower": None}
    await _settle(service)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["compile"]["copies"] == 4 and sent["compile"]["tower"] is None
    assert sent["compile"]["paint"] == {"enforce": [], "block": []}  # roles stay off
    summary = _summary(notifier, job.id)
    assert "4 копии на пластине" in summary["text"]
    assert "Мелкая деталь" not in summary["text"]  # chosen already: no second offer
    assert _button_ids(summary) == [[f"job:{job.id}:print"], [f"job:{job.id}:single"]]  # the way back
    store.close()


async def test_single_press_undoes_the_choice_and_offers_again(tmp_path):
    service, store, notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    store.update_job(job.id, compile_json=json.dumps({"roles": True, "copies": None, "tower": True}))
    await service.slice_job(job.id)
    await drain(service)
    text = service._on_job_press(Press(1, "m1", f"job:{job.id}:single", T0))
    assert text == "✂️ Режу «box» заново: одна деталь, без копий и башни. Пришлю результат"
    assert json.loads(store.job(job.id).compile_json) == {"roles": True, "copies": None, "tower": None}
    await _settle(service)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["compile"]["copies"] == 1 and sent["compile"]["tower"] is None
    assert sent["compile"]["paint"]["enforce"] == [[10, 12]]  # the roles choice stays
    summary = _summary(notifier, job.id)
    assert "Мелкая деталь" in summary["text"]  # no choice left: the offer is back
    assert [f"job:{job.id}:single"] not in _button_ids(summary)
    store.close()


async def test_single_press_without_a_choice_is_ignored(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    assert service._on_job_press(Press(1, "m1", f"job:{job.id}:single", T0)) is None
    assert store.job(job.id).compile_json is None and not service._slicer.requests
    store.close()


async def test_tower_press_reslices_with_a_tower(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    service._on_job_press(Press(1, "m1", f"job:{job.id}:tower", T0))
    assert json.loads(store.job(job.id).compile_json) == {"roles": None, "copies": None, "tower": True}
    await _settle(service)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["compile"]["copies"] == 1 and sent["compile"]["tower"]["height_mm"] > 0
    store.close()


async def test_offer_press_keeps_the_roles_choice(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    store.update_job(job.id, compile_json=json.dumps({"roles": True, "copies": None, "tower": None}))
    await service.slice_job(job.id)
    service._on_job_press(Press(1, "m1", f"job:{job.id}:copies:2", T0))
    assert json.loads(store.job(job.id).compile_json) == {"roles": True, "copies": 2, "tower": None}
    await _settle(service)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["compile"]["copies"] == 2 and sent["compile"]["paint"]["enforce"] == [[10, 12]]
    store.close()


async def test_offer_press_while_slicing_is_busy(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    store.update_job(job.id, status="slicing")
    assert service._on_job_press(Press(1, "m1", f"job:{job.id}:copies:2", T0)) == "Уже режу «box»"
    assert store.job(job.id).compile_json is None
    store.close()


@pytest.mark.parametrize("button", ["copies:3", "copies:1", "copies:x", "tower:2", "copies"])
async def test_odd_offer_buttons_are_ignored(tmp_path, button):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    assert service._on_job_press(Press(1, "m1", f"job:{job.id}:{button}", T0)) is None
    assert store.job(job.id).compile_json is None and not service._slicer.requests
    store.close()


async def test_no_offer_under_the_share(tmp_path):
    service, store, notifier = small_service(tmp_path, cooling=29)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    summary = _summary(notifier, job.id)
    assert "Мелкая деталь" not in summary["text"] and _button_ids(summary) == [[f"job:{job.id}:print"]]
    store.close()


async def test_offer_at_the_share_boundary(tmp_path):
    service, store, notifier = small_service(tmp_path, cooling=30)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    assert "Мелкая деталь: 30 %" in _summary(notifier, job.id)["text"]
    store.close()


async def test_no_offer_for_a_kit_or_a_readymade_part(tmp_path):
    service, store, notifier = small_service(tmp_path)
    kit = add_job(store, service._settings, kind="kit")
    readymade = add_job(store, service._settings)  # no role map: the compiler never touches it
    await service.slice_job(kit.id)
    await service.slice_job(readymade.id)
    await drain(service)
    assert not any("Мелкая деталь" in m["text"] for m in notifier.sent)
    assert not any("copies" in str(m.get("buttons")) for m in notifier.sent)
    store.close()


async def test_no_offer_once_chosen(tmp_path):
    service, store, notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    store.update_job(job.id, compile_json=json.dumps({"roles": None, "copies": None, "tower": True}))
    await service.slice_job(job.id)
    await drain(service)
    assert "Мелкая деталь" not in _summary(notifier, job.id)["text"]
    store.close()


async def test_slice_job_takes_the_small_choice(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    done = await service.slice_job(job.id, small=Small(copies=2))
    assert json.loads(done.compile_json) == {"roles": None, "copies": 2, "tower": None}
    assert json.loads(service._slicer.requests[-1].to_json())["compile"]["copies"] == 2
    done = await service.slice_job(job.id)  # None keeps the stored choice
    assert json.loads(service._slicer.requests[-1].to_json())["compile"]["copies"] == 2
    done = await service.slice_job(job.id, small=Small())  # Small() clears it
    assert json.loads(done.compile_json) == {"roles": None, "copies": None, "tower": None}
    assert "compile" not in json.loads(service._slicer.requests[-1].to_json())
    store.close()


async def test_slice_job_refuses_a_small_choice_it_cannot_apply(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    readymade = add_job(store, service._settings)
    kit = add_job(store, service._settings, kind="kit")
    role_job = add_role_job(store, service._settings, tmp_path)
    for job_id, small in ((readymade.id, Small(copies=2)), (kit.id, Small(tower=True)),
                          (role_job.id, Small(copies=5)), (role_job.id, Small(copies=0))):
        with pytest.raises(ValueError):
            await service.slice_job(job_id, small=small)
        assert store.job(job_id).status == "new" and store.job(job_id).compile_json is None
    assert not service._slicer.requests
    store.close()


_NO_BBOX = [{"index": 1, "objects": [{"name": "box", "volume_mm3": 12000.0}]}]


async def test_no_tower_button_when_the_height_is_unknown(tmp_path):
    service, store, notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path, sidecar=False, plates=_NO_BBOX)  # no facts, no bbox
    await service.slice_job(job.id)
    await drain(service)
    summary = _summary(notifier, job.id)
    assert "Мелкая деталь" in summary["text"] and "башня" not in summary["text"]
    assert _button_ids(summary) == [
        [f"job:{job.id}:print"], [f"job:{job.id}:copies:2", f"job:{job.id}:copies:4"],
    ]
    store.close()


async def test_tower_refused_in_russian_when_the_height_is_unknown(tmp_path):
    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path, sidecar=False, plates=_NO_BBOX)
    with pytest.raises(ValueError, match="высота детали неизвестна") as info:
        await service.slice_job(job.id, small=Small(tower=True))
    assert "—" not in str(info.value) and ";" not in str(info.value)
    assert store.job(job.id).compile_json is None and not service._slicer.requests
    text = service._on_job_press(Press(1, "m1", f"job:{job.id}:tower", T0))
    assert "высота детали неизвестна" in text and store.job(job.id).compile_json is None
    store.close()


async def test_tower_takes_the_kept_facts_height_with_roles_off(tmp_path):
    service, store, _notifier = small_service(tmp_path)  # roles off: the kept facts still know the height
    job = add_role_job(store, service._settings, tmp_path, plates=_NO_BBOX)
    await service.slice_job(job.id, small=Small(tower=True))
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["compile"]["tower"]["height_mm"] == pytest.approx(30)
    store.close()


def test_old_agent_text_fits_copies_and_towers():
    assert "копии" in OLD_AGENT_COMPILE_TEXT and "башню" in OLD_AGENT_COMPILE_TEXT
    assert "—" not in OLD_AGENT_COMPILE_TEXT and ";" not in OLD_AGENT_COMPILE_TEXT


def test_no_offer_for_a_multi_filament_part(tmp_path):
    from bambu_mcp.manifest import FilamentInfo, needs_mapping, parse_manifest

    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    manifest = parse_manifest(json.loads(job.manifest_json))
    assert service_module._small_offer(job, manifest, _cooling_lint(64)) is not None  # the gate below is the cause
    multi = replace(manifest, filaments=(FilamentInfo(1, "PETG", "#FFFFFF"), FilamentInfo(2, "PETG", "#000000")))
    assert needs_mapping(multi)
    assert service_module._small_offer(job, multi, _cooling_lint(64)) is None
    store.close()


def test_no_offer_unless_the_lint_has_exactly_one_plate(tmp_path):
    from bambu_mcp.manifest import parse_manifest

    service, store, _notifier = small_service(tmp_path)
    job = add_role_job(store, service._settings, tmp_path)
    manifest = parse_manifest(json.loads(job.manifest_json))
    two = {**_cooling_lint(64), "2": _cooling_lint(64)["1"]}
    assert service_module._small_offer(job, manifest, two) is None
    assert service_module._small_offer(job, manifest, {}) is None
    assert service_module._small_offer(job, manifest, None) is None
    store.close()


# -- role-aware evaluation and the roles choice (Task 11) -------------------------------------


def _set_fact(service, job, key, value):
    from bambu_mcp.rolemap import FACTS_FILE

    path = jobs_module.job_dir(service._settings, job.id) / FACTS_FILE
    facts = json.loads(path.read_text(encoding="utf-8"))
    facts[key] = value
    path.write_text(json.dumps(facts), encoding="utf-8")


async def test_each_variant_carries_its_role_plan(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True, slicer=EvalSlicer())
    job = add_role_job(store, service._settings, tmp_path)
    await service.evaluate(job.id, goal="strength")
    requests = service._slicer.requests
    assert len(requests) > 2
    walls = [dict(r.overrides)["wall_loops"] for r in requests]
    assert {w < 4 for w in walls} == {True, False}  # the run has both kinds
    for r, w in zip(requests, walls, strict=True):
        assert r.compile is not None and r.compile["paint"]["enforce"] == [[10, 12]]
        # The zone modifier adds 4 walls: pointless on a variant that has them already.
        assert bool(r.compile["modifiers"]) is (w < 4), w
    # The baseline is the balanced slice with balanced role settings, the strength variants take none.
    assert dict(requests[0].overrides)["outer_wall_acceleration"] == 2000
    assert all("outer_wall_acceleration" not in dict(r.overrides) for r in requests[1:])
    stored = json.loads(store.job(job.id).variants_json)["variants"]
    assert all("outer_wall_acceleration" not in v["settings"] for v in stored)  # role keys stay out
    store.close()


async def test_evaluation_with_roles_off_sends_todays_variants(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=False, slicer=EvalSlicer())
    job = add_role_job(store, service._settings, tmp_path)
    await service.evaluate(job.id, goal="quality")
    requests = service._slicer.requests
    assert all(r.compile is None for r in requests)
    assert all("outer_wall_acceleration" not in dict(r.overrides) for r in requests)
    assert any(dict(r.overrides).get("ironing_type") == "top" for r in requests)  # today's grid
    store.close()


async def test_evaluation_grid_drops_ironing_without_a_cosmetic_top(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True, slicer=EvalSlicer())
    job = add_role_job(store, service._settings, tmp_path)
    _set_fact(service, job, "cosmetic_top_mm2", 0.0)
    _set_fact(service, job, "cosmetic_topmost_mm2", 0.0)
    await service.evaluate(job.id, goal="quality")
    assert all(dict(r.overrides).get("ironing_type", "no ironing") == "no ironing" for r in service._slicer.requests)
    store.close()


async def test_evaluate_stores_the_roles_choice_first(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=False, slicer=EvalSlicer())
    job = add_role_job(store, service._settings, tmp_path)
    store.update_job(job.id, compile_json=json.dumps({"roles": None, "copies": 2, "tower": None}))
    await service.evaluate(job.id, goal="strength", roles=True)
    assert json.loads(store.job(job.id).compile_json) == {"roles": True, "copies": 2, "tower": None}
    assert all(r.compile is not None and r.compile["paint"]["enforce"] for r in service._slicer.requests)
    store.close()


async def test_slice_job_stores_the_roles_choice(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(job.id, roles=False)
    assert json.loads(store.job(job.id).compile_json) == {"roles": False, "copies": None, "tower": None}
    assert "compile" not in json.loads(service._slicer.requests[-1].to_json())
    await service.slice_job(job.id, roles=True, small=Small(copies=2))
    assert json.loads(store.job(job.id).compile_json) == {"roles": True, "copies": 2, "tower": None}
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["compile"]["copies"] == 2 and sent["compile"]["paint"]["enforce"] == [[10, 12]]
    await service.slice_job(job.id)  # None keeps both choices
    assert json.loads(store.job(job.id).compile_json) == {"roles": True, "copies": 2, "tower": None}
    with pytest.raises(ValueError, match="roles"):
        await service.slice_job(job.id, roles="yes")  # type: ignore[arg-type]
    store.close()


async def test_copies_refused_for_a_multi_filament_role_part(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=False)
    job = add_role_job(store, service._settings, tmp_path, filaments=MULTI)
    for small in (Small(copies=2), Small(tower=True)):
        with pytest.raises(ValueError, match="one filament"):
            await service.slice_job(job.id, small=small)
    assert store.job(job.id).compile_json is None and not service._slicer.requests
    store.close()


# -- abrasive spool the nozzle cannot take (stage 2, Task 4) ---------------------------------


def _abrasive_setup(tmp_path, *, hardened: bool):
    from bambu_mcp.printer.state import NozzleKind

    service, store, _notifier = job_service(tmp_path)
    cf = add_spool(store)
    store.update_spool(cf, line_id="elegoo-paht-cf")
    plain = add_blue_spool(store)
    service._state = replace(service._state, nozzle_kind=NozzleKind("hardened" if hardened else "stainless", "standard"))
    return service, store, cf, plain


async def test_plan_passes_over_an_abrasive_spool_on_a_soft_nozzle(tmp_path):
    service, store, cf, plain = _abrasive_setup(tmp_path, hardened=False)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert (plan.choice.ams, plan.choice.slot, plan.choice.spool_id) == (0, 1, plain)
    refused = {u.number: u.refused for u in plan.usable}
    assert refused[2] is None and f"№{cf}" in refused[1] and "не закалённое" in refused[1]
    store.close()


async def test_plan_keeps_a_forced_abrasive_spool_with_the_reason(tmp_path):
    service, store, cf, _plain = _abrasive_setup(tmp_path, hardened=False)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard", slot=1)
    assert plan.choice.spool_id == cf and "не закалённое" in plan.choice.warning
    store.close()


async def test_plan_takes_an_abrasive_spool_on_a_hardened_nozzle(tmp_path):
    service, store, cf, _plain = _abrasive_setup(tmp_path, hardened=True)
    job = add_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.choice.spool_id == cf and plan.choice.warning is None
    assert all(u.refused is None for u in plan.usable)
    store.close()


async def test_multi_plan_passes_over_an_abrasive_spool_on_a_soft_nozzle(tmp_path):
    service, store, cf, plain = _abrasive_setup(tmp_path, hardened=False)
    job = add_multi_job(store, service._settings)
    plan = service._plan(job, None, "standard")
    assert plan.choices[1].ams == 0 and plan.choices[1].spool_id == plain
    assert plan.choices[3].ams is None and f"№{cf}" in plan.choices[3].warning
    store.close()



# -- material lines in the proposal (stage 2, Task 5) --------------------------------------------

PLA_TRAYS = (Tray(0, 0, "PLA", "C0C0C0FF", None), Tray(0, 1, "PLA", "FFFFFFFF", None))


def _silk_setup(tmp_path):
    """A silk PLA spool in slot 1, a plain PLA one in slot 2: the plain one is stronger."""
    service, store, _notifier = job_service(tmp_path)
    service._state = replace(service._state, trays=PLA_TRAYS)
    silk = add_spool(store, material="PLA")
    store.update_spool(silk, line_id="elegoo-silk-pla")
    plain = store.add_spool("Elegoo", "PLA", "белый_снег", "#FFFFFF", PRESET, 600.0, 1000.0)
    store.map_slot(0, 1, plain)
    return service, store, silk, plain


async def test_proposal_warns_silk_for_strength_goal(tmp_path):
    service, store, silk, plain = _silk_setup(tmp_path)
    job = add_job(store, service._settings, hints={"material": "PLA"})
    text = await service.propose(job.id, slot=1, goal="strength")
    assert f"⚠️ Катушка №{silk}: шёлк, прочность между слоями около 70 % от обычного PLA (оценка)." in text
    assert f"Прочнее: катушка №{plain} белый\\_снег." in text  # the owner's colour name is escaped
    store.close()


async def test_proposal_has_no_strength_line_for_a_balanced_goal(tmp_path):
    service, store, _silk, _plain = _silk_setup(tmp_path)
    job = add_job(store, service._settings, hints={"material": "PLA"})
    assert "прочность между слоями" not in await service.propose(job.id, slot=1)
    store.close()


async def test_proposal_warns_silk_for_a_loaded_part(tmp_path):
    service, store, silk, _plain = _silk_setup(tmp_path)
    job = add_job(store, service._settings, hints={"material": "PLA", "loads": True})
    assert f"Катушка №{silk}: шёлк, прочность между слоями" in await service.propose(job.id, slot=1)
    store.close()



async def test_proposal_offers_no_stronger_spool_the_nozzle_cannot_take(tmp_path):
    from bambu_mcp.printer.state import NozzleKind

    service, store, silk, plain = _silk_setup(tmp_path)
    store.update_spool(plain, line_id="sunlu-glow-pla")  # glow 0.8: stronger than silk, but abrasive
    service._settings = replace(service._settings, effect_warn_factor=0.75)
    soft = NozzleKind("stainless", "standard")
    service._state = replace(service._state, nozzle_kind=soft)
    job = add_job(store, service._settings, hints={"material": "PLA"})
    text = await service.propose(job.id, slot=1, goal="strength")
    assert f"Катушка №{silk}: шёлк" in text and "Прочнее" not in text
    service._state = replace(service._state, nozzle_kind=NozzleKind("hardened", "standard"))
    assert f"Прочнее: катушка №{plain}" in await service.propose(job.id, slot=1, goal="strength")
    store.close()

async def test_proposal_warns_undried_petg(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    spool = add_spool(store)
    job = add_job(store, service._settings)
    text = await service.propose(job.id)
    assert f"⚠️ Катушка №{spool} PETG ни разу не сушилась, а она впитывает влагу." in text.split("\n")
    store.close()


async def test_proposal_names_the_ams_humidity(tmp_path):
    from bambu_mcp.printer.state import AmsDryer

    service, store, _notifier = job_service(tmp_path)
    spool = add_spool(store)
    store.update_spool(spool, last_dried_on=T0.date().isoformat())
    service._state = replace(service._state, dryers=(AmsDryer(0, "off", None, None, None, None, (), 55.0),))
    job = add_job(store, service._settings)
    assert f"⚠️ В AMS влажность 55 %, катушка №{spool} PETG впитывает влагу." in await service.propose(job.id)
    store.close()


async def test_proposal_names_printer_k_slot(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    service._state = replace(service._state, trays=(replace(TRAYS[0], cali_idx=7), *TRAYS[1:]))
    job = add_job(store, service._settings)
    assert "Принтер держит для слота свою калибровку K #7." in (await service.propose(job.id)).split("\n")
    store.close()


async def test_proposal_names_printer_k_slot_and_the_preset_k(tmp_path):
    service, store, _notifier = job_service(tmp_path, slicer=FakeSlicer(bases=frozenset({SUNLU, GENERIC})))
    link_spool(store, add_spool(store))
    calibrate(store, pressure_advance=0.03)
    service._state = replace(service._state, trays=(replace(TRAYS[0], cali_idx=7), *TRAYS[1:]))
    job = add_job(store, service._settings)
    text = await service.propose(job.id)
    assert "свою калибровку K #7, пресет тоже задаёт K 0.03: скорее всего в печати будет K из пресета." in text
    store.close()


async def test_plain_dried_spool_adds_no_lines(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    spool = add_spool(store)
    store.update_spool(spool, last_dried_on=T0.date().isoformat())
    service._state = replace(service._state, trays=(replace(TRAYS[0], cali_idx=-1), *TRAYS[1:]))
    job = add_job(store, service._settings)
    text = await service.propose(job.id)
    assert "⚠️" not in text and "⛔" not in text and "калибровку K" not in text
    store.close()


async def test_multi_proposal_prefixes_material_lines_with_the_colour(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    white = add_spool(store)
    blue = add_blue_spool(store)
    job = add_multi_job(store, service._settings)
    lines = (await service.propose(job.id)).split("\n")
    assert f"Цвет 1: ⚠️ Катушка №{white} PETG ни разу не сушилась, а она впитывает влагу." in lines
    assert f"Цвет 3: ⚠️ Катушка №{blue} PETG ни разу не сушилась, а она впитывает влагу." in lines
    store.close()


async def test_proposal_goes_out_without_material_lines_when_they_fail(tmp_path, monkeypatch, caplog):
    service, store, _notifier = job_service(tmp_path)
    add_spool(store)
    job = add_job(store, service._settings)

    def broken(*_args, **_kwargs):
        raise RuntimeError("bad line")

    monkeypatch.setattr("bambu_mcp.service.drying_note", broken)
    text = await service.propose(job.id)
    assert "сушилась" not in text and "material lines failed" in caplog.text
    store.close()


async def test_forced_abrasive_slot_on_a_02_nozzle_still_slices(tmp_path):
    service, store, _notifier = job_service(tmp_path)
    cf = add_spool(store)
    store.update_spool(cf, line_id="elegoo-paht-cf")
    add_blue_spool(store)
    job = add_job(store, service._settings, profile={"material": "PETG", "nozzle_mm": 0.2})
    text = await service.propose(job.id, slot=1)
    assert f"⛔ Катушка №{cf}" in text and "сопло 0.2 мм" in text
    assert text.count("⛔") == 1  # the slot's warning, not repeated by the material lines
    done = await service.slice_job(job.id, slot=1)
    assert done.status == "sliced"
    slot = json.loads(store.job(job.id).result_json)["slot"]
    assert (slot["ams"], slot["slot"], slot["spool_id"]) == (0, 0, cf) and "⛔" in slot["warning"]
    store.close()


# -- auto resume (owner 2026-12-10) ------------------------------------------------------
# A pause neither the owner's nor an emergency is resumed at once, without a question. The P2S power-loss
# pause is not known yet, so its stg_cur comes from auto_resume_stages; 0 stands for it here.


POWER_LOSS = 0


async def _paused(harness, printer, stage, *, layer=None, **fields):
    printer["print"].update({"stg_cur": stage, "print_error": 0, "hms": [], **fields})
    if layer is not None:
        printer["print"]["layer_num"] = layer
    await running(harness, printer, state="PAUSE")
    if harness.service._resume_settle_s == 0:
        await _second_look(harness)


async def _second_look(harness):
    """The auto resume's own look at the printer, a moment after the pause, is over."""
    await until(lambda: not any(t.get_name() == "bambu-auto-resume" for t in harness.service._press_tasks))
    await until(lambda: harness.store.outbox_count() == 0)


async def _auto_print(harness, *, stages=(POWER_LOSS,), on=True):
    service, _job, printer = await print_harness(harness)
    service._resume_settle_s = harness.service_kwargs["resume_settle_s"] = 0
    harness.settings.auto_resume_stages = stages
    harness.settings.auto_resume = on
    printer["print"].update(stg_cur=0, layer_num=10, total_layer_num=42)
    await _printing(harness, printer)
    return service, printer


def _head(harness, prefix: str) -> list[str]:
    return [m["text"] for m in harness.notifier.sent if m["text"].startswith(prefix)]


async def test_a_power_loss_pause_is_resumed_and_the_owner_told(harness, caplog):
    caplog.set_level(logging.INFO, logger="bambu_mcp.service")
    _service, printer = await _auto_print(harness)
    await _paused(harness, printer, POWER_LOSS, mc_print_sub_stage=2)
    assert harness.events.count("resume") == 1
    paused = _head(harness, "⏸")
    assert len(paused) == 1
    assert paused[0].splitlines()[0] == md_literal("⏸ Пауза: принтер сам встал на паузу (stg_cur 0)")
    assert "Продолжаю автоматически" in paused[0]
    assert "stg_cur 0, mc_print_sub_stage 2, print_error 0, HMS -" in caplog.text
    await running(harness, printer, state="RUNNING")
    resumed = _head(harness, "▶️ Печать продолжена")
    assert len(resumed) == 1
    assert resumed[0].splitlines()[0] == md_literal("▶️ Печать продолжена автоматически: принтер сам встал на паузу (stg_cur 0)")


@pytest.mark.parametrize(
    ("stage", "title"),
    [
        (16, "⏸ Пауза: поставлена вручную"),
        (30, "⏸ Пауза: пауза из G-code"),
        (6, "⏸ Пауза: закончился филамент"),
        (35, "⏸ Пауза: засор сопла"),
    ],
)
async def test_owner_and_emergency_pauses_wait_for_the_owner(harness, stage, title):
    _service, printer = await _auto_print(harness, stages=(POWER_LOSS,))
    await _paused(harness, printer, stage)
    assert "resume" not in harness.events
    paused = _head(harness, "⏸")
    assert len(paused) == 1 and paused[0].splitlines()[0] == md_literal(title)
    assert "автоматически" not in paused[0]
    message_id, _message = _control_message(harness)
    await until(lambda: harness.notifier.edits and plain(harness.notifier.edit_buttons[-1])[0][0][0] == "resume:777")


async def test_an_hms_fatal_pause_waits_for_the_owner(harness):
    _service, printer = await _auto_print(harness)
    await _paused(harness, printer, POWER_LOSS, hms=[{"attr": 0x03000300, "code": 0x00010001}])
    assert "resume" not in harness.events
    assert _head(harness, md_literal("⏸ Пауза: ошибка принтера HMS_0300_0300_0001_0001"))


async def test_an_unknown_pause_waits_and_shows_the_raw_fields(harness):
    _service, printer = await _auto_print(harness, stages=())
    await _paused(harness, printer, 99, mc_print_sub_stage=7)
    assert "resume" not in harness.events
    paused = _head(harness, "⏸")
    assert len(paused) == 1 and paused[0].startswith("⏸ Печать на паузе\n")
    assert md_literal("stg_cur 99, mc_print_sub_stage 7, print_error 0, HMS -") in paused[0]


async def test_the_service_pause_button_is_never_undone(harness):
    _service, printer = await _auto_print(harness)
    message_id, _message = _control_message(harness)
    await press(harness, "pause:777", message_id)
    await until(lambda: "pause" in harness.events)
    await _paused(harness, printer, POWER_LOSS)
    assert "resume" not in harness.events
    assert _head(harness, "⏸ Пауза: поставлена кнопкой «Пауза»")
    # the owner resumes; a later pause of the printer's own is resumed again
    await running(harness, printer, state="RUNNING")
    await _paused(harness, printer, POWER_LOSS, layer=11)
    assert harness.events.count("resume") == 1


async def test_pause_print_tool_is_the_owners_pause(harness):
    service, printer = await _auto_print(harness)
    await service.pause_print()
    await _paused(harness, printer, POWER_LOSS)
    assert "resume" not in harness.events


@pytest.mark.parametrize("late", ["hms", "error", "stage", "owner"])
async def test_an_error_right_after_the_pause_stops_the_auto_resume(harness, late):
    """The printer may send its reason one report after PAUSE: the service looks again before it resumes."""
    service, printer = await _auto_print(harness)
    service._resume_settle_s = 0.3
    await _paused(harness, printer, POWER_LOSS)
    assert "resume" not in harness.events
    if late == "hms":
        printer["print"]["hms"] = [{"attr": 0x03000300, "code": 0x00010001}]
    elif late == "error":
        printer["print"]["print_error"] = 0x03008001
    elif late == "stage":
        printer["print"]["stg_cur"] = 6
    else:
        service._mark_owner_pause(service.state)
    await until(lambda: any("Сам не продолжаю" in m["text"] for m in harness.notifier.sent))
    assert "resume" not in harness.events


async def test_an_auto_resume_is_dropped_when_the_print_went_on_or_ended(harness):
    service, printer = await _auto_print(harness)
    service._resume_settle_s = 0.2
    await _paused(harness, printer, POWER_LOSS)
    await running(harness, printer, state="RUNNING")
    await asyncio.sleep(0.4)
    assert "resume" not in harness.events
    assert not any("Сам не продолжаю" in m["text"] for m in harness.notifier.sent)


async def test_auto_resume_limits(harness):
    _service, printer = await _auto_print(harness)
    for layer in (11, 12, 13):
        await _paused(harness, printer, POWER_LOSS, layer=layer)
        await running(harness, printer, state="RUNNING")
        harness.clock.advance(minutes=11)
    assert harness.events.count("resume") == 3
    await _paused(harness, printer, POWER_LOSS, layer=14)
    assert harness.events.count("resume") == 3
    last = _head(harness, "⏸")[-1]
    assert "Сам не продолжаю: уже 3 раза за эту печать" in last


async def test_a_second_pause_on_the_same_layer_reaches_the_owner(harness):
    _service, printer = await _auto_print(harness, stages=())
    await _paused(harness, printer, 6)
    await running(harness, printer, state="RUNNING")
    await _paused(harness, printer, 35)
    assert [m.splitlines()[0] for m in _head(harness, "⏸")] == ["⏸ Пауза: закончился филамент", "⏸ Пауза: засор сопла"]


async def test_a_pause_held_on_the_layer_of_an_auto_resume_is_told(harness):
    _service, printer = await _auto_print(harness)
    await _paused(harness, printer, POWER_LOSS)
    await running(harness, printer, state="RUNNING")
    await _paused(harness, printer, POWER_LOSS)
    assert harness.events.count("resume") == 1
    first, second = _head(harness, "⏸")
    assert "Продолжаю автоматически" in first
    assert "Сам не продолжаю" in second


async def test_a_new_pause_found_after_a_restart_on_the_same_layer_is_told(harness):
    _service, printer = await _auto_print(harness, stages=())
    await _paused(harness, printer, 6)
    await running(harness, printer, state="RUNNING")
    await harness.stop()
    printer["print"].update(gcode_state="PAUSE", stg_cur=35)
    await harness.start()
    await connect_printer(harness, printer)
    await until(lambda: harness.store.outbox_count() == 0)
    assert [m.splitlines()[0] for m in _head(harness, "⏸")] == ["⏸ Пауза: закончился филамент", "⏸ Пауза: засор сопла"]


async def test_no_second_auto_resume_within_ten_minutes(harness):
    _service, printer = await _auto_print(harness)
    await _paused(harness, printer, POWER_LOSS, layer=11)
    await running(harness, printer, state="RUNNING")
    await _paused(harness, printer, POWER_LOSS, layer=12)  # 2 minutes later
    assert harness.events.count("resume") == 1
    assert "Сам не продолжаю: прошлое автопродолжение было 2 мин назад" in _head(harness, "⏸")[-1]


async def test_a_restart_into_a_power_loss_pause_resumes(harness):
    """Last night's case: the server and the printer lost power, the service comes back to a paused print."""
    _service, printer = await _auto_print(harness)
    await harness.stop()
    printer["print"].update(gcode_state="PAUSE", stg_cur=POWER_LOSS)
    harness.notifier.sent.clear()
    await harness.start()
    await connect_printer(harness, printer)
    await _second_look(harness)
    await until(lambda: harness.store.outbox_count() == 0)
    assert harness.events.count("resume") == 1
    paused = _head(harness, "⏸")
    assert len(paused) == 1 and "Продолжаю автоматически" in paused[0]


async def test_the_limits_survive_a_restart(harness):
    _service, printer = await _auto_print(harness)
    for layer in (11, 12, 13):
        await _paused(harness, printer, POWER_LOSS, layer=layer)
        await running(harness, printer, state="RUNNING")
        harness.clock.advance(minutes=11)
    await harness.stop()
    printer["print"].update(gcode_state="PAUSE", stg_cur=POWER_LOSS, layer_num=14)
    await harness.start()
    await connect_printer(harness, printer)
    await _second_look(harness)
    await until(lambda: harness.store.outbox_count() == 0)
    assert harness.events.count("resume") == 3


async def test_a_restart_into_an_owner_pause_sends_its_reason_once(harness):
    _service, printer = await _auto_print(harness)
    await _paused(harness, printer, 16)
    await harness.stop()
    await harness.start()
    await connect_printer(harness, printer)
    await until(lambda: harness.store.outbox_count() == 0)
    assert "resume" not in harness.events
    assert len(_head(harness, "⏸")) == 1  # announced before the restart, not again


async def test_auto_resume_off_behaves_as_before(harness):
    _service, printer = await _auto_print(harness, on=False)
    await _paused(harness, printer, POWER_LOSS)
    assert "resume" not in harness.events
    paused = _head(harness, "⏸")
    assert len(paused) == 1 and paused[0].startswith("⏸ Печать на паузе\n")
    assert "stg" not in paused[0] and "Пауза:" not in paused[0]
    await harness.stop()
    harness.notifier.sent.clear()
    await harness.start()
    await connect_printer(harness, printer)
    await until(lambda: harness.store.outbox_count() == 0)
    assert "resume" not in harness.events and _head(harness, "⏸") == []


async def test_no_auto_resume_while_the_link_is_down(harness):
    _service, printer = await _auto_print(harness)
    await _status(harness, LinkStatus.DISCONNECTED)
    await _paused(harness, printer, POWER_LOSS)
    assert "resume" not in harness.events
    assert "Сам не продолжаю: принтер не на связи" in _head(harness, "⏸")[-1]


async def test_no_auto_resume_when_the_send_fails(harness):
    _service, printer = await _auto_print(harness)
    harness.links[-1].refuse = True
    await _paused(harness, printer, POWER_LOSS)
    assert "resume" not in harness.events
    assert "Сам не продолжаю: принтер не на связи" in _head(harness, "⏸")[-1]


# -- a part with copies (cad-workshop COPIES): an object per copy, sliced where cad-workshop laid them ---


def add_copies_job(store: Store, settings: Settings, tmp_path: Path, n: int = 3):
    from roles_fixtures import copies_part

    folder = tmp_path / "cad-copies"
    folder.mkdir(exist_ok=True)
    path, roles, manifest = copies_part(folder, n)
    manifest["roles"] = "copies.roles.json"
    return jobs_module.create_job_from_bytes(store, settings, json.dumps(manifest).encode("utf-8"), path.read_bytes(), roles)


async def test_copies_slice_unarranged_with_the_roles_on_every_copy(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_copies_job(store, service._settings, tmp_path)
    from bambu_mcp import rolemap

    assert rolemap.load(jobs_module.job_dir(service._settings, job.id)) is not None   # the role map is kept
    await service.slice_job(job.id)
    sent = json.loads(service._slicer.requests[-1].to_json())
    assert sent["arrange"] is False and sent["kit"] is False and sent["plates"] == [1]
    assert sent["compile"]["copies"] == 1 and sent["compile"]["triangles"] == 12   # one copy's runs
    plain = add_role_job(store, service._settings, tmp_path)
    await service.slice_job(plain.id)
    assert "arrange" not in json.loads(service._slicer.requests[-1].to_json())     # a part as before
    store.close()


async def test_copies_take_no_small_part_choice(tmp_path):
    from bambu_mcp.manifest import parse_manifest

    service, store, _notifier = small_service(tmp_path)
    job = add_copies_job(store, service._settings, tmp_path)
    manifest = parse_manifest(json.loads(job.manifest_json))
    assert service_module._small_offer(job, manifest, _cooling_lint(64)) is None
    for small in (Small(copies=2), Small(tower=True)):
        with pytest.raises(ValueError, match="копи"):
            await service.slice_job(job.id, small=small)
    assert not service._slicer.requests
    store.close()


async def test_copies_proposal_says_any_copy_can_be_skipped(tmp_path):
    service, store, _notifier = role_service(tmp_path, roles_default=True)
    job = add_copies_job(store, service._settings, tmp_path, 3)
    text = await service.propose(job.id)
    assert "Копий на столе: 3, любую можно пропустить на принтере" in text
    assert "—" not in text.split("Копий")[1].split("\n")[0]
    store.close()


async def test_old_agent_without_arrange_gets_a_clear_line(tmp_path):
    old = FakeSlicer(SliceOutcome("failed", detail="422: unknown job field: arrange"))
    service, store, notifier = role_service(tmp_path, roles_default=False, slicer=old)
    job = add_copies_job(store, service._settings, tmp_path)
    await service.slice_job(job.id)
    await drain(service)
    assert store.job(job.id).status == "slice_failed"
    assert any(OLD_AGENT_COPIES_TEXT in m["text"] for m in notifier.sent)
    assert "—" not in OLD_AGENT_COPIES_TEXT and ";" not in OLD_AGENT_COPIES_TEXT
    store.close()
