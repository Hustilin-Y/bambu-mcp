import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.store.db import Store


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def _spool(store: Store, net_g: float = 1000) -> int:
    return store.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, net_g)


def test_migration_19_keeps_spools(tmp_path: Path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    sid = _spool(s)
    conn = s._conn()
    conn.executescript(
        "BEGIN; ALTER TABLE jobs DROP COLUMN compile_json; DROP TABLE scans; ALTER TABLE prints DROP COLUMN start_flags; ALTER TABLE prints DROP COLUMN firmware; ALTER TABLE prints DROP COLUMN slice_json; DROP TABLE price_offers; DROP TABLE price_checks; DROP TABLE price_links; ALTER TABLE spools DROP COLUMN last_dried_on; ALTER TABLE spools DROP COLUMN low_stock_g; ALTER TABLE spools DROP COLUMN low_notified_at; DROP TABLE calibrations; ALTER TABLE spools DROP COLUMN colour_slug; DROP TABLE weighings; DROP TABLE catalogue_local;"
        " ALTER TABLE spools DROP COLUMN line_id; ALTER TABLE spools DROP COLUMN spool_kind;"
        " ALTER TABLE spools DROP COLUMN tare_g; ALTER TABLE spools DROP COLUMN tare_source;"
        " ALTER TABLE spools DROP COLUMN batch; ALTER TABLE spools DROP COLUMN seller;"
        " ALTER TABLE spools DROP COLUMN bought_on; ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 18; COMMIT;"
    )
    s.migrate()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    (sp,) = s.spools()
    assert (sp.id, sp.brand, sp.material, sp.net_g, sp.remaining_g) == (sid, "SUNLU", "PETG", 1000, 1000)
    assert (sp.line_id, sp.spool_kind, sp.tare_g, sp.tare_source) == (None, None, None, None)
    assert (sp.batch, sp.seller, sp.bought_on) == (None, None, None)
    s.close()


def test_add_weighing_sets_remaining_and_drift(store: Store):
    sid = _spool(store)
    store.set_spool_weight(sid, 640)
    at = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    w = store.add_weighing(sid, at, gross_g=830, tare_g=189, remaining_g=641, book_g=640)
    assert w.drift_g == 1
    assert w.at == at
    assert store.spools()[0].remaining_g == 641
    assert store.weighings(sid)[0].gross_g == 830


def test_weighings_newest_first_and_limited(store: Store):
    sid = _spool(store)
    for h in (1, 3, 2):
        store.add_weighing(sid, datetime(2026, 12, 1, h, tzinfo=timezone.utc), 800, 189, 600, 600)
    assert [w.at.hour for w in store.weighings(sid)] == [3, 2, 1]
    assert len(store.weighings(sid, limit=2)) == 2


def test_add_weighing_unknown_spool_changes_nothing(store: Store):
    at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with pytest.raises(KeyError):
        store.add_weighing(99, at, 800, 189, 600, 600)
    assert store._conn().execute("SELECT COUNT(*) FROM weighings").fetchone()[0] == 0


def test_update_spool_accepts_line_fields(store: Store):
    sid = _spool(store)
    store.update_spool(
        sid, line_id="sunlu-petg", spool_kind="plastic", tare_g=189.0, tare_source="measured",
        batch="B7", seller="Rozetka", bought_on="2026-11-30",
    )
    sp = store.spools()[0]
    assert (sp.line_id, sp.spool_kind, sp.tare_g, sp.tare_source) == ("sunlu-petg", "plastic", 189.0, "measured")
    assert (sp.batch, sp.seller, sp.bought_on) == ("B7", "Rozetka", "2026-11-30")


def test_local_lines_round_trip_and_replace(store: Store):
    assert store.local_lines() == {}
    store.put_local_line("sunlu-petg", {"notes": ["a"]})
    store.put_local_line("sunlu-petg", {"notes": ["b"]})
    assert store.local_lines() == {"sunlu-petg": {"notes": ["b"]}}
