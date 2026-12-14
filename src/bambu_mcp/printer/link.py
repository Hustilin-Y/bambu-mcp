"""MQTT link to the printer: reads, plus a closed set of validated writes.

The only network path to the printer. It sends the two read commands in
``READ_COMMANDS``, since phase 2 ``ams_filament_setting`` built by ``tray_setting``
(AMS slot material and colour), and since phase 3 ``project_file`` built by
``project_file``, ``PAUSE_PRINT``, ``RESUME_PRINT`` and ``STOP_PRINT``,
``ams_filament_drying`` built by ``drying_setting`` and ``drying_stop``, one
``gcode_line``: ``M140 S<n>`` built by ``bed_temp_setting`` (the bed target, as Handy
and Studio set it), and ``print_speed`` built by ``speed_setting`` (the speed level).
Every write is checked structurally before it is published: exact key set, exact types, rebuilt and compared as JSON. Any other ``gcode_line`` and
everything else are refused.
Nothing is published until the peer is verified as the configured printer, and
no write is ever retried or replayed.

Peer identity is checked twice: in the TLS handshake (so the access code is
never sent to an unverified peer) and again in the connect callback, before
subscribing or publishing, in case the handshake hook is ever bypassed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets as _secrets
import ssl
import threading
from collections.abc import Callable, Sequence
from enum import Enum
from typing import Any, Final

import paho.mqtt.client as mqtt

from bambu_mcp.config import Secrets, Settings
from bambu_mcp.logthrottle import Throttle
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY
from bambu_mcp.redact import redact
from bambu_profiles import PrinterProfile, load_profile

log = logging.getLogger(__name__)

GET_VERSION: Final = {"info": {"sequence_id": "0", "command": "get_version"}}
PUSH_ALL: Final = {"pushing": {"sequence_id": "0", "command": "pushall"}}
READ_COMMANDS: Final = (GET_VERSION, PUSH_ALL)

# The AMS slot setting: field set of ha-bambulab's AMS_FILAMENT_SETTING_TEMPLATE.
AMS_FILAMENT_SETTING: Final = "ams_filament_setting"
AMS_FILAMENT_DRYING: Final = "ams_filament_drying"  # Bambu Studio DevDryer.cpp, checked live on the P2S 2026-12-01
DRY_COOLING_MIN: Final = 45  # a lower cooling_temp makes the printer ignore the command (ha-bambulab #1448)
# Not a dryer temperature (the profile's ams_drying range): Studio's presets go up to PA's 150.
DRY_COOLING_MAX: Final = 150
# Bambu filament_type spellings; support material is PLA-S (no bare "SUPPORT" type exists).
TRAY_TYPES: Final = ("PLA", "PETG", "ABS", "ASA", "TPU", "PC", "PA", "PLA-CF", "PETG-CF", "PVA", "PLA-S")
EXTERNAL: Final = (EXTERNAL_AMS, EXTERNAL_TRAY)
_TRAY_KEYS: Final = frozenset(
    {
        "sequence_id",
        "command",
        "ams_id",
        "tray_id",
        "tray_info_idx",
        "tray_color",
        "nozzle_temp_min",
        "nozzle_temp_max",
        "tray_type",
    }
)
_COLOR_RE: Final = re.compile(r"[0-9A-F]{8}", re.ASCII)
TRAY_INFO_IDX_RE: Final = re.compile(r"[A-Z0-9]{3,8}", re.ASCII)

# Phase 3 writes. pause and stop as ha-bambulab sends them. resume on the owner's press on the
# service's Resume button, or the service's auto resume of a pause neither the owner's nor an
# emergency (owner 2026-12-10, service._on_pause).
PAUSE_PRINT: Final = {"print": {"sequence_id": "0", "command": "pause", "param": ""}}
RESUME_PRINT: Final = {"print": {"sequence_id": "0", "command": "resume", "param": ""}}
STOP_PRINT: Final = {"print": {"sequence_id": "0", "command": "stop", "param": ""}}
# The bed target, as Bambu Studio's and Handy's temperature field sends it. The only gcode_line allowed.
GCODE_LINE: Final = "gcode_line"
BED_TEMP_RANGE: Final = (0, 110)  # 0 turns the bed heater off; the P2S bed reaches 110 C
# The speed level of the running print, as Handy and ha-bambulab send it: param "1".."4".
PRINT_SPEED: Final = "print_speed"
SPEED_LEVELS: Final = {1: "silent", 2: "standard", 3: "sport", 4: "ludicrous"}
PROJECT_FILE: Final = "project_file"
GCODE_3MF_SUFFIX: Final = ".gcode.3mf"
PLATES: Final = range(1, 51)
_FILE_RE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.gcode\.3mf", re.ASCII)
_MD5_RE: Final = re.compile(r"[0-9a-f]{32}", re.ASCII)
TASK_ID_RE: Final = re.compile(r"[0-9]{1,19}", re.ASCII)  # project_file task ids, stop buttons
_PLATE_PARAM_RE: Final = re.compile(r"Metadata/plate_([1-9][0-9]?)\.gcode", re.ASCII)
_FLAG_ORDER: Final = (  # the profile's print_flags, in the order of the phase 0 payload
    "timelapse",
    "bed_type",
    "bed_leveling",
    "bed_levelling",
    "auto_bed_leveling",
    "flow_cali",
    "vibration_cali",
    "layer_inspect",
)
_PROJECT_KEYS: Final = frozenset(
    {
        "sequence_id",
        "command",
        "param",
        "url",
        "file",
        "md5",
        "subtask_name",
        "project_id",
        "profile_id",
        "task_id",
        "subtask_id",
        "timelapse",
        "bed_type",
        "bed_leveling",
        "bed_levelling",
        "auto_bed_leveling",
        "flow_cali",
        "vibration_cali",
        "layer_inspect",
        "use_ams",
        "ams_mapping",
        "ams_mapping2",
    }
)

PORT: Final = 8883
USERNAME: Final = "bblp"
KEEPALIVE_S: Final = 60
BACKOFF_START_S: Final = 5.0
BACKOFF_MAX_S: Final = 300.0
# CONNACK reason codes that mean the access code was rejected.
_AUTH_FAILURE_CODES: Final = frozenset({134, 135})  # bad user name or password, not authorized
_PIN_RE: Final = re.compile(r"[0-9a-f]{64}")

Schedule = Callable[[float, Callable[[], None]], None]


class PrinterNotConnected(RuntimeError):
    """A write could not be handed to the printer: nothing was sent."""


def _is_int(value: Any) -> bool:
    return type(value) is int  # not bool, not float


def _check_unit_slot(ams: Any, slot: Any, profile: PrinterProfile) -> None:
    """An AMS unit and slot within the profile's geometry, or the external spool when it has one."""
    if _is_int(ams) and _is_int(slot) and (ams, slot) == EXTERNAL:
        if not profile.external_spool:
            raise ValueError(f"the {profile.model_name} profile has no external spool")
        return
    if not profile.has_ams:
        raise ValueError(f"the {profile.model_name} has no AMS: only the external spool (ams 255, slot 254)")
    if not (_is_int(ams) and 0 <= ams < profile.ams_units):
        raise ValueError(f"ams must be an integer 0..{profile.ams_units - 1}")
    if not (_is_int(slot) and 0 <= slot < profile.ams_slots):
        raise ValueError(f"slot must be an integer 0..{profile.ams_slots - 1}")


def _unit_slot_of(ams_id: Any, tray_id: Any, profile: PrinterProfile) -> tuple[int, int] | None:
    """The inverse of ``tray_ids``: (unit, slot) for printer ids, None outside its image."""
    if not (_is_int(ams_id) and _is_int(tray_id)):  # True would hash like 1 in the lookup below
        return None
    image = {tray_ids(a, s): (a, s) for a in range(profile.ams_units) for s in range(profile.ams_slots)}
    if profile.external_spool:
        image[tray_ids(*EXTERNAL)] = EXTERNAL
    return image.get((ams_id, tray_id))


def _same_json(a: Any, b: Any) -> bool:
    """Equal as sent on the wire: ``True`` is not ``1`` and ``2.0`` is not ``2``."""
    try:
        return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    except (TypeError, ValueError):
        return False


def tray_ids(ams: int, slot: int) -> tuple[int, int]:
    """(``ams_id``, ``tray_id``) for an AMS unit and a slot within it.

    As ha-bambulab does for current firmware: the unit index and the slot index
    0..3 within that unit. Unverified on the P2S: the first live ``load_spool``
    must confirm the printer reads them this way.
    """
    return ams, slot


def tray_setting(
    *,
    ams: int,
    slot: int,
    tray_info_idx: str,
    tray_type: str,
    color_rgba: str,
    nozzle_temp_min: int,
    nozzle_temp_max: int,
    profile: PrinterProfile | None = None,
) -> dict:
    """The ``ams_filament_setting`` payload for one AMS slot or the external spool (ams 255,
    slot 254, unverified on any printer we have). ``profile`` defaults to the P2S.
    ``ValueError`` on any bad field."""
    profile = profile or load_profile()
    _check_unit_slot(ams, slot, profile)
    if not (isinstance(tray_info_idx, str) and TRAY_INFO_IDX_RE.fullmatch(tray_info_idx)):
        raise ValueError("tray_info_idx must be 3..8 upper-case letters or digits")
    if not isinstance(tray_type, str) or tray_type not in TRAY_TYPES:
        raise ValueError(f"tray_type must be one of {', '.join(TRAY_TYPES)}")
    if not (isinstance(color_rgba, str) and _COLOR_RE.fullmatch(color_rgba)):
        raise ValueError("color_rgba must be RRGGBBAA in upper-case hex")
    low, high = profile.nozzle_temp_range
    for name, temp in (("nozzle_temp_min", nozzle_temp_min), ("nozzle_temp_max", nozzle_temp_max)):
        if not (_is_int(temp) and low <= temp <= high):
            raise ValueError(f"{name} must be an integer {low}..{high}")
    if nozzle_temp_min > nozzle_temp_max:
        raise ValueError("nozzle_temp_min must not be above nozzle_temp_max")
    ams_id, tray_id = tray_ids(ams, slot)
    return {
        "print": {
            "sequence_id": "0",
            "command": AMS_FILAMENT_SETTING,
            "ams_id": ams_id,
            "tray_id": tray_id,
            "tray_info_idx": tray_info_idx,
            "tray_color": color_rgba,
            "nozzle_temp_min": nozzle_temp_min,
            "nozzle_temp_max": nozzle_temp_max,
            "tray_type": tray_type,
        }
    }


def _is_tray_setting(payload: Any, profile: PrinterProfile) -> bool:
    """True only for a payload ``tray_setting`` builds itself, key for key and type for type."""
    if not isinstance(payload, dict) or set(payload) != {"print"}:
        return False
    body = payload["print"]
    if not isinstance(body, dict) or set(body) != _TRAY_KEYS:
        return False
    if body["command"] != AMS_FILAMENT_SETTING or body["sequence_id"] != "0":
        return False
    # The inverse of tray_ids, so whatever mapping it holds is read back the same way.
    unit_slot = _unit_slot_of(body["ams_id"], body["tray_id"], profile)
    if unit_slot is None:
        return False
    try:
        rebuilt = tray_setting(
            ams=unit_slot[0],
            slot=unit_slot[1],
            tray_info_idx=body["tray_info_idx"],
            tray_type=body["tray_type"],
            color_rgba=body["tray_color"],
            nozzle_temp_min=body["nozzle_temp_min"],
            nozzle_temp_max=body["nozzle_temp_max"],
            profile=profile,
        )
    except (ValueError, TypeError):
        return False
    return rebuilt == payload


def project_file(
    *,
    file: str,
    plate: int,
    md5: str,
    subtask_name: str,
    task_id: str,
    ams: int | None,
    slot: int | None,
    profile: PrinterProfile | None = None,
    feeds: Sequence[tuple[int, int] | None] | None = None,
) -> dict:
    """The ``project_file`` payload that prints ``plate`` of ``file`` from the storage root.

    ``feeds`` (a multi-colour file): the (ams, slot) of each filament the file declares, in
    index order, None for one it does not use. ``ams_mapping`` then has an entry per declared
    filament, -1 for an unused one, and ``ams_mapping2`` {"ams_id": 255, "slot_id": 255} there,
    as Bambu Studio sends it; AMS slots only. Checked live on the P2S (``multi_filament``, 2026-12-01).

    As verified on the P2S in phase 0 (docs/phase0-report.md, row 4), one AMS slot, with the
    profile's flags (default P2S). From the external spool (ams 255, slot 254): ``use_ams``
    false, ``ams_mapping`` [-1] and no ``ams_mapping2``, as ha-bambulab and Bambu Studio
    send it; unverified on any printer we have (``external_spool`` in each profile's
    ``unverified``). ``ValueError`` on any bad field.
    """
    profile = profile or load_profile()
    if not (isinstance(file, str) and _FILE_RE.fullmatch(file)):
        raise ValueError("file must be 1..121 letters, digits, '.', '_' or '-' (not leading) plus .gcode.3mf")
    if not (_is_int(plate) and plate in PLATES):
        raise ValueError(f"plate must be an integer {PLATES.start}..{PLATES.stop - 1}")
    if not (isinstance(md5, str) and _MD5_RE.fullmatch(md5)):
        raise ValueError("md5 must be 32 lower-case hex characters")
    if not (isinstance(subtask_name, str) and subtask_name == file.removesuffix(GCODE_3MF_SUFFIX)):
        raise ValueError("subtask_name must be the file name without .gcode.3mf")
    if not (isinstance(task_id, str) and TASK_ID_RE.fullmatch(task_id)):
        raise ValueError("task_id must be 1..19 digits")
    if feeds is not None:
        feed = _multi_feed(feeds, profile)
    elif (ams, slot) == EXTERNAL:
        _check_unit_slot(ams, slot, profile)
        feed = {"use_ams": False, "ams_mapping": [-1]}
    else:
        _check_unit_slot(ams, slot, profile)
        assert ams is not None and slot is not None
        ams_id, slot_id = tray_ids(ams, slot)
        feed = {
            "use_ams": True,
            "ams_mapping": [ams * profile.ams_slots + slot],
            "ams_mapping2": [{"ams_id": ams_id, "slot_id": slot_id}],
        }
    return {
        "print": {
            "sequence_id": "0",
            "command": PROJECT_FILE,
            "param": f"Metadata/plate_{plate}.gcode",
            "url": f"ftp:///{file}",
            "file": file,
            "md5": md5,
            "subtask_name": subtask_name,
            "project_id": "0",
            "profile_id": "0",
            "task_id": task_id,
            "subtask_id": "0",
            **print_flags_sent(profile),
            **feed,
        }
    }


def print_flags_sent(profile: PrinterProfile) -> dict[str, Any]:
    """The profile's ``print_flags`` as ``project_file`` carries them."""
    return {key: profile.print_flags[key] for key in _FLAG_ORDER}


MAX_FEEDS = 16
UNUSED_TRAY = {"ams_id": 255, "slot_id": 255}


def _multi_feed(feeds: Sequence[tuple[int, int] | None], profile: PrinterProfile) -> dict[str, Any]:
    if not isinstance(feeds, list | tuple) or not 1 < len(feeds) <= MAX_FEEDS:
        raise ValueError(f"feeds must list 2..{MAX_FEEDS} filaments")
    if all(f is None for f in feeds):
        raise ValueError("feeds must use at least one AMS slot")
    mapping: list[int] = []
    mapping2: list[dict[str, int]] = []
    for f in feeds:
        if f is None:
            mapping.append(-1)
            mapping2.append(dict(UNUSED_TRAY))
            continue
        if not (isinstance(f, tuple) and len(f) == 2):
            raise ValueError("each feed must be (ams, slot) or None")
        ams, slot = f
        if _is_int(ams) and _is_int(slot) and (ams, slot) == EXTERNAL:
            raise ValueError("a multi-colour print uses AMS slots only, not the external spool")
        _check_unit_slot(ams, slot, profile)
        ams_id, slot_id = tray_ids(ams, slot)
        mapping.append(ams * profile.ams_slots + slot)
        mapping2.append({"ams_id": ams_id, "slot_id": slot_id})
    return {"use_ams": True, "ams_mapping": mapping, "ams_mapping2": mapping2}


def _is_project_file(payload: Any, profile: PrinterProfile) -> bool:
    """True only for a payload ``project_file`` builds itself, key for key and type for type."""
    if not isinstance(payload, dict) or set(payload) != {"print"}:
        return False
    body = payload["print"]
    if not isinstance(body, dict) or body.get("command") != PROJECT_FILE:
        return False
    param = body.get("param")
    match = _PLATE_PARAM_RE.fullmatch(param) if isinstance(param, str) else None
    if match is None:
        return False
    if set(body) == _PROJECT_KEYS - {"ams_mapping2"}:
        unit_slot: tuple[int, int] | None = EXTERNAL  # the rebuild below checks use_ams and the mapping
    elif set(body) == _PROJECT_KEYS and isinstance(body["ams_mapping2"], list) and len(body["ams_mapping2"]) > 1:
        feeds: list[tuple[int, int] | None] = []
        for entry in body["ams_mapping2"]:
            if not isinstance(entry, dict) or set(entry) != {"ams_id", "slot_id"}:
                return False
            if _same_json(entry, UNUSED_TRAY):
                feeds.append(None)
                continue
            unit_slot = _unit_slot_of(entry["ams_id"], entry["slot_id"], profile)
            if unit_slot is None or unit_slot == EXTERNAL:
                return False
            feeds.append(unit_slot)
        try:
            rebuilt = project_file(
                file=body["file"], plate=int(match.group(1)), md5=body["md5"],
                subtask_name=body["subtask_name"], task_id=body["task_id"],
                ams=None, slot=None, profile=profile, feeds=feeds,
            )
        except (ValueError, TypeError):
            return False
        return _same_json(rebuilt, payload)
    elif set(body) == _PROJECT_KEYS:
        mapping2 = body["ams_mapping2"]
        if not (isinstance(mapping2, list) and len(mapping2) == 1):
            return False
        entry = mapping2[0]
        if not isinstance(entry, dict) or set(entry) != {"ams_id", "slot_id"}:
            return False
        unit_slot = _unit_slot_of(entry["ams_id"], entry["slot_id"], profile)
        if unit_slot is None or unit_slot == EXTERNAL:
            return False
    else:
        return False
    try:
        rebuilt = project_file(
            file=body["file"],
            plate=int(match.group(1)),
            md5=body["md5"],
            subtask_name=body["subtask_name"],
            task_id=body["task_id"],
            ams=unit_slot[0],
            slot=unit_slot[1],
            profile=profile,
        )
    except (ValueError, TypeError):
        return False
    return _same_json(rebuilt, payload)


def drying_setting(*, ams: int, filament: str, temp: int, hours: int, cooling_temp: int,
                   profile: PrinterProfile | None = None) -> dict:
    """Start drying an AMS unit by time (``ams_filament_drying``, mode 1). ``ValueError`` on a value
    outside the profile's ``ams_drying`` range, an unknown type or a printer that can't dry.
    ``cooling_temp`` is raised to ``DRY_COOLING_MIN``, above ``DRY_COOLING_MAX`` it is refused."""
    profile = profile or load_profile()
    rng = profile.ams_drying
    if rng is None:
        raise ValueError(f"the {profile.model_name} profile can't dry an AMS")
    if not (_is_int(ams) and 0 <= ams < profile.ams_units):
        raise ValueError(f"ams must be 0..{profile.ams_units - 1}")
    if not isinstance(filament, str) or filament not in TRAY_TYPES:
        raise ValueError(f"filament must be one of {', '.join(TRAY_TYPES)}")
    if not (_is_int(temp) and rng.temp_min <= temp <= rng.temp_max):
        raise ValueError(f"temp must be an integer {rng.temp_min}..{rng.temp_max}")
    if not (_is_int(hours) and 1 <= hours <= rng.hours_max):
        raise ValueError(f"hours must be an integer 1..{rng.hours_max}")
    if not (_is_int(cooling_temp) and cooling_temp <= DRY_COOLING_MAX):
        raise ValueError(f"cooling_temp must be an integer up to {DRY_COOLING_MAX}")
    return {"print": {"sequence_id": "0", "command": AMS_FILAMENT_DRYING, "ams_id": ams, "zone_id": 0, "mode": 1,
                      "filament": filament, "temp": temp, "duration": hours, "humidity": 0, "rotate_tray": False,
                      "cooling_temp": max(DRY_COOLING_MIN, cooling_temp), "close_power_conflict": False}}


def drying_stop(*, ams: int, profile: PrinterProfile | None = None) -> dict:
    """Stop drying an AMS unit (mode 0)."""
    profile = profile or load_profile()
    if profile.ams_drying is None:
        raise ValueError(f"the {profile.model_name} profile can't dry an AMS")
    if not (_is_int(ams) and 0 <= ams < profile.ams_units):
        raise ValueError(f"ams must be 0..{profile.ams_units - 1}")
    return {"print": {"sequence_id": "0", "command": AMS_FILAMENT_DRYING, "ams_id": ams, "mode": 0, "filament": "",
                      "temp": 0, "duration": 0, "humidity": 0, "rotate_tray": False, "cooling_temp": 0,
                      "close_power_conflict": False}}


def _is_drying(payload: Any, profile: PrinterProfile) -> bool:
    """True only for a payload ``drying_setting`` or ``drying_stop`` builds itself."""
    body = payload.get("print") if isinstance(payload, dict) and set(payload) == {"print"} else None
    if not isinstance(body, dict) or body.get("command") != AMS_FILAMENT_DRYING:
        return False
    try:
        if body.get("mode") == 0:
            rebuilt = drying_stop(ams=body.get("ams_id"), profile=profile)
        else:
            rebuilt = drying_setting(ams=body.get("ams_id"), filament=body.get("filament"), temp=body.get("temp"),
                                     hours=body.get("duration"), cooling_temp=body.get("cooling_temp"), profile=profile)
    except (ValueError, TypeError):
        return False
    return _same_json(rebuilt, payload)


def bed_temp_setting(target: int) -> dict:
    """``M140 S<target>`` as a ``gcode_line``: set the bed target, don't wait. 0 turns it off."""
    lo, hi = BED_TEMP_RANGE
    if not (_is_int(target) and lo <= target <= hi):
        raise ValueError(f"bed target must be a whole number {lo}..{hi} C")
    return {"print": {"sequence_id": "0", "command": GCODE_LINE, "param": f"M140 S{target}\n"}}


_BED_PARAM_RE: Final = re.compile(r"M140 S([0-9]{1,3})\n", re.ASCII)


def _is_bed_temp(payload: Any) -> bool:
    """True only for a payload ``bed_temp_setting`` builds itself."""
    body = payload.get("print") if isinstance(payload, dict) and set(payload) == {"print"} else None
    if not isinstance(body, dict) or body.get("command") != GCODE_LINE or not isinstance(body.get("param"), str):
        return False
    match = _BED_PARAM_RE.fullmatch(body["param"])
    if match is None:
        return False
    try:
        rebuilt = bed_temp_setting(int(match.group(1)))
    except ValueError:
        return False
    return _same_json(rebuilt, payload)


def speed_setting(level: int) -> dict:
    """``print_speed`` with ``level`` 1 silent (50 %), 2 standard (100 %), 3 sport (124 %), 4 ludicrous (166 %)."""
    if not (_is_int(level) and level in SPEED_LEVELS):
        raise ValueError(f"speed level must be a whole number {min(SPEED_LEVELS)}..{max(SPEED_LEVELS)}")
    return {"print": {"sequence_id": "0", "command": PRINT_SPEED, "param": str(level)}}


def _is_speed(payload: Any) -> bool:
    """True only for a payload ``speed_setting`` builds itself."""
    body = payload.get("print") if isinstance(payload, dict) and set(payload) == {"print"} else None
    if not isinstance(body, dict) or body.get("command") != PRINT_SPEED or not isinstance(body.get("param"), str):
        return False
    if not re.fullmatch(r"[1-9]", body["param"], re.ASCII):
        return False
    try:
        rebuilt = speed_setting(int(body["param"]))
    except ValueError:
        return False
    return _same_json(rebuilt, payload)


def _is_allowed(payload: Any, profile: PrinterProfile) -> bool:
    """The whole write allowlist: the reads, a tray setting, project_file, pause, resume,
    stop, AMS drying start and stop, each as built for ``profile``, the bed target and the speed level."""
    if any(_same_json(payload, fixed) for fixed in (*READ_COMMANDS, PAUSE_PRINT, RESUME_PRINT, STOP_PRINT)):
        return True
    return (_is_tray_setting(payload, profile) or _is_project_file(payload, profile)
            or _is_drying(payload, profile) or _is_bed_temp(payload) or _is_speed(payload))


class LinkStatus(Enum):
    CONNECTING = "connecting"
    CONNECTED = "connected"
    AUTH_FAILED = "auth_failed"
    DISCONNECTED = "disconnected"


def _timer_schedule(delay: float, fn: Callable[[], None]) -> None:
    timer = threading.Timer(delay, fn)
    timer.daemon = True
    timer.start()


def _subject_cn(cert: dict[str, Any]) -> str | None:
    for rdn in cert.get("subject", ()):
        for key, value in rdn:
            if key == "commonName":
                return value
    return None


def _verify_peer(sock: Any, tls_mode: str, serial: str | None, pin: str | None) -> None:
    """Raises ``ssl.SSLCertVerificationError`` unless the peer is the printer."""
    if tls_mode == "pin":
        der = sock.getpeercert(binary_form=True)
        digest = hashlib.sha256(der).hexdigest() if der else ""
        if not hmac.compare_digest(digest, pin or "-"):
            raise ssl.SSLCertVerificationError("peer certificate does not match the pinned SHA-256")
    elif tls_mode == "ca":
        if not serial or _subject_cn(sock.getpeercert() or {}) != serial:
            raise ssl.SSLCertVerificationError("peer certificate CN is not the printer serial")


def _normalise_pin(value: str | None) -> str:
    pin = (value or "").strip().lower()
    if not _PIN_RE.fullmatch(pin):
        raise ValueError("tls_mode 'pin' needs cert_sha256 as 64 hex characters")
    return pin


def build_tls_context(settings: Settings, serial: str | None = None) -> ssl.SSLContext:
    """TLS context for the printer's MQTT port.

    ``ca``: chain verified against ``settings.ca_file``, hostname check off
    (paho passes the IP), peer CN must equal ``serial`` (required, a ``ca``
    context without it would silently be ``ca-no-hostname``). ``ca-no-hostname``:
    chain only. ``pin``: no CA, the DER certificate's SHA-256 must equal
    ``settings.cert_sha256``. The identity check runs inside the handshake.
    """
    mode = settings.tls_mode
    pin: str | None = None
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # no system CAs loaded
    ctx.check_hostname = False
    if mode in ("ca", "ca-no-hostname"):
        if settings.ca_file is None:
            raise ValueError(f"tls_mode {mode!r} needs ca_file")
        if mode == "ca" and not serial:
            raise ValueError("tls_mode 'ca' needs the printer serial for the CN check")
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(cafile=str(settings.ca_file))
    elif mode == "pin":
        pin = _normalise_pin(settings.cert_sha256)
        ctx.verify_mode = ssl.CERT_NONE
    else:
        raise ValueError(f"unknown tls_mode {mode!r}")

    class _VerifyingSSLSocket(ssl.SSLSocket):
        def do_handshake(self, block: bool = False) -> None:
            super().do_handshake(block)
            try:
                _verify_peer(self, mode, serial, pin)
            except ssl.SSLCertVerificationError:
                self.close()
                raise

    ctx.sslsocket_class = _VerifyingSSLSocket
    return ctx


class PrinterLink:
    """Keeps a verified MQTT session to the printer: reads and the allowed writes."""

    def __init__(
        self,
        secrets: Secrets,
        settings: Settings,
        on_report: Callable[[dict], None],
        on_status: Callable[[LinkStatus], None],
        client_factory: Callable[..., Any] = mqtt.Client,
        schedule: Schedule = _timer_schedule,
    ) -> None:
        # Build the context first: a bad TLS setting must fail before anything connects.
        context = build_tls_context(settings, serial=secrets.serial)
        self._tls_mode = settings.tls_mode
        self._profile = settings.profile  # the allowlist rebuilds every write for this printer
        self._pin = _normalise_pin(settings.cert_sha256) if settings.tls_mode == "pin" else None
        self._serial = secrets.serial
        self._host = secrets.host
        self._secret_values = (secrets.access_code, secrets.serial)
        # While the printer is off every attempt fails the same way: log the first, then hourly.
        self._quiet = Throttle(log)
        self._report_topic = f"device/{secrets.serial}/report"
        self._request_topic = f"device/{secrets.serial}/request"
        self._on_report = on_report
        self._on_status = on_status
        self._schedule = schedule
        self._lock = threading.Lock()
        self._started = False
        self._stopped = False
        self._verified = False
        self._delay = BACKOFF_START_S

        client = client_factory(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"bambu-mcp-{_secrets.token_hex(4)}",
            reconnect_on_failure=False,  # reconnects are ours, with our backoff
        )
        client.username_pw_set(USERNAME, secrets.access_code)
        client.tls_set_context(context)
        client.on_connect = self._handle_connect
        client.on_disconnect = self._handle_disconnect
        client.on_message = self._handle_message
        self._client = client

    # --- public ------------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        self._schedule(0, self._attempt)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._verified = False
        self._client.disconnect()
        self._client.loop_stop()
        self._emit(LinkStatus.DISCONNECTED)

    def request_full_report(self) -> None:
        self._publish(PUSH_ALL)

    def set_tray(
        self,
        ams: int,
        slot: int,
        tray_info_idx: str,
        tray_type: str,
        color_rgba: str,
        nozzle_temp_min: int,
        nozzle_temp_max: int,
    ) -> dict:
        """Set an AMS slot's material, colour and nozzle temperatures (``ams_filament_setting``).

        Returns the payload published. ``ValueError`` on a bad field, ``PrinterNotConnected``
        when the message was not handed to the connected printer. Never retried.
        """
        payload = tray_setting(
            ams=ams,
            slot=slot,
            tray_info_idx=tray_info_idx,
            tray_type=tray_type,
            color_rgba=color_rgba,
            nozzle_temp_min=nozzle_temp_min,
            nozzle_temp_max=nozzle_temp_max,
            profile=self._profile,
        )
        if not self._publish(payload):
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        log.info(
            "sent ams_filament_setting: AMS %d slot %d %s %s %s %d..%d",
            ams,
            slot,
            tray_type,
            color_rgba,
            tray_info_idx,
            nozzle_temp_min,
            nozzle_temp_max,
        )
        return payload

    def start_project(
        self,
        *,
        file: str,
        plate: int,
        md5: str,
        subtask_name: str,
        task_id: str,
        ams: int | None,
        slot: int | None,
        feeds: Sequence[tuple[int, int] | None] | None = None,
    ) -> None:
        """Start printing ``plate`` of ``file`` (already on the USB root) from one AMS slot,
        or, with ``feeds``, from a slot per filament (``project_file``).

        ``ValueError`` on a bad field, ``PrinterNotConnected`` when the message was not
        handed to the connected printer. Sent at most once per call, never retried or
        replayed on reconnect: whether the print started is read from the reports.
        """
        payload = project_file(
            file=file,
            plate=plate,
            md5=md5,
            subtask_name=subtask_name,
            task_id=task_id,
            ams=ams,
            slot=slot,
            profile=self._profile,
            feeds=feeds,
        )
        self._send_once(payload)
        log.info(
            "sent project_file: %s plate %d task_id %s mapping %s",
            file, plate, task_id, payload["print"]["ams_mapping"],
        )

    def dry(self, ams: int, filament: str, temp: int, hours: int, cooling_temp: int) -> dict:
        """Start drying an AMS unit. Returns the payload published. ``ValueError`` on a bad value,
        ``PrinterNotConnected`` when nothing was sent. Never retried."""
        payload = drying_setting(ams=ams, filament=filament, temp=temp, hours=hours, cooling_temp=cooling_temp,
                                 profile=self._profile)
        if not self._publish(payload):
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        log.info("sent ams_filament_drying: AMS %d %s %d C %d h", ams, filament, temp, hours)
        return payload

    def dry_stop(self, ams: int) -> dict:
        """Stop drying an AMS unit. Never retried."""
        payload = drying_stop(ams=ams, profile=self._profile)
        if not self._publish(payload):
            raise PrinterNotConnected("printer link is not connected, nothing was sent")
        log.info("sent ams_filament_drying stop: AMS %d", ams)
        return payload

    def set_bed_temp(self, target: int) -> dict:
        """Set the bed target (``M140``), 0 = off. Returns the payload. Never retried."""
        payload = bed_temp_setting(target)
        self._send_once(payload)
        log.info("sent bed target %d C", target)
        return payload

    def set_speed(self, level: int) -> dict:
        """Set the running print's speed level (1..4, ``SPEED_LEVELS``). Returns the payload. Never retried."""
        payload = speed_setting(level)
        self._send_once(payload)
        log.info("sent print speed %d (%s)", level, SPEED_LEVELS[level])
        return payload

    def pause(self) -> None:
        """Pause the running print. ``PrinterNotConnected`` when nothing was sent."""
        self._send_once(PAUSE_PRINT)
        log.info("sent pause")

    def resume(self) -> None:
        """Resume a paused print. Called on the owner's press on the Resume button, and by the
        service's auto resume of a pause that is neither the owner's nor an emergency.

        ``PrinterNotConnected`` when nothing was sent.
        """
        self._send_once(RESUME_PRINT)
        log.info("sent resume")

    def stop_print(self) -> None:
        """Stop (cancel) the current print. ``PrinterNotConnected`` when nothing was sent.

        Not ``stop()``: that closes this link at service shutdown.
        """
        self._send_once(STOP_PRINT)
        log.info("sent stop")

    # --- internals ---------------------------------------------------------

    def _send_once(self, payload: dict) -> None:
        if not self._publish(payload):
            raise PrinterNotConnected("printer link is not connected, nothing was sent")

    def _publish(self, payload: dict) -> bool:
        """Publish an allowed payload. False when the link is not verified or paho refuses it."""
        if not _is_allowed(payload, self._profile):
            raise ValueError(
                "only the read commands, a valid tray setting, project_file, pause, resume, stop, AMS drying,"
                " the bed target and the speed level may be sent"
            )
        if not self._verified:
            log.debug("printer link not verified, request dropped")
            return False
        info = self._client.publish(self._request_topic, json.dumps(payload), qos=0)
        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def _emit(self, status: LinkStatus) -> None:
        try:
            self._on_status(status)
        except Exception:
            log.exception("link status handler failed")

    def _attempt(self) -> None:
        if self._stopped:
            return
        self._emit(LinkStatus.CONNECTING)
        try:
            self._client.loop_stop()  # the previous network thread, if any, has ended
            self._client.connect(self._host, PORT, keepalive=KEEPALIVE_S)
            self._client.loop_start()
        except Exception as exc:  # OSError (TLS, peer identity) and anything else, e.g. a bad host
            self._quiet.warning(
                "connect",
                "printer connection failed: %s: %s",
                type(exc).__name__,
                redact(str(exc), self._secret_values),
            )
            self._emit(LinkStatus.DISCONNECTED)
            self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        with self._lock:
            if self._stopped:
                return
            delay = self._delay
            self._delay = min(delay * 2, BACKOFF_MAX_S)
        self._quiet.info("reconnect", "reconnecting to the printer in %.0f s", delay)
        self._schedule(delay, self._attempt)

    def _peer_ok(self, client: Any) -> bool:
        try:
            _verify_peer(client.socket(), self._tls_mode, self._serial, self._pin)
        except Exception:  # unreadable certificate counts as a mismatch
            return False
        return True

    def _handle_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            if reason_code.value in _AUTH_FAILURE_CODES:
                log.error("printer rejected the access code (%s), not reconnecting", reason_code)
                with self._lock:
                    self._stopped = True
                self._emit(LinkStatus.AUTH_FAILED)
                client.loop_stop()
                client.disconnect()
                return
            log.warning("printer refused the connection: %s", reason_code)
            client.disconnect()
            return
        if not self._peer_ok(client):
            log.error("printer certificate does not match the configured printer, disconnecting")
            client.disconnect()
            return
        with self._lock:
            self._verified = True
            self._delay = BACKOFF_START_S
        for key in ("connect", "reconnect", "lost"):
            self._quiet.reset(key)
        self._emit(LinkStatus.CONNECTED)
        client.subscribe(self._report_topic)
        for payload in READ_COMMANDS:
            self._publish(payload)

    def _handle_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        with self._lock:
            self._verified = False
            stopped = self._stopped
        if stopped:
            return
        self._quiet.warning("lost", "printer link lost: %s", reason_code)
        self._emit(LinkStatus.DISCONNECTED)
        self._schedule_reconnect()

    def _handle_message(self, client, userdata, msg) -> None:
        if not self._verified:
            return
        try:
            report = json.loads(msg.payload)
        except ValueError:  # JSONDecodeError and UnicodeDecodeError
            report = None
        if not isinstance(report, dict):
            log.warning("skipping malformed printer report (%d bytes)", len(msg.payload))
            return
        try:
            self._on_report(report)
        except Exception:
            log.exception("printer report handler failed")
