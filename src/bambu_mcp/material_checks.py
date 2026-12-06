"""Material warnings for a slot pick and a proposal: pure functions returning Russian lines.

A weak effect for a strong part, an abrasive spool on the wrong nozzle, drying and AMS humidity,
the printer's own K slot. Callers look the nozzle and humidity up and pass plain values.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from bambu_mcp.catalogue import Line, effective_hygroscopic
from bambu_mcp.config import Settings
from bambu_mcp.effects import Effect
from bambu_mcp.store.models import Spool


def _days_since(last_dried_on: str | None, today: date) -> int | None:
    """Whole days since the last drying. A missing, malformed or future date is unknown (None):
    a typo is warned about as never dried."""
    if not last_dried_on:
        return None
    try:
        days = (today - date.fromisoformat(last_dried_on)).days
    except ValueError:
        return None
    return days if days >= 0 else None


def _limit(spool: Spool, line: Line | None, settings: Settings) -> int | None:
    """Days allowed between dryings for the spool's hygroscopic level, None for a low one."""
    if line is None:  # no line: the material's default level
        line = Line(id="", brand=spool.brand, name="", material=spool.material.strip().upper())
    limits = {"high": settings.dry_remind_days_high, "medium": settings.dry_remind_days_medium}
    return limits.get(effective_hygroscopic(line))


def dry_due_days(spool: Spool, line: Line | None, settings: Settings, today: date) -> tuple[bool, int | None]:
    """(due, days since the last drying or None when unknown): the daily drying reminder's rule for
    one spool. Due when its level (the line's, else the material's: composites take the base
    polymer's) is high or medium and the last drying is older than that level's limit or unknown."""
    days = _days_since(spool.last_dried_on, today)
    limit = _limit(spool, line, settings)
    return limit is not None and (days is None or days > limit), days


def abrasive_problem(effect: Effect, diameter: str, hardened: bool, *, spool_id: int) -> str | None:
    """Why an abrasive effect cannot go on this nozzle, or None."""
    who = f"Катушка №{spool_id}"
    if not effect.abrasive:
        return None
    if diameter == "0.2":
        return (
            f"⛔ {who} ({effect.label_ru}) абразивная: сопло 0.2 мм забьётся и сотрётся. "
            "Нужно закалённое сопло 0.4 или больше."
        )
    if not hardened:
        return f"⛔ {who} ({effect.label_ru}) абразивная, а сопло {diameter} мм не закалённое: сотрёт его."
    return None


def strength_note(
    spool: Spool, effect: Effect, source: str, *, goal: str, loads: bool, stronger: Spool | None, warn_factor: float
) -> str | None:
    """A weak effect on a part that has to be strong (goal strength or a loaded part), an estimate.

    ``source`` is kept for stage 5, when a measured factor will change the «оценка» wording."""
    if not (goal == "strength" or loads) or effect.factor >= warn_factor:
        return None
    material = spool.material.strip().upper()
    text = (
        f"⚠️ Катушка №{spool.id}: {effect.label_ru}, прочность между слоями около "
        f"{round(effect.factor * 100)} % от обычного {material} (оценка)."
    )
    if stronger is not None:
        text += f" Прочнее: катушка №{stronger.id} {stronger.color_name}."
    return text


def stronger_spool(
    spool: Spool, candidates: Sequence[tuple[Spool, Effect]], grams: float, warn_factor: float
) -> Spool | None:
    """An active spool of the same material that is not weak, stronger than ``spool`` and has
    ``grams`` left (an unknown remainder counts as enough): the highest factor, then the most left.

    The chosen spool must be in ``candidates``: its factor is read from there. When it is absent,
    any candidate at or above ``warn_factor`` counts as stronger."""
    own = next((e.factor for s, e in candidates if s.id == spool.id), float("-inf"))
    best: list[tuple[float, float, Spool]] = []
    for cand, effect in candidates:
        if cand.id == spool.id or not cand.active or cand.material.casefold() != spool.material.casefold():
            continue
        if effect.factor < warn_factor or effect.factor <= own:
            continue
        left = cand.remaining_g
        if left is not None and (left <= 0 or left < grams):
            continue
        best.append((effect.factor, float("inf") if left is None else left, cand))
    if not best:
        return None
    return max(best, key=lambda t: (t[0], t[1]))[2]


def drying_note(
    spool: Spool, line: Line | None, settings: Settings, today: date, humidity_pct: float | None
) -> str | None:
    """Drying and AMS humidity for a hygroscopic spool: never dried or overdue, plus the AMS
    humidity when it is above the warn level. A low-level spool is never warned about."""
    limit = _limit(spool, line, settings)
    if limit is None:
        return None
    humid = humidity_pct is not None and humidity_pct > settings.ams_humidity_warn_pct
    damp = f" В AMS влажность {round(humidity_pct)} %." if humid else ""
    due, days = dry_due_days(spool, line, settings, today)
    material = spool.material.strip().upper()
    if due and days is None:
        text = f"⚠️ Катушка №{spool.id} {material} ни разу не сушилась, а она впитывает влагу."
        if line is not None and line.dry_c is not None and line.dry_h is not None:
            text += f" Сушка {line.dry_c} °C {line.dry_h:g} ч."
        return text + damp
    if due:
        return f"⚠️ Катушка №{spool.id} {material} сушилась {days} дн. назад, норма {limit} дн." + damp
    if humid:
        return f"⚠️ В AMS влажность {round(humidity_pct)} %, катушка №{spool.id} {material} впитывает влагу."
    return None


def printer_k_note(cali_idx: int | None, preset_k: float | None) -> str | None:
    """The printer keeps its own K calibration for the slot (cali_idx >= 0)."""
    if cali_idx is None or cali_idx < 0:
        return None
    text = f"Принтер держит для слота свою калибровку K #{cali_idx}"
    # Precedence of the preset's K over the slot's: to be confirmed by spike part B, drop if it says otherwise.
    if preset_k is not None:
        return text + f", пресет тоже задаёт K {preset_k:g}: скорее всего в печати будет K из пресета."
    return text + "."
