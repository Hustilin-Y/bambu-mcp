"""The tab's spool card, its badges and the catalogue lines (print tab v2 step 3, design 3).

Read only, and never wakes the PC: ``resolve`` gets the bases the slice-agent last reported
(``service.known_bases()``, None when not known). A card never fails on the knowledge base: an
unknown line or stored values the registry refuses become a Russian note in ``print_as``. Badges
are decoration: a broken knowledge base gives no badges (logged), never a failed snapshot or list.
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
from bambu_mcp.materials import Material, material_key, materials
from bambu_mcp.messages import value_word
from bambu_mcp.prices.track import PriceIndex
from bambu_mcp.proposal import slot_number
from bambu_mcp.service import default_plate_type, dry_due_days
from bambu_mcp.spool_lines import effective_tare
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
# Other overridden keys, shown after ROWS: the word of messages.value_word (one table) and what tells keys that
# share a word apart. A key with no word shows OTHER_KEY, never the raw English key.
PLATE_WORDS = {"textured": "текстурный", "cool": "холодный", "eng": "инженерный", "hot": "высокотемпературный"}
QUALIFIERS = (  # (key suffix, words after the label)
    ("_initial_layer", "первый слой"),
    ("_range_low", "от"),
    ("_range_high", "до"),
    ("_retraction_speed", "скорость"),
    ("fan_min_speed", "мин."),
    ("fan_max_speed", "макс."),
    ("overhang_fan_speed", "нависания"),
)
OTHER_KEY = "другой параметр пресета"


def row_label(key: str) -> str:
    """The Russian label of an extra «Печатать будет так» row."""
    word = value_word(key)
    if word is None:
        return OTHER_KEY
    parts = [word]
    plate = key.split("_plate_temp")[0] if "_plate_temp" in key else None
    if plate in PLATE_WORDS:
        parts.append(PLATE_WORDS[plate])
    parts += [words for suffix, words in QUALIFIERS if key.endswith(suffix)]
    return ", ".join(parts)
NO_NOZZLE = "принтер ещё не сообщил сопло"
KB_BROKEN = "база филаментов сейчас не читается, подробности в журнале сервиса"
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
    """Badges of many spools with the catalogue, calibrations, nozzle and date read once, on the
    first spool asked about (an empty AMS reads nothing). Never raises: when the knowledge base can't
    be read, or one spool's badges fail, that gives ``[]`` and a logged exception."""

    def __init__(self, store: Store, settings: Settings, service: Any) -> None:
        self._store, self._service, self.settings = store, service, settings
        self._loaded = False
        self.catalogue: Catalogue | None = None
        self.calibrations: Sequence[Calibration] = ()
        self.nozzle: str | None = None
        self.today: date | None = None

    def loaded_catalogue(self) -> Catalogue | None:
        """The catalogue with the store's local lines, None when the knowledge base can't be read."""
        if not self._loaded:
            self._loaded = True
            try:
                catalogue, calibrations = catalogue_for(self._store), self._store.calibrations()
                self.nozzle = current_nozzle(self._service, self.settings)
                self.today = today_for(self.settings)
            except Exception:
                log.exception("spool badges: the knowledge base could not be read, no badges")
            else:
                self.catalogue, self.calibrations = catalogue, calibrations
        return self.catalogue

    def __call__(self, spool: Spool) -> list[str]:
        catalogue = self.loaded_catalogue()
        if catalogue is None or self.today is None:
            return []
        try:
            return badges(spool, catalogue, self.calibrations, self.settings, self.nozzle, self.today)
        except Exception:
            log.exception("spool badges: spool %d failed, shown without badges", spool.id)
            return []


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
            rows.append({"key": key, "label": row_label(key), "value": v.value, "source": v.source,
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
    if r is None:  # the line went away between the check and resolve
        return {**manual, "notes": [f"линейка {spool.line_id} не найдена"]}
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


def _kb_blocks(spool: Spool, store: Store, settings: Settings, service: Any,
               reader: BadgeReader) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """(print_as, line summary). A knowledge base that can't be read gives the manual shape with a
    Russian note and no summary: the card still opens."""
    broken = {"preset": spool.filament_preset, "base": None, "nozzle": None, "manual": True, "rows": [],
              "notes": [KB_BROKEN]}
    catalogue = reader.loaded_catalogue()
    if catalogue is None:
        return broken, None
    try:
        line = catalogue.lines.get(spool.line_id) if spool.line_id else None
        return (print_as(spool, store, settings, service, catalogue, reader.calibrations),
                line_entry(line) if line is not None else None)
    except Exception:
        log.exception("spool card %d: the knowledge-base blocks failed", spool.id)
        return broken, None


def card(spool: Spool, store: Store, settings: Settings, service: Any) -> dict[str, Any]:
    """The spool card: every field, «Печатать будет так», the line summary and the last weighings."""
    reader = BadgeReader(store, settings, service)
    prices = PriceIndex(store, reader.loaded_catalogue())
    entry = spool_entry(spool, store.spool_slots(spool.id), settings,
                        materials(settings.profile, store.spools(active_only=False)), reader.loaded_catalogue(),
                        badges=reader(spool), cheaper_pct=prices.cheaper_pct(spool))
    shown, line = _kb_blocks(spool, store, settings, service, reader)
    return {
        "spool": {**entry, **kb_fields(spool, settings)},
        "print_as": shown,
        "line": line,
        "weighings": [_weighing(w, settings) for w in store.weighings(spool.id, WEIGHINGS_SHOWN)],
        "prices": prices.card(spool),
    }


def spool_entry(spool: Spool, slots: list[tuple[int, int]], settings: Settings,
                listed: list[Material], catalogue: Catalogue | None = None,
                badges: list[str] | None = None, cheaper_pct: int | None = None) -> dict[str, Any]:
    """One spool as the tab lists it. ``catalogue`` None: only the spool's own tare. ``cheaper_pct``:
    how many percent a shop sells the line under what the spool cost per kg (``PriceIndex``)."""
    key = material_key(spool, settings.profile)
    label = next((m.label for m in listed if m.key == key), spool.material)
    numbers = sorted(slot_number(a, s) for a, s in slots)
    places = sorted(numbers, key=lambda n: (n == 0, n))  # every place it is in, the external one last
    tare = effective_tare(spool, catalogue) if catalogue is not None else (
        (spool.tare_g, spool.tare_source or "measured") if spool.tare_g is not None else None)
    return {
        "id": spool.id, "brand": spool.brand, "material": spool.material, "key": key, "label": label,
        "color_name": spool.color_name, "color_hex": spool.color_hex, "net_g": spool.net_g,
        "remaining_g": round(spool.remaining_g, 1), "price": round(spool.price_uah, 2),
        "currency": spool.currency, "active": spool.active, "slot": numbers[0] if numbers else None,
        "slots": places, "line_id": spool.line_id,
        "tare_g": tare[0] if tare else None, "tare_source": tare[1] if tare else None,
        "last_dried_on": spool.last_dried_on, "badges": badges if badges is not None else [],
        "cheaper_pct": cheaper_pct,
    }


# -- calibration history of a line (print tab v2 step 7, read-only) -----------------------------------------------

SCOPE_LABELS = {"line": "вся линейка", "colour": "цвет", "batch": "партия", "spool": "катушка"}
NOZZLE_TYPE_LABELS = {"standard": "обычное", "high-flow": "высокопоточное"}
ROW_LABELS = dict(ROWS)


def calibration_entry(c: Calibration, replaced_on: str | None) -> dict[str, Any]:
    """One calibration for the tab: what it covers, the nozzle, the values with Russian labels (ROWS order
    first), whether it is in force. replaced_on: the ISO date of the newer calibration of the same key."""
    order = [k for k, _ in ROWS]
    keys = sorted(c.values, key=lambda k: (order.index(k) if k in order else len(order), k))
    scope = SCOPE_LABELS.get(c.scope, c.scope)
    if c.scope == "spool":
        scope = f"катушка #{c.scope_key}"
    elif c.scope_key:
        scope = f"{scope} {c.scope_key}"
    return {
        "id": c.id, "scope": c.scope, "scope_key": c.scope_key, "scope_label": scope,
        "nozzle": f"{c.nozzle_diameter} мм, {NOZZLE_TYPE_LABELS.get(c.nozzle_type, c.nozzle_type)}",
        "nozzle_diameter": c.nozzle_diameter, "nozzle_type": c.nozzle_type,
        "printer_profile": c.printer_profile, "test": c.test, "measured_on": c.measured_on.isoformat(),
        "notes": c.notes, "active": c.active, "replaced_on": replaced_on,
        "rows": [{"key": k, "label": ROW_LABELS.get(k) or row_label(k), "value": c.values[k]} for k in keys],
    }


def calibration_history(calibrations: Sequence[Calibration]) -> list[dict[str, Any]]:
    """A line's calibrations, newest first as given, each inactive one with the date of the calibration that
    replaced it (same scope, key, printer and nozzle, newer), None when it was switched off by hand."""
    def key(c: Calibration) -> tuple:
        return (c.scope, c.scope_key, c.printer_profile, c.nozzle_diameter, c.nozzle_type)
    out = []
    for i, c in enumerate(calibrations):
        newer = next((n for n in reversed(calibrations[:i]) if key(n) == key(c)), None) if not c.active else None
        out.append(calibration_entry(c, newer.measured_on.isoformat() if newer else None))
    return out
