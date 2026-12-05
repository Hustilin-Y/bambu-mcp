"""The service's side of prices: the daily loop, the run with its drop notes, manual checks."""

import asyncio
import ipaddress
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from prices_mock import StreamingMockTransport

from bambu_mcp.config import Secrets, Settings
from bambu_mcp.notify import LogNotifier
from bambu_mcp.prices.settings import PricesSettings
from bambu_mcp.prices.track import PriceRefused
from bambu_mcp.service import PRICES_META_KEY, PRICES_TICK_S, Service
from bambu_mcp.store.db import Store

SECRETS = Secrets(access_code="12345678", serial="SER", host="192.0.2.9")
T0 = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)  # 11:00 in Kyiv
LINE = "sunlu-petg"


def page(price: str) -> str:
    return ('<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer",'
            f'"price":"{price}","priceCurrency":"UAH","availability":"https://schema.org/InStock"}}}}</script>')


async def resolve(host):
    return [ipaddress.ip_address("93.184.216.34")]


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def make_service(store, tmp_path, *, prices=None, client=None, clock=None, sleep=asyncio.sleep):
    settings = Settings(data_dir=tmp_path, prices=prices or PricesSettings(spacing_s=0.0))
    return Service(SECRETS, settings, store, LogNotifier(), lambda *a: None, lambda: None, clock=clock or Clock(T0),
                   sleep=sleep, prices_client=client, prices_resolver=resolve)


def shop_client(pages: dict[str, str]) -> httpx.AsyncClient:
    def handler(request):
        body = pages.get(request.headers["host"])
        return httpx.Response(200, text=body) if body else httpx.Response(404)

    return httpx.AsyncClient(transport=StreamingMockTransport(handler), trust_env=False)


def test_prices_due_and_wait(store, tmp_path):
    service = make_service(store, tmp_path)
    early = datetime(2026, 12, 5, 6, 30, tzinfo=UTC)  # 8:30 in Kyiv
    assert not service.prices_due(early)
    assert service.prices_wait_s(early) == 1800
    assert service.prices_due(T0)  # 11:00, not run today: a late start runs it now
    store.set_meta(PRICES_META_KEY, "2026-12-05")
    assert not service.prices_due(T0)
    assert service.prices_wait_s(T0) == PRICES_TICK_S  # tomorrow 9:00 is far: wake hourly
    late = datetime(2026, 12, 6, 6, 59, 30, tzinfo=UTC)  # 8:59:30 the next day
    assert service.prices_wait_s(late) == 30


def test_run_prices_queues_a_note_only_when_on(store, tmp_path):
    pages = {"a.example.ua": page("700"), "b.example.ua": page("700")}

    async def go(pct, now):
        async with shop_client(pages) as client:
            service = make_service(store, tmp_path, client=client, clock=Clock(now),
                                   prices=PricesSettings(spacing_s=0.0, drop_alert_pct=pct))
            return await service.run_prices()

    a = store.add_price_link(LINE, "https://a.example.ua/p", now=T0 - timedelta(days=9))
    store.add_price_check(a.id, status="ok", checked_at=T0 - timedelta(days=3), price_minor=90000, currency="UAH")
    assert asyncio.run(go(0, T0)) == []  # off by default: the check is stored, no note
    assert store.last_price_check(a.id).price_minor == 70000
    assert store.outbox_count() == 0 and store.get_meta(PRICES_META_KEY) == "2026-12-05"

    b = store.add_price_link(LINE, "https://b.example.ua/p", colour_slug="black", now=T0)
    store.add_price_check(b.id, status="ok", checked_at=T0 - timedelta(days=2), price_minor=90000, currency="UAH")
    (drop,) = asyncio.run(go(10, T0 + timedelta(days=1)))  # a: 700 again, no new low. b: 700 under 900
    assert drop.link.id == b.id
    assert store.outbox_dedupes() == {f"price-drop|{b.id}|70000"}
    text = store.outbox_head().text
    assert text.startswith("📉 PETG SUNLU, black: 700 грн в b.example.ua (700 грн/кг), за 30 дней было от 900 грн.")
    assert text.endswith("[Открыть](https://b.example.ua/p)")
    assert "—" not in text and ";" not in text
    assert store.get_meta(PRICES_META_KEY) == "2026-12-06"


def test_loop_survives_an_exception(store, tmp_path, monkeypatch):
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise asyncio.CancelledError

    async def go():
        async with shop_client({}) as client:
            service = make_service(store, tmp_path, client=client, sleep=sleep)
            calls = []

            async def run_prices():
                calls.append(1)
                if len(calls) == 1:
                    store.set_meta(PRICES_META_KEY, "2026-12-04")  # the day stays due
                    raise RuntimeError("boom")
                return []

            monkeypatch.setattr(service, "run_prices", run_prices)
            with pytest.raises(asyncio.CancelledError):
                await service._prices_loop()
            return calls

    assert asyncio.run(go()) == [1, 1, 1]
    assert len(sleeps) == 3


def test_loop_runs_only_with_a_client_and_enabled(store, tmp_path):
    assert not make_service(store, tmp_path).prices.available
    async def go():
        async with shop_client({}) as client:
            on = make_service(store, tmp_path, client=client).prices.available
            off = make_service(store, tmp_path, client=client, prices=PricesSettings(enabled=False)).prices.available
            return on, off

    assert asyncio.run(go()) == (True, False)


def test_check_prices_now_limit(store, tmp_path):
    clock = Clock(T0)
    link = store.add_price_link(LINE, "https://a.example.ua/p", now=T0 - timedelta(days=1))

    async def go():
        async with shop_client({"a.example.ua": page("650")}) as client:
            service = make_service(store, tmp_path, client=client, clock=clock)
            (check,) = await service.check_prices_now(link.id)
            clock.now = T0 + timedelta(minutes=9, seconds=30)
            with pytest.raises(PriceRefused) as exc:
                await service.check_prices_now(link.id)
            return check, exc.value.text

    check, text = asyncio.run(go())
    assert check.price_minor == 65000
    assert text == "Ссылку проверяли недавно, снова можно через 1 мин"


def test_amain_builds_the_prices_client_with_new_client():
    import inspect

    from bambu_mcp import service as service_module

    source = inspect.getsource(service_module._amain)
    assert "new_prices_client(settings.prices)" in source and "prices_http.aclose()" in source


def test_settings_carry_prices(tmp_path):
    assert Settings().prices == PricesSettings()
    assert replace(Settings(), prices=PricesSettings(hour=7)).prices.hour == 7
