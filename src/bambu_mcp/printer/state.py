"""Immutable printer state built from Bambu MQTT report messages."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Any

KNOWN_STATES = frozenset(
    {"FAILED", "FINISH", "IDLE", "INIT", "OFFLINE", "PAUSE", "PREPARE", "RUNNING", "SLICING"}
)
# The order state names are listed in to people: the start states first, as before profiles.
STATE_ORDER = ("IDLE", "FINISH", "FAILED", "INIT", "OFFLINE", "PAUSE", "PREPARE", "RUNNING", "SLICING")


def ordered_states(states) -> list[str]:
    """``states`` in ``STATE_ORDER``, unknown names last and sorted."""
    return sorted(states, key=lambda s: (STATE_ORDER.index(s) if s in STATE_ORDER else len(STATE_ORDER), s))


_PLATE_KEYS = ("plate_idx", "plate_id", "gcode_file")
_IDENTITY_KEYS = ("subtask_name", "task_id", "gcode_start_time")
# The external spool holder (no AMS, or next to one): ams_id 255 and tray_id 254, as
# ha-bambulab and Bambu Studio name it. Older firmware reports it as ``vt_tray`` (one
# object), newer (P2S 01.03) as ``vir_slot`` (a list, one entry per extruder).
EXTERNAL_AMS = 255
EXTERNAL_TRAY = 254
_PLATE_GCODE = re.compile(r"plate_([1-9][0-9]{0,3})\.gcode", re.ASCII)


@dataclass(frozen=True)
class Tray:
    ams: int
    slot: int
    tray_type: str | None
    color_rgba: str | None
    remain_pct: int | None
    present: bool | None = None  # filament in the slot (tray_exist_bits), None when not reported


DRY_STATUS = ("off", "checking", "drying", "cooling", "stopping", "error", "runaway")  # info bits 4..7
DRY_MINUTES_MAX = 24 * 60 + 60  # above this dry_time is the printer's garbage (duration 0 while drying)


@dataclass(frozen=True)
class AmsDryer:
    """One AMS unit's dryer as reported (design 2026-11-28, 17.2). None: not reported or unset."""

    ams: int
    status: str  # one of DRY_STATUS, or "unknown"
    minutes_left: int | None
    temp: int | None  # dry_setting.dry_temperature, degrees C
    hours: int | None  # dry_setting.dry_duration
    filament: str | None  # dry_setting.dry_filament
    reasons: tuple[int, ...]  # dry_sf_reason: why the unit can't dry now


@dataclass(frozen=True)
class Hms:
    attr: int
    code: int


@dataclass(frozen=True)
class PrinterState:
    gcode_state: str
    percent: int | None
    remaining_min: int | None
    layer: int | None
    total_layers: int | None
    subtask_name: str | None
    task_id: str | None
    gcode_start_time: str | None
    print_error: int
    hms: tuple[Hms, ...]
    nozzle_diameter: float | None
    trays: tuple[Tray, ...]
    raw_unknown_state: str | None
    plate: int | None = None  # plate of the print's file: plate_idx, plate_id or gcode_file
    sdcard: bool | None = None  # USB storage present; None until a report says, or not a boolean
    bed_temp: float | None = None  # °C, bed_temper: when a finished print can come off the plate
    tray_now: int | None = None  # print.ams.tray_now: 0..15 the slot number - 1, 254 external, 255 none
    dryers: tuple[AmsDryer, ...] = ()  # per AMS unit, for the drying controls
    drying: tuple[int, ...] = ()  # AMS units drying now (dry_time > 0): the P2S will not start a print
    gcode_file: str | None = None  # the file the print runs, as the printer names it (a print started elsewhere)

    @classmethod
    def empty(cls) -> PrinterState:
        return cls("UNKNOWN", None, None, None, None, None, None, None, 0, (), None, (), None)


def identity(state: PrinterState) -> tuple[str | None, str | None, str | None]:
    return (state.subtask_name, state.task_id, state.gcode_start_time)


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _str(value: Any) -> str | None:
    return None if value is None else str(value)


def _tray(ams: int, slot: int, raw: dict, present: bool | None = None) -> Tray:
    remain = _int(raw.get("remain"))
    return Tray(
        ams=ams,
        slot=slot,
        tray_type=raw.get("tray_type") or None,
        color_rgba=raw.get("tray_color") or None,
        remain_pct=remain if remain is not None and remain >= 0 else None,
        present=present,
    )


def _exist_bits(ams_block: dict) -> int | None:
    """``tray_exist_bits``: a hex mask, bit ``ams * 4 + slot`` set while the slot holds filament."""
    raw = ams_block.get("tray_exist_bits")
    try:
        return int(raw, 16) if isinstance(raw, str) else None
    except ValueError:
        return None


def _parse_external(p: dict) -> Tray | None:
    """The external spool from ``vt_tray`` or a one-entry ``vir_slot``, None when neither is usable."""
    raw = p.get("vt_tray")
    if raw is None:
        slots = p.get("vir_slot")
        raw = slots[0] if isinstance(slots, list) and len(slots) == 1 else None
    if not isinstance(raw, dict):
        return None
    tray_type = raw.get("tray_type")
    if tray_type is not None and not isinstance(tray_type, str):
        return None
    color = raw.get("tray_color")
    if color is not None and not isinstance(color, str):
        return None
    # the external holder has no sensor: a set type is the only sign of a spool there
    return _tray(EXTERNAL_AMS, EXTERNAL_TRAY, raw, present=bool(tray_type))


def _parse_trays(ams_block: Any) -> tuple[Tray, ...] | None:
    units = ams_block.get("ams") if isinstance(ams_block, dict) else None
    if not isinstance(units, list):
        return None
    trays: list[Tray] = []
    bits = _exist_bits(ams_block)
    for unit in units:
        if not isinstance(unit, dict):
            continue
        ams_id = _int(unit.get("id"))
        for raw in unit.get("tray") or []:
            slot = _int(raw.get("id")) if isinstance(raw, dict) else None
            if ams_id is None or slot is None:
                continue
            present = None if bits is None or ams_id < 0 or slot < 0 else bool(bits >> (ams_id * 4 + slot) & 1)
            trays.append(_tray(ams_id, slot, raw, present))
    return tuple(trays)


def _parse_drying(ams_block: Any) -> tuple[int, ...] | None:
    """The AMS units with drying time left (``dry_time`` minutes > 0), None without a unit list."""
    units = ams_block.get("ams") if isinstance(ams_block, dict) else None
    if not isinstance(units, list):
        return None
    drying = []
    for unit in units:
        if not isinstance(unit, dict):
            continue
        ams_id, left = _int(unit.get("id")), _int(unit.get("dry_time"))
        if ams_id is not None and left is not None and left > 0:
            drying.append(ams_id)
    return tuple(drying)


def _parse_dryers(ams_block: Any) -> tuple[AmsDryer, ...] | None:
    """Each unit's dryer from ``info``, ``dry_time``, ``dry_setting`` and ``dry_sf_reason``."""
    units = ams_block.get("ams") if isinstance(ams_block, dict) else None
    if not isinstance(units, list):
        return None
    out = []
    for unit in units:
        ams_id = _int(unit.get("id")) if isinstance(unit, dict) else None
        if ams_id is None:
            continue
        try:
            code = int(unit.get("info"), 16) >> 4 & 0xF
            status = DRY_STATUS[code] if code < len(DRY_STATUS) else "unknown"
        except (TypeError, ValueError):
            status = "unknown"
        left = _int(unit.get("dry_time"))
        setting = unit.get("dry_setting") if isinstance(unit.get("dry_setting"), dict) else {}
        temp, hours = _int(setting.get("dry_temperature")), _int(setting.get("dry_duration"))
        filament = setting.get("dry_filament")
        reasons = unit.get("dry_sf_reason")
        out.append(AmsDryer(
            ams=ams_id,
            status=status,
            minutes_left=left if left is not None and 0 <= left <= DRY_MINUTES_MAX else None,
            temp=temp if temp is not None and temp > 0 else None,
            hours=hours if hours is not None and hours > 0 else None,
            filament=filament if isinstance(filament, str) and filament else None,
            reasons=tuple(r for r in (_int(x) for x in reasons) if r is not None) if isinstance(reasons, list) else (),
        ))
    return tuple(out)


def _parse_hms(raw: Any) -> tuple[Hms, ...] | None:
    if not isinstance(raw, list):
        return None
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        attr, code = _int(item.get("attr")), _int(item.get("code"))
        if attr is not None and code is not None:
            out.append(Hms(attr, code))
    return tuple(out)


def _parse_nozzle(p: dict) -> float | None:
    device = p.get("device")
    nozzle = device.get("nozzle") if isinstance(device, dict) else None
    info = nozzle.get("info") if isinstance(nozzle, dict) else None
    if isinstance(info, list):
        for entry in info:
            if isinstance(entry, dict) and _int(entry.get("id")) == 0:
                diameter = _float(entry.get("diameter"))
                if diameter is not None:
                    return diameter
    return _float(p.get("nozzle_diameter"))


def _parse_plate(p: dict) -> int | None:
    """``plate_idx``, else ``plate_id``, else the number in ``gcode_file`` (``plate_2.gcode``)."""
    for key in ("plate_idx", "plate_id"):
        plate = _int(p.get(key))
        if plate is not None and plate >= 1:
            return plate
    gcode = p.get("gcode_file")
    match = _PLATE_GCODE.search(gcode) if isinstance(gcode, str) else None
    return int(match.group(1)) if match else None


def apply(state: PrinterState, report: dict) -> PrinterState:
    """Merge a report into the state. Fields absent from the report are kept."""
    if not isinstance(report, dict):
        return state
    p = report.get("print")
    # Only status pushes describe the printer. A command's echo (project_file, gcode_line, ...)
    # repeats the request: project_file names the new job while the printer still reports the
    # last one's FINISH, which would hide the start (events._deferred_start).
    if not isinstance(p, dict) or p.get("command", "push_status") != "push_status":
        return state

    changes: dict[str, Any] = {}
    if "gcode_state" in p:
        raw = _str(p["gcode_state"])
        upper = (raw or "").upper()
        if upper in KNOWN_STATES:
            changes.update(gcode_state=upper, raw_unknown_state=None)
        else:
            changes.update(gcode_state="UNKNOWN", raw_unknown_state=raw)
    for key, field, conv in (
        ("mc_percent", "percent", _int),
        ("mc_remaining_time", "remaining_min", _int),
        ("layer_num", "layer", _int),
        ("total_layer_num", "total_layers", _int),
        ("subtask_name", "subtask_name", _str),
        ("task_id", "task_id", _str),
        ("gcode_start_time", "gcode_start_time", _str),
        ("gcode_file", "gcode_file", _str),
    ):
        if key in p:
            changes[field] = conv(p[key])
    if any(key in p for key in _PLATE_KEYS):
        changes["plate"] = _parse_plate(p)
    elif any(key in changes and changes[key] != getattr(state, key) for key in _IDENTITY_KEYS):
        changes["plate"] = None  # another job without its plate: never keep the last one's
    if "sdcard" in p:
        changes["sdcard"] = p["sdcard"] if isinstance(p["sdcard"], bool) else None
    if "print_error" in p:
        changes["print_error"] = _int(p["print_error"]) or 0
    hms = _parse_hms(p.get("hms"))
    if hms is not None:
        changes["hms"] = hms
    nozzle = _parse_nozzle(p)
    if nozzle is not None:
        changes["nozzle_diameter"] = nozzle
    bed_temp = _float(p.get("bed_temper"))
    if bed_temp is not None and math.isfinite(bed_temp):
        changes["bed_temp"] = bed_temp
    ams_trays = _parse_trays(p.get("ams"))
    drying = _parse_drying(p.get("ams"))
    dryers = _parse_dryers(p.get("ams"))
    if dryers is not None:
        changes["dryers"] = dryers
    if isinstance(p.get("ams"), dict) and "tray_now" in p["ams"]:
        changes["tray_now"] = _int(p["ams"]["tray_now"])
    if drying is not None:
        changes["drying"] = drying
    external = _parse_external(p)
    if ams_trays is not None or external is not None:
        # Each block replaces only its own trays: a report with one keeps the other's.
        keep_ams = tuple(t for t in state.trays if t.ams != EXTERNAL_AMS)
        keep_ext = tuple(t for t in state.trays if t.ams == EXTERNAL_AMS)
        changes["trays"] = (ams_trays if ams_trays is not None else keep_ams) + (
            (external,) if external is not None else keep_ext
        )
    return replace(state, **changes) if changes else state
