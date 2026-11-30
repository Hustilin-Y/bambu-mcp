"""Weighing a spool on a scale: remaining grams from gross weight, and the drift from the book."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bambu_mcp.catalogue import Catalogue
from bambu_mcp.config import Settings
from bambu_mcp.spool_lines import effective_tare
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Weighing

MAX_GROSS_G = 12000.0

# Owner-facing refusal texts for the tab, by code.
RU = {
    "no_tare": "У катушки нет тары. Укажи линейку каталога или задай тару вручную.",
    "below_tare": "Вес на весах меньше тары катушки. Проверь вес и тару.",
    "inactive": "Катушка списана, её нельзя взвешивать.",
    "range": "Вес вне диапазона от 0 до 12000 г.",
}


class WeighRefused(Exception):
    """A weighing that must not be stored. `code` is machine-readable, `reason` is English."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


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


def weigh(
    store: Store, catalogue: Catalogue, settings: Settings, spool_id: int, gross_g: float, now: datetime
) -> WeighResult:
    spool = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
    if spool is None:
        raise KeyError(f"no spool {spool_id}")
    if not spool.active:
        raise WeighRefused("inactive", f"spool {spool_id} is retired, it cannot be weighed")
    if not 0 < gross_g <= MAX_GROSS_G:
        raise WeighRefused("range", f"gross weight {gross_g} g is outside (0, {MAX_GROSS_G:.0f}] g")
    tare = effective_tare(spool, catalogue)
    if tare is None:
        raise WeighRefused(
            "no_tare",
            f"spool {spool_id} has no empty-spool tare: set it with set_spool_tare or give the spool a line_id",
        )
    tare_g, tare_source = tare
    if gross_g < tare_g:
        raise WeighRefused("below_tare", f"gross weight {gross_g} g is below the spool tare {tare_g} g")
    book_g = spool.remaining_g
    weighing = store.add_weighing(spool_id, now, gross_g, tare_g, gross_g - tare_g, book_g)
    threshold = max(settings.drift_warn_g, settings.drift_warn_pct / 100 * book_g)
    warn = abs(weighing.drift_g) > threshold
    note = _note_ru(weighing.drift_g, book_g, tare_source) if warn else ""
    return WeighResult(weighing, tare_source, warn, note)
