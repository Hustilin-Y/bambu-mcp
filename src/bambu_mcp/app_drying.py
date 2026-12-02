"""The tab's AMS drying under ``/v1/`` and the snapshot's ``ams`` list (design 2026-11-28, 17.5).

The tab counts AMS units from 1, the printer from 0. A start is the owner's press, sent once by the
service; the snapshot then says whether the printer took it.
"""

from __future__ import annotations

import json
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from bambu_mcp.config import Settings
from bambu_mcp.drying import TEXTS, DryRefused, reason_text
from bambu_mcp.materials import dry_preset


def ams_entries(service: Any, settings: Settings) -> list[dict[str, Any]]:
    """Each AMS unit's dryer for the tab, [] for a printer that can't dry."""
    rng = settings.profile.ams_drying
    if rng is None:
        return []
    watch_of = getattr(service, "drying_watch", None)
    watch = watch_of() if callable(watch_of) else {}
    spools_of = getattr(service, "unit_spools", None)
    out = []
    for dryer in getattr(service.state, "dryers", ()):
        if not 0 <= dryer.ams < settings.profile.ams_units:  # an AMS HT (128 and up): the start can't reach it
            continue
        defaults_of = getattr(service, "dry_defaults", None)
        if callable(defaults_of):
            preset, temp, hours = defaults_of(dryer.ams)
        else:
            preset = dry_preset(spools_of(dryer.ams) if callable(spools_of) else [])
            temp, hours = min(max(preset.temp, rng.temp_min), rng.temp_max), preset.hours
        mine = watch.get(dryer.ams) or {}
        out.append({
            "unit": dryer.ams + 1, "status": dryer.status, "minutes_left": dryer.minutes_left, "temp": dryer.temp,
            "hours": dryer.hours, "filament": dryer.filament, "reasons": list(dryer.reasons),
            "why": reason_text(dryer.reasons) if dryer.reasons else None,
            "starting": mine.get("state") == "starting",
            "ignored": mine.get("why") if mine.get("state") == "ignored" else None,
            "preset": {"type": preset.type, "temp": temp, "hours": hours},
        })
    return out


def _refused(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status)


def _whole(value: object) -> bool:
    return value is None or (type(value) is int and value > 0)


def drying_routes(service: Any, settings: Settings) -> list[Route]:
    def unit(request: Request) -> int | None:
        number = request.path_params["unit"]
        return number - 1 if 1 <= number <= max(settings.profile.ams_units, 1) else None

    def refusal(exc: DryRefused) -> JSONResponse:
        return _refused(422 if exc.code in ("range", "no_unit", "unsupported") else 409, exc.text)

    async def start(request: Request) -> Response:
        ams = unit(request)
        if ams is None:
            return _refused(422, TEXTS["no_unit"])
        try:
            raw = await request.body()
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = None
        if not isinstance(body, dict) or not _whole(body.get("temp")) or not _whole(body.get("hours")):
            return _refused(422, "не понял температуру или время")
        try:
            service.start_drying(ams, temp=body.get("temp"), hours=body.get("hours"))
        except DryRefused as exc:
            return refusal(exc)
        return JSONResponse({"pending": True}, status_code=202)

    async def stop(request: Request) -> Response:
        ams = unit(request)
        if ams is None:
            return _refused(422, TEXTS["no_unit"])
        try:
            service.stop_drying(ams)
        except DryRefused as exc:
            return refusal(exc)
        return JSONResponse({"stopped": True})

    return [
        Route("/v1/ams/{unit:int}/dry", start, methods=["POST"]),
        Route("/v1/ams/{unit:int}/dry-stop", stop, methods=["POST"]),
    ]
