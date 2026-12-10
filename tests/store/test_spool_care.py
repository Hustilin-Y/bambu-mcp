from datetime import date
from pathlib import Path

import pytest

from bambu_mcp.store.db import Store


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def test_migration_21_keeps_spools(tmp_path: Path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    sid = s.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    conn = s._conn()
    conn.executescript(
        "BEGIN; ALTER TABLE jobs DROP COLUMN compile_json; DROP TABLE scans; ALTER TABLE prints DROP COLUMN start_flags; ALTER TABLE prints DROP COLUMN firmware; ALTER TABLE prints DROP COLUMN slice_json; DROP TABLE price_offers; DROP TABLE price_checks; DROP TABLE price_links; ALTER TABLE spools DROP COLUMN last_dried_on; ALTER TABLE spools DROP COLUMN low_stock_g;"
        " ALTER TABLE spools DROP COLUMN low_notified_at; ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 20; COMMIT;"
    )
    s.migrate()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    (sp,) = s.spools()
    assert (sp.id, sp.brand, sp.net_g) == (sid, "SUNLU", 1000)
    assert (sp.last_dried_on, sp.low_stock_g, sp.low_notified_at) == (None, None, None)
    s.close()


def test_new_spool_defaults(store: Store):
    store.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    (sp,) = store.spools()
    assert (sp.last_dried_on, sp.low_stock_g, sp.low_notified_at) == (None, None, None)


def test_update_spool_takes_care_fields(store: Store):
    sid = store.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    store.update_spool(sid, last_dried_on="2026-12-01", low_stock_g=0.0, low_notified_at="2026-12-02T10:00:00+00:00")
    (sp,) = store.spools()
    assert (sp.last_dried_on, sp.low_stock_g, sp.low_notified_at) == ("2026-12-01", 0.0, "2026-12-02T10:00:00+00:00")
    store.update_spool(sid, low_notified_at=None)
    assert store.spools()[0].low_notified_at is None


def test_mark_dried_touches_only_given_ids(store: Store):
    a, b, c = (store.add_spool("SUNLU", "PETG", n, "#000000", None, 700, 1000) for n in "abc")
    store.mark_dried([a, c], date(2026, 12, 2))
    got = {s.id: s.last_dried_on for s in store.spools()}
    assert got == {a: "2026-12-02", b: None, c: "2026-12-02"}


def test_mark_dried_empty_and_generator(store: Store):
    a = store.add_spool("SUNLU", "PETG", "a", "#000000", None, 700, 1000)
    store.mark_dried([], date(2026, 12, 2))
    assert store.spools()[0].last_dried_on is None
    store.mark_dried((i for i in [a]), date(2026, 12, 3))
    assert store.spools()[0].last_dried_on == "2026-12-03"
