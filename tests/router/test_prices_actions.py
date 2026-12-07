"""The Print tab's price actions in the router: the prices view and four writes, values checked first."""

import pytest

from .test_hooks import OWNER, mc  # noqa: F401 - the fake multiclaude fixture

URL = "https://shop.example.ua/p/pla-1kg"


def act(mc, action, **values):
    return mc.bambu.chat_tab_action(OWNER, action, values)


@pytest.mark.parametrize("values, path", [
    ({"name": "prices", "line_id": "sunlu-pla"}, "/v1/prices?line_id=sunlu-pla"),
    ({"name": "prices", "line_id": "sunlu-pla", "colour_slug": "jet-black"},
     "/v1/prices?line_id=sunlu-pla&colour_slug=jet-black"),
    ({"name": "prices", "line_id": "sunlu-pla", "colour_slug": ""}, "/v1/prices?line_id=sunlu-pla"),  # no colour
    ({"name": "prices", "line_id": "sunlu-pla", "colour_slug": "", "spool_id": "12"},
     "/v1/prices?line_id=sunlu-pla&spool_id=12"),
])
def test_prices_view(mc, values, path):
    mc.client.json_answers[path] = {"links": [], "best": None}
    assert act(mc, "view", **values) == {"text": "ok", "data": {"links": [], "best": None}}
    assert mc.client.reads == [path]


@pytest.mark.parametrize("values", [
    {"name": "prices"},  # a line is needed
    {"name": "prices", "line_id": "Sunlu"},
    {"name": "prices", "line_id": "a&b=c"},
    {"name": "prices", "line_id": "x", "colour_slug": "jet black"},
    {"name": "prices", "line_id": "x", "url": URL},
    {"name": "prices", "line_id": ""},
    {"name": "prices", "line_id": "x", "spool_id": "0"},
    {"name": "prices", "line_id": "x", "spool_id": "1&a=b"},
])
def test_prices_view_refused(mc, values):
    answer = act(mc, "view", **values)
    assert set(answer) == {"error"} and mc.client.reads == []


def test_add_link_posts_the_checked_body(mc):
    mc.client.answers["/v1/price-links"] = (200, {"link": {"id": 5}, "checking": True})
    answer = act(mc, "pricelink", url=URL, line_id="sunlu-pla", colour_slug="jet-black", net_g="750", manual="0")
    assert answer == {"text": "Ссылка добавлена", "data": {"link": {"id": 5}, "checking": True}}
    assert mc.client.posts == [("/v1/price-links", {"line_id": "sunlu-pla", "url": URL, "colour_slug": "jet-black",
                                                    "net_g": 750, "manual": False})]


def test_add_link_optional_values_left_out(mc):
    mc.client.answers["/v1/price-links"] = (200, {"link": {"id": 6}})
    assert act(mc, "pricelink", url=URL, line_id="sunlu-pla", colour_slug="", net_g="")["text"] == "Ссылка добавлена"
    assert mc.client.posts == [("/v1/price-links", {"line_id": "sunlu-pla", "url": URL})]


@pytest.mark.parametrize("values", [
    {"url": "http://shop.example.ua/p", "line_id": "sunlu-pla"},  # not https
    {"url": "https://shop.example.ua/" + "a" * 2000, "line_id": "sunlu-pla"},  # over 2000 characters
    {"url": "https://shop.example.ua/a b", "line_id": "sunlu-pla"},
    {"url": "https://shop.example.ua/a\nb", "line_id": "sunlu-pla"},
    {"url": "", "line_id": "sunlu-pla"},
    {"url": ["https://x.example.ua/"], "line_id": "sunlu-pla"},
    {"url": URL},  # no line
    {"url": URL, "line_id": "../v1/pause"},
    {"url": URL, "line_id": "Sunlu"},
    {"url": URL, "line_id": "sunlu-pla", "colour_slug": "Jet Black"},
    {"url": URL, "line_id": "sunlu-pla", "net_g": "0"},
    {"url": URL, "line_id": "sunlu-pla", "net_g": "10001"},
    {"url": URL, "line_id": "sunlu-pla", "net_g": "1.5"},
    {"url": URL, "line_id": "sunlu-pla", "manual": "yes"},
])
def test_add_link_refused_without_a_call(mc, values):
    answer = act(mc, "pricelink", **values)
    assert set(answer) == {"error"}, answer
    assert "—" not in answer["error"] and ";" not in answer["error"]
    assert mc.client.posts == []


def test_long_url_at_the_limit_passes(mc):
    url = "https://shop.example.ua/" + "a" * (2000 - len("https://shop.example.ua/"))
    mc.client.answers["/v1/price-links"] = (200, {})
    assert act(mc, "pricelink", url=url, line_id="sunlu-pla")["text"] == "Ссылка добавлена"


@pytest.mark.parametrize("action, path, answer, text", [
    ("pricelinkdel", "/v1/price-links/7/remove", {"removed": True}, "Ссылка удалена"),
    ("pricecheck", "/v1/price-links/7/check", {"check": {"status": "ok"}}, "Цена обновлена"),
    ("pricecheck", "/v1/price-links/7/check", {"check": {"status": "blocked"}},
     "Магазин блокирует проверку, введи цену вручную"),
    ("pricecheck", "/v1/price-links/7/check", {"check": {"status": "no_price"}}, "Цену на странице найти не удалось"),
    ("pricecheck", "/v1/price-links/7/check", {"check": {"status": "error"}}, "Цену прочитать не удалось"),
    ("pricecheck", "/v1/price-links/7/check", {}, "Цену прочитать не удалось"),
])
def test_link_actions(mc, action, path, answer, text):
    mc.client.answers[path] = (200, answer)
    assert act(mc, action, link_id="7") == {"text": text, "data": answer}
    assert mc.client.posts == [(path, None)]


def test_check_still_running_says_so(mc):
    mc.client.answers["/v1/price-links/7/check"] = (202, {"pending": True})
    assert act(mc, "pricecheck", link_id=7)["text"] == mc.bambu.PRICE_CHECKING


def test_check_refusal_is_passed_on(mc):
    mc.client.answers["/v1/price-links/7/check"] = (409, {"error": "Ссылку проверяли недавно, снова можно через 4 мин"})
    assert act(mc, "pricecheck", link_id="7") == {"error": "Ссылку проверяли недавно, снова можно через 4 мин"}


def test_set_price(mc):
    mc.client.answers["/v1/price-links/3/price"] = (200, {"check": {"price": 640.5}})
    assert act(mc, "priceset", link_id="3", price_uah="640,5", in_stock="1")["text"] == "Цена записана"
    assert mc.client.posts == [("/v1/price-links/3/price", {"price_uah": 640.5, "in_stock": True})]


@pytest.mark.parametrize("action, values", [
    ("pricelinkdel", {}),
    ("pricelinkdel", {"link_id": "0"}),
    ("pricecheck", {"link_id": "-1"}),
    ("pricecheck", {"link_id": "../remove"}),
    ("pricecheck", {"link_id": True}),
    ("priceset", {"link_id": "3"}),
    ("priceset", {"link_id": "3", "price_uah": "0"}),
    ("priceset", {"link_id": "3", "price_uah": "100001"}),
    ("priceset", {"link_id": "3", "price_uah": "abc"}),
    ("priceset", {"link_id": "3", "price_uah": "500", "in_stock": "maybe"}),
])
def test_link_actions_refused_without_a_call(mc, action, values):
    answer = act(mc, action, **values)
    assert set(answer) == {"error"}, answer
    assert mc.client.posts == []
