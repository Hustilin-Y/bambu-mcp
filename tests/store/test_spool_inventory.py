"""Store parts of the spool inventory: slot presence, insertion questions, one slot per spool
(design 2026-11-28, 16.4 and 16.5a)."""

import pytest

from bambu_mcp.store.db import _MIGRATIONS, Store

EXT = (255, 254)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def _spool(store, brand="SUNLU"):
    return store.add_spool(brand, "PETG", "синий", "#1E4FC8", "Generic PETG @BBL P2S", 700, 1000)


def test_first_presence_only_records(store):
    assert store.record_presence(0, 1, True, 10.0) is False
    assert store.slot_questions() == {}


def test_empty_to_loaded_asks(store):
    store.record_presence(0, 1, False, 10.0)
    assert store.record_presence(0, 1, True, 20.0) is True
    assert store.slot_questions() == {(0, 1): 20.0}
    assert store.record_presence(0, 1, True, 30.0) is False  # still loaded: asked once
    assert store.slot_questions() == {(0, 1): 20.0}


def test_loaded_to_empty_drops_question_keeps_mapping(store):
    spool = _spool(store)
    store.map_slot(0, 1, spool)
    store.record_presence(0, 1, False, 10.0)
    store.record_presence(0, 1, True, 20.0)
    assert store.record_presence(0, 1, False, 30.0) is False
    assert store.slot_questions() == {}
    assert store.slot_spool(0, 1).id == spool


def test_answer_slot(store):
    store.record_presence(0, 2, False, 1.0)
    store.record_presence(0, 2, True, 2.0)
    store.answer_slot(0, 2)
    assert store.slot_questions() == {}


def test_place_spool_moves_it(store):
    spool = _spool(store)
    store.map_slot(0, 2, spool)
    store.map_slot(*EXT, spool)
    store.record_presence(0, 0, False, 1.0)
    store.record_presence(0, 0, True, 2.0)
    store.place_spool(0, 0, spool)
    assert store.spool_slots(spool) == [(0, 0)]
    assert store.slot_questions() == {}


def test_place_none_empties_and_answers(store):
    spool = _spool(store)
    store.map_slot(0, 3, spool)
    store.record_presence(0, 3, False, 1.0)
    store.record_presence(0, 3, True, 2.0)
    store.place_spool(0, 3, None)
    assert store.slot_spool(0, 3) is None and store.slot_questions() == {}


def test_all_slot_mappings(store):
    a, b = _spool(store), _spool(store, "Elegoo")
    store.map_slot(0, 0, a)
    store.map_slot(0, 1, b)
    store.map_slot(*EXT, b)
    assert store.all_slot_mappings() == {a: [(0, 0)], b: [(0, 1), EXT]}


def test_retire_clears_slots(store):
    spool = _spool(store)
    store.map_slot(0, 0, spool)
    store.retire_spool(spool)
    assert store.slot_spool(0, 0) is None
    assert not next(s for s in store.spools(active_only=False) if s.id == spool).active


def test_retire_unknown_spool(store):
    with pytest.raises(KeyError):
        store.retire_spool(99)


def test_migration_15_on_existing_db(tmp_path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    conn = s._conn()
    conn.executescript("BEGIN; ALTER TABLE jobs DROP COLUMN compile_json; DROP TABLE scans; ALTER TABLE prints DROP COLUMN start_flags; ALTER TABLE prints DROP COLUMN firmware; ALTER TABLE prints DROP COLUMN slice_json; DROP TABLE price_offers; DROP TABLE price_checks; DROP TABLE price_links; ALTER TABLE spools DROP COLUMN last_dried_on; ALTER TABLE spools DROP COLUMN low_stock_g; ALTER TABLE spools DROP COLUMN low_notified_at; DROP TABLE weighings; DROP TABLE catalogue_local; ALTER TABLE spools DROP COLUMN line_id; ALTER TABLE spools DROP COLUMN spool_kind; ALTER TABLE spools DROP COLUMN tare_g; ALTER TABLE spools DROP COLUMN tare_source; ALTER TABLE spools DROP COLUMN batch; ALTER TABLE spools DROP COLUMN seller; ALTER TABLE spools DROP COLUMN bought_on; DROP TABLE slot_presence; ALTER TABLE prints DROP COLUMN plan_g; ALTER TABLE prints DROP COLUMN plan_note; ALTER TABLE prints DROP COLUMN end_percent; ALTER TABLE outbox DROP COLUMN keep_buttons; ALTER TABLE jobs DROP COLUMN slots_json; DROP TABLE print_spools; DROP TABLE calibrations; ALTER TABLE spools DROP COLUMN colour_slug; ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 14; COMMIT;")
    # add_spool writes the post-19 columns, so seed the old schema directly
    spool = conn.execute(
        "INSERT INTO spools (brand, material, color_name, color_hex, price_uah, net_g, remaining_g)"
        " VALUES ('SUNLU', 'PETG', 'blue', '#1E4FC8', 700, 1000, 1000)"
    ).lastrowid
    s.migrate()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    assert s.spools()[0].id == spool
    assert 15 in _MIGRATIONS
    s.close()
