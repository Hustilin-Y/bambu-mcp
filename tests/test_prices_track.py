"""Price tracking: per-kg rules, one check, the daily run, drop notes, the tracker's manual actions."""

import asyncio
import ipaddress
import logging
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from prices_mock import StreamingMockTransport

from bambu_mcp.catalogue import Line, SpoolKind
from bambu_mcp.prices import track
from bambu_mcp.prices.settings import PricesSettings
from bambu_mcp.prices.track import (
    GROUP_HINT,
    HostLocks,
    PriceIndex,
    PriceRefused,
    PriceTracker,
    check_link,
    drops,
    link_refusal,
    mark_noted,
    per_kg,
    prices_view,
    run_once,
)
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import PriceLink, Spool

FIX = Path(__file__).parent / "fixtures" / "prices"
T0 = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
PUBLIC = ipaddress.ip_address("93.184.216.34")
SETTINGS = PricesSettings(timeout_s=5.0, spacing_s=5.0)
LINE = "sunlu-petg"  # built-in: one plastic spool kind of 1000 g


def page(price: str, currency: str = "UAH", stock: str = "InStock") -> str:
    return ('<html><head><script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer",'
            f'"price":"{price}","priceCurrency":"{currency}","availability":"http://schema.org/{stock}"'
            '}}</script></head><body>x</body></html>')


async def resolve(host: str):
    return [PUBLIC]


class Shop:
    """A MockTransport handler: page text per host name, requests recorded with their concurrency."""

    def __init__(self, pages: dict[str, str] | None = None, delay: float = 0.0) -> None:
        self.pages = pages or {}
        self.delay = delay
        self.requests: list[str] = []
        self.active: dict[str, int] = {}
        self.peak: dict[str, int] = {}

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.headers["host"]
        self.requests.append(name)
        self.active[name] = self.active.get(name, 0) + 1
        self.peak[name] = max(self.peak.get(name, 0), self.active[name])
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            body = self.pages.get(name)
            if body is None:
                return httpx.Response(404, text="no")
            return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})
        finally:
            self.active[name] -= 1


def client_for(shop: Shop) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=StreamingMockTransport(shop), trust_env=False)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def add(store, url, **kw):
    return store.add_price_link(kw.pop("line_id", LINE), url, now=T0 - timedelta(days=1), **kw)


def spool(**kw) -> Spool:
    base = dict(id=1, brand="SUNLU", material="PETG", color_name="чёрный", color_hex="#000000", filament_preset=None,
                price_uah=800.0, net_g=1000.0, remaining_g=500.0, active=True, line_id=LINE, colour_slug="black")
    return Spool(**{**base, **kw})


def run(coro):
    return asyncio.run(coro)


# -- link refusals --------------------------------------------------------------------


@pytest.mark.parametrize(("url", "words"), [
    ("http://shop.example.ua/p", "https"),
    ("https://shop.example.ua/" + "a" * 2000, "2000"),
    ("https://127.0.0.1/p", "IP"),
    ("https://hotline.ua/ua/computer/plastik-dlya-3d-printerov/12345-678/", GROUP_HINT),
    ("https://hotline.ua/computer/plastik/1-2", GROUP_HINT),
])
def test_link_refusal(url, words):
    reason = link_refusal(url)
    assert reason is not None and words in reason
    assert "—" not in reason and ";" not in reason


def test_link_refusal_accepts_products():
    assert link_refusal("https://hotline.ua/ua/computer-plastik-dlya-3d-printerov/bambu-lab-pla-basic/") is None
    assert link_refusal("https://3dreams.example.ua/product/pla/") is None


# -- per kg -----------------------------------------------------------------------------


def _link(net_g=None) -> PriceLink:
    return PriceLink(1, LINE, None, "https://s.example.ua/p", "s.example.ua", net_g, False, T0)


LINE_TWO = Line(id="x", brand="B", name="N", material="PLA",
                spools=(SpoolKind("cardboard", 1000.0, 150.0, "maker"), SpoolKind("refill", 750.0, 0.0, "maker")))


def test_per_kg_rules():
    s = spool(spool_kind="refill", net_g=500.0)
    assert per_kg(60000, _link(net_g=250), LINE_TWO, s) == 240000  # the link's own grams first
    assert per_kg(60000, _link(), LINE_TWO, s) == 80000  # the spool's kind of the line
    assert per_kg(60000, _link(), LINE_TWO, replace(s, spool_kind=None)) == 60000  # the line's first kind
    assert per_kg(60000, _link(), LINE_TWO, replace(s, spool_kind="masterspool")) == 60000
    assert per_kg(60000, _link(), None, s) == 120000  # no line: the spool's grams
    assert per_kg(60000, _link(), None, None) is None  # grams unknown
    assert per_kg(None, _link(), LINE_TWO, s) is None


# -- one check -------------------------------------------------------------------------


def test_check_link_ok_blocked_error(store):
    shop = Shop({"ok.example.ua": page("659"), "pow.example.ua": (FIX / "challenge_pow.html").read_text("utf-8")})
    ok, pow_, gone = (add(store, f"https://{h}/p") for h in ("ok.example.ua", "pow.example.ua", "gone.example.ua"))

    async def go():
        async with client_for(shop) as client:
            return [await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve) for link in (ok, pow_, gone)]

    a, b, c = run(go())
    assert (a.status, a.price_minor, a.currency, a.in_stock) == ("ok", 65900, "UAH", True)
    assert (b.status, b.price_minor, b.reason) == ("blocked", None, "challenge")
    assert (c.status, c.reason) == ("error", "http 404")


def test_check_link_no_price(store):
    shop = Shop({"np.example.ua": (FIX / "no_price.html").read_text("utf-8")})
    link = add(store, "https://np.example.ua/p")

    async def go():
        async with client_for(shop) as client:
            return await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)

    check = run(go())
    assert check.status == "no_price" and check.price_minor is None


def _hotline_page(low=790, high=900, count=2) -> str:
    nuxt = (FIX / "hotline_nuxt.html").read_text("utf-8")
    ld = ('<script type="application/ld+json">{"@type":"Product","offers":{"@type":"AggregateOffer",'
          f'"lowPrice":{low},"highPrice":{high},"offerCount":{count},"priceCurrency":"UAH"}}}}</script>')
    return nuxt.replace("<head>", "<head>" + ld)


def test_check_link_hotline_offers_replace_and_lowest(store):
    shop = Shop({"hotline.ua": _hotline_page()})
    link = add(store, "https://hotline.ua/ua/computer-plastik/bambu-pla-basic-jade-white/")

    async def go():
        async with client_for(shop) as client:
            first = await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)
            second = await check_link(store, client, SETTINGS, link, now=T0 + timedelta(days=1), resolver=resolve)
            return first, second

    first, second = run(go())
    assert (second.price_minor, second.high_minor, second.offers, second.currency) == (78400, 90000, 2, "UAH")
    offers = store.price_offers(second.id)
    assert [(o.price_minor, o.url) for o in offers] == [
        (78400, "https://hotline.ua/go/price/102/"), (79900, "https://hotline.ua/go/price/101/")]
    assert store.price_offers(first.id) == []  # only the latest list is kept


def test_check_link_hotline_without_state_keeps_aggregate(store):
    page_ = (FIX / "aggregate.html").read_text("utf-8")
    shop = Shop({"hotline.ua": page_})
    link = add(store, "https://hotline.ua/ua/computer-plastik/x/")

    async def go():
        async with client_for(shop) as client:
            return await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)

    check = run(go())
    assert (check.status, check.price_minor, check.offers) == ("ok", 78400, 1)
    assert store.price_offers(check.id) == []


def test_parsing_runs_off_the_event_loop(store, monkeypatch):
    calls = []
    real = asyncio.to_thread

    async def spy(func, *args, **kw):
        calls.append(func.__name__)
        return await real(func, *args, **kw)

    monkeypatch.setattr(track.asyncio, "to_thread", spy)
    shop = Shop({"hotline.ua": _hotline_page()})
    link = add(store, "https://hotline.ua/ua/computer-plastik/y/")

    async def go():
        async with client_for(shop) as client:
            await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)

    seen = []
    real_extract, real_offers = track.extract, track.hotline.offers
    monkeypatch.setattr(track, "extract", lambda *a, **kw: seen.append(threading.current_thread()) or real_extract(*a, **kw))
    monkeypatch.setattr(track.hotline, "offers", lambda *a, **kw: seen.append(threading.current_thread()) or real_offers(*a, **kw))
    run(go())
    assert calls == ["_parse"]  # extract and the hotline offers, one worker-thread call
    assert len(seen) == 2 and threading.main_thread() not in seen


# -- the daily run ---------------------------------------------------------------------


def test_run_once_skips_fresh_and_manual_links_and_spaces(store):
    shop = Shop({"a.example.ua": page("600"), "b.example.ua": page("700"), "c.example.ua": page("800"),
                 "m.example.ua": page("1")})
    a, b, c = (add(store, f"https://{h}.example.ua/p") for h in "abc")
    add(store, "https://m.example.ua/p", manual=True)
    store.add_price_check(b.id, status="ok", checked_at=T0 - timedelta(hours=3), price_minor=70000, currency="UAH")
    store.add_price_check(c.id, status="error", checked_at=T0 - timedelta(hours=21), reason="timeout")
    store.add_price_check(a.id, status="ok", checked_at=T0 - timedelta(days=401), price_minor=1, currency="UAH")
    slept = []

    async def sleep(s):
        slept.append(s)

    async def go():
        async with client_for(shop) as client:
            return await run_once(store, client, SETTINGS, T0, sleep=sleep, resolver=resolve)

    checks = run(go())
    assert [c_.link_id for c_ in checks] == [a.id, c.id]
    assert shop.requests == ["a.example.ua", "c.example.ua"]  # b is fresh, m is manual
    assert slept == [5.0]  # between the two, not before the first
    assert [x.price_minor for x in store.price_checks(a.id)] == [60000]  # the 401-day-old check was pruned


def test_run_once_survives_a_failing_link(store, monkeypatch):
    shop = Shop({"a.example.ua": page("600"), "b.example.ua": page("700")})
    a, b = (add(store, f"https://{h}.example.ua/p") for h in "ab")
    real = track.check_link

    async def flaky(store_, client, settings, link, **kw):
        if link.id == a.id:
            raise RuntimeError("parser bug")
        return await real(store_, client, settings, link, **kw)

    monkeypatch.setattr(track, "check_link", flaky)

    async def go():
        async with client_for(shop) as client:
            return await run_once(store, client, SETTINGS, T0, sleep=lambda s: asyncio.sleep(0), resolver=resolve)

    assert [c.link_id for c in run(go())] == [b.id]


def test_same_shop_never_concurrent(store, tmp_path):
    """The daily run and a manual check of two links on one shop: never two requests at once there."""
    shop = Shop({"one.example.ua": page("600")}, delay=0.05)
    a = add(store, "https://one.example.ua/a")
    b = add(store, "https://one.example.ua/b")

    async def go():
        async with client_for(shop) as client:
            tracker = PriceTracker(store, replace(SETTINGS, spacing_s=0.0), client, clock=lambda: T0,
                                   resolver=resolve)
            manual = tracker.start_check(b.id)
            daily = asyncio.create_task(tracker.run_once())
            await asyncio.gather(manual, daily)

    run(go())
    assert shop.peak == {"one.example.ua": 1}
    assert len(shop.requests) == 2  # a by the run, b by the owner: the run skips a link being checked


def test_host_locks_refuse_a_claimed_link():
    locks = HostLocks()
    link = _link()

    async def go():
        async with locks.hold(link):
            with pytest.raises(track.LinkBusy):
                async with locks.hold(link):
                    pass
        assert locks.busy == set()

    run(go())


# -- drop notes ----------------------------------------------------------------------------


def _priced(store, link, price, at, status="ok", currency="UAH"):
    return store.add_price_check(link.id, status=status, checked_at=at, price_minor=price, currency=currency,
                                 in_stock=True)


def test_drops_off_by_default(store):
    link = add(store, "https://a.example.ua/p")
    _priced(store, link, 100000, T0 - timedelta(days=3))
    check = _priced(store, link, 10000, T0)
    assert drops(store, [check], PricesSettings()) == []


def test_drop_under_the_30_day_low_once_per_new_low(store):
    settings = PricesSettings(drop_alert_pct=10)
    link = add(store, "https://a.example.ua/p", colour_slug="black")
    _priced(store, link, 85000, T0 - timedelta(days=5))
    _priced(store, link, 60000, T0 - timedelta(days=31))  # outside the window
    small = _priced(store, link, 80000, T0 - timedelta(days=1))  # 6 % under: no note
    assert drops(store, [small], settings) == []
    check = _priced(store, link, 72000, T0)  # exactly 10 % under the low of the 30 days before (800)
    (drop,) = drops(store, [check], settings)
    assert drop.was == 80000
    assert drop.dedupe == f"price-drop|{link.id}|72000" and drop.line_title == "PETG SUNLU"
    assert drop.per_kg == 72000  # 1000 g, the line's spool kind
    mark_noted(store, drop)
    same = _priced(store, link, 72000, T0 + timedelta(days=1))
    assert drops(store, [same], settings) == []  # the same low again: no second note
    lower = _priced(store, link, 60000, T0 + timedelta(days=2))
    assert [d.check.id for d in drops(store, [lower], settings)] == [lower.id]


def test_drop_under_the_price_paid(store):
    settings = PricesSettings(drop_alert_pct=10)
    store.add_spool("SUNLU", "PETG", "чёрный", "#000000", None, 1000.0, 1000.0, line_id=LINE, colour_slug="black",
                    bought_on="2026-11-01")
    link = add(store, "https://a.example.ua/p", colour_slug="black")
    first = _priced(store, link, 89000, T0)  # no history, 11 % under the 1000 paid per kg
    (drop,) = drops(store, [first], settings)
    assert drop.was is None and drop.paid_per_kg == 100000 and drop.colour == "чёрный"
    other = add(store, "https://b.example.ua/p", colour_slug="white")  # another colour: nothing bought
    assert drops(store, [_priced(store, other, 50000, T0)], settings) == []


def test_a_drop_under_the_price_paid_only_does_not_claim_a_30_day_low(store):
    """«784, за 30 дней было от 700» contradicts itself: the note names what the price is under."""
    settings = PricesSettings(drop_alert_pct=10)
    store.add_spool("SUNLU", "PETG", "чёрный", "#000000", None, 1000.0, 1000.0, line_id=LINE, colour_slug="black",
                    bought_on="2026-11-01")
    link = add(store, "https://a.example.ua/p", colour_slug="black")
    _priced(store, link, 70000, T0 - timedelta(days=5))  # it was cheaper a few days ago
    (drop,) = drops(store, [_priced(store, link, 78400, T0)], settings)
    assert (drop.was, drop.paid_per_kg) == (None, 100000)


def test_drops_compare_only_uah_in_stock(store):
    settings = PricesSettings(drop_alert_pct=10)
    link = add(store, "https://a.example.ua/p")
    _priced(store, link, 100000, T0 - timedelta(days=2), currency="EUR")
    eur = _priced(store, link, 10000, T0, currency="EUR")
    assert drops(store, [eur], settings) == []
    _priced(store, link, 100000, T0 - timedelta(days=1))
    out = store.add_price_check(link.id, status="ok", checked_at=T0, price_minor=10000, currency="UAH", in_stock=False)
    assert drops(store, [out], settings) == []


# -- what the tab shows ---------------------------------------------------------------------


def test_prices_view_and_best(store):
    from bambu_mcp.catalogue.local import catalogue_for

    a = add(store, "https://a.example.ua/p", colour_slug="black")
    b = add(store, "https://b.example.ua/p", net_g=500)
    c = add(store, "https://c.example.ua/p", colour_slug="white")
    _priced(store, a, 90000, T0 - timedelta(days=10))
    _priced(store, a, 80000, T0 - timedelta(hours=1))
    store.add_price_check(a.id, status="error", checked_at=T0, reason="timeout")
    _priced(store, b, 45000, T0 - timedelta(hours=2))
    _priced(store, c, 10000, T0)
    view = prices_view(store, catalogue_for(store), LINE, "black", T0)
    assert [e["id"] for e in view["links"]] == [a.id, b.id]  # white is another colour
    ea, eb = view["links"]
    assert ea["last"]["status"] == "error" and ea["current"]["price"] == 800.0 and ea["per_kg"] == 800.0
    assert ea["trend_30d"] == {"min": 800.0, "max": 900.0} and ea["offers"] is None
    assert eb["per_kg"] == 900.0  # 450 for 500 g
    assert view["best"] == {"link_id": a.id, "per_kg": 800.0}
    assert len(prices_view(store, catalogue_for(store), LINE, None, T0)["links"]) == 3


def test_price_index_cheaper_pct(store):
    from bambu_mcp.catalogue.local import catalogue_for

    a = add(store, "https://a.example.ua/p", colour_slug="black")
    index = lambda: PriceIndex(store, catalogue_for(store), T0)  # noqa: E731
    assert index().cheaper_pct(spool()) is None  # no price yet
    _priced(store, a, 76000, T0 - timedelta(hours=1))
    assert index().cheaper_pct(spool()) == 5  # 760 per kg against 800 paid
    assert index().cheaper_pct(spool(price_uah=780.0)) is None  # under 5 %
    assert index().cheaper_pct(spool(currency="EUR")) is None  # another currency is never compared
    assert index().cheaper_pct(spool(colour_slug="white")) is None
    assert index().card(spool()) == {"best_per_kg": 760.0, "paid_per_kg": 800.0, "currency": "UAH",
                                     "best_currency": "UAH", "links": 1}
    assert index().card(spool(line_id=None)) is None
    _priced(store, a, 50000, T0 - timedelta(days=15))  # older than the current window: ignored
    store.add_price_check(a.id, status="ok", checked_at=T0, price_minor=70000, currency="UAH", in_stock=False)
    assert index().cheaper_pct(spool()) is None  # out of stock is not a best price


# -- the tracker's manual actions -------------------------------------------------------------


def tracker_for(store, shop=None, **kw) -> PriceTracker:
    client = client_for(shop or Shop()) if kw.pop("client", True) else None
    now = kw.pop("now", T0)
    return PriceTracker(store, kw.pop("settings", SETTINGS), client, clock=lambda: now, resolver=resolve, **kw)


def test_add_link_validation(store):
    t = tracker_for(store, client=False)
    cases = [
        ("nope-line", "https://a.example.ua/p", {}, "не найдена"),
        (LINE, "http://a.example.ua/p", {}, "https"),
        (LINE, "https://hotline.ua/ua/computer/plastik/1-2/", {}, "не на группу"),
        (LINE, "https://a.example.ua/p", {"colour_slug": "Black"}, "colour_slug"),
        (LINE, "https://a.example.ua/p", {"net_g": 0}, "Граммы"),
        (LINE, "https://a.example.ua/p", {"net_g": 20000}, "Граммы"),
    ]
    for line, url, kw, words in cases:
        with pytest.raises(PriceRefused) as exc:
            t.add_link(line, url, **kw)
        assert words in str(exc.value), (url, kw)
        assert "—" not in str(exc.value) and ";" not in str(exc.value)
    link = t.add_link(LINE, "https://a.example.ua/p", colour_slug="black", net_g=750)
    assert (link.colour_slug, link.net_g, link.host) == ("black", 750, "a.example.ua")
    with pytest.raises(PriceRefused, match="уже добавлена"):
        t.add_link(LINE, "https://a.example.ua/p")


def test_manual_check_limit_and_refusals(store):
    shop = Shop({"a.example.ua": page("650")})
    link = add(store, "https://a.example.ua/p")
    manual = add(store, "https://m.example.ua/p", manual=True)
    now = [T0]

    async def go():
        async with client_for(shop) as client:
            t = PriceTracker(store, SETTINGS, client, clock=lambda: now[0], resolver=resolve)
            (check,) = await t.check_now(link.id)
            assert check.price_minor == 65000
            now[0] = T0 + timedelta(minutes=4)
            with pytest.raises(PriceRefused) as exc:
                t.start_check(link.id)
            assert exc.value.code == "too_soon" and "через 6 мин" in exc.value.text
            with pytest.raises(PriceRefused) as exc:
                t.start_check(manual.id)
            assert exc.value.code == "manual"
            with pytest.raises(PriceRefused) as exc:
                t.start_check(999)
            assert exc.value.code == "no_link"
            now[0] = T0 + timedelta(minutes=10)
            first = t.start_check(link.id)
            with pytest.raises(PriceRefused) as exc:
                t.start_check(link.id)
            assert exc.value.code == "busy"
            await first
            assert await t.check_now() == []  # every link is within its 10 minutes now

    run(go())
    assert len(shop.requests) == 2


def test_check_refused_when_off(store):
    link = add(store, "https://a.example.ua/p")
    for t in (tracker_for(store, client=False), tracker_for(store, settings=PricesSettings(enabled=False))):
        with pytest.raises(PriceRefused) as exc:
            t.start_check(link.id)
        assert exc.value.code == "off"
        assert run(t.run_once()) == []


def test_record_price(store):
    t = tracker_for(store, client=False)
    blocked = add(store, "https://b.example.ua/p")
    store.add_price_check(blocked.id, status="blocked", checked_at=T0 - timedelta(hours=1), reason="challenge")
    check = t.record_price(blocked.id, "1 548,5".replace(" ", ""), in_stock=True)
    assert (check.status, check.price_minor, check.currency, check.in_stock) == ("manual", 154850, "UAH", True)
    readable = add(store, "https://r.example.ua/p")
    _priced(store, readable, 50000, T0)
    with pytest.raises(PriceRefused, match="читается сама"):
        t.record_price(readable.id, 500)
    for bad in (0, -5, 100001, "abc", True, float("nan")):
        with pytest.raises(PriceRefused) as exc:
            t.record_price(blocked.id, bad)
        assert exc.value.code == "price"
    manual = add(store, "https://m.example.ua/p", manual=True)
    assert t.record_price(manual.id, 99.99).price_minor == 9999
    t.remove_link(manual.id)
    with pytest.raises(PriceRefused) as exc:
        t.remove_link(manual.id)
    assert exc.value.code == "no_link"


# -- fix round 1 ---------------------------------------------------------------------------


def test_drop_notes_once_per_episode(store):
    """Hotline jitter after a note stays quiet: a further pct % fall or a rise and a new fall notes again."""
    settings = PricesSettings(drop_alert_pct=10)
    store.add_spool("SUNLU", "PETG", "чёрный", "#000000", None, 900.0, 1000.0, line_id=LINE, colour_slug="black",
                    bought_on="2026-11-01")
    link = add(store, "https://a.example.ua/p", colour_slug="black")
    at = [T0]

    def step(price):
        at[0] += timedelta(days=1)
        found = drops(store, [_priced(store, link, price, at[0])], settings)
        for d in found:
            mark_noted(store, d)
        return [d.check.price_minor for d in found]

    assert step(80500) == [80500]  # under 810 (900 paid, 10 %): the episode starts
    assert [step(p) for p in (80499, 80000, 79500, 81200, 80800, 80100)] == [[]] * 6  # jitter around it
    assert step(72400) == [72400]  # a further 10 % fall from 805
    assert step(80000) == []  # up 10 % from the note but still under the threshold: same episode
    assert step(90000) == []  # back above the threshold and 10 % over the last note: the episode ends
    assert step(80500) == [80500]  # a new fall after the episode ended: noted again


def test_drop_note_again_after_30_days(store):
    settings = PricesSettings(drop_alert_pct=10)
    store.add_spool("SUNLU", "PETG", "чёрный", "#000000", None, 900.0, 1000.0, line_id=LINE, bought_on="2026-11-01")
    link = add(store, "https://a.example.ua/p")
    (d,) = drops(store, [_priced(store, link, 80000, T0)], settings)
    mark_noted(store, d)
    assert drops(store, [_priced(store, link, 79900, T0 + timedelta(days=29))], settings) == []
    assert len(drops(store, [_priced(store, link, 79900, T0 + timedelta(days=31))], settings)) == 1


def test_run_skips_a_link_removed_during_the_pause(store, caplog):
    shop = Shop({"a.example.ua": page("600"), "b.example.ua": page("700")})
    a, b = (add(store, f"https://{h}.example.ua/p") for h in "ab")

    async def sleep(seconds):
        store.delete_price_link(b.id)  # the owner removes b while the run waits between links

    async def go():
        async with client_for(shop) as client:
            return await run_once(store, client, SETTINGS, T0, sleep=sleep, resolver=resolve)

    checks = run(go())
    assert [c.link_id for c in checks] == [a.id] and shop.requests == ["a.example.ua"]
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_run_survives_a_link_removed_during_its_fetch(store, caplog):
    caplog.set_level("INFO")
    link = add(store, "https://a.example.ua/p")

    async def handler(request):
        store.delete_price_link(link.id)  # the row goes while the page is on its way
        return httpx.Response(200, text=page("600"))

    async def go():
        async with httpx.AsyncClient(transport=StreamingMockTransport(handler), trust_env=False) as client:
            return await run_once(store, client, SETTINGS, T0, sleep=lambda s: asyncio.sleep(0), resolver=resolve)

    assert run(go()) == []
    assert not [r for r in caplog.records if r.levelname == "ERROR" or r.exc_info]
    assert any("removed during its check" in r.getMessage() for r in caplog.records)


def test_loop_checks_carry_the_time_of_the_fetch(store):
    shop = Shop({"a.example.ua": page("600"), "b.example.ua": page("700")})
    add(store, "https://a.example.ua/p")
    add(store, "https://b.example.ua/p")
    clock = [T0]

    async def sleep(seconds):
        clock[0] += timedelta(seconds=seconds)

    async def go():
        async with client_for(shop) as client:
            return await run_once(store, client, SETTINGS, T0, sleep=sleep, resolver=resolve, clock=lambda: clock[0])

    first, second = run(go())
    assert first.checked_at == T0 and second.checked_at == T0 + timedelta(seconds=5)


def test_hotline_shops_survive_a_failed_check(store):
    shop = Shop({"hotline.ua": _hotline_page()})
    link = add(store, "https://hotline.ua/ua/computer-plastik/z/")

    async def go():
        async with client_for(shop) as client:
            return await check_link(store, client, SETTINGS, link, now=T0 - timedelta(hours=2), resolver=resolve)

    good = run(go())
    store.add_price_check(link.id, status="error", checked_at=T0, reason="timeout")
    from bambu_mcp.catalogue.local import catalogue_for

    (entry,) = prices_view(store, catalogue_for(store), LINE, None, T0)["links"]
    assert entry["last"]["status"] == "error" and len(entry["offers"]) == 2
    assert entry["offers_checked_at"] == good.checked_at.isoformat()


def test_manual_price_does_not_reset_the_check_limit(store):
    link = add(store, "https://a.example.ua/p")
    t = tracker_for(store)
    store.add_price_check(link.id, status="blocked", checked_at=T0 - timedelta(minutes=2), reason="challenge")
    t.record_price(link.id, 500)
    with pytest.raises(PriceRefused) as exc:
        t.start_check(link.id)
    assert exc.value.code == "too_soon"


def test_closed_tracker_refuses_new_checks(store):
    link = add(store, "https://a.example.ua/p")
    t = tracker_for(store)
    run(t.aclose())
    with pytest.raises(PriceRefused) as exc:
        t.start_check(link.id)
    assert exc.value.code == "off"


def test_card_counts_only_the_links_the_best_price_uses(store):
    from bambu_mcp.catalogue.local import catalogue_for

    add(store, "https://a.example.ua/p", colour_slug="white")
    any_colour = add(store, "https://b.example.ua/p")
    _priced(store, any_colour, 70000, T0 - timedelta(hours=1))
    card = PriceIndex(store, catalogue_for(store), T0).card(spool(colour_slug=None))
    assert card["links"] == 1 and card["best_per_kg"] == 700.0


# -- final review: memory, failures, suspicious prices, the log line ------------------------


def test_two_checks_never_parse_at_the_same_time(store, monkeypatch):
    """Different shops are fetched in parallel, but only one page is parsed at a time."""
    active, peak = [0], [0]
    guard = threading.Lock()
    real = track.extract

    def slow_extract(*args, **kw):
        with guard:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.2)
        with guard:
            active[0] -= 1
        return real(*args, **kw)

    monkeypatch.setattr(track, "extract", slow_extract)
    shop = Shop({"a.example.ua": page("700"), "b.example.ua": page("710")})
    one, two = add(store, "https://a.example.ua/p"), add(store, "https://b.example.ua/p")

    async def go():
        async with client_for(shop) as client:
            return await asyncio.gather(*(check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)
                                          for link in (one, two)))

    checks = run(go())
    assert [c.status for c in checks] == ["ok", "ok"]
    assert peak[0] == 1


def test_a_parser_failure_is_stored_as_error(store, monkeypatch):
    def broken(*args, **kw):
        raise RuntimeError("parser bug")

    monkeypatch.setattr(track, "extract", broken)
    link = add(store, "https://a.example.ua/p")

    async def go():
        async with client_for(Shop({"a.example.ua": page("700")})) as client:
            return await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)

    check = run(go())
    assert (check.status, check.reason) == ("error", "parse failed")
    assert store.last_price_check(link.id).id == check.id  # the 10-minute limit sees it


def test_a_fetch_failure_is_stored_as_error(store, monkeypatch):
    async def broken(*args, **kw):
        raise UnicodeError("odd body")

    monkeypatch.setattr(track, "fetch", broken)
    link = add(store, "https://a.example.ua/p")

    async def go():
        async with client_for(Shop()) as client:
            return await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)

    check = run(go())
    assert (check.status, check.reason) == ("error", "fetch failed")


def test_odd_charset_and_absurd_prices_end_as_stored_checks(store):
    pages = {
        "idna.example.ua": page("700"),
        "huge.example.ua": page("100000000000000000000"),
        "exp.example.ua": page("700").replace('"700"', "1e30"),  # a JSON number, not a string
        "tiny.example.ua": page("0.004"),
        "cent.example.ua": page("0.99"),
        "max.example.ua": page("1000001"),
    }

    class Odd(Shop):
        async def __call__(self, request):
            if request.headers["host"] == "idna.example.ua":
                return httpx.Response(200, content=pages["idna.example.ua"].encode(),
                                      headers={"content-type": "text/html; charset=idna"})
            return await super().__call__(request)

    shop = Odd(pages)
    links = {host: add(store, f"https://{host}/p") for host in pages}

    async def go():
        async with client_for(shop) as client:
            return {host: await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)
                    for host, link in links.items()}

    got = run(go())
    assert (got["idna.example.ua"].status, got["idna.example.ua"].price_minor) == ("ok", 70000)
    for host in ("huge.example.ua", "exp.example.ua", "tiny.example.ua", "cent.example.ua", "max.example.ua"):
        assert got[host].status == "no_price", host


def test_suspicious_price_per_kg_is_marked_and_never_compared(store):
    from bambu_mcp.catalogue.local import catalogue_for

    assert track.SUSPICIOUS_PER_KG_MINOR == 5000
    settings = PricesSettings(drop_alert_pct=10)
    store.add_spool("SUNLU", "PETG", "чёрный", "#000000", None, 800.0, 1000.0, line_id=LINE, colour_slug="black",
                    bought_on="2026-11-01")
    cheap = add(store, "https://a.example.ua/p", colour_slug="black")
    real = add(store, "https://b.example.ua/p", colour_slug="black")
    _priced(store, real, 70000, T0 - timedelta(days=3))
    _priced(store, cheap, 60000, T0 - timedelta(days=3))
    placeholder = _priced(store, cheap, 4999, T0)  # 49.99 UAH for 1 kg
    edge = _priced(store, real, 5000, T0 - timedelta(hours=1))  # exactly 50 UAH/kg: not suspicious
    assert drops(store, [placeholder], settings) == []
    view = prices_view(store, catalogue_for(store), LINE, "black", T0)
    entry = {e["id"]: e for e in view["links"]}
    assert entry[cheap.id]["suspicious"] is True and entry[cheap.id]["per_kg"] == 49.99
    assert entry[real.id]["suspicious"] is False and entry[real.id]["per_kg"] == 50.0
    assert view["best"] == {"link_id": real.id, "per_kg": 50.0}
    index = PriceIndex(store, catalogue_for(store), T0)
    black = spool(id=store.spools(active_only=False)[0].id)
    assert index.best(black) == 5000
    assert edge.price_minor == 5000


def test_suspicious_only_for_uah():
    assert track.suspicious(4999, "UAH") is True
    assert track.suspicious(5000, "UAH") is False
    assert track.suspicious(100, "EUR") is False
    assert track.suspicious(None, "UAH") is False


def test_one_log_line_per_check_with_host_and_status(store, caplog):
    link = add(store, "https://a.example.ua/p?ref=owner&utm=x")
    caplog.set_level(logging.INFO, logger="bambu_mcp.prices.track")

    async def go():
        async with client_for(Shop({"a.example.ua": page("700")})) as client:
            return await check_link(store, client, SETTINGS, link, now=T0, resolver=resolve)

    run(go())
    lines = [r.getMessage() for r in caplog.records if r.name == "bambu_mcp.prices.track"]
    assert lines == [f"price check of link {link.id} on a.example.ua: ok"]
    assert "ref=" not in lines[0] and "/p" not in lines[0]
