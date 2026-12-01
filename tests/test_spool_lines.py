import dataclasses

import pytest

from bambu_mcp.catalogue import Catalogue, SpoolKind, load_builtin
from bambu_mcp.spool_lines import effective_tare, spool_defaults
from bambu_mcp.store.db import Store


def _two_kinds():
    base = load_builtin().get("sunlu-petg")
    return dataclasses.replace(
        base,
        spools=(SpoolKind("plastic", 1000, 180, "community"), SpoolKind("cardboard", 1000, 40, "maker")),
    )


def _get(s, sid):
    return next(x for x in s.spools(active_only=False) if x.id == sid)


def _store(tmp_path):
    s = Store(tmp_path / "t.db")
    s.migrate()
    return s


def test_defaults_single_kind():
    line = load_builtin().get("sunlu-petg")
    kind = line.spools[0]
    d = spool_defaults(line, None)
    assert d == {
        "brand": line.brand, "material": line.material, "net_g": kind.net_g,
        "tare_g": kind.tare_g, "tare_source": "catalogue", "spool_kind": kind.kind,
    }


def test_defaults_several_kinds_need_a_name():
    with pytest.raises(ValueError, match="sells several spool kinds: plastic, cardboard; name one"):
        spool_defaults(_two_kinds(), None)
    assert spool_defaults(_two_kinds(), "cardboard")["tare_g"] == 40


def test_defaults_kind_not_sold():
    with pytest.raises(ValueError, match="plastic, cardboard"):
        spool_defaults(_two_kinds(), "refill")


def test_defaults_local_line_keeps_source():
    line = dataclasses.replace(
        _two_kinds(), local=True, spools=(SpoolKind("plastic", 1000, 176, "measured"),)
    )
    assert spool_defaults(line, None)["tare_source"] == "measured"


def test_effective_tare_order(tmp_path):
    s = _store(tmp_path)
    line = load_builtin().get("sunlu-petg")
    cat = Catalogue({line.id: line})
    kind = line.spools[0]
    sid = s.add_spool("B", "PETG", "x", "#000000", None, 1.0, 1000, line_id=line.id, spool_kind=kind.kind)
    assert effective_tare(_get(s, sid), cat) == (kind.tare_g, "catalogue")
    s.update_spool(sid, tare_g=171.5, tare_source="measured")
    assert effective_tare(_get(s, sid), cat) == (171.5, "measured")


def test_effective_tare_legacy_spool_is_none(tmp_path):
    s = _store(tmp_path)
    sid = s.add_spool("B", "PETG", "x", "#000000", None, 1.0, 1000)
    assert effective_tare(_get(s, sid), load_builtin()) is None


def test_effective_tare_unknown_line_or_kind(tmp_path):
    s = _store(tmp_path)
    sid = s.add_spool("B", "PETG", "x", "#000000", None, 1.0, 1000, line_id="gone", spool_kind="plastic")
    assert effective_tare(_get(s, sid), load_builtin()) is None


def test_add_spool_stores_line_fields(tmp_path):
    s = _store(tmp_path)
    sid = s.add_spool(
        "B", "PETG", "x", "#000000", None, 1.0, 1000, line_id="l", spool_kind="plastic",
        tare_g=150.0, tare_source="measured", batch="b1", seller="shop", bought_on="2026-12-01",
    )
    sp = _get(s, sid)
    assert (sp.line_id, sp.spool_kind, sp.tare_g, sp.tare_source, sp.batch, sp.seller, sp.bought_on) == (
        "l", "plastic", 150.0, "measured", "b1", "shop", "2026-12-01")


def test_local_edit_of_one_kind_leaves_the_other_kind_catalogue(tmp_path):
    """A local edit makes the whole line local: the untouched kind still reports "catalogue",
    never its raw TOML source ("maker", "community")."""
    line = dataclasses.replace(
        _two_kinds(), local=True,
        spools=(SpoolKind("plastic", 1000, 176, "measured"), SpoolKind("cardboard", 1000, 40, "maker")),
    )
    assert spool_defaults(line, "plastic")["tare_source"] == "measured"
    assert spool_defaults(line, "cardboard")["tare_source"] == "catalogue"
    s = _store(tmp_path)
    cat = Catalogue({line.id: line})
    plastic = s.add_spool("B", "PETG", "x", "#000000", None, 1.0, 1000, line_id=line.id, spool_kind="plastic")
    cardboard = s.add_spool("B", "PETG", "x", "#000000", None, 1.0, 1000, line_id=line.id, spool_kind="cardboard")
    assert effective_tare(_get(s, plastic), cat) == (176, "measured")
    assert effective_tare(_get(s, cardboard), cat) == (40, "catalogue")
