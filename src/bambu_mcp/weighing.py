"""Weighing a spool on a scale: remaining grams from gross weight, and the drift from the book."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from bambu_mcp.catalogue import Catalogue
from bambu_mcp.config import Settings
from bambu_mcp.journal import PROGRESS_META
from bambu_mcp.spool_lines import effective_tare
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Weighing

MAX_GROSS_G = 12000.0

# Owner-facing refusal texts for the tab, by code, filled with the spool and the grams.
RU = {
    "no_tare": "У катушки №{spool} нет тары. Укажи линейку каталога или задай тару вручную.",
    "below_tare": "Вес {gross} г меньше тары катушки {tare} г. Проверь вес и тару.",
    "inactive": "Катушка №{spool} списана, её нельзя взвешивать.",
    "range": "Вес {gross} г вне диапазона от 0 до 12000 г.",
}
CATALOGUE_TARE_HINT = "Тара из каталога, взвесь пустую катушку."


class WeighRefused(Exception):
    """A weighing that must not be stored. `code` is machine-readable, `reason` is English,
    `ru` is the owner's text with the numbers."""

    def __init__(self, code: str, reason: str, ru: str = "") -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.ru = ru


@dataclass(frozen=True)
class WeighResult:
    weighing: Weighing
    tare_source: str
    warn: bool
    note_ru: str


def _fmt(g: float) -> str:
    return f"{g:.0f}" if abs(g - round(g)) < 0.05 else f"{g:.1f}"


def _note_ru(drift_g: float, book_g: float, tare_source: str) -> str:
    direction = "больше" if drift_g > 0 else "меньше"
    note = (
        f"Вес на весах на {_fmt(abs(drift_g))} г {direction}, чем в учёте ({_fmt(book_g)} г). "
        "Возможные причины: поток или плотность в пресете, неучтённая печать, неверная тара."
    )
    if tare_source == "catalogue":
        note += " Совет: тара из каталога, взвесь пустую катушку."
    return note


def _over_net_ru(remaining_g: float, net_g: float) -> str:
    return (
        f"Остаток {_fmt(remaining_g)} г больше веса нетто катушки {_fmt(net_g)} г. "
        "Вероятно, неверная тара или тип катушки."
    )


def _printed_share(store: Store, print_id: int) -> float:
    """The share (0..1) an open print has printed, by the percent last seen. 0 when not known."""
    try:
        seen = json.loads(store.get_meta(PROGRESS_META) or "null")
    except ValueError:
        return 0.0
    percent = seen.get("percent") if isinstance(seen, dict) and seen.get("row") == print_id else None
    return percent / 100 if isinstance(percent, int | float) and 0 <= percent <= 100 else 0.0


def weigh(
    store: Store, catalogue: Catalogue, settings: Settings, spool_id: int, gross_g: float, now: datetime
) -> WeighResult:
    spool = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
    if spool is None:
        raise KeyError(f"no spool {spool_id}")
    if not spool.active:
        raise WeighRefused(
            "inactive", f"spool {spool_id} is retired, it cannot be weighed", RU["inactive"].format(spool=spool_id)
        )
    if not 0 < gross_g <= MAX_GROSS_G:
        raise WeighRefused(
            "range",
            f"gross weight {gross_g} g is outside (0, {MAX_GROSS_G:.0f}] g",
            RU["range"].format(gross=_fmt(gross_g)),
        )
    tare = effective_tare(spool, catalogue)
    if tare is None:
        raise WeighRefused(
            "no_tare",
            f"spool {spool_id} has no empty-spool tare: set it with set_spool_tare or give the spool a line_id",
            RU["no_tare"].format(spool=spool_id),
        )
    tare_g, tare_source = tare
    if gross_g < tare_g:
        ru = RU["below_tare"].format(gross=_fmt(gross_g), tare=_fmt(tare_g))
        if tare_source == "catalogue":
            ru += " " + CATALOGUE_TARE_HINT
        raise WeighRefused("below_tare", f"gross weight {gross_g} g is below the spool tare {tare_g} g", ru)
    running = [(use, use.grams * _printed_share(store, use.print_id)) for use in store.running_grams(spool_id)]
    # The book is less the whole of a running print, the scale only what it has printed.
    rest = sum(use.grams - printed for use, printed in running if use.booked)
    book_g = spool.remaining_g + rest
    weighing = store.add_weighing(spool_id, now, gross_g, tare_g, gross_g - tare_g, book_g, running)
    threshold = max(settings.drift_warn_g, settings.drift_warn_pct / 100 * book_g)
    notes = []
    if abs(weighing.drift_g) > threshold:
        notes.append(_note_ru(weighing.drift_g, book_g, tare_source))
    if weighing.remaining_g > spool.net_g + threshold:  # more plastic than the spool ever held
        notes.append(_over_net_ru(weighing.remaining_g, spool.net_g))
    warn = bool(notes)
    if rest >= 0.5:
        notes.append(f"Идёт печать, она возьмёт ещё {_fmt(rest)} г: в учёте остаток после неё.")
    return WeighResult(weighing, tare_source, warn, " ".join(notes))
