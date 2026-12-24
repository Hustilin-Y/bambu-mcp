"""The Mini App tab's API under ``/v1/``: one snapshot of everything the tab shows, the
capabilities screen, and the few actions an app token may take.

None of it can start, resume or stop a print: those stay presses on the service's own buttons
(design 2026-11-28, section 6.3). Nothing here carries the serial, the printer's address, the
access code, a token or a server path.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from bambu_mcp.app_drying import ams_entries, drying_routes
from bambu_mcp.config import Settings
from bambu_mcp.foreign import FOREIGN_DIR, note_text, toolpath_file
from bambu_mcp.messages import BUTTONS, control_buttons, start_buttons, stop_buttons
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY
from bambu_mcp.camera import CameraBusy
from bambu_mcp.jobs import TOOLPATH_FAILED, TOOLPATH_FILE, job_dir
from bambu_mcp.models import Catalog
from bambu_mcp.printgate import ControlRefused
from bambu_mcp.proposal import slot_number
from bambu_mcp.evaluation import GOALS
from bambu_mcp.jobs import JobBusy, JobError
from bambu_mcp.proposal import SlotUnusable
from bambu_mcp.plate_refs import PlateRefRefused
from bambu_mcp.service import sliced_on_server
from bambu_mcp.spool_card import BadgeReader
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Confirmation, Job, PrintRow, Spool

SNAPSHOT_MAX = 48 * 1024
JOBS_SHOWN = 20
HISTORY_SHOWN = 12
HISTORY_CUT = 5
NOTES_SHOWN = 5
PLATES_MAX = 50
MODELS_SHOWN = 300  # catalog entries the tab reads at once, newest first (print tab v2 step 5)
MODELS_BYTES = 192 * 1024  # and their JSON at most: under the chat's 256 KB data answer


def build_snapshot(service: Any, store: Store, settings: Settings, now: float) -> dict[str, Any]:
    """Everything the tab draws, at most ``SNAPSHOT_MAX`` bytes as JSON (``truncated`` says so)."""
    from bambu_mcp.mcp_server import _status  # one status shape for MCP and the tab

    state = service.state
    code, symbol = store.currency()
    snapshot: dict[str, Any] = {
        "status": _status_extras(_status(state, service.link_status), state, service, store, settings),
        "printer": _printer(settings),
        "slots": _slots(state, store, settings, service),
        "ams": ams_entries(service, settings),
        "jobs": [_job(j, settings, service) for j in store.jobs(JOBS_SHOWN)],
        "tasks": _tasks(service),
        "goals": [{"key": g.key, "label": g.label} for g in GOALS.values()],
        "history": [_history(r) for r in store.history(None, HISTORY_SHOWN)],
        "pending": _pending(state, store, settings, now, service.print_key(state)),
        "preparing": preparing() if callable(preparing := getattr(service, "app_preparing", None)) else None,
        "notes": [n for n in getattr(service, "app_notes", ()) if n["until"] > now][-NOTES_SHOWN:],
        "currency": {"code": code, "symbol": symbol},
        "truncated": False,
    }
    return _cut(snapshot)


async def build_capabilities(mcp: Any, settings: Settings) -> dict[str, Any]:
    """What the system can do, read from the code: the registered MCP tools with their class,
    the Telegram buttons, the printer profile."""
    tools = []
    for tool in await mcp.list_tools():
        summary = (tool.description or "").strip().splitlines()
        tools.append({"name": tool.name, "summary": summary[0] if summary else "", "class": _tool_class(tool)})
    tools.sort(key=lambda t: (t["class"], t["name"]))
    return {"tools": tools, "buttons": [dict(b) for b in BUTTONS], "printer": _printer(settings)}


def _tool_class(tool: Any) -> str:
    hints = tool.annotations
    if hints is not None and hints.read_only_hint:
        return "read"
    if hints is not None and hints.destructive_hint:
        return "destructive"
    return "change"


def _printer(settings: Settings) -> dict[str, Any]:
    p = settings.profile
    return {
        "model": p.model_name,
        "profile": p.name,
        "bed_mm": list(p.bed_mm),
        "ams_units": p.ams_units,
        "ams_slots": p.ams_slots,
        "external_spool": p.external_spool,
        "camera": str(getattr(p.camera, "value", p.camera)),
        "storage": str(getattr(p.storage, "value", p.storage)),
        "stoppable_states": sorted(p.stoppable_states),
        "idle_states": sorted(p.idle_states),
        "ams_drying": None if p.ams_drying is None else {
            "temp_min": p.ams_drying.temp_min, "temp_max": p.ams_drying.temp_max, "hours_max": p.ams_drying.hours_max},
        "unverified": sorted(p.unverified),
    }


def _slots(state: Any, store: Store, settings: Settings, service: Any) -> list[dict[str, Any]]:
    """The trays the printer reported, numbered as the owner counts them. Without an AMS, the
    external spool, reported or not."""
    profile = settings.profile
    questions = store.slot_questions()
    badges = BadgeReader(store, settings, service)
    slots = []
    for tray in state.trays:
        external = (tray.ams, tray.slot) == (EXTERNAL_AMS, EXTERNAL_TRAY)
        if not external and not profile.has_ams:
            continue
        slots.append(_slot("external" if external else slot_number(tray.ams, tray.slot), tray,
                           store.slot_spool(tray.ams, tray.slot), (tray.ams, tray.slot) in questions, badges))
    if not profile.has_ams and not slots:
        slots.append(_slot("external", None, store.slot_spool(EXTERNAL_AMS, EXTERNAL_TRAY), False, badges))
    return slots


def _differs(tray: Any, spool: Spool | None) -> bool:
    """Filament is in the slot and the printer's idea of it is not the mapped spool's (design 16.4)."""
    if tray is None or spool is None:
        return False
    external = (tray.ams, tray.slot) == (EXTERNAL_AMS, EXTERNAL_TRAY)
    if not external and getattr(tray, "present", None) is not True:  # the holder has no sensor
        return False
    color = (spool.color_hex or "")[1:].upper()
    return tray.tray_type != (spool.material or "").strip().upper() or (tray.color_rgba or "")[:6].upper() != color


def _slot(number: int | str, tray: Any, spool: Spool | None, ask: bool,
          badges: Callable[[Spool], list[str]]) -> dict[str, Any]:
    return {
        "slot": number,
        "tray_type": tray.tray_type if tray else None,
        "color_rgba": tray.color_rgba if tray else None,
        "remain_pct": tray.remain_pct if tray else None,
        "present": getattr(tray, "present", None) if tray else None,
        "ask": ask,
        "differs": _differs(tray, spool),
        "spool": None
        if spool is None
        else {
            "id": spool.id,
            "material": spool.material,
            "color_name": spool.color_name,
            "color_hex": spool.color_hex,
            "remaining_g": round(spool.remaining_g),
            "net_g": round(spool.net_g),
            "badges": badges(spool),
        },
    }


def _status_extras(status: dict[str, Any], state: Any, service: Any, store: Store,
                   settings: Settings | None = None) -> dict[str, Any]:
    """What the tab's hero needs beyond the MCP status: the slot feeding now, the plate, HMS texts, the
    read-only telemetry, the job the running print came from, and a print started elsewhere's toolpaths."""
    tray = getattr(state, "tray_now", None)
    status["slot_in_use"] = tray + 1 if isinstance(tray, int) and 0 <= tray <= 15 else "external" if tray == 254 else None
    status["plate"] = getattr(state, "plate", None)
    text = getattr(service, "hms_text", None)
    for entry in status.get("hms") or []:
        entry["text"] = text(entry["code"]) if callable(text) else None
    status["telemetry"] = _telemetry(state)
    status["stage"] = _stage(state)
    row = _running_print(state, store)
    status["job_id"] = row.job_id if row else None
    status["job_plate"] = row.plate if row else None
    if row is not None and row.job_id is None and settings is not None:
        status.update(_foreign_paths(toolpath_file(settings.data_dir / FOREIGN_DIR, row.id), row.id))
    return status


def _foreign_paths(path: Path, print_id: int) -> dict[str, Any]:
    """A print started elsewhere with toolpaths built: which print (the route's id, never a path), the file's
    version (mtime in ms), its size in KB and the plate it holds. Empty without them, so the keys are absent."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            size = os.fstat(f.fileno())
    except OSError:
        return {}
    if len(head) < 12 or head[:4] != b"CWTP":
        return {}
    return {"toolpath_print": print_id, "toolpath": round(size.st_mtime * 1000),
            "toolpath_kb": math.ceil(size.st_size / 1024), "toolpath_plate": int.from_bytes(head[10:12], "little")}


# stg_cur, the printer's step within a print, in the owner's words (the tab's stage waits while it prepares). The
# codes are the community list of Bambu printers' stages (ha-bambulab, pybambu/const.py CURRENT_STAGE_IDS, no
# official source); the P2S reported 11 at the start (tests/fixtures/p2s/running_layer0.json). 0 is printing,
# -1 and 255 idle. Any other code is «Подготовка».
STAGE_TEXTS: dict[int, str] = {
    0: "Печать", 1: "Калибровка стола", 2: "Нагрев стола", 3: "Компенсация вибраций", 4: "Смена пластика",
    5: "Пауза", 6: "Кончился пластик", 7: "Нагрев сопла", 8: "Калибровка экструзии", 9: "Сканирование стола",
    10: "Проверка первого слоя", 11: "Определение пластины", 12: "Калибровка лидара", 13: "Парковка головы",
    14: "Очистка сопла", 15: "Проверка температуры сопла", 16: "Пауза", 17: "Пауза: крышка",
    18: "Калибровка лидара", 19: "Калибровка потока", 20: "Пауза: температура сопла",
    21: "Пауза: температура стола", 22: "Выгрузка пластика", 23: "Пауза: пропуск шагов", 24: "Загрузка пластика",
    25: "Калибровка моторов", 26: "Пауза: AMS не отвечает", 27: "Пауза: вентилятор", 28: "Пауза: камера",
    29: "Охлаждение камеры", 30: "Пауза из G-code", 31: "Калибровка моторов", 32: "Пауза: пластик на сопле",
    33: "Пауза: резак", 34: "Пауза: первый слой", 35: "Пауза: засор сопла", 40: "Калибровка стола",
    47: "Калибровка стола", 48: "Калибровка стола", 49: "Нагрев камеры", 54: "Нагрев стола",
    58: "Прогрев", 64: "Подготовка сопла", 69: "Охлаждение сопла", 70: "Парковка головы",
    74: "Проверка стола", 76: "Прочистка сопла", 77: "Подготовка AMS", 82: "Стабилизация стола",
}
IDLE_STAGES = (-1, 255)


def _stage(state: Any) -> dict[str, Any] | None:
    """{code, text} of the printer's step, None until it says or while idle."""
    code = getattr(state, "stage", None)
    if not isinstance(code, int) or isinstance(code, bool) or code in IDLE_STAGES:
        return None
    return {"code": code, "text": STAGE_TEXTS.get(code, "Подготовка")}


def _telemetry(state: Any) -> dict[str, Any]:
    """Nozzle, bed and chamber in whole °C, fans in percent, the speed level: None where the printer has not said."""
    def degrees(name: str) -> int | None:
        value = getattr(state, name, None)
        return round(value) if isinstance(value, int | float) else None

    def plain(name: str) -> int | None:
        value = getattr(state, name, None)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    return {
        "nozzle": degrees("nozzle_temp"), "nozzle_target": degrees("nozzle_target"),
        "bed": degrees("bed_temp"), "bed_target": degrees("bed_target"), "chamber": degrees("chamber_temp"),
        "fan_part": plain("fan_part"), "fan_aux": plain("fan_aux"), "fan_chamber": plain("fan_chamber"),
        "speed_level": plain("speed_level"), "speed_percent": plain("speed_percent"),
    }


def _running_print(state: Any, store: Store) -> PrintRow | None:
    """The open journal row of the print the state names, None without one. A print started elsewhere
    has a row whose job_id is None."""
    want = _identity_key((getattr(state, "subtask_name", None), getattr(state, "task_id", None),
                          getattr(state, "gcode_start_time", None)))
    if want == ("", "", ""):
        return None
    return next((r for r in store.open_prints() if _identity_key(r.identity) == want), None)


def _identity_key(identity: tuple) -> tuple[str, ...]:
    return tuple(str(part or "") for part in identity)


def _tasks(service: Any) -> dict[str, Any]:
    tasks = getattr(service, "model_tasks", None)
    return tasks() if callable(tasks) else {}


def _variants_shown(job: Job) -> list[dict[str, Any]] | None:
    data = _loads(job.variants_json)
    if data.get("state") != "done" or not isinstance(data.get("variants"), list):
        return None
    shown = []
    for v in data["variants"]:
        if not isinstance(v, dict) or type(v.get("n")) is not int:
            continue
        ok = v.get("status") == "ok"
        shown.append({"n": v["n"], "minutes": _num(v.get("minutes"), 1) if ok else None,
                      "grams": _num(v.get("grams"), 1) if ok else None, "cost": _num(v.get("cost"), 2) if ok else None,
                      "ok": ok, "chosen": v["n"] == data.get("chosen")})
    return shown


def _num(value: object, digits: int) -> float | None:
    return round(float(value), digits) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _toolpath_kb(folder: Path) -> int | None:
    """The kept toolpaths' size in KB rounded up, None without them: the tab's stage loads small ones itself."""
    try:
        return math.ceil((folder / TOOLPATH_FILE).stat().st_size / 1024)
    except OSError:
        return None


def _toolpath_version(folder: Path) -> int | None:
    """The kept toolpaths' mtime in ms, None without them: the tab drops paths it loaded under another number."""
    try:
        return round((folder / TOOLPATH_FILE).stat().st_mtime * 1000)
    except OSError:
        return None


def _job(job: Job, settings: Settings, service: Any = None) -> dict[str, Any]:
    result = _loads(job.result_json)
    plates = []
    for plate in result.get("plates") or ():
        if isinstance(plate, dict):
            grams = plate.get("grams")
            plates.append(
                {
                    "index": plate.get("index"),
                    "minutes": plate.get("minutes"),
                    "grams": round(sum(grams.values()), 1) if isinstance(grams, dict) else None,
                }
            )
    costs = {c.get("index"): c.get("total_uah") for c in result.get("costs") or () if isinstance(c, dict)}
    folder = job_dir(settings, job.id)
    toolpath = _toolpath_version(folder) if job.sliced_file else None
    model_path = folder / "preview.bin"
    for plate in plates:
        total = costs.get(plate["index"])
        plate["cost"] = round(total, 2) if isinstance(total, int | float) else None
        index = plate["index"]
        plate["picture"] = isinstance(index, int) and (folder / f"plate-{index}.png").is_file()
    return {"id": job.id, "name": job.name, "kind": job.kind, "status": job.status, "plates": plates,
            "model_id": f"j-{job.id}" if model_path.is_file() else None,
            "on_server": sliced_on_server(settings, job), "slot": job.slot,
            "toolpath": toolpath,
            "toolpath_kb": _toolpath_kb(folder) if toolpath is not None else None,
            "toolpath_failed": bool(job.sliced_file) and toolpath is None and (folder / TOOLPATH_FAILED).is_file(),
            "goal": _loads(job.goal_json).get("primary"),
            "progress": progress(job.id) if callable(progress := getattr(service, "eval_progress", None)) else None,
            "variants": _variants_shown(job), **_filaments_shown(job)}


def _filaments_shown(job: Job) -> dict[str, Any]:
    """``{"filaments": [...]}`` for a multi-colour job (read-only: index, material, colour and the
    owner's slot, None when it is picked by material), ``{}`` for a single-colour one."""
    manifest = _loads(job.manifest_json)
    raw = manifest.get("filaments")
    if not isinstance(raw, list) or len(raw) < 2:
        return {}
    chosen = _loads(job.slots_json)
    shown = []
    for f in raw:
        if not isinstance(f, dict) or type(f.get("index")) is not int:
            return {}
        slot = chosen.get(str(f["index"]))
        shown.append({
            "index": f["index"], "material": f.get("material"), "color": f.get("color"),
            "slot": slot if type(slot) is int else None,
        })
    return {"filaments": shown}


def _history(row: PrintRow) -> dict[str, Any]:
    costs = [c for c in (row.cost_filament_uah, row.cost_power_uah, row.cost_amort) if c is not None]
    return {
        "name": row.identity[0],
        "ended_at": row.ended_at.timestamp() if row.ended_at else None,
        "outcome": row.outcome,
        "grams": row.grams,
        "grams_note": note_text(row.plan_note) if row.grams is None else None,
        "cost": round(sum(costs), 2) if costs else None,
        "currency": row.currency,
    }


def _pending(state: Any, store: Store, settings: Settings, now: float, key: str | None) -> list[dict[str, Any]]:
    """Messages with buttons the owner may press from the tab: start and stop confirmations
    that went out and are still valid, and the current print's control message."""
    pending = []
    for confirmation in store.pending_confirmations(now):
        sent = store.sent_message(f"confirm:{confirmation.id}")
        if sent is not None:
            entry = {
                "message_id": sent.message_id,
                "kind": confirmation.kind,
                "text": sent.text,
                "labels": _labels(confirmation),
                "expires_at": confirmation.expires_at,
            }
            if confirmation.kind == "start":
                entry["facts"] = _start_facts(confirmation, store, settings)
            pending.append(entry)
    # ``key``: the current print's control key (its task id, or a local key for a print without one).
    if key and state.gcode_state in settings.profile.stoppable_states:
        sent = store.sent_message(f"control:{key}")
        if sent is not None:
            buttons = control_buttons(key, state.gcode_state == "PAUSE")
            pending.append(
                {
                    "message_id": sent.message_id,
                    "kind": "control",
                    "text": sent.text,
                    "labels": [b.text for row in buttons for b in row],
                    "expires_at": None,
                }
            )
    return pending


def _start_facts(confirmation: Confirmation, store: Store, settings: Settings) -> dict[str, Any] | None:
    """The start checklist the service kept with the confirmation (design 15.6), and whether its
    file is still on the server. None for a confirmation sent without them."""
    facts = _loads(confirmation.payload_json).get("facts")
    if not isinstance(facts, dict):
        return None
    job = store.job(confirmation.job_id) if confirmation.job_id is not None else None
    return {**facts, "on_server": job is not None and sliced_on_server(settings, job)}


def _labels(confirmation: Confirmation) -> list[str]:
    rows = start_buttons(confirmation.id) if confirmation.kind == "start" else stop_buttons(confirmation.id)
    return [b.text for row in rows for b in row]


def _cut(snapshot: dict[str, Any]) -> dict[str, Any]:
    """History to its last few, then jobs from the oldest, until the snapshot fits."""
    def size() -> int:
        return len(json.dumps(snapshot, ensure_ascii=False).encode())

    if size() <= SNAPSHOT_MAX:
        return snapshot
    snapshot["truncated"] = True
    snapshot["history"] = snapshot["history"][:HISTORY_CUT]
    for job in reversed(snapshot["jobs"]):  # an evaluation's table goes before whole jobs
        if size() <= SNAPSHOT_MAX:
            break
        if job.get("variants"):
            job["variants"] = None
            snapshot["truncated"] = True
    while size() > SNAPSHOT_MAX and snapshot["jobs"]:
        snapshot["jobs"].pop()
    while size() > SNAPSHOT_MAX and snapshot["history"]:
        snapshot["history"].pop()
    return snapshot


def models_page(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """The catalog as the tab reads it: the newest ``MODELS_SHOWN`` entries, cut further from the oldest
    until their JSON fits ``MODELS_BYTES``. ``total`` counts them all, so the tab can say what it left out."""
    shown = list(entries[:MODELS_SHOWN])
    size = len(json.dumps(shown, ensure_ascii=False).encode())
    while shown and size > MODELS_BYTES:
        size -= len(json.dumps(shown.pop(), ensure_ascii=False).encode()) + 2  # the entry and its ", "
    return {"models": shown, "total": len(entries)}


def _loads(text: str | None) -> dict[str, Any]:
    try:
        value = json.loads(text) if text else None
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


# -- endpoints -------------------------------------------------------------------------


PLATE_TYPE_MAX = 64


def app_routes(service: Any, store: Store, settings: Settings, mcp: Any, camera: Any = None) -> list[Route]:
    """The ``/v1/`` routes. The bearer middleware lets only app tokens reach them. ``camera`` is the
    MCP server's one-frame source (busy: ``CameraBusy``, failed: None)."""

    async def snapshot(_request: Request) -> Response:
        return JSONResponse(build_snapshot(service, store, settings, time.time()))

    async def capabilities(_request: Request) -> Response:
        return JSONResponse(await build_capabilities(mcp, settings))

    async def pause(_request: Request) -> Response:
        try:
            await service.pause_print()
        except ControlRefused as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        return JSONResponse({"sent": "pause"})

    async def request_stop(_request: Request) -> Response:
        try:
            await service.request_stop()  # its confirmation id stays in the service
        except ControlRefused as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)
        return JSONResponse({"asked": True}, status_code=202)

    async def prepare(request: Request) -> Response:
        try:
            body = await request.json()
        except ValueError:
            body = None
        job_id = body.get("job_id") if isinstance(body, dict) else None
        plate = body.get("plate") if isinstance(body, dict) else None
        if not (_positive_int(job_id) and _positive_int(plate)):
            return JSONResponse({"error": "job_id and plate must be positive integers"}, status_code=422)
        if not service.start_prepare(job_id, plate):
            return JSONResponse({"error": "уже готовлю печать"}, status_code=409)
        return JSONResponse({"pending": True}, status_code=202)

    async def build(request: Request) -> Response:
        model = request.path_params["model"]
        if not _MODEL_ID.fullmatch(model):
            return _refused(404, "нет такой модели")
        try:
            service.start_build(model)
        except KeyError:
            return _refused(404, "нет такой модели, обнови список")
        except JobBusy:
            return _refused(409, "на ПК уже идёт сборка")
        except ValueError as exc:
            return _refused(422, str(exc))
        return JSONResponse({"pending": True}, status_code=202)

    async def model_job(request: Request) -> Response:
        model = request.path_params["model"]
        if not _MODEL_ID.fullmatch(model):
            return _refused(404, "нет такой модели")
        try:
            job_id = await service.start_model_job(model)
        except KeyError:
            return _refused(404, "нет такой модели, обнови список")
        except JobError as exc:
            return _refused(422, f"задание не создано: {exc}")
        except ValueError as exc:
            return _refused(422, str(exc))
        if job_id is None:
            return JSONResponse({"pending": True}, status_code=202)
        return JSONResponse({"job_id": job_id})

    async def slice_job(request: Request) -> Response:
        job_id = request.path_params["job_id"]
        body = await _choice_body(request)
        if body is None:
            return _refused(422, "не понял слот или цель")
        try:
            service.start_slice(job_id, slot=body.get("slot"), goal=body.get("goal"))
        except Exception as exc:  # noqa: BLE001 - mapped to an answer
            return _job_refusal(exc)
        return JSONResponse({"pending": True}, status_code=202)

    async def evaluate_job(request: Request) -> Response:
        job_id = request.path_params["job_id"]
        body = await _choice_body(request)
        if body is None:
            return _refused(422, "не понял слот или цель")
        try:
            service.start_evaluate(job_id, body.get("goal"), slot=body.get("slot"))
        except Exception as exc:  # noqa: BLE001 - mapped to an answer
            return _job_refusal(exc)
        return JSONResponse({"pending": True}, status_code=202)

    async def choose(request: Request) -> Response:
        job_id = request.path_params["job_id"]
        try:
            body = await request.json()
        except ValueError:
            body = None
        n = body.get("n") if isinstance(body, dict) else None
        if not _positive_int(n):
            return _refused(422, "не понял, какой вариант")
        try:
            await service.choose_variant(job_id, n)
            service.start_slice(job_id)
        except Exception as exc:  # noqa: BLE001 - mapped to an answer
            return _job_refusal(exc)
        return JSONResponse({"pending": True}, status_code=202)

    async def plate_reference(request: Request) -> Response:
        """Record a fresh frame of the empty bed as the plate type's reference (the tab's «Стол пуст, запомнить»)."""
        try:
            body = await request.json()
        except ValueError:
            body = None
        plate_type = body.get("plate_type") if isinstance(body, dict) else 0
        if plate_type is not None and not (isinstance(plate_type, str) and 1 <= len(plate_type) <= PLATE_TYPE_MAX):
            return JSONResponse({"error": "plate_type must be a plate type name or null"}, status_code=422)
        try:
            answer = await service.remember_empty_plate(plate_type)
        except PlateRefRefused as exc:
            return JSONResponse({"error": " ".join(f"{line[:1].upper()}{line[1:]}." for line in exc.lines)},
                                status_code=409)
        return JSONResponse(answer)

    async def plate_frame(request: Request) -> Response:
        """The frame a pending start question's plate verdict was made on, by the question's message id."""
        message_id = request.path_params["message_id"]
        frame = service.start_frame(message_id) if message_id.isdigit() else None
        if not frame:
            return JSONResponse({"error": "снимка проверки стола нет"}, status_code=404)
        return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def snapshot_to_telegram(_request: Request) -> Response:
        if not service.send_snapshot():
            return JSONResponse({"error": "снимок уже в очереди"}, status_code=409)
        return JSONResponse({"queued": True}, status_code=202)

    def catalog():
        found = getattr(service, "catalog", None)
        return found if found is not None else Catalog(settings, store)

    async def models_list(_request: Request) -> Response:
        return JSONResponse(models_page(catalog().entries()))

    async def model_file(request: Request) -> Response:
        kind = request.path_params["kind"]
        path = catalog().file(request.path_params["model"], kind)
        if path is None:
            return JSONResponse({"error": "нет такой модели или её файла"}, status_code=404)
        media = "image/png" if kind == "png" else "application/octet-stream"
        return Response(path.read_bytes(), media_type=media, headers={"Cache-Control": "no-store"})

    async def camera_jpeg(_request: Request) -> Response:
        try:
            frame = await camera() if camera is not None else None
        except CameraBusy:
            return JSONResponse({"error": "камера занята"}, status_code=409)
        if not frame:
            return JSONResponse({"error": "камера не ответила"}, status_code=503)
        return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def plate_png(request: Request) -> Response:
        job_id, plate = request.path_params["job_id"], request.path_params["plate"]
        path = job_dir(settings, job_id) / f"plate-{plate}.png" if job_id > 0 and 0 < plate <= PLATES_MAX else None
        if path is None or not path.is_file():
            return JSONResponse({"error": "нет картинки стола, нарежь заново"}, status_code=404)
        return Response(path.read_bytes(), media_type="image/png", headers={"Cache-Control": "no-store"})

    async def toolpath(request: Request) -> Response:
        job_id = request.path_params["job_id"]
        job = store.job(job_id) if job_id > 0 else None
        path = job_dir(settings, job_id) / TOOLPATH_FILE if job is not None and job.sliced_file else None  # as the snapshot
        if path is None or not path.is_file():
            return JSONResponse({"error": "траекторий нет, нарежь заново"}, status_code=404)
        return Response(path.read_bytes(), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    async def foreign_toolpath(request: Request) -> Response:
        """A print started elsewhere's toolpaths, by its journal id: only that print's file, only while it is one
        started elsewhere. Read here, never built here: the service built it when the print started."""
        print_id = request.path_params["print_id"]
        row = store.print_by_id(print_id) if print_id > 0 else None
        path = toolpath_file(settings.data_dir / FOREIGN_DIR, print_id) if row is not None and row.job_id is None else None
        if path is None or not path.is_file():
            return JSONResponse({"error": "траекторий этой печати нет"}, status_code=404)
        return Response(path.read_bytes(), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    from bambu_mcp.app_catalogue import catalogue_routes
    from bambu_mcp.app_prices import price_routes
    from bambu_mcp.app_spools import spool_routes

    return [
        *spool_routes(service, store, settings),
        *catalogue_routes(store),
        *price_routes(service, store),
        *drying_routes(service, settings),
        Route("/v1/models", models_list, methods=["GET"]),
        Route("/v1/models/{model}/{kind}", model_file, methods=["GET"]),
        Route("/v1/camera.jpg", camera_jpeg, methods=["GET"]),
        Route("/v1/plate-frame/{message_id}.jpg", plate_frame, methods=["GET"]),
        Route("/v1/plate-reference", plate_reference, methods=["POST"]),
        Route("/v1/jobs/{job_id:int}/plates/{plate:int}.png", plate_png, methods=["GET"]),
        Route("/v1/jobs/{job_id:int}/toolpath.bin", toolpath, methods=["GET"]),
        Route("/v1/prints/{print_id:int}/toolpath.bin", foreign_toolpath, methods=["GET"]),
        Route("/v1/snapshot", snapshot, methods=["GET"]),
        Route("/v1/capabilities", capabilities, methods=["GET"]),
        Route("/v1/pause", pause, methods=["POST"]),
        Route("/v1/request-stop", request_stop, methods=["POST"]),
        Route("/v1/prepare", prepare, methods=["POST"]),
        Route("/v1/snapshot-to-telegram", snapshot_to_telegram, methods=["POST"]),
        Route("/v1/models/{model}/build", build, methods=["POST"]),
        Route("/v1/models/{model}/job", model_job, methods=["POST"]),
        Route("/v1/jobs/{job_id:int}/slice", slice_job, methods=["POST"]),
        Route("/v1/jobs/{job_id:int}/evaluate", evaluate_job, methods=["POST"]),
        Route("/v1/jobs/{job_id:int}/variant", choose, methods=["POST"]),
    ]


_MODEL_ID = re.compile(r"[sp]-[0-9a-f]{16}")
GOAL_MAX = 40


def _refused(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status)


async def _choice_body(request: Request) -> dict[str, Any] | None:
    """``{slot?, goal?}``: slot an int >= 0 (0 is the external spool), goal a short string. None when odd."""
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else {}
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    slot, goal = body.get("slot"), body.get("goal")
    if slot is not None and (type(slot) is not int or slot < 0):
        return None
    if goal is not None and (not isinstance(goal, str) or not 0 < len(goal) <= GOAL_MAX):
        return None
    return {"slot": slot, "goal": goal}


def _job_refusal(exc: Exception) -> JSONResponse:
    """A slice, evaluation or variant refused by the service, in Russian for the tab."""
    if isinstance(exc, KeyError):
        return _refused(404, "нет такого задания")
    if isinstance(exc, JobBusy):
        return _refused(409, "задание уже нарезается или подбирает варианты")
    if isinstance(exc, SlotUnusable):
        return _refused(422, f"из слота {exc.number} печатать нельзя: он пуст или без активной катушки")
    if isinstance(exc, ValueError):
        text = str(exc)
        if text.startswith("slot must be"):
            return _refused(422, "такого слота у принтера нет")
        if "is a kit" in text:
            return _refused(422, "варианты подбираются только для детали, не для набора")
        if "goal" in text:
            return _refused(422, "такой цели нет")
        if "variant" in text:
            return _refused(422, "этот вариант выбрать нельзя")
        return _refused(422, f"не получилось: {text}")
    raise exc


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
