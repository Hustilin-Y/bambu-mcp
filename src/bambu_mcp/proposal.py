"""Slicer settings for a job, the AMS slot to print from, and its cost estimate.

Settings are slice-agent overrides (``slice_agent.runner.Overrides``): every dict
``resolve_settings`` returns passes ``Overrides.parse`` unchanged.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from bambu_mcp.config import Settings
from bambu_mcp.cost import CostBreakdown, CurrencyMismatch, full_cost, print_kwh
from bambu_mcp.manifest import FilamentInfo, Manifest
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY, Tray
from bambu_mcp.store.models import Amortization, Job, Spool, Tariff
from slice_agent.runner import Overrides

DEFAULT_NOZZLE = "0.4"
SLOTS_PER_AMS = 4
AMS_UNITS_MAX = 4
MAX_SLOT_NUMBER = AMS_UNITS_MAX * SLOTS_PER_AMS  # the owner's AMS slot numbers are 1..16 (P2S)
EXTERNAL_SLOT_NUMBER = 0  # the external spool holder
EXTERNAL_LABEL = "внешняя катушка"


def slot_words(number: int) -> dict[str, str]:
    """Russian phrases for the owner's slot ``number``: "nom" (слот 3), "in" (в слоте 3),
    "to" (к слоту 3); for the external spool "внешняя катушка", "на внешней катушке", ..."""
    if number == EXTERNAL_SLOT_NUMBER:
        return {"nom": EXTERNAL_LABEL, "in": "на внешней катушке", "to": "к внешней катушке"}
    return {"nom": f"слот {number}", "in": f"в слоте {number}", "to": f"к слоту {number}"}

# Overrides on top of the slice-agent process set of the same name. The owner may edit them.
NAMED_SETS: dict[str, dict[str, object]] = {
    "standard": {},
    "strong": {"wall_loops": 4, "sparse_infill_density": 25},
    "draft": {"sparse_infill_density": 10, "layer_height": 0.28},
}

# Manifest hint -> override key, for hints whose value passes through unchanged.
_DIRECT_HINTS = {
    "walls": "wall_loops",
    "infill_pct": "sparse_infill_density",
    "infill_pattern": "sparse_infill_pattern",
}
SUPPORT_TYPES = {"tree": "tree(auto)", "normal": "normal(auto)"}
BRIM_TYPES = {"none": "no_brim", "auto": "auto_brim", "outer": "outer_only"}


def hint_overrides(hints: Mapping, checks: Mapping | None = None) -> dict[str, object]:
    """Manifest hints as overrides. Supports are on by default only when the checks suggest them."""
    out: dict[str, object] = {}
    for hint, key in _DIRECT_HINTS.items():
        if hint in hints:
            out[key] = hints[hint]
    if "brim" in hints:
        out["brim_type"] = BRIM_TYPES[hints["brim"]]
    supports = hints.get("supports", "auto")
    if supports == "none":
        out["enable_support"] = False
    elif supports == "auto":
        # The support type stays with the named set or the process preset.
        out["enable_support"] = bool((checks or {}).get("supports_suggested"))
    else:
        out["enable_support"] = True
        out["support_type"] = SUPPORT_TYPES[supports]
    return out


def _valid_entries(settings: Mapping | None, nozzle: str) -> dict[str, object]:
    """Entries of a stored settings dict that still pass the whitelist; the rest is dropped."""
    out: dict[str, object] = {}
    for key, value in (settings or {}).items():
        try:
            Overrides.parse({key: value}, nozzle)
        except ValueError:
            continue
        out[key] = value
    return out


def layer_lock(manifest: Manifest) -> dict[str, object]:
    """{"layer_height": the CAD part's layer} when its geometry needs that layer, else {}."""
    if manifest.layer_locked and manifest.layer_mm is not None:
        return {"layer_height": manifest.layer_mm}
    return {}


def resolve_settings(
    explicit: Mapping,
    last_job: Mapping | None,
    hints: Mapping,
    named_set: str,
    *,
    goal_base: Mapping | None = None,
    variant: Mapping | None = None,
    checks: Mapping | None = None,
    nozzle: str = DEFAULT_NOZZLE,
    locked: Mapping | None = None,
) -> dict[str, object]:
    """Overrides for a slice: explicit > the part's locked layer > variant > goal base point >
    last job > hints > named set.

    ``locked`` (``layer_lock``) is what the CAD part's geometry needs: it wins over every
    layer but the owner's own words.

    ``explicit`` is the owner's request: anything outside the whitelist raises ``ValueError``
    (the message names the key). Only explicit fixes a setting (ruling R2). ``variant`` is the
    chosen evaluation variant, ``goal_base`` the goal's base point (``evaluation.goal_base``)
    and ``last_job`` the last sliced job's stored settings: entries of these three that do not
    pass for ``nozzle`` are dropped. ``checks`` are the manifest (or kit plate) checks.
    """
    if named_set not in NAMED_SETS:
        raise ValueError(f"unknown named set: {named_set!r} (known: {', '.join(NAMED_SETS)})")
    explicit = dict(explicit)
    Overrides.parse(explicit, nozzle)
    if "support_type" in explicit and "enable_support" not in explicit:
        explicit["enable_support"] = True  # asking for a support type means wanting supports
    above = {
        **hint_overrides(hints, checks),
        **_valid_entries(last_job, nozzle),
        **_valid_entries(goal_base, nozzle),
        **_valid_entries(variant, nozzle),
        **(locked or {}),
        **explicit,
    }
    for key, value in NAMED_SETS[named_set].items():
        if key in above:
            continue
        try:
            Overrides.parse({key: value}, nozzle)
        except ValueError:
            raise ValueError(
                f"named set {named_set!r}: {key}={value!r} is not valid for nozzle {nozzle}"
            ) from None
    merged = {**NAMED_SETS[named_set], **above}
    return dict(Overrides.parse(merged, nozzle).values)


def last_settings(jobs: Iterable[Job], name: str, exclude_id: int | None = None) -> dict | None:
    """Stored settings of the newest ``sliced`` job named ``name`` (``jobs`` newest first)."""
    for job in jobs:
        if job.name != name or job.status != "sliced" or job.id == exclude_id or not job.settings_json:
            continue
        try:
            settings = json.loads(job.settings_json)
        except (ValueError, RecursionError):
            continue
        if isinstance(settings, dict):
            return settings
    return None


def job_hints(manifest: Manifest) -> dict:
    """Hints for the whole job: a part's own, for a kit those every plate agrees on.

    A kit is sliced with one set of overrides, so a hint only one plate states is not
    applied, and a root hint applies only when no plate's own hint says otherwise.
    ``messages.render_proposal`` lists the plate hints the job does not follow.
    """
    if manifest.kind != "kit":
        return dict(manifest.plates[0].hints)
    first, *rest = manifest.plates
    agreed = {k: v for k, v in first.hints.items() if all(p.hints.get(k, object()) == v for p in rest)}
    root = {
        k: v for k, v in manifest.hints.items()
        if all(p.hints.get(k, v) == v for p in manifest.plates)
    }
    return {**root, **agreed}


def job_material(manifest: Manifest) -> tuple[str, str | None]:
    """(material, reason): the hinted material, else the profile material."""
    hints = job_hints(manifest)
    return str(hints.get("material") or manifest.material), hints.get("material_reason")


# -- AMS slot -----------------------------------------------------------------------


@dataclass(frozen=True)
class SlotChoice:
    """The slot to print from. ``ams``/``slot`` are None when nothing is loaded.

    ``warning`` is a Russian text ready for the message (Markdown escaped).
    """

    ams: int | None
    slot: int | None
    spool_id: int | None
    warning: str | None
    tray_type: str | None = None
    color_name: str | None = None
    remaining_g: float | None = None  # from the spool inventory, None when unknown


def slot_number(ams: int, slot: int) -> int:
    """The slot as the owner counts it: 1..4 on the first AMS, 5..8 on the second.

    The external spool is 0. With ``slot_position`` the only place that knows the numbering.
    """
    if (ams, slot) == (EXTERNAL_AMS, EXTERNAL_TRAY):
        return EXTERNAL_SLOT_NUMBER
    return ams * SLOTS_PER_AMS + slot + 1


def slot_position(number: int, max_slot: int = MAX_SLOT_NUMBER) -> tuple[int, int]:
    """(ams, slot) of the owner's slot ``number``, the inverse of ``slot_number``.

    0 is the external spool, 1..``max_slot`` the AMS slots (the profile's ``max_slot_number``).
    """
    if isinstance(number, bool) or not isinstance(number, int) or not 0 <= number <= max_slot:
        raise ValueError(f"slot must be 0 (external spool) or 1..{max_slot}, got {number!r}")
    if number == EXTERNAL_SLOT_NUMBER:
        return EXTERNAL_AMS, EXTERNAL_TRAY
    return divmod(number - 1, SLOTS_PER_AMS)


@dataclass(frozen=True)
class UsableSlot:
    """A slot the owner can print from: loaded, with an active spool that has a preset."""

    number: int
    ams: int
    slot: int
    spool: Spool
    refused: str | None = None  # why an automatic pick passes over it (the owner may still force it)

    @property
    def label(self) -> str:
        """'2 PETG синий' or 'внешняя катушка PLA белый': plain text, for buttons and tool errors."""
        where = EXTERNAL_LABEL if self.number == EXTERNAL_SLOT_NUMBER else str(self.number)
        return f"{where} {self.spool.material} {self.spool.color_name}"


class SlotUnusable(ValueError):
    """The owner's slot cannot be printed from. ``usable`` lists the slots that can."""

    def __init__(self, number: int, usable: Sequence[UsableSlot]) -> None:
        self.number = number
        self.usable = tuple(usable)
        listed = ", ".join(u.label for u in self.usable) or "none"
        super().__init__(
            f"slot {number} is empty or has no active spool with a filament preset, usable: {listed}"
        )


def _loaded(trays: Sequence[Tray], spools_by_slot: Mapping[tuple[int, int], Spool]) -> list[Tray]:
    """Trays with filament, AMS slots first. A tray type that is not a string (raw MQTT data)
    counts as not loaded. The external spool counts only with a spool mapped to it: the
    printer reports a type there even when the holder is empty (P2S ``vir_slot``)."""
    return sorted(
        (
            t for t in trays
            if isinstance(t.tray_type, str) and t.tray_type.strip()
            and (t.ams != EXTERNAL_AMS or (t.ams, t.slot) in spools_by_slot)
        ),
        key=lambda t: (t.ams, t.slot),
    )


def usable_slots(
    trays: Sequence[Tray],
    spools_by_slot: Mapping[tuple[int, int], Spool],
    refused: Mapping[tuple[int, int], str] = {},
) -> list[UsableSlot]:
    """Loaded slots mapped to an active spool with a filament preset, in slot order. A spool linked
    to a catalogue line counts as having one: its preset comes from the line (filament_resolve).
    ``refused`` {(ams, slot): reason} marks the slots an automatic pick passes over."""
    out = []
    for tray in _loaded(trays, spools_by_slot):
        spool = spools_by_slot.get((tray.ams, tray.slot))
        if spool is None or not spool.active or not ((spool.filament_preset or "").strip() or spool.line_id):
            continue
        out.append(UsableSlot(slot_number(tray.ams, tray.slot), tray.ams, tray.slot, spool, refused.get((tray.ams, tray.slot))))
    return out


def _norm(text: str | None) -> str:
    return (text or "").strip().lstrip("#").casefold()


def _color_match(tray: Tray, spool: Spool | None, color: str) -> bool:
    wanted = _norm(color)
    if not wanted:
        return False
    names = [(tray.color_rgba or "")[:6]]
    if spool is not None:
        names += [spool.color_name, spool.color_hex]
    return any(_norm(n) == wanted for n in names if n)


def pick_slot(
    trays: Sequence[Tray],
    spools_by_slot: Mapping[tuple[int, int], Spool],
    material: str,
    last_color: str | None,
    *,
    forced: tuple[int, int] | None = None,
    refused: Mapping[tuple[int, int], str] = {},
) -> SlotChoice:
    """A loaded slot with ``material`` (case-insensitive), the last colour first.

    No such slot: the first loaded slot and a warning naming both materials, so the
    owner sees the mismatch before slicing. Nothing loaded: no slot and a warning.
    ``last_color`` matches a spool colour name or hex, or the tray colour.

    ``forced`` (ams, slot) is the owner's choice: that slot, with a warning when its
    tray holds another material. ``SlotUnusable`` when it is not a ``usable_slots`` slot.

    ``refused`` {(ams, slot): reason}: an automatic pick never takes such a slot while another
    fits. When only refused slots fit, no slot is taken and the warning is the first reason. A
    forced refused slot is kept and its reason joins the warning.
    """
    from bambu_mcp.messages import md_literal  # messages imports this module

    if forced is not None:
        return _forced_slot(trays, spools_by_slot, material, forced, refused)
    loaded = _loaded(trays, spools_by_slot)
    if not loaded:
        return SlotChoice(None, None, None, f"⚠️ В AMS нет заправленных слотов, а нужен {md_literal(material)}")
    matching = [t for t in loaded if _norm(t.tray_type) == _norm(material)]
    warning = None
    if matching and all((t.ams, t.slot) in refused for t in matching):
        return SlotChoice(None, None, None, refused[(matching[0].ams, matching[0].slot)])
    if matching:
        matching = [t for t in matching if (t.ams, t.slot) not in refused]
        preferred = [
            t for t in matching
            if last_color and _color_match(t, spools_by_slot.get((t.ams, t.slot)), last_color)
        ]
        tray = (preferred or matching)[0]
    else:
        allowed = [t for t in loaded if (t.ams, t.slot) not in refused]
        if not allowed:
            return SlotChoice(None, None, None, refused[(loaded[0].ams, loaded[0].slot)])
        tray = allowed[0]
        have = md_literal(tray.tray_type or "")
        want = md_literal(material)
        warning = (
            f"⚠️ Нужен {want}, а в AMS его нет: выбран {slot_words(slot_number(tray.ams, tray.slot))['nom']} {have}. "
            f"Заправь {want} или подтверди печать из {have}"
        )
    spool = spools_by_slot.get((tray.ams, tray.slot))
    return SlotChoice(
        tray.ams,
        tray.slot,
        spool.id if spool else None,
        warning,
        tray_type=tray.tray_type,
        color_name=spool.color_name if spool else None,
        remaining_g=spool.remaining_g if spool else None,
    )


def _forced_slot(
    trays: Sequence[Tray],
    spools_by_slot: Mapping[tuple[int, int], Spool],
    material: str,
    forced: tuple[int, int],
    refused: Mapping[tuple[int, int], str] = {},
) -> SlotChoice:
    from bambu_mcp.messages import md_literal  # messages imports this module

    usable = usable_slots(trays, spools_by_slot)
    chosen = next((u for u in usable if (u.ams, u.slot) == forced), None)
    if chosen is None:
        raise SlotUnusable(slot_number(*forced), usable)
    tray_type = next(t.tray_type for t in trays if (t.ams, t.slot) == forced)
    warning = None
    if _norm(tray_type) != _norm(material):
        have = md_literal(tray_type or "")
        warning = (
            f"⚠️ Нужен {md_literal(material)}, а выбран {slot_words(chosen.number)['nom']} {have}: "
            f"печать будет из {have}"
        )
    if forced in refused:
        warning = "\n".join(filter(None, (warning, refused[forced])))
    spool = chosen.spool
    return SlotChoice(
        chosen.ams,
        chosen.slot,
        spool.id,
        warning,
        tray_type=tray_type,
        color_name=spool.color_name,
        remaining_g=spool.remaining_g,
    )


# -- several filaments ----------------------------------------------------------------


def _rgb(text: str | None) -> tuple[int, int, int] | None:
    h = (text or "").strip().lstrip("#")[:6]
    if len(h) != 6:
        return None
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return None


def _distance(a: str | None, b: str | None) -> float:
    ra, rb = _rgb(a), _rgb(b)
    if ra is None or rb is None:
        return float("inf")
    return sum((x - y) ** 2 for x, y in zip(ra, rb, strict=True)) ** 0.5


def pick_slots(
    trays: Sequence[Tray],
    spools_by_slot: Mapping[tuple[int, int], Spool],
    filaments: Sequence[FilamentInfo],
    forced: Mapping[int, tuple[int, int]],
    refused: Mapping[tuple[int, int], str] = {},
) -> dict[int, SlotChoice]:
    """A slot per filament of one plate, keyed by filament index.

    ``forced`` {index: (ams, slot)} is the owner's choice (``_forced_slot`` rules, so a slot
    may serve two filaments only when the owner says so). The rest take a free usable slot of
    the same material with the nearest colour (spool hex, else the tray's), ties by slot
    number. None left: a choice without a slot and a warning naming material and filament.
    A ``refused`` slot is never taken automatically: when only refused slots fit, the warning
    is the reason of the first of them.
    """
    from bambu_mcp.messages import md_literal  # messages imports this module

    out: dict[int, SlotChoice] = {}
    taken: set[tuple[int, int]] = set()
    for f in filaments:
        if f.index in forced:
            choice = _forced_slot(trays, spools_by_slot, f.material, forced[f.index], refused)
            out[f.index] = choice
            taken.add((choice.ams, choice.slot))
    usable = usable_slots(trays, spools_by_slot, refused)
    colours = {(t.ams, t.slot): (t.color_rgba or "")[:6] for t in trays}
    for f in filaments:
        if f.index in out:
            continue
        pool = [
            u for u in usable
            if (u.ams, u.slot) not in taken and _norm(u.spool.material) == _norm(f.material)
        ]
        free = [u for u in pool if u.refused is None]
        if not free:
            warning = (pool[0].refused if pool else None) or f"⚠️ Нет свободного слота с {md_literal(f.material)} для цвета {f.index}"
            out[f.index] = SlotChoice(None, None, None, warning)
            continue
        pool = free
        best = min(
            pool,
            key=lambda u: (_distance(f.color, u.spool.color_hex or colours.get((u.ams, u.slot))), u.number),
        )
        taken.add((best.ams, best.slot))
        tray_type = next((t.tray_type for t in trays if (t.ams, t.slot) == (best.ams, best.slot)), None)
        out[f.index] = SlotChoice(
            best.ams, best.slot, best.spool.id, None,
            tray_type=tray_type, color_name=best.spool.color_name, remaining_g=best.spool.remaining_g,
        )
    return out


def slots_to_json(slots: Mapping[int, int]) -> str:
    """``{filament index: slot}`` as stored in ``jobs.slots_json``. ``ValueError`` out of range."""
    for index, number in slots.items():
        if isinstance(index, bool) or not isinstance(index, int) or not 1 <= index <= 16:
            raise ValueError(f"filament index must be 1..16, got {index!r}")
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= MAX_SLOT_NUMBER:
            raise ValueError(f"slot must be 1..{MAX_SLOT_NUMBER} (AMS only), got {number!r}")
    return json.dumps({str(k): v for k, v in sorted(slots.items())})


def slots_from_json(text: str | None) -> dict[int, int]:
    if not text:
        return {}
    raw = json.loads(text)
    if not isinstance(raw, dict):
        raise ValueError("slots_json must be an object")
    out = {int(k): v for k, v in raw.items()}
    slots_to_json(out)  # validates
    return out


# -- cost ---------------------------------------------------------------------------


def predict_cost(
    grams: float | None,
    minutes: float | None,
    spool: Spool | None,
    material: str,
    tariff: Tariff,
    amort: Amortization | None,
    settings: Settings,
    start: datetime,
    *,
    currency: str,
) -> CostBreakdown | CurrencyMismatch:
    """Predicted cost of a plate started at ``start`` (now: nothing better is known).

    ``minutes`` None (not sliced yet): the plastic alone.
    """
    kwh = None if minutes is None else print_kwh(minutes, material, settings)
    return full_cost(grams, spool, minutes, kwh, tariff, amort, currency=currency, start=start, settings=settings)
