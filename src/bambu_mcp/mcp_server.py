"""MCP server (Streamable HTTP) for the owner's clients, in the service's event loop.

Every request needs ``Authorization: Bearer <token>`` matching one of the
``CLIENT_TOKEN_<NAME>`` values. The middleware rejects anything else with 401
before the MCP app sees it and records the client name (never the token) for
logs. No tool accepts or returns the access code, serial, host or any token.

``POST /jobs`` (same middleware) takes a CAD Workshop manifest and its 3MF as
multipart parts ``manifest`` and ``file`` and creates a job; see ``bambu_mcp.jobs``.
The job tools propose and slice jobs through ``Service`` (the same code path as the
Telegram buttons) and return file names only, never server paths.

All tools are ``async`` on purpose: the SDK runs sync tools in worker threads,
and the store keeps one SQLite connection per thread.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hmac
import json
import logging
import math
import re
import socket
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, fields
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo

import uvicorn
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from python_multipart.multipart import parse_options_header
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from bambu_mcp import camera as camera_module
from bambu_mcp.catalogue import Catalogue, Line, load_builtin
from bambu_mcp.calibration_runs import calibration_test_text, planned
from bambu_mcp.calibration_service import pinned_value
from bambu_mcp.catalogue.local import catalogue_for, local_line
from bambu_mcp.compiler import Small
from bambu_mcp.config import Secrets, Settings, country_timezone, with_country
from bambu_mcp.cost import CurrencyMismatch, plastic_cost, tariff_reminder_enabled
from bambu_mcp.drying import DryRefused
from bambu_mcp.effects import effect_of
from bambu_mcp.evaluation import job_goal, parse_goal
from bambu_mcp.filament_resolve import NOZZLE_TYPE, SCOPES, Resolution, catalogue_reference, resolve, resolve_line
from bambu_mcp.foreign import note_text
from bambu_mcp.rolemap import SIDECAR_MAX_BYTES
from bambu_mcp.jobs import (
    MAX_FILE_BYTES,
    EvaluationFailed,
    JobBusy,
    JobError,
    JobTooLarge,
    JobUpload,
    SliceStart,
    create_job_from_bytes,
    create_job_from_path,
    incoming_dir,
    role_map_state,
    roles_note,
)
from bambu_mcp.jobs import (
    create_job_from_3mf as create_job_from_3mf_file,
)
from bambu_mcp.journal import FAILURE_NOTE_MAX, FAILURE_REASONS, FIT_VALUES, rebook_grams
from bambu_mcp.manifest import (
    INFILL_PATTERNS,
    MAX_MANIFEST_BYTES,
    ManifestError,
    parse_manifest,
)
from bambu_mcp.messages import render_variants
from bambu_mcp.printer.hms import hms_code, severity
from bambu_mcp.printer.link import (
    SPEED_LEVELS,
    TRAY_INFO_IDX_RE,
    LinkStatus,
)
from bambu_mcp.printer.state import PrinterState
from bambu_mcp.plate_check import annotate
from bambu_mcp.prices.track import PriceRefused, PriceTracker, check_entry, link_entry, prices_view
from bambu_mcp.plate_refs import PlateRefRefused
from bambu_mcp.printgate import ControlRefused, PrintRefused
from bambu_mcp.passport import UnknownPrint, passport as print_passport_of
from bambu_mcp.scans import ScanError, locked, attach_scan as attach_scan_file, report_text
from bambu_mcp.slicer import OLD_AGENT_STUDIO_TEXT, FetchError
from bambu_mcp.proposal import MAX_SLOT_NUMBER, NAMED_SETS, slot_number
from bambu_mcp.spool_edit import (
    NET_MAX,
    NET_MIN,
    PRICE_MAX,
    KbRefused,
    check_bought_on,
    check_colour_slug,
    check_kb_fields,
    check_label,
    check_low_stock_g,
    check_number,
)
from bambu_mcp.spool_lines import effective_tare, spool_defaults
from bambu_mcp.spool_links import link_candidates
from bambu_mcp.spools import SpoolRefused, check_ready, check_slot, load_tray, tray_fields
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import (
    Amortization,
    Calibration,
    CalibrationRun,
    FitResult,
    Job,
    Plate,
    PrintRow,
    Scan,
    Spool,
    Tariff,
    Weighing,
)
from bambu_mcp.weighing import WeighRefused, weigh
from bambu_profiles import PrinterProfile, load_profile
from bambu_profiles.filament_keys import check_values
from slice_agent.runner import (
    BRIM_TYPES,
    DENSITY_RANGE,
    IRONING_TYPES,
    OUTER_WALL_ACCEL_RANGE,
    OUTER_WALL_SPEED_RANGE,
    OVERRIDE_KEYS,
    SEAM_POSITIONS,
    SEAM_SLOPE_TYPES,
    SHELL_LAYERS_RANGE,
    SUPPORT_TYPES,
    WALL_GENERATORS,
    WALL_LOOPS_RANGE,
    Overrides,
)

log = logging.getLogger(__name__)

MCP_PATH = "/mcp"
JOBS_PATH = "/jobs"
APP_PREFIX = "/v1/"  # the Mini App tab's API: app tokens only
_BODY_SLACK = 64 * 1024  # multipart boundaries and part headers
SERVER_NAME = "bambu-mcp"
GRACEFUL_SHUTDOWN_S = 5
HISTORY_MAX = 200
JOBS_MAX = 50
EVAL_WAIT_S = 90.0  # evaluate_job waits this long for the run, then answers that it goes on
TARIFF_MAX = 1000.0  # per kWh: a sanity cap, a finite huge rate must not overflow a cost
AMORT_RATE_MAX = 1e6  # per hour of printing, the same reason
SET_KEY = "set"  # slice_job settings: the named set to start from
PATH_INTAKE_OFF = "path intake is off: upload with `bambu-mcp upload`"
# gcode_state values (phase 1 names) in which the AMS may be reconfigured.
_SPOOL_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}", re.ASCII)  # a spool's color_hex, exactly
NOZZLE_TYPES = (NOZZLE_TYPE, "high-flow")
IMPORT_TEST = "imported from Studio: {name}"
WIZARD_NAMES = {
    "filament_flow_ratio": "flow ratio",
    "filament_max_volumetric_speed": "max volumetric speed",
    "pressure_advance": "flow dynamics",
}
HIGH_FLOW_NOTE = "high-flow calibrations are stored but not applied yet: slicing uses the standard nozzle ones"
BASES_UNKNOWN_NOTE = (
    "slice-agent has not reported its filament bases since it started: the vendor base is assumed. "
    "A slice or export_presets asks the agent and may fall back to the Generic one."
)
LOAD_SPOOL_NOTE = (
    "Sent once, not retried. Check the AMS slot on the printer screen; "
    "ams_status shows the printer's next report."
)

INSTRUCTIONS = (
    "{model}: status, camera, journal, inventory, print jobs. A print starts or stops only "
    "on the owner's press in Telegram: prepare_print and request_stop send the confirmation."
)
PREPARE_NOTE = (
    "Nothing is printing yet. The owner must press the start button under the confirmation in "
    "Telegram (valid 10 minutes). No tool can start a print."
)
PAUSE_NOTE = (
    "Sent once, not retried. There is no resume tool: the owner resumes with the Resume button "
    "(Telegram or the Mini App), on the printer screen or in Bambu Studio. "
    "printer_status shows the printer's next report."
)
STOP_NOTE = (
    "Nothing is stopped yet. The owner must press the stop button under the confirmation in "
    "Telegram (valid 10 minutes)."
)

# All four hints on every tool, explicit booleans. open_world is false except WRITE_OPEN: the tools
# reach only the owner's printer, PC, database and Telegram chat, the WRITE_OPEN ones also fetch
# public shop pages (add_price_link, check_prices). Idempotent: the same call again changes
# nothing more (the plain WRITE and DESTRUCTIVE ones add rows, start work or send a new message).
# Destructive: a printer action, or a write that replaces or deletes what cannot be got back. Read-only:
# no effect at all, so a tool that wakes the PC is not one.
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
WRITE_OPEN = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)
WRITE_IDEMPOTENT = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)
DESTRUCTIVE_IDEMPOTENT = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
)

Camera = Callable[[], Awaitable[bytes | None]]


class StatusSource(Protocol):
    """What the MCP server needs from ``Service``."""

    @property
    def state(self) -> PrinterState: ...

    @property
    def link_status(self) -> LinkStatus: ...

    @property
    def state_fresh(self) -> bool: ...

    async def propose(self, job_id: int, slot: int | None = None, goal: object = None) -> str: ...

    def check_low_stock(self) -> list[int]: ...

    def start_evaluate(
        self, job_id: int, goal: object = None, explicit: Mapping | None = None, *, roles: bool | None = None
    ) -> asyncio.Task: ...

    async def choose_variant(self, job_id: int, n: int) -> str: ...

    async def reset_settings(self, job_id: int, keys: Sequence[str] | None = None) -> dict: ...

    def start_slice(
        self,
        job_id: int,
        explicit: Mapping | None = None,
        *,
        named_set: str = ...,
        slot: int | None = None,
        goal: object = None,
        small: Small | None = None,
        roles: bool | None = None,
    ) -> SliceStart: ...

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
    ) -> dict: ...

    def request_full_report(self) -> None: ...

    async def prepare_print(self, job_id: int, plate: int = 1) -> Any: ...

    async def check_plate(self, plate_type: str | None = None) -> tuple[Any, bytes | None]: ...

    async def remember_empty_plate(self, plate_type: str | None = None) -> dict[str, Any]: ...

    async def pause_print(self) -> dict[str, str | None]: ...

    async def set_bed_temp(self, target: int) -> dict[str, Any]: ...

    async def set_print_speed(self, level: int) -> dict[str, Any]: ...

    async def request_stop(self) -> Any: ...

    def start_drying(self, ams: int, temp: int | None = None, hours: int | None = None) -> dict[str, Any]: ...

    def stop_drying(self, ams: int) -> None: ...

    async def upload_to_printer(self, job_id: int, plate: int = 1) -> dict[str, Any]: ...

    async def awake_slicer(self) -> Any: ...


# -- auth ------------------------------------------------------------------------


class BearerTokenMiddleware:
    """Pure ASGI: only requests carrying a known token reach the app.

    A client token (MCP) reaches everything but ``/v1/``, an app token only ``/v1/``.
    An unknown token gets 401, a known one in the wrong area 403.
    """

    def __init__(self, app: ASGIApp, tokens: dict[str, str], app_tokens: dict[str, str] | None = None) -> None:
        self._app = app
        self._tokens = [("mcp", name, value.encode("utf-8")) for name, value in tokens.items() if value]
        self._tokens += [("app", name, value.encode("utf-8")) for name, value in (app_tokens or {}).items() if value]

    def _client(self, scope: Scope) -> str | None:
        header = b""
        for key, value in scope.get("headers", ()):
            if key == b"authorization":
                header = value
                break
        scheme, _, presented = header.partition(b" ")
        if scheme.lower() != b"bearer" or not presented:
            return None
        found = None
        for kind, name, token in self._tokens:  # compare against all, no early exit
            if hmac.compare_digest(presented.strip(), token) and found is None:
                found = (kind, name)
        return found

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)  # lifespan
            return
        client = self._client(scope)
        peer = scope.get("client") or ("?", 0)
        if client is None:
            log.warning("MCP request from %s rejected: missing or unknown token", peer[0])
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            response = JSONResponse(
                {"error": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        kind, name = client
        wanted = "app" if str(scope.get("path", "")).startswith(APP_PREFIX) else "mcp"
        if kind != wanted:
            log.warning("request from %s refused: client %s may not use %s", peer[0], name, scope.get("path", ""))
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await JSONResponse({"error": "forbidden"}, status_code=403)(scope, receive, send)
            return
        scope.setdefault("state", {})["app_client" if kind == "app" else "mcp_client"] = name
        log.debug("%s %s %s from client %s", kind, scope.get("method", ""), scope.get("path", ""), name)
        await self._app(scope, receive, send)


# -- serialisation ---------------------------------------------------------------


def _money(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _spool(s: Spool, catalogue: Catalogue) -> dict[str, Any]:
    tare = effective_tare(s, catalogue)  # the spool's own tare, else its line's live one
    return {
        "id": s.id,
        "brand": s.brand,
        "material": s.material,
        "color_name": s.color_name,
        "color_hex": s.color_hex,
        "filament_preset": s.filament_preset,
        "price_uah": _money(s.price_uah),
        "net_g": s.net_g,
        "remaining_g": round(s.remaining_g, 1),
        "price_per_kg_uah": _money(s.price_per_kg_uah),
        "active": s.active,
        "tray_info_idx": s.tray_info_idx,
        "nozzle_temp_min": s.nozzle_temp_min,
        "nozzle_temp_max": s.nozzle_temp_max,
        "currency": s.currency,
        "line_id": s.line_id,
        "spool_kind": s.spool_kind,
        "tare_g": s.tare_g,
        "tare_source": s.tare_source,
        "effective_tare_g": tare[0] if tare else None,
        "effective_tare_source": tare[1] if tare else None,
        "batch": s.batch,
        "seller": s.seller,
        "bought_on": s.bought_on,
        "colour_slug": s.colour_slug,
        "last_dried_on": s.last_dried_on,
        "low_stock_g": s.low_stock_g,
    }


def _calibration(c: Calibration) -> dict[str, Any]:
    return {
        "id": c.id,
        "line_id": c.line_id,
        "scope": c.scope,
        "scope_key": c.scope_key,
        "printer_profile": c.printer_profile,
        "nozzle_diameter": c.nozzle_diameter,
        "nozzle_type": c.nozzle_type,
        "values": c.values,
        "test": c.test,
        "measured_on": c.measured_on.isoformat(),
        "notes": c.notes,
        "active": c.active,
        "created_at": c.created_at.isoformat(),
    }


def _fit_result(f: FitResult) -> dict[str, Any]:
    return {
        "id": f.id,
        "material": f.material,
        "nozzle_diameter": f.nozzle_diameter,
        "feature": f.feature,
        "value": f.value,
        "run_id": f.run_id,
        "measured_on": f.measured_on.isoformat(),
        "notes": f.notes,
        "active": f.active,
        "created_at": f.created_at.isoformat(),
    }


RUN_STATUS_RU = {"building": "ещё собирается", "done": "уже закрыт", "cancelled": "отменён", "failed": "не удался"}


def _resolution(r: Resolution, nozzle: str) -> dict[str, Any]:
    return {
        "preset_name": r.preset_name,
        "base": r.base,
        "base_fallback": r.base_fallback,
        "nozzle": nozzle,
        "values": {k: {"value": v.value, "layer": v.layer, "source": v.source} for k, v in r.values.items()},
        "notes": list(r.notes_ru),
    }


def _weighing(w: Weighing) -> dict[str, Any]:
    return {
        "id": w.id,
        "at": w.at.isoformat(),
        "gross_g": w.gross_g,
        "tare_g": w.tare_g,
        "remaining_g": round(w.remaining_g, 1),
        "book_g": round(w.book_g, 1),
        "drift_g": round(w.drift_g, 1),
    }


def _line_full(line: Line) -> dict[str, Any]:
    # dataclasses.asdict cannot deep-copy the read-only colour_effects mapping, so the fields are read one by one
    out = {f.name: getattr(line, f.name) for f in fields(line)}
    out["spools"] = [asdict(k) for k in line.spools]
    effect, _ = effect_of(line, None)
    out.update(colour_effects=dict(line.colour_effects), effect_factor=effect.factor, abrasive=effect.abrasive)
    return out


def _line_summary(line: Line) -> dict[str, Any]:
    return {
        "id": line.id,
        "brand": line.brand,
        "name": line.name,
        "material": line.material,
        "tags": list(line.tags),
        "verified": line.verified,
        "researched": line.researched,
        "local": line.local,
        "spools": [asdict(k) for k in line.spools],
    }


def _plate(p: Plate) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "bed_type": p.bed_type, "is_default": p.is_default}


def _tariff(t: Tariff) -> dict[str, Any]:
    return {
        "valid_from": t.valid_from.isoformat(),
        "day_uah": t.day_uah,
        "night_uah": t.night_uah,
        "currency": t.currency,
    }


def _amortization(a: Amortization) -> dict[str, Any]:
    return {
        "valid_from": a.valid_from.isoformat(),
        "printer_price": a.printer_price,
        "life_hours": a.life_hours,
        "upkeep_per_hour": a.upkeep_per_hour,
        "rate_per_hour": _money(a.rate_per_hour),
        "currency": a.currency,
    }


_CURRENCY_RE = re.compile(r"[A-Z]{3}", re.ASCII)
_COUNTRY_RE = re.compile(r"[A-Z]{2}", re.ASCII)
_SYMBOL_MAX = 8


def _kb(check: Callable[..., Any], *args: object) -> Any:
    """Run a shared spool edit check (spool_edit): its value, its refusal as the model's English ToolError."""
    try:
        return check(*args)
    except KbRefused as exc:
        raise ToolError(exc.en) from None


def _label(value: str | None, ru_name: str, en_name: str) -> str | None:
    """A spool text field as stored (stripped), None when not given. The tab's check."""
    return None if value is None else _kb(check_label, value, ru_name, en_name)


def _spool_numbers(price_uah: float | None, net_g: float | None) -> tuple[float | None, float | None]:
    """Price and net weight as the tab checks them: finite, price 0.., net 1..10000 g. None: not given."""
    price = None if price_uah is None else _kb(check_number, price_uah, 0, PRICE_MAX, "цена", "price_uah")
    net = None if net_g is None else _kb(check_number, net_g, NET_MIN, NET_MAX, "вес катушки", "net_g")
    return price, net


def _check_low_stock_g(value: float | None) -> None:
    if value is not None:
        _kb(check_low_stock_g, value)


def _finite(*values: float | None) -> bool:
    """Every given number is finite (None is skipped). NaN and infinity are not."""
    return all(v is None or math.isfinite(v) for v in values)


def _print(row: PrintRow, tz: ZoneInfo, store: Store | None = None) -> dict[str, Any]:
    costs = [c for c in (row.cost_filament_uah, row.cost_power_uah, row.cost_amort) if c is not None]
    return {
        "id": row.id,
        "name": row.identity[0],
        "source": row.source,
        "started_at": row.started_at.astimezone(tz).isoformat(),
        "ended_at": row.ended_at.astimezone(tz).isoformat() if row.ended_at else None,
        "outcome": row.outcome,
        "duration_min": None if row.actual_min is None else round(row.actual_min),
        "spool_id": row.spool_id,
        "grams": row.grams,
        "grams_note": note_text(row.plan_note) if row.grams is None else None,  # why they are unknown
        "kwh": None if row.kwh is None else round(row.kwh, 3),
        "cost_filament": _money(row.cost_filament_uah),
        "cost_power": _money(row.cost_power_uah),
        "cost_amort": _money(row.cost_amort),
        "cost_total": _money(sum(costs)) if costs else None,
        "currency": row.currency,
        "fit": row.fit,
        "failure": row.failure,
        "failure_note": row.failure_note,
        **_print_spools(row, store),
    }


def _print_spools(row: PrintRow, store: Store | None) -> dict[str, Any]:
    """``{"spools": [...]}`` for a print from several spools (colours, or an AMS refill), else ``{}``."""
    rows = store.print_spools(row.id) if store is not None else []
    if not rows:
        return {}
    names = {s.id: s.color_name for s in store.spools(active_only=False)} if store is not None else {}
    return {"spools": [
        {"filament_index": r.filament_index, "spool_id": r.spool_id,
         "color_name": names.get(r.spool_id) if r.spool_id is not None else None, "grams": r.grams}
        for r in rows
    ]}


def _status(state: PrinterState, link: LinkStatus) -> dict[str, Any]:
    return {
        "link": link.value,
        "gcode_state": state.gcode_state,
        "raw_unknown_state": state.raw_unknown_state,
        "job_name": state.subtask_name,
        "percent": state.percent,
        "remaining_min": state.remaining_min,
        "layer": state.layer,
        "total_layers": state.total_layers,
        "print_error": state.print_error,
        "hms": [{"code": hms_code(h), "severity": severity(h)} for h in state.hms],
        "nozzle_diameter": state.nozzle_diameter,
        "bed_temp": state.bed_temp,
        "speed_level": SPEED_LEVELS.get(state.speed_level) if state.speed_level is not None else None,
        "speed_percent": state.speed_percent,
        "nozzle_kind": (
            {"material": state.nozzle_kind.material, "flow": state.nozzle_kind.flow} if state.nozzle_kind else None
        ),
    }


@contextlib.contextmanager
def _tool_errors() -> Iterator[None]:
    """Turn the store's lookup and validation errors into messages for the model."""
    try:
        yield
    except KeyError as exc:
        raise ToolError(str(exc.args[0]) if exc.args else "not found") from exc
    except (ValueError, LookupError) as exc:
        raise ToolError(str(exc)) from exc


def _scan(scan: Scan) -> dict[str, Any]:
    report = json.loads(scan.report_json) if scan.report_json else None
    return {
        "scan_id": scan.id,
        "print_id": scan.print_id,
        "coupon": scan.coupon,
        "layer_height_mm": scan.layer_height_mm,
        "analysed": report is not None,
        "report": report,
        "created_at": scan.created_at.isoformat(),
    }


# -- jobs ----------------------------------------------------------------------------

def _allowed_values(key: str, nozzle: str, profile: PrinterProfile | None = None) -> str:
    """What ``Overrides.parse`` accepts for ``key`` (one of ``OVERRIDE_KEYS``), for error messages."""
    profile = profile or load_profile()
    heights = ", ".join(f"{h:g}" for h in profile.layer_heights.get(nozzle, ()))
    return {
        "sparse_infill_density": "an integer {}..{} (percent)".format(*DENSITY_RANGE),
        "sparse_infill_pattern": ", ".join(INFILL_PATTERNS),
        "wall_loops": "an integer {}..{}".format(*WALL_LOOPS_RANGE),
        "wall_generator": ", ".join(WALL_GENERATORS),
        "enable_support": "true or false",
        "support_type": ", ".join(SUPPORT_TYPES),
        "brim_type": ", ".join(BRIM_TYPES),
        "curr_bed_type": ", ".join(profile.plate_types),
        "layer_height": heights or f"nothing for nozzle {nozzle}",
        "top_shell_layers": "an integer {}..{}".format(*SHELL_LAYERS_RANGE),
        "bottom_shell_layers": "an integer {}..{}".format(*SHELL_LAYERS_RANGE),
        "outer_wall_speed": "a number {}..{} (mm/s)".format(*OUTER_WALL_SPEED_RANGE),
        "seam_position": ", ".join(SEAM_POSITIONS),
        "ironing_type": ", ".join(IRONING_TYPES),
        "outer_wall_acceleration": "an integer {}..{} (mm/s2)".format(*OUTER_WALL_ACCEL_RANGE),
        "seam_slope_type": ", ".join(SEAM_SLOPE_TYPES),
    }[key]


def explicit_settings(
    settings: Mapping[str, Any] | None, nozzle: str, profile: PrinterProfile | None = None
) -> tuple[dict[str, object], str | None]:
    """(explicit overrides, named set) from a ``slice_job`` request (ruling R6).

    A named set (``{"set": "strong"}``) is expanded into explicit values and the other
    keys go on top, so both outrank the part's last settings and its hints. Raises
    ``ToolError`` naming the key and what it accepts.
    """
    profile = profile or load_profile()
    raw = dict(settings or {})
    named = raw.pop(SET_KEY, None)
    if named is not None and (not isinstance(named, str) or named not in NAMED_SETS):
        raise ToolError(f"{SET_KEY}: unknown named set {named!r}, allowed: {', '.join(NAMED_SETS)}")
    explicit: dict[str, object] = {**(NAMED_SETS[named] if named else {}), **raw}
    for key, value in explicit.items():
        if key not in OVERRIDE_KEYS:
            raise ToolError(f"{key}: unknown setting, allowed: {', '.join((SET_KEY, *OVERRIDE_KEYS))}")
        try:
            Overrides.parse({key: value}, nozzle, profile)
        except ValueError:
            origin = "" if key in raw else f" (from set {named!r})"
            raise ToolError(
                f"{key}: {value!r}{origin} is not allowed for nozzle {nozzle}, "
                f"allowed: {_allowed_values(key, nozzle, profile)}"
            ) from None
    return explicit, named


def _check_goal(goal: str | list[str] | None) -> None:
    """``ToolError`` naming the allowed keys for a goal that is not one key or two different ones."""
    if goal is not None:
        try:
            parse_goal(goal)
        except ValueError as exc:
            raise ToolError(str(exc)) from None


def _job_nozzle(job: Job) -> str:
    try:
        return f"{parse_manifest(json.loads(job.manifest_json)).nozzle_mm:g}"
    except (ValueError, RecursionError, ManifestError):
        raise ToolError(f"job {job.id} has an unreadable manifest") from None


def _stored_nozzle(job: Job) -> str | None:
    """The manifest's nozzle for a status report: None rather than an error when unreadable."""
    try:
        return _job_nozzle(job)
    except ToolError:
        return None


def _loads(text: str | None) -> dict | None:
    if not text:
        return None
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _job_summary(job: Job, tz: ZoneInfo) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "name": job.name,
        "kind": job.kind,
        "status": job.status,
        "created_at": job.created_at.astimezone(tz).isoformat(),
        "sliced_file": job.sliced_file,
    }


def _spool_name(store: Store, spool_id: object) -> str | None:
    if not isinstance(spool_id, int):
        return None
    spool = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
    if spool is None:
        return None
    return " ".join(part for part in (spool.brand, spool.material, spool.color_name) if part)


def _job_slot(store: Store, result: dict) -> dict[str, Any] | None:
    slot = result.get("slot")
    if not isinstance(slot, dict) or not all(isinstance(slot.get(k), int) for k in ("ams", "slot")):
        return None
    return {
        "ams": slot["ams"],
        "slot": slot["slot"],
        "number": slot_number(slot["ams"], slot["slot"]),
        "material": result.get("material") or slot.get("tray_type"),
        "color": slot.get("color"),
        "spool": _spool_name(store, slot.get("spool_id")),
    }


def _job_plates(result: dict) -> list[dict[str, Any]]:
    costs = {c.get("index"): c for c in result.get("costs") or () if isinstance(c, dict)}
    plates = []
    for plate in result.get("plates") or ():
        if not isinstance(plate, dict):
            continue
        cost = costs.get(plate.get("index"), {})
        grams = plate.get("grams")
        plates.append(
            {
                "index": plate.get("index"),
                "minutes": plate.get("minutes"),
                "grams": round(sum(grams.values()), 2) if isinstance(grams, dict) else None,
                "cost_filament": _money(cost.get("filament_uah")),
                "cost_power": _money(cost.get("power_uah")),
                "cost_amort": _money(cost.get("amort")),
                "cost_total": _money(cost.get("total_uah")),
                "currency": cost.get("currency"),
            }
        )
    return plates


def _job_status(store: Store, settings: Settings, job: Job, tz: ZoneInfo) -> dict[str, Any]:
    """The job for a client: file and spool names only, never a server path."""
    result = _loads(job.result_json) or {}
    return {
        **_job_summary(job, tz),
        "settings": _loads(job.settings_json),
        "named_set": result.get("named_set"),
        "slot": _job_slot(store, result),
        "chosen_slot": job.slot,
        "goal": _job_goal(job),
        "explicit": _loads(job.explicit_json),
        "evaluation": _job_evaluation(store, job),
        "plate_type": result.get("plate_type"),
        "nozzle": result.get("nozzle") or _stored_nozzle(job),
        "plates": _job_plates(result),
        "lint": result.get("lint"),
        "compile": _loads(job.compile_json),
        "compiler_lines": _compiler_lines(result),
        "role_map": role_map_state(settings, job),
        "role_map_note": roles_note(settings, job.id),
        "warning": _slot_warning(result),
        "error": job.error,
    }


def _compiler_lines(result: Mapping) -> list[str] | None:
    """What the part compiler applied to the last slice (``result.compiler.lines``), None: no record."""
    compiler = result.get("compiler")
    lines = compiler.get("lines") if isinstance(compiler, dict) else None
    return [line for line in lines if isinstance(line, str)] if isinstance(lines, list) else None


def _job_variants(job: Job | None) -> dict[str, Any]:
    """The job's last evaluation: the chosen variant and each variant's numbers, no files."""
    data = _loads(job.variants_json) if job is not None else None
    entries = data.get("variants") if data is not None else None
    if not isinstance(entries, list):
        return {"chosen": None, "variants": []}
    keys = ("n", "status", "settings", "minutes", "grams", "cost", "currency", "strength_ratio", "error")
    return {
        "chosen": data.get("chosen"),
        "variants": [{k: v.get(k) for k in keys} for v in entries if isinstance(v, dict)],
    }


def _job_evaluation(store: Store, job: Job) -> dict[str, Any] | None:
    """The job's evaluation: ``running``, ``done`` with the variants and the table's lines, or
    ``failed`` with the English ``error`` and ``failed_at`` (and an earlier run's table under
    ``previous``, which is not this run's result)."""
    data = _loads(job.variants_json)
    if data is None:
        return None
    state = data.get("state")
    if state == "running":
        return {"state": "running"}
    entries = data.get("variants")
    done = None
    if isinstance(entries, list) and all(isinstance(v, dict) and type(v.get("n")) is int for v in entries):
        code, symbol = store.currency()
        table = render_variants(
            entries, data.get("chosen"), symbol, code=code, strength_unknown=bool(data.get("strength_unknown"))
        )
        done = {**_job_variants(job), "table": table[1:]}
    if state == "failed":
        failed = {"state": "failed", "error": data.get("error"), "failed_at": data.get("failed_at")}
        return {**failed, "previous": done} if done is not None else failed
    return {"state": "done", **done} if done is not None else None


def _job_goal(job: Job) -> dict[str, Any] | None:
    """The job's goal: the owner's, the CAD agent's (with its reason) or the fallback."""
    try:
        primary, secondary, source, reason = job_goal(job, parse_manifest(json.loads(job.manifest_json)))
    except (ValueError, RecursionError, ManifestError):
        return None
    return {"primary": primary, "secondary": secondary, "source": source, "reason": reason}


def _slot_warning(result: Mapping) -> str | None:
    """The material mismatch the job was sliced with (``SlotChoice.warning``), if any."""
    slot = result.get("slot")
    warning = slot.get("warning") if isinstance(slot, dict) else None
    return warning if isinstance(warning, str) and warning else None


def _filament_slots(slots: Mapping[str, Any] | None, profile: PrinterProfile) -> dict[int, int] | None:
    """``{"<filament index>": slot}`` from a tool call as ints; ``ToolError`` when malformed."""
    if not slots:
        return None
    out: dict[int, int] = {}
    for key, number in slots.items():
        if not (isinstance(key, str) and key.isascii() and key.isdigit() and 1 <= int(key) <= 16):
            raise ToolError(f"slots: filament index must be 1..16, got {key!r}")
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= profile.max_slot_number:
            raise ToolError(f"slots: slot must be 1..{profile.max_slot_number} (AMS slots only), got {number!r}")
        out[int(key)] = number
    return out


def _check_slot_number(slot: int | None, profile: PrinterProfile) -> None:
    """The owner's slot number range; whether it can be printed from is the service's check.

    0 is the external spool (when the profile has one), 1..``max_slot_number`` the AMS slots.
    """
    if slot is None:
        return
    low = 0 if profile.external_spool else 1
    if not low <= slot <= profile.max_slot_number:
        top = profile.max_slot_number
        ranges = [r for r in ("0 (external spool)" if low == 0 else "", f"1..{top}" if top else "") if r]
        raise ToolError(f"slot must be {' or '.join(ranges) or 'nothing: no slots'}, got {slot}")


def _local_entry(store: Store, line_id: str) -> dict[str, Any]:
    """A line's stored local entry to build on. A malformed one (not a table, spool not a list of
    tables) yields what is usable of it, so a writer can repair it."""
    entry = store.local_lines().get(line_id)
    if not isinstance(entry, dict):
        return {}
    spools = entry.get("spool")
    if "spool" in entry and not (isinstance(spools, list) and all(isinstance(k, dict) for k in spools)):
        entry = {k: v for k, v in entry.items() if k != "spool"}
    return entry


def _spool_by_id(store: Store, spool_id: int) -> Spool:
    spool = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
    if spool is None:
        raise ToolError(f"no spool {spool_id}")
    return spool


# -- load_spool ----------------------------------------------------------------------


def _check_tray_metadata(
    tray_info_idx: str | None, nozzle_temp_min: int | None, nozzle_temp_max: int | None, profile: PrinterProfile
) -> None:
    """The spool's load_spool fields as they will be stored (None = not set), the nozzle range the printer's."""
    if tray_info_idx is not None and not TRAY_INFO_IDX_RE.fullmatch(tray_info_idx):
        raise ToolError(
            "tray_info_idx must be the preset's filament_id: 3..8 upper-case letters or digits, e.g. GFA00"
        )
    low, high = profile.nozzle_temp_range
    for name, temp in (("nozzle_temp_min", nozzle_temp_min), ("nozzle_temp_max", nozzle_temp_max)):
        if temp is not None and not low <= temp <= high:
            raise ToolError(f"{name} must be {low}..{high} °C")
    if nozzle_temp_min is not None and nozzle_temp_max is not None and nozzle_temp_min > nozzle_temp_max:
        raise ToolError(f"nozzle_temp_min {nozzle_temp_min} is above nozzle_temp_max {nozzle_temp_max}")


def _check_color_hex(color_hex: str | None) -> None:
    if color_hex is not None and not _SPOOL_HEX_RE.fullmatch(color_hex):
        raise ToolError(f"color_hex must be #RRGGBB (6 hex digits), got {color_hex!r}")


def _check_colour_slug(colour_slug: str | None, name: str = "colour_slug") -> None:
    if colour_slug is not None:
        _kb(check_colour_slug, colour_slug, name)


def _nozzle(value: str | float | None, profile: PrinterProfile, state: PrinterState) -> str:
    """The nozzle as a machine preset key ("0.4"): the given one, else the printer's current one."""
    if value is None:
        if state.nozzle_diameter is None:
            raise ToolError("the printer has not reported its nozzle: pass nozzle_diameter")
        value = state.nozzle_diameter
    nozzle = f"{value:g}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value).strip()
    if nozzle not in profile.machine_presets:
        raise ToolError(f"nozzle_diameter {nozzle} is not one of {', '.join(profile.machine_presets)}")
    return nozzle


def _scope_key(store: Store, line_id: str, scope: str, scope_key: str | None) -> str:
    """The stored key of a calibration scope (planner's call 4), or ToolError."""
    if scope not in SCOPES:
        raise ToolError(f"scope must be one of {', '.join(SCOPES)}, got {scope!r}")
    if scope == "line":
        if scope_key:
            raise ToolError("scope_key must be empty for scope line")
        return ""
    if not scope_key or not scope_key.strip():
        raise ToolError(f"scope_key is required for scope {scope}")
    if scope == "batch":
        scope_key = scope_key.strip()  # as a spool's batch is stored
    elif scope == "colour":
        _check_colour_slug(scope_key, "scope_key")
    elif scope == "spool":
        if not scope_key.isascii() or not scope_key.isdigit():
            raise ToolError(f"scope_key of scope spool must be a spool id, got {scope_key!r}")
        spool = _spool_by_id(store, int(scope_key))
        if spool.line_id != line_id:
            raise ToolError(f"spool {spool.id} is not a spool of line {line_id} (its line: {spool.line_id})")
        scope_key = str(spool.id)
    return scope_key


def _check_date(name: str, value: str | None) -> None:
    if value is not None:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ToolError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from None


def _check_bought_on(bought_on: str | None) -> None:
    if bought_on is not None:
        _kb(check_bought_on, bought_on)


def _tray_fields(spool: Spool) -> dict[str, Any]:
    """``set_tray`` keyword arguments from a spool, or ``ToolError`` naming what is missing."""
    try:
        return tray_fields(spool)
    except SpoolRefused as exc:
        raise ToolError(exc.reason) from None


def _check_printer_ready(service: StatusSource, ams: int, slot: int, profile: PrinterProfile) -> None:
    try:
        check_ready(service, ams, slot, profile)
    except SpoolRefused as exc:
        raise ToolError(exc.reason) from None


# -- app ---------------------------------------------------------------------------


def _allowed(listen: list[tuple[str, int]]) -> TransportSecuritySettings:
    hosts: list[str] = []
    for host, port in listen:
        names = [f"[{host}]" if ":" in host else host]
        if host in ("127.0.0.1", "::1"):
            names.append("localhost")
        hosts += [f"{name}:{port}" for name in names]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=[f"http://{h}" for h in hosts],
    )


def build_mcp(
    service: StatusSource, store: Store, settings: Settings, camera: Camera
) -> MCPServer:
    tz = ZoneInfo(settings.timezone)
    profile = settings.profile  # the tools below shadow `settings` with their own argument
    mcp = MCPServer(SERVER_NAME, instructions=INSTRUCTIONS.format(model=profile.model_name))

    # -- read ------------------------------------------------------------------

    @mcp.tool(annotations=READ)
    async def printer_status() -> dict[str, Any]:
        """Current printer state as last reported, plus the MQTT link status."""
        return {
            **_status(service.state, service.link_status),
            "printer": {
                "model": profile.model_name,
                "profile": profile.name,
                "unverified": sorted(profile.unverified),
            },
        }

    @mcp.tool(annotations=READ)
    async def ams_status() -> dict[str, Any]:
        """AMS trays as last reported, each with the spool mapped to its slot (or null), and each
        unit's dryer: status, minutes left, target, and whether the last dry_ams start was taken."""
        trays = []
        catalogue = catalogue_for(store)
        for t in service.state.trays:
            spool = store.slot_spool(t.ams, t.slot)
            trays.append(
                {
                    "ams": t.ams,
                    "slot": t.slot,
                    "tray_type": t.tray_type,
                    "color_rgba": t.color_rgba,
                    "remain_pct": t.remain_pct,
                    "cali_idx": t.cali_idx,
                    "spool": _spool(spool, catalogue) if spool else None,
                }
            )
        watch_of = getattr(service, "drying_watch", None)
        watch = watch_of() if callable(watch_of) else {}
        dryers = [
            {"ams": d.ams, "status": d.status, "minutes_left": d.minutes_left, "temp": d.temp, "hours": d.hours,
             "filament": d.filament, "reasons": list(d.reasons), "humidity_pct": d.humidity_pct,
             "start": (watch.get(d.ams) or {}).get("state"), "why": (watch.get(d.ams) or {}).get("why")}
            for d in getattr(service.state, "dryers", ())
        ]
        return {"trays": trays, "dryers": dryers}

    @mcp.tool(annotations=READ)
    async def camera_snapshot() -> Image:
        """One JPEG frame from the printer camera."""
        try:
            data = await camera()
        except camera_module.CameraBusy as exc:
            raise ToolError("camera busy with another snapshot, try again in a few seconds") from exc
        if not data:
            raise ToolError("camera snapshot failed, see the service log")
        return Image(data=data, format="jpeg")

    @mcp.tool(annotations=READ)
    async def print_history(part: str | None = None, limit: int = 20) -> dict[str, Any]:
        """Print journal, newest first; `part` matches a substring of the job name.

        Costs (`cost_filament`, `cost_power`, `cost_amort`, `cost_total`) are in the row's `currency`.
        """
        limit = max(1, min(limit, HISTORY_MAX))
        return {"prints": [_print(r, tz, store) for r in store.history(part, limit)]}

    @mcp.tool(annotations=READ)
    async def spools() -> dict[str, Any]:
        """All spools, active and inactive."""
        catalogue = catalogue_for(store)
        return {"spools": [_spool(s, catalogue) for s in store.spools(active_only=False)]}

    @mcp.tool(annotations=READ)
    async def spool_links() -> dict[str, Any]:
        """Active spools with no catalogue line, each with up to 3 candidate lines (same brand and
        material) and why each matched. Read only: show them to the owner and link with
        update_spool(spool_id, line_id=...) only after the owner confirms. A brand with no line
        gets a hint to create a local one with add_catalogue_line."""
        catalogue = catalogue_for(store)
        active = store.spools(active_only=True)
        unlinked = []
        for spool in (s for s in active if s.line_id is None):
            found = link_candidates(spool, catalogue)
            entry: dict[str, Any] = {
                "spool": _spool(spool, catalogue),
                "candidates": [{"line_id": line.id, "name": line.name, "why": why} for line, why in found],
            }
            if not found:
                brand = spool.brand.strip().lower()
                if any(line.brand.strip().lower() == brand for line in catalogue.lines.values()):
                    missing = f"У {spool.brand} в каталоге нет линейки из {spool.material}."
                else:
                    missing = f"Линейки бренда {spool.brand} в каталоге нет."
                entry["hint"] = f"{missing} Можно создать свою через add_catalogue_line."
            unlinked.append(entry)
        return {"unlinked": unlinked, "linked": len(active) - len(unlinked)}

    @mcp.tool(annotations=READ)
    async def spool_weighings(spool_id: int, limit: int = 20) -> dict[str, Any]:
        """A spool's weighings, newest first: scale reading, tare, remaining grams, the book's grams
        and the drift (remaining minus book)."""
        _spool_by_id(store, spool_id)
        return {"weighings": [_weighing(w) for w in store.weighings(spool_id, max(1, min(limit, 200)))]}

    @mcp.tool(annotations=READ)
    async def catalogue_lines(
        brand: str | None = None, material: str | None = None, text: str | None = None
    ) -> dict[str, Any]:
        """Filament catalogue lines (brand + product), filtered. brand and material match
        case-insensitively, text is a substring of the name or a tag. Each line lists its spool
        kinds with their tare; `local` marks the owner's own entries and overrides. `broken` names
        local entries left out because they are invalid, with the error: fix one with
        add_catalogue_line or drop it with remove_catalogue_line."""
        catalogue = catalogue_for(store)
        lines = catalogue.find(brand=brand, material=material, text=text)
        return {"lines": [_line_summary(x) for x in lines], "broken": dict(catalogue.broken)}

    @mcp.tool(annotations=READ)
    async def catalogue_line(line_id: str) -> dict[str, Any]:
        """One catalogue line in full: temperatures, drying, notes, sources, spool kinds and tares."""
        with _tool_errors():
            return _line_full(catalogue_for(store).get(line_id))

    @mcp.tool(annotations=READ)
    async def plates() -> dict[str, Any]:
        """Build plates; one may be the default."""
        return {"plates": [_plate(p) for p in store.plates()]}

    # -- write -----------------------------------------------------------------

    @mcp.tool(annotations=WRITE)
    async def add_spool(
        color_name: str,
        color_hex: str,
        price_uah: float,
        brand: str | None = None,
        material: str | None = None,
        net_g: float | None = None,
        filament_preset: str | None = None,
        tray_info_idx: str | None = None,
        nozzle_temp_min: int | None = None,
        nozzle_temp_max: int | None = None,
        line_id: str | None = None,
        spool_kind: str | None = None,
        batch: str | None = None,
        seller: str | None = None,
        bought_on: str | None = None,
        colour_slug: str | None = None,
        low_stock_g: float | None = None,
    ) -> dict[str, Any]:
        """Add a full spool (remaining = net_g). price_uah is the whole spool's price in the
        current currency (see set_currency), whatever the parameter's name says.

        line_id (see catalogue_lines) fills brand, material, net_g, the empty-spool tare,
        tray_info_idx and nozzle_temp_min/max (the line's nozzle_c) from the catalogue; spool_kind picks plastic, cardboard or refill when the line sells several. Values
        you pass win. Without line_id, brand, material and net_g are required.

        tray_info_idx (the preset's filament_id) and nozzle_temp_min/max (°C) are what
        load_spool sends to the AMS; `slice-agent flatten` prints them per filament preset.
        bought_on is an ISO date. colour_slug (e.g. jet-black) picks the line's colour calibrations.
        low_stock_g: this spool's low-stock threshold in grams (one Telegram notice when its
        remaining falls to it); 0 turns the notice off, omitted uses the service default.
        Text fields (brand, material, color_name, batch, seller) are 1..40 characters on one line;
        price_uah is 0 or more, net_g 1..10000 g.
        """
        _check_low_stock_g(low_stock_g)
        tare: dict[str, Any] = {}
        if line_id is None:
            if spool_kind is not None:
                raise ToolError("spool_kind needs line_id")
            missing = [n for n, v in (("brand", brand), ("material", material), ("net_g", net_g)) if v is None]
            if missing:
                raise ToolError(f"{', '.join(missing)} required without line_id")
        else:
            with _tool_errors():
                line = catalogue_for(store).get(line_id)
                defaults = spool_defaults(line, spool_kind)
            brand = brand if brand is not None else defaults["brand"]
            material = material if material is not None else defaults["material"]
            net_g = net_g if net_g is not None else defaults["net_g"]
            spool_kind = defaults["spool_kind"]
            tare = {"tare_g": defaults["tare_g"], "tare_source": defaults["tare_source"]}
            # What load_spool sends, from the line unless given (checked below like a given value).
            tray_info_idx = tray_info_idx if tray_info_idx is not None else line.tray_info_idx
            low, high = line.nozzle_c if line.nozzle_c is not None else (None, None)
            nozzle_temp_min = nozzle_temp_min if nozzle_temp_min is not None else low
            nozzle_temp_max = nozzle_temp_max if nozzle_temp_max is not None else high
        assert brand is not None and material is not None and net_g is not None
        brand = _label(brand, "бренд", "brand")
        material = _label(material, "материал", "material")
        color_name = _label(color_name, "название цвета", "color_name")
        seller = _label(seller, "продавец", "seller")
        batch = _label(batch, "партия", "batch") if batch is not None and batch.strip() else None
        price_uah, net_g = _spool_numbers(price_uah, net_g)
        _check_color_hex(color_hex)
        _check_tray_metadata(tray_info_idx, nozzle_temp_min, nozzle_temp_max, profile)
        _check_bought_on(bought_on)
        _check_colour_slug(colour_slug)
        spool_id = store.add_spool(
            brand,
            material,
            color_name,
            color_hex,
            filament_preset,
            price_uah,
            net_g,
            tray_info_idx=tray_info_idx,
            nozzle_temp_min=nozzle_temp_min,
            nozzle_temp_max=nozzle_temp_max,
            line_id=line_id,
            spool_kind=spool_kind,
            batch=batch,
            seller=seller,
            bought_on=bought_on,
            colour_slug=colour_slug,
            **tare,
        )
        if low_stock_g is not None:
            store.update_spool(spool_id, low_stock_g=low_stock_g)
        return _spool(_spool_by_id(store, spool_id), catalogue_for(store))

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def update_spool(
        spool_id: int,
        brand: str | None = None,
        material: str | None = None,
        color_name: str | None = None,
        color_hex: str | None = None,
        filament_preset: str | None = None,
        price_uah: float | None = None,
        net_g: float | None = None,
        active: bool | None = None,
        tray_info_idx: str | None = None,
        nozzle_temp_min: int | None = None,
        nozzle_temp_max: int | None = None,
        line_id: str | None = None,
        spool_kind: str | None = None,
        batch: str | None = None,
        seller: str | None = None,
        bought_on: str | None = None,
        colour_slug: str | None = None,
        low_stock_g: float | None = None,
        clear: list[str] | None = None,
    ) -> dict[str, Any]:
        """Change spool fields; omitted fields stay as they are. active=false retires a spool.
        Text fields, price_uah and net_g are checked as in add_spool.

        A new price_uah is in the current currency (see set_currency), and so becomes the spool's.

        tray_info_idx and nozzle_temp_min/max: see add_spool (needed by load_spool).
        line_id and spool_kind link the spool to a catalogue line and kind (checked against the
        catalogue, nothing else is copied). A new line or kind drops a catalogue tare, so the spool
        follows the new kind's tare (effective_tare_g), a measured tare stays (set_spool_tare).
        colour_slug, low_stock_g: see add_spool. low_stock_g: omitted leaves it unchanged, 0 turns
        the notice off.
        clear empties fields (an omitted field is never emptied): a list of line_id, spool_kind,
        batch, colour_slug, seller, bought_on, low_stock_g. clear=["low_stock_g"] drops the spool's
        own threshold, so the service default applies again. Clearing line_id also clears
        spool_kind and a catalogue tare (a measured tare and colour_slug stay). A field cannot be
        given and cleared together.
        """
        current = _spool_by_id(store, spool_id)
        brand = _label(brand, "бренд", "brand")
        material = _label(material, "материал", "material")
        color_name = _label(color_name, "название цвета", "color_name")
        price_uah, net_g = _spool_numbers(price_uah, net_g)
        kb = {"line_id": line_id, "spool_kind": spool_kind, "batch": batch, "seller": seller,
              "bought_on": bought_on, "colour_slug": colour_slug, "low_stock_g": low_stock_g, "clear": clear}
        try:
            kb_fields = check_kb_fields(kb, store, catalogue_for(store), current)
        except KbRefused as exc:
            raise ToolError(exc.en) from None
        fields = {
            k: v
            for k, v in {
                "brand": brand,
                "material": material,
                "color_name": color_name,
                "color_hex": color_hex,
                "filament_preset": filament_preset,
                "price_uah": price_uah,
                "net_g": net_g,
                "active": active,
                "tray_info_idx": tray_info_idx,
                "nozzle_temp_min": nozzle_temp_min,
                "nozzle_temp_max": nozzle_temp_max,
            }.items()
            if v is not None
        }
        fields.update(kb_fields)
        _check_color_hex(color_hex)
        _check_tray_metadata(  # the values as they will be stored, the other bound included
            fields.get("tray_info_idx", current.tray_info_idx),
            fields.get("nozzle_temp_min", current.nozzle_temp_min),
            fields.get("nozzle_temp_max", current.nozzle_temp_max),
            profile,
        )
        with _tool_errors():
            store.update_spool(spool_id, **fields)
        service.check_low_stock()
        return _spool(_spool_by_id(store, spool_id), catalogue_for(store))

    @mcp.tool(annotations=WRITE)
    async def weigh_spool(spool_id: int, gross_g: float) -> dict[str, Any]:
        """Record a scale reading of a spool (grams, spool and filament together). Remaining =
        gross minus the spool's empty-spool tare, and the spool's remaining grams are set to it.
        `warn` is true when the reading is far from the book; `note` (Russian) says why that may be.
        While a print runs from the spool, the rest of that print stays deducted and `note` says how much.
        Each call adds a weighing. Refused without a tare (set_spool_tare), below the tare, or retired.
        """
        with _tool_errors():
            try:
                result = weigh(
                    store, catalogue_for(store), settings, spool_id, gross_g, datetime.now(timezone.utc)
                )
            except WeighRefused as exc:
                raise ToolError(exc.reason) from None
        service.check_low_stock()
        return {
            "spool": _spool(_spool_by_id(store, spool_id), catalogue_for(store)),
            "weighing": _weighing(result.weighing),
            "tare_source": result.tare_source,
            "warn": result.warn,
            "note": result.note_ru,
        }

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_spool_tare(spool_id: int, empty_g: float, update_line_default: bool = False) -> dict[str, Any]:
        """Set the spool's measured empty-spool weight in grams (tare_source "measured").

        update_line_default=true also writes it as the tare of the spool's kind in the local
        catalogue, so new spools of that line start with it, and gives it to the other spools of the
        same line and kind that hold a catalogue tare (their ids in `updated_spools`); spools with
        their own measured tare keep it. Needs the spool to have a line and kind.
        """
        if not 0 <= empty_g <= 600:
            raise ToolError("empty_g must be in 0..600 g")
        spool = _spool_by_id(store, spool_id)
        data: dict[str, Any] | None = None  # the line's new local entry
        if update_line_default:
            if spool.line_id is None or spool.spool_kind is None:
                raise ToolError(
                    f"spool {spool_id} has no line_id and spool_kind: set them with update_spool first"
                )
            with _tool_errors():
                line = catalogue_for(store).get(spool.line_id)
                known = line.spool(spool.spool_kind)
                entry = {
                    "kind": spool.spool_kind,
                    "net_g": known.net_g if known else spool.net_g,
                    "tare_g": empty_g,
                    "tare_source": "measured",
                }
                local = _local_entry(store, spool.line_id)
                kinds = [k for k in local.get("spool", []) if k.get("kind") != spool.spool_kind]
                data = {**local, "spool": [*kinds, entry]}
                local_line(load_builtin(), spool.line_id, data)  # only this entry must be valid
        neighbours = [
            s.id
            for s in store.spools(active_only=False)
            if update_line_default
            and s.id != spool_id
            and (s.line_id, s.spool_kind) == (spool.line_id, spool.spool_kind)
            and s.tare_g is not None
            and s.tare_source not in (None, "measured")
        ]
        with _tool_errors(), store.transaction():
            if data is not None and spool.line_id is not None:
                store.put_local_line(spool.line_id, data)
            for other in (spool_id, *neighbours):
                store.update_spool(other, tare_g=empty_g, tare_source="measured")
        return {**_spool(_spool_by_id(store, spool_id), catalogue_for(store)), "updated_spools": neighbours}

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_spool_weight(spool_id: int, remaining_g: float) -> dict[str, Any]:
        """Set the remaining filament weight of a spool, in grams: 0 up to the spool's net_g."""
        spool = _spool_by_id(store, spool_id)
        remaining_g = _kb(check_number, remaining_g, 0, spool.net_g, "осталось", "remaining_g")
        with _tool_errors():
            store.set_spool_weight(spool_id, remaining_g)
        service.check_low_stock()
        return _spool(_spool_by_id(store, spool_id), catalogue_for(store))

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def add_catalogue_line(line_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Add or override a catalogue line in the local layer. `data` has the keys of a catalogue
        line (brand, name, material, tags, nozzle_c, bed_c, dry_c, dry_h, notes, sources, effect,
        colour_effects: {colour slug: effect}, spool: a list of {kind, net_g, tare_g, tare_source}).
        effect is plain, natural, matte, silk, metallic, glitter, wood, marble, glow, cf or gf.
        A new id needs a complete line. Keys in `data`
        override the line's earlier local entry, keys you leave out keep their earlier local or
        built-in value, and spool kinds merge by kind (so a measured tare of another kind stays).
        Validated before anything is stored."""
        with _tool_errors():
            entry = {**_local_entry(store, line_id), **{k: v for k, v in data.items() if k != "spool"}}
            if "spool" in data:
                new = data["spool"]
                if not isinstance(new, list) or not all(isinstance(k, dict) for k in new):
                    raise ValueError(f"local: {line_id}: spool must be an array of tables")
                kept = {k.get("kind"): k for k in entry.get("spool", [])}
                kept.update({k.get("kind"): k for k in new})
                entry["spool"] = list(kept.values())
            line = local_line(load_builtin(), line_id, entry)  # other broken entries do not block it
            store.put_local_line(line_id, entry)
            return _line_full(line)

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def remove_catalogue_line(line_id: str) -> dict[str, Any]:
        """Delete the owner's local entry of a catalogue line (an own line, or local changes to a
        built-in one, measured tares included). A built-in line goes back to its repo values, an
        own line is gone: spools linked to it keep their own tare, see effective_tare_g. Repairs a
        `broken` entry of catalogue_lines. `removed` is false when there was no local entry."""
        removed = store.delete_local_line(line_id)
        line = catalogue_for(store).lines.get(line_id)
        return {"line_id": line_id, "removed": removed, "line": _line_summary(line) if line else None}

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def map_slot(ams: int, slot: int, spool_id: int | None) -> dict[str, Any]:
        """Record which spool sits in an AMS slot (null clears it). Sends nothing to the printer.

        The external spool holder is ams 255, slot 254 (the owner's slot 0). A spool sits in one place:
        mapping it here takes it out of any other slot.
        """
        try:
            check_slot(ams, slot, profile)
        except SpoolRefused as exc:
            raise ToolError(exc.reason) from None
        if spool_id is not None:
            _spool_by_id(store, spool_id)
        store.place_spool(ams, slot, spool_id)
        spool = store.slot_spool(ams, slot)
        return {"ams": ams, "slot": slot, "spool": _spool(spool, catalogue_for(store)) if spool else None}

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def load_spool(spool_id: int, ams: int, slot: int) -> dict[str, Any]:
        """Tell the printer which filament is in an AMS slot (material, colour, nozzle range)
        and map the spool to that slot. One of the printer writes, beside prepare_print and
        request_stop (through the owner's press), pause_print, set_bed_temp, dry_ams and stop_drying.

        Needs an idle printer (IDLE, FINISH or FAILED), ams and slot 0..3 of a reported
        AMS unit (or ams 255, slot 254: the external spool, unverified on the printer), and a spool with material, color_hex, tray_info_idx and nozzle_temp_min/max.
        Sent once: check the printer screen afterwards. The answer's `tips` are the spool's
        catalogue line tips (short Russian hints for the owner, empty without a line): relay them.
        """
        spool = _spool_by_id(store, spool_id)
        try:
            sent = load_tray(service, store, profile, spool, ams, slot, place=False)
        except SpoolRefused as exc:
            raise ToolError(exc.reason) from None
        catalogue = catalogue_for(store)
        loaded = _spool_by_id(store, spool_id)
        return {
            "sent": sent,
            "ams": ams,
            "slot": slot,
            "spool": _spool(loaded, catalogue),
            "tips": list(catalogue.tips(loaded.line_id)),
            "note": LOAD_SPOOL_NOTE,
        }

    @mcp.tool(annotations=WRITE)
    async def add_plate(name: str, bed_type: str) -> dict[str, Any]:
        """Add a build plate."""
        plate_id = store.add_plate(name, bed_type)
        return _plate(next(p for p in store.plates() if p.id == plate_id))

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_default_plate(plate_id: int) -> dict[str, Any]:
        """Make one plate the default."""
        with _tool_errors():
            store.set_default_plate(plate_id)
        return {"plates": [_plate(p) for p in store.plates()]}

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_tariff(
        valid_from: date, day_uah: float, night_uah: float | None = None
    ) -> dict[str, Any]:
        """Electricity tariff per kWh, in the current currency (see set_currency), for prints
        from `valid_from` on; night_uah = two-zone."""
        if not _finite(day_uah, night_uah):
            raise ToolError("tariff rates must be finite numbers")
        if day_uah <= 0 or (night_uah is not None and night_uah <= 0):
            raise ToolError("tariff rates must be positive")
        if day_uah > TARIFF_MAX or (night_uah is not None and night_uah > TARIFF_MAX):
            raise ToolError(f"tariff rates must be at most {TARIFF_MAX:g} per kWh")
        store.add_tariff(valid_from, day_uah, night_uah)
        return _tariff(store.tariff_on(valid_from))

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_amortization(
        valid_from: date, printer_price: float, life_hours: float, upkeep_per_hour: float = 0
    ) -> dict[str, Any]:
        """The printer's amortization for prints from `valid_from` on, in the current currency.

        Rate per hour of printing = printer_price / life_hours (expected service life in
        hours of printing) + upkeep_per_hour (nozzles, belts, plates). Same date: replaced.
        """
        if not _finite(printer_price, life_hours, upkeep_per_hour):
            raise ToolError("printer_price, life_hours and upkeep_per_hour must be finite numbers")
        if not (printer_price >= 0 and life_hours > 0 and upkeep_per_hour >= 0):
            raise ToolError(
                "printer_price and upkeep_per_hour must not be negative, life_hours must be positive"
            )
        rate = printer_price / life_hours + upkeep_per_hour
        if not _finite(rate):
            raise ToolError("the rate per hour (printer_price / life_hours + upkeep_per_hour) is not finite")
        if rate > AMORT_RATE_MAX:
            raise ToolError(f"the rate per hour must be at most {AMORT_RATE_MAX:.0f}, got {rate:g}")
        store.add_amortization(valid_from, printer_price, life_hours, upkeep_per_hour)
        entry = store.amortization_on(valid_from)
        if entry is None:  # cannot happen: just written
            raise ToolError("amortization was not stored")
        return _amortization(entry)

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_currency(code: str, symbol: str) -> dict[str, Any]:
        """The currency of new prices and rates: an ISO code (UAH, EUR) and the symbol shown
        in messages (the local word for the hryvnia, €). Nothing is converted: a cost whose inputs are in another currency is
        refused until they are entered again in this one."""
        code = code.strip().upper()
        if not _CURRENCY_RE.fullmatch(code):
            raise ToolError("code must be a 3-letter ISO currency code, like UAH or EUR")
        if not symbol or symbol != symbol.strip() or len(symbol) > _SYMBOL_MAX or not symbol.isprintable():
            raise ToolError(f"symbol must be 1-{_SYMBOL_MAX} printable characters, no outer spaces")
        store.set_currency(code, symbol)
        current, current_symbol = store.currency()
        return {"currency": current, "currency_symbol": current_symbol}

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def set_country(code: str) -> dict[str, Any]:
        """The owner's country, an ISO code (UA, PL). It sets the default timezone (unless
        config.toml names one) and whether the quarterly tariff reminder runs (UA only)."""
        code = code.strip().upper()
        if not _COUNTRY_RE.fullmatch(code):
            raise ToolError("code must be a 2-letter ISO country code, like UA or PL")
        store.set_country(code)
        timezone = with_country(settings, code).timezone
        result: dict[str, Any] = {
            "country": code,
            "timezone": timezone,
            "tariff_reminder": tariff_reminder_enabled(code),
        }
        if country_timezone(code) is None:
            result["note"] = f"no default timezone for {code}: set timezone in config.toml"
        elif timezone != settings.timezone:
            result["note"] = "the timezone applies after a service restart"
        return result

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def update_print(
        print_id: int,
        grams: float | None = None,
        spool_id: int | None = None,
        fit: str | None = None,
        filament_index: int | None = None,
        failure: str | None = None,
        failure_note: str | None = None,
    ) -> dict[str, Any]:
        """Set grams, spool or fit (ok/tight/loose/failed); grams are deducted from the spool, unless
        it was weighed or its weight was set after the print ended: that figure has the print in it.

        `failure`: why a print failed or was cancelled (adhesion, spaghetti, layer_shift, extrusion,
        warping, supports, filament, owner, other), `failure_note`: the owner's words (up to 200
        characters, "" clears it). The Telegram buttons after a failed print set `failure` too.

        For a print from several spools, multi-colour or refilled by the AMS (its history row lists `spools`), `filament_index` corrects that
        one filament's grams and spool; the totals follow."""
        row = store.print_by_id(print_id)
        if row is None:
            raise ToolError(f"no print {print_id}")
        if fit is not None and fit not in FIT_VALUES:
            raise ToolError(f"fit must be one of {sorted(FIT_VALUES)}")
        if failure is not None and failure not in FAILURE_REASONS:
            raise ToolError(f"failure must be one of {', '.join(FAILURE_REASONS)}")
        if failure_note is not None and len(failure_note) > FAILURE_NOTE_MAX:
            raise ToolError(f"failure_note is up to {FAILURE_NOTE_MAX} characters")
        outcome_fields: dict[str, Any] = {}
        if failure is not None:
            outcome_fields["failure"] = failure
        if failure_note is not None:
            outcome_fields["failure_note"] = failure_note.strip() or None
        if not _finite(grams):
            raise ToolError("grams must be a finite number")
        if grams is not None and grams < 0:
            raise ToolError("grams must not be negative")
        if filament_index is not None:
            parts = {r.filament_index: r for r in store.print_spools(print_id)}
            part = parts.get(filament_index)
            if part is None:
                raise ToolError(f"filament_index must be one of {sorted(parts)} for print {print_id}")
            new_spool_id = part.spool_id if spool_id is None else spool_id
            spool = _spool_by_id(store, new_spool_id) if new_spool_id is not None else None
            new_grams = part.grams if grams is None else grams
            cost = plastic_cost(new_grams, spool, row.currency)
            amount = cost.amount if cost is not None and not isinstance(cost, CurrencyMismatch) else None
            with _tool_errors():
                store.rebook_print_spool(print_id, filament_index, spool.id if spool else None, new_grams, amount)
            if fit is not None:
                store.set_print_fields(print_id, fit=fit)
            store.set_print_fields(print_id, **outcome_fields)
            service.check_low_stock()
            updated = store.print_by_id(print_id)
            assert updated is not None
            return _print(updated, tz, store)
        if (grams is not None or spool_id is not None) and store.print_spools(print_id):
            indexes = [r.filament_index for r in store.print_spools(print_id)]
            raise ToolError(
                f"print {print_id} is multi-colour or refilled: pass filament_index (one of {indexes}) with grams or spool_id"
            )
        new_spool_id = row.spool_id if spool_id is None else spool_id
        new_grams = row.grams if grams is None else grams
        spool = _spool_by_id(store, new_spool_id) if new_spool_id is not None else None

        if spool_id is not None or grams is not None:
            # One transaction: refund the recorded deduction, deduct anew, record it.
            with _tool_errors():
                rebook_grams(store, print_id, spool, new_grams)
        if fit is not None:
            store.set_print_fields(print_id, fit=fit)
        store.set_print_fields(print_id, **outcome_fields)
        service.check_low_stock()
        updated = store.print_by_id(print_id)
        assert updated is not None
        return _print(updated, tz, store)

    # -- jobs ------------------------------------------------------------------

    def job_or_error(job_id: int) -> Job:
        job = store.job(job_id)
        if job is None:
            raise ToolError(f"job {job_id} not found")
        return job

    @mcp.tool(annotations=WRITE)
    async def create_job_from_3mf(path: str, name: str | None = None) -> dict[str, Any]:
        """Create a print job from a ready 3MF (MakerWorld, Printables), by its absolute path on the
        service machine, inside the configured ready_3mf_root.

        The author's print settings are dropped (the job prints with our sets and goals); the
        geometry, which part uses which filament, and the colour paint are kept. `filaments` lists
        the filaments the model uses: a multi-colour job gets a slot per filament. `name` is the
        job name (default: the file name).
        """
        root = settings.ready_3mf_root
        if root is None:
            raise ToolError("ready 3MF intake is off: set ready_3mf_root in config.toml")
        file = Path(path)
        if not file.is_absolute():
            raise ToolError("path must be an absolute path")
        # In a worker thread: a 3MF of up to 256 MB must not hold the event loop (presses, start watch).
        try:
            job = await asyncio.to_thread(create_job_from_3mf_file, store, settings, file, root, name)
        except JobError as exc:
            raise ToolError(str(exc)) from None
        manifest = parse_manifest(json.loads(job.manifest_json))
        return {
            "job_id": job.id, "name": job.name, "kind": job.kind, "status": job.status,
            "filaments": [{"index": f.index, "material": f.material, "color": f.color} for f in manifest.filaments],
        }

    @mcp.tool(annotations=WRITE)
    async def create_job(manifest_path: str) -> dict[str, Any]:
        """Create a print job from a CAD Workshop manifest, by its absolute path on the service machine.

        Works only when the service allows a jobs root; otherwise upload with `bambu-mcp upload`.
        A manifest marked `checks.failed` (the model or a kit plate failed its checks) is refused.
        `role_map_note` says why the role map the manifest names was not kept (null: kept or none named).
        """
        root = settings.jobs_root_allowed
        if root is None:
            raise ToolError(PATH_INTAKE_OFF)
        path = Path(manifest_path)
        if not path.is_absolute():
            raise ToolError("manifest_path must be an absolute path")
        # In a worker thread: the role facts pass is slow. jobs keeps intakes from interleaving.
        try:
            job = await asyncio.to_thread(create_job_from_path, store, settings, path, root)
        except JobError as exc:
            raise ToolError(str(exc)) from None
        return {
            "job_id": job.id, "name": job.name, "kind": job.kind, "status": job.status,
            "role_map_note": roles_note(settings, job.id),
        }

    @mcp.tool(annotations=WRITE)
    async def propose_job(
        job_id: int,
        slot: int | None = None,
        goal: str | list[str] | None = None,
        slots: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Send the job's proposal (settings, AMS slot, plate, goal) to Telegram with slice, change,
        slot and goal buttons.

        `slot` (1..16, AMS 1 is 1..4, AMS 2 is 5..8, 0 the external spool) is the owner's choice of slot: pass it
        only when the owner names one. It is stored with the job and used by later slices.
        Without it the stored slot is used, else the slot whose material matches the part.
        `goal` is the owner's print goal, pass it only when the owner names one: balanced,
        speed, strength, quality, cheap, light, fit or watertight, or [primary, secondary].
        It is stored with the job and sets that goal's base settings. Without it the stored
        goal is used, else the CAD agent's, else balanced. Returns the same text. Nothing is
        sliced or printed.

        `slots` is for a multi-colour job (create_job_from_3mf lists its `filaments`):
        {"<filament index>": slot 1..16}, only the filaments the owner named; the others get a
        slot by material and colour. A multi-colour job takes `slots`, never `slot`.
        """
        job_or_error(job_id)
        _check_slot_number(slot, profile)
        _check_goal(goal)
        by_filament = _filament_slots(slots, profile)
        try:
            text = await service.propose(job_id, slot, goal, slots=by_filament)
        except JobBusy:
            raise ToolError(f"job {job_id} is being sliced already") from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {"job_id": job_id, "text": text}

    @mcp.tool(annotations=WRITE)
    async def slice_job(
        job_id: int,
        settings: dict[str, Any] | None = None,
        slot: int | None = None,
        goal: str | list[str] | None = None,
        slots: dict[str, int] | None = None,
        roles: bool | None = None,
        copies: int | None = None,
        tower: bool | None = None,
    ) -> dict[str, Any]:
        """Start slicing a job on the owner's PC (woken if needed). Returns at once, never prints.

        `settings`: {"set": "standard" | "strong" | "draft"} and/or overrides: sparse_infill_density
        (0..100), sparse_infill_pattern, wall_loops (1..10), wall_generator, enable_support,
        support_type, brim_type, curr_bed_type, layer_height, top_shell_layers and
        bottom_shell_layers (0..20), outer_wall_speed (20..300 mm/s), seam_position, ironing_type,
        outer_wall_acceleration (500..20000 mm/s2), seam_slope_type (none, external, all).
        They win over the part's last settings and its hints, and are stored with the job:
        later slices and evaluate_job keep them fixed. `slot` (1..16, 0 the external
        spool) is the owner's choice of slot: pass it only when the owner names one. It is stored with the job. Without it the job's stored slot
        is used, else the slot whose material matches the part. `goal` (as in propose_job, only
        when the owner names one) is stored with the job and its base settings apply under
        `settings`. Follow it with job_status; the
        summary also goes to Telegram. `warning` is the AMS slot warning (a material mismatch,
        Russian) or null: tell the owner. `slots` as in propose_job, for a multi-colour job.

        `roles` (only when the owner asks) turns the part's role rules on or off: seam paint, extra
        walls around holes and threads, smoother outer walls on visible faces. Only a cad-workshop
        part with a role map has them. Stored with the job, null keeps the stored choice (none: off
        by default). `copies` (1..4) and `tower` (a cooling tower) are the owner's small-part choice,
        for a part whose layers slow down for cooling (the summary offers them). Naming either
        replaces the stored choice (the other one resets: 1 copy, no tower), `copies` 1 with `tower`
        false clears it. Refused for a part without a role map, for a multi-colour part and for a
        part whose manifest has `copies` (cad-workshop already laid N copies out, each its own object).
        job_status shows the choices under `compile` and what was applied under `compiler_lines`.
        """
        job = job_or_error(job_id)
        explicit, named = explicit_settings(settings, _job_nozzle(job), profile)
        _check_slot_number(slot, profile)
        _check_goal(goal)
        by_filament = _filament_slots(slots, profile)
        options: dict[str, Any] = {"named_set": named} if named else {}
        if slot is not None:
            options["slot"] = slot
        if by_filament:
            options["slots"] = by_filament
        if goal is not None:
            options["goal"] = goal
        if roles is not None:
            options["roles"] = roles
        if copies is not None or tower is not None:
            options["small"] = Small(copies=1 if copies is None else copies, tower=bool(tower))
        try:
            # The Telegram button's path: claimed now, sliced in a background task, so a
            # cancelled tool call never interrupts the slice.
            started = service.start_slice(job_id, explicit, **options)
        except JobBusy:
            raise ToolError(f"job {job_id} is being sliced already") from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {"job_id": job_id, "status": "slicing", "warning": started.warning}

    @mcp.tool(annotations=WRITE)
    async def evaluate_job(
        job_id: int,
        goal: str | list[str] | None = None,
        settings: dict[str, Any] | None = None,
        roles: bool | None = None,
    ) -> dict[str, Any]:
        """Find the best settings for a part's goal: wake the PC and slice up to 6 variants, one
        after another (the balanced settings first, then the goal's candidates, its base point
        among them). Never prints.

        `goal` (as in propose_job, only when the owner names one) is stored with the job first.
        `settings` (as in slice_job, only the owner's words) are stored with the job and fixed
        in every variant. The best variant for the goal becomes the job's settings, and the
        proposal with the table ("2️⃣ ✅ <settings> · ⏱ <min> мин · ⚖️ <g> г · 💰 <cost> · 💪
        <x>×", the chosen variant marked ✅, strength against the first, balanced variant, "?"
        when the agent did not measure it) goes to Telegram with one button per variant
        ("1️⃣", "✅ 2️⃣", ...). Kits are refused. `roles` (as in slice_job, only when the owner
        asks) is stored with the job first: with a part's roles on, every variant slices with its
        role rules, and the grid skips ironing when the part has no visible flat top.

        The run takes minutes. Within 90 s this returns `status` "done" with the same text,
        `chosen` (the ✅ variant) and `variants`. Otherwise `status` "evaluating": the run goes
        on, the table goes to Telegram, and job_status shows it under `evaluation` when done.
        A run that fails (or a restart cuts off) shows there as state "failed" with `error`:
        a table under `previous` is an earlier run's, not this one's. Follow with
        choose_variant or slice_job.
        """
        job = job_or_error(job_id)
        explicit, _named = explicit_settings(settings, _job_nozzle(job), profile)  # a set is expanded into it
        _check_goal(goal)
        try:
            task = service.start_evaluate(job_id, goal, explicit or None, roles=roles)
        except JobBusy:
            raise ToolError(f"job {job_id} is being sliced or evaluated already") from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        # asyncio.wait never cancels the run, also when this call is cancelled.
        done, _pending = await asyncio.wait({task}, timeout=EVAL_WAIT_S)
        if not done:
            return {
                "job_id": job_id,
                "status": "evaluating",
                "note": "the run goes on: the table goes to Telegram, job_status shows it when done",
            }
        text, error = task.result()
        if error is not None:
            raise ToolError(str(EvaluationFailed(error)))
        return {"job_id": job_id, "status": "done", "text": text, **_job_variants(store.job(job_id))}

    @mcp.tool(annotations=WRITE)
    async def choose_variant(job_id: int, n: int) -> dict[str, Any]:
        """Choose variant `n` (1..6) of the job's last evaluate_job run as its settings, as the
        variant's button («2️⃣») does. The owner's words (stored from slice_job or evaluate_job
        settings) still win over it. A following slice_job slices that variant again.
        Returns the proposal text, also sent to Telegram."""
        job_or_error(job_id)
        try:
            text = await service.choose_variant(job_id, n)
        except JobBusy:
            raise ToolError(f"job {job_id} is being sliced or evaluated already") from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {"job_id": job_id, "text": text}

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def reset_settings(job_id: int, keys: list[str] | None = None) -> dict[str, Any]:
        """Clear the owner's explicit settings of a job (those slice_job or evaluate_job stored),
        when the owner asks to drop them: all of them, or only `keys` (setting names, as in
        slice_job). Returns `explicit` (what is left) and `settings` (the job's settings now).
        Nothing is sliced. Refused while the job is being sliced or evaluated."""
        job_or_error(job_id)
        for key in keys or []:
            if key not in OVERRIDE_KEYS:
                raise ToolError(f"{key}: unknown setting, allowed: {', '.join(OVERRIDE_KEYS)}")
        try:
            settings = await service.reset_settings(job_id, keys)
        except JobBusy:
            raise ToolError(f"job {job_id} is being sliced or evaluated already") from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        job = store.job(job_id)
        return {"job_id": job_id, "explicit": _loads(job.explicit_json if job else None) or {}, "settings": settings}

    @mcp.tool(annotations=READ)
    async def job_status(job_id: int) -> dict[str, Any]:
        """A job: status, settings, the owner's explicit settings, AMS slot it was sliced with,
        the owner's chosen slot (1..16 or null: by material), goal, the evaluation (`running`,
        `done` with its variants and table lines, or `failed` with `error` and `failed_at`),
        plate type, nozzle, per-plate minutes, grams
        and cost (in its currency), the sliced file name, the slot warning (material mismatch)
        and the last error. `compile` is the owner's part compiler choice (roles, copies, tower: null
        when not made) and `compiler_lines` what the compiler applied to the last slice (Russian).
        `role_map` is "kept" or "unread" for a part whose manifest names a role map (null otherwise), and
        `role_map_note` the reason one was not kept (English, null when there is none)."""
        return _job_status(store, settings, job_or_error(job_id), tz)

    @mcp.tool(annotations=READ)
    async def jobs(limit: int = 10) -> dict[str, Any]:
        """Print jobs, newest first (limit 1..50)."""
        limit = max(1, min(limit, JOBS_MAX))
        return {"jobs": [_job_summary(j, tz) for j in store.jobs(limit)]}

    # -- printing (phase 3) ------------------------------------------------------

    @mcp.tool(annotations=DESTRUCTIVE)
    async def prepare_print(job_id: int, plate: int = 1) -> dict[str, Any]:
        """Check a sliced job against the printer and send the print confirmation to Telegram.

        Wakes the PC, fetches the sliced file and runs the pre-flight (idle printer, no AMS drying, USB stick,
        nozzle, slot material, spool remainder, file unchanged). `plate` is the kit's plate,
        always 1 for a part. Starts nothing: the print starts only when the owner presses the
        button under the confirmation in Telegram, within 10 minutes. Returns the confirmation
        text and its warnings (show them to the owner). Refusals list every blocking reason.
        """
        try:
            result = await service.prepare_print(job_id, plate)
        except PrintRefused as exc:
            raise ToolError(str(exc)) from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return {
            "confirm_id": result.confirm_id,
            "text": result.text,
            "warnings": list(result.warnings),
            "plate": getattr(result, "plate", None),
            "note": PREPARE_NOTE,
        }

    @mcp.tool(annotations=DESTRUCTIVE)
    async def remember_empty_plate(plate_type: str | None = None) -> dict[str, Any]:
        """Record a fresh camera frame of the empty bed as the reference of `plate_type` (the default plate's
        when omitted), replacing the previous one, for the empty-plate check before a print start. Only while
        the printer is idle: clear the bed and turn the chamber light on first. Starts nothing."""
        try:
            return await service.remember_empty_plate(plate_type)
        except PlateRefRefused as exc:
            raise ToolError(f"{exc}: {' / '.join(exc.lines)}") from None

    @mcp.tool(annotations=READ, structured_output=False)  # text and a picture, as content items
    async def check_plate(plate_type: str | None = None) -> list[Any]:
        """Run the empty-plate check now, for tuning `[plate_check]`: the verdict (status, reason, score,
        floor, shift, differing blocks) and the frame with the ROI outlined and differing blocks boxed.
        Advisory only, starts and blocks nothing."""
        verdict, frame = await service.check_plate(plate_type)
        if verdict is None:
            return [json.dumps({"status": None, "note": "the plate check is off in config.toml"})]
        content: list[Any] = [json.dumps(verdict.to_dict(), ensure_ascii=False)]
        if frame:
            image = await asyncio.to_thread(annotate, frame, verdict, settings.plate_check)
            content.append(Image(data=image, format="jpeg"))
        return content

    @mcp.tool(annotations=DESTRUCTIVE)
    async def upload_to_printer(job_id: int, plate: int = 1) -> dict[str, Any]:
        """Copy a sliced job to the printer's storage (microSD or USB stick) after the same checks as
        prepare_print, and start nothing. For a printer kept in cloud mode, where Bambu's lock refuses a
        LAN start: the owner starts the file from Bambu Handy or the printer screen. `plate` is the kit's
        plate, always 1 for a part. Returns the file name, minutes, grams and warnings (show them to the
        owner). Refusals list every blocking reason."""
        try:
            return await service.upload_to_printer(job_id, plate)
        except PrintRefused as exc:
            raise ToolError(str(exc)) from None
        except KeyError:
            raise ToolError(f"job {job_id} not found") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def pause_print() -> dict[str, Any]:
        """Pause the current print. Works only while the printer is RUNNING, sent once.

        There is no resume tool: the owner resumes with the Resume button, and the service resumes by
        itself only a pause that is neither the owner's nor an emergency (auto_resume).
        """
        try:
            paused = await service.pause_print()
        except ControlRefused as exc:
            raise ToolError(str(exc)) from None
        return {"sent": "pause", **paused, "note": PAUSE_NOTE}

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def set_bed_temp(target: int) -> dict[str, Any]:
        """Set the bed's target temperature in whole C (0 turns the heater off): only when the owner asks.

        Only while the printer is idle (its profile's idle states, IDLE, FINISH or FAILED on a P2S)
        and its state is fresh: a print's G-code owns the bed. The printer keeps heating until
        it is set again or a print starts and finishes: the service reminds the owner every hour, with a
        button that turns it off. Sent once: printer_status shows bed_temp
        rising within a minute.
        """
        try:
            sent = await service.set_bed_temp(target)
        except ControlRefused as exc:
            raise ToolError(str(exc)) from None
        return {"sent": "bed_temp", **sent}

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def set_print_speed(level: Literal["silent", "standard", "sport", "ludicrous"]) -> dict[str, Any]:
        """Set the current print's speed level: silent (50 %), standard (100 %), sport (124 %),
        ludicrous (166 %). Only when the owner asks, and only while the printer is RUNNING or PAUSE.

        The level holds for this print only. Sent once: the printer recalculates remaining_min in its
        next report, so read printer_status a minute later. remaining_min_before is the estimate
        at the old level. sport and ludicrous can cost quality on tall or thin parts: say so.
        """
        number = next(n for n, name in SPEED_LEVELS.items() if name == level)
        try:
            sent = await service.set_print_speed(number)
        except ControlRefused as exc:
            raise ToolError(str(exc)) from None
        return {"sent": "print_speed", **sent}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def dry_ams(ams: int, temp: int | None = None, hours: int | None = None) -> dict[str, Any]:
        """Start drying an AMS unit (ams 0 is the first). Runs the AMS heater: only when the owner asks.

        Needs an idle printer and a unit that reports no reason against drying. Without temp or
        hours the defaults come from the loaded spools' catalogue lines (dry_c, dry_h): the lowest
        temperature among them (safe for all) and the longest time. A loaded spool without a line
        or without drying values uses its material preset (12 h). Both stay inside the printer's
        range. When the run ends by itself, every active spool mapped to the unit gets last_dried_on
        = today (a run you stop does not count). Sent once: call ams_status after about 30 s, its dryers[].start says "started" or "ignored".
        """
        try:
            sent = service.start_drying(ams, temp=temp, hours=hours)
        except DryRefused as exc:
            raise ToolError(str(exc)) from None
        return {"sent": sent, "note": "Sent once, not retried. Check the AMS on the printer screen."}

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def mark_dried(spool_id: int, dried_on: str | None = None) -> dict[str, Any]:
        """Record that a spool was dried outside the AMS (oven, dryer box): sets its last_dried_on.

        dried_on is an ISO date (YYYY-MM-DD), default today in the owner's timezone, never later than today.
        """
        _check_date("dried_on", dried_on)
        _spool_by_id(store, spool_id)
        today = datetime.now(tz).date()
        day = date.fromisoformat(dried_on) if dried_on else today
        if day > today:
            raise ToolError("dried_on is in the future: a drying date cannot be after today")
        with _tool_errors():
            store.mark_dried([spool_id], day)
        return _spool(_spool_by_id(store, spool_id), catalogue_for(store))

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def stop_drying(ams: int) -> dict[str, Any]:
        """Stop drying an AMS unit. Sent once."""
        try:
            service.stop_drying(ams)
        except DryRefused as exc:
            raise ToolError(str(exc)) from None
        return {"sent": "stop", "ams": ams}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def request_stop() -> dict[str, Any]:
        """Ask the owner in Telegram whether to stop the current print (PREPARE, RUNNING or PAUSE).

        Stops nothing itself: the print stops only when the owner presses the stop button
        under that message, within 10 minutes. A stopped print cannot be resumed.
        """
        try:
            stop = await service.request_stop()
        except ControlRefused as exc:
            raise ToolError(str(exc)) from None
        return {"confirm_id": stop.confirm_id, "text": stop.text, "note": STOP_NOTE}

    # -- calibrations and Studio presets (filament KB stage 2) ------------------

    def known_bases() -> frozenset[str] | None:
        bases = getattr(service, "known_bases", None)
        return bases() if callable(bases) else None

    def checked_calibration(
        line_id: str, nozzle_diameter: str | float | None, values: Mapping[str, Any], test: str, scope: str,
        scope_key: str | None, nozzle_type: str, measured_on: str | None,
    ) -> dict[str, Any]:
        """``store.add_calibration`` arguments, every one checked (ToolError naming the bad one)."""
        with _tool_errors():
            catalogue_for(store).get(line_id)
        nozzle = _nozzle(nozzle_diameter, profile, service.state)
        if nozzle_type not in NOZZLE_TYPES:
            raise ToolError(f"nozzle_type must be one of {', '.join(NOZZLE_TYPES)}, got {nozzle_type!r}")
        key = _scope_key(store, line_id, scope, scope_key)
        if not values:
            raise ToolError("values: at least one key is needed")
        with _tool_errors():
            checked = check_values(values)
        if not test.strip():
            raise ToolError("test must name the calibration test, e.g. flow rate")
        try:
            measured = date.fromisoformat(measured_on) if measured_on is not None else datetime.now(tz).date()
        except ValueError:
            raise ToolError(f"measured_on must be an ISO date (YYYY-MM-DD), got {measured_on!r}") from None
        return {
            "line_id": line_id, "scope": scope, "scope_key": key, "printer_profile": profile.name,
            "nozzle_diameter": nozzle, "nozzle_type": nozzle_type, "values": checked, "test": test.strip(),
            "measured_on": measured,
        }

    def add_calibration(fields: dict[str, Any], notes: str | None) -> Calibration:
        with _tool_errors():
            return store.add_calibration(**fields, notes=notes, now=datetime.now(timezone.utc))

    async def awake_slicer() -> Any:
        try:
            return await service.awake_slicer()
        except ValueError as exc:
            raise ToolError(str(exc)) from None

    async def scanned_presets(slicer: Any) -> list[dict]:
        try:
            return await slicer.studio_presets()
        except FetchError as exc:
            raise ToolError(str(exc)) from None

    @mcp.tool(annotations=WRITE)
    async def calibration_add(
        line_id: str,
        nozzle_diameter: str | float,
        values: dict[str, float | int],
        test: str,
        scope: str = "line",
        scope_key: str | None = None,
        nozzle_type: str = NOZZLE_TYPE,
        measured_on: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Store calibrated filament preset values of a catalogue line for this printer and nozzle.
        It becomes the active calibration of its key (line, scope, scope_key, printer, nozzle diameter
        and type), the previous one stays as inactive history.

        values: Studio filament keys with numbers, e.g. {"filament_flow_ratio": 0.98,
        "pressure_advance": 0.025}, checked against the registry (unknown key or out of range: refused).
        scope: line (no scope_key), colour (the spool colour_slug), batch (the spool batch text, exact)
        or spool (a spool id of this line). Slices of linked spools layer them line < colour < batch <
        spool. measured_on is an ISO date, today by default. nozzle_type high-flow calibrations are
        stored but not applied yet: slicing uses the standard nozzle ones.
        """
        fields = checked_calibration(line_id, nozzle_diameter, values, test, scope, scope_key, nozzle_type,
                                     measured_on)
        answer = _calibration(add_calibration(fields, notes))
        if nozzle_type != NOZZLE_TYPE:
            answer["note"] = HIGH_FLOW_NOTE
        return answer

    @mcp.tool(annotations=WRITE)
    async def record_wizard(
        spool_id: int,
        flow_ratio: float | None = None,
        max_volumetric_speed: float | None = None,
        pressure_advance: float | None = None,
        scope: str = "line",
        nozzle_diameter: str | float | None = None,
        measured_on: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Record what the owner read off Bambu Studio's calibration wizards for a spool: flow ratio
        (filament_flow_ratio), max volumetric speed (filament_max_volumetric_speed, mm3/s) and flow
        dynamics K (pressure_advance), at least one. Stored as a calibration, as calibration_add does,
        of the spool's catalogue line (a spool with no line is refused: spool_links, update_spool).
        scope: line (default), colour (needs the spool's colour_slug), batch (needs its batch) or spool
        (this spool only). The nozzle is the printer's current one unless given, standard nozzle type.
        Answers the stored `calibration` and the spool's new `preset_name` (see calibration_resolve).
        """
        spool = _spool_by_id(store, spool_id)
        if not spool.line_id:
            raise ToolError(f"spool {spool_id} has no catalogue line: link it first "
                            "(spool_links lists candidates, update_spool sets line_id)")
        keys = {"colour": ("colour_slug", spool.colour_slug), "batch": ("batch", spool.batch)}
        scope_key = str(spool.id) if scope == "spool" else None
        if scope in keys:
            key_name, scope_key = keys[scope]
            if not scope_key:
                raise ToolError(f"spool {spool_id} has no {key_name} for scope {scope}: "
                                f"set it with update_spool({key_name}=...)")
        values = {
            key: value
            for key, value in (
                ("filament_flow_ratio", flow_ratio),
                ("filament_max_volumetric_speed", max_volumetric_speed),
                ("pressure_advance", pressure_advance),
            )
            if value is not None
        }
        names = [WIZARD_NAMES[key] for key in values]
        checked = checked_calibration(spool.line_id, nozzle_diameter, values, "Studio wizard: " + ", ".join(names),
                                     scope, scope_key, NOZZLE_TYPE, measured_on)
        stored = add_calibration(checked, notes)
        with _tool_errors():
            result = resolve(spool, catalogue_for(store), store.calibrations(), profile, checked["nozzle_diameter"],
                             known_bases())
        assert result is not None  # the spool's line_id was checked above
        return {"calibration": _calibration(stored), "preset_name": result.preset_name}

    @mcp.tool(annotations=WRITE)
    async def attach_scan(
        print_id: int,
        path: str,
        coupon: str = "wall",
        layer_height_mm: float | None = None,
        px_per_mm: float | None = None,
    ) -> dict[str, Any]:
        """Attach a scan of a printed reference coupon to a print, by the scan's absolute path on the
        service machine, inside the configured scans_root. A copy is stored, so the file may be deleted.

        `coupon`: wall, seam, small or other. A wall (and small) coupon is analysed for banding: the
        answer has the index, the kind (clean, periodic = mechanics, noise = extrusion) and the scale
        source, and `text` is the Russian answer for the owner. The other coupons are stored only.
        `layer_height_mm` defaults to the print's sliced layer height. `px_per_mm` is the scan scale,
        read from the file's DPI or the coupon's ticks when left out. JPEG, PNG or TIFF, up to 16 MB.
        """
        try:
            # Off the event loop: decoding and the analysis are CPU-bound for a few seconds.
            # One analysis at a time: two decoded images at once would not fit MemoryMax.
            scan, report = await asyncio.to_thread(
                locked, attach_scan_file, store, settings, print_id, Path(path), coupon, layer_height_mm, px_per_mm
            )
        except ScanError as exc:
            raise ToolError(exc.text) from None
        text = report_text(report) if report else f"Скан купона {coupon} сохранён, анализ не нужен."
        return {**_scan(scan), "text": text}

    @mcp.tool(annotations=READ)
    async def scans(print_id: int) -> dict[str, Any]:
        """Scans attached to a print, oldest first, each with its stored analysis and Russian `text`."""
        if store.print_by_id(print_id) is None:
            raise ToolError(f"print {print_id} not found")
        out = []
        for scan in store.scans_for_print(print_id):
            item = _scan(scan)
            item["text"] = report_text(item["report"]) if item["report"] else None
            out.append(item)
        return {"scans": out}

    @mcp.tool(annotations=READ)
    async def print_passport(print_id: int) -> dict[str, Any]:
        """What a print was made from: the print, its model (manifest commit and file hashes), the slicer
        settings, each filament's generated preset, the flags sent at start (null for a print started from
        Studio or whose start was not confirmed) and the printer firmware (null only until the printer has
        reported its version), the G-code linter's findings
        for the printed plate (`lint`), `slice_source` ("print": the slice snapshot taken at the start, or the
        job's current result for older prints, which a re-slice may have changed), `compiler` (what the
        part compiler applied: role overrides, the slice-agent directive, its summary lines and the CAD
        geometry rules, null for a print sliced without it), its scans, and `k` (the pressure advance value, not tracked yet). A print without a job answers
        with null model and slicer."""
        try:
            return print_passport_of(store, print_id)
        except UnknownPrint as exc:
            raise ToolError(str(exc)) from None

    @mcp.tool(annotations=READ)
    async def calibrations(line_id: str | None = None, include_inactive: bool = False) -> dict[str, Any]:
        """Stored calibrations, newest first: the active ones, or with include_inactive the history too."""
        rows = store.calibrations(line_id, active_only=not include_inactive)
        return {"calibrations": [_calibration(c) for c in rows]}

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def calibration_set_active(calibration_id: int, active: bool) -> dict[str, Any]:
        """Switch a calibration on or off. Switching an old one on switches off the active one of its key."""
        with _tool_errors():
            store.set_calibration_active(calibration_id, active)
        return _calibration(next(c for c in store.calibrations(active_only=False) if c.id == calibration_id))

    # -- calibration runs (filament KB stage 5B) -------------------------------

    def run_or_error(run_id: int) -> CalibrationRun:
        run = store.run(run_id)
        if run is None:
            raise ToolError(f"прогона #{run_id} нет")
        return run

    def run_view(run: CalibrationRun) -> dict[str, Any]:
        jobs = []
        for rj in store.run_jobs(run.id):
            job = store.job(rj.job_id)
            jobs.append({"job_id": rj.job_id, "value": rj.value, "status": job.status if job else None,
                         "printed": store.job_printed(rj.job_id)})
        record: dict[str, Any] | None = None
        if run.calibration_id is not None:
            found = next((c for c in store.calibrations(run.line_id, active_only=False)
                          if c.id == run.calibration_id), None)
            record = _calibration(found) if found else None
        elif run.fit_id is not None:
            found_fit = next((f for f in store.fit_results(run.material, active_only=False)
                              if f.id == run.fit_id), None)
            record = _fit_result(found_fit) if found_fit else None
        return {
            "id": run.id, "kind": run.kind, "line_id": run.line_id, "spool_id": run.spool_id, "slot": run.slot,
            "nozzle_diameter": run.nozzle_diameter, "nozzle_type": run.nozzle_type, "material": run.material,
            "variable": run.variable, "plan": run.plan, "process": run.process, "status": run.status,
            "error": run.error, "winner": run.winner, "record": record, "jobs": jobs,
            "created_at": run.created_at.isoformat(),
            "closed_at": run.closed_at.isoformat() if run.closed_at else None,
        }

    @mcp.tool(annotations=WRITE)
    async def calibration_run_create(
        kind: str,
        slot: int,
        start: float | None = None,
        stop: float | None = None,
        step: float | None = None,
        values: list[float] | None = None,
        feature: str | None = None,
        material: str | None = None,
        variable: str = "length",
    ) -> dict[str, Any]:
        """Start a calibration run for the spool in `slot` (its catalogue line must be linked).

        kind: temp_tower (one tower, hottest block at the bottom, start/stop/step in °C, by default the
        line's nozzle range, step 5), retraction (one job per value, `values` in mm or a start/stop/step
        range, variable length or speed) or fit (one cad-workshop coupon, `feature` hole, press, slide,
        magnet or thread, range in mm, `material` a printer.toml [materials.*] key, the line's material
        by default). Returns at once with status building: the PC builds the models and slices each
        job in the background, then the owner gets a Telegram message (ready or failed). Run jobs are
        sliced with the default process and no goal, variant or settings. Nothing is printed: each job
        is printed with prepare_print as usual, and only from the run's spool in its slot.
        """
        try:
            run = service.start_calibration_run(kind, slot, start=start, stop=stop, step=step, values=values,
                                                feature=feature, material=material, variable=variable)
        except JobBusy as exc:
            raise ToolError(str(exc)) from None
        except (ValueError, KeyError) as exc:
            raise ToolError(str(exc.args[0]) if exc.args else str(exc)) from None
        return run_view(run)

    @mcp.tool(annotations=READ)
    async def calibration_runs(run_id: int | None = None, open_only: bool = False) -> dict[str, Any]:
        """Calibration runs, newest first (or the one `run_id`): the plan, the status (building, ready,
        done, cancelled, failed) and its error, each job with the value it tests, its status and
        whether it was printed, the winner and the calibration or fit record it made."""
        if run_id is not None:
            return {"runs": [run_view(run_or_error(run_id))]}
        return {"runs": [run_view(r) for r in store.runs(open_only=open_only)]}

    @mcp.tool(annotations=WRITE)
    async def calibration_run_pick(
        run_id: int,
        value: float,
        scope: str = "line",
        scope_key: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Record the winner of a ready run and close it as done. `value` must be one of the run's
        planned values. temp_tower and retraction: an active calibration of the line (scope line by
        default, or colour, batch, spool with scope_key) with the run in its `test`. fit: the raw
        winning clearance in fit_results for the run's material, nozzle and feature, the previous
        one of that key turns inactive. `text` is the Russian answer for the owner and names the
        values that were never printed.
        """
        run = run_or_error(run_id)
        if run.status != "ready":
            raise ToolError(f"прогон #{run.id} {RUN_STATUS_RU.get(run.status, run.status)}, выбрать победителя нельзя")
        try:
            winner = pinned_value(run, value)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        now = datetime.now(timezone.utc)
        unprinted = sorted({v for j in store.run_jobs(run.id) if not store.job_printed(j.job_id)
                            for v in ([j.value] if j.value is not None else planned(run))})
        if run.kind == "fit":
            try:
                fit = store.close_run_with_fit(run.id, float(winner), datetime.now(tz).date(), notes, now)
            except (KeyError, ValueError) as exc:
                raise ToolError(str(exc.args[0]) if exc.args else str(exc)) from None
            record: dict[str, Any] = _fit_result(fit)
            text = (f"Прогон #{run.id}: победитель {winner:g} мм. В cad-workshop: {run.variable} для "
                    f"{run.material}, правило clearance_add_mm там же.")
        else:
            fields = checked_calibration(run.line_id, run.nozzle_diameter, {run.variable: winner},
                                         calibration_test_text(run), scope, scope_key, run.nozzle_type, None)
            measured = fields.pop("measured_on")
            try:
                cal = store.close_run_with_calibration(run.id, float(winner), fields, notes, measured, now)
            except (KeyError, ValueError) as exc:
                raise ToolError(str(exc.args[0]) if exc.args else str(exc)) from None
            record = _calibration(cal)
            text = f"Прогон #{run.id}: победитель {winner:g}, записан в калибровку #{cal.id} линии {run.line_id}."
        if unprinted:
            text += " Не печатались: " + ", ".join(f"{v:g}" for v in unprinted) + "."
        return {"run": run_view(run_or_error(run.id)), "record": record, "unprinted": unprinted, "text": text}

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def calibration_run_cancel(run_id: int) -> dict[str, Any]:
        """Cancel a building or ready run: a building run stops after the current step, its jobs are
        refused at print. Cancelling a cancelled run changes nothing, a done or failed one is refused."""
        try:
            run = service.cancel_calibration_run(run_id)
        except KeyError:
            raise ToolError(f"прогона #{run_id} нет") from None
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return run_view(run)

    @mcp.tool(annotations=READ)
    async def fit_results(material: str | None = None, include_inactive: bool = False) -> dict[str, Any]:
        """Fit coupon winners, newest first: the raw clearance in mm per printer.toml material, nozzle
        and feature (hole, press, slide, magnet, thread), the active ones or with include_inactive
        the history too. cad-workshop applies its clearance_add_mm rule on top for a non-PLA material."""
        return {"fit_results": [_fit_result(f) for f in store.fit_results(material, active_only=not include_inactive)]}

    @mcp.tool(annotations=READ)
    async def calibration_resolve(
        spool_id: int | None = None,
        line_id: str | None = None,
        colour_slug: str | None = None,
        batch: str | None = None,
        nozzle_diameter: str | float | None = None,
    ) -> dict[str, Any]:
        """The filament preset a slice would use: of a spool (spool_id) or of a line with an optional
        colour_slug and batch (line_id). The BMCP preset name, the Studio base, each value over the base
        with its layer (catalogue, line, colour, batch, spool) and source, and Russian notes. The nozzle
        is the printer's current one unless given. The base fallback follows the bases the slice-agent
        last reported, without waking the PC: `bases_known` false says the vendor base is assumed.
        `catalogue_reference`: an unverified line's catalogue values, for reference only (never applied).
        """
        if (spool_id is None) == (line_id is None):
            raise ToolError("give spool_id or line_id, not both" if spool_id is not None
                            else "give spool_id or line_id")
        nozzle = _nozzle(nozzle_diameter, profile, service.state)
        catalogue, rows, bases = catalogue_for(store), store.calibrations(), known_bases()
        with _tool_errors():
            if spool_id is not None:
                if colour_slug is not None or batch is not None:
                    raise ToolError("colour_slug and batch go with line_id: a spool has its own")
                spool = _spool_by_id(store, spool_id)
                if not spool.line_id:
                    raise ToolError(f"spool {spool_id} is not linked to a catalogue line")
                result = resolve(spool, catalogue, rows, profile, nozzle, bases)
                missing = spool.line_id
            else:
                assert line_id is not None
                _check_colour_slug(colour_slug)
                batch = (batch.strip() or None) if batch is not None else None
                result = resolve_line(line_id, catalogue, rows, profile, nozzle, bases, colour_slug, batch)
                missing = line_id
        if result is None:
            raise ToolError(f"no catalogue line {missing!r}")
        answer = {**_resolution(result, nozzle), "bases_known": bases is not None}
        reference = catalogue_reference(catalogue.get(missing))
        if reference:
            answer["catalogue_reference"] = reference
        if bases is None:
            answer["note"] = BASES_UNKNOWN_NOTE
        return answer

    @mcp.tool(annotations=WRITE_IDEMPOTENT)
    async def studio_presets_scan() -> dict[str, Any]:
        """The owner's Bambu Studio user filament presets on the PC (wakes it): name, base (inherits),
        account folder, the registry values they set and the other keys by name only."""
        return {"presets": await scanned_presets(await awake_slicer())}

    @mcp.tool(annotations=WRITE)
    async def studio_preset_import(
        name: str,
        line_id: str,
        nozzle_diameter: str | float,
        scope: str = "line",
        scope_key: str | None = None,
    ) -> dict[str, Any]:
        """Store a Studio user preset's registry values (studio_presets_scan, exact name) as a
        calibration of a line, as calibration_add does, with test "imported from Studio: <name>".
        Keys outside the registry are never imported: `not_imported` names them. Refused when the
        preset sets no registry value."""
        # Everything but the values checked before the PC is woken: a placeholder stands in for them.
        checked = checked_calibration(line_id, nozzle_diameter, {"filament_flow_ratio": 1.0},
                                     IMPORT_TEST.format(name=name), scope, scope_key, NOZZLE_TYPE, None)
        presets = [p for p in await scanned_presets(await awake_slicer()) if p["name"] == name]
        if not presets:
            raise ToolError(f"no Studio preset named {name!r} (the name must match exactly, see studio_presets_scan)")
        if any(p["values"] != presets[0]["values"] for p in presets[1:]):
            accounts = ", ".join(p["account"] for p in presets)
            raise ToolError(f"Studio presets named {name!r} differ between accounts {accounts}")
        preset = presets[0]
        if not preset["values"]:
            raise ToolError(f"Studio preset {name!r} sets no registry values: nothing to import")
        with _tool_errors():
            checked["values"] = check_values(preset["values"])
        answer = {
            "calibration": _calibration(add_calibration(checked, None)),
            "inherits": preset["inherits"],
            "not_imported": list(preset["other_keys"]),
        }
        family = catalogue_for(store).get(line_id).material.upper().split("-")[0]
        if family not in re.split(r"[^A-Z0-9]+", preset["inherits"].split(" @")[0].upper()):
            answer["warning"] = (
                f"the preset inherits {preset['inherits']!r}, not a {family} preset like line {line_id}: "
                "check that the values fit this filament"
            )
        return answer

    @mcp.tool(annotations=DESTRUCTIVE_IDEMPOTENT)
    async def export_presets(spool_id: int | None = None, line_id: str | None = None) -> dict[str, Any]:
        """Write the generated BMCP presets into Bambu Studio on the PC (wakes it), for the printer's
        current nozzle: of one spool (spool_id) or of a line (line_id: its line preset and each active
        spool of it). Only `BMCP *` presets are written, an existing one of the same name is replaced.
        Returns the written names and the refused ones with the reason.
        """
        if (spool_id is None) == (line_id is None):
            raise ToolError("give spool_id or line_id, not both" if spool_id is not None
                            else "give spool_id or line_id")
        nozzle = _nozzle(None, profile, service.state)
        catalogue = catalogue_for(store)
        if spool_id is not None:
            spool = _spool_by_id(store, spool_id)
            if not spool.line_id:
                raise ToolError(f"spool {spool_id} is not linked to a catalogue line")
            spools = [spool]
        else:
            with _tool_errors():
                catalogue.get(line_id)
            spools = [s for s in store.spools() if s.line_id == line_id]
        slicer = await awake_slicer()
        available = await slicer.bases()
        rows = store.calibrations()
        with _tool_errors():
            found = [resolve_line(line_id, catalogue, rows, profile, nozzle, available)] if line_id else []
            found += [resolve(s, catalogue, rows, profile, nozzle, available) for s in spools]
        unique = {r.preset_name: r for r in found if r is not None}
        exported, refused = [], []
        for r in unique.values():
            try:
                exported.append(await slicer.export_preset(r.preset_name, r.base, r.overrides()))
            except FetchError as exc:
                if exc.text == OLD_AGENT_STUDIO_TEXT:  # every other preset would meet the same
                    raise ToolError(str(exc)) from None
                refused.append({"name": r.preset_name, "error": str(exc)})
        return {"nozzle": nozzle, "exported": exported, "refused": refused}

    # -- shop prices (plan 2026-12-05-prices) ------------------------------------

    def price_tracker() -> PriceTracker:
        tracker = getattr(service, "prices", None)
        if not isinstance(tracker, PriceTracker):
            raise ToolError("price tracking is not available in this service")
        return tracker

    def price_link_entry(tracker: PriceTracker, link_id: int) -> dict[str, Any] | None:
        link = store.price_link(link_id)
        if link is None:
            return None
        line = catalogue_for(store).lines.get(link.line_id)
        return link_entry(store, link, line, None, datetime.now(UTC), tracker.checking())

    @mcp.tool(annotations=READ)
    async def price_links(line_id: str | None = None) -> dict[str, Any]:
        """Shop links whose prices are tracked, of one catalogue line or of all. Each link: its last
        check (status ok, no_price, blocked, error or manual, price, high, offers, in_stock, reason),
        the current price (newest ok or manual price of the last 14 days), per_kg (that price per
        kilogram: the link's net_g, else the line's first spool kind), suspicious (a UAH price under
        50 per kg: a placeholder or a slip, never the best price), trend_30d {min, max} and, for
        hotline.ua, the shops of the last check. Prices are in major units of `currency` (UAH).
        With line_id also `best`: the cheapest current UAH price per kg."""
        tracker = price_tracker()
        catalogue = catalogue_for(store)
        if line_id is not None:
            return prices_view(store, catalogue, line_id, None, datetime.now(UTC), checking=tracker.checking())
        now = datetime.now(UTC)
        return {"links": [link_entry(store, link, catalogue.lines.get(link.line_id), None, now, tracker.checking())
                          for link in store.price_links()]}

    @mcp.tool(annotations=WRITE_OPEN)
    async def add_price_link(
        line_id: str, url: str, colour_slug: str | None = None, net_g: int | None = None, manual: bool = False
    ) -> dict[str, Any]:
        """Track a shop page's price for a catalogue line (and colour: colour_slug, e.g. jet-black,
        none for any colour). url: https only, the page of one product. A hotline.ua link must be a
        product (one colour), not a group page. net_g: grams in the listing when it is not the line's
        default spool. manual: never fetched, the owner enters prices (record_price). Unless manual,
        the page is checked once now. Pages behind bot protection end as blocked and are never
        bypassed: they take a manual price."""
        tracker = price_tracker()
        try:
            link = tracker.add_link(line_id, url, colour_slug=colour_slug, net_g=net_g, manual=manual)
        except PriceRefused as exc:
            raise ToolError(str(exc)) from None
        check, note = None, None
        if not link.manual:
            try:
                check = await tracker.start_check(link.id)
            except PriceRefused as exc:
                note = str(exc)
        return {"link": price_link_entry(tracker, link.id), "check": check_entry(check), "note": note}

    @mcp.tool(annotations=DESTRUCTIVE)
    async def remove_price_link(link_id: int) -> dict[str, Any]:
        """Stop tracking a shop link: deletes the link with its whole price history."""
        try:
            price_tracker().remove_link(link_id)
        except PriceRefused as exc:
            raise ToolError(str(exc)) from None
        return {"removed": link_id}

    @mcp.tool(annotations=WRITE_OPEN)
    async def check_prices(link_id: int | None = None) -> dict[str, Any]:
        """Check a link's price now (fetches the shop page), or every fetched link when link_id is
        omitted, one after another. At most once per link per 10 minutes: one link checked sooner is
        refused with the minutes left, links checked sooner are skipped when all are checked."""
        try:
            checks = await price_tracker().check_now(link_id)
        except PriceRefused as exc:
            raise ToolError(str(exc)) from None
        return {"checks": [check_entry(c) for c in checks]}

    @mcp.tool(annotations=WRITE)
    async def record_price(link_id: int, price_uah: float, in_stock: bool | None = None) -> dict[str, Any]:
        """Record a price the owner read on the page (UAH, 1 to 100000), status manual: for a manual
        link, or one whose page can't be read (blocked, error, no price)."""
        tracker = price_tracker()
        try:
            check = tracker.record_price(link_id, price_uah, in_stock)
        except PriceRefused as exc:
            raise ToolError(str(exc)) from None
        return {"check": check_entry(check), "link": price_link_entry(tracker, link_id)}

    @mcp.tool(annotations=READ)
    async def price_history(link_id: int, days: int = 90) -> dict[str, Any]:
        """A link's checks of the last `days` (1 to 400), oldest first."""
        tracker = price_tracker()
        entry = price_link_entry(tracker, link_id)
        if entry is None:
            raise ToolError(f"no price link {link_id}")
        since = datetime.now(UTC) - timedelta(days=max(1, min(days, 400)))
        return {"link": entry, "checks": [check_entry(c) for c in store.price_checks(link_id, since=since)]}

    return mcp


def build_app(
    service: StatusSource,
    store: Store,
    secrets: Secrets,
    settings: Settings,
    *,
    camera: Camera | None = None,
    max_job_file_bytes: int = MAX_FILE_BYTES,
    app_routes: list[Route] | None = None,
) -> Starlette:
    """The MCP Streamable HTTP app at ``/mcp`` and ``POST /jobs``, behind the bearer-token middleware."""
    if camera is None:
        # Fail fast when another snapshot is running instead of queueing behind it.
        camera = functools.partial(camera_module.snapshot, secrets, settings, wait=False)
    mcp = build_mcp(service, store, settings, camera)
    app = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        transport_security=_allowed(settings.listen),
    )
    app.router.routes.append(
        Route(JOBS_PATH, _jobs_endpoint(store, settings, max_job_file_bytes), methods=["POST"])
    )
    if app_routes is None:
        from bambu_mcp.app_api import app_routes as v1_routes

        app_routes = v1_routes(service, store, settings, mcp, camera)
    app.router.routes.extend(app_routes)
    app.add_middleware(BearerTokenMiddleware, tokens=secrets.client_tokens, app_tokens=secrets.app_tokens)
    return app


# -- job upload ----------------------------------------------------------------------


def _jobs_endpoint(
    store: Store, settings: Settings, max_file: int
) -> Callable[[Request], Awaitable[Response]]:
    """``POST /jobs``: multipart ``manifest`` + ``file`` -> 201 ``{"job_id", ...}``.

    The body is streamed: the declared length and a running total are checked
    against the caps, and the 3MF goes to a temp file, never fully into memory
    before the caps hold.
    """
    limit = max_file + MAX_MANIFEST_BYTES + SIDECAR_MAX_BYTES + _BODY_SLACK

    def refuse(exc: JobError) -> JSONResponse:
        too_large = isinstance(exc, JobTooLarge)
        log.info("job upload refused: %s", exc)
        return JSONResponse(
            {"error": "too_large" if too_large else "bad_request", "detail": str(exc)},
            status_code=413 if too_large else 422,
        )

    async def endpoint(request: Request) -> Response:
        upload: JobUpload | None = None
        try:
            kind, options = parse_options_header(request.headers.get("content-type", ""))
            boundary = options.get(b"boundary")
            if kind != b"multipart/form-data" or not boundary:
                raise JobError("expected multipart/form-data")
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > limit:
                raise JobTooLarge("request is too large")
            upload = JobUpload(boundary, incoming_dir(settings), max_file, MAX_MANIFEST_BYTES)
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > limit:
                    raise JobTooLarge("request is too large")
                upload.write(chunk)
            manifest_bytes, path = upload.finish()
            job = await asyncio.to_thread(
                create_job_from_bytes,
                store, settings, manifest_bytes, path.read_bytes(),
                None if upload.roles is None else bytes(upload.roles),
            )
        except JobError as exc:
            return refuse(exc)
        except Exception:
            log.exception("job upload failed unexpectedly")
            return JSONResponse({"error": "internal", "detail": "internal error"}, status_code=500)
        finally:
            if upload is not None:
                upload.discard()
        return JSONResponse(
            {
                "job_id": job.id, "name": job.name, "kind": job.kind, "status": job.status,
                "role_map_note": roles_note(settings, job.id),
            },
            status_code=201,
        )

    return endpoint


# -- serving -----------------------------------------------------------------------


class _Server(uvicorn.Server):
    """The service owns SIGTERM/SIGINT; uvicorn must not replace its handlers."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


def _bind(listen: list[tuple[str, int]]) -> list[socket.socket]:
    sockets = []
    for host, port in listen:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        try:
            sockets.append(socket.create_server((host, port), family=family))
        except OSError as exc:
            log.error("MCP server cannot listen on %s:%d: %s", host, port, exc)
    return sockets


class _StartupFailed(RuntimeError):
    """uvicorn called sys.exit() (failed lifespan startup or bind)."""


async def _run(server: uvicorn.Server, sockets: list[socket.socket]) -> None:
    # SystemExit must not leave this task: asyncio re-raises it out of the event
    # loop, which would stop the whole service, not just the MCP server.
    try:
        await server.serve(sockets=sockets)
    except SystemExit as exc:
        raise _StartupFailed(f"uvicorn exited with status {exc.code}") from exc


async def serve(
    service: StatusSource, store: Store, secrets: Secrets, settings: Settings
) -> None:
    """Serve MCP on every ``settings.listen`` address until cancelled."""
    if not secrets.client_tokens and not secrets.app_tokens:
        log.warning("no CLIENT_TOKEN_* or APP_TOKEN_* configured, MCP server not started")
        return
    app = build_app(service, store, secrets, settings)
    sockets = _bind(settings.listen)
    if not sockets:
        log.error("MCP server has no address to listen on, not started")
        return
    config = uvicorn.Config(
        app,
        log_config=None,  # keep the service's logging (and its redaction)
        access_log=False,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
    )
    server = _Server(config)
    log.info(
        "MCP server listening on %s for clients %s",
        ", ".join(str(s.getsockname()[:2]) for s in sockets),
        ", ".join(sorted(secrets.client_tokens) + [f"{name} (app)" for name in sorted(secrets.app_tokens)]),
    )
    task = asyncio.ensure_future(_run(server, sockets))
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        server.should_exit = True
        with contextlib.suppress(Exception):
            await task
        raise
    except _StartupFailed:
        log.error("MCP server failed to start, the service keeps running without it")
    except Exception:
        log.exception("MCP server crashed, the service keeps running without it")
        raise
    finally:
        for sock in sockets:
            sock.close()
