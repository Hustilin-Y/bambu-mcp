"""bambu-service: one asyncio process wiring the printer link to notifications and the journal.

MQTT link (paho thread) -> PrinterState -> events -> journal + outbox (one SQLite transaction),
then a sender task delivers the outbox in order (with camera snapshots), retrying through
outages and restarts. Plus the post-print questions, the button presses and the quarterly
tariff reminder. Phase 2: print jobs are proposed and sliced on the owner's PC (wake it,
slice, send the summary with the plate picture).
"""

from __future__ import annotations

import asyncio
import collections
import contextlib
import functools
import hashlib
import json
import logging
import math
import os
import re
import secrets as _secrets
import shutil
import signal
import uuid
from collections.abc import Awaitable, Callable, Collection, Coroutine, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

from bambu_mcp import models as models_module
from bambu_mcp import camera as camera_module
from bambu_mcp import jobs as jobs_module
from bambu_mcp import mcp_server
from bambu_mcp import rolemap
from bambu_mcp.rolemap import part_has_fits
from bambu_mcp.calibration_runs import guard_lines, tower_job_temps
from bambu_mcp.calibration_service import RUN_JOB_FIXED, RunDriver, kind_text, value_text
from bambu_mcp.catalogue import Catalogue, Line, load_builtin
from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.compiler import MAX_COPIES, RolePlan, Small, plan_roles
from bambu_mcp.config import Secrets, Settings, with_country
from bambu_mcp.prices import track as price_track
from bambu_mcp.prices.fetch import new_client as new_prices_client
from bambu_mcp.cost import (
    CostBreakdown,
    CurrencyMismatch,
    sum_costs,
    tariff_check_due,
    tariff_reminder_enabled,
)
from bambu_mcp.events import CANCEL_ERROR, Event, EventDetector, EventKind, event_identity, next_repeat
from bambu_mcp.evaluation import (
    DEFAULT_GOAL,
    GOALS,
    VariantMetrics,
    base_variant,
    candidates,
    first_metric_unknown,
    goal_base,
    goal_record,
    job_goal,
    parse_goal,
    score,
    strength_proxy,
)
from bambu_mcp.filament_resolve import Resolution, resolve
from bambu_mcp.foreign import FOREIGN_DIR, Plan, file_picker, foreign_toolpaths, plate_plan
from bambu_mcp.jobs import EvaluationFailed, JobBusy, SliceStart
from bambu_mcp.journal import NO_SPOOL, PROGRESS_META, TERMINAL_KINDS, Journal, Slot
from bambu_mcp.logthrottle import Throttle
from bambu_mcp.manifest import (
    GOAL_KEYS,
    Manifest,
    ManifestError,
    needs_mapping,
    parse_manifest,
    used_filaments,
    verify_file,
)
from bambu_mcp.messages import (
    BED_OFF_TEXT,
    _duration,
    EVALUATING_TEXT,
    MAX_BUTTONS,
    UNLOAD_ASK_TEXT,
    UNLOAD_DONE_TEXT,
    UNLOAD_STALE_TEXT,
    drying_reminder,
    currency_label,
    low_stock_notice,
    price_drop_notice,
    unload_buttons,
    unseen_end_answer,
    unseen_end_buttons,
    unseen_end_question,
    eval_buttons,
    failure_buttons,
    failure_question,
    fit_question,
    filament_lines,
    filament_source_lines,
    filament_pick_buttons,
    filament_slot_buttons,
    goal_buttons,
    job_name,
    md_literal,
    plate_buttons,
    plate_question,
    plate_tip,
    post_print_buttons,
    print_buttons,
    reset_buttons,
    render_event,
    render_print_refused,
    render_print_started,
    render_proposal,
    render_sliced,
    render_start_confirmation,
    render_start_unconfirmed,
    render_stop_confirmation,
    render_variants,
    goal_warning,
    SMALL_COPIES,
    slot_buttons,
    single_part_buttons,
    small_part_buttons,
    small_part_line,
    spool_buttons,
    spool_question,
    start_buttons,
    tip_lines,
    control_buttons,
    snap_buttons,
    stop_buttons,
    tariff_reminder,
    variant_buttons,
)
from bambu_mcp.names import slug
from bambu_mcp.notify import Button, LogNotifier, Notifier, Press, SendError, ServiceNotifyClient, paragraphs
from bambu_mcp.printer import ftps
from bambu_mcp.printer.ftps import StorageReadError, UploadError
from bambu_mcp.pause_reason import classify, raw_fields
from bambu_mcp.printer.hms import HmsTexts
from bambu_mcp.printer.link import (
    GCODE_3MF_SUFFIX,
    TASK_ID_RE,
    LinkStatus,
    PrinterLink,
    SPEED_LEVELS,
    PrinterNotConnected,
    print_flags_sent,
)
from bambu_mcp.plate_check import PlateVerdict, judge, too_dark
from bambu_mcp.plate_refs import PlateRefRefused, PlateRefs
from bambu_mcp.scans import locked
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY, PrinterState, Tray, apply, nozzle_hardened
from bambu_mcp.printgate import (
    ControlRefused,
    PrintFileError,
    PrintFileInfo,
    PrintRefused,
    gate_hash,
    manual_unload_needed,
    preflight,
    print_file_info,
)
from bambu_mcp.proposal import (
    EXTERNAL_SLOT_NUMBER,
    MAX_SLOT_NUMBER,
    SlotChoice,
    SlotUnusable,
    UsableSlot,
    job_hints,
    job_material,
    last_settings,
    layer_lock,
    pick_slot,
    pick_slots,
    predict_cost,
    resolve_settings,
    slot_number,
    slot_position,
    slot_words,
    slots_from_json,
    slots_to_json,
    usable_slots,
)
from bambu_mcp.redact import install_redaction
from bambu_mcp.slicer import (
    SLICED_FILE_HELD,
    WAKE_BUDGET_S,
    FetchError,
    GatewayWaker,
    SliceClient,
    SliceOutcome,
    SliceRequest,
    WakeError,
)
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Job, OutboxRow, Spool
from bambu_mcp.drying import ACTIVE, DRY_WATCH_S, EARLY_LEFT_MIN, OWN_STOP_S, TEXTS, DryRefused, reason_text
from bambu_mcp.effects import effect_of
from bambu_mcp.material_checks import (
    abrasive_problem,
    dry_due_days,
    drying_note,
    printer_k_note,
    strength_note,
    stronger_spool,
)
from bambu_mcp.materials import dry_settings

log = logging.getLogger(__name__)

DEFAULT_ENV = "/srv/bambu/.env"
DB_NAME = "bambu.db"
SNAPSHOT_NAME = "snapshot.jpg"
LOCAL_KEY_META = "control_local"
# A print start time the service records itself, for a printer that reports none (the P2S never sends
# gcode_start_time). The prefix keeps it apart from any value a printer sends.
SERVICE_START_PREFIX = "svc:"
# The start time of a print this service started: its task id is the epoch second of the start
# (``_new_task_id``), and the printer echoes the task id in every report.
TASK_START_PREFIX = "task:"
# A print first seen after a gap whose start, worked out from its percent and remaining minutes, is
# this much later than the open row's print should have ended is another print: the margin covers the
# printer's estimate. A pause during the gap longer than the whole print reads as a reprint too.
REPRINT_MARGIN_MIN = 30.0
ISSUED_TASKS_META = "issued_task_ids"  # the task ids this service sent, newest last (JSON list)
ISSUED_TASKS_KEPT = 200
FOREIGN_FETCH_TIMEOUT_S = 300.0
SNAPSHOT_KINDS = frozenset({EventKind.FIRST_LAYER_DONE, EventKind.HALFWAY, EventKind.FINISHED, EventKind.FAILED})
SNAP_KINDS = frozenset({EventKind.FIRST_LAYER_DONE, EventKind.HALFWAY})  # their message has "📷 Снимок сейчас"
SNAP_BUTTON_LIFE_S = 24 * 3600
ACTIVE_STATES = frozenset({"PREPARE", "RUNNING", "PAUSE"})
AUTH_FAILED_TEXT = "Принтер отклонил код доступа: проверь, не сменился ли он"
TARIFF_META_KEY = "tariff_reminded_on"
TARIFF_CHECK_INTERVAL_S = 24 * 3600
DRY_REMIND_CHECK_INTERVAL_S = 10 * 60
LOW_STOCK_BASELINE_META_KEY = "low_stock_baseline"  # set once the spools already low were stamped silently
LOW_STOCK_CHECK_INTERVAL_S = 10 * 60  # the safety net: the hooks after a booking or a weighing do the work
PRICES_META_KEY = "prices_run_on"  # ISO date (owner's time) of the last daily price run
PRICES_TICK_S = 3600  # the price loop wakes at least this often, so clock and timezone changes count
DRY_REMIND_META_KEY = "dry_remind_on"  # ISO date the daily drying reminder was last queued
DEDUPE_MAX = 128  # service-notify limit for a dedupe key
MAX_SPOOL_BUTTONS = MAX_BUTTONS - 1  # plus "не списывать"
NO_SPOOL_TEXT = "🚫 Не списывать"
# Outbox retries: 30 s doubling to 30 min. The add-in keeps dedupe keys for 7 days, so a
# retry never shows twice; after a day the news is stale and the message is dropped.
OUTBOX_BACKOFF_START_S = 30.0
OUTBOX_BACKOFF_MAX_S = 30 * 60.0
OUTBOX_GIVE_UP_S = 24 * 3600.0
PRESS_RESTART_S = 5.0
# tray_now: 0..15 = the owner's slot number - 1, 254 = external spool, 255 = nothing loaded.
_MAX_AMS_TRAY = 15
# meta key: the source that fed the last print, {"ams": int, "slot": int, "at": int}, or "" once
# the owner said the external strand is out of the head. See printgate.manual_unload_needed.
FEED_META_KEY = "feed_source"
EXTERNAL_SLOT: Slot = (EXTERNAL_AMS, EXTERNAL_TRAY)
# Jobs (phase 2).
DEFAULT_NAMED_SET = "standard"
# The agent always slices on its standard process set: a named set travels as overrides.
PROCESS_SET = "standard"
DEFAULT_PLATE_TYPE = "Textured PEI Plate"
JOB_HISTORY = 200  # newest jobs searched for the part's last settings and colour
BUSY_RETRY_S = 30.0
CLAIMABLE = ("new", "sliced", "slice_failed")
SLICE_BUTTON_TEXT = "✂️ Нарезать"
CHANGE_BUTTON_TEXT = "⚙️ Изменить"
CHANGE_TEXT = "Скажи ассистенту, что поменять: слот, стенки, заполнение, поддержки, пластину"
SLOT_UNUSABLE_TEXT = "Слот {n} пустой или без катушки с пресетом, выбери другой"
SLICED_KIND = "job_sliced"
SLICED_TEXT_KIND = "job_sliced_text"  # the summary sent after its picture when too long for a caption
CAPTION_MAX = 1024  # Telegram photo caption limit, in UTF-16 code units
_WAKE_TEXTS = {
    "refused": "шлюз отклонил запрос пробуждения ПК",
    "unreachable": "шлюз не ответил на запрос пробуждения ПК",
    "not_configured": "ПК выключен, а шлюз для пробуждения не настроен",
}
ATTACHMENTS_DIR = "outbox-files"  # data_dir/<this>/<sha256 of the dedupe key>/<file>
ATTACHMENT_KINDS = frozenset({"job_sliced", "print_confirm"})  # outbox kinds that may carry stored files
PLATE_FRAME_NAME = "plate.jpg"  # the bed frame under a start question the check did not judge empty
PLATE_FRAMES_DIR = "plate_frames"  # data_dir/<this>/<confirmation id>.jpg: the frame each verdict was made on
PLATE_FRAMES_KEEP_S = 3600.0  # older ones are swept at the next start question (a question lives 10 minutes)
# Printing (phase 3).
PRINT_CACHE_DIR = "print-cache"  # data_dir/<this>/<sliced file>, fetched from the PC
BUILD_POLL_S = 3.0  # a PC build's status is read this often
BUILD_WAIT_S = 660.0  # slice-agent kills a build at 600 s: past this the service gives up on it
BUILD_MISSES = 3  # status reads in a row that may fail before the service gives up on a build
MODEL_TASK_KEEP_S = 600.0  # a finished build or job creation stays in the snapshot this long
BUILD_ERRORS = {
    "timeout": "сборка не уложилась в 10 минут",
    "no print manifest": "сборка не записала файл для печати (в модели нет 3MF?)",
}
PRINT_CACHE_KEEP = 20  # sliced files kept, newest first (0.5 to 5 MB each, on /srv)
START_WATCH_S = 30.0  # after project_file: our task_id must show up PREPARE or RUNNING
REPORT_WAIT_S = 5.0  # a fresh pushall before the checks
START_REPORTED = frozenset({"PREPARE", "RUNNING"})
UPLOAD_TIMEOUT_S = 300.0  # the whole FTPS upload: ftps.upload has only per-socket timeouts
_CONFIRM_ID_RE = re.compile(r"[0-9a-f]{32}", re.ASCII)
_HEX_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}", re.ASCII)  # a spool colour slice-agent takes
_HASH_CHUNK = 1 << 16
UPLOADING_TEXT = "⏳ Загружаю на принтер…"
STARTING_TEXT = "⏳ Уже запускаю печать"
CANCELLED_TEXT = "Печать отменена"
_SPENT_TEXTS = {
    "used": "Эта кнопка уже нажата, второй раз печать не запускается",
    "expired": "⌛ Подтверждение истекло, подготовь печать заново",
    "cancelled": "Печать отменена, подготовь её заново, если нужно",
}
NOT_SLICED_TEXT = "Задание «{name}» не нарезано, сначала нарежь его"
# A start confirmation an evaluation run made stale (ruling R5: the PC file is re-sliced).
REEVALUATED_OUTCOME = "reevaluated"
REEVALUATED_TEXT = "⌛ Настройки подбираются заново, подготовь печать после подбора"
EVAL_INTERRUPTED_ERROR = "evaluation interrupted by a service restart"
RESTORE_WAIT_S = 60.0  # at start-up, how long a cut-off run's proposal waits for the slots
EVAL_INTERRUPTED_TEXT = (
    "Подбор вариантов для «{name}» не закончен: подбор прерван перезапуском сервиса. "
    "Нажми «🔍 Подобрать» ещё раз"
)
JOB_CHANGED_TEXT = "Задание изменилось после подтверждения, подготовь печать заново"
NEW_WARNING_TEXT = "Этого не было в подтверждении, подготовь печать заново"
FILE_GONE_TEXT = "Нарезанного файла уже нет на сервере, подготовь печать заново"
FILE_CHANGED_TEXT = "Нарезанный файл изменился после подтверждения, подготовь печать заново"
NOT_CONNECTED_TEXT = "Принтер не на связи, команда не отправлена"
INTERNAL_TEXT = "внутренняя ошибка сервиса"
INTERRUPTED_TEXT = (
    "⚠️ Запуск печати «{name}» прервался из-за перезапуска сервиса. Не знаю, начал ли принтер печатать. "
    "Посмотри на экран принтера. Команда повторно не отправляется."
)
UPLOAD_TIMEOUT_TEXT = "Файл не загрузился на принтер: загрузка на принтер не уложилась в 5 минут"
NO_JOB_TEXT = "Задание не найдено"
NO_PLATE_TEXT = "В задании нет пластины {plate}"
# The confirmed stop.
STOP_SENT_TEXT = "⏹ Команда остановки отправлена"
STOP_CANCELLED_TEXT = "Остановка отменена"
STOP_NOT_CONNECTED_TEXT = "Принтер не на связи, остановка не отправлена"
STOP_NOT_FRESH_TEXT = "Принтер ещё не прислал свежий отчёт после переподключения, остановка не отправлена"
STOP_OVER_TEXT = "Эта печать уже не идёт, останавливать нечего"
STOP_UNSURE_TEXT = "⚠️ Не знаю, дошла ли команда остановки. Посмотри на принтер, повторно она не отправляется"
APP_NOTES_KEPT = 5
NOTE_DONE_S = 120  # how long the tab shows that a press worked (an open tab reads every 30 s at worst)
NOTE_FAILED_S = 3600  # and that something didn't: a refused prepare is told nowhere else
RESUME_RETRY_S = 60  # a resume the printer didn't act on may be pressed again after this
# A print closed as interrupted unseen whose end the owner is asked about: meta key plus the row id,
# "asked" until the first «Допечаталась» / «Прервана» press, then the answer (a second press is ignored).
UNSEEN_END_META = "unseen_end:"
UNSEEN_END_ASKED = "asked"
# Auto resume (owner 2026-12-10): a pause neither the owner's nor an emergency is resumed at once.
# The bed set by ``set_bed_temp`` and not taken over since, JSON {target, at, told}: "" when off.
BED_HEAT_META = "bed_heat"
BED_CHECK_S = 300.0
BED_TAKEN_S = 120.0  # the printer reports a new target by then: another one is somebody else's
BED_OFF_BUTTON = "bed:off"
BED_ON_TEXT = "🔥 Стол греется до {target} °C уже {hours} ч, печати нет."
BED_OFF_DONE_TEXT = "Нагрев стола выключен"
BED_BUSY_TEXT = "Идёт печать, стол не трогаю"
BED_FAILED_TEXT = "Не получилось: принтер не на связи. Выключи стол на экране принтера"
AUTO_RESUME_META = "auto_resume"  # the print's auto resumes and the service's own pause, kept across restarts
AUTO_RESUME_MAX = 3  # auto resumes per print
AUTO_RESUME_GAP_S = 600  # no auto resume this soon after the previous one
AUTO_RESUME_SETTLE_S = 5.0  # an error may come a report after the pause: look again before resuming
AUTO_RESUMED_SAY_S = 600  # the printer's resume this soon after an auto resume is announced as automatic
OWNER_PAUSE_WAIT_S = 60  # a pause the service sent that the printer did not take by then is forgotten
PAUSE_TITLE = "⏸ Пауза"
AUTO_RESUMED_TITLE = "▶️ Печать продолжена автоматически"
AUTO_RESUME_SENT_TEXT = "Продолжаю автоматически."  # sent unless the second look finds a reason not to
AUTO_RESUME_HELD_TEXT = "Сам не продолжаю: {why}. Продолжить можно кнопкой «Продолжить»."
PAUSE_UNKNOWN_TEXT = "Причина паузы не распознана: {raw}. Сам не продолжаю."
SNAPSHOT_TEXT = "📷 Снимок"
CONTROL_NOT_RUNNING_TEXT = "Печать не идёт, ставить на паузу нечего"
CONTROL_NOT_PAUSED_TEXT = "Печать не на паузе, продолжать нечего"
CONTROL_OTHER_TEXT = "Сейчас идёт другая печать, а кнопка была для прежней. Ничего не отправлено"
CONTROL_RESUME_SENT_TEXT = "Команда продолжить уже отправлена, жду принтер"
STOP_OTHER_TEXT = "Сейчас идёт другая печать, а кнопка была для прежней. Остановка не отправлена"
STOP_UNVERIFIED_TEXT = (
    "Не могу проверить, что это та же печать, а не её повтор. Остановка не отправлена, запроси её заново"
)
_STOP_SPENT_TEXTS = {
    "used": "Эта кнопка уже нажата, остановка второй раз не отправляется",
    "expired": "⌛ Подтверждение истекло, остановка не отправлена. Запроси её заново, если нужно",
    "cancelled": STOP_CANCELLED_TEXT,
}
# A confirmation that would reach Telegram with less than this left goes out without buttons.
MIN_BUTTONS_LIFE_S = 5
_EXPIRED_ON_SEND = {"print_confirm": _SPENT_TEXTS["expired"], "stop_confirm": _STOP_SPENT_TEXTS["expired"]}
TLS_TEXT = (
    "Загрузка на принтер идёт по TLS с проверкой сертификата: в настройках нужны "
    + md_literal('tls_mode = "ca"')
    + " и "
    + md_literal("ca_file")
)
TLS_ERROR = 'printing needs tls_mode = "ca" and ca_file in the config: the FTPS upload checks the printer certificate'

Camera = Callable[[], Awaitable[bytes | None]]
Clock = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[None]]
# ftps.upload(host, serial, access_code, ca_file, local, remote_name): blocking, run in a thread.
Uploader = Callable[[str, str, str, Path, Path, str], None]
# ftps.download: host, serial, access code, CA file, pick, dest -> the name read
Fetcher = Callable[[str, str, str, Path, Callable[[list[str]], str | None], Path], str]


class Link(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...

    def request_full_report(self) -> None: ...

    def set_tray(
        self,
        ams: int,
        slot: int,
        tray_info_idx: str,
        tray_type: str,
        color_rgba: str,
        nozzle_temp_min: int,
        nozzle_temp_max: int,
    ) -> dict: ...

    def start_project(
        self, *, file: str, plate: int, md5: str, subtask_name: str, task_id: str, ams: int, slot: int
    ) -> None: ...

    def pause(self) -> None: ...

    def resume(self) -> None: ...

    def set_bed_temp(self, target: int) -> dict: ...

    def set_speed(self, level: int) -> dict: ...

    def dry(self, ams: int, filament: str, temp: int, hours: int, cooling_temp: int) -> dict: ...

    def dry_stop(self, ams: int) -> dict: ...

    def stop_print(self) -> None: ...


class Slicer(Protocol):
    """``slicer.SliceClient``."""

    async def health(self) -> bool: ...

    async def slice(self, job: SliceRequest, file_bytes: bytes) -> SliceOutcome: ...

    async def fetch_png(self, name: str, plate: int) -> bytes | None: ...

    async def fetch_file(self, name: str, dest: Path) -> str: ...

    async def fetch_toolpath(self, name: str, dest: Path) -> None: ...

    def known_bases(self) -> frozenset[str] | None: ...

    def forget_bases(self) -> None: ...

    async def bases(self) -> frozenset[str] | None: ...

    async def studio_presets(self) -> list[dict]: ...

    async def export_preset(self, name: str, base: str, values: Mapping[str, float | int]) -> dict: ...


class Waker(Protocol):
    """``slicer.GatewayWaker``."""

    async def wake_and_wait(self, budget_s: float = WAKE_BUDGET_S) -> bool: ...


class _SliceFailed(Exception):
    """``error`` (English) goes into the job row, ``text`` (Russian, Markdown-safe) to the owner."""

    def __init__(self, error: str, text: str) -> None:
        super().__init__(error)
        self.error = error
        self.text = text


@dataclass(frozen=True)
class SlicePlan:
    """Everything a slice of one job is made with, resolved from the job and the printer state."""

    manifest: Manifest
    settings: dict[str, object]
    choice: SlotChoice
    spool: Spool | None
    material: str  # canonical: as in settings.power_w when listed there
    color: str | None  # the slot's colour, preferred for the part next time
    plate_type: str
    nozzle: str
    named_set: str  # its values are in ``settings``, the agent always gets PROCESS_SET
    filament: str | None  # the spool's Bambu Studio filament preset
    usable: tuple[UsableSlot, ...] = ()  # slots the owner may choose instead
    # (primary, secondary, source, reason) from evaluation.job_goal: its base point is in ``settings``
    goal: tuple[str, str | None, str, str | None] = ("balanced", None, "fallback", None)
    # A multi-filament job (manifest.is_multi): a slot per used filament, keyed by filament index;
    # one preset and colour per declared filament, in index order. Empty for one filament.
    choices: Mapping[int, SlotChoice] = field(default_factory=dict)
    presets: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    spools_by_filament: Mapping[int, Spool | None] = field(default_factory=dict)
    # The generated preset of each linked spool (filament_resolve), None for an unlinked one:
    # one entry for a single-filament job with a spool, else aligned with ``presets``.
    resolutions: tuple[Resolution | None, ...] = ()
    # What the part compiler adds (``Service._role_plan``): its overrides go over ``settings`` in the
    # request only, so ``settings`` (stored as ``settings_json``) never holds a role key. None: nothing.
    role_plan: RolePlan | None = None
    # The keys of the layers above role defaults (the owner's, the locked layer, the variant, the goal's
    # base point): a role key never replaces them. An evaluation adds each variant's own keys to them.
    fixed: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _EvalRun:
    """An evaluation run claimed on a job: what it slices and what a failure restores."""

    job: Job
    plan: SlicePlan  # the goal's plan: its slot, spool and goal hold for every variant
    prev_status: str  # the job's status before the run, given back at its end
    settings: list[dict[str, object]]  # the balanced baseline first (evaluation.candidates)
    before_text: str  # the proposal before the run: a failed baseline puts it back
    before_buttons: list[list[Button]]
    message_id: str | None  # the proposal message pressed, None from a tool call
    previous: str | None  # the job's variants_json before the run, given back if it fails
    explicit: dict[str, object]  # the owner's settings, the same in every variant
    base_index: int | None  # the goal's base point among ``settings``


@dataclass(frozen=True)
class PrepareResult:
    """A start confirmation sent to Telegram: only the owner's press on it starts the print."""

    confirm_id: str
    text: str
    warnings: list[str]
    plate: dict[str, Any] | None = None  # the empty-plate check's verdict, None when the check is off


@dataclass(frozen=True)
class StopRequest:
    """A stop confirmation sent to Telegram: only the owner's press on it stops the print."""

    confirm_id: str
    text: str


@dataclass(frozen=True)
class _StopProblem:
    """Why a stop is not asked for or not sent: ``reason`` for the outcome, English and Russian."""

    reason: str
    error: str
    text: str


@dataclass(frozen=True)
class _PrintTarget:
    """What a start prints, read from the job's slice result and the current slot mapping.

    Built the same way at prepare and at the press, so the gate hash compares like with like.
    """

    job: Job
    plate: int
    file: str  # the sliced file name: on the PC, in the cache, on the USB stick
    expected_sha256: str | None  # recorded at slicing
    choice: SlotChoice
    spool: Spool | None  # mapped to the slot now
    nozzle: str  # "0.4"
    plate_type: str
    # A multi-colour slice: the slot of each used filament as sliced, its spool now, and how
    # many filaments the file declares (the start maps each). Empty for one filament.
    choices: Mapping[int, SlotChoice] = field(default_factory=dict)
    spools_by_filament: Mapping[int, Spool | None] = field(default_factory=dict)
    declared: int = 0


@dataclass(frozen=True)
class _CheckedFile:
    """A sliced plate fetched into the print cache and checked against the printer, as a start needs."""

    target: _PrintTarget
    info: PrintFileInfo
    path: Path
    sha256: str
    warnings: tuple[str, ...]


class _StartSent(Exception):
    """``project_file`` may have left: the outcome is ``unconfirmed``, never a refusal."""


class _StartRefused(Exception):
    """The press does not start the print. ``reason`` goes into the confirmation's outcome."""

    def __init__(self, reason: str, lines: list[str]) -> None:
        super().__init__(reason)
        self.reason = reason
        self.lines = lines


@dataclass
class _StartWatch:
    """The report the press waits for: our ``task_id``, PREPARE or RUNNING, after the send."""

    task_id: str
    event: asyncio.Event
    announced: bool = False  # the STARTED event message (with the stop button) was queued
    flags: str | None = None  # JSON of the print_flags sent, for the print's passport
    plate: int | None = None  # the kit plate we sent, None for a part


LinkFactory = Callable[[Callable[[dict], None], Callable[[LinkStatus], None]], Link]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def notify_dedupe(key: str) -> str:
    """The key itself, or its SHA-256 when it exceeds the add-in's 128-character limit."""
    if len(key) <= DEDUPE_MAX:
        return key
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def default_plate_type(store: Store, profile: Any) -> str:
    """The bed type slicing uses when a model names none: the default plate's, else Textured PEI."""
    for plate in store.plates():
        if plate.is_default:
            if plate.bed_type in profile.plate_types:
                return plate.bed_type
            log.warning("default plate %d has an unknown bed type, using %s", plate.id, DEFAULT_PLATE_TYPE)
    return DEFAULT_PLATE_TYPE


def _tray_slot(report: dict) -> Slot | None:
    """AMS slot the printer currently feeds from, if the report says so."""
    p = report.get("print")
    ams = p.get("ams") if isinstance(p, dict) else None
    raw = ams.get("tray_now") if isinstance(ams, dict) else None
    try:
        tray = int(raw)
    except (TypeError, ValueError):
        return None
    if tray == EXTERNAL_TRAY:  # 254: the external spool (255 means nothing is feeding)
        return EXTERNAL_AMS, EXTERNAL_TRAY
    if not 0 <= tray <= _MAX_AMS_TRAY:
        return None
    return slot_position(tray + 1)


def _rows_json(rows: list[list[Button]] | None) -> list[list[dict[str, str]]] | None:
    return [[{"id": b.id, "text": b.text} for b in row] for row in rows] if rows else None


def _rows_buttons(rows: list[list[dict[str, str]]] | None) -> list[list[Button]] | None:
    return [[Button(b["id"], b["text"]) for b in row] for row in rows] if rows else None


class Service:
    def __init__(
        self,
        secrets: Secrets,
        settings: Settings,
        store: Store,
        notifier: Notifier,
        link_factory: LinkFactory,
        camera: Camera,
        *,
        clock: Clock = _utc_now,
        sleep: Sleep = asyncio.sleep,
        slicer: Slicer | None = None,
        waker: Waker | None = None,
        uploader: Uploader = ftps.upload,
        fetcher: Fetcher = ftps.download,
        watch_s: float = START_WATCH_S,
        report_wait_s: float = REPORT_WAIT_S,
        upload_timeout_s: float = UPLOAD_TIMEOUT_S,
        restore_wait_s: float = RESTORE_WAIT_S,
        resume_settle_s: float = AUTO_RESUME_SETTLE_S,
        prices_client: httpx.AsyncClient | None = None,
        prices_resolver: Any = None,
    ) -> None:
        self._secrets = secrets
        self._settings = settings
        self._store = store
        self._notifier = notifier
        self._link_factory = link_factory
        self._camera = camera
        self._clock = clock
        self._sleep = sleep
        self._resume_settle_s = resume_settle_s
        self._tz = ZoneInfo(settings.timezone)
        self._journal = Journal(store, settings)
        self._journal.on_split = self._tell_split
        self._detector = EventDetector(store, settings.plate_cool_c)
        # scripts/extract_hms.py output for the profile's device prefix, kept in data_dir.
        hms_name = settings.profile.hms_file
        hms_path = Path(settings.data_dir) / hms_name if hms_name else None
        if hms_path is None or not hms_path.is_file():
            log.warning("HMS text table %s not found, HMS messages show codes only", hms_path or "(no prefix)")
        self._hms_texts = HmsTexts.load(hms_path)

        self._state = PrinterState.empty()
        self._link_status = LinkStatus.DISCONNECTED
        self._link: Link | None = None  # while run() is running
        self._state_fresh = False  # a report with gcode_state arrived since the last CONNECTED
        self._presence_synced = False  # the store's slot presence was compared with a report this run
        self._dry_watch: dict[int, dict[str, Any]] = {}  # AMS unit -> the last drying start (design 17.4)
        self._dry_stopped: dict[int, float] = {}  # AMS unit -> when we sent a stop
        self._dry_ended: dict[int, int] = {}  # AMS unit -> minutes left when its end text went out
        self._dry_left: dict[int, int] = {}  # AMS unit -> minutes left last seen while it dried
        self._slot: Slot | None = None  # AMS slot of the current or last print
        self._tray_raw: dict[str, Any] = {}  # last tray_now / tray_tar seen, for the change log
        self._job_seen: tuple[tuple, datetime] | None = None  # job identity, first seen at
        self._first_report = True  # the first state after start or a link drop is checked against the journal
        self._progress_mark: tuple | None = None  # (identity, percent, layer) last written to PROGRESS_META
        self._auth_alerted = False
        self._head_image: tuple[int, bytes | None] | None = None  # outbox head's snapshot
        self._quiet = Throttle(log)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._inbox: asyncio.Queue[tuple[str, Any]] | None = None
        self._outbox_wake: asyncio.Event | None = None
        self._stop_requested: asyncio.Event | None = None
        self._slicer = slicer
        self._waker = waker
        self._slice_tasks: set[asyncio.Task] = set()
        self._evaluating: set[int] = set()  # job ids with an evaluation run in flight
        self._eval_progress: dict[int, dict[str, Any]] = {}  # job id -> variants done of the run (14.6)
        # Printing (phase 3).
        self._uploader = uploader
        self._fetcher = fetcher
        self._snap_minute: int | None = None  # the minute of the last camera frame queued on request
        self._plan_tasks: set[asyncio.Task] = set()  # file lookups of prints started elsewhere
        self._plan_reading: set[int] = set()  # journal rows whose file is being read now
        self._paths_for: int | None = None  # the journal row whose toolpaths were last built or tried (once each)
        self._watch_s = watch_s
        self._report_wait_s = report_wait_s
        self._upload_timeout_s = upload_timeout_s
        self._start_lock = asyncio.Lock()  # one start at a time
        self._press_tasks: set[asyncio.Task] = set()  # starts and prepares run off the press loop
        self._preparing: set[int] = set()  # job ids with a prepare from a button in flight
        self._report_waiters: set[asyncio.Event] = set()
        self._restore_wait_s = restore_wait_s
        self._watch: _StartWatch | None = None
        self.app_notes: collections.deque[dict[str, Any]] = collections.deque(maxlen=APP_NOTES_KEPT)
        self._app_preparing: asyncio.Task | None = None  # the Mini App's prepare, one at a time
        self._app_preparing_for: dict[str, int] | None = None  # its job and plate, for the tab's wait
        self.catalog = models_module.Catalog(settings, store)  # the Mini App's 3D models
        self._models_wake = asyncio.Event()  # set: the models loop syncs now, not in 10 minutes
        self._model_tasks: dict[str, dict[str, Any]] = {}  # model id -> its build or job creation (14.4, 14.5)
        self._model_job_lock = asyncio.Lock()  # one start_model_job at a time
        self._control: dict[str, bool] = {}  # task id -> paused variant last put on its control message
        self._control_restored = False  # the running print's control message was looked up after start
        self._resumed: dict[str, float] = {}  # task id -> when resume was sent, the printer not yet out of PAUSE
        self._auto: dict[str, Any] = _load_auto_resume(store)  # AUTO_RESUME_META: key, count, last, owner_at
        self._auto_resumed: dict[str, tuple[str, float]] = {}  # key -> (reason, when) of an auto resume sent
        # (identity, title, extra line) for the PAUSED message of the pause just seen, None: as before
        self._pause_note: tuple[tuple, str | None, str | None] | None = None
        # A print without a usable task id (the printer screen reports "0"): its control key, kept
        # in meta so its buttons keep working after a restart. (identity, key) or None.
        self._local_key: tuple[tuple[str, str, str], str] | None = _load_local_key(store)
        self._last_task_id = 0
        self._issued_tasks: list[str] = _load_issued_tasks(store)  # kept in meta: a restart still knows them
        # Shop prices: the one client comes from _amain (prices.fetch.new_client), None: nothing is fetched.
        self.runs = RunDriver(self)  # calibration runs (filament KB stage 5B)
        self.prices = price_track.PriceTracker(
            store, settings.prices, prices_client, clock=clock,
            **({"resolver": prices_resolver} if prices_resolver is not None else {}),
        )

    # -- public ----------------------------------------------------------------

    @property
    def state(self) -> PrinterState:
        return self._state

    @property
    def link_status(self) -> LinkStatus:
        return self._link_status

    @property
    def last_feed(self) -> Slot | None:
        """The source that fed the last print, None when unknown or cleared by the owner."""
        feed = self._feed_record()
        return None if feed is None else feed[0]

    def _feed_record(self) -> tuple[Slot, int] | None:
        raw = self._store.get_meta(FEED_META_KEY)
        if not raw:
            return None
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            return None
        if not isinstance(value, dict):
            return None
        ams, slot, at = value.get("ams"), value.get("slot"), value.get("at")
        if not all(type(v) is int for v in (ams, slot, at)):
            return None
        return (ams, slot), at

    def _set_feed(self, slot: Slot) -> None:
        """Remember ``slot`` as the last feeding source; a new ``at`` only when the source changes."""
        if self.last_feed == slot:
            return
        at = int(self._clock().timestamp())
        self._store.set_meta(FEED_META_KEY, json.dumps({"ams": slot[0], "slot": slot[1], "at": at}))
        log.info("feed source is now AMS %d slot %d", *slot)

    def _ask_unload(self) -> None:
        """Queue the «Вытащил» message for the current external-feed record, once per record."""
        feed = self._feed_record()
        if feed is None or feed[0] != EXTERNAL_SLOT:
            return
        at = feed[1]
        self._enqueue("feed_unload", UNLOAD_ASK_TEXT, f"feed-unload|{at}", buttons=unload_buttons(at))

    async def _on_unload_press(self, press: Press) -> None:
        """``feed:unloaded:<at>``: the owner pulled the external strand out of the head."""
        at = _unload_press(press.button_id)
        assert at is not None
        if self._feed_record() != (EXTERNAL_SLOT, at):
            await self._notifier.edit(press.message_id, UNLOAD_STALE_TEXT)
            return
        self._store.set_meta(FEED_META_KEY, "")
        log.info("feed source cleared: the owner pulled the external filament out (via %s)", press.via)
        await self._notifier.edit(press.message_id, UNLOAD_DONE_TEXT)

    def _log_tray(self, report: dict, gcode_state: str) -> None:
        """One log line when ``tray_now`` or ``tray_tar`` changes (reports are deltas)."""
        p = report.get("print")
        ams = p.get("ams") if isinstance(p, dict) else None
        if not isinstance(ams, dict):
            return
        seen = {k: ams[k] for k in ("tray_now", "tray_tar") if k in ams}
        if not seen or all(self._tray_raw.get(k) == v for k, v in seen.items()):
            return
        self._tray_raw.update(seen)
        log.info(
            "tray_now %s tray_tar %s (%s)",
            self._tray_raw.get("tray_now"),
            self._tray_raw.get("tray_tar"),
            gcode_state,
        )

    @property
    def state_fresh(self) -> bool:
        """True once a report with ``gcode_state`` arrived since the link last (re)connected."""
        return self._state_fresh and self._link_status is LinkStatus.CONNECTED

    def _running_link(self) -> Link:
        if self._link is None:
            raise PrinterNotConnected("printer link is not running, nothing was sent")
        return self._link

    def set_tray(
        self,
        *,
        ams: int,
        slot: int,
        tray_info_idx: str,
        tray_type: str,
        color_rgba: str,
        nozzle_temp_min: int,
        nozzle_temp_max: int,
    ) -> dict:
        """The one printer write (``load_spool``): see ``PrinterLink.set_tray``. Returns the payload."""
        return self._running_link().set_tray(
            ams=ams,
            slot=slot,
            tray_info_idx=tray_info_idx,
            tray_type=tray_type,
            color_rgba=color_rgba,
            nozzle_temp_min=nozzle_temp_min,
            nozzle_temp_max=nozzle_temp_max,
        )

    def request_full_report(self) -> None:
        self._running_link().request_full_report()

    # -- AMS drying (design 2026-11-28, 17.4) --------------------------------

    def _dryer(self, ams: int) -> Any:
        return next((d for d in self._state.dryers if d.ams == ams), None)

    def _dry_ready(self, ams: int) -> Any:
        """The unit's dryer when a drying command may go out now, else DryRefused."""
        if self._settings.profile.ams_drying is None:
            raise DryRefused("unsupported", f"the {self._settings.profile.model_name} can't dry an AMS")
        if self._link_status is not LinkStatus.CONNECTED:
            raise DryRefused("offline", "the printer is not connected, nothing was sent")
        if not self.state_fresh:
            raise DryRefused("stale", "waiting for the printer's first report, nothing was sent")
        dryer = self._dryer(ams)
        if dryer is None:
            raise DryRefused("no_unit", f"no AMS unit {ams} in the printer's last report, nothing was sent")
        return dryer

    def unit_spools(self, ams: int) -> list[Spool | str]:
        """What sits in the unit's loaded slots: the active spool mapped there, else the type the
        printer reports (an RFID spool not in the inventory). A slot with neither counts as nothing."""
        out: list[Spool | str] = []
        for tray in self._state.trays:
            loaded = tray.present if tray.present is not None else bool(tray.tray_type)
            if tray.ams == ams and loaded:
                spool = self._store.slot_spool(tray.ams, tray.slot)
                if spool is not None and spool.active:
                    out.append(spool)
                elif tray.tray_type:
                    out.append(tray.tray_type)
        return out

    def dry_defaults(self, ams: int) -> tuple[Any, int, int]:
        """The AMS type and cooling (preset), temperature and hours a start without values uses:
        the loaded spools' catalogue lines, else the material presets, clamped to the profile's range."""
        return dry_settings(self.unit_spools(ams), catalogue_for(self._store), self._settings.profile.ams_drying)

    def start_drying(self, ams: int, temp: int | None = None, hours: int | None = None) -> dict[str, Any]:
        """Start drying an AMS unit: idle printer, no reason from the unit, not drying already. Sent
        once. The next reports show whether the printer took it (``drying_watch``)."""
        dryer = self._dry_ready(ams)
        rng = self._settings.profile.ams_drying
        if (temp is not None and not (type(temp) is int and rng.temp_min <= temp <= rng.temp_max)) or (
                hours is not None and not (type(hours) is int and 1 <= hours <= rng.hours_max)):
            raise DryRefused("range", f"temp must be {rng.temp_min}..{rng.temp_max} C and hours 1..{rng.hours_max}")
        if self._state.gcode_state not in self._settings.profile.idle_states:
            raise DryRefused("busy", f"the printer is {self._state.gcode_state}: no drying during a print")
        if dryer.status in ACTIVE or (dryer.minutes_left or 0) > 0:
            raise DryRefused("already", f"AMS unit {ams} is {dryer.status} already: stop it first")
        if (self._dry_watch.get(ams) or {}).get("state") == "starting" and not self._dry_late(ams):
            raise DryRefused("already", f"AMS unit {ams}: the last start is not confirmed yet, wait {DRY_WATCH_S:.0f} s")
        if dryer.reasons:
            raise DryRefused("reason", f"the printer says AMS unit {ams} can't dry now: {list(dryer.reasons)}",
                             reason_text(dryer.reasons))
        preset, default_temp, default_hours = self.dry_defaults(ams)
        temp = default_temp if temp is None else temp
        hours = default_hours if hours is None else hours
        try:
            sent = self._running_link().dry(ams=ams, filament=preset.type, temp=temp, hours=hours,
                                            cooling_temp=preset.cooling)
        except PrinterNotConnected:
            raise DryRefused("offline", "the printer link is not connected, nothing was sent") from None
        except ValueError as exc:
            raise DryRefused("range", f"refused before sending: {exc}") from None
        self._dry_ended.pop(ams, None)  # a new run
        self._dry_watch[ams] = {"state": "starting", "at": self._clock().timestamp(), "why": None,
                                "temp": temp, "hours": hours, "filament": preset.type}
        return {k: v for k, v in sent["print"].items() if k != "sequence_id"}

    def stop_drying(self, ams: int) -> None:
        dryer = self._dry_ready(ams)
        if dryer.status == "stopping":
            raise DryRefused("stopping", f"AMS unit {ams} is stopping already")
        if dryer.status not in ACTIVE and not (dryer.minutes_left or 0) > 0:
            raise DryRefused("not_drying", f"AMS unit {ams} is not drying")
        try:
            self._running_link().dry_stop(ams)
        except PrinterNotConnected:
            raise DryRefused("offline", "the printer link is not connected, nothing was sent") from None
        self._dry_stopped[ams] = self._clock().timestamp()
        self._dry_watch.pop(ams, None)

    def _dry_late(self, ams: int) -> bool:
        watch = self._dry_watch.get(ams) or {}
        return self._clock().timestamp() - watch.get("at", 0.0) > DRY_WATCH_S

    def drying_watch(self) -> dict[int, dict[str, Any]]:
        """Each unit's last start: starting, started, or ignored after DRY_WATCH_S with no sign."""
        now = self._clock().timestamp()
        for ams, watch in self._dry_watch.items():
            if watch["state"] == "starting" and now - watch["at"] > DRY_WATCH_S:
                dryer = self._dryer(ams)
                why = TEXTS["refused"]
                if dryer is not None and dryer.reasons:
                    why += " " + reason_text(dryer.reasons)
                watch.update(state="ignored", why=why)
                log.warning("AMS unit %d: no drying status %.0f s after the start", ams, DRY_WATCH_S)
        return {ams: dict(w) for ams, w in self._dry_watch.items()}

    def _track_drying(self, prev: PrinterState, new: PrinterState, at: datetime) -> None:
        """A start the reports confirm, and one Telegram text when drying ends by itself, once per run:
        a status flapping back to drying with no more minutes left than at the end is the same run.
        A run stopped early (on the printer's screen) says so and dries no spool. If it goes on and
        does end, that is told too."""
        before = {d.ams: d for d in prev.dryers}
        now = at.timestamp()
        for dryer in new.dryers:
            watch = self._dry_watch.get(dryer.ams)
            if watch and watch["state"] in ("starting", "ignored") and (dryer.status in ("checking", "drying")
                                                          or (dryer.minutes_left or 0) > 0):
                watch["state"] = "started"
            ended = self._dry_ended.get(dryer.ams)
            if ended is not None and dryer.status in ACTIVE and (dryer.minutes_left or 0) > ended + 1:
                del self._dry_ended[dryer.ams]  # the timer started again: a new run
            if dryer.status == "drying" and dryer.minutes_left is not None:
                self._dry_left[dryer.ams] = dryer.minutes_left
            old = before.get(dryer.ams)
            if old is not None and old.status in ("drying", "cooling") and dryer.status == "off":
                left = self._dry_left.get(dryer.ams, 0)
                early = left > EARLY_LEFT_MIN
                told = self._dry_ended.get(dryer.ams)
                if told is not None and (early or told <= EARLY_LEFT_MIN):
                    continue
                if now - self._dry_stopped.get(dryer.ams, float("-inf")) > OWN_STOP_S:
                    self._dry_ended[dryer.ams] = left
                    if early:
                        self._enqueue("drying", f"🌬 Сушка AMS {dryer.ams + 1} остановлена раньше времени, оставалось "
                                      f"{_duration(left)}. Катушки сухими не отмечены.",
                                      f"dry-early|{dryer.ams}|{int(now // 60)}")
                        continue
                    self._enqueue("drying", f"🌬 Сушка AMS {dryer.ams + 1} закончилась.",
                                  f"dry-done|{dryer.ams}|{int(now // 60)}")
                    try:
                        self._mark_unit_dried(dryer.ams, at)
                    except Exception:
                        log.exception("marking the spools of AMS %d as dried failed", dryer.ams + 1)

    def _mark_unit_dried(self, ams: int, at: datetime) -> None:
        """A run that ended by itself: every active spool mapped to the unit's slots was dried today."""
        ids = [s.id for s in self.unit_spools(ams) if isinstance(s, Spool)]
        if ids:
            self._store.mark_dried(ids, at.astimezone(self._tz).date())

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._inbox = asyncio.Queue()
        self._outbox_wake = asyncio.Event()
        self._outbox_wake.set()  # messages left from the last run go out first
        self._stop_requested = asyncio.Event()
        try:
            await self._recover_evaluations()
        except Exception:
            log.exception("checking for interrupted evaluations failed")
        try:
            self._fail_interrupted_jobs()
        except Exception:
            log.exception("checking for interrupted slices failed")
        try:
            self._fail_interrupted_runs()
        except Exception:
            log.exception("checking for interrupted calibration runs failed")
        try:
            self._sweep_attachments()
        except Exception:
            log.exception("removing unused message attachments failed")
        try:
            self._close_interrupted_starts()
        except Exception:
            log.exception("checking for interrupted print starts failed")
        link = self._link_factory(self._on_report_threadsafe, self._on_status_threadsafe)
        tasks = [
            asyncio.create_task(self._consume_inbox(), name="bambu-inbox"),
            asyncio.create_task(self._send_outbox(), name="bambu-outbox"),
            asyncio.create_task(self._consume_presses(), name="bambu-presses"),
            asyncio.create_task(self._tariff_loop(), name="bambu-tariff"),
            asyncio.create_task(self._drying_reminder_loop(), name="bambu-dry-remind"),
            asyncio.create_task(self._low_stock_loop(), name="bambu-low-stock"),
            asyncio.create_task(self._bed_loop(), name="bambu-bed"),
            asyncio.create_task(self._models_loop(), name="bambu-models"),
        ]
        if self.prices.available:
            tasks.append(asyncio.create_task(self._prices_loop(), name="bambu-prices"))
        link.start()
        self._link = link
        try:
            await self._stop_requested.wait()
        finally:
            self._link = None
            await asyncio.to_thread(link.stop)  # joins paho's network thread
            tasks += self._slice_tasks  # a cancelled slice marks its job failed
            tasks += self._press_tasks
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self.prices.aclose()
            self._loop = None
            self._outbox_wake = None

    async def stop(self) -> None:
        if self._stop_requested is not None:
            self._stop_requested.set()

    async def settle(self) -> None:
        """Wait until every report and status handed in so far has been handled."""
        if self._inbox is None:
            return
        await asyncio.sleep(0)
        await self._inbox.join()

    async def check_tariff(self) -> bool:
        """Queue the quarterly tariff reminder when due. Returns True when it was queued.

        Runs for the country UA only (`set_country`).
        """
        if not tariff_reminder_enabled(self._store.country()):
            return False
        today = self._clock().astimezone(self._tz).date()
        raw = self._store.get_meta(TARIFF_META_KEY)
        last = date.fromisoformat(raw) if raw else None
        if not tariff_check_due(last, today):
            return False
        text = tariff_reminder(self._store.tariff_on(today), self._store.currency()[1])
        with self._store.transaction():
            self._enqueue("tariff", text, f"tariff-reminder|{today.isoformat()}")
            self._store.set_meta(TARIFF_META_KEY, today.isoformat())
        return True

    def check_drying_reminder(self, now: datetime) -> bool:
        """Queue the daily drying reminder when due. Returns True when it was queued.

        At or after ``dry_remind_hour`` (owner's time), once a day: hygroscopic spools in AMS slots
        (line level high or medium) whose last drying is older than the limit or unknown. The sent
        date is kept in meta because the outbox forgets a message once it is delivered.
        """
        local = now.astimezone(self._tz)
        if local.hour < self._settings.dry_remind_hour:
            return False
        today = local.date()
        if self._store.get_meta(DRY_REMIND_META_KEY) == today.isoformat():
            return False
        units = self._dry_due(today)
        if not units:
            return False
        with self._store.transaction():
            self._enqueue("drying", drying_reminder(units), f"dry-remind|{today.isoformat()}")
            self._store.set_meta(DRY_REMIND_META_KEY, today.isoformat())
        return True

    def _dry_due(self, today: date) -> dict[int, list[tuple[Spool, int | None]]]:
        """Per AMS unit: the loaded spools that are hygroscopic enough and not dried recently."""
        catalogue = catalogue_for(self._store)
        out: dict[int, list[tuple[Spool, int | None]]] = {}
        drying = {d.ams for d in self._state.dryers if d.status in ACTIVE}
        for ams in sorted({tray.ams for tray in self._state.trays}):
            if not 0 <= ams < self._settings.profile.ams_units or ams in drying:
                continue  # the external spool, an AMS HT, or a unit that is drying right now
            for spool in self.unit_spools(ams):
                if isinstance(spool, str):
                    continue
                line = catalogue.lines.get(spool.line_id) if spool.line_id else None
                due, days = dry_due_days(spool, line, self._settings, today)
                if due:
                    out.setdefault(ams, []).append((spool, days))
        return out

    def check_low_stock(self) -> list[int]:
        """Queue one notice per active spool that fell to its threshold. Returns their ids.

        The threshold is the spool's own ``low_stock_g`` (0 turns it off) or the config's. A spool
        notifies once: ``low_notified_at`` is set with the message and cleared when the remaining
        grams are above the threshold again, so a later fall notifies anew. The very first check
        only stamps the spools that are low already, without a message (nothing crossed then).

        Safe to call after a write has committed: a failure is logged and gives [].
        """
        try:
            return self._check_low_stock()
        except Exception:
            log.exception("low-stock check failed")
            return []

    def _check_low_stock(self) -> list[int]:
        notified: list[int] = []
        code, symbol = self._store.currency()
        stamp = self._clock().isoformat()
        with self._store.transaction():
            baseline = self._store.get_meta(LOW_STOCK_BASELINE_META_KEY) is None
            for spool in self._store.spools(active_only=True):
                limit = spool.low_stock_g if spool.low_stock_g is not None else self._settings.low_stock_g
                low = limit > 0 and spool.remaining_g is not None and spool.remaining_g <= limit
                if low and not spool.low_notified_at:
                    if not baseline:
                        self._enqueue("low-stock", low_stock_notice(spool, symbol, code), f"low|{spool.id}|{stamp}")
                        notified.append(spool.id)
                    self._store.update_spool(spool.id, low_notified_at=stamp)
                elif not low and spool.low_notified_at:
                    self._store.update_spool(spool.id, low_notified_at=None)
            if baseline:
                self._store.set_meta(LOW_STOCK_BASELINE_META_KEY, stamp)
        return notified

    async def _low_stock_loop(self) -> None:
        while True:
            self.check_low_stock()
            await asyncio.sleep(LOW_STOCK_CHECK_INTERVAL_S)

    async def send_next(self) -> float | None:
        """Try the oldest outbox message once.

        Returns None when the outbox is empty, 0 when the head was sent or dropped (go on),
        or the seconds until the head is due again.
        """
        row = self._store.outbox_head()
        if row is None:
            self._head_image = None
            return None
        now = self._clock().timestamp()
        if row.next_attempt_at > now:
            return row.next_attempt_at - now
        files = None
        if row.snapshot:
            image = await self._snapshot_for(row.id)
            files = [(SNAPSHOT_NAME, image)] if image else None
        if row.kind in ATTACHMENT_KINDS:
            files = [*(files or []), *self._attachments(row.dedupe)] or None
        text, buttons, expires_in = row.text, _rows_buttons(row.buttons), None
        if row.expires_at is not None:
            # The add-in takes the buttons off when the confirmation expires.
            expires_in = math.ceil(row.expires_at - now)
            if expires_in < MIN_BUTTONS_LIFE_S:
                expired = _EXPIRED_ON_SEND.get(row.kind, _SPENT_TEXTS["expired"])
                text, buttons, expires_in = f"{text}\n\n{expired}", None, None
        try:
            message_id = await self._notifier.send(
                text,
                buttons=buttons,
                files=files,
                dedupe=row.dedupe,
                expires_in=expires_in,
                once=not row.keep_buttons,
            )
        except SendError as exc:
            return self._delivery_failed(row, exc)
        except Exception as exc:  # a bug in the client must not stop the outbox
            log.exception("sending a %s message failed", row.kind)
            return self._delivery_failed(row, SendError(None, type(exc).__name__))
        if row.ref is not None and message_id is not None:
            try:
                self._store.record_sent(row.ref, message_id, text, now)
            except Exception:  # the message went out: only the Mini App's view of it is lost
                log.exception("recording a sent %s message failed", row.kind)
        self._drop(row)
        self._quiet.reset("outbox")
        return 0

    # -- paho thread -> loop ---------------------------------------------------

    def _post(self, kind: str, value: Any) -> None:
        loop, inbox = self._loop, self._inbox
        if loop is None or inbox is None:
            return
        with contextlib.suppress(RuntimeError):  # loop already closed at shutdown
            loop.call_soon_threadsafe(inbox.put_nowait, (kind, value))

    def _on_report_threadsafe(self, report: dict) -> None:
        self._post("report", report)

    def _on_status_threadsafe(self, status: LinkStatus) -> None:
        self._post("status", status)

    # -- loop tasks ------------------------------------------------------------

    async def _consume_inbox(self) -> None:
        """Reports and link statuses. Never awaits HTTP or the camera: the outbox does."""
        assert self._inbox is not None
        while True:
            kind, value = await self._inbox.get()
            try:
                if kind == "report":
                    self._handle_report(value)
                else:
                    self._handle_status(value)
            except Exception:
                log.exception("handling a printer %s failed", kind)
            finally:
                self._inbox.task_done()

    async def _send_outbox(self) -> None:
        wake = self._outbox_wake
        assert wake is not None
        while True:
            try:
                delay = await self.send_next()
            except Exception:
                log.exception("outbox delivery failed")
                delay = OUTBOX_BACKOFF_START_S
            if delay == 0:
                continue
            if delay is None:
                await wake.wait()
                wake.clear()
            else:
                await self._sleep(delay)

    async def _consume_presses(self) -> None:
        """Supervises the press long-poll: a crash is logged and the poll restarted."""
        while True:
            try:
                async for press in self._notifier.presses():
                    await self._handle_press(press)
            except Exception:
                log.exception("button press consumer failed, restarting in %.0f s", PRESS_RESTART_S)
            else:
                return  # a notifier without presses (log only)
            await self._sleep(PRESS_RESTART_S)

    async def sync_models(self) -> bool:
        """The PC's models into the 3D catalog while slice-agent answers; never wakes the PC."""
        if self._slicer is None:
            return False
        try:
            return await models_module.sync_pc(self.catalog, self._slicer)
        except Exception:
            log.exception("syncing the PC's models failed")
            return False

    async def _models_loop(self) -> None:
        while True:
            self._models_wake.clear()
            await self.sync_models()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._models_wake.wait(), models_module.SYNC_EVERY_S)

    def hms_text(self, code: str) -> str | None:
        """The HMS table's (English) text for a code like 0300_0100_0001_0007, None when it has none."""
        return self._hms_texts.text(code)

    # -- models to jobs (design 2026-11-28, 14.4 and 14.5) ------------------------

    def model_tasks(self) -> dict[str, dict[str, Any]]:
        """Builds and job creations by model id, running or finished in the last 10 minutes.
        Kept in memory only: a restart forgets them (their job, if made, stays)."""
        now = self._clock().timestamp()
        for key in [k for k, t in self._model_tasks.items()
                    if t["state"] != "running" and now - t["ended_at"] > MODEL_TASK_KEEP_S]:
            del self._model_tasks[key]
        shown = {}
        for key, task in self._model_tasks.items():
            end = task["ended_at"] if task["state"] != "running" else now
            shown[key] = {k: v for k, v in task.items() if k != "ended_at"} | {
                "elapsed_s": round(max(0.0, end - task["started_at"]), 1)}
        return shown

    def _model_entry(self, model_id: str) -> dict[str, Any]:
        entry = self.catalog.resolve(model_id)
        if entry is None:
            raise KeyError(f"no model {model_id}")
        return entry

    def _begin_task(self, model_id: str, kind: str, work: Coroutine[Any, Any, None]) -> None:
        self._model_tasks[model_id] = {"kind": kind, "state": "running", "started_at": self._clock().timestamp(),
                                       "ended_at": None}
        task = asyncio.create_task(work, name=f"bambu-{kind}-{model_id}")
        self._slice_tasks.add(task)
        task.add_done_callback(self._slice_tasks.discard)

    def _end_task(self, model_id: str, state: str, **fields: Any) -> None:
        task = self._model_tasks.get(model_id)
        if task is not None:
            task.update(state=state, ended_at=self._clock().timestamp(), **fields)

    def start_build(self, model_id: str) -> None:
        """Build a PC model that has no print manifest, on the PC (14.4). Runs in the background, its
        progress in ``model_tasks``. ``KeyError`` (unknown model), ``ValueError`` (a server model, a
        printable one, no slicer), ``JobBusy`` (a build runs)."""
        entry = self._model_entry(model_id)
        if entry["source"] != "pc":
            raise ValueError("собрать во вкладке можно только модель с ПК, серверную собирает ассистент")
        if entry["printable"]:
            raise ValueError("модель уже готова к печати")
        if any(t["kind"] == "build" and t["state"] == "running" for t in self._model_tasks.values()):
            raise JobBusy("на ПК уже идёт сборка")
        slicer = self._slicer
        if slicer is None:
            raise ValueError("слайсер на ПК не настроен")
        self._begin_task(model_id, "build", self._build(model_id, model_id[2:], slicer))

    async def _wait_build(self, slicer: Any, build_id: str) -> dict | None:
        """Poll a PC build until it ends: its last status (state ``running`` when it did not end in
        BUILD_WAIT_S), None when the agent no longer knows it. ``FetchError`` after BUILD_MISSES
        failed reads in a row."""
        status, misses = None, 0
        for _ in range(int(BUILD_WAIT_S / BUILD_POLL_S)):
            await self._sleep(BUILD_POLL_S)
            try:
                status = await slicer.build_status(build_id)
            except FetchError:
                misses += 1  # a blip: the build goes on on the PC
                if misses >= BUILD_MISSES:
                    raise
                continue
            misses = 0
            if status is None or status["state"] != "running":
                return status
        return status if status is not None else {"state": "running"}

    async def _build(self, model_id: str, key: str, slicer: Any) -> None:
        try:
            await self._wake_pc(slicer)
            build_id = await slicer.start_build(key)
            status = await self._wait_build(slicer, build_id)
            if status is None:
                self._end_task(model_id, "failed", error="сборка пропала на ПК (slice-agent перезапускался?)")
                return
            if status["state"] == "running":
                self._end_task(model_id, "failed", error="сборка не закончилась за 11 минут")
            elif status["state"] == "done":
                await self.sync_models()  # printable in the catalog before the tab hears "done"
                self._end_task(model_id, "done")
                log.info("PC model %s built for print", key)
            else:
                detail = str(status.get("detail") or "")
                error = BUILD_ERRORS.get(detail, "сборка не прошла проверки модели")
                self._end_task(model_id, "failed", error=error, log_tail=str(status.get("log_tail") or "")[-4000:])
        except PrintRefused as exc:
            self._end_task(model_id, "failed", error=". ".join(line.rstrip(".") for line in exc.lines))
        except FetchError as exc:
            self._end_task(model_id, "failed", error=exc.text)
        except asyncio.CancelledError:
            self._end_task(model_id, "failed", error="прервано остановкой сервиса")
            raise
        except Exception:
            log.exception("building PC model %s failed", key)
            self._end_task(model_id, "failed", error="внутренняя ошибка сервиса")

    async def start_model_job(self, model_id: str) -> int | None:
        """A job from a printable model (14.5): an unfinished job with the same 3MF at once, a server
        model's new job at once, a PC model's in the background (None: see ``model_tasks``).
        ``KeyError`` (unknown model), ``ValueError`` (not printable), ``JobError`` (intake refused).

        A server model's intake runs in a worker thread (the role facts pass is slow), one press at a
        time, so a second press finds the first one's job."""
        async with self._model_job_lock:
            return await self._start_model_job(model_id)

    async def _start_model_job(self, model_id: str) -> int | None:
        entry = self._model_entry(model_id)
        if not entry["printable"]:
            raise ValueError("модель ещё не готова к печати: сначала собери её для печати")
        existing = self._unfinished_job(entry.get("file_sha256"))
        if existing is not None:
            return existing
        if entry["source"] == "server":
            root = self._settings.models_root or self._settings.jobs_root_allowed
            if root is None or entry["manifest"] is None:
                raise ValueError("модель ещё не готова к печати: сначала собери её для печати")
            job = await asyncio.to_thread(
                jobs_module.create_job_from_path, self._store, self._settings, entry["manifest"], root
            )
            return job.id
        task = self._model_tasks.get(model_id)
        if task is not None and task["kind"] == "job" and task["state"] == "running":
            return None
        slicer = self._slicer
        if slicer is None:
            raise ValueError("слайсер на ПК не настроен")
        self._begin_task(model_id, "job", self._pc_job(model_id, model_id[2:], slicer))
        return None

    def _unfinished_job(self, file_sha256: str | None) -> int | None:
        if not file_sha256:
            return None
        for job in self._store.jobs(200):
            if (job.file_sha256 == file_sha256 and job.status in ("new", "slicing", "sliced")
                    and not self._store.job_printed(job.id)):
                return job.id
        return None

    @staticmethod
    async def _pc_roles(key: str, manifest: bytes, slicer: Any) -> bytes | None:
        """The role map sidecar of a PC model whose manifest names one. Never fails the job: an agent
        without it, or one that cannot be asked, gives a plain job (intake notes the missing role map)."""
        try:
            named = json.loads(manifest).get("roles")
        except (ValueError, AttributeError, RecursionError):
            return None
        if not named:
            return None
        try:
            return await slicer.fetch_model_roles(key)
        except FetchError as exc:
            log.info("role map of PC model %s not fetched: %s", key, exc)
            return None

    async def _pc_job(self, model_id: str, key: str, slicer: Any) -> None:
        incoming = jobs_module.incoming_dir(self._settings)
        path = incoming / f".pc-{_secrets.token_hex(8)}.3mf"
        try:
            await self._wake_pc(slicer)
            manifest = await slicer.fetch_model_manifest(key)
            await slicer.fetch_model_3mf(key, path)  # streamed to disk
            roles = await self._pc_roles(key, manifest, slicer)
            job = await asyncio.to_thread(
                jobs_module.create_job_from_files, self._store, self._settings, manifest, path, roles
            )
            preview = self.catalog.file(model_id, "preview.bin")
            if preview is not None:
                with contextlib.suppress(OSError):
                    shutil.copyfile(preview, jobs_module.job_dir(self._settings, job.id) / models_module.JOB_PREVIEW)
            self._end_task(model_id, "done", job_id=job.id)
            log.info("job %d created from PC model %s", job.id, key)
        except PrintRefused as exc:
            self._end_task(model_id, "failed", error=". ".join(line.rstrip(".") for line in exc.lines))
        except FetchError as exc:
            self._end_task(model_id, "failed", error=exc.text)
        except jobs_module.JobError as exc:
            self._end_task(model_id, "failed", error=f"задание не создано: {exc}")
        except asyncio.CancelledError:
            self._end_task(model_id, "failed", error="прервано остановкой сервиса")
            raise
        except Exception:
            log.exception("creating a job from PC model %s failed", key)
            self._end_task(model_id, "failed", error="внутренняя ошибка сервиса")
        finally:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)

    async def _tariff_loop(self) -> None:
        while True:
            try:
                await self.check_tariff()
            except Exception:
                log.exception("tariff reminder check failed")
            await asyncio.sleep(TARIFF_CHECK_INTERVAL_S)

    # -- shop prices -------------------------------------------------------------

    def prices_due(self, now: datetime) -> bool:
        """The daily price run is due: at or after ``[prices] hour`` (owner's time), not yet run today.
        A service that was down at that hour runs it when it is back the same day."""
        local = now.astimezone(self._tz)
        return (local.hour >= self._settings.prices.hour
                and self._store.get_meta(PRICES_META_KEY) != local.date().isoformat())

    def prices_wait_s(self, now: datetime) -> float:
        """Seconds until the next daily run's hour, at most PRICES_TICK_S, at least 1."""
        local = now.astimezone(self._tz)
        at = local.replace(hour=self._settings.prices.hour, minute=0, second=0, microsecond=0)
        if at <= local:
            at = (local + timedelta(days=1)).replace(hour=self._settings.prices.hour, minute=0, second=0,
                                                     microsecond=0)
        return min(max((at - local).total_seconds(), 1.0), PRICES_TICK_S)

    async def run_prices(self) -> list[price_track.Drop]:
        """The daily run: check the due links, then queue a note per drop when ``drop_alert_pct`` is
        above 0. The day is marked first: a run that fails is not repeated in a loop."""
        today = self._clock().astimezone(self._tz).date().isoformat()
        self._store.set_meta(PRICES_META_KEY, today)
        checks = await self.prices.run_once()
        found = price_track.drops(self._store, checks, self._settings.prices)
        if not found:
            return []
        code, symbol = self._store.currency()
        label = currency_label(price_track.UAH, symbol, code)
        for drop in found:
            text = price_drop_notice(
                drop.line_title, drop.colour, drop.link.host, price_track.major(drop.check.price_minor) or 0.0,
                price_track.major(drop.per_kg), price_track.major(drop.was), drop.link.url, symbol=label,
                paid_per_kg=price_track.major(drop.paid_per_kg),
            )
            with self._store.transaction():
                self._enqueue("price-drop", text, drop.dedupe)
                price_track.mark_noted(self._store, drop)
        return found

    async def _prices_loop(self) -> None:
        while True:
            try:
                if self.prices_due(self._clock()):
                    await self.run_prices()
            except Exception:
                log.exception("daily price check failed")
            try:
                wait = self.prices_wait_s(self._clock())
            except Exception:
                log.exception("daily price check: next run time failed")
                wait = PRICES_TICK_S
            await self._sleep(wait)

    async def check_prices_now(self, link_id: int | None = None) -> list[Any]:
        """The owner's «Проверить сейчас»: one link, or every fetched link the limit allows. At most
        once per link per 10 minutes: ``PriceRefused`` (Russian text) for one link that can't run now."""
        return await self.prices.check_now(link_id)

    async def _drying_reminder_loop(self) -> None:
        while True:
            try:
                self.check_drying_reminder(self._clock())
            except Exception:
                log.exception("drying reminder check failed")
            await asyncio.sleep(DRY_REMIND_CHECK_INTERVAL_S)

    # -- outbox ----------------------------------------------------------------

    def _enqueue(
        self,
        kind: str,
        text: str,
        dedupe: str,
        *,
        buttons: list[list[Button]] | None = None,
        snapshot: bool = False,
        expires_at: float | None = None,
        ref: str | None = None,
        keep_buttons: bool = False,
    ) -> bool:
        """Queue a message. ``expires_at`` (epoch seconds): when its buttons stop working.

        ``ref`` names what the message is for, so its Telegram id can be found once sent.
        False when a message with the same dedupe key is already waiting.
        """
        queued = self._store.outbox_add(
            kind,
            text,
            notify_dedupe(dedupe),
            buttons=_rows_json(buttons),
            snapshot=snapshot,
            now=self._clock().timestamp(),
            expires_at=expires_at,
            ref=ref,
            keep_buttons=keep_buttons,
        )
        if self._outbox_wake is not None:
            self._outbox_wake.set()
        return queued

    async def _snapshot_for(self, row_id: int) -> bytes | None:
        """The head message's picture: taken at its first attempt, reused for retries."""
        if self._head_image is None or self._head_image[0] != row_id:
            self._head_image = (row_id, await self._snapshot())
        return self._head_image[1]

    async def _snapshot(self) -> bytes | None:
        try:
            return await self._camera()
        except Exception:
            log.exception("camera snapshot failed, sending without a picture")
            return None

    def _drop(self, row: OutboxRow) -> None:
        self._store.outbox_delete(row.id)
        self._head_image = None
        if row.kind in ATTACHMENT_KINDS:
            shutil.rmtree(self._attachments_dir(row.dedupe), ignore_errors=True)

    def _attachments_dir(self, dedupe: str) -> Path:
        name = hashlib.sha256(dedupe.encode("utf-8")).hexdigest()
        return Path(self._settings.data_dir) / ATTACHMENTS_DIR / name

    def _sweep_attachments(self) -> None:
        """Remove attachment folders no outbox message refers to (a crash before the commit)."""
        root = Path(self._settings.data_dir) / ATTACHMENTS_DIR
        if not root.is_dir():
            return
        used = {self._attachments_dir(d).name for d in self._store.outbox_dedupes()}
        for entry in root.iterdir():
            if entry.name in used and entry.is_dir() and not entry.is_symlink():
                continue
            log.info("removing an unused message attachment %s", entry.name)
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    entry.unlink()

    def _close_interrupted_starts(self) -> None:
        """Start presses a restart cut off: claimed, never decided. Never sent again.

        The confirmation became ``unconfirmed`` and the owner is asked to look at the printer:
        the ``project_file`` may or may not have left before the restart.
        """
        for confirmation in self._store.undecided_confirmations("start"):
            job = self._store.job(confirmation.job_id) if confirmation.job_id is not None else None
            name = job_name(job.name if job is not None else None)
            with self._store.transaction():
                self._store.set_confirmation_outcome(confirmation.id, "unconfirmed")
                self._enqueue(
                    "print_interrupted",
                    INTERRUPTED_TEXT.format(name=name),
                    f"start|{_id_tag(confirmation.id)}|interrupted",
                )
            log.warning("a print start was interrupted by a restart, the owner is asked to check the printer")

    def _attachments(self, dedupe: str) -> list[tuple[str, bytes]]:
        """Files stored for an outbox message (a plate picture), kept until it is dropped."""
        folder = self._attachments_dir(dedupe)
        try:
            if not folder.is_dir():
                return []
            return [(p.name, p.read_bytes()) for p in sorted(folder.iterdir()) if p.is_file()]
        except OSError:
            log.exception("reading a message attachment failed, sending without it")
            return []

    def _delivery_failed(self, row: OutboxRow, exc: SendError) -> float:
        now = self._clock().timestamp()
        if not exc.retryable:
            log.warning("%s message dropped: the add-in refused it (%s)", row.kind, exc)
            self._drop(row)
            return 0
        attempts = row.attempts + 1
        if now - row.created_at >= OUTBOX_GIVE_UP_S:
            log.warning(
                "%s message given up after %d attempts in %.0f h (%s)",
                row.kind,
                attempts,
                (now - row.created_at) / 3600,
                exc,
            )
            self._drop(row)
            return 0
        delay = min(OUTBOX_BACKOFF_START_S * 2 ** (attempts - 1), OUTBOX_BACKOFF_MAX_S)
        if exc.retry_after is not None:
            delay = max(delay, min(exc.retry_after, OUTBOX_BACKOFF_MAX_S))
        self._store.outbox_defer(row.id, attempts, now + delay)
        self._quiet.warning(
            "outbox",
            "%s message not delivered (%s), attempt %d, next in %.0f s",
            row.kind,
            exc,
            attempts,
            delay,
        )
        return delay

    # -- handlers --------------------------------------------------------------

    def _handle_status(self, status: LinkStatus) -> None:
        self._link_status = status
        self._state_fresh = False  # CONNECTED included: wait for the printer's next report
        if status is not LinkStatus.CONNECTED:
            # The printer may change unseen while the link is down. The event detector
            # compares an UNKNOWN state with the last known one, so this announces nothing.
            # Pre-flight trusts the USB stick only from a report since the next CONNECTED, so
            # it is forgotten too. The task id stays: the detector compares job identities,
            # and a first report without it would announce the running job again.
            forget = {"gcode_state": "UNKNOWN", "raw_unknown_state": None, "sdcard": None}
            if any(getattr(self._state, key) != value for key, value in forget.items()):
                self._state = replace(self._state, **forget)
            # A print may have ended unseen: the first report after the drop is checked against
            # the journal as after a restart, and ends found then are not announced live.
            self._first_report = True
            self._detector.link_lost()
        if status is LinkStatus.AUTH_FAILED and not self._auth_alerted:
            self._auth_alerted = True
            at = self._clock().astimezone(UTC)
            self._enqueue("auth", AUTH_FAILED_TEXT, f"auth-failed|{at:%Y%m%dT%H%M%S}")

    async def _handle_press(self, press: Press) -> None:
        try:
            if press.button_id.startswith("start:"):
                await self._on_start_press(press)
                return
            if press.button_id.startswith("stop:"):
                await self._on_stop_press(press)
                return
            if press.button_id == BED_OFF_BUTTON:
                await self._on_bed_press(press)
                return
            if _unload_press(press.button_id) is not None:
                await self._on_unload_press(press)
                return
            if _control_press(press.button_id) is not None:
                await self._on_control_press(press)
                return
            if _snap_press(press.button_id) is not None:
                await self._on_snap_press(press)
                return
            if _print_press(press.button_id) is not None:
                await self._on_print_press(press)
                return
            if _slot_press(press.button_id) is not None:
                await self._on_slot_press(press)
                return
            if _goal_press(press.button_id) is not None:
                await self._on_goal_press(press)
                return
            if _fpick_press(press.button_id) is not None:
                await self._on_fpick_press(press)
                return
            if _fslot_press(press.button_id) is not None:
                await self._on_fslot_press(press)
                return
            if _eval_press(press.button_id) is not None:
                await self._on_eval_press(press)
                return
            if _variant_press(press.button_id) is not None:
                await self._on_variant_press(press)
                return
            if _reset_press(press.button_id) is not None:
                await self._on_reset_press(press)
                return
            if press.button_id.startswith("job:"):
                text = self._on_job_press(press)
            elif press.button_id.startswith("end:"):
                text = self._on_unseen_end_press(press)
                self.check_low_stock()  # «Допечаталась» books grams
            else:
                text = self._journal.on_press(press)
                self.check_low_stock()  # a spool answer books grams
            if text is not None:
                await self._notifier.edit(press.message_id, text)
        except Exception:
            log.exception("handling a button press failed")

    def _handle_report(self, report: dict) -> None:
        prev = self._state
        new = apply(prev, report)
        self._log_tray(report, new.gcode_state)  # before the no-change return: an ams delta may change nothing else
        if new is prev:  # gcode_line and other non-state messages (the version reply passes once the firmware changes)
            return
        at = self._clock()
        new = self._stamp_start(prev, new, at)
        self._state = new
        body = report.get("print")
        state_report = isinstance(body, dict) and "gcode_state" in body
        if state_report:
            self._state_fresh = True
        if new.gcode_state != "UNKNOWN":
            identity = event_identity(new)
            if self._job_seen is None or self._job_seen[0] != identity:
                self._job_seen = (identity, at)
        # Into PAUSE as the service sees it: also the first report after a start or a link drop.
        pause_in = state_report and new.gcode_state == "PAUSE" and prev.gcode_state != "PAUSE"
        if state_report:
            self._forget_owner_pause(prev, new, at)
        if pause_in:
            try:
                self._on_pause(new, at)
            except Exception:
                log.exception("handling a pause failed")
        # Seen keys, journal rows and outbox messages of one report commit together.
        with self._store.transaction():
            self._track_presence(prev, new, at)
            self._track_drying(prev, new, at)
            events = self._detector.feed(prev, new, at)
            if any(e.kind is EventKind.STARTED for e in events):
                self._slot = None
            if new.gcode_state in ACTIVE_STATES:
                slot = _tray_slot(report)
                if slot is not None:
                    self._slot = slot
                    if slot == EXTERNAL_SLOT:  # from now on an external strand is in the head
                        self._set_feed(slot)
            # An AMS source replaces the external one only on a finished print: a print stopped
            # at once (the external strand fed it, 2026-11-29) proves nothing was swapped.
            if self._slot is not None and self._slot != EXTERNAL_SLOT and any(
                e.kind is EventKind.FINISHED and not e.lost for e in events
            ):
                self._set_feed(self._slot)
            ended = {e.identity for e in events if e.kind in TERMINAL_KINDS}
            if pause_in and prev.gcode_state == "UNKNOWN" and self._settings.auto_resume:
                events.extend(self._pause_seen_late(new, at, events))
            for event in [*self._unseen_ends(new, at, ended), *events]:
                try:
                    with self._store.transaction():
                        self._process(event)
                except Exception:
                    log.exception("handling a %s event failed", event.kind)
            try:
                if state_report:
                    self._journal.note_state(new, self._slot, at)
            except Exception:
                log.exception("keeping the print's pauses and spools failed")
            try:
                self._note_progress(new, at)
            except Exception:
                log.exception("keeping the print's progress failed")
        if state_report:
            if not self._control_restored and new.gcode_state != "UNKNOWN":
                self._control_restored = True
                self._restore_control(new)
            self._sync_control(new)
        # After the events: a STARTED message for our task is queued before the press goes on.
        if state_report:
            for waiter in self._report_waiters:
                waiter.set()
        watch = self._watch
        if watch is not None and new.task_id == watch.task_id and new.gcode_state in START_REPORTED:
            watch.event.set()

    def _stamp_start(self, prev: PrinterState, new: PrinterState, at: datetime) -> PrinterState:
        """``new`` with the print's start time, the third part of its identity (dedupe keys, journal
        row, control key, stop confirmation), when the printer reports none.

        A new print (what the event detector will announce as started) gets the time the service
        first sees it, so a reprint of the same file from the screen (task id "0") is another print.
        A print the service already knows keeps its time: the reports carry it on (``apply`` keeps a
        field a report lacks, a link drop keeps it too), and after a restart it comes back from the
        open journal row with the same name and task id. A row from before this stamp has an empty
        start, so its print keeps the identity (and the dedupe keys) it had. A printer's own value
        is never replaced. A print this service started takes its time from its task id instead
        (``task:``), which every report echoes: no lookup needed after a restart or a drop.
        """
        own = new.gcode_start_time or ""
        if own and not own.startswith((SERVICE_START_PREFIX, TASK_START_PREFIX)):
            return new
        if not (new.subtask_name or new.task_id) or new.gcode_state == "UNKNOWN":
            return new
        stamp = _task_start(new.task_id) if new.task_id in self._issued_tasks else None
        if stamp is not None:  # a print this service started: its start from the report alone
            return new if stamp == own else replace(new, gcode_start_time=stamp)
        if self._detector.starts(prev, new):
            stamp = self._open_start(new, at)
            if stamp is None:
                stamp = SERVICE_START_PREFIX + at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif (not own and (
            prev.gcode_state == "UNKNOWN"
            or (prev.subtask_name, prev.task_id) != (new.subtask_name, new.task_id)
        )) or (self._first_report and own.startswith(SERVICE_START_PREFIX)):  # after a link drop
            row = self._open_row(new)  # first seen after a restart: the print's open row
            if row is None:
                return new
            stamp = self._open_start(new, at)
            if stamp is None:  # a reprint of the row's file: its own start, the row closes as unseen
                stamp = SERVICE_START_PREFIX + at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            return new
        return new if stamp == own else replace(new, gcode_start_time=stamp or None)

    def _open_start(self, state: PrinterState, at: datetime) -> str | None:
        """The start of the open journal row with the state's name and task id ("" for a row
        without one), None without such a row or when the state is a reprint of its file
        (``_reprinted``): that print gets its own start, and the row closes as unseen."""
        row = self._open_row(state)
        if row is None:
            return None
        if self._reprinted(row.id, state, at):
            log.info("print %d: %s is printed again, another print", row.id, state.subtask_name or "")
            return None
        return row.identity[2] or ""

    def _open_row(self, state: PrinterState):
        """The newest open journal row with the state's name and task id, None without one."""
        want = (state.subtask_name or "", state.task_id or "")
        rows = [r for r in self._store.open_prints() if (r.identity[0] or "", r.identity[1] or "") == want]
        return rows[-1] if rows else None

    def _reprinted(self, row_id: int, state: PrinterState, at: datetime) -> bool:
        """Whether ``state``, first seen after a restart or a link drop, is another print of the open
        row's file: its percent or layer is below the row's last seen ones, or (running) its start,
        worked out from its percent and remaining minutes, is past the row's expected end plus
        ``REPRINT_MARGIN_MIN``. False without the row's progress (a row from before this check)."""
        seen = self._progress(row_id)
        if seen is None:
            return False
        for now, before in ((state.percent, seen.get("percent")), (state.layer, seen.get("layer"))):
            if now is not None and isinstance(before, int | float) and now < before - 1:
                return True
        percent, remaining = state.percent, state.remaining_min
        last_left, last_at = seen.get("remaining"), seen.get("at")
        if (
            state.gcode_state != "RUNNING"
            or percent is None or remaining is None or not 0 <= percent < 100
            or not isinstance(last_left, int | float) or not isinstance(last_at, int | float)
        ):
            return False
        started = at.timestamp() - 60.0 * remaining * percent / (100 - percent)
        expected_end = last_at + 60.0 * last_left
        return started > expected_end + 60.0 * REPRINT_MARGIN_MIN

    def _progress(self, row_id: int) -> dict | None:
        raw = self._store.get_meta(PROGRESS_META)
        try:
            seen = json.loads(raw) if raw else None
        except ValueError:
            return None
        return seen if isinstance(seen, dict) and seen.get("row") == row_id else None

    def _note_progress(self, state: PrinterState, at: datetime) -> None:
        """Keep the open print's percent, layer and remaining minutes, written when they change."""
        if state.gcode_state not in ACTIVE_STATES or state.percent is None and state.layer is None:
            return
        mark = (event_identity(state), state.percent, state.layer)
        if mark == self._progress_mark:
            return
        current = event_identity(state)
        row = next((r for r in self._store.open_prints() if r.identity == current), None)
        if row is None:
            return
        self._store.set_meta(PROGRESS_META, json.dumps({
            "row": row.id, "percent": state.percent, "layer": state.layer,
            "remaining": state.remaining_min, "at": at.timestamp(),
        }))
        self._progress_mark = mark

    def _track_presence(self, prev: PrinterState, new: PrinterState, at: datetime) -> None:
        """Keep each AMS slot's presence in the store. A slot that held nothing and now holds
        filament asks which spool it is, with one Telegram text (design 16.5a). The external
        holder has no sensor and never asks."""
        before = {(t.ams, t.slot): t.present for t in prev.trays}
        reported = False
        for tray in new.trays:
            if tray.present is None or tray.ams == EXTERNAL_AMS:
                continue
            reported = True
            if self._presence_synced and before.get((tray.ams, tray.slot)) == tray.present:
                continue
            if self._store.record_presence(tray.ams, tray.slot, tray.present, at.timestamp()):
                where = slot_number(tray.ams, tray.slot)
                self._enqueue(
                    "slot",
                    f"🧵 В слот {where} вставили филамент. Какая это катушка? Вкладка Печать, слоты.",
                    f"slot-inserted|{tray.ams}|{tray.slot}|{int(at.timestamp())}",
                )
        if reported:
            self._presence_synced = True

    def _unseen_ends(self, new: PrinterState, at: datetime, ended: set[tuple]) -> list[Event]:
        """Close journal rows of prints whose end the service did not see.

        Checked on the first report after start or after a link drop, and on every non-active report. The
        printer still naming the job in FINISH/FAILED gives the outcome; IDLE or another
        job means it was interrupted. The dedupe key is the normal event's, so a print
        whose end was already announced is closed without a second message.
        """
        state = new.gcode_state
        if state == "UNKNOWN":
            return []
        active = state in ACTIVE_STATES
        if active and not self._first_report:
            return []
        self._first_report = False
        current = event_identity(new)
        out: list[Event] = []
        for row in self._store.open_prints():
            identity = row.identity
            if identity in ended or (active and identity == current):
                continue
            if identity == current and state == "FINISH":
                event = Event(EventKind.FINISHED, identity, at, new, end_unknown=True)
            elif identity == current and state == "FAILED":
                kind = EventKind.CANCELLED if new.print_error == CANCEL_ERROR else EventKind.FAILED
                event = Event(kind, identity, at, new, end_unknown=True)
            else:
                name, task_id, start = (part or None for part in identity)
                job = replace(
                    PrinterState.empty(), subtask_name=name, task_id=task_id, gcode_start_time=start
                )
                event = Event(EventKind.FAILED, identity, at, job, end_unknown=True, lost=True)
            if self._store.seen_contains(event.dedupe_key):
                try:
                    self._journal.on_event(event)  # announced before, only the row was left open
                except Exception:
                    log.exception("closing an unseen %s print failed", event.kind)
                continue
            self._store.seen_add(event.dedupe_key)
            out.append(event)
        return out

    def _process(self, event: Event) -> None:
        """Journal the event and queue its messages. A journal failure costs only the numbers."""
        print_id = cost = duration = None
        try:
            with self._store.transaction():
                first_seen = None
                if self._job_seen is not None and self._job_seen[0] == event.identity:
                    first_seen = self._job_seen[1]
                slot = None if event.lost else self._slot
                print_id = self._journal.on_event(event, slot=slot, first_seen=first_seen)
                if print_id is not None and event.kind is EventKind.STARTED:
                    self._record_passport(print_id, event)
                # A print started elsewhere: its file's grams, read at the start, or at the end
                # when the start was missed (a restart mid-print).
                if print_id is not None and not event.lost and (
                    event.kind is EventKind.STARTED or event.kind in TERMINAL_KINDS
                ):
                    self._look_up_plan(print_id, event.state)
                if event.kind in TERMINAL_KINDS and print_id is not None:
                    row = self._store.print_by_id(print_id)
                    if row is not None and row.actual_min is not None:
                        duration = round(row.actual_min)
                        cost = self._journal.cost_line(row)
        except Exception:
            log.exception("journal update for a %s event failed", event.kind)
            print_id = cost = duration = None

        code, symbol = self._store.currency()
        text = render_event(event, self._hms_texts, cost, duration, tz=self._tz, symbol=symbol, code=code)
        if event.kind is EventKind.PAUSED:
            text = self._pause_text(event, text)
        elif event.kind is EventKind.RESUMED:
            text = self._resumed_text(event, text)
        if event.kind is EventKind.HALFWAY and not self._halfway_wanted(event.state):
            self.check_low_stock()
            return
        buttons = ref = expires_at = None
        keep = False
        task_id = event.state.task_id
        if event.lost and print_id is not None:
            # Closed as interrupted (the grams given back) until the owner says it finished.
            text = unseen_end_question(event.state.subtask_name)
            buttons = unseen_end_buttons(print_id)
            self._store.set_meta(f"{UNSEEN_END_META}{print_id}", UNSEEN_END_ASKED)
        elif event.kind is EventKind.STARTED:
            # Any print, wherever it was started: pause, the stop question and a camera frame.
            key = self.print_key(event.state) or self._new_local_key(event)
            buttons, ref = _control_rows(key, False), f"control:{key}"
            self._control[key] = False
        elif event.kind in SNAP_KINDS and (key := self.print_key(event.state)) is not None:
            # once=false: the button stays, each tap is one frame (at most one a minute).
            buttons, keep = snap_buttons(key), True
            expires_at = self._clock().timestamp() + SNAP_BUTTON_LIFE_S
        self._enqueue(
            str(event.kind),
            text,
            event.dedupe_key,
            buttons=buttons,
            snapshot=event.kind in SNAPSHOT_KINDS,
            ref=ref,
            keep_buttons=keep,
            expires_at=expires_at,
        )
        if event.kind is EventKind.STARTED:
            self._store.set_meta(BED_HEAT_META, "")  # its G-code owns the bed from here on
        if event.kind is EventKind.STARTED and self._watch is not None and self._watch.task_id == task_id:
            self._watch.announced = True
        # No questions for a print interrupted unseen: there is no finished part to ask about.
        if event.kind in TERMINAL_KINDS and print_id is not None and not event.lost:
            self._ask_post_print(event, print_id)
        self.check_low_stock()  # after the event text: the booking above may have taken a spool under its threshold

    def _record_passport(self, print_id: int, event: Event) -> None:
        """The print passport's start data: the printer's firmware, and the flags sent when this print is ours.
        Advisory: a failure is logged and the print goes on."""
        watch = self._watch
        try:
            fields: dict[str, Any] = {}
            if self._state.firmware is not None:
                fields["firmware"] = self._state.firmware
            if watch is not None and watch.flags is not None and watch.task_id == event.state.task_id:
                fields["start_flags"] = watch.flags
            if fields:
                self._store.set_print_fields(print_id, **fields)
        except Exception:
            log.exception("print %d: recording the passport start data failed", print_id)
        try:
            sent = watch.plate if watch is not None and watch.task_id == event.state.task_id else None
            snapshot = self._slice_snapshot(print_id, sent)
            if snapshot is not None:
                self._store.set_print_fields(print_id, slice_json=json.dumps(snapshot, ensure_ascii=False))
        except Exception:
            log.exception("print %d: recording the passport slice snapshot failed", print_id)

    def _slice_snapshot(self, print_id: int, sent_plate: int | None = None) -> dict[str, Any] | None:
        """The printed slice as the job's result holds it now (the print starts from that very slice), for the
        printed plate only. None for a print without a job or without a readable result."""
        row = self._store.print_by_id(print_id)
        job = self._store.job(row.job_id) if row is not None and row.job_id is not None else None
        if row is None or job is None:
            return None
        try:
            result = json.loads(job.result_json) if job.result_json else None
        except ValueError:
            return None
        if not isinstance(result, dict):
            return None

        def stored(text: str | None) -> Any:
            try:
                return json.loads(text) if text else None
            except ValueError:
                return None

        # A kit print whose plate the printer did not report has no known plate: the journal fills it at the end.
        plate = (row.plate or sent_plate) if job.kind == "kit" else 1
        lint = result.get("lint")
        return {
            "slicer_version": result.get("slicer_version"),
            "process_set": result.get("process_set"),
            "named_set": result.get("named_set"),
            "nozzle": result.get("nozzle"),
            "plate_type": result.get("plate_type"),
            "settings": stored(job.settings_json),
            "explicit": stored(job.explicit_json),
            "filament_presets": result.get("filament_presets"),
            "lint": lint.get(str(plate)) if plate is not None and isinstance(lint, dict) else None,
            "compiler": result.get("compiler"),
            "file_sha256": job.file_sha256,
            "plate": plate,
        }

    def _halfway_wanted(self, state: PrinterState) -> bool:
        """The 50% message: on unless ``halfway_message = false``, and not for a print with fewer
        than ``halfway_min_left`` minutes to go (its "finished" comes soon anyway)."""
        settings = self._settings
        if not settings.halfway_message:
            return False
        return state.remaining_min is None or state.remaining_min >= settings.halfway_min_left

    def _look_up_plan(self, print_id: int, state: PrinterState) -> None:
        """A print started elsewhere: read its plate's grams from its file on the USB stick, in the
        background (design 2026-11-29 section 2). Our own prints have them from the job."""
        try:
            row = self._store.print_by_id(print_id)
            if row is None or row.source != "external" or row.plan_g is not None:
                return
            # A read that failed at the start is tried once more at the end. Any other note stands.
            if row.plan_note is not None and not (row.plan_note == "ftps_failed" and row.ended_at is not None):
                return
            if print_id in self._plan_reading:
                return
            self._plan_from_state(print_id, state)
        except Exception:  # never costs the journal row its event
            log.exception("starting the file lookup of a foreign print failed")

    def _plan_from_state(self, print_id: int, state: PrinterState) -> None:
        if state.sdcard is False:
            self._journal.set_plan(print_id, Plan(None, "no_usb"))
            return
        if self._ftps_problem() is not None:
            self._journal.set_plan(print_id, Plan(None, "ftps_failed"))
            return
        task = asyncio.create_task(
            self._read_plan(print_id, state.subtask_name, state.gcode_file, state.plate), name="bambu-foreign-plan"
        )
        self._plan_tasks.add(task)
        self._plan_reading.add(print_id)
        task.add_done_callback(self._plan_tasks.discard)
        task.add_done_callback(lambda _t: self._plan_reading.discard(print_id))

    async def _read_plan(self, print_id: int, name: str | None, gcode_file: str | None, plate: int | None) -> None:
        secrets, settings = self._secrets, self._settings
        assert settings.ca_file is not None  # _ftps_problem
        folder = settings.data_dir / FOREIGN_DIR
        dest = folder / f"print-{print_id}.3mf"
        fetched = False
        try:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                fetch = asyncio.to_thread(
                    self._fetcher,
                    secrets.host,
                    secrets.serial,
                    secrets.access_code,
                    settings.ca_file,
                    file_picker(name, gcode_file),
                    dest,
                )
                await asyncio.wait_for(fetch, FOREIGN_FETCH_TIMEOUT_S)
                fetched = True
                plan = await asyncio.to_thread(plate_plan, dest, plate)
            except StorageReadError as exc:
                plan = Plan(None, exc.code)
            except Exception as exc:  # the message may echo the printer's secrets: its type only
                log.warning("reading a foreign print's file failed: %s", type(exc).__name__)
                plan = Plan(None, "ftps_failed")
            log.info("print %d: file grams %s", print_id, "read" if plan.grams is not None else plan.note)
            try:
                self._journal.set_plan(print_id, plan)
            except Exception:
                log.exception("recording a foreign print's grams failed")
            self.check_low_stock()  # the plan may have booked grams
            if fetched:
                await self._build_foreign_paths(print_id, dest, folder)
        finally:
            with contextlib.suppress(OSError):
                dest.unlink(missing_ok=True)

    async def _build_foreign_paths(self, print_id: int, sliced: Path, folder: Path) -> None:
        """The tab's 3D stage for a print started elsewhere: its toolpaths from the file just read for the grams
        (never fetched again, never on a tab request), once per print, in a thread, only while it still runs (a
        file read at the end, after a restart, is not drawn). A failure is logged once and leaves the stage on
        the camera frame."""
        if self._paths_for == print_id or self._state.gcode_state not in ACTIVE_STATES:
            return
        self._paths_for = print_id
        try:
            info = await asyncio.to_thread(foreign_toolpaths, sliced, folder, print_id)
        except Exception as exc:  # a broken file: its type only, like the grams
            log.warning("print %d: toolpaths failed: %s", print_id, type(exc).__name__)
            return
        if info is None:
            log.warning("print %d: toolpaths not written (file too big, too many segments, too slow or empty)", print_id)
        else:
            log.info("print %d: toolpaths of %d segments%s", print_id, info["segments"],
                     ", thinned" if info["simplified"] else "")

    def _tell_split(self, row: Any, parts: list[tuple[Spool | None, float]]) -> None:
        """The AMS went on from another spool mid-print: how the grams were shared, for the owner to check."""
        lines = [
            f"{f'№{spool.id} {md_literal(spool.color_name)}' if spool is not None else 'катушка не привязана'}: {grams:g} г"
            for spool, grams in parts
        ]
        first = parts[0][0]
        if first is not None:
            lines.append(f"Если катушка №{first.id} кончилась, спиши её.")
        self._enqueue(
            "refill", "\n".join([f"🧵 «{job_name(row.identity[0])}»: AMS перешла на другую катушку, граммы разделил", *lines]),
            f"refill|{row.id}",
        )

    def _wants_fit(self, print_id: int) -> bool:
        """Whether to ask «Как села деталь»: always or never as ask_fit says, by default only for a print
        of one of our jobs whose part has fits (mating or thread faces in its role map, or the fit goal).
        A calibration coupon, a kit, a print started elsewhere and a part without fits are not asked."""
        mode = self._settings.ask_fit
        if mode is True or mode is False:
            return mode
        row = self._store.print_by_id(print_id)
        job = self._store.job(row.job_id) if row is not None and row.job_id is not None else None
        if job is None:
            return False
        try:
            manifest = parse_manifest(json.loads(job.manifest_json))
        except Exception:  # checked at intake; a row from an older schema is not worth a crash
            log.warning("print %d: job %d manifest unreadable for the fit question", print_id, job.id)
            return False
        return part_has_fits(manifest, lambda: rolemap.load(jobs_module.job_dir(self._settings, job.id)))

    def _on_unseen_end_press(self, press: Press) -> str | None:
        """«Допечаталась» / «Прервана» under a print closed as interrupted unseen. The first press
        only: «Допечаталась» books it as finished, «Прервана» keeps it as closed. Then the
        questions a seen end of that kind asks. Returns the question's new text, None: ignored."""
        parts = press.button_id.split(":")
        if len(parts) != 3 or parts[2] not in ("finished", "interrupted"):
            return None
        if not (parts[1].isascii() and parts[1].isdigit() and len(parts[1]) <= 18):
            return None
        print_id, answer = int(parts[1]), parts[2]
        key = f"{UNSEEN_END_META}{print_id}"
        with self._store.transaction():
            if self._store.get_meta(key) != UNSEEN_END_ASKED:
                log.info("an answer about print %d's unseen end ignored: not asked or answered", print_id)
                return None
            row = self._store.print_by_id(print_id)
            if row is None or row.ended_at is None:
                return None
            self._store.set_meta(key, answer)
            if answer == "finished":
                self._journal.book_unseen_finish(print_id)
        name, task_id, start = (part or None for part in row.identity)
        state = replace(PrinterState.empty(), subtask_name=name, task_id=task_id, gcode_start_time=start)
        kind = EventKind.FINISHED if answer == "finished" else EventKind.FAILED
        event = Event(kind, row.identity, press.at, state, end_unknown=True)
        try:
            with self._store.transaction():
                # An interrupted print's grams stay given back: no spool question books them again.
                self._ask_post_print(event, print_id, ask_spool=answer == "finished")
        except Exception:
            log.exception("asking after the unseen end of print %d failed", print_id)
        return unseen_end_answer(name, answer)

    def _ask_post_print(self, event: Event, print_id: int, ask_spool: bool = True) -> None:
        name = event.state.subtask_name
        # A failed or stopped print has no part to fit: it is asked why instead.
        if event.kind is EventKind.FINISHED and self._wants_fit(print_id):
            self._enqueue(
                "fit",
                fit_question(name),
                f"{event.dedupe_key}|fit",
                buttons=post_print_buttons(print_id),
            )
        elif event.kind in (EventKind.FAILED, EventKind.CANCELLED):
            self._enqueue(
                "failure",
                failure_question(name, event.kind is EventKind.CANCELLED),
                f"{event.dedupe_key}|failure",
                buttons=failure_buttons(print_id),
            )
        if not ask_spool:
            return
        row = self._store.print_by_id(print_id)
        spools = self._store.spools()
        if row is None or not spools:
            return
        filaments = self._store.print_spools(print_id)
        # A multi-colour print's own spool is its first filament's: any of them may lack one.
        if not (any(r.spool_id is None and r.grams for r in filaments) if filaments else row.spool_id is None):
            return
        rows = spool_buttons(print_id, spools[:MAX_SPOOL_BUTTONS])
        # Replace the generic last row: phase 1 deducts nothing unless the owner says so.
        rows = [[Button(f"spool:{print_id}:{NO_SPOOL}", NO_SPOOL_TEXT)], *rows[:-1]]
        self._enqueue("spool", spool_question(name), f"{event.dedupe_key}|spool", buttons=rows)

    # -- jobs: proposal and slicing ----------------------------------------------

    async def propose(
        self, job_id: int, slot: int | None = None, goal: object = None, slots: Mapping[int, int] | None = None
    ) -> str:
        """Queue the job's proposal with the slice, change, slot and goal buttons. Returns its text.

        ``slot`` (1..16) is the owner's AMS slot: stored with the job, it replaces the one
        stored before. ``goal`` (a key or [primary, secondary]) is the owner's goal: stored
        with the job, it applies its base point and drops a chosen variant. Raises
        ``KeyError`` for an unknown job, ``SlotUnusable`` for a slot that cannot be printed
        from, ``ValueError`` for an unknown goal or settings that do not resolve.
        """
        owner_goal = parse_goal(goal) if goal is not None else None
        job = self._job(job_id)
        if (slot is not None or slots or owner_goal is not None) and job.status == "slicing":
            raise JobBusy(job.id)  # the slot or goal of a running slice never changes under it
        plan = self._plan(job, None, DEFAULT_NAMED_SET, slot, owner_goal, slots=slots)
        chosen = _chosen_fields(slot, owner_goal, _merged_slots(job, slots))
        if chosen:
            job = replace(job, **chosen)
        text, buttons = self._proposal(job, plan)
        with self._store.transaction():
            if chosen:
                self._store.update_job(job.id, **chosen)
            self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)
        return text

    async def slice_job(
        self,
        job_id: int,
        explicit: Mapping | None = None,
        *,
        named_set: str = DEFAULT_NAMED_SET,
        slot: int | None = None,
        goal: object = None,
        slots: Mapping[int, int] | None = None,
        small: Small | None = None,
        roles: bool | None = None,
    ) -> Job:
        """Wake the PC, slice the job, store the result and queue the summary (or the failure).

        ``explicit`` is what the owner asked for (ruling R6): stored with the job
        (``explicit_json``, merged over what was stored), so later slices and evaluations
        keep it. ``slot`` is the owner's AMS
        slot, stored with the job (None: the stored one, else the material match). ``goal``
        is the owner's goal, stored with the job: its base point is under ``explicit``. Raises
        ``KeyError`` (unknown job), ``ValueError`` (settings outside the whitelist, or
        ``SlotUnusable``) or ``JobBusy`` before anything changes. Every later failure ends
        the job ``slice_failed`` and tells the owner. ``small`` is the owner's small-part choice
        (copies on the plate, a cooling tower), stored with the job (``compile_json``): None keeps
        the stored one, ``Small()`` clears it. Only a part whose manifest names a role map takes one
        (``ValueError`` otherwise, for copies outside 1..MAX_COPIES and for a part printed with several
        filaments). ``roles`` is the owner's choice to apply the part's roles, stored with the job
        (``compile_json``): None keeps the stored one (none stored: ``roles_default``).
        """
        job, plan = self._claim(job_id, explicit, named_set, slot, goal, slots, small, roles)
        await self._slice_claimed(job, plan)
        return self._job(job.id)

    def start_slice(
        self,
        job_id: int,
        explicit: Mapping | None = None,
        *,
        named_set: str = DEFAULT_NAMED_SET,
        slot: int | None = None,
        goal: object = None,
        slots: Mapping[int, int] | None = None,
        small: Small | None = None,
        roles: bool | None = None,
    ) -> SliceStart:
        """``slice_job`` in the background: the job is claimed before this returns.

        The slot warning is returned at once, so a caller that skipped the proposal sees it.
        """
        job, plan = self._claim(job_id, explicit, named_set, slot, goal, slots, small, roles)
        task = asyncio.create_task(self._slice_claimed(job, plan), name=f"bambu-slice-{job.id}")
        self._slice_tasks.add(task)
        task.add_done_callback(self._slice_tasks.discard)
        warnings = [c.warning for c in plan.choices.values() if c.warning] if plan.choices else []
        return SliceStart(job, "\n".join(warnings) if warnings else plan.choice.warning)

    def _job(self, job_id: int) -> Job:
        job = self._store.job(job_id)
        if job is None:
            raise KeyError(f"no job {job_id}")
        return job

    def _claim(
        self,
        job_id: int,
        explicit: Mapping | None,
        named_set: str,
        slot: int | None = None,
        goal: object = None,
        slots: Mapping[int, int] | None = None,
        small: Small | None = None,
        roles: bool | None = None,
    ) -> tuple[Job, SlicePlan]:
        owner_goal = parse_goal(goal) if goal is not None else None
        job = self._job(job_id)
        if (small is not None or roles is not None) and self._store.run_for_job(job.id) is not None:
            raise ValueError(RUN_JOB_FIXED)
        compile_fields = _compile_fields(job, small, roles, self._settings)
        job = replace(job, **compile_fields)  # the plan reads the choices from the job
        plan = self._plan(job, explicit, named_set, slot, owner_goal, slots=slots)
        chosen = {**_chosen_fields(slot, owner_goal, _merged_slots(job, slots)), **compile_fields}
        if explicit:
            # The owner's words stay their own layer (ruling R2): an evaluation keeps them fixed.
            chosen["explicit_json"] = json.dumps({**_explicit(job), **explicit})
        claimed = self._store.transition_job(
            job.id,
            CLAIMABLE,
            status="slicing",
            settings_json=json.dumps(plan.settings),
            result_json=None,
            sliced_file=None,
            error=None,
            **chosen,
        )
        if not claimed:
            raise JobBusy(f"job {job.id} is being sliced already")
        return job, plan

    def _plan(
        self,
        job: Job,
        explicit: Mapping | None,
        named_set: str,
        slot: int | None = None,
        goal: tuple[str, str | None] | None = None,
        *,
        use_variant: bool = True,
        base_goal: str | None = None,
        slots: Mapping[int, int] | None = None,
    ) -> SlicePlan:
        """``slot`` (1..16) wins over the job's stored slot, which wins over the material match.

        ``goal`` (primary, secondary) is the owner's new goal: it replaces the job's and drops
        its chosen variant. Without it the job's goal (``job_goal``) and variant apply
        (``use_variant`` False: not the variant, an evaluation run's baseline). The last
        sliced job of the part (another job, never this one) ranks above the goal's base point when its primary goal was
        the same (ruling R4), below it otherwise. ``base_goal``: that goal's base point instead
        of the job goal's (an evaluation's balanced baseline), none for the fallback goal.
        ``explicit`` goes over the owner's settings stored with the job (``explicit_json``).
        """
        manifest = parse_manifest(json.loads(job.manifest_json))  # checked at intake
        nozzle = f"{manifest.nozzle_mm:g}"
        history = self._store.jobs(JOB_HISTORY)
        # A calibration run's job (spec 2026-12-01 section 7 item 12): the default named set, no goal,
        # variant or last job, no owner settings, the run's slot. Only the part's locked layer holds.
        pin = self._run_pin(job, explicit, goal, slot)
        if pin is not None:
            slot, named_set, use_variant, base_goal = pin.slot, DEFAULT_NAMED_SET, False, None
        goal_now: tuple[str, str | None, str, str | None]
        if pin is not None:
            goal_now = (DEFAULT_GOAL, None, "fallback", None)
            variant = None
        elif goal is not None:
            goal_now = (goal[0], goal[1], "owner", None)
            variant = None
        else:
            goal_now = job_goal(job, manifest)
            variant = _variant(job) if use_variant else None
        # The fallback goal applies no base point: the hints and the last job stay as before
        # goals existed (controller ruling). Only the owner's or the CAD agent's goal sets one.
        base_key = base_goal or goal_now[0]
        base = None
        if goal_now[2] != "fallback":
            base = goal_base(base_goal, None) if base_goal else goal_base(goal_now[0], goal_now[1])
        point = base or {}  # the goal's own base point, before the last job joins it
        # The last job is another job of the part: the job's own earlier slice is never a layer
        # (a goal change must not slice the old settings again).
        last = last_settings(history, job.name, exclude_id=job.id) if pin is None else None
        if base is not None and last is not None and _last_primary(history, job.name, job.id) == base_key:
            base = {**base, **last}  # R4: the same goal keeps what the last job (or its variant) chose
        owner = {**_explicit(job), **(explicit or {})}
        locked = layer_lock(manifest)
        settings = resolve_settings(
            owner,
            last,
            job_hints(manifest) if pin is None else {},
            named_set,
            goal_base=base,
            variant=variant,
            checks=manifest.checks,
            nozzle=nozzle,
            locked=locked,
        )
        # Precedence: the owner's words > the goal > role defaults. A role key never replaces these layers.
        fixed = {*owner, *locked, *(variant or {}), *point}
        role_plan = self._role_plan(job, manifest, settings, fixed, base_key) if pin is None else None
        wanted, _reason = job_material(manifest)
        if pin is not None:
            wanted = pin.material  # the run's spool material: no mismatch warning from the CAD default
        trays = self._state.trays
        spools: dict[tuple[int, int], Spool] = {}
        for tray in trays:
            spool = self._store.slot_spool(tray.ams, tray.slot)
            if spool is not None:
                spools[(tray.ams, tray.slot)] = spool
        multi = needs_mapping(manifest)
        if multi and slot is not None:
            raise ValueError("this job uses several filaments: pass slots={filament: slot}")
        if not multi and slots:
            raise ValueError("this job uses one filament: pass slot, not slots")
        if multi:
            plan = self._multi_plan(job, manifest, settings, trays, spools, slots, nozzle, named_set, goal_now)
            return replace(plan, role_plan=role_plan, fixed=frozenset(fixed))
        number = slot if slot is not None else job.slot
        forced = slot_position(number, self._settings.profile.max_slot_number) if number is not None else None
        refused = self._refused_slots(spools, nozzle)
        choice = pick_slot(trays, spools, wanted, _last_color(history, job.name), forced=forced, refused=refused)
        where = (choice.ams, choice.slot)
        spool = spools.get(where) if choice.ams is not None else None
        tray = next((t for t in trays if (t.ams, t.slot) == where), None)
        color = choice.color_name or ((tray.color_rgba or "")[:6] if tray else "") or None
        plan = SlicePlan(
            manifest=manifest,
            settings=settings,
            choice=choice,
            spool=spool,
            material=self._canonical(spool.material if spool else (choice.tray_type or wanted)),
            color=color,
            plate_type=str(settings.get("curr_bed_type") or self._default_plate_type()),
            nozzle=nozzle,
            named_set=named_set,
            filament=(spool.filament_preset or None) if spool else None,
            usable=tuple(usable_slots(trays, spools, refused)),
            goal=goal_now,
            role_plan=role_plan,
            fixed=frozenset(fixed),
        )
        return self._resolved(plan, self._known_bases)

    def _refused_slots(self, spools: Mapping[tuple[int, int], Spool], nozzle: str) -> dict[tuple[int, int], str]:
        """{(ams, slot): reason} for the spools whose effect the nozzle cannot take (abrasive on a
        0.2 or a not hardened nozzle). An automatic slot pick passes over them."""
        lines = catalogue_for(self._store).lines
        hardened = nozzle_hardened(self._state, self._settings.profile, nozzle)
        out: dict[tuple[int, int], str] = {}
        for where, spool in spools.items():
            effect, _source = effect_of(lines.get(spool.line_id) if spool.line_id else None, spool.colour_slug or None)
            reason = abrasive_problem(effect, nozzle, hardened, spool_id=spool.id)
            if reason:
                out[where] = reason
        return out

    def _role_plan(
        self, job: Job, manifest: Manifest, settings: Mapping[str, object], fixed: Collection[str], goal: str
    ) -> RolePlan | None:
        """What the part compiler adds to a slice of ``job`` made with ``settings``: role overrides
        (none for a key in ``fixed``), the slice-agent directive and the summary fragments.

        None when it adds nothing: a kit, a part whose manifest names no role map (a readymade job),
        and a part with its roles off (or its role map not kept) and no small-part choice.
        ``goal`` is the primary goal key ("fallback" counts as balanced).
        """
        if manifest.kind == "kit" or manifest.roles is None:
            return None
        small = _small_choice(job)
        on = roles_on(job, self._settings)
        loaded = rolemap.load(jobs_module.job_dir(self._settings, job.id)) if on else None
        if loaded is None and small == Small():
            return None
        rm, facts = loaded if loaded is not None else (None, None)
        height = facts.height_mm if facts is not None else _known_height(self._settings, job, manifest)
        return plan_roles(
            rm, facts, goal=goal, settings=settings, fixed=fixed, file_sha256=job.file_sha256,
            height_mm=height, small=small,
        )

    def _compiler_record(self, job: Job, plan: SlicePlan) -> dict[str, Any] | None:
        """The job result's ``compiler``: what the part compiler applied to this slice, and why the
        part's roles were not (``roles`` off, ``role_map`` "unread"). None for a job it never concerns."""
        manifest, role_plan = plan.manifest, plan.role_plan
        named = manifest.kind != "kit" and manifest.roles is not None
        if not (named or manifest.rules or role_plan is not None):
            return None
        role_map = None
        if named:
            kept = rolemap.load(jobs_module.job_dir(self._settings, job.id)) is not None
            role_map = "kept" if kept else "unread"
        return {
            "roles": named and roles_on(job, self._settings),
            "role_map": role_map,
            "overrides": dict(role_plan.overrides) if role_plan is not None else {},
            "directive": role_plan.directive if role_plan is not None else None,
            "lines": list(role_plan.lines) if role_plan is not None else [],
            "rules": {rule: dict(counts) for rule, counts in manifest.rules.items()},
        }

    def _multi_plan(
        self,
        job: Job,
        manifest: Manifest,
        settings: dict[str, object],
        trays: Sequence[Tray],
        spools: Mapping[tuple[int, int], Spool],
        slots: Mapping[int, int] | None,
        nozzle: str,
        named_set: str,
        goal_now: tuple[str, str | None, str, str | None],
    ) -> SlicePlan:
        """The plan of a multi-filament job: a slot per used filament (the owner's, stored or
        given, else picked by material and colour), a preset and colour per declared filament."""
        max_slot = self._settings.profile.max_slot_number
        wanted_slots = _merged_slots(job, slots) or {}
        filaments = used_filaments(manifest)
        known = {f.index for f in filaments}
        unknown = sorted(set(wanted_slots) - known)
        if unknown:
            raise ValueError(f"the job has no filament {unknown[0]} (it uses {sorted(known)})")
        forced = {i: slot_position(n, max_slot) for i, n in wanted_slots.items()}
        refused = self._refused_slots(spools, nozzle)
        choices = pick_slots(trays, spools, filaments, forced, refused)
        by_filament = {
            i: spools.get((c.ams, c.slot)) if c.ams is not None else None for i, c in choices.items()
        }
        first = filaments[0]
        first_spool = by_filament.get(first.index)
        declared = manifest.source.get("declared_filaments")
        if not isinstance(declared, int) or isinstance(declared, bool) or declared < max(known):
            declared = max(known)
        fallback_preset = (first_spool.filament_preset or "") if first_spool else ""
        presets, colors = [], []
        colour_of = {f.index: f.color for f in filaments}
        for spool in by_filament.values():
            # A legacy colour would reach slice-agent as is and come back as a generic slice failure.
            if spool and spool.color_hex and not _HEX_COLOUR.fullmatch(spool.color_hex):
                raise ValueError(
                    f"spool №{spool.id} has colour {spool.color_hex!r}, not #RRGGBB: "
                    f"исправь через update_spool(spool_id={spool.id}, color_hex=\"#RRGGBB\")"
                )
        for i in range(1, declared + 1):
            spool = by_filament.get(i)
            presets.append((spool.filament_preset or "") if spool else fallback_preset)
            colors.append(
                (spool.color_hex or colour_of.get(i, first.color)).upper()
                if spool else colour_of.get(i, first.color)
            )
        choice = choices[first.index]
        plan = SlicePlan(
            manifest=manifest,
            settings=settings,
            choice=choice,
            spool=first_spool,
            material=self._canonical(first_spool.material if first_spool else first.material),
            color=choice.color_name,
            plate_type=str(settings.get("curr_bed_type") or self._default_plate_type()),
            nozzle=nozzle,
            named_set=named_set,
            filament=(first_spool.filament_preset or None) if first_spool else None,
            usable=tuple(usable_slots(trays, spools, refused)),
            goal=goal_now,
            choices=choices,
            presets=tuple(presets),
            colors=tuple(colors),
            spools_by_filament=by_filament,
        )
        return self._resolved(plan, self._known_bases)

    def _known_bases(self) -> frozenset[str] | None:
        return self._slicer.known_bases() if self._slicer is not None else None

    def known_bases(self) -> frozenset[str] | None:
        """The filament bases slice-agent last reported, without waking the PC: None when not known."""
        return self._known_bases()

    async def awake_slicer(self) -> Slicer:
        """The slice-agent client once the PC is awake (the Studio preset tools).
        ``ValueError`` naming the reason when it is not configured or the PC does not wake."""
        if self._slicer is None:
            raise ValueError("slice-agent is not configured: slice_agent_url and SLICE_AGENT_TOKEN are needed")
        try:
            awake = await (self._waker.wake_and_wait(WAKE_BUDGET_S) if self._waker else self._slicer.health())
        except WakeError as exc:
            raise ValueError(f"the PC did not wake: {exc}") from None
        if not awake:
            raise ValueError("the PC did not wake within 2 minutes")
        return self._slicer

    def _resolved(self, plan: SlicePlan, bases: Callable[[], frozenset[str] | None]) -> SlicePlan:
        """The plan with each linked spool's generated preset: its base replaces the spool's own
        preset. A plan of unlinked spools only comes back with no resolutions and the same presets.
        ``bases`` is called only when a spool is linked: a plan of unlinked spools never asks the agent."""
        if plan.choices:
            first = used_filaments(plan.manifest)[0].index  # as _multi_plan: its first filament
            spools = {i: plan.spools_by_filament.get(i) for i in range(1, len(plan.presets) + 1)}
        else:
            first = 1
            spools = {1: plan.spool} if plan.spool is not None else {}
        linked = [s for s in spools.values() if s is not None and s.line_id]
        if linked:
            catalogue, calibrations = catalogue_for(self._store), self._store.calibrations()
            profile, available = self._settings.profile, bases()
            res = {
                i: resolve(s, catalogue, calibrations, profile, plan.nozzle, available)
                if s is not None and s.line_id else None
                for i, s in spools.items()
            }
        else:
            res = dict.fromkeys(spools)

        def preset(i: int) -> str:
            spool = spools.get(i)
            r = res.get(i)
            return r.base if r is not None else ((spool.filament_preset or "") if spool else "")

        filament = preset(first) or None
        if not plan.choices:
            return replace(plan, filament=filament, resolutions=tuple(res.values()))
        presets = tuple(preset(i) if spools[i] is not None else (filament or "") for i in spools)
        return replace(plan, filament=filament, presets=presets, resolutions=tuple(res.values()))

    async def _with_bases(self, plan: SlicePlan, slicer: Slicer) -> SlicePlan:
        """The plan again with the bases the awake slice-agent can resolve, when a spool is linked."""
        if not any(r is not None for r in plan.resolutions):
            return plan
        available = await slicer.bases()
        try:
            return self._resolved(plan, lambda: available)
        except ValueError as e:  # no Generic base for the line, a calibration row the registry refuses
            raise _SliceFailed(str(e), md_literal(str(e))) from None

    def _predict(
        self, grams: float | None, minutes: float | None, spool: Spool | None, material: str
    ) -> CostBreakdown | CurrencyMismatch:
        """A predicted cost, priced as if the print started now with today's tariff and amortization."""
        now = self._clock()
        day = now.astimezone(self._tz).date()
        return predict_cost(
            grams,
            minutes,
            spool,
            material,
            self._store.tariff_on(day),
            self._store.amortization_on(day),
            self._settings,
            now,
            currency=self._store.currency()[0],
        )

    def _proposal(self, job: Job, plan: SlicePlan) -> tuple[str, list[list[Button]]]:
        """The proposal's text and buttons: slice and change, then the slot rows.

        The cost: the chosen evaluation variant's sliced grams and minutes when it has them,
        else the manifest's grams at the slot spool's price and the minutes of the job's last
        slice when it has one (else no electricity or amortization yet).
        """
        sliced = _sliced_minutes(job)
        plates = plan.manifest.plates
        stale = False
        data = _variants(job)
        entry = _chosen_entry(data) if data is not None else None
        try:
            if entry is not None:
                stale = entry["settings"] != plan.settings
                cost = self._predict(entry["grams"], entry["minutes"], plan.spool, plan.material)
            elif sliced is not None and all(p.index in sliced for p in plates):
                stale = _loads_dict(job.settings_json) != plan.settings
                # Per plate, as the slice summary does: each plate heats up once.
                cost = sum_costs(
                    [self._predict(p.estimate_g, sliced[p.index], plan.spool, plan.material) for p in plates]
                )
            else:
                cost = self._predict(sum(p.estimate_g for p in plates), None, plan.spool, plan.material)
        except Exception:
            log.exception("job %d: the proposal's cost failed, sent without it", job.id)
            cost = None
        code, symbol = self._store.currency()
        try:
            tips = _tips(plan, catalogue_for(self._store))
        except Exception:
            log.exception("job %d: the proposal's tips failed, sent without them", job.id)
            tips = []
        try:
            tips += self._plate_tips(job, plan)
        except Exception:
            log.exception("job %d: the proposal's plate tip failed, sent without it", job.id)
        try:
            material = self._material_lines(plan)
        except Exception:
            log.exception("job %d: the proposal's material lines failed, sent without them", job.id)
            material = []
        text, buttons = _proposal(job, plan, cost, symbol, code=code, stale=stale, tips=tips, material=material)
        found = self._store.run_for_job(job.id)
        if found is not None:
            text += f"\nКалибровка: прогон #{found[0].id}, {kind_text(found[0])} {value_text(*found)}".rstrip()
        return text, buttons

    def _material_lines(self, plan: SlicePlan) -> list[str]:
        """The proposal's material lines, per filament: a weak effect on a part that has to be strong,
        drying and the AMS humidity, the printer's own K for the slot. A multi-colour job prefixes
        each with «Цвет N: ». An abrasive spool on a forced slot is in the slot's warning already."""
        lines = catalogue_for(self._store).lines
        today = self._clock().astimezone(self._tz).date()
        warn = self._settings.effect_warn_factor
        hardened = nozzle_hardened(self._state, self._settings.profile, plan.nozzle)

        def line_of(spool: Spool) -> Line | None:
            return lines.get(spool.line_id) if spool.line_id else None

        # A stronger spool is offered only when the nozzle can take it.
        candidates = []
        for s in self._store.spools():
            effect = effect_of(line_of(s), s.colour_slug or None)[0]
            if abrasive_problem(effect, plan.nozzle, hardened, spool_id=s.id) is None:
                candidates.append((s, effect))
        loads = job_hints(plan.manifest).get("loads") is True
        if plan.choices:
            # The manifest has no grams per filament: any stronger spool with some left will do.
            items = [
                (f"Цвет {i}: ", plan.choices[i], plan.spools_by_filament.get(i),
                 plan.resolutions[i - 1] if i <= len(plan.resolutions) else None, 0.0)
                for i in sorted(plan.choices)
            ]
        else:
            grams = sum(p.estimate_g for p in plan.manifest.plates)
            items = [("", plan.choice, plan.spool, plan.resolutions[0] if plan.resolutions else None, grams)]
        out: list[str] = []
        for prefix, choice, spool, resolution, grams in items:
            notes: list[str | None] = []
            if spool is not None:
                line = line_of(spool)
                own, source = effect_of(line, spool.colour_slug or None)
                # stronger_spool reads the chosen spool's factor from the candidates.
                pool = candidates if any(s.id == spool.id for s, _e in candidates) else [*candidates, (spool, own)]
                stronger = stronger_spool(spool, pool, grams, warn)
                notes.append(
                    strength_note(spool, own, source, goal=plan.goal[0], loads=loads, stronger=stronger, warn_factor=warn)
                )
                dryer = self._dryer(choice.ams) if choice.ams is not None else None
                humidity = dryer.humidity_pct if dryer is not None else None
                notes.append(drying_note(spool, line, self._settings, today, humidity))
            tray = next((t for t in self._state.trays if (t.ams, t.slot) == (choice.ams, choice.slot)), None)
            pa = resolution.values.get("pressure_advance") if resolution is not None else None
            notes.append(printer_k_note(tray.cali_idx if tray is not None else None, pa.value if pa is not None else None))
            # The fixed words carry no Markdown character: escaping the whole line escapes the owner's text.
            out += [prefix + md_literal(n) for n in notes if n]
        return out

    def _plate_tips(self, job: Job, plan: SlicePlan) -> list[str]:
        """The smooth-plate tip of a part whose bottom is seen, whether its roles are on or off."""
        if plan.manifest.kind == "kit" or plan.manifest.roles is None:
            return []
        loaded = rolemap.load(jobs_module.job_dir(self._settings, job.id))
        facts = loaded[1] if loaded is not None else None
        explicit = {*_explicit(job), *job_hints(plan.manifest)}
        tip = plate_tip(facts, plan.plate_type, self._store.plates(), explicit)
        return [tip] if tip else []

    def _print_material(self, target: _PrintTarget, info: PrintFileInfo) -> str:
        """The material whose power draw prices the plate: the slot spool's, else the file's."""
        if target.spool is not None:
            return self._canonical(target.spool.material)
        return self._canonical(info.filament_types[0] if info.filament_types else "PLA")

    def _canonical(self, material: str) -> str:
        """The material as the power table spells it (``print_kwh`` is case-sensitive)."""
        for key in self._settings.power_w:
            if key.casefold() == material.casefold():
                return key
        return material

    def _default_plate_type(self) -> str:
        return default_plate_type(self._store, self._settings.profile)

    async def _slice_claimed(self, job: Job, plan: SlicePlan) -> None:
        try:
            await self._slice(job, plan)
        except _SliceFailed as exc:
            log.warning("job %d not sliced: %s", job.id, exc.error)
            self._fail_job(job, exc.error, exc.text)
        except asyncio.CancelledError:
            self._fail_job(job, "interrupted by a service stop", "прервано остановкой сервиса")
            raise
        except Exception:
            log.exception("slicing job %d failed", job.id)
            self._fail_job(job, "internal error in the service", "внутренняя ошибка сервиса")

    def _require_slicer(self) -> Slicer:
        if self._slicer is None:
            raise _SliceFailed(
                "slice-agent is not configured",
                f"слайсер не настроен, нужны {md_literal('slice_agent_url')} и {md_literal('SLICE_AGENT_TOKEN')}",
            )
        return self._slicer

    async def _slice(self, job: Job, plan: SlicePlan) -> None:
        slicer = self._require_slicer()
        toolpath = jobs_module.job_dir(self._settings, job.id) / jobs_module.TOOLPATH_FILE
        toolpath.unlink(missing_ok=True)  # an older slice's toolpaths never pass for this one
        toolpath.with_name(jobs_module.TOOLPATH_FAILED).unlink(missing_ok=True)
        data = await self._ready_to_slice(job, plan)
        plan = await self._with_bases(plan, slicer)
        outcome = await self._slice_once(job, plan, slicer, data)
        # Before the job turns sliced: a re-slice claimed after that never meets this fetch still running.
        await self._keep_toolpath(slicer, job.id, outcome, toolpath)
        await self._finish(job, plan, outcome)
        await self._keep_sliced(slicer, job.id, outcome)

    async def _keep_toolpath(self, slicer: Slicer, job_id: int, outcome: SliceOutcome, dest: Path) -> None:
        """Fetch the slice's toolpaths for the Mini App (spec 18.4). Never raises: without
        them the tab says they come with a new slice, or after a failed fetch (TOOLPATH_FAILED)
        that this slice has none."""
        if not outcome.toolpath:
            dest.unlink(missing_ok=True)
            return
        try:
            await slicer.fetch_toolpath(outcome.toolpath, dest)
        except Exception as exc:  # noqa: BLE001 - a preview, the slice is done
            log.warning("job %d: toolpaths not kept: %s", job_id, type(exc).__name__)
            with contextlib.suppress(OSError):
                dest.with_name(jobs_module.TOOLPATH_FAILED).touch()
            return
        log.info("job %d: toolpaths kept", job_id)

    async def _keep_sliced(self, slicer: Slicer, job_id: int, outcome: SliceOutcome) -> None:
        """Fetch the freshly sliced file into the print cache while the PC is awake, so a start
        never wakes it (spec 14.3). Never raises: without the copy the start fetches as before."""
        if not outcome.file or not outcome.sha256:
            return
        cache = Path(self._settings.data_dir) / PRINT_CACHE_DIR
        path = cache / outcome.file
        try:
            path.unlink(missing_ok=True)  # an older slice under this name is no copy of this one
            cache.mkdir(parents=True, exist_ok=True)
            got = await slicer.fetch_file(outcome.file, path)
            if got != outcome.sha256:
                log.warning("job %d: the kept sliced file differs from the slice result, dropped", job_id)
                path.unlink(missing_ok=True)
                return
        except Exception as exc:  # noqa: BLE001 - the slice is done, the copy is a bonus
            log.warning("job %d: the sliced file was not kept on the server: %s", job_id, type(exc).__name__)
            return
        self._prune_print_cache(path)
        log.info("job %d: sliced file kept on the server", job_id)

    async def _ready_to_slice(self, job: Job, plan: SlicePlan) -> bytes:
        """The job's checked 3MF, once the PC is awake. ``_SliceFailed`` otherwise."""
        slicer = self._require_slicer()
        data = await asyncio.to_thread(self._stored_file, job)
        problem = _preset_problem(plan)
        if problem is not None:
            raise _SliceFailed(*problem)
        try:
            awake = await (self._waker.wake_and_wait(WAKE_BUDGET_S) if self._waker else slicer.health())
        except WakeError as exc:
            raise _SliceFailed(str(exc), _WAKE_TEXTS.get(exc.kind, "ПК не удалось разбудить")) from None
        if not awake:
            raise _SliceFailed(
                "the PC did not wake within 2 minutes", "ПК не проснулся за 2 минуты, нарезка не запускалась"
            )
        return data

    async def _slice_once(self, job: Job, plan: SlicePlan, slicer: Slicer, data: bytes) -> SliceOutcome:
        """One ``/slice`` with ``plan.settings`` and the role plan's overrides and directive (one
        retry when the agent is busy): an ``ok`` outcome with a file, else ``_SliceFailed``."""
        role_plan = plan.role_plan
        request = SliceRequest(
            job_id=job.id,
            name=slug(job.name),
            kit=plan.manifest.kind == "kit",
            plates=tuple(p.index for p in plan.manifest.plates) if plan.manifest.kind == "kit" else (1,),
            nozzle=plan.nozzle,
            process_set=PROCESS_SET,
            filament=plan.filament,
            plate_type=plan.plate_type,
            overrides={**plan.settings, **role_plan.overrides} if role_plan is not None else plan.settings,
            filaments=plan.presets,
            colors=plan.colors,
            filament_overrides=tuple(None if r is None else r.overrides() for r in plan.resolutions),
            filament_names=tuple(None if r is None else r.preset_name for r in plan.resolutions),
            compile=role_plan.directive if role_plan is not None else None,
            # A part with copies: cad-workshop placed an object per copy, Studio must not rearrange them.
            arrange=False if plan.manifest.kind == "part" and plan.manifest.copies > 1 else None,
        )
        request = self._run_request(job, plan, request)
        log.info("job %d: slicing as %s", job.id, request.out_file)
        outcome = await slicer.slice(request, data)
        if outcome.status == "busy":
            log.info("job %d: slice-agent busy, one retry in %.0f s", job.id, BUSY_RETRY_S)
            await self._sleep(BUSY_RETRY_S)
            outcome = await slicer.slice(request, data)
        if outcome.status == "busy" and outcome.detail == SLICED_FILE_HELD:
            raise _SliceFailed(
                "the job's earlier sliced file is still being downloaded from the PC",
                "прошлый нарезанный файл этого задания ещё забирается с ПК, попробуй через минуту",
            )
        if outcome.status == "busy":
            raise _SliceFailed(
                "slice-agent is busy with another slice", "слайсер на ПК занят другой нарезкой, попробуй позже"
            )
        if outcome.status == "unreachable":
            raise _SliceFailed(f"slice-agent did not answer ({outcome.detail})", "слайсер на ПК не ответил")
        if outcome.status != "ok" or not outcome.file:
            detail = outcome.detail or "slice failed"
            if plan.presets and re.search(r"unknown job field: (?:colors|filaments)", detail):
                raise _SliceFailed(detail, OLD_AGENT_TEXT)
            if request.has_copy and re.search(r"unknown job field: filament_(?:overrides|names)", detail):
                slicer.forget_bases()  # asked again once the agent is updated
                raise _SliceFailed(detail, OLD_AGENT_KB_TEXT)
            if request.compile is not None and re.search(r"unknown job field: compile\b", detail):
                raise _SliceFailed(detail, OLD_AGENT_COMPILE_TEXT)
            if request.layer_temps and re.search(r"unknown job field: layer_temps", detail):
                raise _SliceFailed(detail, OLD_AGENT_LAYERS_TEXT)
            if request.arrange is not None and re.search(r"unknown job field: arrange", detail):
                raise _SliceFailed(detail, OLD_AGENT_COPIES_TEXT)
            if plan.manifest.copies > 1 and re.search(r"more than one object", detail):
                raise _SliceFailed(detail, OLD_AGENT_COPIES_TEXT)
            # An agent older than the role keys refuses them as overrides, with or without a directive.
            unknown = re.search(r"unknown override: (\w+)", detail)
            if role_plan is not None and unknown and unknown.group(1) in role_plan.overrides:
                raise _SliceFailed(detail, OLD_AGENT_COMPILE_TEXT)
            if request.has_copy and re.search(r"unknown filament", detail):
                slicer.forget_bases()  # the cached list named a base the agent no longer resolves
            raise _SliceFailed(detail, md_literal(detail))
        return outcome

    def _stored_file(self, job: Job) -> bytes:
        """The job's 3MF, checked again: the intake does not fsync before the rename."""
        try:
            manifest = jobs_module.load_job_manifest(self._settings, job)
            data = (jobs_module.job_dir(self._settings, job.id) / manifest.file).read_bytes()
            if manifest.file_sha256 != job.file_sha256:
                raise ManifestError("the stored manifest changed")
            verify_file(manifest, data)
        except (OSError, ManifestError):
            log.warning("job %d: stored file does not match its manifest", job.id)
            raise _SliceFailed(
                "stored file is damaged, upload again", "файл задания повреждён, загрузи его заново"
            ) from None
        return data

    async def _finish(self, job: Job, plan: SlicePlan, outcome: SliceOutcome) -> None:
        assert self._slicer is not None and outcome.file
        now = self._clock()
        plates = [dict(p) for p in outcome.plates]
        costs = [self._predict(sum(p["grams"].values()), p["minutes"], plan.spool, plan.material) for p in plates]
        first = min(p["index"] for p in plates)
        try:
            png = await self._slicer.fetch_png(outcome.file, first)
        except Exception:
            log.exception("job %d: plate picture failed, sending the text alone", job.id)
            png = None
        compiler = self._compiler_record(job, plan)
        text = render_sliced(
            job,
            plates,
            costs,
            settings=plan.settings,
            slot_choice=plan.choice,
            plate_type=plan.plate_type,
            symbol=self._store.currency()[1],
            lint=outcome.lint,
            compiler=compiler,
        )
        broken = goal_warning(plan.goal[0], plan.settings)
        if broken:
            text = f"{text}\n{broken}"
        buttons = print_buttons(job.id)
        offer = _small_offer(job, plan.manifest, outcome.lint)
        if offer is not None:
            tower = _known_height(self._settings, job, plan.manifest) > 0  # a tower needs the part's height
            text = f"{text}\n{small_part_line(offer, tower=tower)}"
            buttons += small_part_buttons(job.id, tower=tower)
        elif _small_choice(job) != Small():
            buttons += single_part_buttons(job.id)
        choice = plan.choice
        result = {
            "plates": plates,
            "costs": [_cost_json(p["index"], c) for p, c in zip(plates, costs, strict=True)],
            "slot": {
                "ams": choice.ams,
                "slot": choice.slot,
                "spool_id": choice.spool_id,
                "tray_type": choice.tray_type,
                "color": plan.color,
                "warning": choice.warning,
            },
            **_slots_record(plan),
            "material": plan.material,
            "plate_type": plan.plate_type,
            "nozzle": plan.nozzle,
            "process_set": PROCESS_SET,
            "named_set": plan.named_set,
            "filament": plan.filament,
            "filament_presets": _presets_record(plan),
            "lint": outcome.lint,  # None: an older agent or nothing usable
            "compiler": compiler,  # None: the part compiler does not concern this job
            "slicer_version": outcome.slicer_version,
            "file_sha256": outcome.sha256,  # None from an older agent: the print asks for a re-slice
            "sliced_at": now.astimezone(UTC).isoformat(),
        }
        key = _job_key(job.id, "sliced")
        # A photo caption holds 1024 characters: a longer summary follows its picture.
        # Counted as sent: the client turns each newline into a blank line.
        split = png is not None and _caption_len(paragraphs(text)) > CAPTION_MAX
        picture_key = _job_key(job.id, "picture") if split else key
        folder = self._attachments_dir(notify_dedupe(picture_key)) if png else None
        try:
            if folder is not None and png is not None:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"plate-{first}.png").write_bytes(png)
                kept = jobs_module.job_dir(self._settings, job.id)  # the Mini App shows it later (/v1/jobs/<id>/plates/<n>.png)
                kept.mkdir(parents=True, exist_ok=True)
                (kept / f"plate-{first}.png").write_bytes(png)
            with self._store.transaction():
                done = self._store.transition_job(
                    job.id,
                    ("slicing",),
                    status="sliced",
                    settings_json=json.dumps(plan.settings),
                    result_json=json.dumps(result, ensure_ascii=False),
                    sliced_file=outcome.file,
                    error=None,
                )
                if not done:
                    raise RuntimeError(f"job {job.id} left the slicing status")
                if split:
                    caption = f"{job_name(job.name)}: пластина {first}"
                    self._enqueue(SLICED_KIND, caption, picture_key)
                    self._enqueue(SLICED_TEXT_KIND, text, key, buttons=buttons)
                else:
                    self._enqueue(SLICED_KIND, text, key, buttons=buttons)
        except BaseException:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        log.info("job %d sliced: %s", job.id, outcome.file)

    def _fail_job(self, job: Job, error: str, text: str, **fields: Any) -> None:
        """``slicing`` -> ``slice_failed`` with ``error`` (and ``fields``), and tell the owner ``text``."""
        try:
            with self._store.transaction():
                if self._store.transition_job(
                    job.id, ("slicing",), status="slice_failed", error=error, **fields
                ):
                    self._enqueue(
                        "job_failed",
                        f"❌ Нарезка «{job_name(job.name)}» не удалась: {text}",
                        _job_key(job.id, "failed"),
                    )
        except Exception:
            log.exception("marking job %d failed did not work", job.id)

    def _fail_interrupted_runs(self) -> None:
        """Calibration runs left ``building`` by a stop: their background task went with it."""
        for run_id in self.runs.fail_interrupted():
            log.warning("calibration run %d failed: interrupted by a service stop", run_id)

    # -- calibration runs (filament KB stage 5B) ---------------------------------------------------

    def start_calibration_run(self, kind: str, slot: int, **kw: Any) -> Any:
        """Start a calibration run for the spool in ``slot`` (``RunDriver.start``)."""
        return self.runs.start(kind, slot, **kw)

    def cancel_calibration_run(self, run_id: int) -> Any:
        return self.runs.cancel(run_id)

    def _run_pin(self, job: Job, explicit: Mapping | None, goal: object, slot: int | None) -> Any:
        """The open or closed run a job belongs to (its slice is pinned), None for any other job.
        ``ValueError`` when the caller asks a run job for settings, a goal or another slot."""
        found = self._store.run_for_job(job.id)
        if found is None:
            return None
        run = found[0]
        if explicit or goal is not None or _explicit(job):
            raise ValueError(RUN_JOB_FIXED)
        if slot is not None and slot != run.slot:
            raise ValueError(f"задание калибровочного прогона #{run.id} печатается из слота {run.slot}")
        return run

    def _refuse_run_job(self, job: Job) -> None:
        found = self._store.run_for_job(job.id)
        if found is not None:
            raise ValueError(f"{RUN_JOB_FIXED}: прогон #{found[0].id}, без оценки и вариантов")

    def _run_request(self, job: Job, plan: SlicePlan, request: SliceRequest) -> SliceRequest:
        """A run job's slice: the value under test as a filament override on the resolved preset (named
        `<preset> cal<run>`), a tower's per-layer temperatures. A fit coupon slices as it is."""
        found = self._store.run_for_job(job.id)
        if found is None:
            return request
        run, value = found
        values: dict[str, float | int] = {}
        layers: tuple[tuple[float, int], ...] = ()
        if run.kind == "retraction" and value is not None:
            values = {run.variable: int(value) if run.variable == "filament_retraction_speed" else value}
        elif run.kind == "temp_tower" and plan.manifest.calibration is not None:
            first, layers = tower_job_temps(plan.manifest.calibration)
            values = {"nozzle_temperature": first, "nozzle_temperature_initial_layer": first}
        if not values:
            return request
        res = plan.resolutions[0] if plan.resolutions else None
        overrides = {**(res.overrides() if res is not None else {}), **values}
        name = f"{res.preset_name} cal{run.id}" if res is not None else None
        return replace(request, filament_overrides=(overrides,), filament_names=(name,), layer_temps=layers)

    def _fail_interrupted_jobs(self) -> None:
        """Jobs left ``slicing`` by a stop that could not mark them: no slice runs for them now."""
        for job in self._store.jobs_with_status("slicing"):
            fields: dict[str, Any] = {}
            marker = _eval_marker(job)
            if marker is not None:  # an evaluation _recover_evaluations could not give back
                previous = marker.get("previous") if isinstance(marker.get("previous"), str) else None
                fields["variants_json"] = _failed_record(previous, EVAL_INTERRUPTED_ERROR, self._clock())
            self._fail_job(job, "interrupted by a service restart", "прервано перезапуском сервиса", **fields)

    async def _on_slot_press(self, press: Press) -> None:
        """``job:<id>:slot:<n>``: store the slot and edit the proposal in place with it chosen.

        A slot that cannot be printed from is answered with a new message and nothing
        changes. While the job is slicing the press is answered like the slice button.
        """
        parsed = _slot_press(press.button_id)
        assert parsed is not None
        job_id, number = parsed
        job = self._store.job(job_id)
        if job is None:
            log.warning("slot press for unknown job %d ignored", job_id)
            return
        name = job_name(job.name)
        if job.status == "slicing":
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        try:
            plan = self._plan(job, None, DEFAULT_NAMED_SET, number)
        except SlotUnusable:
            self._enqueue("job_slot", SLOT_UNUSABLE_TEXT.format(n=number), _job_key(job.id, "slot"))
            return
        except ValueError as exc:
            log.warning("job %d: slot press refused: %s", job.id, exc)
            text = f"Не получилось выбрать слот для «{name}»: {md_literal(str(exc))}"
            self._enqueue("job_slot", text, _job_key(job.id, "slot"))
            return
        # A slice claimed in the meantime keeps its own plan: the slot is not changed under it.
        if not self._store.transition_job(job.id, CLAIMABLE, slot=number):
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        text, buttons = self._proposal(self._job(job.id), plan)
        if not await self._notifier.edit(press.message_id, text, buttons):
            log.warning("job %d: editing the proposal failed, sending it again", job.id)
            self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)

    async def _on_fpick_press(self, press: Press) -> None:
        """``job:<id>:fpick:<n>``: send the slot rows for filament ``n`` of a multi-colour job."""
        parsed = _fpick_press(press.button_id)
        assert parsed is not None
        job_id, index = parsed
        job = self._store.job(job_id)
        if job is None:
            log.warning("filament press for unknown job %d ignored", job_id)
            return
        try:
            plan = self._plan(job, None, DEFAULT_NAMED_SET)
        except ValueError as exc:
            log.warning("job %d: filament press refused: %s", job.id, exc)
            self._colour_refused(job, index, str(exc))
            return
        choice = plan.choices.get(index)
        if choice is None:
            text = f"Цвет {index} в «{job_name(job.name)}» не печатается: выбирать для него слот не нужно"
            self._enqueue("job_slot", text, _job_key(job.id, f"fpick:{index}"))
            return
        chosen = slot_number(choice.ams, choice.slot) if choice.ams is not None and choice.slot is not None else None
        colour = next((f.color for f in used_filaments(plan.manifest) if f.index == index), "?")
        text = f"🎨 Цвет {index} ({md_literal(colour)}) для «{job_name(job.name)}»: из какого слота печатать?"
        buttons = filament_slot_buttons(job.id, index, plan.usable, chosen)
        self._enqueue("job_slot", text, _job_key(job.id, f"fpick:{index}"), buttons=buttons)

    def _colour_refused(self, job: Job, index: int, reason: str) -> None:
        """Tell the owner a «Цвет N» press did nothing, as the single slot press does."""
        text = f"Не получилось выбрать слот для цвета {index} в «{job_name(job.name)}»: {md_literal(reason)}"
        self._enqueue("job_slot", text, _job_key(job.id, f"fpick:{index}"))

    async def _on_fslot_press(self, press: Press) -> None:
        """``job:<id>:fslot:<n>:<slot>``: store the slot of filament ``n`` and send the proposal again."""
        parsed = _fslot_press(press.button_id)
        assert parsed is not None
        job_id, index, number = parsed
        job = self._store.job(job_id)
        if job is None:
            log.warning("filament slot press for unknown job %d ignored", job_id)
            return
        if job.status == "slicing":
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        try:
            plan = self._plan(job, None, DEFAULT_NAMED_SET, slots={index: number})
        except SlotUnusable:
            self._enqueue("job_slot", SLOT_UNUSABLE_TEXT.format(n=number), _job_key(job.id, "slot"))
            return
        except ValueError as exc:
            log.warning("job %d: filament slot press refused: %s", job.id, exc)
            self._colour_refused(job, index, str(exc))
            return
        merged = _merged_slots(job, {index: number}) or {}
        if not self._store.transition_job(job.id, CLAIMABLE, slots_json=slots_to_json(merged)):
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        await self._notifier.edit(press.message_id, f"✅ Цвет {index}: {slot_words(number)['nom']}")
        text, buttons = self._proposal(self._job(job.id), plan)
        self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)

    async def _on_goal_press(self, press: Press) -> None:
        """``job:<id>:goal:<key>``: store the owner's goal and edit the proposal in place.

        The goal's base point replaces the settings shown, a chosen variant is dropped.
        Nothing is sliced and the PC is not woken. While the job is slicing the press is
        answered like the slice button and nothing changes.
        """
        parsed = _goal_press(press.button_id)
        assert parsed is not None
        job_id, key = parsed
        job = self._store.job(job_id)
        if job is None:
            log.warning("goal press for unknown job %d ignored", job_id)
            return
        name = job_name(job.name)
        if job.status == "slicing":
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        try:
            plan = self._plan(job, None, DEFAULT_NAMED_SET, None, (key, None))
        except ValueError as exc:  # SlotUnusable too: the stored slot was emptied since
            log.warning("job %d: goal press refused: %s", job.id, exc)
            text = f"Не получилось выбрать цель для «{name}»: {md_literal(str(exc))}"
            self._enqueue("job_goal", text, _job_key(job.id, "goal"))
            return
        chosen = _chosen_fields(None, (key, None))
        # A slice claimed in the meantime keeps its own plan: the goal is not changed under it.
        if not self._store.transition_job(job.id, CLAIMABLE, **chosen):
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        text, buttons = self._proposal(self._job(job.id), plan)
        if not await self._notifier.edit(press.message_id, text, buttons):
            log.warning("job %d: editing the proposal failed, sending it again", job.id)
            self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)

    def _on_job_press(self, press: Press) -> str | None:
        """``job:<id>:slice`` starts the slice once, ``job:<id>:change`` asks for the changes.

        ``job:<id>:copies:<n>`` and ``job:<id>:tower`` (the small-part offer) store the owner's choice
        with the job and slice it again with it, ``job:<id>:single`` clears that choice and slices one
        part again (ignored when no choice is stored)."""
        _kind, _sep, rest = press.button_id.partition(":")
        raw_id, sep, action = rest.partition(":")
        small = _small_press(action)
        if not sep or (action not in ("slice", "change") and small is None):
            return None
        try:
            job_id = int(raw_id)
        except ValueError:
            return None
        job = self._store.job(job_id)
        if job is None:
            log.warning("job press for unknown job %d ignored", job_id)
            return None
        if action == "change":
            return CHANGE_TEXT
        if action == "single" and _small_choice(job) == Small():
            return None
        name = job_name(job.name)
        if job.status == "slicing":
            return self._busy_text(job)
        try:
            self.start_slice(job.id, small=small)
        except JobBusy:
            return self._busy_text(job)
        except ValueError as exc:
            log.warning("job %d: slice press refused: %s", job.id, exc)
            return f"Не получилось начать нарезку «{name}»: {md_literal(str(exc))}"
        except Exception:
            log.exception("job %d: slice press failed", job.id)
            return f"Не получилось начать нарезку «{name}»: внутренняя ошибка сервиса"
        if small is not None:
            if small == Small():
                what = "одна деталь, без копий и башни"
            elif small.copies > 1:
                what = f"{small.copies} копии на пластине"
            else:
                what = "башня для охлаждения"
            return f"✂️ Режу «{name}» заново: {what}. Пришлю результат"
        return f"✂️ Режу «{name}», пришлю результат"

    # -- jobs: the evaluation run («Подобрать») ------------------------------------

    def _busy_text(self, job: Job) -> str:
        """The answer to a press on a job that is being sliced or evaluated."""
        name = job_name(job.name)
        if job.id in self._evaluating or _eval_marker(job) is not None:
            return f"Уже подбираю варианты для «{name}»"
        return f"Уже режу «{name}»"

    async def evaluate(
        self, job_id: int, goal: object = None, explicit: Mapping | None = None, *, roles: bool | None = None
    ) -> str:
        """``start_evaluate`` and wait for the run: returns the proposal text.

        Raises what ``start_evaluate`` raises, and ``EvaluationFailed`` when the baseline did
        not slice (the owner is told, nothing is stored). A cancelled caller never
        interrupts the run.
        """
        text, error = await asyncio.shield(self.start_evaluate(job_id, goal, explicit, roles=roles))
        if error is not None:
            raise EvaluationFailed(error)
        assert text is not None
        return text

    def start_evaluate(
        self,
        job_id: int,
        goal: object = None,
        explicit: Mapping | None = None,
        slot: int | None = None,
        *,
        roles: bool | None = None,
    ) -> asyncio.Task:
        """Claim the job and run its evaluation in the background. The task gives
        (proposal text, None) or (None, the English reason of a failed run).

        ``goal`` is the owner's goal and ``explicit`` the owner's settings, both stored with
        the job first. Wakes the PC once and slices, one at a time: the balanced baseline
        (the job with the balanced base point and the explicit settings, the ratio limits
        and «прочность N×» compare with it), then the goal's grid over the goal's settings,
        its base point among them, at most 6 in all. The winner becomes the job's ``variant``
        layer. A ``sliced`` job loses its result (ruling R5: the PC file is overwritten) and
        its pending start confirmations expire. Raises ``KeyError`` (unknown job),
        ``ValueError`` (a kit, an unknown goal, settings that do not resolve) or ``JobBusy``
        (slicing or evaluating already) before anything changes. ``roles`` (as in ``slice_job``) is
        stored with the job first: with the part's roles on, each variant slices with its own role
        plan and the grid drops ironing a part without a cosmetic flat top does not need.
        """
        run = self._claim_eval(job_id, goal, None, explicit, slot, roles)
        return self._spawn_eval(run)

    def _spawn_eval(self, run: _EvalRun) -> asyncio.Task:
        task = asyncio.create_task(self._run_eval(run), name=f"bambu-eval-{run.job.id}")
        self._slice_tasks.add(task)
        task.add_done_callback(self._slice_tasks.discard)
        return task

    def _claim_eval(
        self, job_id: int, goal: object, message_id: str | None, explicit: Mapping | None = None,
        slot: int | None = None, roles: bool | None = None,
    ) -> _EvalRun:
        owner_goal = parse_goal(goal) if goal is not None else None
        job = self._job(job_id)
        self._refuse_run_job(job)
        if job.kind != "part":
            raise ValueError(f"job {job.id} is a kit: the evaluation runs for parts only")
        if job.status not in CLAIMABLE:
            raise JobBusy(f"job {job.id} is being sliced or evaluated already")
        compile_fields = _compile_fields(job, None, roles, self._settings)
        job = replace(job, **compile_fields)  # the plans and the variants read the choice from the job
        fixed = {**_explicit(job), **(explicit or {})}
        before_text, before_buttons = self._proposal(job, self._plan(job, None, DEFAULT_NAMED_SET))
        plan = self._plan(job, fixed, DEFAULT_NAMED_SET, slot, owner_goal, use_variant=False)
        balanced = self._plan(
            job, fixed, DEFAULT_NAMED_SET, slot, owner_goal, use_variant=False, base_goal=DEFAULT_GOAL
        )
        primary, nozzle = plan.goal[0], plan.nozzle
        # The part's locked layer holds in every variant, as the owner's words do (but is not stored as theirs).
        held = {**layer_lock(plan.manifest), **fixed}
        facts = self._role_facts(job, plan.manifest)
        settings = candidates(
            primary, held, plan.settings, plan.manifest.checks, nozzle, baseline=balanced.settings, facts=facts
        )
        try:
            target = base_variant(primary, held, plan.settings, nozzle)
        except ValueError:
            target = None
        base_index = settings.index(target) if target in settings else None
        prev_status = "new" if job.status == "sliced" else job.status
        marker = {
            "state": "running",
            "prev_status": prev_status,
            "message_id": message_id,
            "before_text": before_text,
            "before_buttons": _rows_json(before_buttons),
            # A new goal drops the old evaluation, as a goal press does.
            "previous": None if owner_goal is not None else job.variants_json,
        }
        fields: dict[str, Any] = {
            **_chosen_fields(slot, owner_goal),  # the tab's slot: stored only when the run is claimed
            "status": "slicing",  # the busy guard of slicing: presses and tools wait for the run
            "variants_json": json.dumps(marker, ensure_ascii=False),
            "error": None,
            **compile_fields,
        }
        if explicit:
            fields["explicit_json"] = json.dumps(fixed)
        if job.status == "sliced":
            # Ruling R5: every variant is sliced to the job's one PC file name, so the old
            # result no longer matches the file on the PC.
            fields.update(result_json=None, sliced_file=None)
        with self._store.transaction():
            if not self._store.transition_job(job.id, (job.status,), **fields):
                raise JobBusy(f"job {job.id} is being sliced or evaluated already")
            expired = self._store.expire_pending_confirmations(job.id, "start", REEVALUATED_OUTCOME)
        if expired:
            log.info("job %d: %d pending start confirmations expired by the evaluation", job.id, expired)
        self._evaluating.add(job.id)
        return _EvalRun(
            job, plan, prev_status, settings, before_text, before_buttons, message_id,
            marker["previous"], fixed, base_index,
        )

    async def _run_eval(self, run: _EvalRun) -> tuple[str | None, str | None]:
        """(proposal text, None) or (None, the English reason). Never raises but on cancel.

        A cancel (the service stops) leaves the job ``slicing`` with its running marker: the
        next start gives it back (``_recover_evaluations``).
        """
        job = run.job
        try:
            try:
                entries = await self._slice_variants(run)
                data = self._eval_commit(run, entries)
            except _SliceFailed as exc:
                log.warning("job %d: evaluation failed: %s", job.id, exc.error)
                await self._eval_failed(run, exc.text, exc.error)
                return None, exc.error
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("evaluating job %d failed", job.id)
                await self._eval_failed(run, INTERNAL_TEXT, "internal error in the service")
                return None, "internal error in the service"
            # Stored: whatever happens to the message now, the run did not fail.
            return await self._eval_announce(run, data), None
        finally:
            self._evaluating.discard(job.id)
            self._eval_progress.pop(job.id, None)

    async def _slice_variants(self, run: _EvalRun) -> list[dict[str, Any]]:
        """Slice the run's settings in order. A failed baseline raises ``_SliceFailed``."""
        job, plan = run.job, run.plan
        slicer = self._require_slicer()
        data = await self._ready_to_slice(job, plan)
        plan = await self._with_bases(plan, slicer)
        entries: list[dict[str, Any]] = []
        progress = {"done": 0, "total": len(run.settings), "variants": []}
        self._eval_progress[job.id] = progress
        for n, settings in enumerate(run.settings, 1):
            progress["done"] = n - 1
            if entries:
                progress["variants"] = [_progress_entry(e) for e in entries]
            variant_plan = replace(plan, settings=settings, role_plan=self._variant_role_plan(job, plan, settings, n))
            try:
                outcome = await self._slice_once(job, variant_plan, slicer, data)
            except _SliceFailed as exc:
                if n == 1:
                    raise
                log.info("job %d: variant %d not sliced: %s", job.id, n, exc.error)
                entries.append({"n": n, "status": "failed", "settings": settings, "error": exc.error})
                continue
            entries.append(self._variant_entry(n, settings, plan, outcome))
        return entries

    def _variant_role_plan(
        self, job: Job, plan: SlicePlan, settings: Mapping[str, object], n: int
    ) -> RolePlan | None:
        """The role plan of variant ``n`` of an evaluation run (the run's plan made for ``settings``).

        The variant's own keys (those it sets apart from the goal's settings) join the run's fixed
        keys, so a role never replaces what the grid tries. The baseline (``n`` 1) is the balanced
        slice: balanced role settings, the goal's for the rest. None as in ``_role_plan``.
        """
        own = {k for k, v in settings.items() if k not in plan.settings or plan.settings[k] != v}
        goal = DEFAULT_GOAL if n == 1 else plan.goal[0]
        return self._role_plan(job, plan.manifest, settings, {*plan.fixed, *own}, goal)

    def _role_facts(self, job: Job, manifest: Manifest) -> rolemap.RoleFacts | None:
        """The part's role facts when a slice applies its roles, else None (a kit, a readymade part,
        roles off, a role map that does not load)."""
        if manifest.kind == "kit" or manifest.roles is None or not roles_on(job, self._settings):
            return None
        loaded = rolemap.load(jobs_module.job_dir(self._settings, job.id))
        return loaded[1] if loaded is not None else None

    def _variant_entry(self, n: int, settings: dict, plan: SlicePlan, outcome: SliceOutcome) -> dict[str, Any]:
        plates = [dict(p) for p in outcome.plates]
        costs = [self._predict(sum(p["grams"].values()), p["minutes"], plan.spool, plan.material) for p in plates]
        cost = sum_costs(costs)
        pattern = settings.get("sparse_infill_pattern")
        strength = strength_proxy(plates[0].get("features"), pattern if isinstance(pattern, str) else None)
        return {
            "n": n,
            "status": "ok",
            "settings": settings,
            "minutes": sum(p["minutes"] for p in plates),
            "grams": sum(sum(p["grams"].values()) for p in plates),
            "cost": cost.total.amount if isinstance(cost, CostBreakdown) else None,
            "currency": cost.currency if isinstance(cost, CostBreakdown) else cost.expected,
            "strength": strength,
        }

    def _eval_commit(self, run: _EvalRun, entries: list[dict[str, Any]]) -> dict[str, Any]:
        """Score the run, store it with the winner as the job's variant, give the job back."""
        job, plan = run.job, run.plan
        primary = plan.goal[0]
        metrics = [
            VariantMetrics(
                settings=e["settings"],
                minutes=e.get("minutes"),
                grams=e.get("grams"),
                cost=e.get("cost"),
                strength=e.get("strength"),
                ok=e["status"] == "ok",
            )
            for e in entries
        ]
        ranking = score(metrics, (primary, plan.goal[1]), fixed=set(run.explicit), base_index=run.base_index)
        winner = entries[ranking[0] if ranking else 0]
        strength_unknown = (
            GOALS[primary].score[0] == "strength"
            and first_metric_unknown(metrics, primary)
            and bool(ranking)
            and ranking[0] == run.base_index
        )
        base_strength = entries[0].get("strength")
        for e in entries:
            s = e.get("strength")
            e["strength_ratio"] = s / base_strength if s is not None and base_strength else None
        data = {
            "state": "done",
            "goal": [primary, plan.goal[1]],
            "chosen": winner["n"],
            "strength_unknown": strength_unknown,
            "variants": entries,
        }
        done = self._store.transition_job(
            job.id,
            ("slicing",),
            status=run.prev_status,
            variant_json=json.dumps(winner["settings"]),
            variants_json=json.dumps(data, ensure_ascii=False),
        )
        if not done:
            raise RuntimeError(f"job {job.id} left the slicing status during its evaluation")
        log.info("job %d evaluated: %d variants, variant %d chosen", job.id, len(entries), winner["n"])
        return data

    async def _eval_announce(self, run: _EvalRun, data: dict[str, Any]) -> str:
        """The proposal with the table: the pressed message edited, else a new message. Never raises."""
        job = run.job
        buttons: list[list[Button]] | None = None
        try:
            fresh = self._job(job.id)
            text, buttons = self._proposal(fresh, self._plan(fresh, None, DEFAULT_NAMED_SET))
        except Exception:
            log.exception("job %d: the proposal after the evaluation failed, sending the table alone", job.id)
            code, symbol = self._store.currency()
            text = "\n".join([
                job_name(job.name),
                *render_variants(data["variants"], data["chosen"], symbol, code=code,
                                 strength_unknown=data["strength_unknown"]),
            ])
        edited = False
        if run.message_id is not None:
            try:
                edited = await self._notifier.edit(run.message_id, text, buttons)
            except Exception:
                log.exception("job %d: editing the proposal after the evaluation raised", job.id)
        if not edited:
            try:
                self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)
            except Exception:
                log.exception("job %d: queueing the proposal after the evaluation failed", job.id)
        return text

    async def _eval_failed(self, run: _EvalRun, reason: str, error: str) -> None:
        """The job back to its status with the run recorded as ``failed`` (``error`` English, for
        job_status), the owner told why (``reason``) and the proposal edited back."""
        job = run.job
        try:
            with self._store.transaction():
                self._store.transition_job(
                    job.id,
                    ("slicing",),
                    status=run.prev_status,
                    variants_json=_failed_record(run.previous, error, self._clock()),
                    error=error,
                )
                self._enqueue(
                    "job_failed",
                    f"❌ Подбор вариантов для «{job_name(job.name)}» не удался: {reason}",
                    _job_key(job.id, "eval-failed"),
                )
        except Exception:
            log.exception("job %d: recording a failed evaluation did not work", job.id)
            return
        if run.message_id is not None:
            await self._restore_proposal(job.id, run.message_id, run.before_text, run.before_buttons)

    async def _restore_proposal(
        self, job_id: int, message_id: str | None, before_text: str, before_buttons: list[list[Button]] | None
    ) -> None:
        """Edit the pressed proposal back after a run, rendered from the job as it is now (its
        goal, no minutes of a slice ruling R5 cleared). ``before_text`` when that cannot be
        rendered or the slots are not known yet. A new message when the edit fails. Never raises.
        """
        try:
            text, buttons = before_text, before_buttons
            if self._state.trays:
                try:
                    fresh = self._job(job_id)
                    text, buttons = self._proposal(fresh, self._plan(fresh, None, DEFAULT_NAMED_SET))
                except Exception:
                    log.exception("job %d: rendering the proposal after a run failed, the old text goes back", job_id)
            edited = False
            if message_id is not None:
                try:
                    edited = await self._notifier.edit(message_id, text, buttons)
                except Exception:
                    log.exception("job %d: editing the proposal back raised", job_id)
            if not edited:
                self._enqueue("job_proposal", text, _job_key(job_id, "proposal"), buttons=buttons)
        except Exception:
            log.exception("job %d: restoring the proposal failed", job_id)

    async def _recover_evaluations(self) -> None:
        """Runs a stop or crash cut off: each job back to its status with the run recorded as
        ``failed``, and the owner told to press «Подобрать» again. Before ``_fail_interrupted_jobs``,
        which marks a job this could not give back. One job's failure never stops the others.
        The proposals are edited back once the printer reports its slots (``_restore_later``).
        """
        for job in self._store.jobs_with_status("slicing"):
            if _eval_marker(job) is None:
                continue
            try:
                self._recover_evaluation(job)
            except Exception:
                log.exception("job %d: giving back an interrupted evaluation failed", job.id)

    def _recover_evaluation(self, job: Job) -> None:
        marker = _eval_marker(job)
        assert marker is not None
        prev = marker.get("prev_status") if marker.get("prev_status") in CLAIMABLE else "new"
        previous = marker.get("previous") if isinstance(marker.get("previous"), str) else None
        with self._store.transaction():
            if not self._store.transition_job(
                job.id,
                ("slicing",),
                status=prev,
                variants_json=_failed_record(previous, EVAL_INTERRUPTED_ERROR, self._clock()),
                error=EVAL_INTERRUPTED_ERROR,
            ):
                return
            self._enqueue(
                "job_eval_interrupted",
                EVAL_INTERRUPTED_TEXT.format(name=job_name(job.name)),
                _job_key(job.id, "eval-interrupted"),
            )
        log.info("job %d: an evaluation cut off by a restart was given back", job.id)
        text = marker.get("before_text")
        if not isinstance(text, str) or not text:
            return
        try:
            buttons = _rows_buttons(marker.get("before_buttons"))
        except (KeyError, TypeError):
            buttons = None
        message_id = marker.get("message_id") if isinstance(marker.get("message_id"), str) else None
        task = asyncio.create_task(self._restore_later(job.id, message_id, text, buttons), name="bambu-eval-restore")
        self._press_tasks.add(task)
        task.add_done_callback(self._press_tasks.discard)

    async def _restore_later(
        self, job_id: int, message_id: str | None, before_text: str, before_buttons: list[list[Button]] | None
    ) -> None:
        """At start-up the slots are unknown until the printer reports: wait for that (at most
        ``restore_wait_s``), then restore the proposal."""
        if not self._state.trays:
            waiter = asyncio.Event()
            self._report_waiters.add(waiter)
            try:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(waiter.wait(), self._restore_wait_s)
            finally:
                self._report_waiters.discard(waiter)
        await self._restore_proposal(job_id, message_id, before_text, before_buttons)

    async def _on_eval_press(self, press: Press) -> None:
        """``job:<id>:eval``: run the evaluation in the background, the proposal says so meanwhile."""
        job_id = _eval_press(press.button_id)
        assert job_id is not None
        job = self._store.job(job_id)
        if job is None:
            log.warning("eval press for unknown job %d ignored", job_id)
            return
        if job.status == "slicing":
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        try:
            run = self._claim_eval(job.id, None, press.message_id)
        except JobBusy:
            await self._notifier.edit(press.message_id, self._busy_text(self._job(job.id)))
            return
        except ValueError as exc:
            log.warning("job %d: eval press refused: %s", job.id, exc)
            text = f"Не получилось подобрать варианты для «{job_name(job.name)}»: {md_literal(str(exc))}"
            self._enqueue("job_eval", text, _job_key(job.id, "eval"))
            return
        await self._notifier.edit(press.message_id, f"{run.before_text}\n{EVALUATING_TEXT}", run.before_buttons)
        self._spawn_eval(run)

    # -- jobs: resetting the owner's explicit settings ---------------------------

    async def reset_settings(self, job_id: int, keys: Sequence[str] | None = None) -> dict[str, object]:
        """Clear the owner's explicit settings (``explicit_json``): all, or only ``keys``.

        Returns the job's settings resolved after the reset. Nothing is sliced and the PC is
        not woken. ``KeyError`` (unknown job), ``JobBusy`` (slicing or evaluating),
        ``ValueError`` when the settings then do not resolve (a stored slot was emptied).
        """
        job = self._job(job_id)
        if job.status not in CLAIMABLE:
            raise JobBusy(f"job {job.id} is being sliced or evaluated already")
        remaining = {} if keys is None else {k: v for k, v in _explicit(job).items() if k not in set(keys)}
        # A slice or a run claimed in the meantime keeps its own plan.
        if not self._store.transition_job(job.id, CLAIMABLE, explicit_json=json.dumps(remaining) if remaining else None):
            raise JobBusy(f"job {job.id} is being sliced or evaluated already")
        return self._plan(self._job(job.id), None, DEFAULT_NAMED_SET).settings

    async def _on_reset_press(self, press: Press) -> None:
        """``job:<id>:reset``: clear the explicit layer and edit the proposal in place. Never slices."""
        job_id = _reset_press(press.button_id)
        assert job_id is not None
        job = self._store.job(job_id)
        if job is None:
            log.warning("reset press for unknown job %d ignored", job_id)
            return
        if job.status == "slicing":
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        if not self._store.transition_job(job.id, CLAIMABLE, explicit_json=None):
            await self._notifier.edit(press.message_id, self._busy_text(self._job(job.id)))
            return
        try:
            fresh = self._job(job.id)
            text, buttons = self._proposal(fresh, self._plan(fresh, None, DEFAULT_NAMED_SET))
        except ValueError as exc:  # SlotUnusable too: the stored slot was emptied since
            log.warning("job %d: the proposal after a reset failed: %s", job.id, exc)
            text = f"Мои настройки для «{job_name(job.name)}» сброшены, но предложение не собралось: {md_literal(str(exc))}"
            self._enqueue("job_reset", text, _job_key(job.id, "reset"))
            return
        if not await self._notifier.edit(press.message_id, text, buttons):
            log.warning("job %d: editing the proposal failed, sending it again", job.id)
            self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)

    async def choose_variant(self, job_id: int, n: int) -> str:
        """Make variant ``n`` of the job's last evaluation its ``variant`` layer and queue the
        proposal. Returns its text. ``KeyError`` (unknown job), ``ValueError`` (no evaluation,
        no such variant or one that failed), ``JobBusy`` (slicing or evaluating)."""
        job = self._job(job_id)
        if job.status not in CLAIMABLE:
            raise JobBusy(f"job {job.id} is being sliced or evaluated already")
        text, buttons = self._choose(job, n)
        self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)
        return text

    def eval_progress(self, job_id: int) -> dict[str, Any] | None:
        """A running evaluation's progress: variants done of the total, the finished ones' time,
        grams and cost. None when none runs. In memory only, as the run itself."""
        progress = self._eval_progress.get(job_id)
        return None if progress is None else {**progress, "variants": list(progress["variants"])}

    def _choose(self, job: Job, n: int) -> tuple[str, list[list[Button]]]:
        self._refuse_run_job(job)
        data = _variants(job)
        if data is None:
            raise ValueError(f"job {job.id} has no evaluation: run evaluate_job first")
        entries = data["variants"]
        if type(n) is not int or not 1 <= n <= len(entries):
            raise ValueError(f"variant {n} is out of range 1..{len(entries)}")
        entry = next(v for v in entries if v["n"] == n)
        if entry.get("status") != "ok" or not isinstance(entry.get("settings"), dict):
            raise ValueError(f"variant {n} failed to slice and cannot be chosen")
        data["chosen"] = n
        fields = {
            "variant_json": json.dumps(entry["settings"]),
            "variants_json": json.dumps(data, ensure_ascii=False),
        }
        # A slice or a run claimed in the meantime keeps its own plan.
        if not self._store.transition_job(job.id, CLAIMABLE, **fields):
            raise JobBusy(f"job {job.id} is being sliced or evaluated already")
        fresh = self._job(job.id)
        return self._proposal(fresh, self._plan(fresh, None, DEFAULT_NAMED_SET))

    async def _on_variant_press(self, press: Press) -> None:
        """``job:<id>:variant:<n>``: choose the variant and edit the proposal in place."""
        parsed = _variant_press(press.button_id)
        assert parsed is not None
        job_id, n = parsed
        job = self._store.job(job_id)
        if job is None:
            log.warning("variant press for unknown job %d ignored", job_id)
            return
        if job.status == "slicing":
            await self._notifier.edit(press.message_id, self._busy_text(job))
            return
        try:
            text, buttons = self._choose(job, n)
        except JobBusy:
            await self._notifier.edit(press.message_id, self._busy_text(self._job(job.id)))
            return
        except ValueError as exc:  # SlotUnusable too: the stored slot was emptied since
            log.warning("job %d: variant press refused: %s", job.id, exc)
            text = f"Не получилось выбрать вариант для «{job_name(job.name)}»: {md_literal(str(exc))}"
            self._enqueue("job_variant", text, _job_key(job.id, "variant"))
            return
        if not await self._notifier.edit(press.message_id, text, buttons):
            log.warning("job %d: editing the proposal failed, sending it again", job.id)
            self._enqueue("job_proposal", text, _job_key(job.id, "proposal"), buttons=buttons)

    # -- printing: prepare, confirm, start (phase 3) ------------------------------

    async def prepare_print(self, job_id: int, plate: int = 1) -> PrepareResult:
        """Check a sliced job against the printer and send the start confirmation to Telegram.

        Wakes the PC, fetches the sliced file into the print cache, runs the pre-flight on a
        fresh report, then stores a single-use confirmation bound to the gate hash and queues
        the message with the start and cancel buttons. Starts nothing: only the owner's press
        on that message does. Raises ``KeyError`` (unknown job), ``ValueError`` (no such
        plate) or ``PrintRefused`` (anything that blocks), and then nothing is stored or sent.
        """
        checked = await self._fetch_and_check(job_id, plate)
        target, info, file_sha = checked.target, checked.info, checked.sha256
        # After the pre-flight (a refused start never touches the camera). Advisory: never raises.
        verdict, frame = await self.check_plate(target.plate_type)
        checked_at = self._clock().timestamp()
        try:
            cost = self._predict(info.grams, info.minutes, target.spool, self._print_material(target, info))
        except Exception:
            log.exception("job %d: the confirmation's cost failed, sent without it", target.job.id)
            cost = None
        text = render_start_confirmation(
            target.job.name,
            plate=plate if target.job.kind == "kit" else None,
            slot_choice=self._label_choice(target),
            minutes=info.minutes,
            grams=info.grams,
            plate_type=target.plate_type,
            warnings=checked.warnings,
            cost=cost,
            symbol=self._store.currency()[1],
            filaments=self._filament_lines(target),
            plate_verdict=verdict,
        )
        try:
            facts = self._start_facts(target, info, cost, plate)
        except Exception:
            log.exception("job %d: the tab's checklist failed, sent without it", target.job.id)
            facts = None
        if facts is not None and verdict is not None:
            facts["plate_check"] = {
                **verdict.to_dict(), "plate_type": target.plate_type, "checked_at": checked_at,
                "frame": frame is not None,
            }
        with self._store.transaction():
            confirmation = self._store.add_confirmation(
                None,
                "start",
                job_id=target.job.id,
                plate=plate,
                gate_hash=self._gate(target, file_sha),
                payload_json=json.dumps(
                    {"file": target.file, "plate": plate, "facts": facts, "warnings": list(checked.warnings)},
                    ensure_ascii=False,
                ),
                now=self._clock().timestamp(),
            )
            if frame is not None:
                self._keep_plate_frame(confirmation.id, f"start|{_id_tag(confirmation.id)}", frame,
                                       telegram=verdict is not None and verdict.status != "empty")
            self._enqueue(
                "print_confirm",
                text,
                f"start|{_id_tag(confirmation.id)}",
                buttons=start_buttons(confirmation.id),
                expires_at=confirmation.expires_at,
                ref=f"confirm:{confirmation.id}",
            )
        log.info("job %d plate %d: start confirmation sent", target.job.id, plate)
        return PrepareResult(confirmation.id, text, list(checked.warnings), verdict.to_dict() if verdict else None)

    # -- the empty-plate check (plan 2026-12-04-plate-check) -----------------------------------------

    async def check_plate(self, plate_type: str | None = None) -> tuple[PlateVerdict | None, bytes | None]:
        """A fresh bed frame against the reference of ``plate_type``'s empty plate (default: the default plate's).

        ``(None, None)`` when the check is off. Advisory: never raises, any failure is ``unsure``. It
        never starts or blocks a print, only the owner's press on the question does.
        """
        cfg = self._settings.plate_check
        if not cfg.enabled:
            return None, None
        plate_type = plate_type or self._default_plate_type()
        try:
            frame = await asyncio.wait_for(self._snapshot(), cfg.timeout_s)
        except TimeoutError:
            log.warning("plate check: no camera frame within %.1f s", cfg.timeout_s)
            frame = None
        try:
            ref = PlateRefs.for_settings(self._settings).load(plate_type)
            verdict = await asyncio.to_thread(
                locked, judge, frame, ref[0] if ref else None, cfg,
                reference_at=ref[1] if ref else None, light_on=self._state.chamber_light,
            )
        except Exception:
            log.exception("plate check failed, the question says so")
            verdict = PlateVerdict("unsure", "error", None, None, None)
        log.info(
            "plate check %s: %s%s score %s floor %s shift %s", plate_type, verdict.status,
            f" ({verdict.reason})" if verdict.reason else "", verdict.score, verdict.floor, verdict.shift,
        )
        return verdict, frame

    def _keep_plate_frame(self, confirm_id: str, dedupe: str, frame: bytes, *, telegram: bool) -> None:
        """Keep the verdict's frame for the tab and, unless the plate was judged empty, under the question.
        A failure loses only the picture: the question goes out anyway."""
        folder = Path(self._settings.data_dir) / PLATE_FRAMES_DIR
        now = self._clock().timestamp()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            for old in folder.glob("*.jpg"):
                if now - old.stat().st_mtime > PLATE_FRAMES_KEEP_S:
                    old.unlink(missing_ok=True)
            (folder / f"{confirm_id}.jpg").write_bytes(frame)
            if telegram:
                attachments = self._attachments_dir(notify_dedupe(dedupe))
                attachments.mkdir(parents=True, exist_ok=True)
                (attachments / PLATE_FRAME_NAME).write_bytes(frame)
        except OSError:
            log.exception("keeping the plate frame failed, the question goes without it")

    def start_frame(self, message_id: str) -> bytes | None:
        """The frame the verdict of a pending start question was made on, by the question's message id."""
        now = self._clock().timestamp()
        for confirmation in self._store.pending_confirmations(now):
            if confirmation.kind != "start":
                continue
            sent = self._store.sent_message(f"confirm:{confirmation.id}")
            if sent is None or sent.message_id != message_id:
                continue
            path = Path(self._settings.data_dir) / PLATE_FRAMES_DIR / f"{confirmation.id}.jpg"
            try:
                return path.read_bytes()
            except OSError:
                return None
        return None

    async def remember_empty_plate(self, plate_type: str | None = None) -> dict[str, Any]:
        """Record a fresh camera frame as the reference of the empty ``plate_type`` (default: the default
        plate's), replacing the previous one. Only while the printer is idle. Starts nothing."""
        profile = self._settings.profile
        plate_type = plate_type or self._default_plate_type()
        if plate_type not in profile.plate_types:
            raise PlateRefRefused(
                [f"нет такой пластины: {md_literal(plate_type)}"], f"unknown plate type {plate_type!r}")
        if self._start_lock.locked():
            raise PlateRefRefused([STARTING_TEXT], "a print start is running")
        if not self.state_fresh:
            raise PlateRefRefused(["нет свежих данных от принтера"], "no fresh printer report")
        if self._state.gcode_state not in profile.idle_states:
            raise PlateRefRefused(
                ["принтер печатает или занят, эталон пишется только на свободном принтере"],
                f"printer is {self._state.gcode_state}, not idle")
        frame = await self._snapshot()
        if not frame:
            raise PlateRefRefused(["камера не ответила, попробуй ещё раз"], "no camera frame")
        try:
            dark = await asyncio.to_thread(too_dark, frame, self._settings.plate_check)
        except Exception:  # noqa: BLE001 - an unreadable frame
            raise PlateRefRefused(["снимок не читается, попробуй ещё раз"], "unreadable camera frame") from None
        if dark:
            raise PlateRefRefused(["на снимке слишком темно, включи свет в камере"], "the frame is too dark")
        now = self._clock().timestamp()
        replaced = await asyncio.to_thread(PlateRefs.for_settings(self._settings).save, plate_type, frame, now)
        log.info("empty-plate reference for %s %s", plate_type, "replaced" if replaced else "recorded")
        return {"plate_type": plate_type, "taken_at": now, "replaced": replaced}

    async def upload_to_printer(self, job_id: int, plate: int = 1) -> dict[str, Any]:
        """Copy a sliced plate to the printer's storage after a start's own checks. Starts nothing.

        For a printer kept in cloud mode (Bambu's authorization lock refuses ``project_file`` over
        LAN): the owner starts the file from Bambu Handy or the printer screen. Raises what
        ``prepare_print`` raises, and refuses while a start press is running.
        """
        if self._start_lock.locked():
            raise PrintRefused([STARTING_TEXT], "a print start is running, nothing was uploaded")
        # Held like a start press: a press meanwhile would write the same remote file and start it half-written.
        await self._start_lock.acquire()  # free, so it never waits
        try:
            checked = await self._fetch_and_check(job_id, plate)
            await self._upload(checked.path, checked.target.file)
        except TimeoutError:
            raise PrintRefused([UPLOAD_TIMEOUT_TEXT], "the upload did not finish in time") from None
        except UploadError as exc:
            raise PrintRefused([f"Файл не загрузился на принтер: {exc.text}"], str(exc)) from None
        finally:
            self._start_lock.release()
        log.info("job %d plate %d: %s uploaded, not started", job_id, plate, checked.target.file)
        return {
            "file": checked.target.file,
            "minutes": checked.info.minutes,
            "grams": checked.info.grams,
            "warnings": list(checked.warnings),
        }

    async def _fetch_and_check(self, job_id: int, plate: int) -> _CheckedFile:
        """Wake the PC, fetch the sliced plate into the print cache, run the pre-flight on a fresh report."""
        target = self._print_target(self._job(job_id), plate)
        problem = self._ftps_problem()
        if problem is not None:
            raise problem
        slicer = self._slicer
        if slicer is None:
            raise PrintRefused(
                [f"слайсер не настроен, нужны {md_literal('slice_agent_url')} и {md_literal('SLICE_AGENT_TOKEN')}"],
                "slice-agent is not configured, the sliced file cannot be fetched",
            )
        cache = Path(self._settings.data_dir) / PRINT_CACHE_DIR
        path = cache / target.file
        file_sha = await asyncio.to_thread(_sha256_if_file, path)
        if file_sha is not None and file_sha == target.expected_sha256:
            log.info("job %d: the sliced file is on the server, the PC is not woken", target.job.id)
        else:
            file_sha = await self._fetch_sliced(slicer, target.file, cache, path)
        self._prune_print_cache(path)
        info = await self._file_info(path, plate)
        await self._refresh_state()
        # The awaits above took time: the job and its slot mapping are read again.
        target = self._print_target(self._job(job_id), plate)
        check = preflight(
            self._state,
            target.job,
            plate,
            target.choice,
            target.spool,
            info,
            target.expected_sha256,
            file_sha,
            target.nozzle,
            fresh=self.state_fresh,
            profile=self._settings.profile,
            last_feed=self.last_feed,
            choices=dict(target.choices) or None,
            spools_by_filament=dict(target.spools_by_filament) or None,
        )
        blocking = [*check.blocking, *self._run_guard(target)]
        if blocking:
            if manual_unload_needed(self.last_feed, target.choice):
                self._ask_unload()
            raise PrintRefused(blocking)
        return _CheckedFile(target, info, path, file_sha, tuple(check.warnings))

    async def _fetch_sliced(self, slicer: Slicer, name: str, cache: Path, path: Path) -> str:
        """Wake the PC and fetch the sliced file into the print cache. Its sha256, or ``PrintRefused``."""
        await self._wake_pc(slicer)
        try:
            cache.mkdir(parents=True, exist_ok=True)
            file_sha = await slicer.fetch_file(name, path)
        except FetchError as exc:
            raise PrintRefused([f"Не удалось забрать нарезанный файл с ПК: {exc.text}"], str(exc)) from None
        except OSError as exc:
            log.warning("print cache not writable: %s", type(exc).__name__)
            raise PrintRefused(["Не удалось сохранить нарезанный файл на сервере"], "the print cache is not writable") from None
        return file_sha

    async def _upload(self, local: Path, remote: str) -> None:
        """FTPS to the printer's storage within ``_upload_timeout_s``: ``TimeoutError``, ``UploadError``, ``ValueError``."""
        secrets, settings = self._secrets, self._settings
        assert settings.ca_file is not None  # _ftps_problem
        upload = asyncio.to_thread(
            self._uploader, secrets.host, secrets.serial, secrets.access_code, settings.ca_file, local, remote
        )
        # A worker thread cannot be killed: past the deadline it is left to finish or fail on its own.
        await asyncio.wait_for(upload, self._upload_timeout_s)

    def _print_target(self, job: Job, plate: int) -> _PrintTarget:
        if job.status != "sliced" or not job.sliced_file:
            raise PrintRefused(
                [NOT_SLICED_TEXT.format(name=job_name(job.name))], f"job {job.id} is not sliced (status {job.status})"
            )
        try:
            result = json.loads(job.result_json or "{}")
        except (ValueError, RecursionError):
            result = {}
        if not isinstance(result, dict):
            result = {}
        raw_plates = result.get("plates")
        plates = sorted(
            p["index"] for p in (raw_plates if isinstance(raw_plates, list) else [])
            if isinstance(p, dict) and type(p.get("index")) is int
        )
        if type(plate) is not int or plate not in plates or (job.kind != "kit" and plate != 1):
            raise ValueError(f"job {job.id} has no plate {plate!r}, its plates are {plates}")
        slot = result.get("slot") if isinstance(result.get("slot"), dict) else {}
        ams, number = slot.get("ams"), slot.get("slot")
        if type(ams) is not int or type(number) is not int:
            ams = number = None
        spool = self._store.slot_spool(ams, number) if ams is not None and number is not None else None
        choice = SlotChoice(
            ams,
            number,
            spool.id if spool else None,
            None,
            color_name=spool.color_name if spool else None,
            remaining_g=spool.remaining_g if spool else None,
        )
        expected = result.get("file_sha256")
        choices, by_filament, declared = self._sliced_slots(result)
        return _PrintTarget(
            job=job,
            plate=plate,
            file=job.sliced_file,
            expected_sha256=expected if isinstance(expected, str) and expected else None,
            choice=choice,
            spool=spool,
            nozzle=_nozzle_text(result.get("nozzle")),
            plate_type=str(result.get("plate_type") or ""),
            choices=choices,
            spools_by_filament=by_filament,
            declared=declared,
        )

    def _filament_lines(self, target: _PrintTarget) -> list[str]:
        """«🎨 Цвет N (#hex): слот M …» per used filament of a multi-colour start, [] otherwise."""
        if not target.choices:
            return []
        try:
            manifest = parse_manifest(json.loads(target.job.manifest_json))
        except (ValueError, ManifestError):
            return []
        colours = {f.index: f.color for f in used_filaments(manifest)}
        return filament_lines(target.choices, colours)

    def _sliced_slots(
        self, result: Mapping[str, Any]
    ) -> tuple[dict[int, SlotChoice], dict[int, Spool | None], int]:
        """The multi-colour mapping recorded at slicing (``_slots_record``), with each slot's spool now."""
        raw = result.get("slots")
        declared = result.get("declared")
        if not isinstance(raw, dict) or not raw or type(declared) is not int:
            return {}, {}, 0
        choices: dict[int, SlotChoice] = {}
        spools: dict[int, Spool | None] = {}
        for key, entry in raw.items():
            if not (isinstance(key, str) and key.isdigit() and isinstance(entry, dict)):
                continue
            ams, number = entry.get("ams"), entry.get("slot")
            if type(ams) is not int or type(number) is not int:
                ams = number = None
            spool = self._store.slot_spool(ams, number) if ams is not None and number is not None else None
            index = int(key)
            spools[index] = spool
            choices[index] = SlotChoice(
                ams, number, spool.id if spool else None, None,
                tray_type=entry.get("tray_type") if isinstance(entry.get("tray_type"), str) else None,
                color_name=spool.color_name if spool else None,
                remaining_g=spool.remaining_g if spool else None,
            )
        return choices, spools, declared

    def _start_facts(self, target: _PrintTarget, info: PrintFileInfo, cost: object, plate: int) -> dict[str, Any]:
        """What the tab's start checklist shows, as the pre-flight saw it (design 15.6). No path, no serial."""
        choice = self._label_choice(target)
        spool = target.spool
        slot = (
            None if choice.ams is None or choice.slot is None
            else "external" if slot_number(choice.ams, choice.slot) == EXTERNAL_SLOT_NUMBER
            else slot_number(choice.ams, choice.slot)
        )
        total = getattr(getattr(cost, "total", None), "amount", None)
        return {
            "job_id": target.job.id,
            "name": target.job.name,
            "plate": plate,
            "slot": slot,
            "material": choice.tray_type or (spool.material if spool else None),
            "color": spool.color_name if spool else choice.color_name,
            "color_hex": spool.color_hex if spool else None,
            "grams": round(info.grams, 1),
            "spool_grams": round(spool.remaining_g) if spool else None,
            "minutes": round(info.minutes),
            "cost": round(total, 2) if isinstance(total, int | float) else None,
            "plate_type": target.plate_type,
        }

    def _label_choice(self, target: _PrintTarget) -> SlotChoice:
        """The slot as the confirmation names it: number, the tray's material, the spool's colour."""
        choice = target.choice
        tray = next((t for t in self._state.trays if (t.ams, t.slot) == (choice.ams, choice.slot)), None)
        return replace(choice, tray_type=tray.tray_type if tray else None)

    def _gate(self, target: _PrintTarget, file_sha256: str) -> str:
        """The gate hash, from the same normalized sources at prepare and at the press."""
        assert target.choice.ams is not None and target.choice.slot is not None  # pre-flight passed
        return gate_hash(
            file_sha256=file_sha256,
            plate=int(target.plate),
            ams=int(target.choice.ams),
            slot=int(target.choice.slot),
            serial=str(self._secrets.serial),
            nozzle=target.nozzle,
            plate_type=target.plate_type,
            slots=_target_slots(target),
            spools=_target_spools(target),
        )

    def _ftps_problem(self) -> PrintRefused | None:
        """``printer.ftps.upload`` checks the printer by its CA: other TLS modes cannot print."""
        if self._settings.tls_mode != "ca" or self._settings.ca_file is None:
            return PrintRefused([TLS_TEXT], TLS_ERROR)
        return None

    async def _wake_pc(self, slicer: Slicer) -> None:
        try:
            awake = await (self._waker.wake_and_wait(WAKE_BUDGET_S) if self._waker else slicer.health())
        except WakeError as exc:
            raise PrintRefused([_WAKE_TEXTS.get(exc.kind, "ПК не удалось разбудить")], str(exc)) from None
        if not awake:
            raise PrintRefused(
                ["ПК не проснулся за 2 минуты, нарезанный файл не забран"], "the PC did not wake within 2 minutes"
            )

    async def _file_info(self, path: Path, plate: int) -> PrintFileInfo:
        try:
            return await asyncio.to_thread(print_file_info, path, plate)
        except PrintFileError as exc:
            raise PrintRefused(
                [f"Нарезанный файл не годится для печати ({md_literal(str(exc))}), нарежь заново"], str(exc)
            ) from None

    def _prune_print_cache(self, keep: Path) -> None:
        """Keep ``keep`` and the newest others, ``PRINT_CACHE_KEEP`` sliced files in all, and every
        file a pending start confirmation names (its press reads it from here).

        Only ``*.gcode.3mf`` count: a fetch's ``.part`` and a press's upload copy start with a dot.
        """
        pending = self._pending_files()
        try:
            files = [
                p
                for p in keep.parent.iterdir()
                if p.name.endswith(GCODE_3MF_SUFFIX) and not p.name.startswith(".") and p != keep and p.is_file()
                and p.name not in pending
            ]
            files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            log.exception("listing the print cache failed")
            return
        for old in files[PRINT_CACHE_KEEP - 1 :]:
            log.info("removing %s from the print cache", old.name)
            with contextlib.suppress(OSError):
                old.unlink()

    def _pending_files(self) -> set[str]:
        names = set()
        try:
            confirmations = self._store.pending_confirmations(self._clock().timestamp())
        except Exception:
            log.exception("reading pending confirmations for the print cache failed")
            return names
        for confirmation in confirmations:
            if confirmation.kind != "start":
                continue
            try:
                payload = json.loads(confirmation.payload_json)
            except ValueError:
                continue
            if isinstance(payload, dict) and isinstance(payload.get("file"), str):
                names.add(payload["file"])
        return names

    async def _refresh_state(self) -> None:
        """Ask the printer for a full report and wait for it (up to ``report_wait_s``)."""
        link = self._link
        if link is None or self._link_status is not LinkStatus.CONNECTED:
            return
        waiter = asyncio.Event()
        self._report_waiters.add(waiter)
        try:
            try:
                link.request_full_report()
            except Exception:
                log.exception("asking the printer for a full report failed")
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(waiter.wait(), self._report_wait_s)
        finally:
            self._report_waiters.discard(waiter)

    async def _on_print_press(self, press: Press) -> None:
        """``job:<id>:print`` prepares plate 1 of a part or of a one-plate kit, or asks which plate first
        when a kit has more than one.

        ``job:<id>:print:<n>`` prepares plate ``n``. The sliced summary is never edited: the
        confirmation, or the reason there is none, comes as a new message.
        """
        parsed = _print_press(press.button_id)
        assert parsed is not None
        job_id, plate = parsed
        job = self._store.job(job_id)
        if job is None:
            log.warning("print press for unknown job %d ignored", job_id)
            return
        if plate is None and job.kind == "kit" and job.status == "sliced":
            try:
                plates = sorted(
                    p["index"] for p in json.loads(job.result_json or "{}").get("plates", [])
                    if isinstance(p, dict) and type(p.get("index")) is int
                )
            except (ValueError, RecursionError, AttributeError, TypeError):
                plates = []
            if len(plates) > 1:
                self._enqueue(
                    "print_plate", plate_question(job.name), _job_key(job.id, "print-plate"),
                    buttons=plate_buttons(job.id, plates),
                )
                return
            if plates:
                plate = plates[0]  # one plate: nothing to choose
        if job.id in self._preparing:
            log.info("job %d: a print is being prepared already, press ignored", job.id)
            return
        if plate is not None:
            await self._notifier.edit(press.message_id, f"Готовлю печать «{job_name(job.name)}», пластина {plate}…")
        self._preparing.add(job.id)
        try:
            task = asyncio.create_task(self._prepare_pressed(job, plate or 1), name=f"bambu-prepare-{job.id}")
        except BaseException:
            self._preparing.discard(job.id)
            raise
        self._press_tasks.add(task)
        task.add_done_callback(self._press_tasks.discard)

    async def _prepare_pressed(self, job: Job, plate: int) -> None:
        try:
            await self.prepare_print(job.id, plate)
        except PrintRefused as exc:
            log.info("job %d plate %d: print not prepared: %s", job.id, plate, exc)
            lines = exc.lines
        except KeyError:
            log.warning("job %d plate %d: print press for a job that is gone", job.id, plate)
            lines = [NO_JOB_TEXT]
        except ValueError as exc:
            log.warning("job %d plate %d: print press refused: %s", job.id, plate, exc)
            lines = [NO_PLATE_TEXT.format(plate=plate)]
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("job %d: preparing the print failed", job.id)
            lines = [INTERNAL_TEXT]
        else:
            return
        finally:
            self._preparing.discard(job.id)
        self._enqueue(
            "print_refused", render_print_refused(job.name, lines, started=False), _job_key(job.id, "print-refused")
        )

    async def _on_start_press(self, press: Press) -> None:
        """``start:<id>:go`` starts the print at most once, ``start:<id>:cancel`` cancels it."""
        parsed = _start_press(press.button_id)
        if parsed is None:
            log.warning("malformed start button ignored")
            return
        confirm_id, action = parsed
        confirmation = self._store.confirmation(confirm_id)
        if confirmation is None or confirmation.kind != "start":
            log.warning("start press for an unknown confirmation ignored")
            return
        if action == "cancel":
            if self._store.cancel_confirmation(confirm_id):
                self._store.set_confirmation_outcome(confirm_id, "cancelled")
                await self._notifier.edit(press.message_id, CANCELLED_TEXT)
            else:
                await self._answer_spent(press, confirm_id)
            return
        if self._start_lock.locked():
            await self._notifier.edit(press.message_id, STARTING_TEXT)
            return
        await self._start_lock.acquire()  # free, so it never waits: no other press gets in
        try:
            task = asyncio.create_task(self._start_pressed(press, confirm_id), name="bambu-start")
        except BaseException:
            self._start_lock.release()
            raise
        self._press_tasks.add(task)
        task.add_done_callback(self._press_tasks.discard)

    async def _answer_spent(self, press: Press, confirm_id: str, texts: Mapping[str, str] = _SPENT_TEXTS) -> None:
        """Answer a press on a used, expired or cancelled confirmation, in place or as a new message."""
        confirmation = self._store.confirmation(confirm_id)
        text = texts.get(confirmation.state) if confirmation is not None else None
        if confirmation is not None and confirmation.outcome == REEVALUATED_OUTCOME:
            text = REEVALUATED_TEXT
        if text is None:
            return
        assert confirmation is not None
        self._note_press(press, text)
        try:
            edited = await self._notifier.edit(press.message_id, text)
        except Exception:
            log.exception("answering a spent %s press in place raised", confirmation.kind)
            edited = False
        if edited:
            return
        log.warning("answering a spent %s press in place failed, sending a new message", confirmation.kind)
        self._enqueue(
            f"{confirmation.kind}_spent", text, f"{confirmation.kind}|{_id_tag(confirm_id)}|spent|{press.seq}"
        )

    async def _start_pressed(self, press: Press, confirm_id: str) -> None:
        """Holds the start lock (taken by the caller) until the start is decided."""
        try:
            confirmation = self._store.claim_confirmation(confirm_id, self._clock().timestamp())
            if confirmation is None:
                await self._answer_spent(press, confirm_id)
                return
            job = self._store.job(confirmation.job_id) if confirmation.job_id is not None else None
            name = job.name if job is not None else None
            try:
                outcome = await self._start(press, confirmation, job)
            except _StartRefused as exc:
                log.warning("print start refused: %s", exc.reason)
                self._finish_start(confirm_id, f"refused:{exc.reason}", name, exc.lines)
                self._note_press(press, "Печать не началась: " + ". ".join(line.rstrip(".") for line in exc.lines))
            except _StartSent:
                try:
                    self._record_unconfirmed(confirm_id, name)
                except Exception:
                    log.exception("recording an unconfirmed print start failed")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("print start failed")
                self._finish_start(confirm_id, "refused:internal", name, [INTERNAL_TEXT])
                self._note_press(press, f"Печать не началась: {INTERNAL_TEXT}")
            else:
                log.info("print start %s (press via %s)", outcome, press.via)
                if outcome == "started":
                    self._note_press(press, "Печать началась", done=True)
                else:
                    self._note_press(press, "Старт не подтвердился, проверь принтер")
        finally:
            self._start_lock.release()

    def _finish_start(self, confirm_id: str, outcome: str, name: str | None, lines: list[str]) -> None:
        """Record a refused start and tell the owner why. The confirmation stays used."""
        try:
            with self._store.transaction():
                self._store.set_confirmation_outcome(confirm_id, outcome)
                text = render_print_refused(name, lines, started=True)
                self._enqueue("print_refused", text, f"start|{_id_tag(confirm_id)}|refused")
        except Exception:
            log.exception("recording a refused print start failed")

    async def _start(self, press: Press, confirmation: Any, job: Job | None) -> str:
        """The claimed press: check again, upload, send ``project_file`` once, watch. Its outcome."""
        try:
            await self._notifier.edit(press.message_id, UPLOADING_TEXT)
        except Exception:
            log.exception("answering the start press failed, starting anyway")
        if job is None:
            raise _StartRefused("job_changed", [JOB_CHANGED_TEXT])
        try:
            target = self._print_target(job, confirmation.plate)
        except (PrintRefused, ValueError):
            raise _StartRefused("job_changed", [JOB_CHANGED_TEXT]) from None
        try:
            payload = json.loads(confirmation.payload_json)
        except ValueError:
            payload = None
        if not isinstance(payload, dict) or payload.get("file") != target.file:
            raise _StartRefused("job_changed", [JOB_CHANGED_TEXT])
        problem = self._ftps_problem()
        if problem is not None:
            raise _StartRefused("config", problem.lines)
        await self._refresh_state()

        cache = Path(self._settings.data_dir) / PRINT_CACHE_DIR
        pinned = await asyncio.to_thread(_pin_file, cache / target.file)
        if pinned is None:
            raise _StartRefused("file_missing", [FILE_GONE_TEXT])
        try:
            return await self._start_pinned(confirmation, target, pinned, payload.get("warnings"))
        finally:
            with contextlib.suppress(OSError):
                pinned.unlink()

    async def _start_pinned(
        self, confirmation: Any, target: _PrintTarget, pinned: Path, shown: list[str] | None = None
    ) -> str:
        """``pinned``: this press's own link to the cached file, so a later fetch cannot swap it.
        ``shown``: the warnings the question had, None for one stored before they were kept."""
        file_sha = await asyncio.to_thread(_sha256_file, pinned)
        if file_sha != target.expected_sha256:
            raise _StartRefused("file_changed", [FILE_CHANGED_TEXT])
        try:
            info = await self._file_info(pinned, target.plate)
        except PrintRefused as exc:
            raise _StartRefused("file", exc.lines) from None
        warnings = self._preflight_or_refuse(target, info, file_sha)
        if self._gate(target, file_sha) != confirmation.gate_hash:
            raise _StartRefused("gate", [JOB_CHANGED_TEXT])
        new = [w for w in warnings if w not in shown] if shown is not None else []
        if new:  # another colour in the slot by now: the owner confirmed without seeing it
            raise _StartRefused("warnings", [*new, NEW_WARNING_TEXT])

        try:
            await self._upload(pinned, target.file)  # past its deadline nothing is sent for this press
        except TimeoutError:
            log.warning("the upload did not finish in %.0f s, the print is not started", self._upload_timeout_s)
            raise _StartRefused("upload_timeout", [UPLOAD_TIMEOUT_TEXT]) from None
        except UploadError as exc:
            log.warning("the upload failed: %s", exc)
            raise _StartRefused("upload", [f"Файл не загрузился на принтер: {exc.text}"]) from None
        except ValueError as exc:  # an unsafe remote name: the slice result is odd
            log.warning("the upload was refused: %s", exc)
            raise _StartRefused("upload", ["Файл не загрузился на принтер: недопустимое имя файла"]) from None
        # The upload took a while: the printer is checked once more before the one send.
        self._preflight_or_refuse(target, info, file_sha)
        link = self._link
        if link is None:
            raise _StartRefused("not_connected", [NOT_CONNECTED_TEXT])
        assert target.choice.ams is not None and target.choice.slot is not None  # pre-flight passed
        task_id = self._new_task_id()
        watch = _StartWatch(task_id, asyncio.Event(), flags=self._start_flags_json(), plate=target.plate if target.job.kind == "kit" else None)
        self._watch = watch
        try:
            # The one send. Never repeated: the confirmation is used, whatever follows.
            link.start_project(
                file=target.file,
                plate=target.plate,
                md5=info.md5.lower(),
                subtask_name=target.file.removesuffix(GCODE_3MF_SUFFIX),
                task_id=task_id,
                ams=target.choice.ams,
                slot=target.choice.slot,
                **({"feeds": _target_feeds(target)} if target.choices else {}),
            )
        except PrinterNotConnected:
            self._watch = None
            raise _StartRefused("not_connected", [NOT_CONNECTED_TEXT]) from None
        except ValueError as exc:
            self._watch = None
            log.error("project_file refused by the link: %s", exc)
            raise _StartRefused("payload", [INTERNAL_TEXT]) from None
        except Exception:
            # Raised after the publish may have happened: watched like a clean send.
            log.exception("sending project_file raised, it may have reached the printer")
        try:
            return await self._watch_start(confirmation.id, target, watch)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("watching the print start failed")
            raise _StartSent() from None

    def _start_flags_json(self) -> str | None:
        """The print_flags ``project_file`` carries, as JSON. None when they cannot be read: never stops a start."""
        try:
            return json.dumps(print_flags_sent(self._settings.profile), sort_keys=True)
        except Exception:
            log.exception("reading the print flags for the passport failed")
            return None

    def _preflight_or_refuse(self, target: _PrintTarget, info: PrintFileInfo, file_sha: str) -> list[str]:
        """The start's warnings now. ``_StartRefused`` when anything blocks it."""
        check = preflight(
            self._state,
            target.job,
            target.plate,
            target.choice,
            target.spool,
            info,
            target.expected_sha256,
            file_sha,
            target.nozzle,
            fresh=self.state_fresh,
            profile=self._settings.profile,
            last_feed=self.last_feed,
            choices=dict(target.choices) or None,
            spools_by_filament=dict(target.spools_by_filament) or None,
        )
        blocking = [*check.blocking, *self._run_guard(target)]
        if blocking:
            if manual_unload_needed(self.last_feed, target.choice):
                self._ask_unload()
            raise _StartRefused("preflight", blocking)
        return check.warnings

    def _run_guard(self, target: _PrintTarget) -> list[str]:
        """A calibration run job prints only from a ready run, with the run's spool in the slot."""
        found = self._store.run_for_job(target.job.id)
        if found is None:
            return []
        return guard_lines(found[0], target.spool)

    def _new_task_id(self) -> str:
        """A fresh numeric task id: epoch seconds as in phase 0, never one seen or sent before."""
        candidate = max(int(self._clock().timestamp()), self._last_task_id + 1)
        if self._state.task_id == str(candidate):
            candidate += 1
        self._last_task_id = candidate
        # Kept before the send: a report naming it is one of ours even if the service restarts right after.
        self._issued_tasks = [*self._issued_tasks, str(candidate)][-ISSUED_TASKS_KEPT:]
        self._store.set_meta(ISSUED_TASKS_META, json.dumps(self._issued_tasks))
        return str(candidate)

    async def _watch_start(self, confirm_id: str, target: _PrintTarget, watch: _StartWatch) -> str:
        try:
            await asyncio.wait_for(watch.event.wait(), self._watch_s)
            started = True
        except TimeoutError:
            started = False
        finally:
            if self._watch is watch:
                self._watch = None
        if not started:
            self._record_unconfirmed(confirm_id, target.job.name)
            return "unconfirmed"
        plate = target.plate if target.job.kind == "kit" else None
        with self._store.transaction():
            self._store.set_confirmation_outcome(confirm_id, "started")
            if not watch.announced:  # the STARTED event normally carries the stop button
                self._enqueue(
                    "print_started",
                    render_print_started(target.job.name, plate),
                    f"start|{_id_tag(confirm_id)}|started",
                    buttons=control_buttons(watch.task_id, False),
                    ref=f"control:{watch.task_id}",
                )
                self._control[watch.task_id] = False
        return "started"

    def _record_unconfirmed(self, confirm_id: str, name: str | None) -> None:
        """The outcome ``unconfirmed`` and the owner's message, saying what the printer last sent."""
        state = self._state
        with self._store.transaction():
            self._store.set_confirmation_outcome(confirm_id, "unconfirmed")
            self._enqueue(
                "print_unconfirmed",
                render_start_unconfirmed(name, self._watch_s, state.gcode_state, state.subtask_name),
                f"start|{_id_tag(confirm_id)}|unconfirmed",
            )

    # -- printing: pause and the confirmed stop (phase 3) -----------------------------

    def start_prepare(self, job_id: int, plate: int) -> bool:
        """``prepare_print`` for the Mini App, in the background: False while one runs.

        Its refusal or failure becomes a Russian line in ``app_notes`` (the tab shows it), and the
        confirmation itself appears in the snapshot's pending list once it went out.
        """
        if self._app_preparing is not None and not self._app_preparing.done():
            return False
        self._app_preparing = asyncio.create_task(self._prepare_for_app(job_id, plate), name=f"bambu-app-prepare-{job_id}")
        self._app_preparing_for = {"job_id": job_id, "plate": plate}
        self._press_tasks.add(self._app_preparing)
        self._app_preparing.add_done_callback(self._press_tasks.discard)
        return True

    def app_preparing(self) -> dict[str, int] | None:
        """The job and plate of the Mini App's prepare while it runs (design 15.6), else None."""
        task = self._app_preparing
        return dict(self._app_preparing_for) if task is not None and not task.done() and self._app_preparing_for else None

    async def _prepare_for_app(self, job_id: int, plate: int) -> None:
        try:
            await self.prepare_print(job_id, plate)
        except PrintRefused as exc:
            self._app_note("Печать не подготовлена: " + ". ".join(_plain(line).rstrip(".") for line in exc.lines))
        except KeyError:
            self._app_note(f"Печать не подготовлена: задание {job_id} не найдено")
        except ValueError as exc:
            self._app_note(f"Печать не подготовлена: {_plain(str(exc))}")
        except Exception:
            log.exception("job %d: preparing for the Mini App failed", job_id)
            self._app_note(f"Печать не подготовлена: {INTERNAL_TEXT}")

    def _app_note(self, text: str, *, done_since: float | None = None) -> None:
        """Add a line for the tab until its time is over. It replaces its own repeat and any "it worked"
        line. ``done_since``: this one is such a line, for a press made then: the failures the tab
        already showed before that press go too, one that came later stays."""
        now = self._clock().timestamp()
        done = done_since is not None
        kept = [n for n in self.app_notes if not n["done"] and n["text"] != text and not (done and n["at"] < done_since)]
        self.app_notes.clear()
        self.app_notes.extend(kept)
        self.app_notes.append({"at": now, "until": now + (NOTE_DONE_S if done else NOTE_FAILED_S), "done": done, "text": text})

    def _note_press(self, press: Press, text: str, *, done: bool = False) -> None:
        """What became of a press made in the Mini App, for the tab too (Telegram shows it anyway).
        ``done``: the press did what it says, so the line is a short one."""
        if press.via == "miniapp":
            self._app_note(_plain(text), done_since=press.at.timestamp() if done else None)

    def print_key(self, state: PrinterState | None = None) -> str | None:
        """The control key of the print ``state`` names (the current one by default): its task id
        when that tells prints apart, else the local key given at its start. None without one."""
        state = self._state if state is None else state
        if _control_task(state.task_id):
            return state.task_id
        local = self._local_key
        if local is not None and local[0] == event_identity(state):
            return local[1]
        return None

    def _new_local_key(self, event: Event) -> str:
        """A fresh control key for a print without a usable task id. A second print of the same
        file gets another one, so an old message's button never reaches it."""
        seed = f"{event.identity}|{event.at.timestamp()}|{uuid.uuid4().hex}"
        key = "l" + hashlib.sha256(seed.encode()).hexdigest()[:12]
        self._local_key = (tuple(event.identity), key)  # type: ignore[assignment]
        self._store.set_meta(LOCAL_KEY_META, json.dumps({"identity": list(event.identity), "key": key}))
        return key

    def send_snapshot(self, text: str = SNAPSHOT_TEXT) -> bool:
        """One camera frame to the owner's Telegram, at most one queued a minute."""
        minute = int(self._clock().timestamp() // 60)
        if minute == self._snap_minute:  # sent already this minute (the outbox forgets it once sent)
            return False
        self._snap_minute = minute
        return self._enqueue("snapshot", text, f"snap|{minute}", snapshot=True)

    async def _on_snap_press(self, press: Press) -> None:
        """"📷 Снимок сейчас": one frame now, named after the print while it runs. Only the camera:
        never a printer command. On the STARTED message (sent with once=true) the buttons go back."""
        key = _snap_press(press.button_id)
        assert key is not None  # _handle_press
        state = self._state
        text = SNAPSHOT_TEXT
        if self.print_key(state) == key and state.gcode_state in ACTIVE_STATES:
            text = f"{SNAPSHOT_TEXT}: {job_name(state.subtask_name)}"
            if state.percent is not None:
                text += f", {state.percent}%"
        queued = self.send_snapshot(text)
        log.info("snapshot press (via %s): %s", press.via, "queued" if queued else "one this minute already")
        sent = self._store.sent_message(f"control:{key}")
        if sent is not None and sent.message_id == press.message_id:
            await self._put_control(key)

    async def pause_print(self) -> dict[str, str | None]:
        """Pause the running print, once. Only while ``RUNNING``. The service never resumes this pause
        by itself (it is the owner's): resume is the owner's button.

        Raises ``ControlRefused`` (English) when nothing was sent.
        """
        if not self.state_fresh:
            await self._refresh_state()
        # Synchronous from here on: no await between the checks and the send.
        link = self._control_link()
        state = self._state
        if state.gcode_state != "RUNNING":
            raise ControlRefused(
                f"the printer is {state.gcode_state}: pause works only while RUNNING, nothing was sent"
            )
        try:
            link.pause()
        except PrinterNotConnected:
            raise ControlRefused("the printer link is not connected, nothing was sent") from None
        self._mark_owner_pause(state)
        log.info("pause sent")
        return {"task_id": state.task_id, "job_name": state.subtask_name}

    async def set_bed_temp(self, target: int) -> dict[str, Any]:
        """Set the bed target (0 turns the heater off) while no print runs. Sent once.

        The printer holds it until it is changed or a print's own G-code sets another. Raises
        ``ControlRefused`` (English) when nothing was sent: the printer is not in one of the
        profile's idle states (a print's G-code may own the bed), the state is not fresh, the link
        is down, or the value is out of range.
        """
        if not self.state_fresh:
            await self._refresh_state()
        link = self._control_link()  # refuses a stale state too
        state = self._state
        if state.gcode_state in ACTIVE_STATES:
            raise ControlRefused(
                f"the printer is {state.gcode_state}: the print's G-code sets the bed, nothing was sent"
            )
        if state.gcode_state not in self._settings.profile.idle_states:
            idle = ", ".join(sorted(self._settings.profile.idle_states))
            raise ControlRefused(
                f"the printer is {state.gcode_state}: the bed is set only in {idle}, nothing was sent"
            )
        try:
            link.set_bed_temp(target)
        except ValueError as exc:
            raise ControlRefused(f"{exc}, nothing was sent") from None
        except PrinterNotConnected:
            raise ControlRefused("the printer link is not connected, nothing was sent") from None
        log.info("bed target %d C sent", target)
        heat = {"target": target, "at": self._clock().timestamp()} if target else None
        self._store.set_meta(BED_HEAT_META, json.dumps(heat) if heat else "")
        return {"target_c": target, "bed_c": state.bed_temp, "state": state.gcode_state}

    def check_bed_left_on(self) -> bool:
        """Every hour the bed heats on ``set_bed_temp``'s word with no print: one message with a button
        to turn it off. The printer itself holds the target until something changes it."""
        try:
            heat = json.loads(self._store.get_meta(BED_HEAT_META) or "null")
        except ValueError:
            heat = None
        if not isinstance(heat, dict):
            return False
        state = self._state
        if state.gcode_state in ACTIVE_STATES or (
            self.state_fresh and state.bed_target is not None and round(state.bed_target) != heat["target"]
            and self._clock().timestamp() - heat["at"] > BED_TAKEN_S
        ):
            self._store.set_meta(BED_HEAT_META, "")  # a print, the screen or a finished print's G-code took over
            return False
        hours = int((self._clock().timestamp() - heat["at"]) // 3600)
        if not self.state_fresh or hours <= heat.get("told", 0):
            return False
        with self._store.transaction():
            self._store.set_meta(BED_HEAT_META, json.dumps({**heat, "told": hours}))
            self._enqueue("bed_on", BED_ON_TEXT.format(target=heat["target"], hours=hours),
                          f"bed-on|{int(heat['at'])}|{hours}", buttons=[[Button(BED_OFF_BUTTON, BED_OFF_TEXT)]])
        return True

    async def _bed_loop(self) -> None:
        while True:
            try:
                self.check_bed_left_on()
            except Exception:
                log.exception("checking for a bed left on failed")
            await asyncio.sleep(BED_CHECK_S)

    async def _on_bed_press(self, press: Press) -> None:
        """«Выключить стол» under the reminder: the same checks as ``set_bed_temp``."""
        try:
            await self.set_bed_temp(0)
            text = BED_OFF_DONE_TEXT
        except ControlRefused as exc:
            log.info("bed off press refused: %s", exc)
            text = BED_BUSY_TEXT if self._state.gcode_state in ACTIVE_STATES else BED_FAILED_TEXT
        await self._notifier.edit(press.message_id, text)

    async def set_print_speed(self, level: int) -> dict[str, Any]:
        """Set the speed level of the current print (1 silent .. 4 ludicrous), sent once.

        Only while ``RUNNING`` or ``PAUSE`` with a fresh state: the printer keeps the level for this
        print only. Raises ``ControlRefused`` (English) when nothing was sent.
        """
        if not self.state_fresh:
            await self._refresh_state()
        link = self._control_link()  # refuses a stale state too
        state = self._state
        if state.gcode_state not in ("RUNNING", "PAUSE"):
            raise ControlRefused(
                f"the printer is {state.gcode_state}: the speed is set only while RUNNING or PAUSE, nothing was sent"
            )
        try:
            link.set_speed(level)
        except ValueError as exc:
            raise ControlRefused(f"{exc}, nothing was sent") from None
        except PrinterNotConnected:
            raise ControlRefused("the printer link is not connected, nothing was sent") from None
        log.info("print speed %d sent", level)
        return {
            "level": SPEED_LEVELS[level],
            "was": SPEED_LEVELS.get(state.speed_level) if state.speed_level is not None else None,
            "state": state.gcode_state,
            "remaining_min_before": state.remaining_min,
        }

    async def request_stop(self) -> StopRequest:
        """Send the stop confirmation for the current print to Telegram. Stops nothing itself.

        Only the owner's press on "Да, остановить" sends ``stop``. Raises ``ControlRefused``
        (English) when there is no print to stop, and then nothing is stored or sent.
        """
        if not self.state_fresh:
            await self._refresh_state()
        problem = self._stop_problem()
        if problem is not None:
            raise ControlRefused(problem.error)
        return self._ask_stop()

    def _control_link(self) -> Link:
        link = self._link
        if link is None or self._link_status is not LinkStatus.CONNECTED:
            raise ControlRefused(
                f"the printer is not connected (link {self._link_status.value}), nothing was sent"
            )
        if not self.state_fresh:
            raise ControlRefused(
                "waiting for the printer's first report since it connected, try again in a few seconds; "
                "nothing was sent"
            )
        return link

    def _stop_problem(
        self, task_id: str | None = None, name: str | None = None, bound: Mapping[str, Any] | None = None
    ) -> _StopProblem | None:
        """Why the current print cannot be stopped now, None when it can.

        ``task_id`` and ``name``, when given, are the print the confirmation was asked for.
        ``bound`` is the rest of the confirmation's payload: the print's control key and start
        (``_ask_stop``), which tell a reprint of the same file apart when task_id is "0".
        """
        if self._link is None or self._link_status is not LinkStatus.CONNECTED:
            return _StopProblem(
                "not_connected",
                f"the printer is not connected (link {self._link_status.value}), nothing was sent",
                STOP_NOT_CONNECTED_TEXT,
            )
        if not self.state_fresh:
            return _StopProblem(
                "not_fresh",
                "waiting for the printer's first report since it connected, try again in a few seconds; "
                "nothing was sent",
                STOP_NOT_FRESH_TEXT,
            )
        state = self._state
        if state.gcode_state not in self._settings.profile.stoppable_states:  # PREPARE: heating, levelling
            return _StopProblem(
                "print_over", f"the printer is {state.gcode_state}: there is no print to stop", STOP_OVER_TEXT
            )
        if (task_id is not None and (state.task_id or "") != task_id) or (
            name is not None and (state.subtask_name or "") != name
        ):
            return _StopProblem("print_changed", "another print is running now", STOP_OTHER_TEXT)
        if bound is not None and "gcode_start_time" in bound:
            if (
                bound.get("gcode_start_time") != (state.gcode_start_time or "")
                or bound.get("key") != self.print_key(state)
            ):
                return _StopProblem("print_changed", "another print is running now", STOP_OTHER_TEXT)
        elif bound is not None and not _control_task(task_id):
            # Stored before the confirmation carried the print's start: a reprint looks the same.
            return _StopProblem(
                "print_unverified", "the confirmation cannot tell this print from a reprint", STOP_UNVERIFIED_TEXT
            )
        return None

    def _ask_stop(self) -> StopRequest:
        """Store a stop confirmation bound to the current print and queue its message."""
        state = self._state
        task_id, name = state.task_id or "", state.subtask_name or ""
        # The print's start and control key too: task_id "0" is the same for a reprint of the file.
        payload = {
            "task_id": task_id,
            "subtask_name": name,
            "gcode_start_time": state.gcode_start_time or "",
            "key": self.print_key(state),
        }
        text = render_stop_confirmation(name)
        with self._store.transaction():
            confirmation = self._store.add_confirmation(
                None,
                "stop",
                job_id=None,
                plate=None,
                gate_hash=None,
                payload_json=json.dumps(payload),
                now=self._clock().timestamp(),
            )
            self._enqueue(
                "stop_confirm",
                text,
                f"stop|{_id_tag(confirmation.id)}",
                buttons=stop_buttons(confirmation.id),
                expires_at=confirmation.expires_at,
                ref=f"confirm:{confirmation.id}",
            )
        log.info("stop confirmation sent")
        return StopRequest(confirmation.id, text)

    async def _on_stop_press(self, press: Press) -> None:
        """``stop:ask:<task id>`` asks, ``stop:<id>:go`` sends ``stop`` at most once, ``:cancel`` cancels."""
        parsed = _stop_press(press.button_id)
        if parsed is None:
            log.warning("malformed stop button ignored")
            return
        key, action = parsed
        if action == "ask":
            await self._on_stop_ask(key)
            await self._put_control(key)
            return
        confirmation = self._store.confirmation(key)
        if confirmation is None or confirmation.kind != "stop":
            log.warning("stop press for an unknown confirmation ignored")
            return
        if action == "cancel":
            if self._store.cancel_confirmation(key):
                self._store.set_confirmation_outcome(key, "cancelled")
                await self._notifier.edit(press.message_id, STOP_CANCELLED_TEXT)
            else:
                await self._answer_spent(press, key, _STOP_SPENT_TEXTS)
            return
        # The claim comes first: a double press, a replay after a restart or a press on an
        # expired confirmation gets nothing past this line.
        claimed = self._store.claim_confirmation(key, self._clock().timestamp())
        if claimed is None:
            await self._answer_spent(press, key, _STOP_SPENT_TEXTS)
            return
        outcome, text = await self._stop_claimed(claimed)
        try:
            self._store.set_confirmation_outcome(key, outcome)
        except Exception:
            log.exception("recording a stop outcome failed")
        log.info("stop press: %s (via %s)", outcome, press.via)
        await self._notifier.edit(press.message_id, text)
        self._note_press(press, text, done=outcome == "sent")

    async def _stop_claimed(self, confirmation: Any) -> tuple[str, str]:
        """(outcome, the owner's answer) of a claimed stop. Sends ``stop`` at most once."""
        try:
            payload = json.loads(confirmation.payload_json)
        except ValueError:
            payload = None
        task_id = payload.get("task_id") if isinstance(payload, dict) else None
        name = payload.get("subtask_name") if isinstance(payload, dict) else None
        if not isinstance(task_id, str) or not isinstance(name, str):
            return "refused:internal", f"Остановка не отправлена: {INTERNAL_TEXT}"
        if not self.state_fresh:
            await self._refresh_state()
        # Synchronous from here on: no await between the checks and the one send.
        problem = self._stop_problem(task_id, name, payload)
        if problem is not None:
            return f"refused:{problem.reason}", problem.text
        link = self._link
        assert link is not None  # _stop_problem
        try:
            link.stop_print()
        except PrinterNotConnected:
            return "refused:not_connected", STOP_NOT_CONNECTED_TEXT
        except Exception:
            # Raised after the publish may have happened: never sent again, the owner looks.
            log.exception("sending stop raised, it may have reached the printer")
            return "unconfirmed", STOP_UNSURE_TEXT
        return "sent", STOP_SENT_TEXT

    async def _on_control_press(self, press: Press) -> None:
        """``pause:<task id>`` pauses, ``resume:<task id>`` resumes, each only for the current print
        and in its state. The message's buttons are put back after the press either way."""
        parsed = _control_press(press.button_id)
        assert parsed is not None  # _handle_press
        action, task_id = parsed
        if not self.state_fresh:
            await self._refresh_state()
        refusal = self._control_refusal(action, task_id)
        if refusal is None:
            link = self._link
            assert link is not None  # _control_refusal
            try:
                if action == "pause":
                    link.pause()
                    self._mark_owner_pause(self._state)
                else:
                    link.resume()
                    self._resumed[task_id] = self._clock().timestamp()
                log.info("%s sent from its button (via %s)", action, press.via)
            except PrinterNotConnected:
                refusal = STOP_NOT_CONNECTED_TEXT.replace("остановка", "команда")
        if refusal is not None:
            log.info("%s press refused (via %s)", action, press.via)
            self._enqueue("control_refused", f"{'⏸' if action == 'pause' else '▶️'} {refusal}", f"control|{uuid.uuid4().hex}")
            self._note_press(press, refusal)
        # The buttons follow the printer's reports, never what was asked: until the printer says
        # PAUSE the message keeps Pause, so a label never offers what the press would refuse.
        await self._put_control(task_id)

    def _control_refusal(self, action: str, task_id: str) -> str | None:
        """Why a pause or resume press can't be sent now, None when it can."""
        if self._link is None or self._link_status is not LinkStatus.CONNECTED:
            return STOP_NOT_CONNECTED_TEXT.replace("остановка", "команда")
        if not self.state_fresh:
            return STOP_NOT_FRESH_TEXT.replace("остановка", "команда")
        state = self._state
        if self.print_key(state) != task_id:
            return CONTROL_OTHER_TEXT
        if action == "pause" and state.gcode_state != "RUNNING":
            return CONTROL_NOT_RUNNING_TEXT
        if action == "resume":
            if state.gcode_state != "PAUSE":
                return CONTROL_NOT_PAUSED_TEXT
            sent_at = self._resumed.get(task_id)
            if sent_at is not None and self._clock().timestamp() - sent_at < RESUME_RETRY_S:
                return CONTROL_RESUME_SENT_TEXT
        return None

    # -- auto resume (owner 2026-12-10) ------------------------------------------------

    def _on_pause(self, state: PrinterState, at: datetime) -> None:
        """A report brought PAUSE: log the printer's reason, and with ``auto_resume`` on resume at once a
        pause that is neither the owner's nor an emergency (``pause_reason.classify``). The owner learns
        it from the pause message (``_pause_note``) and the printer's resume (``_resumed_text``)."""
        log.info("printer paused: %s", raw_fields(state))
        self._pause_note = None
        if not self._settings.auto_resume:
            return
        key = self.print_key(state)
        record = self._auto if key is not None and self._auto.get("key") == key else {}
        reason = classify(state, self._settings.auto_resume_stages, owner_pause=record.get("owner_at") is not None)
        identity = event_identity(state)
        if reason.kind == "unknown":
            log.info("pause not resumed automatically: its reason is not known")
            self._pause_note = (identity, None, PAUSE_UNKNOWN_TEXT.format(raw=md_literal(reason.text)))
            return
        title = f"{PAUSE_TITLE}: {md_literal(reason.text)}"
        if reason.kind != "resumable":
            log.info("pause not resumed automatically: %s's pause", reason.kind)
            self._pause_note = (identity, title, None)
            return
        held = self._auto_resume_held(key, record, at.timestamp())
        if held is not None:
            log.info("auto resume held: %s", held[0])
            self._pause_note = (identity, title, AUTO_RESUME_HELD_TEXT.format(why=held[1]))
            return
        assert key is not None  # _auto_resume_held
        self._pause_note = (identity, title, AUTO_RESUME_SENT_TEXT)
        task = asyncio.create_task(self._auto_resume(key), name="bambu-auto-resume")
        self._press_tasks.add(task)
        task.add_done_callback(self._press_tasks.discard)

    async def _auto_resume(self, key: str) -> None:
        """Resume the pause of ``key``'s print after a second look at the printer: its error may come
        in a report after the one with PAUSE. The owner is told when it is not resumed after all."""
        await self._sleep(self._resume_settle_s)
        await self._refresh_state()
        # Synchronous from here on: no await between the checks and the one send.
        state = self._state
        if self.state_fresh and (state.gcode_state != "PAUSE" or self.print_key(state) != key):
            log.info("auto resume dropped: the print is not paused any more")
            return
        record = self._auto if self._auto.get("key") == key else {}
        reason = classify(state, self._settings.auto_resume_stages, owner_pause=record.get("owner_at") is not None)
        now = self._clock().timestamp()
        if reason.kind != "resumable":
            held: tuple[str, str] | None = (f"{reason.kind}'s pause", md_literal(reason.text))
        else:
            held = self._auto_resume_held(key, record, now)
        if held is None:
            link = self._link
            assert link is not None  # _auto_resume_held
            before = self._auto
            count = int(record.get("count", 0)) + 1
            # Counted before the send: a resume that may have left is never sent past the limits.
            self._save_auto({"key": key, "count": count, "last": now, "owner_at": None})
            try:
                link.resume()
            except PrinterNotConnected:
                self._save_auto(before)
                held = ("the link is not connected", "принтер не на связи")
        if held is not None:
            log.info("auto resume held: %s", held[0])
            self._enqueue("auto_resume_held", f"{PAUSE_TITLE}. {AUTO_RESUME_HELD_TEXT.format(why=held[1])}",
                          f"auto-resume-held|{key}|{int(now)}")
            return
        self._resumed[key] = now  # the owner's Resume press right after says it was sent
        self._auto_resumed[key] = (reason.text, now)
        log.info("auto resume sent (%d of %d for this print)", count, AUTO_RESUME_MAX)

    def _auto_resume_held(self, key: str | None, record: Mapping[str, Any], now: float) -> tuple[str, str] | None:
        """Why the auto resume may not be sent now (English for the log, Russian for the owner), None when it may."""
        if key is None:
            return "the print has no control key", "не могу отличить эту печать от другой"
        if self._link is None or not self.state_fresh:
            return "the link is not connected", "принтер не на связи"
        if int(record.get("count", 0)) >= AUTO_RESUME_MAX:
            return f"{AUTO_RESUME_MAX} auto resumes for this print already", f"уже {AUTO_RESUME_MAX} раза за эту печать"
        last = record.get("last")
        if isinstance(last, int | float) and now - last < AUTO_RESUME_GAP_S:
            minutes = max(1, int((now - last) // 60))
            return f"the last auto resume was {minutes} min ago", f"прошлое автопродолжение было {minutes} мин назад"
        return None

    def _mark_owner_pause(self, state: PrinterState) -> None:
        """The service sent this print's pause (the owner's button or pause_print): never resumed by itself."""
        key = self.print_key(state)
        if key is None:
            return
        record = self._auto if self._auto.get("key") == key else {"key": key, "count": 0, "last": None}
        self._save_auto({**record, "owner_at": self._clock().timestamp()})

    def _forget_owner_pause(self, prev: PrinterState, new: PrinterState, at: datetime) -> None:
        """The service's pause is over once the printer leaves PAUSE, or runs on without taking it."""
        owner_at = self._auto.get("owner_at")
        if not isinstance(owner_at, int | float) or new.gcode_state in ("PAUSE", "UNKNOWN"):
            return
        if prev.gcode_state == "PAUSE" or at.timestamp() - owner_at > OWNER_PAUSE_WAIT_S:
            self._save_auto({**self._auto, "owner_at": None})

    def _save_auto(self, record: dict[str, Any]) -> None:
        self._auto = record
        self._store.set_meta(AUTO_RESUME_META, json.dumps(record))

    def _pause_seen_late(self, state: PrinterState, at: datetime, events: Sequence[Event]) -> list[Event]:
        """A PAUSE first seen after a start of the service or a link drop: its message with the reason,
        unless the detector announces it or it went out before."""
        if any(e.kind is EventKind.PAUSED for e in events) or not (state.subtask_name or state.task_id):
            return []
        event = next_repeat(Event(EventKind.PAUSED, event_identity(state), at, state), self._store)
        resumed = next_repeat(Event(EventKind.RESUMED, event.identity, at, state), self._store)
        if event.repeat > resumed.repeat:  # the last pause told on this layer was not seen to end: this one
            return []
        self._store.seen_add(event.dedupe_key)
        return [event]

    def _pause_text(self, event: Event, text: str) -> str:
        """The pause message with its reason and what the service did about it."""
        note = self._pause_note
        if note is None or note[0] != event.identity:
            return text
        _identity, title, line = note
        lines = text.split("\n")
        if title is not None:
            lines[0] = title
        if line is not None:
            lines.append(line)
        return "\n".join(lines)

    def _resumed_text(self, event: Event, text: str) -> str:
        """The printer's resume after an auto resume: «продолжена автоматически» and the pause's reason."""
        key = self.print_key(event.state)
        sent = self._auto_resumed.pop(key, None) if key is not None else None
        if sent is None or event.at.timestamp() - sent[1] > AUTO_RESUMED_SAY_S:
            return text
        lines = text.split("\n")
        lines[0] = f"{AUTO_RESUMED_TITLE}: {md_literal(sent[0])}"
        return "\n".join(lines)

    async def _put_control(self, task_id: str) -> None:
        """Put a print's control message back as it was sent, with the buttons for the printer's
        state (Pause or Resume), or with none once that print is over."""
        sent = self._store.sent_message(f"control:{task_id}")
        if sent is None:
            return
        state = self._state
        live = self.print_key(state) == task_id and state.gcode_state in self._settings.profile.stoppable_states
        if live:
            paused = state.gcode_state == "PAUSE"
            self._control[task_id] = paused
            buttons = _control_rows(task_id, paused)
        else:
            self._control.pop(task_id, None)
            self._resumed.pop(task_id, None)
            buttons = []
        await self._notifier.edit(sent.message_id, sent.text, buttons=buttons)

    def _restore_control(self, state: PrinterState) -> None:
        """After a start of the service mid-print: follow the print's control message again. It was
        tracked in memory from its STARTED, which a restart does not announce again. Taken as sent
        (Pause), so ``_sync_control`` puts Resume on it now if the printer is paused."""
        key = self.print_key(state)
        if key is None or key in self._control or state.gcode_state not in self._settings.profile.stoppable_states:
            return
        if self._store.sent_message(f"control:{key}") is not None:
            self._control[key] = False

    def _sync_control(self, state: PrinterState) -> None:
        """After a state report: control messages whose buttons no longer fit the printer get
        them changed (a pause from the printer's screen shows Resume, an ended print none)."""
        current = self.print_key(state)
        if state.gcode_state != "PAUSE" and current is not None:
            self._resumed.pop(current, None)
        for task_id, paused in list(self._control.items()):
            live = current == task_id and state.gcode_state in self._settings.profile.stoppable_states
            if live and paused == (state.gcode_state == "PAUSE"):
                continue
            if not live:
                self._control.pop(task_id, None)
            else:
                self._control[task_id] = state.gcode_state == "PAUSE"
            task = asyncio.create_task(self._put_control(task_id), name="bambu-control-buttons")
            self._press_tasks.add(task)
            task.add_done_callback(self._press_tasks.discard)

    async def _on_stop_ask(self, task_id: str) -> None:
        """The "Остановить…" button of a print this service started: a new stop confirmation."""
        if not self.state_fresh:
            await self._refresh_state()
        problem = self._stop_problem()
        if problem is None and self.print_key() != task_id:
            problem = _StopProblem("print_over", "the print of this button is over", STOP_OVER_TEXT)
        if problem is not None:
            log.info("stop ask press refused: %s", problem.reason)
            self._enqueue("stop_refused", f"⏹ {problem.text}", f"stop-ask|{uuid.uuid4().hex}")
            return
        self._ask_stop()


def _id_tag(confirm_id: str) -> str:
    """A confirmation's stand-in for dedupe keys: the id itself never leaves the database."""
    return hashlib.sha256(confirm_id.encode("ascii")).hexdigest()[:16]


def _control_task(task_id: str | None) -> bool:
    """Whether a print's task id can carry control buttons: digits, and not "0", which the
    printer reports for prints without a task of their own and so tells no two prints apart."""
    return bool(task_id) and task_id != "0" and TASK_ID_RE.fullmatch(task_id) is not None


def _plain(text: str) -> str:
    """A Markdown-escaped line as plain text, for the Mini App."""
    return re.sub(r"\\(.)", r"\1", text)


# A print's control key: its task id, or "l" + 12 hex for a print without a usable one.
_KEY = r"[0-9]{1,19}|l[0-9a-f]{12}"
_KEY_RE = re.compile(_KEY, re.ASCII)
_CONTROL_PRESS_RE = re.compile(rf"(pause|resume):({_KEY})", re.ASCII)
_SNAP_PRESS_RE = re.compile(rf"snap:({_KEY})", re.ASCII)


def _control_rows(key: str, paused: bool) -> list[list[Button]]:
    """The STARTED message's buttons: pause or resume and the stop question, then a camera frame."""
    return [*control_buttons(key, paused), *snap_buttons(key)]


def _snap_press(button_id: str) -> str | None:
    """The print key of a ``snap:<key>`` button, else None."""
    match = _SNAP_PRESS_RE.fullmatch(button_id)
    return match.group(1) if match else None


def _task_start(task_id: str | None) -> str | None:
    """``task:`` and the UTC second a task id of ``_new_task_id`` stands for, None if it is no such second."""
    try:
        at = datetime.fromtimestamp(int(task_id or ""), UTC)
    except (ValueError, OverflowError, OSError):
        return None
    return TASK_START_PREFIX + at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_issued_tasks(store: Store) -> list[str]:
    """The task ids this service sent (``_new_task_id``), [] when absent or unreadable."""
    try:
        data = json.loads(store.get_meta(ISSUED_TASKS_META) or "[]")
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return [t for t in data if isinstance(t, str) and t.isascii() and t.isdigit() and len(t) <= 18]


def _load_auto_resume(store: Store) -> dict[str, Any]:
    """The auto resume record kept in meta, {} when absent or unreadable."""
    try:
        data = json.loads(store.get_meta(AUTO_RESUME_META) or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("key"), str):
        return {}
    count, last, owner_at = data.get("count"), data.get("last"), data.get("owner_at")
    if type(count) is not int or not all(v is None or type(v) in (int, float) for v in (last, owner_at)):
        return {}
    return {"key": data["key"], "count": count, "last": last, "owner_at": owner_at}


def _load_local_key(store: Store) -> tuple[tuple[str, str, str], str] | None:
    """The local control key kept in meta, None when absent or unreadable."""
    try:
        data = json.loads(store.get_meta(LOCAL_KEY_META) or "null")
        identity, key = tuple(data["identity"]), data["key"]
    except (ValueError, TypeError, KeyError):
        return None
    if len(identity) != 3 or not all(isinstance(p, str) for p in identity) or not isinstance(key, str):
        return None
    return (identity, key) if _KEY_RE.fullmatch(key) and key.startswith("l") else None


def _control_press(button_id: str) -> tuple[str, str] | None:
    """(``pause`` or ``resume``, task id) of a control button, else None."""
    match = _CONTROL_PRESS_RE.fullmatch(button_id)
    return (match.group(1), match.group(2)) if match else None


def _stop_press(button_id: str) -> tuple[str, str] | None:
    """(task id, ``ask``) of ``stop:ask:<task id>``, (confirmation id, ``go`` or ``cancel``)
    of ``stop:<id>:<action>``, else None."""
    parts = button_id.split(":")
    if len(parts) != 3 or parts[0] != "stop":
        return None
    if parts[1] == "ask":
        return (parts[2], "ask") if _KEY_RE.fullmatch(parts[2]) else None
    if parts[2] not in ("go", "cancel") or not _CONFIRM_ID_RE.fullmatch(parts[1]):
        return None
    return parts[1], parts[2]


def _nozzle_text(value: object) -> str:
    """A nozzle diameter as the manifest and the gate spell it: "0.4"."""
    try:
        number = float(str(value))
    except ValueError:
        return str(value or "")
    return f"{number:g}" if math.isfinite(number) else str(value)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _pin_file(path: Path) -> Path | None:
    """A private hard link to ``path`` (a streamed copy where links fail), None when it is gone.

    The press hashes, reads and uploads this one: a prepare fetching the same name meanwhile
    replaces the cache entry, never the file the press checked.
    """
    pinned = path.with_name(f".{path.name}.{_secrets.token_hex(8)}.upload")
    try:
        os.link(path, pinned)
    except FileNotFoundError:
        return None
    except OSError:
        try:
            shutil.copyfile(path, pinned)
        except FileNotFoundError:
            with contextlib.suppress(OSError):
                pinned.unlink()
            return None
    return pinned


def sliced_on_server(settings: Settings, job: Job) -> bool:
    """The job's sliced file is in the print cache (its sha256 is checked when it is printed)."""
    if job.status != "sliced" or not job.sliced_file:
        return False
    path = Path(settings.data_dir) / PRINT_CACHE_DIR / job.sliced_file
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _sha256_if_file(path: Path) -> str | None:
    try:
        return _sha256_file(path) if path.is_file() else None
    except OSError:
        return None


def _start_press(button_id: str) -> tuple[str, str] | None:
    """(confirmation id, ``go`` or ``cancel``) of a ``start:<id>:<action>`` button, else None."""
    parts = button_id.split(":")
    if len(parts) != 3 or parts[0] != "start" or parts[2] not in ("go", "cancel"):
        return None
    if not _CONFIRM_ID_RE.fullmatch(parts[1]):
        return None
    return parts[1], parts[2]


def _print_press(button_id: str) -> tuple[int, int | None] | None:
    """(job id, plate or None) of ``job:<id>:print`` and ``job:<id>:print:<n>``, else None."""
    parts = button_id.split(":")
    if len(parts) not in (3, 4) or parts[0] != "job" or parts[2] != "print":
        return None
    numbers = [parts[1], *parts[3:]]
    if not all(p.isascii() and p.isdigit() and len(p) <= 9 for p in numbers):
        return None
    plate = int(parts[3]) if len(parts) == 4 else None
    if plate is not None and not 1 <= plate <= 50:
        return None
    return int(parts[1]), plate


def _slot_press(button_id: str) -> tuple[int, int] | None:
    """(job id, slot number) of a ``job:<id>:slot:<n>`` button, None for any other button."""
    parts = button_id.split(":")
    if len(parts) != 4 or parts[0] != "job" or parts[2] != "slot":
        return None
    if not all(p.isascii() and p.isdigit() for p in (parts[1], parts[3])):
        return None
    job_id, number = int(parts[1]), int(parts[3])
    try:
        slot_position(number)
    except ValueError:
        return None
    return job_id, number


def _fpick_press(button_id: str) -> tuple[int, int] | None:
    """(job id, filament index) of a ``job:<id>:fpick:<n>`` button."""
    parts = button_id.split(":")
    if len(parts) != 4 or parts[0] != "job" or parts[2] != "fpick":
        return None
    if not all(p.isascii() and p.isdigit() for p in (parts[1], parts[3])):
        return None
    index = int(parts[3])
    return (int(parts[1]), index) if 1 <= index <= 16 else None


def _fslot_press(button_id: str) -> tuple[int, int, int] | None:
    """(job id, filament index, slot) of a ``job:<id>:fslot:<n>:<slot>`` button (AMS slots only)."""
    parts = button_id.split(":")
    if len(parts) != 5 or parts[0] != "job" or parts[2] != "fslot":
        return None
    if not all(p.isascii() and p.isdigit() for p in (parts[1], parts[3], parts[4])):
        return None
    index, number = int(parts[3]), int(parts[4])
    if not 1 <= index <= 16 or not 1 <= number <= MAX_SLOT_NUMBER:
        return None
    return int(parts[1]), index, number


def _goal_press(button_id: str) -> tuple[int, str] | None:
    """(job id, goal key) of a ``job:<id>:goal:<key>`` button, None for any other button."""
    parts = button_id.split(":")
    if len(parts) != 4 or parts[0] != "job" or parts[2] != "goal":
        return None
    if not (parts[1].isascii() and parts[1].isdigit()) or parts[3] not in GOAL_KEYS:
        return None
    return int(parts[1]), parts[3]


def _eval_press(button_id: str) -> int | None:
    """The job id of a ``job:<id>:eval`` button, None for any other button."""
    parts = button_id.split(":")
    if len(parts) != 3 or parts[0] != "job" or parts[2] != "eval":
        return None
    if not (parts[1].isascii() and parts[1].isdigit() and len(parts[1]) <= 18):
        return None
    return int(parts[1])


def _unload_press(button_id: str) -> int | None:
    """The record time of a ``feed:unloaded:<at>`` button, None for any other button."""
    parts = button_id.split(":")
    if len(parts) != 3 or parts[:2] != ["feed", "unloaded"]:
        return None
    if not (parts[2].isascii() and parts[2].isdigit() and len(parts[2]) <= 18):
        return None
    return int(parts[2])


def _reset_press(button_id: str) -> int | None:
    """The job id of a ``job:<id>:reset`` button, None for any other button."""
    parts = button_id.split(":")
    if len(parts) != 3 or parts[0] != "job" or parts[2] != "reset":
        return None
    if not (parts[1].isascii() and parts[1].isdigit() and len(parts[1]) <= 18):
        return None
    return int(parts[1])


def _variant_press(button_id: str) -> tuple[int, int] | None:
    """(job id, variant number) of a ``job:<id>:variant:<n>`` button, None for any other button."""
    parts = button_id.split(":")
    if len(parts) != 4 or parts[0] != "job" or parts[2] != "variant":
        return None
    if not (parts[1].isascii() and parts[1].isdigit() and len(parts[1]) <= 18):
        return None
    if not (parts[3].isascii() and parts[3].isdigit() and len(parts[3]) <= 2):
        return None
    return int(parts[1]), int(parts[3])


def _progress_entry(entry: dict[str, Any]) -> dict[str, Any]:
    ok = entry.get("status") == "ok"
    return {"n": entry["n"], "ok": ok, "minutes": entry.get("minutes") if ok else None,
            "grams": entry.get("grams") if ok else None, "cost": entry.get("cost") if ok else None}


def _slots_record(plan: SlicePlan) -> dict[str, Any]:
    """The slice result's ``slots`` and ``declared`` for a multi-colour slice, ``{}`` for one filament."""
    if not plan.choices:
        return {}
    return {
        "slots": {
            str(i): {"ams": c.ams, "slot": c.slot, "spool_id": c.spool_id, "tray_type": c.tray_type}
            for i, c in sorted(plan.choices.items())
        },
        "declared": len(plan.presets),
    }


def _presets_record(plan: SlicePlan) -> list[dict[str, Any]]:
    """The slice result's ``filament_presets``: per filament the generated preset's name and the sha256 of
    its base and overrides, both None for a filament without a linked spool (it slices on its own preset)."""
    count = len(plan.presets) if plan.choices else 1
    out: list[dict[str, Any]] = []
    for index in range(1, count + 1):
        res = plan.resolutions[index - 1] if index <= len(plan.resolutions) else None
        if res is None:
            out.append({"index": index, "name": None, "values_sha256": None})
            continue
        canonical = json.dumps({"base": res.base, "values": res.overrides()}, sort_keys=True, separators=(",", ":"))
        out.append({"index": index, "name": res.preset_name, "values_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest()})
    return out


def _target_slots(target: _PrintTarget) -> dict[int, int] | None:
    """{filament index: owner's slot number} a multi-colour confirmation is bound to."""
    if not target.choices:
        return None
    return {
        i: slot_number(c.ams, c.slot) if c.ams is not None and c.slot is not None else -1
        for i, c in target.choices.items()
    }


def _target_spools(target: _PrintTarget) -> dict[int, int]:
    """The spools a start uses now, by filament index (0: a single-colour print's)."""
    if target.choices:
        return {i: s.id for i, s in target.spools_by_filament.items() if s is not None}
    return {0: target.spool.id} if target.spool is not None else {}


def _target_feeds(target: _PrintTarget) -> list[tuple[int, int] | None]:
    """(ams, slot) per declared filament for ``project_file``; None for an unused one."""
    out: list[tuple[int, int] | None] = []
    for i in range(1, target.declared + 1):
        c = target.choices.get(i)
        out.append((c.ams, c.slot) if c is not None and c.ams is not None and c.slot is not None else None)
    return out


def _merged_slots(job: Job, slots: Mapping[int, int] | None) -> dict[int, int] | None:
    """The job's stored slots with the owner's new ones over them; None when neither has any."""
    merged = {**slots_from_json(job.slots_json), **(slots or {})}
    return merged or None


def _chosen_fields(
    slot: int | None, goal: tuple[str, str | None] | None, slots: Mapping[int, int] | None = None
) -> dict[str, Any]:
    """Job fields for the owner's slot(s) and goal: a new goal drops the chosen variant and the
    evaluation (its variants were scored for the old goal)."""
    chosen: dict[str, Any] = {"slot": slot} if slot is not None else {}
    if slots:
        chosen["slots_json"] = slots_to_json(slots)
    if goal is not None:
        chosen.update(goal_json=goal_record(*goal), variant_json=None, variants_json=None)
    return chosen


def _variants(job: Job) -> dict | None:
    """The job's last evaluation run (``jobs.variants_json``), None when it has none."""
    try:
        data = json.loads(job.variants_json or "null")
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("variants"), list):
        return None
    if not all(isinstance(v, dict) and type(v.get("n")) is int for v in data["variants"]):
        return None
    return data


def _loads_dict(text: str | None) -> dict | None:
    try:
        value = json.loads(text or "null")
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _explicit(job: Job) -> dict[str, object]:
    """The owner's explicit settings stored with the job (``explicit_json``), {} when none."""
    return _loads_dict(job.explicit_json) or {}


def _failed_record(previous: str | None, error: str, at: datetime) -> str:
    """``variants_json`` after a run that failed or was cut off: state ``failed`` with the
    English ``error`` and when. A previous run's variants stay (their buttons still work),
    but the state says they are not this run's result."""
    data = _loads_dict(previous) or {}
    if data.get("state") == "running":
        data = {}
    record = {k: v for k, v in data.items() if k not in ("state", "error", "failed_at")}
    record.update(state="failed", error=error, failed_at=at.astimezone(UTC).isoformat())
    return json.dumps(record, ensure_ascii=False)


def _chosen_entry(data: dict) -> dict | None:
    """The chosen variant of an evaluation when it sliced, with usable minutes and grams."""
    entry = next((v for v in data["variants"] if v.get("n") == data.get("chosen")), None)
    if entry is None or entry.get("status") != "ok" or not isinstance(entry.get("settings"), dict):
        return None
    for key in ("minutes", "grams"):
        value = entry.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            return None
    return entry


def _eval_marker(job: Job) -> dict | None:
    """The running marker an evaluation run keeps in ``variants_json``, None when none runs."""
    data = _loads_dict(job.variants_json)
    return data if data is not None and data.get("state") == "running" else None


def _last_primary(history: list[Job], name: str, exclude_id: int | None = None) -> str | None:
    """The primary goal of the job ``last_settings`` takes the settings from (``history`` newest
    first, ``exclude_id`` skipped as there)."""
    for job in history:
        if job.name != name or job.status != "sliced" or job.id == exclude_id or not job.settings_json:
            continue
        try:
            if not isinstance(json.loads(job.settings_json), dict):
                continue
            return job_goal(job, parse_manifest(json.loads(job.manifest_json)))[0]
        except (ValueError, RecursionError, ManifestError):
            return None
    return None


def _variant(job: Job) -> dict | None:
    """The job's chosen evaluation variant (a settings layer), None when it has none."""
    try:
        variant = json.loads(job.variant_json or "null")
    except (ValueError, RecursionError):
        return None
    return variant if isinstance(variant, dict) else None


def _proposal(
    job: Job,
    plan: SlicePlan,
    cost: CostBreakdown | CurrencyMismatch | None,
    symbol: str,
    *,
    code: str | None = None,
    stale: bool = False,
    tips: Sequence[str] = (),
    material: Sequence[str] = (),
) -> tuple[str, list[list[Button]]]:
    """The proposal's text and buttons: slice and change, the slot rows, the goal rows and,
    for a part, «Подобрать», then the variant row after an evaluation. At most
    ``MAX_BUTTONS``: the slot rows give way, and the goal rows to the variant row.
    ``stale``: the cost's time is from a slice made with other settings. ``tips``: one
    owner tip per filament, each a «Совет:» line after the source lines. ``material``: the
    material lines (``Service._material_lines``), after the warnings."""
    explicit = _explicit(job)
    text = render_proposal(
        job, plan.settings, plan.choice, plan.plate_type, None, cost, symbol=symbol, goal=plan.goal,
        stale_minutes=stale, explicit=explicit,
    )
    if plan.choices:
        colours = {f.index: f.color for f in used_filaments(plan.manifest)}
        text = "\n".join([text, *filament_lines(plan.choices, colours)])
    text = "\n".join([text, *_copies_lines(plan), *_source_lines(plan), *_layer_lock_lines(plan), *tip_lines(tips)])
    for warning in (goal_warning(plan.goal[0], plan.settings), _preset_warning(plan)):
        if warning:
            text = f"{text}\n{warning}"
    text = "\n".join([text, *material])
    choice = plan.choice
    chosen = None
    if choice.ams is not None and choice.slot is not None:
        chosen = slot_number(choice.ams, choice.slot)
    data = _variants(job)
    variants = variant_buttons(job.id, data["variants"], data.get("chosen")) if data is not None else []
    if data is not None:
        table = render_variants(
            data["variants"], data.get("chosen"), symbol, code=code, strength_unknown=bool(data.get("strength_unknown"))
        )
        text = "\n".join([text, *table])
    head = [Button(f"job:{job.id}:slice", SLICE_BUTTON_TEXT), Button(f"job:{job.id}:change", CHANGE_BUTTON_TEXT)]
    goals = goal_buttons(job.id, plan.goal[0])
    evaluate = eval_buttons(job.id) if plan.manifest.kind == "part" else []
    reset = reset_buttons(job.id) if explicit else []
    fixed = len(head) + sum(len(r) for r in (*evaluate, *variants, *reset))
    # A multi-colour job shows a «Цвет N» button per colour instead of the slot rows.
    slots = len(plan.choices) if plan.choices else len(plan.usable)
    if variants and fixed + sum(len(r) for r in goals) + slots > MAX_BUTTONS:
        goals = []  # spec 5.8: after an evaluation the variant row replaces the goal rows
    elif reset and fixed + sum(len(r) for r in goals) + slots > MAX_BUTTONS:
        goals = _without_one_goal(goals, plan.goal[0])  # the reset button takes a goal's place
    if plan.choices and fixed + sum(len(r) for r in goals) + slots > MAX_BUTTONS:
        goals = []  # every colour needs its button to be printable; goals stay settable over MCP
    room = MAX_BUTTONS - fixed - sum(len(r) for r in goals)
    if plan.choices:
        indexes = sorted(plan.choices)
        if len(indexes) > room:
            log.warning("job %d: %d colours, only %d «Цвет N» buttons fit", job.id, len(indexes), room)
        picks = filament_pick_buttons(job.id, indexes[: max(room, 0)])
        rows = [head, *picks, *goals, *evaluate, *variants, *reset]
        return text, rows
    rows = [head, *slot_buttons(job.id, plan.usable, chosen, room), *goals, *evaluate, *variants, *reset]
    return text, rows


def _copies_lines(plan: SlicePlan) -> list[str]:
    """A line for a part with copies: each is its own object, so the printer can skip one."""
    n = plan.manifest.copies if plan.manifest.kind == "part" else 1
    return [f"🧩 Копий на столе: {n}, любую можно пропустить на принтере"] if n > 1 else []


def _layer_lock_lines(plan: SlicePlan) -> list[str]:
    """A line when the CAD part needs its layer height: kept, or the owner chose another."""
    m = plan.manifest
    if not m.layer_locked or m.layer_mm is None:
        return []
    why = "; ".join(m.layer_locked)
    layer = plan.settings.get("layer_height")
    if isinstance(layer, int | float) and abs(float(layer) - m.layer_mm) < 1e-6:
        return [f"📐 слой {m.layer_mm:g} мм задан моделью: {why}"]
    return [f"⚠️ модель построена под слой {m.layer_mm:g} мм ({why}), а выбран {layer} мм: "
            "карманы и мостики лягут не по слоям"]


def _tips(plan: SlicePlan, catalogue: Catalogue) -> list[str]:
    """The first tip of each filament's spool line, in filament order. A line shows once
    (two filaments on one line), a spool without a line or with an unknown one shows none."""
    spools = (
        [plan.spools_by_filament.get(i) for i in sorted(plan.choices)] if plan.choices else [plan.spool]
    )
    tips: list[str] = []
    seen: set[str] = set()
    for spool in spools:
        if spool is None or not spool.line_id or spool.line_id in seen:
            continue
        seen.add(spool.line_id)
        tips += catalogue.tips(spool.line_id)[:1]
    return tips


def _source_lines(plan: SlicePlan) -> list[str]:
    """Where each filament's preset and values come from. An unlinked spool is marked as a
    hand-made preset, so the missing calibration is visible. No spool: no line."""
    if not plan.choices:
        if not plan.resolutions:
            return []
        return filament_source_lines(plan.resolutions[0], plan.filament or "")
    lines: list[str] = []
    for i in sorted(plan.choices):
        if i > len(plan.resolutions):
            continue
        lines += filament_source_lines(plan.resolutions[i - 1], plan.presets[i - 1], f"Цвет {i}: ")
    return lines


def _without_one_goal(rows: list[list[Button]], current: str) -> list[list[Button]]:
    """The goal rows less their last button that is not the ``current`` goal."""
    flat = [b for row in rows for b in row]
    drop = next(i for i in range(len(flat) - 1, -1, -1) if not flat[i].id.endswith(f":goal:{current}"))
    flat = flat[:drop] + flat[drop + 1:]
    return [flat[i : i + 4] for i in range(0, len(flat), 4)]


def _sliced_minutes(job: Job) -> dict[int, float] | None:
    """The minutes per plate of the job's last slice, None when it has none."""
    try:
        result = json.loads(job.result_json or "null")
    except (ValueError, RecursionError):
        return None
    plates = result.get("plates") if isinstance(result, dict) else None
    if not isinstance(plates, list):
        return None
    minutes: dict[int, float] = {}
    for p in plates:
        m = p.get("minutes") if isinstance(p, dict) else None
        if type(p.get("index") if isinstance(p, dict) else None) is not int:
            return None
        if type(m) not in (int, float) or not math.isfinite(m) or m < 0:
            return None
        minutes[p["index"]] = float(m)
    return minutes or None


def _cost_json(index: int, cost: CostBreakdown | CurrencyMismatch) -> dict[str, Any]:
    """A plate's predicted cost in the job result (the ``_uah`` names predate currencies)."""
    if isinstance(cost, CurrencyMismatch):
        return {"index": index, "currency": cost.expected, "error": cost.reason}
    return {
        "index": index,
        "filament_uah": cost.plastic.amount if cost.plastic is not None else None,
        "power_uah": cost.power.amount if cost.power is not None else None,
        "amort": cost.amort.amount if cost.amort is not None else None,
        "kwh": cost.kwh,
        "total_uah": cost.total.amount,
        "currency": cost.currency,
    }


def _job_key(job_id: int, what: str) -> str:
    """A fresh dedupe key: every proposal, summary and failure is its own message."""
    return f"job|{job_id}|{what}|{uuid.uuid4().hex}"


def _last_color(history: list[Job], name: str) -> str | None:
    """The slot colour of the newest sliced job of the part (``history`` newest first)."""
    for job in history:
        if job.name != name or job.status != "sliced" or not job.result_json:
            continue
        try:
            color = json.loads(job.result_json).get("slot", {}).get("color")
        except (ValueError, RecursionError, AttributeError):
            continue
        if isinstance(color, str) and color:
            return color
    return None


OLD_AGENT_TEXT = "обнови slice-agent на ПК: он не знает многоцветную нарезку"
OLD_AGENT_KB_TEXT = "обнови slice-agent на ПК: он не знает пресеты из базы"
OLD_AGENT_COMPILE_TEXT = "slice-agent на ПК старый: обнови его, чтобы применить роли детали, копии или башню"
OLD_AGENT_LAYERS_TEXT = "обнови slice-agent на ПК: он не умеет температуры по слоям для башни"
OLD_AGENT_COPIES_TEXT = "обнови slice-agent на ПК: он не умеет нарезать копии детали на своих местах"
COPIES_NO_SMALL_TEXT = "у детали уже несколько копий на столе: копии и башня здесь не нужны"
TOWER_NO_HEIGHT_TEXT = "высота детали неизвестна, башню для охлаждения не построить"
SMALL_SHARE = 0.3  # the summary offers copies or a tower when this share of the layers is slowed for cooling


def roles_on(job: Job, settings: Settings) -> bool:
    """Whether a slice of ``job`` applies its part roles: the owner's choice stored with the job
    (``compile_json["roles"]``) when made, else ``roles_default``."""
    chosen = (_loads_dict(job.compile_json) or {}).get("roles")
    return chosen if isinstance(chosen, bool) else settings.roles_default


def _small_choice(job: Job) -> Small:
    """The owner's small-part choice stored with the job (``compile_json``), none made: ``Small()``."""
    chosen = _loads_dict(job.compile_json) or {}
    copies = chosen.get("copies")
    if isinstance(copies, bool) or not isinstance(copies, int) or copies < 1:
        copies = 1
    return Small(copies=copies, tower=chosen.get("tower") is True)


def _with_small(job: Job, small: Small, settings: Settings) -> str:
    """``job``'s ``compile_json`` with the owner's small-part choice: copies and tower replaced, the roles
    choice kept. ``Small()`` clears both. ``ValueError`` for a job the part compiler never touches (a kit,
    a part whose manifest names no role map), copies outside 1..MAX_COPIES or a tower for a part of
    unknown height (``TOWER_NO_HEIGHT_TEXT``)."""
    if isinstance(small.copies, bool) or not isinstance(small.copies, int) or not 1 <= small.copies <= MAX_COPIES:
        raise ValueError(f"copies must be 1..{MAX_COPIES}")
    if small != Small():
        manifest = parse_manifest(json.loads(job.manifest_json))
        if manifest.kind == "kit" or manifest.roles is None:
            raise ValueError("copies and a cooling tower apply to a cad-workshop part (a manifest with a role map)")
        if manifest.copies > 1:
            raise ValueError(COPIES_NO_SMALL_TEXT)
        if needs_mapping(manifest):
            raise ValueError("copies and a cooling tower apply to a part printed with one filament")
        if small.tower and _known_height(settings, job, manifest) <= 0:
            raise ValueError(TOWER_NO_HEIGHT_TEXT)
    stored = _loads_dict(job.compile_json) or {}
    return json.dumps({
        "roles": stored.get("roles") if isinstance(stored.get("roles"), bool) else None,
        "copies": small.copies if small.copies > 1 else None,
        "tower": True if small.tower else None,
    })


def _with_roles(job: Job, roles: bool) -> str:
    """``job``'s ``compile_json`` with the owner's roles choice, the small-part choice kept.
    ``ValueError`` for a choice that is not a bool."""
    if not isinstance(roles, bool):
        raise ValueError(f"roles must be true or false, got {roles!r}")  # noqa: TRY004 -- callers map ValueError to a refusal
    small = _small_choice(job)
    return json.dumps({
        "roles": roles,
        "copies": small.copies if small.copies > 1 else None,
        "tower": True if small.tower else None,
    })


def _compile_fields(job: Job, small: Small | None, roles: bool | None, settings: Settings) -> dict[str, Any]:
    """The job fields that store the owner's roles and small-part choices (None: keep), {} when none
    is made. Raises what ``_with_roles`` and ``_with_small`` raise."""
    if roles is None and small is None:
        return {}
    if roles is not None:
        job = replace(job, compile_json=_with_roles(job, roles))
    if small is not None:
        job = replace(job, compile_json=_with_small(job, small, settings))
    return {"compile_json": job.compile_json}


def _small_press(action: str) -> Small | None:
    """The choice of a small-part offer button's action (``copies:<n>``, ``tower``, ``single``: none),
    None for any other."""
    if action == "tower":
        return Small(tower=True)
    if action == "single":
        return Small()
    kind, sep, raw = action.partition(":")
    if kind != "copies" or not sep or raw not in {str(n) for n in SMALL_COPIES}:
        return None
    return Small(copies=int(raw))


def _small_offer(job: Job, manifest: Manifest, lint: Mapping | None) -> Mapping | None:
    """The plate's lint entry when the summary offers copies or a tower, else None.

    Only for a part the compiler can change (its manifest names a role map), printed with one filament,
    with no copies or tower chosen yet, whose share of cooling-slowed layers is at least SMALL_SHARE.
    A choice is the owner's press: nothing is applied unasked."""
    if manifest.kind == "kit" or manifest.roles is None or needs_mapping(manifest) or manifest.copies > 1:
        return None
    if _small_choice(job) != Small() or not isinstance(lint, Mapping) or len(lint) != 1:
        return None
    found = next(iter(lint.values()))
    if not isinstance(found, Mapping):
        return None
    layers, cooling = found.get("layers"), found.get("cooling_layers")
    if isinstance(layers, bool) or isinstance(cooling, bool) or not isinstance(layers, int) or layers <= 0:
        return None
    if not isinstance(cooling, int) or cooling < 0:
        return None
    return found if cooling / layers >= SMALL_SHARE else None


def _known_height(settings: Settings, job: Job, manifest: Manifest) -> float:
    """The part's height: the role facts kept at intake (whether roles are on or not), else the
    manifest's ``bbox_mm``. 0 when neither says: no cooling tower then."""
    kept = rolemap.load(jobs_module.job_dir(settings, job.id))
    return kept[1].height_mm if kept is not None else _part_height(manifest)


def _part_height(manifest: Manifest) -> float:
    """The part's height from its manifest objects (``bbox_mm`` z), 0 when none says."""
    heights = [
        float(box[2])
        for plate in manifest.plates
        for obj in plate.objects
        if isinstance(box := obj.get("bbox_mm"), list) and len(box) == 3
        and isinstance(box[2], int | float) and not isinstance(box[2], bool)
    ]
    return max(heights, default=0.0)


def _preset_problem(plan: SlicePlan) -> tuple[str, str] | None:
    """(English error, Russian reason) when there is no filament preset to slice with."""
    if plan.choices:
        for index, choice in sorted(plan.choices.items()):
            spool = plan.spools_by_filament.get(index)
            preset = plan.presets[index - 1] if 0 < index <= len(plan.presets) else ""
            if choice.ams is None or spool is None or not preset.strip():
                return (
                    f"filament {index} has no slot with a filament preset",
                    f"для цвета {index} нет слота с катушкой и пресетом филамента",
                )
        return None
    if plan.filament is not None:
        return None
    choice = plan.choice
    if choice.ams is None or choice.slot is None:
        return "no loaded slot with a filament preset", "нет заправленного слота с пресетом филамента"
    n = slot_number(choice.ams, choice.slot)
    spool = plan.spool
    if spool is None:
        return (
            f"slot {n} has no spool mapped, so there is no filament preset",
            f"слот {n} не привязан к катушке, нет пресета филамента",
        )
    label = md_literal(f"{spool.brand} {spool.material} {spool.color_name}")
    return (
        f"spool {spool.id} in slot {n} has no filament preset",
        f"у катушки {spool.id} ({label}) в слоте {n} не указан пресет филамента",
    )


def _preset_warning(plan: SlicePlan) -> str | None:
    """The proposal's line for a slice that would stop before it starts."""
    problem = _preset_problem(plan)
    if problem is None:
        return None
    reason = problem[1]
    return f"⚠️ {reason[0].upper()}{reason[1:]}: нарезка не начнётся"


def _caption_len(text: str) -> int:
    """Length as Telegram counts it (UTF-16 code units), before Markdown escapes are removed."""
    return len(text.encode("utf-16-le")) // 2


# -- entry point ---------------------------------------------------------------


def build_notifier(secrets: Secrets, settings: Settings) -> Notifier:
    if settings.notify_url and secrets.notify_token:
        return ServiceNotifyClient(settings.notify_url, secrets.notify_token)
    log.warning("notify_url or NOTIFY_TOKEN not set, notifications go to the log only")
    return LogNotifier()


def build_slicer(
    secrets: Secrets, settings: Settings, http: httpx.AsyncClient
) -> tuple[SliceClient | None, GatewayWaker | None]:
    """slice-agent client and the PC waker. Without a gateway the PC must be awake already."""
    if not settings.slice_agent_url or not secrets.slice_agent_token:
        log.warning("slice_agent_url or SLICE_AGENT_TOKEN not set, jobs cannot be sliced")
        return None, None
    client = SliceClient(settings.slice_agent_url, secrets.slice_agent_token, http)
    if not settings.gateway_url or not secrets.gateway_key:
        log.warning("gateway_url or GATEWAY_KEY not set, the PC is not woken for slicing")
    return client, GatewayWaker(settings.gateway_url, secrets.gateway_key, http, ready=client.health)


def extra_coroutines(
    service: Service, secrets: Secrets, settings: Settings, store: Store
) -> list[Coroutine[Any, Any, None]]:
    """Coroutines that share the service's event loop: the MCP server."""
    return [mcp_server.serve(service, store, secrets, settings)]


async def _amain(secrets: Secrets, settings: Settings) -> None:
    load_builtin()  # an invalid catalogue fails the start, naming the file and the line
    store = Store(Path(settings.data_dir) / DB_NAME)
    store.migrate()
    settings = with_country(settings, store.country())  # its timezone, unless config.toml has one
    notifier = build_notifier(secrets, settings)
    http = httpx.AsyncClient(trust_env=False)  # LAN only: no proxies from the environment
    # Shop pages: a client of their own, never the LAN one (no keep-alive, no proxies, no redirects).
    prices_http = new_prices_client(settings.prices) if settings.prices.enabled else None
    slicer, waker = build_slicer(secrets, settings, http)
    service = Service(
        secrets,
        settings,
        store,
        notifier,
        lambda on_report, on_status: PrinterLink(secrets, settings, on_report, on_status),
        functools.partial(camera_module.snapshot, secrets, settings),
        slicer=slicer,
        waker=waker,
        prices_client=prices_http,
    )
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError, AttributeError, ValueError):
            loop.add_signal_handler(sig, lambda: asyncio.ensure_future(service.stop()))
    tasks = [asyncio.ensure_future(c) for c in extra_coroutines(service, secrets, settings, store)]
    try:
        await service.run()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if isinstance(notifier, ServiceNotifyClient):
            await notifier.aclose()
        await http.aclose()
        if prices_http is not None:
            await prices_http.aclose()
        store.close()


def main() -> None:
    env_path = Path(os.environ.get("BAMBU_ENV", DEFAULT_ENV))
    secrets = Secrets.load(env_path)
    install_redaction(secrets)  # before anything logs
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # The SDK logs "Terminating session" at INFO for every stateless request.
    logging.getLogger("mcp.server.streamable_http").setLevel(logging.WARNING)
    config_path = Path(os.environ.get("BAMBU_CONFIG", env_path.parent / "config.toml"))
    settings = Settings.load(config_path)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_amain(secrets, settings))
