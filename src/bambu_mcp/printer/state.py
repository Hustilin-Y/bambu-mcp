"""Immutable printer state built from Bambu MQTT report messages."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from bambu_profiles import PrinterProfile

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


NozzleMaterial = Literal["stainless", "hardened", "tungsten"]
NozzleFlow = Literal["standard", "high-flow", "tpu-high-flow"]


@dataclass(frozen=True)
class NozzleKind:
    material: NozzleMaterial
    flow: NozzleFlow


_NOZZLE_TYPE = re.compile(r"H([SAXHEU])(00|01|05)(?:-[0-9.]+)?", re.ASCII)
_NOZZLE_FLOW: dict[str, NozzleFlow] = {
    "S": "standard", "A": "standard", "X": "standard", "H": "high-flow", "E": "high-flow", "U": "tpu-high-flow",
}
_NOZZLE_MATERIAL: dict[str, NozzleMaterial] = {"00": "stainless", "01": "hardened", "05": "tungsten"}
_NOZZLE_OLD: dict[str, NozzleKind] = {
    "hardened_steel": NozzleKind("hardened", "standard"),
    "stainless_steel": NozzleKind("stainless", "standard"),
}


def parse_nozzle_type(text: str | None) -> NozzleKind | None:
    """Studio's nozzle_type: ``H`` + flow letter + two material digits, optional ``-<diameter>``."""
    if not isinstance(text, str):
        return None
    if text in _NOZZLE_OLD:
        return _NOZZLE_OLD[text]
    m = _NOZZLE_TYPE.fullmatch(text)
    return NozzleKind(_NOZZLE_MATERIAL[m[2]], _NOZZLE_FLOW[m[1]]) if m else None


def nozzle_hardened(state: PrinterState, profile: PrinterProfile, diameter: str) -> bool:
    """The live nozzle kind when parsed (hardened or tungsten), else the profile's mark for the diameter.

    The live kind describes the mounted nozzle whatever diameter is asked."""
    if state.nozzle_kind is not None:
        return state.nozzle_kind.material in ("hardened", "tungsten")
    return diameter in profile.hardened_nozzles


@dataclass(frozen=True)
class Tray:
    ams: int
    slot: int
    tray_type: str | None
    color_rgba: str | None
    remain_pct: int | None
    present: bool | None = None  # filament in the slot (tray_exist_bits), None when not reported
    cali_idx: int | None = None  # the printer's calibration index for the tray, -1 = none, None when not reported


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
    humidity_pct: float | None = None  # humidity_raw, percent (not `humidity`, a 1-5 index)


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
    # Read-only telemetry for the Print tab (plan 2026-12-03-print-tab-visual). None until a report says.
    nozzle_temp: float | None = None  # °C, nozzle_temper, else device.extruder packed
    nozzle_target: float | None = None  # °C, 0 = heater off
    bed_target: float | None = None  # °C, 0 = heater off
    chamber_temp: float | None = None  # °C, device.ctc.info.temp, else info.temp
    fan_part: int | None = None  # percent, cooling_fan_speed (0..15), else airduct part 16
    fan_aux: int | None = None  # percent, big_fan1_speed (0..15), else airduct part 32
    fan_chamber: int | None = None  # percent, big_fan2_speed (0..15)
    speed_level: int | None = None  # spd_lvl: 1 silent, 2 standard, 3 sport, 4 ludicrous
    speed_percent: int | None = None  # spd_mag
    # stg_cur: what the printer is doing within a print. 0 printing, -1 / 255 idle, else a preparation step
    # (heating, levelling, plate check, ...) or a mid-print stop (filament change, pause). None until said.
    stage: int | None = None
    sub_stage: int | None = None  # mc_print_sub_stage, logged with every pause (its meaning is not known)
    chamber_light: bool | None = None  # lights_report's chamber_light: on, off, None until a report says
    firmware: str | None = None  # the ota module's sw_ver from the get_version reply, None until it says
    nozzle_kind: NozzleKind | None = None  # parsed nozzle_type, None until a report says or when unparseable

    @classmethod
    def empty(cls) -> PrinterState:
        return cls("UNKNOWN", None, None, None, None, None, None, None, 0, (), None, (), None)


def identity(state: PrinterState) -> tuple[str | None, str | None, str | None]:
    return (state.subtask_name, state.task_id, state.gcode_start_time)


def _chamber_light(lights: Any) -> bool | None:
    """True or False from ``lights_report``'s chamber_light node, None when it is not there."""
    for light in lights if isinstance(lights, list) else ():
        if isinstance(light, dict) and light.get("node") == "chamber_light":
            mode = light.get("mode")
            return True if mode == "on" else False if mode == "off" else None
    return None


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
        cali_idx=_int(raw.get("cali_idx")),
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
        humidity = _float(unit.get("humidity_raw"))
        out.append(AmsDryer(
            ams=ams_id,
            status=status,
            minutes_left=left if left is not None and 0 <= left <= DRY_MINUTES_MAX else None,
            temp=temp if temp is not None and temp > 0 else None,
            hours=hours if hours is not None and hours > 0 else None,
            filament=filament if isinstance(filament, str) and filament else None,
            reasons=tuple(r for r in (_int(x) for x in reasons) if r is not None) if isinstance(reasons, list) else (),
            humidity_pct=humidity if humidity is not None and 0 <= humidity <= 100 else None,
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


def _parse_nozzle_kind(p: dict) -> NozzleKind | None:
    """``print.nozzle_type``, else the type of ``device.nozzle.info`` entry 0, None when neither parses."""
    kind = parse_nozzle_type(p.get("nozzle_type"))
    if kind is not None:
        return kind
    device = p.get("device")
    nozzle = device.get("nozzle") if isinstance(device, dict) else None
    info = nozzle.get("info") if isinstance(nozzle, dict) else None
    for entry in info if isinstance(info, list) else ():
        if isinstance(entry, dict) and _int(entry.get("id")) == 0:
            return parse_nozzle_type(entry.get("type"))
    return None


TEMP_RANGE = (-20.0, 500.0)  # °C: anything outside is the printer's garbage
FAN_STEPS = 15  # the 0..15 scale of cooling_fan_speed and big_fan*_speed
SPEED_LEVELS = range(1, 5)
SPEED_PERCENT = range(1, 301)
_AIRDUCT_PART_FAN, _AIRDUCT_AUX_FAN = 16, 32  # airduct part ids (P2S 01.03, live check pending)


def _temp(value: Any) -> float | None:
    """A temperature in °C, None when it is not a finite number in TEMP_RANGE."""
    t = _float(value)
    return t if t is not None and math.isfinite(t) and TEMP_RANGE[0] <= t <= TEMP_RANGE[1] else None


def _packed(value: Any) -> tuple[float | None, float | None]:
    """``device.*.info.temp``: the current temperature in the low 16 bits, the target in the high 16."""
    raw = _int(value)
    if raw is None or raw < 0:
        return None, None
    return _temp(raw & 0xFFFF), _temp(raw >> 16 & 0xFFFF)


def _fan_percent(value: Any) -> int | None:
    """A 0..15 fan speed as a percent rounded to tens (13 -> 90), None outside the scale."""
    step = _int(value)
    if step is None or not 0 <= step <= FAN_STEPS:
        return None
    return round(step / FAN_STEPS * 10) * 10


def _percent(value: Any) -> int | None:
    pct = _int(value)
    return pct if pct is not None and 0 <= pct <= 100 else None


def _device_part(device: Any, name: str) -> Any:
    """``device[name]`` when both are dicts, else None."""
    return device.get(name) if isinstance(device, dict) and isinstance(device.get(name), dict) else None


def _parse_telemetry(p: dict) -> dict[str, Any]:
    """The telemetry fields a report carries: the plain keys first, the ``device`` block where they are absent."""
    out: dict[str, Any] = {}
    device = p.get("device")
    extruder = _device_part(device, "extruder")
    info = extruder.get("info") if extruder else None
    nozzle = next((e for e in info if isinstance(e, dict) and _int(e.get("id")) == 0), None) if isinstance(info, list) else None
    bed = _device_part(device, "bed")
    for plain, target, packed_from, now_field, target_field in (
        ("nozzle_temper", "nozzle_target_temper", nozzle, "nozzle_temp", "nozzle_target"),
        ("bed_temper", "bed_target_temper", bed.get("info") if bed else None, "bed_temp", "bed_target"),
    ):
        packed = _packed(packed_from.get("temp")) if isinstance(packed_from, dict) else (None, None)
        now = _temp(p[plain]) if plain in p else packed[0]
        aim = _temp(p[target]) if target in p else packed[1]
        if now is not None:
            out[now_field] = now
        if aim is not None:
            out[target_field] = aim
    ctc = _device_part(device, "ctc")
    ctc_info = ctc.get("info") if ctc and isinstance(ctc.get("info"), dict) else None
    top_info = p.get("info") if isinstance(p.get("info"), dict) else None
    source = ctc_info if ctc_info is not None and "temp" in ctc_info else top_info
    chamber = _temp(source.get("temp")) if source is not None else None
    if chamber is not None:
        out["chamber_temp"] = chamber
    airduct = _device_part(device, "airduct")
    parts = airduct.get("parts") if airduct else None
    duct = {_int(x.get("id")): _percent(x.get("state")) for x in parts if isinstance(x, dict)} if isinstance(parts, list) else {}
    for key, field, part in (("cooling_fan_speed", "fan_part", _AIRDUCT_PART_FAN),
                             ("big_fan1_speed", "fan_aux", _AIRDUCT_AUX_FAN),
                             ("big_fan2_speed", "fan_chamber", None)):
        fan = _fan_percent(p[key]) if key in p else duct.get(part) if part is not None else None
        if fan is not None:
            out[field] = fan
    level, mag = _int(p.get("spd_lvl")), _int(p.get("spd_mag"))
    if level in SPEED_LEVELS:
        out["speed_level"] = level
    if mag in SPEED_PERCENT:
        out["speed_percent"] = mag
    return out


def _parse_plate(p: dict) -> int | None:
    """``plate_idx``, else ``plate_id``, else the number in ``gcode_file`` (``plate_2.gcode``)."""
    for key in ("plate_idx", "plate_id"):
        plate = _int(p.get(key))
        if plate is not None and plate >= 1:
            return plate
    gcode = p.get("gcode_file")
    match = _PLATE_GCODE.search(gcode) if isinstance(gcode, str) else None
    return int(match.group(1)) if match else None


def _firmware(info: dict) -> str | None:
    """The ``ota`` module's ``sw_ver`` of a get_version reply, None when it has none."""
    modules = info.get("module")
    for module in modules if isinstance(modules, list) else ():
        if isinstance(module, dict) and module.get("name") == "ota":
            version = module.get("sw_ver")
            return version if isinstance(version, str) and version else None
    return None


def apply(state: PrinterState, report: dict) -> PrinterState:
    """Merge a report into the state. Fields absent from the report are kept."""
    if not isinstance(report, dict):
        return state
    info = report.get("info")
    if isinstance(info, dict) and info.get("command") == "get_version":
        firmware = _firmware(info)
        return replace(state, firmware=firmware) if firmware is not None and firmware != state.firmware else state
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
        ("stg_cur", "stage", _int),
        ("mc_print_sub_stage", "sub_stage", _int),
    ):
        if key in p:
            changes[field] = conv(p[key])
    if any(key in p for key in _PLATE_KEYS):
        changes["plate"] = _parse_plate(p)
    elif any(key in changes and changes[key] != getattr(state, key) for key in _IDENTITY_KEYS):
        changes["plate"] = None  # another job without its plate: never keep the last one's
    if "lights_report" in p:
        changes["chamber_light"] = _chamber_light(p["lights_report"])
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
    if "nozzle_type" in p or "device" in p:
        kind = _parse_nozzle_kind(p)
        if kind is not None or "nozzle_type" in p:
            changes["nozzle_kind"] = kind
    changes.update(_parse_telemetry(p))  # bed_temp among them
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
