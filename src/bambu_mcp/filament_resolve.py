"""Filament preset of a linked spool: base preset plus layered values (filament KB stage 2).

``resolve`` turns a spool linked to a catalogue line and the calibrations the caller passes into
the generated preset: the Studio base it inherits, each value with the layer it comes from, the
BMCP preset name and Russian notes for the proposal. Layers (planner's call 3), lowest first: base
preset < verified catalogue values < line < colour < batch < spool calibration. Pure: no store or
network access here.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

from bambu_mcp.catalogue import Catalogue, Line
from bambu_mcp.materials import BUILT_IN, preset_suffix
from bambu_mcp.store.models import Calibration, Spool
from bambu_profiles import PrinterProfile
from bambu_profiles.filament_keys import FilamentKeyError, check_values

SCOPES: tuple[str, ...] = ("line", "colour", "batch", "spool")  # lowest first
NOZZLE_TYPE = "standard"
CATALOGUE_SOURCE = "каталог"
UNKNOWN_BASES_NOTE = "ПК ещё не сообщил свои пресеты, база может смениться на Generic"
_BATCH_DROP = re.compile(r"[^A-Za-z0-9._-]+")
_UNSAFE = re.compile(r'[<>:"/\\|?*]')  # not allowed in a Windows file name (Task 7 export)
BATCH_TOKEN_MAX = 24


def batch_token(batch: str) -> str:
    """The batch text reduced to file-name-safe characters (ruling R4). When that changed,
    truncated or emptied the text, 6 hex of its sha1 follow, so different batches stay apart."""
    token = _BATCH_DROP.sub("-", batch).strip("-")[:BATCH_TOKEN_MAX].strip("-")
    if token == batch:
        return token
    digest = hashlib.sha1(batch.encode("utf-8")).hexdigest()[:6]
    return f"{token}-{digest}" if token else digest


@dataclass(frozen=True)
class Value:
    value: float | int
    layer: str  # catalogue | line | colour | batch | spool
    source: str  # "каталог" or "калибровка DD.MM, <test>"


@dataclass(frozen=True)
class Resolution:
    preset_name: str
    base: str  # the base preset to slice with (full name, with the profile suffix)
    base_fallback: str | None  # the vendor base it replaces when that one is missing, else None
    values: dict[str, Value]  # only values over the base, the base's own stay in the base
    notes_ru: tuple[str, ...]

    def overrides(self) -> dict[str, float | int]:
        return {k: v.value for k, v in self.values.items()}


def _generic(key: str, suffix: str) -> str:
    return key + suffix


def fallback_base(line: Line, suffix: str) -> str:
    """The Generic preset standing in for a line's missing vendor base (planner's call 2)."""
    material = line.material.upper()
    tags = {t.lower() for t in line.tags}
    # Tag rules first: a silk or hs line keeps its kind even when its idx is a plain Generic one.
    if material == "PLA" and "silk" in tags:
        return _generic("Generic PLA Silk", suffix)
    if material == "PLA" and "hs" in tags:
        return _generic("Generic PLA High Speed", suffix)
    if material == "PETG" and "hs" in tags:
        return _generic("Generic PETG HF", suffix)
    if line.tray_info_idx:
        same = next((m for m in BUILT_IN if m.tray_info_idx == line.tray_info_idx), None)
        if same is not None:
            return _generic(same.key, suffix)
    keys = {m.key for m in BUILT_IN}
    for candidate in (material, material.split("-")[0]):
        if f"Generic {candidate}" in keys:
            return _generic(f"Generic {candidate}", suffix)
    raise ValueError(f"no Generic preset for material {line.material!r} of line {line.id}")


def _short_model(profile: PrinterProfile) -> str:
    return profile.model_name.removeprefix("Bambu Lab ").strip()


def _plain(preset: str) -> str:
    return preset.split(" @")[0]


def _base(line: Line, suffix: str, model: str, available: frozenset[str] | None) -> tuple[str, str | None, str | None]:
    """(base, replaced vendor base, note)."""
    if line.base_preset is None:
        base = fallback_base(line, suffix)
        return base, None, f"в каталоге нет базового пресета, беру {_plain(base)}"
    vendor = line.base_preset + suffix
    if available is None:  # the slice-agent may still swap a missing vendor base for a Generic one
        return vendor, None, None if vendor.startswith("Generic ") else UNKNOWN_BASES_NOTE
    if vendor in available:
        return vendor, None, None
    base = fallback_base(line, suffix)
    if base == vendor:
        return vendor, None, None
    return base, vendor, f"базового пресета {line.brand} для {model} нет, беру {_plain(base)}"


def _scope_key(scope: str, spool: Spool) -> str | None:
    if scope == "line":
        return ""
    if scope == "colour":
        return spool.colour_slug or None
    if scope == "batch":
        return spool.batch or None
    return str(spool.id) if spool.id else None  # a line probe (resolve_line) has no spool layer


def _source(c: Calibration) -> str:
    return f"калибровка {c.measured_on.strftime('%d.%m')}, {c.test}"


def _catalogue_values(line: Line) -> dict[str, float | int]:
    out: dict[str, float | int] = {}
    if line.nozzle_c is not None:
        out["nozzle_temperature_range_low"] = line.nozzle_c[0]
        out["nozzle_temperature_range_high"] = line.nozzle_c[1]
    if line.density is not None:
        out["filament_density"] = line.density
    return out


def catalogue_reference(line: Line) -> dict[str, float | int]:
    """The catalogue values of an unverified line, shown as reference only: they never reach a
    preset (spec section 3). Empty for a verified line, whose values are the catalogue layer."""
    return {} if line.verified else _catalogue_values(line)


def resolve(
    spool: Spool,
    catalogue: Catalogue,
    calibrations: Sequence[Calibration],
    profile: PrinterProfile,
    nozzle: str,
    available_bases: frozenset[str] | None,
) -> Resolution | None:
    """The preset of a linked spool for this printer and nozzle, None for an unlinked spool or an
    unknown line. ``available_bases=None``: the slice-agent can't say, the vendor base is used with
    a note that it may change. ValueError naming the calibration, or the catalogue line for its
    verified values, when stored values fail the registry."""
    if not spool.line_id:
        return None
    try:
        line = catalogue.get(spool.line_id)
    except KeyError:
        return None
    suffix = preset_suffix(profile)
    model = _short_model(profile)
    notes: list[str] = []

    base, replaced, note = _base(line, suffix, model, available_bases)
    if note:
        notes.append(note)

    values: dict[str, Value] = {}
    if line.verified:
        try:
            checked_catalogue = check_values(_catalogue_values(line))
        except FilamentKeyError as e:
            raise ValueError(f"catalogue line {line.id}: {e}") from e
        for name, v in checked_catalogue.items():
            values[name] = Value(v, "catalogue", CATALOGUE_SOURCE)

    relevant = [
        c for c in calibrations
        if c.active and c.line_id == line.id and c.printer_profile == profile.name
        and c.nozzle_diameter == nozzle and c.nozzle_type == NOZZLE_TYPE
    ]
    applied: set[str] = set()
    for scope in SCOPES:
        key = _scope_key(scope, spool)
        if key is None:
            continue
        for c in sorted((c for c in relevant if c.scope == scope and c.scope_key == key),
                        key=lambda c: (c.created_at, c.id)):
            try:
                checked = check_values(c.values)
            except FilamentKeyError as e:
                raise ValueError(f"calibration {c.id}: {e}") from e
            for name, v in checked.items():
                values[name] = Value(v, scope, _source(c))
            applied.add(scope)

    if not applied:
        notes.append(f"калибровки для сопла {nozzle} нет")
    if not spool.colour_slug and any(c.scope == "colour" for c in relevant):
        notes.append("у катушки не задан цвет, калибровки цвета не применены")

    parts = ["BMCP", line.brand, line.name]
    if spool.colour_slug:
        parts.append(spool.colour_slug)
    if "batch" in applied:
        parts.append(f"b-{batch_token(spool.batch or '')}")
    if "spool" in applied:
        parts.append(f"#{spool.id}")
    parts.append(f"@{model} {nozzle}")
    return Resolution(_UNSAFE.sub("-", " ".join(parts)), base, replaced, values, tuple(notes))


def resolve_line(
    line_id: str,
    catalogue: Catalogue,
    calibrations: Sequence[Calibration],
    profile: PrinterProfile,
    nozzle: str,
    available_bases: frozenset[str] | None,
    colour_slug: str | None = None,
    batch: str | None = None,
) -> Resolution | None:
    """``resolve`` for a line, optionally one colour and batch of it, without a spool: what a new
    spool of it would get (no spool layer). None for an unknown line."""
    probe = Spool(
        id=0, brand="", material="", color_name="", color_hex="", filament_preset=None, price_uah=0.0,
        net_g=1.0, remaining_g=0.0, active=True, line_id=line_id, batch=batch, colour_slug=colour_slug,
    )
    return resolve(probe, catalogue, calibrations, profile, nozzle, available_bases)
