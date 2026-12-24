"""The one way a spool's material and colour reach the printer (design 2026-11-28, 16.4).

MCP ``load_spool`` and the tab's slot put both call ``load_tray``: the spool's tray fields, the
ready check, ``set_tray`` sent once and never retried, the mapping, a full report request.
Refusals carry an English reason (MCP) and a code the tab turns into Russian (``RU``).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from bambu_mcp.printer.link import TRAY_TYPES, LinkStatus, PrinterNotConnected
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY, ordered_states
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Spool
from bambu_profiles import PrinterProfile

log = logging.getLogger(__name__)

SPOOL_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}", re.ASCII)  # a spool's color_hex, exactly

RU = {
    "busy": "Принтер занят: «Отправить на принтер» появится, когда он освободится.",
    "offline": "Принтер не на связи.",
    "stale": "Жду первый отчёт принтера, попробуй через пару секунд.",
    "no_unit": "Принтер не видит этот AMS.",
    "no_external": "Принтер не прислал внешнюю катушку.",
    "bad_slot": "Такого слота у принтера нет.",
    "spool": "У катушки нет данных для принтера, выбери материал заново.",
    "refused": "Принтер не принял настройку.",
}


class SpoolRefused(Exception):
    """Nothing was sent. ``reason`` is English, ``code`` a key of ``RU``."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


def tray_color(color_hex: str) -> str | None:
    """A spool's ``#RRGGBB`` as the AMS wants it: ``RRGGBBFF`` upper-case (always opaque)."""
    return f"{color_hex[1:].upper()}FF" if SPOOL_HEX_RE.fullmatch(color_hex or "") else None


def tray_fields(spool: Spool) -> dict[str, Any]:
    """``set_tray`` keyword arguments from a spool."""
    if not spool.active:
        raise SpoolRefused("spool", f"spool {spool.id} is inactive (retired): reactivate it with update_spool first")
    missing = [
        name
        for name, value in (
            ("material", spool.material),
            ("color_hex", spool.color_hex),
            ("tray_info_idx", spool.tray_info_idx),
            ("nozzle_temp_min", spool.nozzle_temp_min),
            ("nozzle_temp_max", spool.nozzle_temp_max),
        )
        if value is None or (isinstance(value, str) and not value.strip())
    ]
    if missing:
        raise SpoolRefused(
            "spool",
            f"spool {spool.id} lacks {', '.join(missing)}: set them with update_spool "
            "(tray_info_idx and the nozzle range are printed by `slice-agent flatten`)",
        )
    tray_type = spool.material.strip().upper()
    if tray_type not in TRAY_TYPES:
        raise SpoolRefused(
            "spool", f"spool {spool.id} material {spool.material!r} is not an AMS type: {', '.join(TRAY_TYPES)}"
        )
    color = tray_color(spool.color_hex)
    if color is None:  # a row written before the spool tools checked colours
        raise SpoolRefused(
            "spool", f"spool {spool.id} color_hex {spool.color_hex!r} is not #RRGGBB: fix it with update_spool"
        )
    return {
        "tray_info_idx": spool.tray_info_idx,
        "tray_type": tray_type,
        "color_rgba": color,
        "nozzle_temp_min": spool.nozzle_temp_min,
        "nozzle_temp_max": spool.nozzle_temp_max,
    }


def check_slot(ams: int, slot: int, profile: PrinterProfile) -> None:
    """The printer has such a slot."""
    external = (ams, slot) == (EXTERNAL_AMS, EXTERNAL_TRAY)
    if external and not profile.external_spool:
        raise SpoolRefused("bad_slot", f"the {profile.model_name} profile has no external spool")
    if not external and not (0 <= ams < profile.ams_units and 0 <= slot < profile.ams_slots):
        if not profile.has_ams:
            raise SpoolRefused("bad_slot", f"the {profile.model_name} has no AMS: use ams 255, slot 254 (the external spool)")
        raise SpoolRefused(
            "bad_slot",
            f"ams must be 0..{profile.ams_units - 1} and slot 0..{profile.ams_slots - 1}, "
            "or ams 255, slot 254 for the external spool",
        )


def check_ready(service: Any, ams: int, slot: int, profile: PrinterProfile) -> None:
    """The slot exists, the printer is connected, reported since, idle, and reports that unit."""
    check_slot(ams, slot, profile)
    external = (ams, slot) == (EXTERNAL_AMS, EXTERNAL_TRAY)
    link = service.link_status
    if link is not LinkStatus.CONNECTED:
        raise SpoolRefused("offline", f"the printer is not connected (link {link.value}), nothing was sent")
    if not service.state_fresh:
        raise SpoolRefused(
            "stale",
            "waiting for the printer's first report since it connected, try again in a few seconds; nothing was sent",
        )
    state = service.state
    loadable = profile.idle_states
    if state.gcode_state not in loadable:
        raise SpoolRefused(
            "busy",
            f"the printer is {state.gcode_state}: load_spool works only when it is "
            f"{', '.join(ordered_states(loadable))}, nothing was sent",
        )
    units = sorted({t.ams for t in state.trays if t.ams != EXTERNAL_AMS})
    if external:
        if not any(t.ams == EXTERNAL_AMS for t in state.trays):
            raise SpoolRefused("no_external", "the printer's last report has no external spool, nothing was sent")
    elif ams not in units:
        found = ", ".join(map(str, units)) or "none"
        raise SpoolRefused("no_unit", f"no AMS unit {ams} in the printer's last report (units: {found}), nothing was sent")


def load_tray(service: Any, store: Store, profile: PrinterProfile, spool: Spool, ams: int, slot: int,
              *, place: bool) -> dict[str, Any]:
    """Tell the printer what is in a slot and map the spool there. ``place``: also take the spool
    out of every other slot (the tab). Answers the slot's question. Synchronous: no await between
    the check and the send. Returns what was sent, without its sequence id."""
    fields = tray_fields(spool)
    check_ready(service, ams, slot, profile)
    try:
        sent = service.set_tray(ams=ams, slot=slot, **fields)["print"]
    except PrinterNotConnected as exc:
        raise SpoolRefused("offline", str(exc)) from None
    except ValueError as exc:
        raise SpoolRefused("refused", f"refused before sending: {exc}") from None
    if place:
        store.place_spool(ams, slot, spool.id)
    else:
        with store.transaction():
            store.map_slot(ams, slot, spool.id)
            store.answer_slot(ams, slot)
    try:
        service.request_full_report()
    except PrinterNotConnected:
        log.warning("a tray setting was sent, but the follow-up full report could not be requested")
    return {k: v for k, v in sent.items() if k != "sequence_id"}
