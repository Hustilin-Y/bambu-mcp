"""The MCP price tools: hints, link validation, a check on add, the manual price, history."""

import ipaddress
from pathlib import Path
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from prices_mock import StreamingMockTransport
from starlette.testclient import TestClient

from bambu_mcp.config import Secrets, Settings
from bambu_mcp.mcp_server import build_app
from bambu_mcp.printer.link import LinkStatus
from bambu_mcp.printer.state import PrinterState
from bambu_mcp.prices.settings import PricesSettings
from bambu_mcp.prices.track import GROUP_HINT, PriceTracker
from bambu_mcp.store.db import Store

TOKEN = "pc-token-abc"
SECRETS = Secrets(access_code="87654321", serial="01P00A000000001", host="192.0.2.7", client_tokens={"pc": TOKEN})
LINE = "sunlu-petg"
POW = (Path(__file__).parent / "fixtures" / "prices" / "challenge_pow.html").read_text("utf-8")
PRICE_TOOLS = {  # read-only, destructive, idempotent, open-world
    "price_links": (True, False, True, False),
    "price_history": (True, False, True, False),
    "add_price_link": (False, False, False, True),  # fetches the shop page
    "check_prices": (False, False, False, True),
    "record_price": (False, False, False, False),
    "remove_price_link": (False, True, False, False),
}


def page(price: str) -> str:
    return ('<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer",'
            f'"price":"{price}","priceCurrency":"UAH"}}}}</script>')


async def resolve(host):
    return [ipaddress.ip_address("93.184.216.34")]


class Service:
    def __init__(self, store, client):
        self.state = PrinterState.empty()
        self.link_status = LinkStatus.CONNECTED
        self.prices = PriceTracker(store, PricesSettings(spacing_s=0.0), client, resolver=resolve)


class H:
    def __init__(self, tmp_path):
        self.store = Store(tmp_path / "bambu.db")
        self.store.migrate()
        self.requests = []

        def handler(request):
            self.requests.append(str(request.url))
            name = request.headers["host"]
            if name == "pow.example.ua":
                return httpx.Response(200, text=POW)
            return httpx.Response(200, text=page("659"))

        self.http = httpx.AsyncClient(transport=StreamingMockTransport(handler), trust_env=False)
        self.service = Service(self.store, self.http)

        async def camera():
            return None

        app = build_app(self.service, self.store, SECRETS, Settings(data_dir=tmp_path), camera=camera)
        self.client = TestClient(app, base_url="http://127.0.0.1:8765")
        self._id = 0

    def rpc(self, method, params=None):
        self._id += 1
        body = {"jsonrpc": "2.0", "id": self._id, "method": method, **({"params": params} if params else {})}
        r = self.client.post("/mcp", json=body, headers={"Authorization": f"Bearer {TOKEN}",
                                                        "Accept": "application/json, text/event-stream"})
        assert r.status_code == 200, r.text
        return r.json()["result"]

    def call_raw(self, tool, **arguments):
        return self.rpc("tools/call", {"name": tool, "arguments": arguments})

    def call(self, tool, **arguments):
        result = self.call_raw(tool, **arguments)
        assert not result.get("isError"), result
        return result["structuredContent"]

    def error(self, tool, **arguments) -> str:
        result = self.call_raw(tool, **arguments)
        assert result.get("isError"), result
        return result["content"][0]["text"]


@pytest.fixture
def h(tmp_path):
    harness = H(tmp_path)
    with harness.client:
        yield harness
    harness.store.close()


def test_price_tools_declare_all_four_hints(h):
    tools = {t["name"]: t["annotations"] for t in h.rpc("tools/list")["tools"]}
    for name, expected in PRICE_TOOLS.items():
        hints = tools[name]
        assert (hints["readOnlyHint"], hints["destructiveHint"], hints["idempotentHint"],
                hints["openWorldHint"]) == expected, name


def test_add_checks_once_and_lists(h):
    added = h.call("add_price_link", line_id=LINE, url="https://shop.example.ua/p", colour_slug="black")
    assert added["check"]["status"] == "ok" and added["check"]["price"] == 659.0
    assert added["link"]["per_kg"] == 659.0 and added["link"]["colour_slug"] == "black"
    assert len(h.requests) == 1 and h.requests[0].startswith("https://93.184.216.34/")
    listed = h.call("price_links", line_id=LINE)
    assert [e["id"] for e in listed["links"]] == [added["link"]["id"]]
    assert listed["best"] == {"link_id": added["link"]["id"], "per_kg": 659.0}
    assert len(h.call("price_links")["links"]) == 1


def test_add_refusals(h):
    assert GROUP_HINT in h.error("add_price_link", line_id=LINE, url="https://hotline.ua/ua/computer/plastik/7-8/")
    assert "https" in h.error("add_price_link", line_id=LINE, url="http://shop.example.ua/p")
    assert "не найдена" in h.error("add_price_link", line_id="no-such-line", url="https://shop.example.ua/p")
    assert h.requests == []


def test_manual_link_is_not_fetched_and_takes_a_price(h):
    added = h.call("add_price_link", line_id=LINE, url="https://m.example.ua/p", manual=True)
    assert added["check"] is None and h.requests == []
    link_id = added["link"]["id"]
    recorded = h.call("record_price", link_id=link_id, price_uah=700.5, in_stock=True)
    assert recorded["check"]["status"] == "manual" and recorded["check"]["price"] == 700.5
    assert "ручной" in h.error("check_prices", link_id=link_id)


def test_check_limit_history_and_remove(h):
    link_id = h.call("add_price_link", line_id=LINE, url="https://shop.example.ua/p")["link"]["id"]
    assert "снова можно через" in h.error("check_prices", link_id=link_id)
    assert h.call("check_prices") == {"checks": []}  # every link inside its 10 minutes
    history = h.call("price_history", link_id=link_id, days=30)
    assert [c["price"] for c in history["checks"]] == [659.0]
    blocked = h.call("add_price_link", line_id=LINE, url="https://pow.example.ua/p")
    assert blocked["check"]["status"] == "blocked"
    assert h.call("record_price", link_id=blocked["link"]["id"], price_uah=640)["check"]["price"] == 640.0
    assert h.call("remove_price_link", link_id=link_id) == {"removed": link_id}
    assert "не найдена" in h.error("remove_price_link", link_id=link_id)
    assert "no price link" in h.error("price_history", link_id=link_id)


def test_old_checks_outside_history_window(h):
    link = h.store.add_price_link(LINE, "https://old.example.ua/p", manual=True)
    h.store.add_price_check(link.id, status="manual", checked_at=datetime.now(UTC) - timedelta(days=100),
                            price_minor=1000, currency="UAH")
    assert h.call("price_history", link_id=link.id)["checks"] == []
    assert len(h.call("price_history", link_id=link.id, days=400)["checks"]) == 1
