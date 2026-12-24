"""Tracking the owner's shop links: one check, the daily run, drop notes, prices per kilogram.

A check fetches a link under the guard of ``prices.fetch`` and stores what the page says. Parsing
is CPU-bound and runs in a worker thread (``asyncio.to_thread``), one page at a time across the
daily run and manual checks (``_PARSE_SLOT``), the body is dropped after it. Whatever a page holds,
a check ends as a stored row (``error`` with a short reason when parsing fails), so the 10-minute
limit and the tab always see it. Links are checked one after another, never two at once on the
same shop. One INFO log line per check: the link id, the shop's host name and the status. The purchase price of a
spool stays the basis of print cost: nothing here changes a spool.

Only UAH prices are compared with each other and with what the owner paid. Other currencies are
stored and shown, never compared.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import re
import sqlite3
import threading
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx

from bambu_mcp.catalogue import Catalogue, Line
from bambu_mcp.prices import hotline
from bambu_mcp.prices.extract import extract, to_minor
from bambu_mcp.prices.fetch import Resolver, check_url, default_resolver, fetch
from bambu_mcp.prices.settings import PricesSettings
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import PriceCheck, PriceLink, PriceOffer, Spool

log = logging.getLogger(__name__)

UAH = "UAH"
DUE_AFTER = timedelta(hours=20)  # the daily run skips a link checked more recently than this
KEEP_FOR = timedelta(days=400)  # price history kept
MANUAL_EVERY = timedelta(minutes=10)  # «Проверить сейчас»: at most once per link in this time
TREND = timedelta(days=30)  # the drop rule's window and the API's trend_30d
CURRENT_FOR = timedelta(days=14)  # a price older than this is not "current" for the best price and the badge
DROP_AGAIN_AFTER = timedelta(days=30)  # a drop note at the same or a higher price is not repeated within this
CHEAPER_MIN_PCT = 5  # the list badge shows from this many percent under the price paid
NET_G_MAX = 10_000
PRICE_UAH_MAX = 100_000
# A UAH price per kilogram under this is suspicious: a placeholder price (1 UAH, "ask for the price"), a
# per-gram or per-metre price, a parse slip. The cheapest real filament in Ukrainian shops is
# about 300 UAH/kg (2026), so 50 UAH/kg is far below anything genuine. Such a check is stored and
# shown with a mark («подозрительная цена»), never the best price, the list badge or a drop note.
SUSPICIOUS_PER_KG_MINOR = 50_00
PRICED = ("ok", "manual")  # statuses that carry a price
HOTLINE = "hotline.ua"
# A hotline group page (all colours of a line): /ua/computer/<category>/<n>-<m>/. It has no offers.
_GROUP_PAGE = re.compile(r"/(?:(?:ua|uk|ru)/)?computer/[^/]+/\d+-\d+/?")
GROUP_HINT = "нужна ссылка на конкретный товар (цвет), не на группу"
_DROP_META = "price-drop:{}"
# One page parse at a time, process-wide: a parse of a 3 MB page may take tens of MB, and the
# service runs under MemoryMax=200M. A thread lock (not an asyncio one) so it is loop-agnostic.
_PARSE_SLOT = threading.Lock()

# check_url's reasons, for the owner.
_URL_REASONS = {
    "empty url": "пустая ссылка",
    "url too long": "ссылка длиннее 2000 символов",
    "whitespace in url": "в ссылке пробелы или переносы строк",
    "bad url": "ссылка не читается",
    "not https": "нужна ссылка https://",
    "userinfo in url": "в ссылке логин или пароль",
    "port not allowed": "в ссылке другой порт, нужен обычный https",
    "no host": "в ссылке нет адреса сайта",
    "literal ip": "нужно имя сайта, а не IP-адрес",
    "not a public host name": "нужно имя сайта в интернете",
}


class PriceRefused(Exception):
    """A refused price action: ``str(exc)`` is the Russian reason for the owner, ``code`` names it."""

    def __init__(self, code: str, text: str) -> None:
        super().__init__(text)
        self.code = code
        self.text = text


def _utc_now() -> datetime:
    return datetime.now(UTC)


def is_hotline(host: str | None) -> bool:
    host = (host or "").lower().removeprefix("www.")
    return host == HOTLINE or host.endswith("." + HOTLINE)


def link_refusal(url: object) -> str | None:
    """Why the owner's URL can't be a price link (Russian), or None."""
    reason = check_url(url)  # type: ignore[arg-type]
    if reason is not None:
        return _URL_REASONS.get(reason, f"ссылка не подходит ({reason})")
    parts = urlsplit(str(url))
    if is_hotline(parts.hostname) and _GROUP_PAGE.fullmatch(parts.path):
        return GROUP_HINT
    return None


# -- per kilogram ------------------------------------------------------------------


def grams(link: PriceLink, line: Line | None, spool: Spool | None) -> float | None:
    """Net grams of the listing: the link's own, else the line's spool kind of the spool, else the
    line's first kind, else the spool's net grams. None when unknown."""
    if link.net_g:
        return float(link.net_g)
    if line is not None and line.spools:
        kind = line.spool(spool.spool_kind) if spool is not None and spool.spool_kind else None
        return float((kind or line.spools[0]).net_g)
    if spool is not None and spool.net_g > 0:
        return float(spool.net_g)
    return None


def per_kg(price_minor: int | None, link: PriceLink, line: Line | None, spool: Spool | None) -> int | None:
    """A price per kilogram in minor units, None when the price or the grams are unknown."""
    g = grams(link, line, spool)
    if price_minor is None or g is None or g <= 0:
        return None
    return round(price_minor * 1000 / g)


def paid_per_kg(spool: Spool) -> int | None:
    """What the owner paid per kilogram for the spool, minor units of the spool's currency."""
    if spool.price_uah <= 0 or spool.net_g <= 0:
        return None
    return round(spool.price_uah * 100 * 1000 / spool.net_g)


def last_bought(store: Store, line_id: str, colour_slug: str | None) -> Spool | None:
    """The owner's latest purchase of the line (and colour, when the link names one)."""
    spools = [s for s in store.spools(active_only=False)
              if s.line_id == line_id and (colour_slug is None or s.colour_slug == colour_slug)]
    return max(spools, key=lambda s: (s.bought_on or "", s.id), default=None)


# -- one check ----------------------------------------------------------------------


def _offers(shops: list[hotline.ShopOffer]) -> list[PriceOffer]:
    return [PriceOffer(o.shop, o.website, to_minor(o.price), o.url, o.shipping) for o in shops]


def _store_result(store: Store, link: PriceLink, at: datetime, quote: Any,
                  shops: list[hotline.ShopOffer] | None, hotline_page: bool) -> PriceCheck:
    offers = _offers(shops) if shops else []
    with store.transaction():
        if quote is None and not offers:
            check = store.add_price_check(link.id, status="no_price", checked_at=at, reason="no price on the page")
        else:
            price = min(o.price_minor for o in offers) if offers else to_minor(quote.price)
            high = to_minor(quote.high) if quote is not None and quote.high is not None else None
            if high is None and offers:
                high = max(o.price_minor for o in offers)
            count = quote.offers if quote is not None and quote.offers is not None else (len(offers) or None)
            in_stock = quote.in_stock if quote is not None else None
            if offers:
                in_stock = True
            currency = UAH if offers else quote.currency
            check = store.add_price_check(link.id, status="ok", checked_at=at, price_minor=price, high_minor=high,
                                          currency=currency, offers=count, in_stock=in_stock)
        if hotline_page:
            store.replace_price_offers(check.id, offers)  # only the latest list is kept, [] clears it
    return check


async def check_link(
    store: Store,
    client: httpx.AsyncClient,
    settings: PricesSettings,
    link: PriceLink,
    *,
    now: datetime | None = None,
    resolver: Resolver = default_resolver,
    clock: Callable[[], datetime] | None = None,
) -> PriceCheck:
    """Fetch one link and store its check, stamped ``now`` or, by default, the time the page came
    (``clock()``). A hotline product page also stores its shop offers. ``LinkGone`` when the link
    was removed while its page was fetched (nothing is stored)."""
    stamp = (lambda: now) if now is not None else (clock or _utc_now)
    try:  # the fetched body is only referenced inside _store_fetched, dropped once parsed
        box: list[Any] = []
        try:
            box.append(await fetch(link.url, client=client, settings=settings, resolver=resolver))
        except ValueError as exc:
            if str(exc).startswith("unsafe prices client"):
                raise  # a wiring bug, not a page
            log.exception("prices: fetching link %d failed", link.id)
            check = store.add_price_check(link.id, status="error", checked_at=stamp(), reason="fetch failed")
        except Exception:  # an odd response httpx or the decoder did not expect
            log.exception("prices: fetching link %d failed", link.id)
            check = store.add_price_check(link.id, status="error", checked_at=stamp(), reason="fetch failed")
        else:  # popped: only _store_fetched holds the body, and drops it once parsed
            check = await _store_fetched(store, link, box.pop(), stamp())
    except KeyError:
        if store.price_link(link.id) is None:
            raise LinkGone(link.id) from None
        raise
    log.info("price check of link %d on %s: %s", link.id, link.host, check.status)
    return check


def _parse(html: str, host: str, hotline_page: bool) -> tuple[Any, list[hotline.ShopOffer] | None]:
    """The page's quote and, for hotline, its shops. In a worker thread, one page at a time."""
    with _PARSE_SLOT:
        quote = extract(html, host=host)
        shops = hotline.offers(html) if hotline_page else None
    return quote, shops


async def _store_fetched(store: Store, link: PriceLink, fetched: Any, at: datetime) -> PriceCheck:
    if fetched.status != "ok" or fetched.html is None:
        status = "blocked" if fetched.status == "blocked" else "error"
        return store.add_price_check(link.id, status=status, checked_at=at, reason=fetched.reason or status)
    host = (urlsplit(fetched.final_url).hostname or link.host).lower()
    html = fetched.html
    del fetched
    hotline_page = is_hotline(host)
    try:
        quote, shops = await asyncio.to_thread(_parse, html, host, hotline_page)
    except Exception:  # a parser bug on an odd page: stored as a failed check, not raised
        log.exception("prices: parsing the page of link %d failed", link.id)
        return store.add_price_check(link.id, status="error", checked_at=at, reason="parse failed")
    finally:
        del html  # the body is not kept
    try:
        return _store_result(store, link, at, quote, shops, hotline_page)
    except KeyError:
        raise  # the link is gone (LinkGone in check_link)
    except Exception:  # a value the store refuses
        log.exception("prices: storing the check of link %d failed", link.id)
        return store.add_price_check(link.id, status="error", checked_at=at, reason="bad price data")


# -- the daily run -------------------------------------------------------------------


class LinkBusy(Exception):
    """The link is being checked right now."""


class LinkGone(Exception):
    """The link was removed while its page was fetched."""


class HostLocks:
    """At most one request at a time per shop, and one check at a time per link, shared by the
    daily run and the owner's manual checks."""

    def __init__(self) -> None:
        self._hosts: dict[str, asyncio.Lock] = {}
        self.busy: set[int] = set()

    def claim(self, link: PriceLink) -> None:
        if link.id in self.busy:
            raise LinkBusy(link.id)
        self.busy.add(link.id)

    def release(self, link: PriceLink) -> None:
        self.busy.discard(link.id)

    @contextlib.asynccontextmanager
    async def host(self, link: PriceLink) -> AsyncIterator[None]:
        # Keyed by the link's own host: a redirect to another host (a CDN, a sister shop) is not
        # covered. Only an overlap of the daily run with a manual check could then meet there.
        lock = self._hosts.setdefault(link.host, asyncio.Lock())
        async with lock:
            yield

    @contextlib.asynccontextmanager
    async def hold(self, link: PriceLink) -> AsyncIterator[None]:
        """Claim the link (``LinkBusy`` when it is claimed already), then wait for its shop."""
        self.claim(link)
        try:
            async with self.host(link):
                yield
        finally:
            self.release(link)


def is_due(store: Store, link: PriceLink, now: datetime) -> bool:
    last = store.last_price_check(link.id)
    return last is None or now - last.checked_at >= DUE_AFTER


async def run_once(
    store: Store,
    client: httpx.AsyncClient,
    settings: PricesSettings,
    now: datetime,
    *,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    resolver: Resolver = default_resolver,
    locks: HostLocks | None = None,
    clock: Callable[[], datetime] | None = None,
) -> list[PriceCheck]:
    """Check every fetched (non-manual) link last checked 20 h or more ago, one after another with
    ``spacing_s`` between them. Then drop history older than 400 days. A failing link is logged and
    skipped, a link being checked by the owner right now is skipped, a link removed during the run
    is never fetched. ``now`` decides what is due, each check is stamped with ``clock()`` when it
    is stored (the actual check time)."""
    locks = locks or HostLocks()
    clock = clock or _utc_now
    due = [link for link in store.price_links() if not link.manual and is_due(store, link, now)]
    out: list[PriceCheck] = []
    started = False
    for link in due:
        if link.id in locks.busy or not is_due(store, link, now):
            continue  # the owner checks it right now, or did meanwhile
        if started:
            await sleep(settings.spacing_s)
        started = True
        try:
            async with locks.hold(link):
                # Removed while the run waited (the claim above now keeps remove_link out), or
                # checked by the owner meanwhile: no request.
                if store.price_link(link.id) is None or not is_due(store, link, now):
                    continue
                out.append(await check_link(store, client, settings, link, now=None, resolver=resolver,
                                            clock=clock))
        except LinkBusy:
            continue
        except LinkGone:
            log.info("price link %d was removed during its check, nothing stored", link.id)
        except Exception:  # the store failed, a parser bug: the next one
            log.exception("price check of link %d failed", link.id)
    store.prune_price_checks(now - KEEP_FOR)
    return out


# -- drop notes --------------------------------------------------------------------------


@dataclass(frozen=True)
class Drop:
    """A price worth a Telegram note. Prices in minor units of UAH."""

    link: PriceLink
    check: PriceCheck
    line_title: str
    colour: str | None
    per_kg: int | None
    was: int | None  # the lowest price of the 30 days before when this one is under it, else None
    paid_per_kg: int | None  # the owner's last purchase per kg of the line and colour
    dedupe: str


def _priced_uah(check: PriceCheck) -> bool:
    return check.status in PRICED and check.currency == UAH and check.price_minor is not None


def _last_note(store: Store, link_id: int) -> tuple[int, datetime] | None:
    """(price, checked_at) of the open drop episode's last note for the link, None when none is open."""
    raw = store.get_meta(_DROP_META.format(link_id))
    try:
        last = json.loads(raw) if raw else None
        return (int(last["price"]), datetime.fromisoformat(last["at"])) if isinstance(last, dict) else None
    except (ValueError, KeyError, TypeError):
        return None


def _quiet(store: Store, link_id: int, price: int, at: datetime, pct: int, qualifies: bool) -> bool:
    """Whether the check stays without a note: one note per link per drop episode.

    An episode starts with a note. It ends 30 days after its last note, or when the price no longer
    qualifies and has risen ``pct`` % above the last noted price (the meta is cleared then). Inside
    it, a new note needs a further ``pct`` % fall from the last noted price, so a shop list moving by
    a few kopecks, or a price wobbling around the threshold, never notes again."""
    last = _last_note(store, link_id)
    if last is not None:
        noted, noted_at = last
        if at - noted_at >= DROP_AGAIN_AFTER:
            store.set_meta(_DROP_META.format(link_id), "")
        elif not qualifies:
            if price >= noted * (100 + pct) / 100:
                store.set_meta(_DROP_META.format(link_id), "")
            return True
        else:
            return price > noted * (100 - pct) / 100
    return not qualifies


def mark_noted(store: Store, drop: Drop) -> None:
    store.set_meta(_DROP_META.format(drop.link.id),
                   json.dumps({"price": drop.check.price_minor, "at": drop.check.checked_at.isoformat()}))


def drops(store: Store, checks: Iterable[PriceCheck], settings: PricesSettings, *,
          catalogue: Catalogue | None = None) -> list[Drop]:
    """The checks worth a note: an in-stock UAH price at least ``drop_alert_pct`` % under the lowest
    price of the 30 days before it, or its per-kg price that much under the owner's last purchase
    per kg of the same line and colour (UAH only). One note per link per drop episode (``_quiet``):
    small moves after a note stay quiet. [] when ``drop_alert_pct`` is 0."""
    pct = settings.drop_alert_pct
    if pct <= 0:
        return []
    if catalogue is None:
        from bambu_mcp.catalogue.local import catalogue_for

        catalogue = catalogue_for(store)
    factor = (100 - pct) / 100
    out: list[Drop] = []
    for check in checks:
        if check.status != "ok" or not _priced_uah(check) or check.in_stock is False:
            continue
        link = store.price_link(check.link_id)
        if link is None:
            continue
        price = check.price_minor
        assert price is not None
        before = [c.price_minor for c in store.price_checks(link.id, since=check.checked_at - TREND)
                  if c.id != check.id and (c.checked_at, c.id) < (check.checked_at, check.id) and _priced_uah(c)]
        was = min(before) if before else None  # type: ignore[type-var]
        line = catalogue.lines.get(link.line_id)
        spool = last_bought(store, link.line_id, link.colour_slug)
        per = per_kg(price, link, line, spool)
        if suspicious(per, check.currency):
            continue  # a placeholder or a slip, never a note
        paid = paid_per_kg(spool) if spool is not None and spool.currency == UAH else None
        under_trend = was is not None and price <= was * factor
        under_paid = paid is not None and per is not None and per <= paid * factor
        if _quiet(store, link.id, price, check.checked_at, pct, under_trend or under_paid):
            continue
        title = f"{line.name} {line.brand}" if line is not None else link.line_id
        colour = spool.color_name if spool is not None and link.colour_slug else link.colour_slug
        out.append(Drop(link, check, title, colour, per, was if under_trend else None, paid, f"price-drop|{link.id}|{price}"))
    return out


# -- what the tab and the tools show -----------------------------------------------------


def suspicious(per_kg_minor: int | None, currency: str | None) -> bool:
    """A UAH price per kg under ``SUSPICIOUS_PER_KG_MINOR``: shown with a mark, never compared."""
    return currency == UAH and per_kg_minor is not None and per_kg_minor < SUSPICIOUS_PER_KG_MINOR


def major(minor: int | None) -> float | None:
    return None if minor is None else round(minor / 100, 2)


def current_check(store: Store, link_id: int, now: datetime) -> PriceCheck | None:
    """The link's newest priced check (ok or manual) of the last 14 days, None when there is none."""
    priced = [c for c in store.price_checks(link_id, since=now - CURRENT_FOR) if c.status in PRICED
              and c.price_minor is not None]
    return priced[-1] if priced else None


def check_entry(check: PriceCheck | None) -> dict[str, Any] | None:
    if check is None:
        return None
    return {"id": check.id, "link_id": check.link_id, "status": check.status, "price": major(check.price_minor), "high": major(check.high_minor),
            "currency": check.currency, "offers": check.offers, "in_stock": check.in_stock,
            "checked_at": check.checked_at.isoformat(), "reason": check.reason}


def link_entry(store: Store, link: PriceLink, line: Line | None, spool: Spool | None, now: datetime,
               checking: Iterable[int] = ()) -> dict[str, Any]:
    """One link for the tab and the tools: its last check, the current price per kg, the 30-day range
    and, for hotline, the shops of the last check."""
    last = store.last_price_check(link.id)
    current = current_check(store, link.id, now)
    priced = [c for c in store.price_checks(link.id, since=now - TREND) if c.status in PRICED and c.price_minor is not None]
    currency = current.currency if current is not None else (priced[-1].currency if priced else None)
    trend = [c.price_minor for c in priced if c.currency == currency]
    per = per_kg(current.price_minor, link, line, spool) if current is not None else None
    offers, offers_at = None, None
    if is_hotline(link.host):  # the shops of the newest ok check: a failed check after it keeps them shown
        good = [c for c in priced if c.status == "ok"]
        offers = [{"shop": o.shop, "website": o.website, "price": major(o.price_minor), "url": o.url,
                   "shipping": o.shipping} for o in (store.price_offers(good[-1].id) if good else [])]
        offers_at = good[-1].checked_at.isoformat() if good else None
    return {
        "id": link.id, "line_id": link.line_id, "colour_slug": link.colour_slug, "host": link.host, "url": link.url,
        "manual": link.manual, "net_g": link.net_g, "last": check_entry(last), "current": check_entry(current),
        "per_kg": major(per), "currency": current.currency if current is not None else None,
        "suspicious": suspicious(per, current.currency if current is not None else None),
        "trend_30d": {"min": major(min(trend)), "max": major(max(trend))} if trend else None,  # type: ignore[type-var]
        "offers": offers, "offers_checked_at": offers_at, "checking": link.id in set(checking),
    }


def matching_links(store: Store, line_id: str, colour_slug: str | None) -> list[PriceLink]:
    """The line's links for a colour: those of that colour and those for any colour. Without a colour: all."""
    return [link for link in store.price_links(line_id)
            if colour_slug is None or link.colour_slug in (None, colour_slug)]


def best_of(entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The cheapest current UAH price per kg among link entries, not out of stock."""
    usable = [e for e in entries if e["per_kg"] is not None and e["currency"] == UAH and not e.get("suspicious")
              and (e["current"] or {}).get("in_stock") is not False]
    if not usable:
        return None
    top = min(usable, key=lambda e: (e["per_kg"], e["id"]))
    return {"link_id": top["id"], "per_kg": top["per_kg"]}


def prices_view(store: Store, catalogue: Catalogue, line_id: str, colour_slug: str | None, now: datetime, *,
                spool: Spool | None = None, checking: Iterable[int] = ()) -> dict[str, Any]:
    """``GET /v1/prices``: the links of a line (and colour) and the best current price per kg.

    With a spool the links are those its card counts (``PriceIndex.links_for``): the spool's
    colour or any colour, so a spool without a colour sees only the links for any colour."""
    line = catalogue.lines.get(line_id)
    busy = set(checking)
    if spool is not None:
        links = [link for link in store.price_links(line_id)
                 if link.colour_slug is None or link.colour_slug == spool.colour_slug]
    else:
        links = matching_links(store, line_id, colour_slug)
    entries = [link_entry(store, link, line, spool, now, busy) for link in links]
    return {"links": entries, "best": best_of(entries)}


class PriceIndex:
    """Best current UAH prices per kg for many spools, links read once per line. Never raises:
    a failure gives None (logged), the list still shows."""

    def __init__(self, store: Store, catalogue: Catalogue | None, now: datetime | None = None) -> None:
        self._store, self._catalogue, self._now = store, catalogue, now or _utc_now()
        self._links: dict[str, list[PriceLink]] | None = None
        self._current: dict[int, PriceCheck | None] = {}

    def _line_links(self, line_id: str) -> list[PriceLink]:
        if self._links is None:
            self._links = {}
            for link in self._store.price_links():
                self._links.setdefault(link.line_id, []).append(link)
        return self._links.get(line_id, [])

    def _current_of(self, link_id: int) -> PriceCheck | None:
        if link_id not in self._current:
            self._current[link_id] = current_check(self._store, link_id, self._now)
        return self._current[link_id]

    def links_for(self, spool: Spool) -> list[PriceLink]:
        """The links that apply to the spool: its line, its colour or any colour."""
        return [link for link in self._line_links(spool.line_id or "")
                if link.colour_slug is None or link.colour_slug == spool.colour_slug]

    def best(self, spool: Spool) -> int | None:
        """The cheapest current in-stock UAH price per kg (minor) of the spool's line and colour."""
        if not spool.line_id:
            return None
        try:
            line = self._catalogue.lines.get(spool.line_id) if self._catalogue is not None else None
            values = []
            for link in self.links_for(spool):
                check = self._current_of(link.id)
                if check is None or check.currency != UAH or check.in_stock is False:
                    continue
                value = per_kg(check.price_minor, link, line, spool)
                if value is not None and not suspicious(value, check.currency):
                    values.append(value)
            return min(values) if values else None
        except Exception:
            log.exception("prices: best price of spool %d failed", spool.id)
            return None

    def cheaper_pct(self, spool: Spool) -> int | None:
        """How many percent the best current price per kg is under what the spool cost per kg,
        rounded. Only a UAH spool, only from 5 %."""
        if spool.currency != UAH:
            return None
        paid, best = paid_per_kg(spool), self.best(spool)
        if paid is None or best is None or best >= paid:
            return None
        pct = round((paid - best) * 100 / paid)
        return pct if pct >= CHEAPER_MIN_PCT else None

    def card(self, spool: Spool) -> dict[str, Any] | None:
        """The spool card's ``prices``: None for a spool without a line."""
        if not spool.line_id:
            return None
        try:
            links = len(self.links_for(spool))
        except Exception:
            log.exception("prices: links of spool %d failed", spool.id)
            links = 0
        return {"best_per_kg": major(self.best(spool)), "paid_per_kg": major(paid_per_kg(spool)),
                "currency": spool.currency, "best_currency": UAH, "links": links}


# -- the service's side ------------------------------------------------------------------


def _price_minor(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str | Decimal):
        return None
    try:
        price = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        return None
    if not price.is_finite() or not 1 <= price <= PRICE_UAH_MAX:
        return None
    return to_minor(price)


class PriceTracker:
    """The service's price links: add, remove, a manual price, checks now and the daily run.

    Owns no client: the service creates the one client with ``prices.fetch.new_client`` and
    closes it. Without a client (or with ``[prices] enabled = false``) nothing is fetched.
    """

    def __init__(self, store: Store, settings: PricesSettings, client: httpx.AsyncClient | None, *,
                 clock: Callable[[], datetime] = _utc_now, sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
                 resolver: Resolver = default_resolver) -> None:
        self.store, self.settings, self.client = store, settings, client
        self._clock, self._sleep, self._resolver = clock, sleep, resolver
        self.locks = HostLocks()
        self._tasks: set[asyncio.Task] = set()
        self._closed = False  # set by aclose(): the service stops, no new check may start

    @property
    def available(self) -> bool:
        return self.client is not None and self.settings.enabled

    def checking(self) -> set[int]:
        return set(self.locks.busy)

    async def run_once(self) -> list[PriceCheck]:
        if not self.available:
            return []
        assert self.client is not None
        return await run_once(self.store, self.client, self.settings, self._clock(), sleep=self._sleep,
                              resolver=self._resolver, locks=self.locks, clock=self._clock)

    # -- links ----------------------------------------------------------------

    def add_link(self, line_id: str, url: str, *, colour_slug: str | None = None, net_g: int | None = None,
                 manual: bool = False, catalogue: Catalogue | None = None) -> PriceLink:
        from bambu_mcp.catalogue.local import catalogue_for
        from bambu_mcp.spool_edit import KbRefused, check_colour_slug

        if catalogue is None:
            catalogue = catalogue_for(self.store)
        if not isinstance(line_id, str) or line_id not in catalogue.lines:
            raise PriceRefused("line", f"Линейка {line_id} не найдена")
        refusal = link_refusal(url)
        if refusal is not None:
            raise PriceRefused("url", refusal)  # the hotline group hint stays as written
        if colour_slug is not None:
            try:
                check_colour_slug(colour_slug)
            except KbRefused as exc:
                raise PriceRefused("colour", str(exc)) from None
        if net_g is not None and (isinstance(net_g, bool) or not isinstance(net_g, int)
                                  or not 1 <= net_g <= NET_G_MAX):
            raise PriceRefused("net_g", f"Граммы в упаковке: целое число от 1 до {NET_G_MAX}")
        if not isinstance(manual, bool):
            raise PriceRefused("manual", "Не понял, только ли вручную")
        try:
            return self.store.add_price_link(line_id, url, colour_slug=colour_slug, net_g=net_g, manual=manual,
                                             now=self._clock())
        except sqlite3.IntegrityError:
            raise PriceRefused("duplicate", "Эта ссылка уже добавлена") from None

    def link(self, link_id: int) -> PriceLink:
        link = self.store.price_link(link_id) if isinstance(link_id, int) and not isinstance(link_id, bool) else None
        if link is None:
            raise PriceRefused("no_link", "Ссылка не найдена")
        return link

    def remove_link(self, link_id: int) -> None:
        link = self.link(link_id)
        if link.id in self.locks.busy:
            raise PriceRefused("busy", "Ссылку сейчас проверяют, удали через минуту")
        self.store.delete_price_link(link.id)

    def record_price(self, link_id: int, price_uah: object, in_stock: bool | None = None) -> PriceCheck:
        """A price the owner read on the page: for a manual link, or one the check can't read
        (blocked, error, no price)."""
        link = self.link(link_id)
        price = _price_minor(price_uah)
        if price is None:
            raise PriceRefused("price", f"Цена в гривнах: число от 1 до {PRICE_UAH_MAX}")
        if in_stock is not None and not isinstance(in_stock, bool):
            raise PriceRefused("in_stock", "Не понял, есть ли в наличии")
        last = self.store.last_price_check(link.id)
        if not link.manual and last is not None and last.status == "ok":
            raise PriceRefused("readable", "Цена этой ссылки читается сама. Нажми «Проверить сейчас»")
        return self.store.add_price_check(link.id, status="manual", checked_at=self._clock(), price_minor=price,
                                          currency=UAH, in_stock=in_stock)

    # -- checks now -----------------------------------------------------------

    def _ready(self, link: PriceLink) -> None:
        if not self.available or self._closed:
            raise PriceRefused("off", "Проверка цен выключена в настройках сервиса")
        if link.manual:
            raise PriceRefused("manual", "Эта ссылка только для ручной цены: введи цену")
        if link.id in self.locks.busy:
            raise PriceRefused("busy", "Эту ссылку уже проверяют")
        # The newest fetch, not the newest check: a manual price in between does not reset the limit.
        fetched = [c for c in self.store.price_checks(link.id, since=self._clock() - MANUAL_EVERY)
                   if c.status != "manual"]
        last = fetched[-1] if fetched else None
        if last is not None:
            left = MANUAL_EVERY - (self._clock() - last.checked_at)
            if left > timedelta(0):
                minutes = max(1, math.ceil(left.total_seconds() / 60))
                raise PriceRefused("too_soon", f"Ссылку проверяли недавно, снова можно через {minutes} мин")

    def start_check(self, link_id: int) -> asyncio.Task[PriceCheck]:
        """Start a manual check of one link (10-minute limit per link). ``PriceRefused`` when it
        can't run now. A caller that stops waiting with ``asyncio.wait`` leaves it running, one that
        awaits the task and is cancelled cancels it (no partial row, the claim is released)."""
        link = self.link(link_id)
        self._ready(link)
        self.locks.claim(link)  # taken now: a second press before the task runs is refused
        task = asyncio.create_task(self._manual_check(link), name=f"bambu-price-{link.id}")
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log.error("price check failed", exc_info=task.exception())

    async def _manual_check(self, link: PriceLink) -> PriceCheck:
        assert self.client is not None
        try:
            async with self.locks.host(link):
                return await check_link(self.store, self.client, self.settings, link, clock=self._clock,
                                        resolver=self._resolver)
        finally:
            self.locks.release(link)

    async def check_now(self, link_id: int | None = None) -> list[PriceCheck]:
        """Check one link now, or every fetched link that the 10-minute limit allows (one after
        another with the spacing). One link: ``PriceRefused`` when it can't run now."""
        if link_id is not None:
            return [await self.start_check(link_id)]
        if not self.available:
            raise PriceRefused("off", "Проверка цен выключена в настройках сервиса")
        out: list[PriceCheck] = []
        for link in self.store.price_links():
            try:
                self._ready(link)
            except PriceRefused:
                continue  # manual, checked less than 10 minutes ago, or being checked
            if out:
                await self._sleep(self.settings.spacing_s)
            try:
                task = self.start_check(link.id)
            except PriceRefused:
                continue  # removed or claimed during the pause
            out.append(await task)
        return out

    async def aclose(self) -> None:
        """Cancel checks still running and refuse new ones (the service stops)."""
        self._closed = True
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
