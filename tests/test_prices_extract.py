from decimal import Decimal
from pathlib import Path

import pytest

from bambu_mcp.prices.extract import Quote, extract, is_challenge, parse_price, to_minor

FIX = Path(__file__).parent / "fixtures" / "prices"


def _page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("woo_offer.html", Quote(price=Decimal("659"), currency="UAH", in_stock=True, source="ld")),
        ("marketplace_offer.html", Quote(price=Decimal("1548.45"), currency="UAH", in_stock=True, source="ld")),
        (
            "aggregate.html",
            Quote(price=Decimal("784"), currency="UAH", high=Decimal("784"), offers=1, in_stock=None, source="ld"),
        ),
        ("meta_only.html", Quote(price=Decimal("900"), currency="UAH", source="meta")),
        ("microdata_only.html", Quote(price=Decimal("1120.50"), currency="UAH", in_stock=True, source="microdata")),
        ("broken_ld.html", Quote(price=Decimal("549"), currency="UAH", in_stock=True, source="ld")),
        ("graph.html", Quote(price=Decimal("699.00"), currency="UAH", in_stock=True, source="ld")),
        ("preorder.html", Quote(price=Decimal("720"), currency="UAH", in_stock=False, source="ld")),
        ("out_of_stock.html", Quote(price=Decimal("610.00"), currency="UAH", in_stock=False, source="ld")),
        ("no_price.html", None),
        ("challenge_pow.html", None),
        ("challenge_cf.html", None),
    ],
)
def test_fixtures(name, expected):
    assert extract(_page(name)) == expected


def test_fixtures_are_small_and_synthetic():
    for path in FIX.glob("*.html"):
        assert path.stat().st_size < 2048, path.name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 548,45", Decimal("1548.45")),
        ("1 548,45", Decimal("1548.45")),
        ("659", Decimal("659")),
        (659, Decimal("659")),
        (1548.45, Decimal("1548.45")),
        ("663.00", Decimal("663.00")),
        ("1.548,45", Decimal("1548.45")),
        ("1,548.45", Decimal("1548.45")),
        ("1,548", Decimal("1548")),
        ("12,5", Decimal("12.5")),
        ("900 грн", Decimal("900")),
        ("₴ 1 120", Decimal("1120")),
        ("0", None),
        ("0.00", None),
        ("-5", None),
        (-5, None),
        (0, None),
        ("", None),
        ("цена по запросу", None),
        (None, None),
        (True, None),
        (float("nan"), None),
        ({"price": 1}, None),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


def test_to_minor():
    assert to_minor(Decimal("1548.45")) == 154845
    assert to_minor(Decimal("659")) == 65900
    assert to_minor(Decimal("10.005")) == 1001


def _ld(obj: str) -> str:
    return f'<html><head><script type="application/ld+json">{obj}</script></head><body>x</body></html>'


def test_currency_default_only_on_ua_host():
    page = _ld('{"@type":"Product","offers":{"@type":"Offer","price":"500"}}')
    assert extract(page) is None
    assert extract(page, host="shop.example.com") is None
    assert extract(page, host="shop.example.com.ua") == Quote(price=Decimal("500"), currency="UAH", source="ld")
    meta = '<meta property="product:price:amount" content="900">'
    assert extract(meta) is None
    assert extract(meta, host="3d.example.ua") == Quote(price=Decimal("900"), currency="UAH", source="meta")


def test_standalone_offer_and_list_root():
    page = _ld('[{"@type":"WebSite"},{"@type":"Offer","price":"321","priceCurrency":"uah"}]')
    assert extract(page) == Quote(price=Decimal("321"), currency="UAH", source="ld")


def test_first_product_wins_over_related():
    page = _ld(
        '[{"@type":"Product","name":"main","offers":{"@type":"Offer","price":"800","priceCurrency":"UAH"}},'
        '{"@type":"Product","name":"related","offers":{"@type":"Offer","price":"100","priceCurrency":"UAH"}}]'
    )
    assert extract(page).price == Decimal("800")


def test_price_specification_and_aggregate_without_low_price():
    page = _ld(
        '{"@type":"Product","offers":{"@type":"Offer",'
        '"priceSpecification":{"@type":"UnitPriceSpecification","price":"455.5","priceCurrency":"UAH"}}}'
    )
    assert extract(page).price == Decimal("455.5")
    page = _ld('{"@type":"Product","offers":{"@type":"AggregateOffer","price":"700","priceCurrency":"UAH"}}')
    assert extract(page) == Quote(price=Decimal("700"), currency="UAH", source="ld")


def test_lowest_in_stock_uah_then_fallbacks():
    def offers(*items):
        body = ",".join(
            f'{{"@type":"Offer","price":"{p}","priceCurrency":"{c}","availability":"https://schema.org/{a}"}}'
            for p, c, a in items
        )
        return _ld(f'{{"@type":"Product","offers":[{body}]}}')

    q = extract(offers(("500", "UAH", "OutOfStock"), ("800", "UAH", "InStock"), ("700", "UAH", "LimitedAvailability")))
    assert (q.price, q.in_stock) == (Decimal("700"), True)
    q = extract(offers(("500", "UAH", "OutOfStock"), ("600", "UAH", "Discontinued")))
    assert (q.price, q.in_stock) == (Decimal("500"), False)
    q = extract(offers(("20", "USD", "InStock"), ("900", "UAH", "BackOrder")))
    assert (q.price, q.currency, q.in_stock) == (Decimal("900"), "UAH", False)
    q = extract(offers(("20", "USD", "InStock"), ("15", "EUR", "OnlineOnly")))
    assert (q.price, q.currency) == (Decimal("15"), "EUR")


def test_invalid_json_block_is_skipped():
    page = _ld('{"@type":"Product", oops}') + '<meta property="og:price:amount" content="1 200"><meta property="og:price:currency" content="UAH">'
    assert extract(page) == Quote(price=Decimal("1200"), currency="UAH", source="meta")


def test_meta_by_name_and_availability():
    page = (
        '<meta name="product:price:amount" content="777.70">'
        '<meta name="product:price:currency" content="UAH">'
        '<meta property="product:availability" content="in stock">'
    )
    assert extract(page) == Quote(price=Decimal("777.70"), currency="UAH", in_stock=True, source="meta")


def test_microdata_content_attribute():
    page = '<div itemscope><span itemprop="price" content="1548.45">1 548,45 ₴</span><span itemprop="priceCurrency" content="UAH"></span></div>'
    assert extract(page) == Quote(price=Decimal("1548.45"), currency="UAH", source="microdata")


def test_challenge_fixtures():
    assert is_challenge(200, _page("challenge_pow.html")) is True
    assert is_challenge(403, _page("challenge_cf.html")) is True


def test_challenge_rules():
    product = _page("woo_offer.html")
    assert is_challenge(200, product) is False
    # A real page that mentions document.cookie, with a title and body text, is not a challenge.
    assert is_challenge(200, "<title>Shop</title><body><p>PLA</p><script>document.cookie='a=1'</script></body>") is False
    # A short reload page without a title.
    assert is_challenge(200, "<body>Loading<script>location.reload()</script></body>") is True
    # 403, 429 and 503 with a short body.
    for status in (403, 429, 503):
        assert is_challenge(status, "<html><body>Access denied</body></html>") is True
    # A big 403 page only with a challenge marker.
    big = "<html><title>Error</title><body>" + "x" * 5000 + "</body></html>"
    assert is_challenge(403, big) is False
    assert is_challenge(503, big.replace("x" * 10, '<div class="cf-turnstile"></div>', 1)) is True
    assert is_challenge(200, big.replace("x" * 10, '<div class="g-recaptcha"></div>', 1)) is False
    assert is_challenge(404, "<html><body>Not found</body></html>") is False


def _timed(fn, *args, **kwargs):
    import time

    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start


_HOSTILE = {
    # The old lazy ld+json regex rescanned to the end from each unclosed opener.
    "unclosed ld openers": '<script type="application/ld+json">{"@type":"Product",',
    # html.parser was quadratic on unclosed start tags.
    "unclosed script tags": "<script ",
    "unclosed attribute quotes": '<a b="',
    "bare angle brackets": "<",
    "nested price elements": '<div itemprop="price">',
    "unclosed meta content": '<meta property="product:price:amount" content="',
    "unclosed comments": "<!-- <meta ",
    # Quoted values may hold "<": a walk past the next "<" is charged to a budget.
    "quoted angle brackets": """<a b="<a c='<a d="<""",
    "quoted values in one long tag": """ b="<i x='<i y=" """,
    "equals runs": "<a = = =",
    "self-closed price elements": '<span itemprop="price"/>',
}


@pytest.mark.parametrize("unit", list(_HOSTILE.values()), ids=list(_HOSTILE))
def test_hostile_3mb_pages_are_linear(unit):
    page = unit * (3_000_000 // len(unit))
    result, took = _timed(extract, page)
    assert result is None
    assert took < 10.0, took  # a quadratic scan of 3 MB takes minutes to hours


def test_ld_blocks_capped_and_scanned_after_closed_ones():
    closed = '<script type="application/ld+json">{"@type":"WebSite"}</script>' * 50
    page = closed + _ld('{"@type":"Product","offers":{"@type":"Offer","price":"500","priceCurrency":"UAH"}}')
    assert extract(page).price == Decimal("500")


def test_hostile_json_does_not_raise():
    deep = _ld("[" * 100_000)
    assert extract(deep) is None
    huge_int = _ld('{"@type":"Offer","price":' + "9" * 5000 + ',"priceCurrency":"UAH"}')
    assert extract(huge_int) is None
    extra = _ld('{"@type":"WebSite"} ' + "[" * 100_000)
    assert extract(extra) is None


def test_deep_but_valid_json_walk_is_iterative():
    # 900 levels parse with json, and a recursive walk (two frames per level) would overflow.
    nested = '{"a":' * 900 + '{"@type":"Offer","price":"321","priceCurrency":"UAH"}' + "}" * 900
    assert extract(_ld(nested)).price == Decimal("321")


def test_microdata_price_with_nested_tags():
    page = '<div itemprop="price"><b>1</b> 548 грн</div><meta itemprop="priceCurrency" content="UAH">'
    assert extract(page).price == Decimal("1548")
    page = '<span itemprop="price"><span>₴</span>1 548<br></span><meta itemprop="priceCurrency" content="UAH">'
    assert extract(page).price == Decimal("1548")


@pytest.mark.parametrize("tag", ["del", "s", "strike"])
def test_microdata_price_leaves_out_the_struck_old_price(tag):
    currency = '<meta itemprop="priceCurrency" content="UAH">'
    for inner in (f"<{tag}>749</{tag}> <b>549</b>", f"<b>549</b> <{tag}><i>749</i> грн</{tag}>", f"<{tag}>749</{tag}>549 грн"):
        assert extract(f'<div itemprop="price">{inner}</div>{currency}').price == Decimal("549")
    page = f'<div itemprop="price"><{tag}>749</{tag}></div><div itemprop="price">549</div>{currency}'
    assert extract(page).price == Decimal("549")  # nothing but the old price: the next element has the price


def test_tag_with_angle_brackets_or_long_attributes_in_quotes():
    page = '<meta property="product:price:amount" content="906" data-x="<b>"><meta property="product:price:currency" content="UAH">'
    assert extract(page).price == Decimal("906")
    blob = "{" + '"k":"v",' * 700 + '"html":"<i>x</i>"}'  # over 5 000 characters
    page = f"<span itemprop=\"price\" data-j='{blob}'>907</span><meta itemprop=\"priceCurrency\" content=\"UAH\">"
    assert extract(page).price == Decimal("907")
    # A long-attribute tag inside the captured price is skipped as a tag, not read as text.
    page = f"<div itemprop=\"price\"><i data-j='{blob}'>9</i>08</div><meta itemprop=\"priceCurrency\" content=\"UAH\">"
    assert extract(page).price == Decimal("908")
    # A quote inside an unquoted value does not open a quoted run.
    page = '<a href=x"y><meta property="product:price:amount" content="905"><meta property="product:price:currency" content="UAH">'
    assert extract(page).price == Decimal("905")


def test_price_capture_closes_around_script_style_and_self_closed_tags():
    tail = '<meta itemprop="priceCurrency" content="UAH">'
    page = '<span itemprop="price"><script>var p = "<b>";</script>909</span><b>1</b>' + tail
    assert extract(page).price == Decimal("909")
    page = '<span itemprop="price"><style>.x{}</style>9<i/>10</span><b>1</b>' + tail
    assert extract(page).price == Decimal("910")
    # A self-closed price element holds no price: the next one is read, not the text after it.
    page = '<span itemprop="price"/>12345 bonus <span itemprop="price">911</span>' + tail
    assert extract(page).price == Decimal("911")
    page = '<script itemprop="price">999</script><span itemprop="price">912</span>' + tail
    assert extract(page).price == Decimal("912")


def test_tag_walk_budget_spent_on_hostile_prefix_still_reads_plain_tags():
    hostile = '<a b="<' * 200_000
    page = hostile + '"><meta property="product:price:amount" content="913"><meta property="product:price:currency" content="UAH">'
    result, took = _timed(extract, page)
    assert result.price == Decimal("913")
    assert took < 10.0, took


@pytest.mark.parametrize("item", ["{}", "[]", '{"a":[]}'])
def test_hostile_ld_json_is_memory_bounded(item):
    """One 3 MB block of tiny values took about 92 MB in json.loads: such a block is skipped, and
    many blocks just under the bound are parsed one after another."""
    import tracemalloc

    from bambu_mcp.prices.extract import MAX_LD_BLOCK

    one = _ld("[" + ",".join([item] * (3_000_000 // (len(item) + 1))) + "]")
    under = _ld("[" + ",".join([item] * ((MAX_LD_BLOCK - 2) // (len(item) + 1))) + "]")
    many = under * (3_000_000 // len(under))
    for page in (one, many):
        tracemalloc.start()
        try:
            assert extract(page) is None
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert peak < 20_000_000, peak


def test_oversized_ld_block_falls_through_to_meta():
    from bambu_mcp.prices.extract import MAX_LD_BLOCK

    big = _ld('{"@type":"ItemList","x":"' + "a" * MAX_LD_BLOCK + '"}')
    page = big + '<meta property="product:price:amount" content="914"><meta property="product:price:currency" content="UAH">'
    quote = extract(page)
    assert (quote.price, quote.source) == (Decimal("914"), "meta")


@pytest.mark.parametrize(("raw", "expected"), [
    ("0.99", None), ("1", Decimal("1")), ("1000000", Decimal("1000000")), ("1000000.01", None),
    ("100000000000000000000", None), (1e30, None), (float("inf"), None),
])
def test_parse_price_bounds(raw, expected):
    assert parse_price(raw) == expected


def test_is_challenge_big_page_markers_case_insensitive():
    big = "<html><title>Error</title><body>" + "x" * 5000 + '<div class="CF-Turnstile"></div></body></html>'
    assert is_challenge(503, big) is True
