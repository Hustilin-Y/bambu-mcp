"""The shared spool edit checks: knowledge-base fields and `clear` (MCP update_spool and the tab)."""

import dataclasses
from datetime import date

import pytest

from bambu_mcp.catalogue import Catalogue, SpoolKind, load_builtin
from bambu_mcp.spool_edit import CLEARABLE, KbRefused, check_kb_fields
from bambu_mcp.store.db import Store

TODAY = date(2026, 12, 2)


def _catalogue():
    builtin = load_builtin()
    two = dataclasses.replace(
        builtin.get("sunlu-petg"),
        spools=(SpoolKind("plastic", 1000, 180, "community"), SpoolKind("cardboard", 1000, 40, "maker")),
    )
    return Catalogue({**builtin.lines, "sunlu-petg": two})


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    s.migrate()
    yield s
    s.close()


def _spool(store, **fields):
    sid = store.add_spool("SUNLU", "PETG", "Blue", "#0000FF", None, 700.0, 1000)
    if fields:
        store.update_spool(sid, **fields)
    return next(s for s in store.spools(active_only=False) if s.id == sid)


def check(store, spool, raw):
    return check_kb_fields(raw, store, _catalogue(), spool, today=TODAY)


def test_clearable_names():
    assert CLEARABLE == ("line_id", "spool_kind", "batch", "colour_slug", "seller", "bought_on", "low_stock_g")


def test_nothing_given_changes_nothing(store):
    assert check(store, _spool(store), {}) == {}


def test_valid_values_pass_and_batch_is_trimmed(store):
    got = check(store, _spool(store), {"batch": " B1 ", "seller": "Rozetka", "bought_on": "2026-11-30",
                                       "colour_slug": "jet-black", "low_stock_g": 150})
    assert got == {"batch": "B1", "seller": "Rozetka", "bought_on": "2026-11-30",
                   "colour_slug": "jet-black", "low_stock_g": 150}


@pytest.mark.parametrize("raw,reason", [
    ({"line_id": "nope"}, "линейка nope не найдена"),
    ({"low_stock_g": -1}, "порог"),
    ({"low_stock_g": float("nan")}, "порог"),
    ({"low_stock_g": True}, "порог"),
    ({"low_stock_g": "5"}, "порог"),
    ({"colour_slug": "Black"}, "colour_slug"),
    ({"colour_slug": "-x"}, "colour_slug"),
    ({"bought_on": "2026-13-01"}, "дата покупки"),
    ({"bought_on": "вчера"}, "дата покупки"),
    ({"bought_on": "2027-01-01"}, "дата покупки"),
    ({"batch": 5}, "партия"),
    ({"batch": "  "}, "партия"),
    ({"seller": ""}, "продавец"),
    ({"line_id": 7}, "линейка"),
])
def test_refusals_are_russian_and_named(store, raw, reason):
    with pytest.raises(ValueError) as exc:
        check(store, _spool(store), raw)
    assert reason in str(exc.value)
    assert "—" not in str(exc.value) and ";" not in str(exc.value)


def test_refusal_carries_an_english_text_for_the_mcp_tool(store):
    with pytest.raises(KbRefused) as exc:
        check(store, _spool(store), {"low_stock_g": -1})
    assert exc.value.en == "low_stock_g must be 0 (off) or more grams"


def test_today_may_be_bought(store):
    assert check(store, _spool(store), {"bought_on": "2026-12-02"}) == {"bought_on": "2026-12-02"}


def test_kind_needs_a_line(store):
    with pytest.raises(ValueError, match="тип катушки"):
        check(store, _spool(store), {"spool_kind": "plastic"})


def test_kind_not_sold_by_the_line_is_refused_with_the_sold_ones(store):
    with pytest.raises(ValueError, match="plastic, cardboard"):
        check(store, _spool(store), {"line_id": "sunlu-petg", "spool_kind": "refill"})


def test_a_new_kind_drops_a_catalogue_tare_but_keeps_a_measured_one(store):
    snap = _spool(store, line_id="sunlu-petg", spool_kind="plastic", tare_g=180, tare_source="catalogue")
    assert check(store, snap, {"spool_kind": "cardboard"}) == {
        "spool_kind": "cardboard", "tare_g": None, "tare_source": None}
    measured = _spool(store, line_id="sunlu-petg", spool_kind="plastic", tare_g=190, tare_source="measured")
    assert check(store, measured, {"spool_kind": "cardboard"}) == {"spool_kind": "cardboard"}  # Review Focus 3


def test_the_same_line_and_kind_keeps_the_snapshot(store):
    snap = _spool(store, line_id="sunlu-petg", spool_kind="plastic", tare_g=180, tare_source="catalogue")
    assert check(store, snap, {"line_id": "sunlu-petg", "spool_kind": "plastic"}) == {
        "line_id": "sunlu-petg", "spool_kind": "plastic"}


@pytest.mark.parametrize("name", CLEARABLE)
def test_every_clearable_field_clears_to_none(store, name):
    spool = _spool(store, batch="b", colour_slug="x", seller="s", bought_on="2026-11-01", low_stock_g=100,
                   line_id="sunlu-petg", spool_kind="plastic")
    got = check(store, spool, {"clear": [name]})
    assert got[name] is None


def test_clearing_the_line_clears_the_kind_and_a_catalogue_tare_but_not_the_colour(store):
    spool = _spool(store, line_id="sunlu-petg", spool_kind="plastic", tare_g=180, tare_source="catalogue",
                   colour_slug="jet-black")
    assert check(store, spool, {"clear": ["line_id"]}) == {
        "line_id": None, "spool_kind": None, "tare_g": None, "tare_source": None}  # Review Focus 2


def test_clearing_the_line_keeps_a_measured_tare(store):
    spool = _spool(store, line_id="sunlu-petg", spool_kind="plastic", tare_g=190, tare_source="measured")
    assert check(store, spool, {"clear": ["line_id"]}) == {"line_id": None, "spool_kind": None}


def test_clearing_the_kind_alone_drops_a_catalogue_tare(store):
    spool = _spool(store, line_id="sunlu-petg", spool_kind="plastic", tare_g=180, tare_source="catalogue")
    assert check(store, spool, {"clear": ["spool_kind"]}) == {
        "spool_kind": None, "tare_g": None, "tare_source": None}


def test_clearing_a_line_of_a_removed_catalogue_entry_works(store):
    spool = _spool(store, line_id="gone-line", spool_kind="plastic")
    assert check(store, spool, {"clear": ["line_id"]})["line_id"] is None


@pytest.mark.parametrize("raw,reason", [
    ({"clear": "batch"}, "список"),
    ({"clear": [3]}, "нельзя очистить"),
    ({"clear": ["brand"]}, "нельзя очистить"),
    ({"clear": ["batch"], "batch": "b"}, "и задан, и очищается"),
    ({"clear": ["line_id"], "spool_kind": "plastic"}, "тип катушки"),
])
def test_clear_refusals(store, raw, reason):
    with pytest.raises(ValueError, match=reason):
        check(store, _spool(store, line_id="sunlu-petg", spool_kind="plastic"), raw)


def test_clearing_the_line_while_setting_a_new_one_is_refused(store):
    with pytest.raises(ValueError, match="и задан, и очищается"):
        check(store, _spool(store), {"clear": ["line_id"], "line_id": "sunlu-petg"})


def test_none_values_mean_not_given(store):
    assert check(store, _spool(store), {"batch": None, "line_id": None, "clear": None}) == {}
