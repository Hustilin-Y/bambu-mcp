import dataclasses
from pathlib import Path

import pytest

from bambu_mcp.catalogue import Catalogue, CatalogueError, SpoolKind, load_builtin
from bambu_mcp.catalogue.local import catalogue_for, local_line, merged
from bambu_mcp.store.db import Store

_NEW = {
    "brand": "555", "name": "PLA", "material": "PLA",
    "spool": [{"kind": "plastic", "net_g": 1000, "tare_g": 150, "tare_source": "measured"}],
}


def test_local_overrides_one_field():
    b = load_builtin()
    base = b.get("sunlu-petg")
    assert base.spool("plastic").tare_g != 176 and not base.local
    local = {"sunlu-petg": {"spool": [{"kind": "plastic", "net_g": 1000, "tare_g": 176, "tare_source": "measured"}]}}
    line = merged(b, local).get("sunlu-petg")
    assert line.spool("plastic").tare_g == 176
    assert line.spool("plastic").tare_source == "measured"
    assert (line.name, line.nozzle_c, line.brand) == (base.name, base.nozzle_c, base.brand)
    assert line.local is True
    assert b.get("sunlu-petg").spool("plastic").tare_g != 176  # builtin untouched
    other = next(i for i in b.lines if i != "sunlu-petg")
    assert merged(b, local).get(other).local is False


def test_local_spool_replaces_only_that_kind():
    base = dataclasses.replace(
        load_builtin().get("sunlu-petg"),
        spools=(SpoolKind("plastic", 1000, 180, "community"), SpoolKind("cardboard", 1000, 40, "maker")),
    )
    b = Catalogue({base.id: base})
    kinds = ["plastic", "cardboard"]
    new = {"kind": kinds[0], "net_g": 500, "tare_g": 10, "tare_source": "measured"}
    line = merged(b, {base.id: {"spool": [new]}}).get(base.id)
    assert line.spool(kinds[0]).net_g == 500
    assert line.spool(kinds[1]) == base.spool(kinds[1])


def test_local_scalar_key_overrides():
    line = merged(load_builtin(), {"sunlu-petg": {"nozzle_c": [230, 250]}}).get("sunlu-petg")
    assert line.nozzle_c == (230, 250)


def test_local_new_line_must_be_complete():
    with pytest.raises(CatalogueError):
        local_line(load_builtin(), "new-line", {"brand": "555"})
    assert "new-line" in merged(load_builtin(), {"new-line": {"brand": "555"}}).broken


def test_local_new_complete_line():
    line = merged(load_builtin(), {"555-pla": _NEW}).get("555-pla")
    assert line.local and line.id == "555-pla" and line.spool("plastic").tare_g == 150


@pytest.mark.parametrize(
    "lid, data",
    [
        ("sunlu-petg", {"bogus": 1}),
        ("sunlu-petg", {"spool": [{"kind": "plastic", "net_g": 1000, "tare_g": 900, "tare_source": "x"}]}),
        ("sunlu-petg", {"spool": [{"kind": "plastic", "net_g": 1000, "tare_g": 5}]}),
        ("sunlu-petg", {"spool": "plastic"}),
        ("sunlu-petg", {"id": "other"}),
        ("sunlu-petg", {"material": "Unobtainium"}),
        ("Bad Id", _NEW),
    ],
)
def test_invalid_local_data_raises(lid, data):
    with pytest.raises(CatalogueError, match="local: "):
        local_line(load_builtin(), lid, data)


def test_merged_skips_a_broken_entry_and_names_it(caplog):
    b = load_builtin()
    cat = merged(b, {"sunlu-petg": {"material": "Unobtainium"}, "555-pla": _NEW, "acme": {"brand": "x"}})
    assert set(cat.broken) == {"sunlu-petg", "acme"}
    assert "Unobtainium" in cat.broken["sunlu-petg"]
    assert cat.get("sunlu-petg") == b.get("sunlu-petg")  # the built-in line, without the broken edit
    assert cat.get("555-pla").local and "acme" not in cat.lines
    assert "sunlu-petg" in caplog.text and "acme" in caplog.text
    assert dict(merged(b, {}).broken) == {} and dict(b.broken) == {}


def test_catalogue_for_reads_store(tmp_path: Path):
    s = Store(tmp_path / "b.db")
    s.migrate()
    s.put_local_line("555-pla", _NEW)
    cat = catalogue_for(s)
    assert cat.get("555-pla").local and "sunlu-petg" in cat.lines
    s.close()


def test_delete_local_line(tmp_path: Path):
    s = Store(tmp_path / "d.db")
    s.migrate()
    s.put_local_line("555-pla", _NEW)
    assert s.delete_local_line("555-pla") is True
    assert s.local_lines() == {}
    assert s.delete_local_line("555-pla") is False
    s.close()


def test_local_tips_override_and_round_trip_over_a_builtin_line():
    b = load_builtin()
    assert b.get("sunlu-petg").tips  # the shipped tips survive a merge that does not touch them
    untouched = merged(b, {"sunlu-petg": {"dry_c": 55}}).get("sunlu-petg")
    assert untouched.tips == b.get("sunlu-petg").tips
    line = merged(b, {"sunlu-petg": {"tips": ["Своя заметка."]}}).get("sunlu-petg")
    assert line.tips == ("Своя заметка.",)


@pytest.mark.parametrize("tip", ["Сушить — всегда.", "Сушить; потом печатать.", "я" * 141])
def test_local_bad_tips_are_rejected_naming_the_line(tip):
    with pytest.raises(CatalogueError, match=r"local: 555-pla: tips"):
        local_line(load_builtin(), "555-pla", {**_NEW, "tips": [tip]})
    with pytest.raises(CatalogueError, match=r"local: sunlu-petg: tips"):
        local_line(load_builtin(), "sunlu-petg", {"tips": [tip]})
    cat = merged(load_builtin(), {"sunlu-petg": {"tips": [tip]}})
    assert "sunlu-petg" in cat.broken
    assert cat.get("sunlu-petg") == load_builtin().get("sunlu-petg")


def test_local_effect_overlay_keeps_builtin_and_overrides():
    b = load_builtin()
    assert merged(b, {"sunlu-silk-pla-plus": {"notes": ["n"]}}).get("sunlu-silk-pla-plus").effect == "silk"
    line = merged(b, {"sunlu-silk-pla-plus": {"colour_effects": {"glow-green": "glow"}}}).get("sunlu-silk-pla-plus")
    assert line.effect == "silk" and dict(line.colour_effects) == {"glow-green": "glow"}
    assert merged(b, {"sunlu-pla": {"effect": "marble"}}).get("sunlu-pla").effect == "marble"
    bad = merged(b, {"sunlu-pla": {"effect": "sparkly"}})
    assert "sunlu-pla" in bad.broken and bad.get("sunlu-pla").effect is None
