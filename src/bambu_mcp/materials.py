"""Filament materials the tab can give a spool (design 2026-11-28, 16.3).

Bambu Studio's generic presets, with the values ``load_spool`` sends to the AMS (Studio
02.08.02.61), plus the presets already on the owner's spools. Nothing else: the AMS never gets a
free-form material. The stored preset name gets the printer profile's own suffix, so no printer
model is named here.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from bambu_mcp.catalogue import Catalogue
from bambu_mcp.printer.link import TRAY_TYPES
from bambu_mcp.store.models import Spool
from bambu_profiles import DryingRange, PrinterProfile


@dataclass(frozen=True)
class Material:
    key: str  # the Studio base name ("Generic PETG"), or an owner preset's full name
    label: str  # shown in the tab
    tray_type: str  # the AMS type, one of TRAY_TYPES
    tray_info_idx: str
    nozzle_min: int
    nozzle_max: int
    full_name: bool = False  # the key is already a whole preset name (an owner's preset)


BUILT_IN: tuple[Material, ...] = (
    Material("Generic PLA", "PLA", "PLA", "GFL99", 190, 240),
    Material("Generic PLA Silk", "PLA Silk", "PLA", "GFL96", 190, 240),
    Material("Generic PLA High Speed", "PLA HS", "PLA", "GFL95", 190, 240),
    Material("Generic PLA-CF", "PLA-CF", "PLA-CF", "GFL98", 190, 240),
    Material("Generic PETG", "PETG", "PETG", "GFG99", 220, 270),
    Material("Generic PETG HF", "PETG HF", "PETG", "GFG96", 220, 270),
    Material("Generic PETG-CF", "PETG-CF", "PETG-CF", "GFG98", 240, 270),
    Material("Generic ABS", "ABS", "ABS", "GFB99", 240, 280),
    Material("Generic ASA", "ASA", "ASA", "GFB98", 240, 280),
    Material("Generic PA", "PA", "PA", "GFN99", 240, 280),
    Material("Generic PC", "PC", "PC", "GFC99", 260, 290),
    Material("Generic TPU", "TPU", "TPU", "GFU99", 200, 250),
    Material("Generic PVA", "PVA", "PVA", "GFS99", 190, 240),
)


def preset_suffix(profile: PrinterProfile) -> str:
    """The text from " @" on of the profile's first filament preset (" @BBL P2S"), "" without one."""
    first = profile.filaments[0] if profile.filaments else ""
    at = first.find(" @")
    return first[at:] if at >= 0 else ""


def preset_name(material: Material, profile: PrinterProfile) -> str:
    return material.key if material.full_name else material.key + preset_suffix(profile)


def materials(profile: PrinterProfile, spools: Iterable[Spool]) -> list[Material]:
    """The built-in table, then each complete preset on the owner's spools the table lacks."""
    known = {preset_name(m, profile) for m in BUILT_IN}
    out = list(BUILT_IN)
    for s in spools:
        preset = (s.filament_preset or "").strip()
        tray_type = (s.material or "").strip().upper()
        if (not preset or preset in known or tray_type not in TRAY_TYPES or not s.tray_info_idx
                or s.nozzle_temp_min is None or s.nozzle_temp_max is None):
            continue
        known.add(preset)
        out.append(Material(preset, preset.split(" @")[0], tray_type, s.tray_info_idx,
                            s.nozzle_temp_min, s.nozzle_temp_max, full_name=True))
    return out


def material_of(key: str, profile: PrinterProfile, spools: Iterable[Spool]) -> Material:
    """The material with this key, KeyError when the list has none."""
    for m in materials(profile, spools):
        if m.key == key:
            return m
    raise KeyError(key)


def material_key(spool: Spool, profile: PrinterProfile) -> str | None:
    """The list key of a spool's preset: a built-in's base name, else the preset itself."""
    preset = (spool.filament_preset or "").strip()
    if not preset:
        return None
    return next((m.key for m in BUILT_IN if preset_name(m, profile) == preset), preset)


@dataclass(frozen=True)
class DryPreset:
    """Bambu Studio's AMS 2 Pro drying values for a type (design 2026-11-28, 17.2)."""

    type: str
    temp: int  # degrees C
    hours: int
    cooling: int  # cooling_temp, at least 45 (the printer ignores a lower one)


DRY_PRESETS: dict[str, DryPreset] = {
    "PLA": DryPreset("PLA", 45, 12, 45),
    "PETG": DryPreset("PETG", 65, 12, 55),
    "ABS": DryPreset("ABS", 65, 12, 75),
    "ASA": DryPreset("ASA", 65, 12, 85),
    "TPU": DryPreset("TPU", 65, 12, 45),  # Studio says 40, below what the printer takes
    "PA": DryPreset("PA", 65, 12, 150),
    "PC": DryPreset("PC", 65, 12, 90),
}
_DRY_BASE = {"PLA-CF": "PLA", "PLA-S": "PLA", "PVA": "PLA", "PETG-CF": "PETG"}


def dry_preset(spools: Iterable[Spool | str]) -> DryPreset:
    """The preset safe for every spool (or AMS type) given: the lowest temperature among them, PLA for none."""
    found = []
    for s in spools:
        kind = (s if isinstance(s, str) else s.material or "").strip().upper()
        preset = DRY_PRESETS.get(_DRY_BASE.get(kind, kind))
        if preset is not None:
            found.append(preset)
    return min(found, key=lambda p: (p.temp, p.type), default=DRY_PRESETS["PLA"])


def dry_settings(spools: Iterable[Spool | str], catalogue: Catalogue, rng: DryingRange) -> tuple[DryPreset, int, int]:
    """The preset (AMS type and cooling) plus the temperature and hours to dry these spools with.

    Temperature: the lowest ``dry_c`` among the spools whose catalogue line has one and the material
    presets of all the others (safe for every spool). Hours: the longest ``dry_h`` among those lines,
    else the preset's. Both clamped to the profile's range. No line with drying values: the preset as before."""
    items = list(spools)
    preset = dry_preset(items)
    temps: list[float] = []
    hours: list[float] = []
    linked = False  # some line gave a temperature
    for s in items:
        line = catalogue.lines.get(s.line_id) if not isinstance(s, str) and s.line_id else None
        if line is not None and line.dry_c is not None:
            temps.append(line.dry_c)
            linked = True
        elif _has_preset(s):
            temps.append(dry_preset([s]).temp)
        if line is not None and line.dry_h is not None:
            hours.append(line.dry_h)
    temp = min(temps) if linked else preset.temp
    hrs = max(hours) if hours else preset.hours
    return (preset, min(max(round(temp), rng.temp_min), rng.temp_max), min(max(math.ceil(hrs), 1), rng.hours_max))


def _has_preset(spool: Spool | str) -> bool:
    kind = (spool if isinstance(spool, str) else spool.material or "").strip().upper()
    return _DRY_BASE.get(kind, kind) in DRY_PRESETS
