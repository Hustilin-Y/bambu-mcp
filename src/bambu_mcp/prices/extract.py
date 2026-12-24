"""Read a shop price from a product page: schema.org JSON-LD, then meta tags, then microdata.

Pure functions over the page text, stdlib only (``re``, ``json``, ``html``): the service
runs under a tight memory limit, so no lxml or BeautifulSoup. Also tells a bot-protection
challenge page from a product page, so the caller can stop there (it is never bypassed).

Currency: a price without a currency is taken as UAH only when the page's host ends in ``.ua``
(``host`` argument). Without a host, such a price is ignored.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from html import unescape
from typing import Any

__all__ = ["PRICE_MAX", "PRICE_MIN", "Quote", "extract", "is_challenge", "parse_price", "to_minor"]

log = logging.getLogger(__name__)

# A page price outside these bounds (in its own currency) is not read: under 1 is a placeholder
# («0.01, уточняйте цену») or a parse slip, over 1 000 000 is junk no filament costs, and it would
# not fit the store's integer kopecks either. The page then has no price (``no_price``).
PRICE_MIN = Decimal(1)
PRICE_MAX = Decimal(1_000_000)
# A real product block is a few KB. A bigger one (a catalogue dumped into one ItemList, or a
# hostile page) would cost about 30 bytes of Python objects per JSON byte: it is skipped.
MAX_LD_BLOCK = 256 * 1024

_IN_STOCK = frozenset({"instock", "limitedavailability", "onlineonly"})
_NOT_IN_STOCK = frozenset({"outofstock", "soldout", "discontinued", "preorder", "backorder"})
# Openers are matched with a bounded attribute run and closers searched once per block, so the
# scan stays linear on hostile pages (e.g. thousands of unclosed openers).
_SCRIPT_OPEN_RE = re.compile(r"<script\b[^>]{0,300}>", re.I)
_SCRIPT_CLOSE_RE = re.compile(r"</script\s*>", re.I)
_LD_TYPE_RE = re.compile(r"\btype\s*=\s*[\"']?application/ld\+json\b", re.I)
_MAX_LD_BLOCKS = 100
_WRAPPERS_RE = re.compile(r"<!--|-->|<!\[CDATA\[|\]\]>")
_NUMBER_RE = re.compile(r"-?\d[\d\s   ',.]*")
_CHALLENGE_MARKERS = ("cf-chl", "challenge-platform", "cf-turnstile", "g-recaptcha")
_CHALLENGE_HTTP = frozenset({403, 429, 503})
_SMALL_PAGE = 4096
_PRICE_META = ("product:price:amount", "og:price:amount")
_CURRENCY_META = ("product:price:currency", "og:price:currency")
_AVAILABILITY_META = ("product:availability", "og:availability")
_STRUCK_TAGS = frozenset({"del", "s", "strike"})  # an old price, crossed out beside the new one
_VOID_TAGS = frozenset({"meta", "link", "br", "img", "input", "hr", "wbr", "source"})


@dataclass(frozen=True, kw_only=True)
class Quote:
    """A page's price. ``high`` and ``offers`` come from an ``AggregateOffer`` (hotline)."""

    price: Decimal
    currency: str
    high: Decimal | None = None
    offers: int | None = None
    in_stock: bool | None = None
    source: str  # ld | meta | microdata


def to_minor(price: Decimal) -> int:
    """A price in minor units (kopecks), rounded half up."""
    return int((price * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def parse_price(value: Any) -> Decimal | None:
    """A positive price from ``659``, ``1548.45``, ``"1 548,45"``, ``"1.548,45"``, ``"900 UAH"`` (a trailing unit).

    A single comma followed by exactly three digits is a thousands separator (``"1,548"``),
    otherwise a single comma or dot is the decimal point. Zero, negatives, junk and prices outside
    ``PRICE_MIN`` to ``PRICE_MAX`` give None.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        text = repr(value) if isinstance(value, float) else str(value)
    elif isinstance(value, str):
        match = _NUMBER_RE.search(value)
        if match is None:
            return None
        text = match.group(0)
    else:
        return None
    text = re.sub(r"[\s   ']", "", text).rstrip(",.")
    if text.startswith("-"):
        return None
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        text = text.replace(thousands, "").replace(decimal, ".")
    elif text.count(",") == 1:
        whole, frac = text.split(",")
        text = whole + frac if len(frac) == 3 and whole else whole + "." + frac
    elif text.count(",") > 1:
        text = text.replace(",", "")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    try:
        price = Decimal(text)
    except InvalidOperation:
        return None
    if not price.is_finite() or not PRICE_MIN <= price <= PRICE_MAX:
        return None
    return price


def _availability(value: Any) -> bool | None:
    if not isinstance(value, str) or not value.strip():
        return None
    key = value.strip().rstrip("/").rsplit("/", 1)[-1].replace(" ", "").replace("_", "").lower()
    if key in _IN_STOCK:
        return True
    if key in _NOT_IN_STOCK or key in ("oos", "outofstock"):
        return False
    return None


def _currency(value: Any, host: str | None) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z]{3}", value.strip()):
        return value.strip().upper()
    if host and host.lower().rstrip(".").endswith(".ua"):
        return "UAH"
    return None


# -- JSON-LD ------------------------------------------------------------------


def _ld_blocks(html: str) -> Iterator[str]:
    """The text of each ``application/ld+json`` script, at most ``_MAX_LD_BLOCKS``. Linear time."""
    pos = 0
    count = 0
    while count < _MAX_LD_BLOCKS:
        opener = _SCRIPT_OPEN_RE.search(html, pos)
        if opener is None:
            return
        closer = _SCRIPT_CLOSE_RE.search(html, opener.end())
        if closer is None:
            return  # no closing tag anywhere later: no later block can be complete either
        pos = closer.end()
        if _LD_TYPE_RE.search(opener.group(0)):
            count += 1
            if closer.start() - opener.end() > MAX_LD_BLOCK:
                log.info("prices: skipped an ld+json block of %d characters", closer.start() - opener.end())
                continue
            yield html[opener.end() : closer.start()]


def _json_objects(text: str) -> Iterator[Any]:
    """Every JSON value in a block. Tolerates several objects in one block ("Extra data").

    Hostile JSON (nesting beyond the recursion limit, integers over the int-string limit)
    ends the block instead of raising.
    """
    text = _WRAPPERS_RE.sub(" ", text).strip()
    try:
        yield json.loads(text)
        return
    except json.JSONDecodeError as exc:
        if not exc.msg.startswith("Extra data"):
            return
    except (ValueError, RecursionError):
        return
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(text):
        while pos < len(text) and text[pos] in " \t\r\n,;":
            pos += 1
        if pos >= len(text):
            break
        try:
            value, pos = decoder.raw_decode(text, pos)
        except (ValueError, RecursionError):  # JSONDecodeError is a ValueError
            return
        yield value


def _types(node: dict) -> set[str]:
    raw = node.get("@type")
    items = raw if isinstance(raw, list) else [raw]
    return {t.rsplit("/", 1)[-1] for t in items if isinstance(t, str)}


def _walk(node: Any) -> Iterator[dict]:
    """Every dict under ``node``, depth first in document order. Iterative (no recursion limit)."""
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(reversed([v for v in item if isinstance(v, (dict, list))]))
        elif isinstance(item, dict):
            yield item
            stack.extend(reversed([v for v in item.values() if isinstance(v, (dict, list))]))


def _offer_nodes(node: Any) -> Iterator[dict]:
    """Offer and AggregateOffer dicts under ``node`` (its ``offers`` value)."""
    for item in node if isinstance(node, list) else [node]:
        if isinstance(item, dict) and _types(item) & {"Offer", "AggregateOffer"}:
            yield item


@dataclass(frozen=True)
class _Candidate:
    price: Decimal
    currency: str
    in_stock: bool | None
    high: Decimal | None = None
    offers: int | None = None
    aggregate: bool = False


def _candidate(offer: dict, host: str | None) -> _Candidate | None:
    spec = offer.get("priceSpecification")
    spec = spec[0] if isinstance(spec, list) and spec else spec
    spec = spec if isinstance(spec, dict) else {}
    aggregate = "AggregateOffer" in _types(offer)
    if aggregate:
        price = parse_price(offer.get("lowPrice")) or parse_price(offer.get("price"))
    else:
        price = parse_price(offer.get("price")) or parse_price(spec.get("price"))
    if price is None:
        return None
    currency = _currency(offer.get("priceCurrency") or spec.get("priceCurrency"), host)
    if currency is None:
        return None
    high = parse_price(offer.get("highPrice")) if aggregate else None
    count = offer.get("offerCount") if aggregate else None
    try:
        count = int(count) if count is not None and not isinstance(count, bool) else None
    except (TypeError, ValueError):
        count = None
    return _Candidate(price, currency, _availability(offer.get("availability")), high, count, aggregate)


def _best(candidates: list[_Candidate]) -> _Candidate | None:
    """An AggregateOffer first, else the lowest in-stock UAH price, then any UAH, then any."""
    if not candidates:
        return None
    aggregates = [c for c in candidates if c.aggregate]
    if aggregates:
        return min(aggregates, key=lambda c: (c.currency != "UAH", c.price))
    for pick in (
        lambda c: c.in_stock is True and c.currency == "UAH",
        lambda c: c.in_stock is not False and c.currency == "UAH",
        lambda c: c.currency == "UAH",
        lambda c: c.in_stock is True,
        lambda c: True,
    ):
        chosen = [c for c in candidates if pick(c)]
        if chosen:
            return min(chosen, key=lambda c: c.price)
    return None


def _from_ld(html: str, host: str | None) -> Quote | None:
    product_groups: list[list[_Candidate]] = []
    standalone: list[_Candidate] = []
    for block in _ld_blocks(html):
        for value in _json_objects(block):
            for node in _walk(value):
                types = _types(node)
                if "Product" in types and "offers" in node:
                    group = [c for o in _offer_nodes(node["offers"]) if (c := _candidate(o, host))]
                    # An AggregateOffer may carry its own list of offers: the aggregate wins in _best.
                    for agg in _offer_nodes(node["offers"]):
                        group += [c for o in _offer_nodes(agg.get("offers")) if (c := _candidate(o, host))]
                    if group:
                        product_groups.append(group)
                elif types & {"Offer", "AggregateOffer"} and (c := _candidate(node, host)):
                    standalone.append(c)
    # The first product with a price is the page's product (later ones are related items).
    best = _best(product_groups[0]) if product_groups else _best(standalone)
    if best is None:
        return None
    return Quote(
        price=best.price, currency=best.currency, high=best.high, offers=best.offers,
        in_stock=best.in_stock, source="ld",
    )


# -- meta tags and microdata ----------------------------------------------------


_TAG_NAME_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9:-]{0,40})(?=[\s/>])")
# The attribute run up to the next quoted value: anything but <, > and an = that opens a quote.
_TAG_RUN_RE = re.compile(r"""(?:[^<>=]|=(?!\s*["']))*""")
_TAG_QUOTE_RE = re.compile(r"""=\s*(["'])""")
_ATTR_RE = re.compile(r"""([^\s=/"'<>]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?""")
_RAW_TEXT = {name: re.compile(rf"</{name}\s*>", re.I) for name in ("script", "style")}
_MAX_CAPTURE = 500


def _attrs(text: str | None) -> list[tuple[str, str]]:
    out = []
    for m in _ATTR_RE.finditer(text or ""):
        value = m.group(2) or ""
        if value[:1] in ("'", '"'):
            value = value[1:-1]
        out.append((m.group(1).lower(), unescape(value)))
    return out


def _tag_end(html: str, i: int, limit: int) -> tuple[int, int]:
    """Where the tag whose attributes start at ``i`` ends: (index of its ``>`` or -1, how far
    the walk read). Quoted attribute values may hold ``<`` and ``>``. Nothing past ``limit``."""
    while True:
        i = _TAG_RUN_RE.match(html, i, limit).end()
        if i >= limit:
            return -1, limit
        if html[i] == ">":
            return i, i
        if html[i] == "<":
            return -1, i
        quote = _TAG_QUOTE_RE.match(html, i, limit)
        close = html.find(quote.group(1), quote.end(), limit)
        if close < 0:
            return -1, limit
        i = close + 1


class _TagScan:
    """Collects ``<meta>`` values and the first microdata price, currency and availability.

    A small linear tag scanner instead of ``html.parser``, which is quadratic on pages full of
    unclosed tags (``"<script " * 4000`` took 5 s). Comments and script/style bodies are skipped
    with one forward search each, and the scan stops where a comment or raw-text element never
    closes. A tag's attribute walk reads up to the next ``<`` for free (each character once over
    the page). Reading on past it, through quoted values that hold ``<``, is charged to a budget
    of the page's length, and once that is spent a tag must close before the next ``<``.
    """

    def __init__(self) -> None:
        self.meta: dict[str, str] = {}
        self.micro: dict[str, str] = {}
        self._capture: str | None = None
        self._depth = 0  # open elements inside the captured price element
        self._captured = 0  # characters captured so far
        self._struck: int | None = None  # the depth of the crossed-out element being skipped
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str]], closed: bool = False) -> None:
        if self._capture:
            # Void and self-closed tags have no end tag, and a script/style end tag is consumed
            # by the raw-text skip: only the others open an element to wait for.
            if not (closed or tag in _VOID_TAGS or tag in _RAW_TEXT):
                self._depth += 1
                if tag in _STRUCK_TAGS and self._struck is None:
                    self._struck = self._depth
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").strip().lower()
            if key and key not in self.meta and "content" in a:
                self.meta[key] = a["content"]
        prop = a.get("itemprop", "").strip()
        if prop in ("price", "priceCurrency", "availability") and prop not in self.micro:
            value = a.get("content") or (a.get("href") if prop == "availability" else "")
            if value:
                self.micro[prop] = value
            elif prop == "price" and not closed and tag not in _VOID_TAGS and tag not in _RAW_TEXT:
                self._capture, self._text, self._depth, self._captured = prop, [], 0, 0
                self._struck = None

    def handle_endtag(self, tag: str) -> None:
        if self._capture and (tag in _VOID_TAGS or tag in _RAW_TEXT):
            return
        if self._capture and self._depth > 0:
            if self._struck == self._depth:
                self._struck = None
            self._depth -= 1
            return
        if self._capture:
            text = " ".join("".join(self._text).split())
            if text:
                self.micro.setdefault(self._capture, text)
            self._capture = None

    def handle_data(self, data: str) -> None:
        if self._capture and self._struck is None and data and self._captured < _MAX_CAPTURE:
            data = data[: _MAX_CAPTURE - self._captured]
            self._captured += len(data)
            self._text.append(unescape(data))

    def scan(self, html: str) -> None:
        pos = 0
        size = len(html)
        budget = size  # characters a tag walk may read past the next "<"
        while True:
            lt = html.find("<", pos)
            if self._capture:
                self.handle_data(html[pos:] if lt < 0 else html[pos:lt])
            if lt < 0:
                return
            if html.startswith("<!--", lt):
                end = html.find("-->", lt + 4)
                if end < 0:
                    return
                pos = end + 3
                continue
            m = _TAG_NAME_RE.match(html, lt)
            if m is None:
                pos = lt + 1
                continue
            next_lt = html.find("<", lt + 1)
            next_lt = size if next_lt < 0 else next_lt
            gt, reached = _tag_end(html, m.end(), size if budget > 0 else next_lt)
            budget -= max(0, reached - next_lt)
            if gt < 0:
                pos = lt + 1
                continue
            name = m.group(2).lower()
            closed = html[gt - 1] == "/" and gt > m.end()
            if m.group(1):
                self.handle_endtag(name)
            else:
                self.handle_starttag(name, _attrs(html[m.end() : gt]), closed)
                if name in _RAW_TEXT and not closed:
                    close = _RAW_TEXT[name].search(html, gt + 1)
                    if close is None:
                        return
                    pos = close.end()
                    continue
            pos = gt + 1


def _from_tags(html: str, host: str | None) -> Quote | None:
    scan = _TagScan()
    scan.scan(html)
    for key in _PRICE_META:
        price = parse_price(scan.meta.get(key))
        if price is None:
            continue
        currency = _currency(next((scan.meta[k] for k in _CURRENCY_META if k in scan.meta), None), host)
        if currency is None:
            break
        stock = next((scan.meta[k] for k in _AVAILABILITY_META if k in scan.meta), None)
        return Quote(price=price, currency=currency, in_stock=_availability(stock), source="meta")
    price = parse_price(scan.micro.get("price"))
    currency = _currency(scan.micro.get("priceCurrency"), host)
    if price is None or currency is None:
        return None
    return Quote(
        price=price, currency=currency, in_stock=_availability(scan.micro.get("availability")),
        source="microdata",
    )


def extract(html: str, *, host: str | None = None) -> Quote | None:
    """The page's price: JSON-LD, then ``product:price``/``og:price`` meta, then microdata."""
    return _from_ld(html, host) or _from_tags(html, host)


# -- challenge pages --------------------------------------------------------------


def _body_text(html: str) -> str:
    match = re.search(r"<body\b[^>]*>(.*?)(?:</body\s*>|$)", html, re.I | re.S)
    if match is None:
        return ""
    body = re.sub(r"<(script|style|noscript)\b.*?</\1\s*>", " ", match.group(1), flags=re.I | re.S)
    return re.sub(r"<[^>]*>", " ", body).strip()


def is_challenge(status: int, html: str) -> bool:
    """A bot-protection page (JavaScript proof-of-work, Cloudflare, CAPTCHA) rather than content."""
    small = len(html) < _SMALL_PAGE and len(html.encode("utf-8", "replace")) < _SMALL_PAGE
    if small:
        lower = html.lower()
        if "location.reload" in lower or "document.cookie" in lower:
            if not re.search(r"<title\b[^>]*>\s*\S", lower) or not _body_text(html):
                return True
        return status in _CHALLENGE_HTTP
    if status in _CHALLENGE_HTTP:
        return any(re.search(re.escape(marker), html, re.I) for marker in _CHALLENGE_MARKERS)
    return False
