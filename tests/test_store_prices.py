import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from bambu_mcp.store.db import _SCHEMA_VERSION, Store
from bambu_mcp.store.models import PriceOffer

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
URL = "https://shop.example.ua/product/pla-black/"


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def test_migration_21_to_22_keeps_data(tmp_path: Path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    sid = s.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    conn = s._conn()
    conn.executescript(
        "BEGIN; ALTER TABLE jobs DROP COLUMN compile_json; DROP TABLE scans; ALTER TABLE prints DROP COLUMN start_flags; ALTER TABLE prints DROP COLUMN firmware;"
        " ALTER TABLE prints DROP COLUMN slice_json; DROP TABLE price_offers; DROP TABLE price_checks; DROP TABLE price_links;"
        " ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 21; COMMIT;"
    )
    s.migrate()
    assert _SCHEMA_VERSION == 26
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    (sp,) = s.spools()
    assert (sp.id, sp.brand, sp.price_uah) == (sid, "SUNLU", 700)
    assert s.price_links() == []
    s.close()


def test_add_list_delete_link(store: Store):
    a = store.add_price_link("sunlu-pla-plus", URL, colour_slug="black", net_g=1000, now=NOW)
    b = store.add_price_link("elegoo-rapid-pla", "https://www.Shop2.example.ua/p/1", manual=True, now=NOW)
    assert (a.line_id, a.colour_slug, a.url, a.host, a.net_g, a.manual, a.added_at) == (
        "sunlu-pla-plus", "black", URL, "shop.example.ua", 1000, False, NOW
    )
    assert (b.host, b.colour_slug, b.net_g, b.manual) == ("shop2.example.ua", None, None, True)
    assert store.price_links() == [a, b]
    assert store.price_links("sunlu-pla-plus") == [a]
    assert store.price_link(b.id) == b
    assert store.delete_price_link(a.id) is True
    assert store.delete_price_link(a.id) is False
    assert store.price_links() == [b]
    assert store.price_link(a.id) is None


def test_unique_url(store: Store):
    store.add_price_link("line-a", URL)
    with pytest.raises(sqlite3.IntegrityError):
        store.add_price_link("line-b", URL)


def test_url_without_host_refused(store: Store):
    with pytest.raises(ValueError):
        store.add_price_link("line-a", "https:///nohost")


def test_checks_history_and_last(store: Store):
    link = store.add_price_link("line-a", URL)
    assert store.last_price_check(link.id) is None
    c1 = store.add_price_check(
        link.id, status="ok", checked_at=NOW - timedelta(days=2), price_minor=65900, currency="UAH", in_stock=True
    )
    c2 = store.add_price_check(
        link.id, status="ok", checked_at=NOW, price_minor=78400, high_minor=99900, currency="UAH",
        offers=15, in_stock=None,
    )
    c3 = store.add_price_check(link.id, status="blocked", checked_at=NOW - timedelta(days=1), reason="challenge")
    assert (c1.price_minor, c1.in_stock, c1.high_minor, c1.offers) == (65900, True, None, None)
    assert (c2.high_minor, c2.offers, c2.in_stock, c2.checked_at) == (99900, 15, None, NOW)
    assert (c3.status, c3.price_minor, c3.reason) == ("blocked", None, "challenge")
    assert store.price_checks(link.id) == [c1, c3, c2]
    assert store.price_checks(link.id, since=NOW - timedelta(days=1)) == [c3, c2]
    assert store.last_price_check(link.id) == c2


def test_check_validation(store: Store):
    link = store.add_price_link("line-a", URL)
    with pytest.raises(ValueError):
        store.add_price_check(link.id, status="weird")
    with pytest.raises(ValueError):
        store.add_price_check(link.id, status="ok", price_uah=1)
    with pytest.raises(TypeError):
        store.add_price_check(link.id, status="ok", price_minor=659.0)
    with pytest.raises(KeyError):
        store.add_price_check(link.id + 99, status="ok")


def test_delete_link_cascades_checks_and_offers(store: Store):
    link = store.add_price_link("line-a", URL)
    other = store.add_price_link("line-a", URL + "x")
    check = store.add_price_check(link.id, status="ok", checked_at=NOW, price_minor=100, currency="UAH")
    kept = store.add_price_check(other.id, status="ok", checked_at=NOW, price_minor=200, currency="UAH")
    store.replace_price_offers(check.id, [PriceOffer("Shop", None, 100, "https://hotline.ua/go/price/1/", None)])
    store.delete_price_link(link.id)
    conn = store._conn()
    assert conn.execute("SELECT COUNT(*) FROM price_checks").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM price_offers").fetchone()[0] == 0
    assert store.last_price_check(other.id) == kept


def test_foreign_key_cascade_in_sql(store: Store):
    link = store.add_price_link("line-a", URL)
    check = store.add_price_check(link.id, status="ok", checked_at=NOW, price_minor=100, currency="UAH")
    store.replace_price_offers(check.id, [PriceOffer("Shop", None, 100, "https://hotline.ua/go/price/1/", None)])
    with store.transaction() as conn:
        conn.execute("DELETE FROM price_links WHERE id = ?", (link.id,))
    conn = store._conn()
    assert conn.execute("SELECT COUNT(*) FROM price_checks").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM price_offers").fetchone()[0] == 0


def test_prune(store: Store):
    link = store.add_price_link("line-a", URL)
    old = store.add_price_check(link.id, status="ok", checked_at=NOW - timedelta(days=401), price_minor=1)
    store.replace_price_offers(old.id, [PriceOffer("A", None, 1, "https://hotline.ua/go/price/1/", None)])
    new = store.add_price_check(link.id, status="ok", checked_at=NOW - timedelta(days=399), price_minor=2)
    assert store.prune_price_checks(NOW - timedelta(days=400)) == 1
    assert store.price_checks(link.id) == [new]
    assert store.price_offers(old.id) == []
    assert store.prune_price_checks(NOW - timedelta(days=400)) == 0


def test_offers_keep_only_the_latest_check(store: Store):
    link = store.add_price_link("line-a", URL)
    first = store.add_price_check(link.id, status="ok", checked_at=NOW - timedelta(days=1), price_minor=80000)
    store.replace_price_offers(first.id, [PriceOffer("Old", None, 80000, "https://hotline.ua/go/price/9/", None)])
    second = store.add_price_check(link.id, status="ok", checked_at=NOW, price_minor=78400)
    got = store.replace_price_offers(
        second.id,
        [
            PriceOffer("B shop", "b.example.ua", 79900, "https://hotline.ua/go/price/2/", "Безкоштовно"),
            PriceOffer("A shop", None, 78400, "https://hotline.ua/go/price/1/", None),
        ],
    )
    assert [o.shop for o in got] == ["A shop", "B shop"]
    assert got[1] == PriceOffer("B shop", "b.example.ua", 79900, "https://hotline.ua/go/price/2/", "Безкоштовно")
    assert store.price_offers(first.id) == []
    assert store.price_offers(second.id) == got
    with pytest.raises(KeyError):
        store.replace_price_offers(second.id + 99, [])


def test_times_normalised_to_utc_and_naive_refused(store: Store):
    link = store.add_price_link("line-a", URL)
    kyiv = timezone(timedelta(hours=2))
    early = store.add_price_check(link.id, status="ok", checked_at=datetime(2026, 12, 5, 10, 30, tzinfo=kyiv))
    late = store.add_price_check(link.id, status="ok", checked_at=datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc))
    # 10:30 in Kyiv is 08:30 UTC, before 09:00 UTC, although its local text sorts later.
    assert early.checked_at.utcoffset() == timedelta(0)
    assert store.price_checks(link.id) == [early, late]
    assert store.last_price_check(link.id) == late
    assert store.price_checks(link.id, since=datetime(2026, 12, 5, 10, 45, tzinfo=kyiv)) == [late]
    assert store.prune_price_checks(datetime(2026, 12, 5, 10, 45, tzinfo=kyiv)) == 1
    for call in (
        lambda: store.add_price_check(link.id, status="ok", checked_at=datetime(2026, 12, 5)),
        lambda: store.price_checks(link.id, since=datetime(2026, 12, 5)),
        lambda: store.prune_price_checks(datetime(2026, 12, 5)),
        lambda: store.add_price_link("line-a", URL + "n", now=datetime(2026, 12, 5)),
    ):
        with pytest.raises(ValueError):
            call()
