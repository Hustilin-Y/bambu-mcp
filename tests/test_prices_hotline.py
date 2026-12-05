from decimal import Decimal

import pytest
from pathlib import Path

from bambu_mcp.prices import hotline
from bambu_mcp.prices.hotline import ShopOffer, offers

PAGE = (Path(__file__).parent / "fixtures" / "prices" / "hotline_nuxt.html").read_text(encoding="utf-8")


def test_offers_resolved_filtered_and_sorted():
    assert offers(PAGE) == [
        ShopOffer(
            shop="Shop \"A/B\" 'UA'",
            website=None,
            price=Decimal("784"),
            url="https://hotline.ua/go/price/102/",
            shipping=None,
            condition="новий",
        ),
        ShopOffer(
            shop="3D 'Prime'",
            website="prime.example.ua",
            price=Decimal("799"),
            url="https://hotline.ua/go/price/101/",
            shipping="Безкоштовно",
            condition="новий",
        ),
    ]


def test_no_nuxt_state():
    assert offers("<html><body><script>window.foo={}</script></body></html>") is None


def test_truncated_arguments():
    cut = PAGE.index('"новий",{x:')
    assert offers(PAGE[:cut]) is None
    assert offers(PAGE[: PAGE.index("));</script>")]) is None


def test_too_few_arguments():
    page = PAGE.replace(',[3,[4]],true,1.5e2))', '))')
    assert offers(page) is None


def test_state_without_edges():
    page = '<script>window.__NUXT__=(function(a){return {state:{product:{_id:a}}}}("x"));</script>'
    assert offers(page) is None


def test_all_filtered_gives_empty_list():
    page = (
        '<script>window.__NUXT__=(function(v){return {state:{product:{offers:{edges:['
        '{node:{firmTitle:"A",price:500,conversionUrl:"/go/price/1/",visible:v}}]}}}}}(false));</script>'
    )
    assert offers(page) == []


def test_tokenizer_nested_and_opaque_arguments():
    tokens = hotline._Tokens('{a:{b:[1,{c:2}]},d:[],e:{},f:x.y(1),g:-3,h:void 0,i:"\\u002F"}, rest', 0)
    tokens.take()
    value = hotline._object(tokens, 0)
    assert value["a"] == {"b": [1.0, {"c": 2.0}]}
    assert value["d"] == [] and value["e"] == {}
    assert value["f"] is hotline.OPAQUE
    assert value["g"] == -3.0
    assert value["h"] is None
    assert value["i"] == "/"

    tokens = hotline._Tokens('{x:{y:[1,2]}},[3,[4]],function(){return {}},"s\\x41",\'q\\\'\',!1)', 0)
    args = hotline._arguments(tokens)
    assert args == [{"x": {"y": [1.0, 2.0]}}, [3.0, [4.0]], hotline.OPAQUE, "sA", "q'", False]


def test_parameters_beyond_arguments_are_not_trusted():
    page = (
        '<script>window.__NUXT__=(function(p){return {state:{product:{offers:{edges:['
        '{node:{firmTitle:zz,price:p,conversionUrl:"/go/price/1/"}}]}}}}}(450));</script>'
    )
    assert offers(page) == []


def test_absolute_and_foreign_urls():
    page = (
        '<script>window.__NUXT__=(function(){return {s:{edges:['
        '{node:{firmTitle:"A",price:500,conversionUrl:"https://hotline.ua/go/price/1/"}},'
        '{node:{firmTitle:"B",price:400,conversionUrl:"javascript:alert(1)"}}]}}}());</script>'
    )
    assert [o.url for o in offers(page)] == ["https://hotline.ua/go/price/1/"]


def test_statements_before_return_are_skipped():
    assert 'e[0]="slug";e[1]={a:1};return {' in PAGE
    page = '<script>window.__NUXT__=(function(a){a[0]=1;if(a){a.b={c:2}}return {s:{edges:[{node:{firmTitle:"A",price:500,conversionUrl:"/go/price/1/"}}]}}}([]));</script>'
    assert [o.shop for o in offers(page)] == ["A"]


def test_body_without_return():
    assert offers('<script>window.__NUXT__=(function(a){a[0]=1}([]));</script>') is None


def test_fractional_offer_price():
    page = '<script>window.__NUXT__=(function(){return {s:{edges:[{node:{firmTitle:"A",price:1049.85,conversionUrl:"/go/price/1/"}}]}}}());</script>'
    assert offers(page)[0].price == Decimal("1049.85")


def _timed(fn, *args):
    import time

    start = time.perf_counter()
    result = fn(*args)
    return result, time.perf_counter() - start


_HEADER = "<script>window.__NUXT__=(function(a){return {s:{edges:[]}}}("


_HOSTILE = {
    "escaped quotes never closed": '\\"',  # rescanned from every quote, and 190 MB of regex marks
    "single quotes": "'",
    "numbers": "1,",  # 1.5 million values: refused by MAX_VALUES
    "empty objects": "{},",
    "strings": '"a",',
    "nesting": "[",  # refused by MAX_DEPTH
    "opaque calls": "(,",
}
_MEMORY_CASES = ("escaped quotes never closed", "numbers", "empty objects", "strings", "nesting")


def _hostile(unit: str) -> str:
    return _HEADER + unit * (3_000_000 // len(unit))


@pytest.mark.parametrize("unit", list(_HOSTILE.values()), ids=list(_HOSTILE))
def test_hostile_3mb_states_are_linear(unit):
    result, took = _timed(offers, _hostile(unit))
    assert result is None
    assert took < 10.0, took  # a quadratic scan of 3 MB takes minutes to hours


@pytest.mark.parametrize("name", _MEMORY_CASES)
def test_hostile_3mb_states_are_memory_bounded(name):
    import tracemalloc

    page = _hostile(_HOSTILE[name])
    tracemalloc.start()
    try:
        assert offers(page) is None
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 30_000_000, peak


@pytest.mark.parametrize("unit", ["{a:1},", "[[]],", "{},", '"abcdefghij",'])
def test_state_just_under_the_value_cap_stays_small(unit):
    import tracemalloc

    page = (
        "<script>window.__NUXT__=(function(a){return {s:{edges:[]},x:["
        + unit * (hotline.MAX_VALUES // 2 - 50)
        + "0]}}(1));</script>"
    )
    tracemalloc.start()
    try:
        assert offers(page) is None  # parsed in full, no offer nodes
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 30_000_000, peak


def test_hostile_markers_and_unclosed_state():
    for page in ("window.__NUXT__=(function(" * 100_000, "<script>window.__NUXT__=(function(a){return " + "{a:" * 1_000_000):
        result, took = _timed(offers, page)
        assert result is None
        assert took < 10.0, took


def test_value_bound_refuses_big_but_valid_state():
    page = _HEADER + "1," * (hotline.MAX_VALUES + 10) + "0));</script>"
    assert offers(page) is None


def test_exponent_price_and_unreadable_fields():
    page = (
        '<script>window.__NUXT__=(function(z){return {s:{edges:['
        '{node:{firmTitle:"A",price:1e3,conversionUrl:"/go/price/1/"}},'
        '{node:{firmTitle:"B",price:500,conversionUrl:"/go/price/2/",condition:f(1)}},'
        '{node:{firmTitle:"C",price:500,conversionUrl:"/go/price/3/",visible:nope}},'
        '{node:{firmTitle:"D",price:0,conversionUrl:"/go/price/4/"}}]}}}(1));</script>'
    )
    assert [(o.shop, o.price) for o in offers(page)] == [("A", Decimal("1000.0"))]
