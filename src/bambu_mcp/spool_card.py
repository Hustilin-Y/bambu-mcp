"""The tab's spool card, its badges and the catalogue lines (print tab v2 step 3, design 3).

Read only, and never wakes the PC: ``resolve`` gets the bases the slice-agent last reported
(``service.known_bases()``, None when not known). A card never fails on the knowledge base: an
unknown line or stored values the registry refuses become a Russian note in ``print_as``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from bambu_mcp.catalogue import Catalogue, Line, effective_hygroscopic
from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.config import Settings
from bambu_mcp.filament_resolve import SCOPES, Resolution, resolve
from bambu_mcp.service import default_plate_type, dry_due_days
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Calibration, Spool, Weighing

log = logging.getLogger(__name__)

BADGE_LABELS = {
    "low": "мало", "dry_due": "пора сушить", "no_calibration": "нет калибровки", "no_line": "без линейки",
}
WEIGHINGS_SHOWN = 10
PLATE_KEYS = {  # bed type -> the filament preset's bed temperature key (Bambu Studio)
    "Textured PEI Plate": "textured_plate_temp",
    "Cool Plate": "cool_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Smooth PEI Plate": "hot_plate_temp",
}
PLATE_ROW = "plate"  # stands for the default plate's key in ROWS
ROWS = (  # «Печатать будет так», always shown in this order
    ("filament_flow_ratio", "поток"),
    ("pressure_advance", "K"),
    ("nozzle_temperature", "сопло"),
    (PLATE_ROW, "стол"),
    ("filament_retraction_length", "ретракт"),
    ("filament_max_volumetric_speed", "макс. расход"),
)
EXTRA_LABELS = {  # other overridden keys, shown after ROWS
    "nozzle_temperature_initial_layer": "сопло, первый слой",
    "nozzle_temperature_range_low": "сопло от",
    "nozzle_temperature_range_high": "сопло до",
    "filament_retraction_speed": "скорость ретракта",
    "fan_min_speed": "обдув мин.",
    "fan_max_speed": "обдув макс.",
    "overhang_fan_speed": "обдув нависаний",
    "filament_density": "плотность",
    "slow_down_layer_time": "мин. время слоя",
}
NO_NOZZLE = "принтер ещё не сообщил сопло"
BAD_VALUES = ("сохранённые значения не прошли проверку, пресет не собрать. "
              "Исправь калибровку через ассистента")
REFERENCE_LABEL = "справка, не применяется"


def today_for(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.timezone)).date()


def current_nozzle(service: Any, settings: Settings) -> str | None:
    """The installed nozzle as a machine preset key ("0.4"), None when unreported or unknown to the
    profile. The same source as the MCP calibration tools: the printer's reported diameter."""
    value = getattr(service.state, "nozzle_diameter", None)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    nozzle = f"{value:g}"
    return nozzle if nozzle in settings.profile.machine_presets else None


def known_bases(service: Any) -> frozenset[str] | None:
    bases = getattr(service, "known_bases", None)
    return bases() if callable(bases) else None


def _low(spool: Spool, settings: Settings) -> bool:
    """The low-stock notice's rule: at or under the spool's threshold, else the default, 0 is off."""
    limit = spool.low_stock_g if spool.low_stock_g is not None else settings.low_stock_g
    return limit > 0 and spool.remaining_g <= limit


def _calibrated(spool: Spool, catalogue: Catalogue, calibrations: Sequence[Calibration], settings: Settings,
                nozzle: str) -> bool:
    try:
        r = resolve(spool, catalogue, calibrations, settings.profile, nozzle, None)
    except ValueError:  # stored values the registry refuses: nothing of them is applied
        return False
    return r is not None and any(v.layer in SCOPES for v in r.values.values())


def badges(spool: Spool, catalogue: Catalogue, calibrations: Sequence[Calibration], settings: Settings,
           nozzle: str | None, today: date) -> list[str]:
    """The spool's badges in BADGE_LABELS order, none for a retired spool. A spool whose line the
    catalogue no longer has counts as unlinked. ``no_calibration`` needs a known nozzle."""
    if not spool.active:
        return []
    line = catalogue.lines.get(spool.line_id) if spool.line_id else None
    out = []
    if _low(spool, settings):
        out.append("low")
    if dry_due_days(spool, line, settings, today)[0]:
        out.append("dry_due")
    if line is not None and nozzle is not None and not _calibrated(spool, catalogue, calibrations, settings, nozzle):
        out.append("no_calibration")
    if line is None:
        out.append("no_line")
    return out


class BadgeReader:
    """Badges of many spools with the catalogue, calibrations, nozzle and date read once."""

    def __init__(self, store: Store, settings: Settings, service: Any) -> None:
        self.catalogue = catalogue_for(store)
        self.calibrations = store.calibrations()
        self.settings = settings
        self.nozzle = current_nozzle(service, settings)
        self.today = today_for(settings)

    def __call__(self, spool: Spool) -> list[str]:
        return badges(spool, self.catalogue, self.calibrations, self.settings, self.nozzle, self.today)


def _plate_key(store: Store, settings: Settings) -> str:
    return PLATE_KEYS.get(default_plate_type(store, settings.profile), "hot_plate_temp")


def _rows(r: Resolution, plate_key: str) -> list[dict[str, Any]]:
    base = f"базовый пресет {r.base.split(' @')[0]}"
    rows = []
    for key, label in ROWS:
        key = plate_key if key == PLATE_ROW else key
        v = r.values.get(key)
        rows.append({"key": key, "label": label, "source": base} if v is None else
                    {"key": key, "label": label, "value": v.value, "source": v.source, "layer": v.layer})
    shown = {row["key"] for row in rows}
    for key, v in r.values.items():
        if key not in shown:
            rows.append({"key": key, "label": EXTRA_LABELS.get(key, key), "value": v.value, "source": v.source,
                         "layer": v.layer})
    return rows


def print_as(spool: Spool, store: Store, settings: Settings, service: Any, catalogue: Catalogue,
             calibrations: Sequence[Calibration]) -> dict[str, Any]:
    """«Печатать будет так»: the preset a slice would use now, each shown key with its source."""
    nozzle = current_nozzle(service, settings)
    manual = {"preset": spool.filament_preset, "base": None, "nozzle": nozzle, "manual": True, "rows": [],
              "notes": []}
    if not spool.line_id:
        return manual
    if spool.line_id not in catalogue.lines:
        return {**manual, "notes": [f"линейка {spool.line_id} не найдена"]}
    empty = {"preset": None, "base": None, "nozzle": nozzle, "manual": False, "rows": []}
    if nozzle is None:
        return {**empty, "notes": [NO_NOZZLE]}
    try:
        r = resolve(spool, catalogue, calibrations, settings.profile, nozzle, known_bases(service))
    except ValueError as exc:
        log.warning("spool card %d: %s", spool.id, exc)
        return {**empty, "notes": [BAD_VALUES]}
    assert r is not None  # linked to a known line
    return {"preset": r.preset_name, "base": r.base, "nozzle": nozzle, "manual": False,
            "rows": _rows(r, _plate_key(store, settings)), "notes": list(r.notes_ru)}


def _maker(line: Line) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if line.nozzle_c is not None:
        out["nozzle_c"] = list(line.nozzle_c)
    if line.bed_c is not None:
        out["bed_c"] = list(line.bed_c)
    if line.density is not None:
        out["density"] = line.density
    return out


def line_entry(line: Line) -> dict[str, Any]:
    """One catalogue line in full for the tab. An unverified line's maker values go under
    ``reference`` only (never applied to a preset), a verified line's under ``values``."""
    maker = _maker(line)
    return {
        "id": line.id, "brand": line.brand, "name": line.name, "material": line.material, "tags": list(line.tags),
        "local": line.local, "verified": line.verified, "researched": line.researched,
        "diameter_mm": line.diameter_mm, "base_preset": line.base_preset,
        "values": maker if line.verified else {},
        "reference": {} if line.verified else maker, "reference_label": REFERENCE_LABEL,
        "drying": {"c": line.dry_c, "h": line.dry_h} if line.dry_c is not None or line.dry_h is not None else None,
        "hygroscopic": effective_hygroscopic(line),
        "spools": [{"kind": k.kind, "net_g": k.net_g, "tare_g": k.tare_g, "tare_source": k.tare_source}
                   for k in line.spools],
        "tips": list(line.tips), "sources": list(line.sources),
    }


def lines_list(catalogue: Catalogue) -> dict[str, Any]:
    """The compact list for the line picker, by brand and name."""
    lines = sorted(catalogue.lines.values(), key=lambda x: (x.brand.lower(), x.name.lower(), x.id))
    return {"lines": [{"id": x.id, "brand": x.brand, "name": x.name, "material": x.material, "tags": list(x.tags),
                       "local": x.local} for x in lines]}


def _weighing(w: Weighing, settings: Settings) -> dict[str, Any]:
    return {"at": w.at.isoformat(), "date": w.at.astimezone(ZoneInfo(settings.timezone)).date().isoformat(),
            "gross_g": w.gross_g, "remaining_g": round(w.remaining_g, 1), "drift_g": round(w.drift_g, 1)}


def kb_fields(spool: Spool, settings: Settings) -> dict[str, Any]:
    """The spool's knowledge-base fields beyond its list entry."""
    return {"spool_kind": spool.spool_kind, "batch": spool.batch, "colour_slug": spool.colour_slug,
            "seller": spool.seller, "bought_on": spool.bought_on, "low_stock_g": spool.low_stock_g,
            "low_stock_default": settings.low_stock_g, "filament_preset": spool.filament_preset}


def card(spool: Spool, store: Store, settings: Settings, service: Any) -> dict[str, Any]:
    """The spool card: every field, «Печатать будет так», the line summary and the last weighings."""
    from bambu_mcp.app_spools import spool_entry  # app_spools serves the card: imported here, not at the top
    from bambu_mcp.materials import materials

    reader = BadgeReader(store, settings, service)
    entry = spool_entry(spool, store.spool_slots(spool.id), settings,
                        materials(settings.profile, store.spools(active_only=False)), reader.catalogue,
                        badges=reader(spool))
    line = reader.catalogue.lines.get(spool.line_id) if spool.line_id else None
    return {
        "spool": {**entry, **kb_fields(spool, settings)},
        "print_as": print_as(spool, store, settings, service, reader.catalogue, reader.calibrations),
        "line": line_entry(line) if line is not None else None,
        "weighings": [_weighing(w, settings) for w in store.weighings(spool.id, WEIGHINGS_SHOWN)],
    }
