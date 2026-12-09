import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.store.db import Store

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def _add(store: Store, values=None, *, nozzle="0.4", scope="line", key="", nozzle_type="standard", now=NOW):
    return store.add_calibration(
        "sunlu-petg", scope, key, "P2S", nozzle, nozzle_type,
        values or {"pressure_advance": 0.04}, "pa-line", date(2026, 12, 2), None, now,
    )


def test_migration_20_keeps_spools(tmp_path: Path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    sid = s.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    conn = s._conn()
    conn.executescript(
        "BEGIN; ALTER TABLE jobs DROP COLUMN compile_json; DROP TABLE scans; ALTER TABLE prints DROP COLUMN start_flags; ALTER TABLE prints DROP COLUMN firmware; ALTER TABLE prints DROP COLUMN slice_json; DROP TABLE price_offers; DROP TABLE price_checks; DROP TABLE price_links; ALTER TABLE spools DROP COLUMN last_dried_on; ALTER TABLE spools DROP COLUMN low_stock_g; ALTER TABLE spools DROP COLUMN low_notified_at; DROP TABLE calibrations; ALTER TABLE spools DROP COLUMN colour_slug;"
        " ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 19; COMMIT;"
    )
    s.migrate()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    (sp,) = s.spools()
    assert (sp.id, sp.brand, sp.net_g, sp.colour_slug) == (sid, "SUNLU", 1000, None)
    assert s.calibrations() == []
    s.close()


def test_spool_colour_slug(store: Store):
    sid = store.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000, colour_slug="black")
    assert store.spools()[0].colour_slug == "black"
    store.update_spool(sid, colour_slug="jet-black")
    assert store.spools()[0].colour_slug == "jet-black"


def test_add_twice_same_key_deactivates_first(store: Store):
    first = _add(store, {"pressure_advance": 0.04})
    second = _add(store, {"pressure_advance": 0.05}, now=datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert first.active and second.active
    assert [c.id for c in store.calibrations()] == [second.id]
    both = store.calibrations(active_only=False)
    assert [(c.id, c.active) for c in both] == [(second.id, True), (first.id, False)]
    assert both[0].values == {"pressure_advance": 0.05}
    assert both[0].measured_on == date(2026, 12, 2)
    assert both[0].created_at == datetime(2026, 12, 3, tzinfo=timezone.utc)


def test_different_nozzle_coexist(store: Store):
    a = _add(store, nozzle="0.4")
    b = _add(store, nozzle="0.6")
    c = _add(store, nozzle_type="high-flow")
    assert {x.id for x in store.calibrations()} == {a.id, b.id, c.id}


def test_filter_by_line(store: Store):
    _add(store)
    store.add_calibration("other", "line", "", "P2S", "0.4", "standard", {"a": 1}, "t", date(2026, 12, 2), "n", NOW)
    assert len(store.calibrations()) == 2
    (c,) = store.calibrations("other")
    assert c.notes == "n" and c.values == {"a": 1}


def test_reactivate_old_deactivates_new(store: Store):
    first = _add(store)
    second = _add(store, {"pressure_advance": 0.05})
    store.set_calibration_active(first.id, True)
    active = {c.id: c.active for c in store.calibrations(active_only=False)}
    assert active == {first.id: True, second.id: False}
    store.set_calibration_active(first.id, False)
    assert store.calibrations() == []


def test_set_active_unknown_id(store: Store):
    with pytest.raises(KeyError):
        store.set_calibration_active(999, True)


def test_scope_check_rejects_unknown(store: Store):
    with pytest.raises(sqlite3.IntegrityError):
        _add(store, scope="foo")


def test_migration_23_adds_scans(tmp_path: Path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    pid = s.open_print(("a", "t", "g"), NOW, "external")
    conn = s._conn()
    conn.executescript(
        "BEGIN; ALTER TABLE jobs DROP COLUMN compile_json; DROP TABLE scans; ALTER TABLE prints DROP COLUMN start_flags;"
        " ALTER TABLE prints DROP COLUMN firmware; ALTER TABLE prints DROP COLUMN slice_json; ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 22; COMMIT;"
    )
    s.migrate()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    assert s.scans_for_print(pid) == []
    scan = s.add_scan(pid, "wall", "png", "ab" * 32, 0.2, '{"index": 1.0}', NOW)
    assert (scan.file, scan.coupon, scan.layer_height_mm) == (f"{scan.id}.png", "wall", 0.2)
    assert s.scans_for_print(pid) == [scan]
    s.set_print_fields(pid, start_flags='{"timelapse": false}', firmware="01.03.00.00")
    row = s.print_by_id(pid)
    assert (row.start_flags, row.firmware) == ('{"timelapse": false}', "01.03.00.00")
    s.close()
