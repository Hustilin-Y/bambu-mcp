"""The spool edit checks shared by the MCP ``update_spool`` tool and the tab's edit route.

Knowledge-base fields (line, kind, batch, seller, purchase date, colour slug, low-stock threshold)
and ``clear``. One set of checks: a refusal is a ``KbRefused``, a ``ValueError`` whose text is the
Russian reason for the tab and whose ``en`` is the English text the MCP tool shows the model.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from bambu_mcp.catalogue import Catalogue
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Spool

CLEARABLE = ("line_id", "spool_kind", "batch", "colour_slug", "seller", "bought_on", "low_stock_g")
COLOUR_SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)
_CLEAR_NAMES = ", ".join(CLEARABLE)
TEXT_MAX = 40  # a spool's text fields reach Telegram messages and buttons
NET_MIN = 1.0
NET_MAX = 10_000.0
PRICE_MAX = 1_000_000.0
_LINE_BREAKING = ("Cc", "Zl", "Zp")  # control characters (newline, tab, ...) and line/paragraph separators


class KbRefused(ValueError):
    """A refused edit: ``str(exc)`` is the Russian reason, ``en`` the English one."""

    def __init__(self, ru: str, en: str) -> None:
        super().__init__(ru)
        self.ru = ru
        self.en = en


def check_low_stock_g(value: object) -> float | int:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        raise KbRefused("порог «мало»: 0 (выключено) или число граммов", "low_stock_g must be 0 (off) or more grams")
    return value


def check_colour_slug(value: object, name: str = "colour_slug") -> str:
    if not isinstance(value, str) or not COLOUR_SLUG_RE.fullmatch(value):
        raise KbRefused(
            f"{name}: строчные латинские буквы и цифры через дефис, например jet-black",
            f"{name} must be a slug: lower-case letters and digits in dash-separated words, "
            f"e.g. jet-black, got {value!r}")
    return value


def check_bought_on(value: object, today: date | None = None) -> str:
    """An ISO date that is not in the future (a day of slack covers the owner's timezone)."""
    try:
        if not isinstance(value, str):
            raise ValueError
        bought = date.fromisoformat(value)
    except ValueError:
        raise KbRefused("дата покупки: ГГГГ-ММ-ДД",
                        f"bought_on must be an ISO date (YYYY-MM-DD), got {value!r}") from None
    if bought > (today or datetime.now(UTC).date()) + timedelta(days=1):
        raise KbRefused("дата покупки не может быть в будущем", f"bought_on is in the future, got {value!r}")
    return value


def label_text(value: object) -> str | None:
    """``value`` stripped when it is 1..TEXT_MAX characters on one line, else None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not 0 < len(text) <= TEXT_MAX or any(unicodedata.category(c) in _LINE_BREAKING for c in text):
        return None
    return text


def check_label(value: object, ru_name: str, en_name: str) -> str:
    """A spool text field (it reaches Telegram): 1..TEXT_MAX characters, no newline or control character."""
    text = label_text(value)
    if text is None:
        raise KbRefused(f"{ru_name}: от 1 до {TEXT_MAX} знаков в одну строку",
                        f"{en_name} must be 1..{TEXT_MAX} characters on one line (no newline or control "
                        f"character), got {str(value)[:60]!r}")
    return text


def finite_number(value: object, low: float, high: float) -> float | None:
    """``value`` as a float when it is a finite number in ``low..high`` (bool is not a number), else None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) and low <= number <= high else None


def check_number(value: object, low: float, high: float, ru_name: str, en_name: str) -> float:
    number = finite_number(value, low, high)
    if number is None:
        raise KbRefused(f"{ru_name}: число от {low:g} до {high:g}",
                        f"{en_name} must be a finite number in {low:g}..{high:g}, got {value!r}")
    return number


def _text(value: object, ru_name: str, en_name: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        raise KbRefused(f"{ru_name}: непустой текст, чтобы убрать, очистите поле",
                        f"{en_name} must be non-empty text, use clear to empty it")
    return check_label(text, ru_name, en_name)


def _clear_list(raw: object) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list | tuple):
        raise KbRefused("clear: список названий полей", "clear must be a list of field names")
    names: list[str] = []
    for name in raw:
        if name not in CLEARABLE:
            raise KbRefused(f"нельзя очистить {name!r}, можно: {_CLEAR_NAMES}",
                            f"cannot clear {name!r}, clearable: {_CLEAR_NAMES}")
        if name not in names:
            names.append(name)
    return names


def check_kb_fields(raw: Mapping[str, object], store: Store, catalogue: Catalogue | None, current: Spool,
                    *, today: date | None = None) -> dict[str, Any]:
    """Store fields from the given knowledge-base fields and ``clear``, or ``KbRefused``.

    A None value counts as not given. Cleared fields come back as None. Clearing ``line_id`` also
    clears ``spool_kind``. A new line or kind (or a cleared one) drops a catalogue tare so the spool
    follows the new kind's tare live, a measured tare stays. ``store`` is part of the interface for
    checks that need the owner's data, none does yet. ``catalogue`` may be None when neither ``line_id``
    nor ``spool_kind`` is given (the only checks that read it).
    """
    clear = _clear_list(raw.get("clear"))
    given = {k: v for k, v in raw.items() if k in CLEARABLE and v is not None}
    for name in clear:
        if name in given:
            raise KbRefused(f"{name}: и задан, и очищается", f"{name} is both given and cleared")
    out: dict[str, Any] = {}
    if "low_stock_g" in given:
        out["low_stock_g"] = check_low_stock_g(given["low_stock_g"])
    if "bought_on" in given:
        out["bought_on"] = check_bought_on(given["bought_on"], today)
    if "colour_slug" in given:
        out["colour_slug"] = check_colour_slug(given["colour_slug"])
    if "batch" in given:
        out["batch"] = _text(given["batch"], "партия", "batch")
    if "seller" in given:
        out["seller"] = _text(given["seller"], "продавец", "seller")

    line_given, kind_given = given.get("line_id"), given.get("spool_kind")
    for name, value in (("line_id", line_given), ("spool_kind", kind_given)):
        if value is not None and not isinstance(value, str):
            raise KbRefused(f"{'линейка' if name == 'line_id' else 'тип катушки'}: текст", f"{name} must be text")
    line_ref = None if "line_id" in clear else (line_given if line_given is not None else current.line_id)
    kind = None if ("spool_kind" in clear or "line_id" in clear) else (
        kind_given if kind_given is not None else current.spool_kind)
    if kind_given is not None and line_ref is None:
        raise KbRefused("тип катушки без линейки: сначала выберите линейку",
                        "spool_kind needs a line_id: the spool has none")
    if (line_given is not None or kind_given is not None) and line_ref is not None:
        if catalogue is None:
            raise TypeError("check_kb_fields needs the catalogue for line_id or spool_kind")
        try:
            line = catalogue.get(line_ref)
        except KeyError:
            raise KbRefused(f"линейка {line_ref} не найдена", f"no catalogue line {line_ref!r}") from None
        if kind is not None and line.spool(kind) is None:
            sold = ", ".join(s.kind for s in line.spools)
            raise KbRefused(f"линейка {line_ref} не продаёт тип {kind}, есть: {sold}",
                            f"line {line_ref} does not sell spool kind {kind!r}, it sells: {sold}")
    if line_given is not None:
        out["line_id"] = line_given
    if kind_given is not None:
        out["spool_kind"] = kind_given
    for name in clear:
        out[name] = None
    if "line_id" in clear:
        out["spool_kind"] = None
    moved = (line_ref, kind) != (current.line_id, current.spool_kind)
    if moved and current.tare_g is not None and current.tare_source not in (None, "measured"):
        out.update(tare_g=None, tare_source=None)  # the old catalogue tare: fall back live to the new one
    return out
