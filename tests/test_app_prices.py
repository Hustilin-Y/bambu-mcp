"""The tab's price endpoints, the spool card's prices and the list's cheaper badge."""

import asyncio
import ipaddress
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from prices_mock import StreamingMockTransport
from starlette.applications import Starlette
from starlette.testclient import TestClient

from bambu_mcp import app_prices
from bambu_mcp.app_prices import price_routes
from bambu_mcp.config import Settings
from bambu_mcp.prices.settings import PricesSettings
from bambu_mcp.prices.track import PriceTracker
from bambu_mcp.store.db import Store

LINE = "sunlu-petg"
POW = (Path(__file__).parent / "fixtures" / "prices" / "challenge_pow.html").read_text("utf-8")


def page(price: str) -> str:
    return ('<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer",'
            f'"price":"{price}","priceCurrency":"UAH","availability":"https://schema.org/InStock"}}}}</script>')


async def resolve(host):
    return [ipaddress.ip_address("93.184.216.34")]


class Env:
    def __init__(self, tmp_path, delay=0.0):
        self.store = Store(tmp_path / "bambu.db")
        self.store.migrate()
        self.requests = []

        async def handler(request):
            self.requests.append(request.headers["host"])
            if delay:
                await asyncio.sleep(delay)
            if request.headers["host"] == "pow.example.ua":
                return httpx.Response(200, text=POW)
            return httpx.Response(200, text=page("700"))

        self.service = type("S", (), {})()
        http = httpx.AsyncClient(transport=StreamingMockTransport(handler), trust_env=False)
        self.service.prices = PriceTracker(self.store, PricesSettings(spacing_s=0.0), http, resolver=resolve)
        self.client = TestClient(Starlette(routes=price_routes(self.service, self.store)))

    def wait_checked(self):
        deadline = time.monotonic() + 5
        while self.service.prices.checking() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not self.service.prices.checking()


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    with e.client:
        yield e
    e.store.close()


def test_add_view_check_price_remove(env):
    c = env.client
    r = c.post("/v1/price-links", json={"line_id": LINE, "url": "https://shop.example.ua/p", "colour_slug": "black"})
    assert r.status_code == 200, r.text
    body = r.json()
    link_id = body["link"]["id"]
    assert body["checking"] is True and body["link"]["host"] == "shop.example.ua"
    env.wait_checked()
    view = c.get("/v1/prices", params={"line_id": LINE, "colour_slug": "black"}).json()
    (entry,) = view["links"]
    assert set(entry) >= {"id", "host", "url", "manual", "net_g", "last", "per_kg", "trend_30d", "offers"}
    assert set(entry["last"]) >= {"status", "price", "high", "offers", "in_stock", "checked_at", "reason"}
    assert entry["last"]["status"] == "ok" and entry["per_kg"] == 700.0 and entry["checking"] is False
    assert entry["trend_30d"] == {"min": 700.0, "max": 700.0}
    assert view["best"] == {"link_id": link_id, "per_kg": 700.0}

    r = c.post(f"/v1/price-links/{link_id}/check")
    assert r.status_code == 409 and "снова можно через" in r.json()["error"]
    r = c.post(f"/v1/price-links/{link_id}/price", json={"price_uah": 650})
    assert r.status_code == 409 and "читается сама" in r.json()["error"]

    r = c.post("/v1/price-links", json={"line_id": LINE, "url": "https://pow.example.ua/p"})
    pow_id = r.json()["link"]["id"]
    env.wait_checked()
    r = c.post(f"/v1/price-links/{pow_id}/price", json={"price_uah": 640.5, "in_stock": True})
    assert r.status_code == 200 and r.json()["check"]["status"] == "manual"
    assert r.json()["link"]["current"]["price"] == 640.5
    view = c.get("/v1/prices", params={"line_id": LINE}).json()
    assert view["best"] == {"link_id": pow_id, "per_kg": 640.5}

    assert c.post(f"/v1/price-links/{link_id}/remove").json() == {"removed": True}
    r = c.post(f"/v1/price-links/{link_id}/remove")
    assert r.status_code == 404 and r.json()["error"] == "Ссылка не найдена"


def test_check_answers_now_or_202(env, monkeypatch):
    link = env.store.add_price_link(LINE, "https://shop.example.ua/p")
    r = env.client.post(f"/v1/price-links/{link.id}/check")
    assert r.status_code == 200 and r.json()["check"]["price"] == 700.0 and r.json()["link"]["id"] == link.id


def test_slow_check_goes_on_after_202(tmp_path, monkeypatch):
    monkeypatch.setattr(app_prices, "CHECK_WAIT_S", 0.05)
    e = Env(tmp_path, delay=0.3)
    with e.client:
        link = e.store.add_price_link(LINE, "https://shop.example.ua/p")
        r = e.client.post(f"/v1/price-links/{link.id}/check")
        assert r.status_code == 202 and r.json()["pending"] is True and r.json()["link"]["checking"] is True
        r = e.client.post(f"/v1/price-links/{link.id}/check")
        assert r.status_code == 409 and r.json()["error"] == "Эту ссылку уже проверяют"
        e.wait_checked()
        assert e.store.last_price_check(link.id).price_minor == 70000
    e.store.close()


@pytest.mark.parametrize(("path", "body", "words"), [
    ("/v1/price-links", {"line_id": LINE, "url": "http://shop.example.ua/p"}, "https"),
    ("/v1/price-links", {"line_id": LINE, "url": "https://shop.example.ua/" + "a" * 2001}, "2000"),
    ("/v1/price-links", {"line_id": LINE, "url": "https://hotline.ua/ua/computer/plastik/1-2/"}, "не на группу"),
    ("/v1/price-links", {"line_id": "nope", "url": "https://shop.example.ua/p"}, "не найдена"),
    ("/v1/price-links", {"line_id": LINE, "url": "https://shop.example.ua/p", "net_g": 0}, "Граммы"),
    ("/v1/price-links", {"line_id": LINE, "url": "https://shop.example.ua/p", "cookie": "x"}, "Не понял"),
    ("/v1/price-links", {"line_id": ["x"], "url": "https://shop.example.ua/p"}, "не найдена"),
    ("/v1/price-links/1/price", {"price_uah": 0}, "Ссылка не найдена"),
    ("/v1/price-links/1/price", {}, "Не понял цену"),
])
def test_refusals_are_russian_400s(env, path, body, words):
    r = env.client.post(path, json=body)
    assert r.status_code in (400, 404), r.text
    error = r.json()["error"]
    assert words in error and "—" not in error and ";" not in error
    assert env.requests == []


def test_view_needs_a_line(env):
    assert env.client.get("/v1/prices").status_code == 400
    assert env.client.get("/v1/prices", params={"line_id": "../x"}).status_code == 400
    assert env.client.get("/v1/prices", params={"line_id": LINE}).json() == {"links": [], "best": None}


def test_routes_are_mounted_for_the_tab(tmp_path):
    from bambu_mcp.app_api import app_routes

    paths = {r.path for r in app_routes(object(), Store(tmp_path / "x.db"), Settings(data_dir=tmp_path), None)}
    assert {"/v1/prices", "/v1/price-links", "/v1/price-links/{link_id:int}/check"} <= paths


def test_without_a_tracker_writes_are_refused(tmp_path):
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    client = TestClient(Starlette(routes=price_routes(object(), store)))
    r = client.post("/v1/price-links", json={"line_id": LINE, "url": "https://shop.example.ua/p"})
    assert r.status_code == 409 and r.json()["error"] == "Цены сейчас недоступны"
    assert client.get("/v1/prices", params={"line_id": LINE}).status_code == 200
    store.close()


# -- the spool card and the list -----------------------------------------------------------


def test_card_prices_and_cheaper_badge(tmp_path):
    from bambu_mcp.app_spools import inventory
    from bambu_mcp.printer.state import PrinterState
    from bambu_mcp.spool_card import card

    store = Store(tmp_path / "bambu.db")
    store.migrate()
    settings = Settings(data_dir=tmp_path)
    service = type("S", (), {"state": PrinterState.empty()})()
    sid = store.add_spool("SUNLU", "PETG", "чёрный", "#000000", None, 800.0, 1000.0, line_id=LINE,
                          colour_slug="black")
    free = store.add_spool("SUNLU", "PETG", "белый", "#FFFFFF", None, 800.0, 1000.0)
    spools = {s.id: s for s in store.spools(active_only=False)}
    assert card(spools[free], store, settings, service)["prices"] is None
    assert card(spools[sid], store, settings, service)["prices"] == {
        "best_per_kg": None, "paid_per_kg": 800.0, "currency": "UAH", "best_currency": "UAH", "links": 0}
    link = store.add_price_link(LINE, "https://shop.example.ua/p", colour_slug="black")
    store.add_price_check(link.id, status="ok", checked_at=datetime.now(UTC) - timedelta(hours=1),
                          price_minor=70000, currency="UAH", in_stock=True)
    shown = card(spools[sid], store, settings, service)
    assert shown["prices"]["best_per_kg"] == 700.0 and shown["prices"]["links"] == 1
    assert shown["spool"]["cheaper_pct"] == 12  # 700 against 800 paid
    listed = {s["id"]: s for s in inventory(store, settings, False, service)["spools"]}
    assert listed[sid]["cheaper_pct"] == 12 and listed[free]["cheaper_pct"] is None
    store.close()


def test_view_per_kg_with_the_spool_matches_the_card(env):
    """A line whose kinds differ: with spool_id the section uses the spool's kind, as the card does."""
    store = env.store
    store.put_local_line("own-pla", {"brand": "Own", "name": "PLA", "material": "PLA",
                                     "spool": [{"kind": "cardboard", "net_g": 1000, "tare_g": 150, "tare_source": "maker"},
                                               {"kind": "refill", "net_g": 500, "tare_g": 0, "tare_source": "maker"}]})
    sid = store.add_spool("Own", "PLA", "red", "#FF0000", None, 600.0, 500.0, line_id="own-pla", spool_kind="refill")
    link = store.add_price_link("own-pla", "https://shop.example.ua/r")
    store.add_price_check(link.id, status="ok", checked_at=datetime.now(UTC), price_minor=25000, currency="UAH")
    plain = env.client.get("/v1/prices", params={"line_id": "own-pla"}).json()
    assert plain["links"][0]["per_kg"] == 250.0  # the line's first kind, 1000 g
    with_spool = env.client.get("/v1/prices", params={"line_id": "own-pla", "spool_id": str(sid)}).json()
    assert with_spool["links"][0]["per_kg"] == 500.0 and with_spool["best"]["per_kg"] == 500.0
    assert env.client.get("/v1/prices", params={"line_id": "own-pla", "spool_id": "x"}).status_code == 400
    gone = env.client.get("/v1/prices", params={"line_id": "own-pla", "spool_id": "999"})
    assert gone.status_code == 200  # an unknown spool is ignored: the line's view, as without it
    assert gone.json() == plain
    assert env.client.get("/v1/prices", params={"line_id": "own-pla", "colour_slug": ""}).status_code == 200


def test_view_with_a_spool_without_colour_matches_the_card(env):
    """A spool without a colour: the section counts only the links for any colour, as the card."""
    from bambu_mcp.prices.track import PriceIndex
    from bambu_mcp.catalogue.local import catalogue_for

    store = env.store
    sid = store.add_spool("SUNLU", "PETG", "серый", "#808080", None, 800.0, 1000.0, line_id=LINE)
    any_colour = store.add_price_link(LINE, "https://shop.example.ua/any")
    red = store.add_price_link(LINE, "https://shop.example.ua/red", colour_slug="red")
    now = datetime.now(UTC)
    store.add_price_check(any_colour.id, status="ok", checked_at=now, price_minor=70000, currency="UAH", in_stock=True)
    store.add_price_check(red.id, status="ok", checked_at=now, price_minor=50000, currency="UAH", in_stock=True)
    spool = next(s for s in store.spools(active_only=False) if s.id == sid)
    assert spool.colour_slug is None
    view = env.client.get("/v1/prices", params={"line_id": LINE, "spool_id": str(sid)}).json()
    assert [e["id"] for e in view["links"]] == [any_colour.id]
    index = PriceIndex(store, catalogue_for(store))
    assert view["best"]["per_kg"] == index.best(spool) / 100 and view["best"]["link_id"] == any_colour.id
    assert len(index.links_for(spool)) == len(view["links"])
    # Without the spool the line's view lists both links, and the red one is the cheapest.
    plain = env.client.get("/v1/prices", params={"line_id": LINE}).json()
    assert {e["id"] for e in plain["links"]} == {any_colour.id, red.id} and plain["best"]["link_id"] == red.id
