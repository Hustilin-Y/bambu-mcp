from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date, datetime

import pytest

from bambu_mcp.catalogue import Catalogue, Line, load_builtin
from bambu_mcp.filament_resolve import (
    Resolution,
    Value,
    batch_token,
    catalogue_reference,
    fallback_base,
    resolve,
)
from bambu_mcp.materials import BUILT_IN
from bambu_mcp.store.models import Calibration, Spool
from bambu_profiles import load_profile

P2S = load_profile("p2s")
SUFFIX = " @BBL P2S"

LINE = Line(
    id="acme-petg", brand="ACME", name="PETG", material="PETG", density=1.27, nozzle_c=(230, 250),
    base_preset="Generic PETG", tray_info_idx="GFG99", verified=True,
)
CAT = Catalogue({LINE.id: LINE})


def spool(**kw) -> Spool:
    base = dict(
        id=7, brand="ACME", material="PETG", color_name="Black", color_hex="000000", filament_preset=None,
        price_uah=500.0, net_g=1000.0, remaining_g=1000.0, active=True, line_id=LINE.id,
    )
    base.update(kw)
    return Spool(**base)


_ids = iter(range(1, 10_000))


def cal(scope="line", key="", values=None, *, line_id=LINE.id, profile="p2s", nozzle="0.4",
        nozzle_type="standard", active=True, test="flow", on=date(2026, 12, 3), id=None) -> Calibration:
    return Calibration(
        id=id if id is not None else next(_ids), line_id=line_id, scope=scope, scope_key=key,
        printer_profile=profile, nozzle_diameter=nozzle, nozzle_type=nozzle_type,
        values=values if values is not None else {"filament_flow_ratio": 0.98}, test=test, measured_on=on,
        notes=None, active=active, created_at=datetime(2026, 12, 3, 12, 0),
    )


def run(s=None, cals=(), nozzle="0.4", bases=None, cat=CAT) -> Resolution:
    r = resolve(s or spool(), cat, list(cals), P2S, nozzle, bases)
    assert r is not None
    return r


def test_unlinked_spool_or_unknown_line_is_none():
    assert resolve(spool(line_id=None), CAT, [], P2S, "0.4", None) is None
    assert resolve(spool(line_id="nope"), CAT, [], P2S, "0.4", None) is None


def test_layering_spool_beats_batch_beats_colour_beats_line_beats_catalogue():
    s = spool(colour_slug="black", batch="B12")
    key = "filament_flow_ratio"
    cals = [
        cal("line", "", {key: 0.95, "nozzle_temperature_range_low": 235, "filament_max_volumetric_speed": 12}),
        cal("colour", "black", {key: 0.96, "pressure_advance": 0.02}),
        cal("batch", "B12", {key: 0.97, "filament_max_volumetric_speed": 14}),
        cal("spool", "7", {key: 0.99}),
    ]
    r = run(s, cals)
    assert r.values[key] == Value(0.99, "spool", "калибровка 03.12, flow")
    assert r.values["filament_max_volumetric_speed"].layer == "batch"
    assert r.values["filament_max_volumetric_speed"].value == 14
    assert r.values["pressure_advance"].layer == "colour"
    assert r.values["nozzle_temperature_range_low"] == Value(235, "line", "калибровка 03.12, flow")
    assert r.values["nozzle_temperature_range_high"] == Value(250, "catalogue", "каталог")
    assert r.values["filament_density"] == Value(1.27, "catalogue", "каталог")
    assert r.overrides() == {
        key: 0.99, "filament_max_volumetric_speed": 14, "pressure_advance": 0.02,
        "nozzle_temperature_range_low": 235, "nozzle_temperature_range_high": 250, "filament_density": 1.27,
    }


def test_layer_order_does_not_depend_on_input_order():
    s = spool(colour_slug="black")
    cals = [cal("colour", "black", {"filament_flow_ratio": 0.96}), cal("line", "", {"filament_flow_ratio": 0.95})]
    assert run(s, cals).values["filament_flow_ratio"].value == 0.96
    assert run(s, list(reversed(cals))).values["filament_flow_ratio"].value == 0.96


def test_scope_keys_must_match_the_spool():
    s = spool(colour_slug="black", batch="B12")
    cals = [
        cal("colour", "white", {"filament_flow_ratio": 0.91}),
        cal("batch", "B13", {"filament_flow_ratio": 0.92}),
        cal("spool", "8", {"filament_flow_ratio": 0.93}),
        cal("line", "", {"filament_flow_ratio": 0.94}, line_id="other-line"),
    ]
    assert "filament_flow_ratio" not in run(s, cals).values


def test_unverified_catalogue_values_are_ignored():
    cat = Catalogue({LINE.id: replace(LINE, verified=False)})
    r = run(cat=cat)
    assert r.values == {}
    assert r.overrides() == {}


def test_other_nozzle_profile_type_and_inactive_are_ignored():
    cals = [
        cal(values={"filament_flow_ratio": 0.91}, nozzle="0.4"),
        cal(values={"filament_flow_ratio": 0.92}, profile="a1", nozzle="0.6"),
        cal(values={"filament_flow_ratio": 0.93}, nozzle="0.6", nozzle_type="high-flow"),
        cal(values={"filament_flow_ratio": 0.94}, nozzle="0.6", active=False),
    ]
    r = run(cals=cals, nozzle="0.6")
    assert "filament_flow_ratio" not in r.values
    assert "калибровки для сопла 0.6 нет" in r.notes_ru
    assert run(cals=cals, nozzle="0.4").values["filament_flow_ratio"].value == 0.91


def test_no_note_about_calibration_when_one_applies():
    r = run(cals=[cal()])
    assert not any("калибровки для сопла" in n for n in r.notes_ru)


def test_note_when_spool_has_no_colour_but_line_has_colour_calibrations():
    r = run(spool(colour_slug=None), [cal("colour", "black")])
    assert any("цвет" in n for n in r.notes_ru)
    assert not any("цвет" in n for n in run(spool(colour_slug="black"), [cal("colour", "black")]).notes_ru)
    assert not any("цвет" in n for n in run(spool(colour_slug=None), [cal()]).notes_ru)


def test_invalid_stored_values_raise_naming_the_calibration():
    with pytest.raises(ValueError, match="calibration 4242"):
        run(cals=[cal(values={"filament_flow_ratio": 5.0}, id=4242)])
    with pytest.raises(ValueError, match="calibration 4243"):
        run(cals=[cal(values={"bogus_key": 1}, id=4243)])


def test_sunlu_petg_falls_back_to_generic_petg():
    cat = load_builtin()
    s = spool(line_id="sunlu-petg", brand="SUNLU")
    r = run(s, bases=frozenset({"Generic PETG @BBL P2S"}), cat=cat)
    assert r.base == "Generic PETG @BBL P2S"
    assert r.base_fallback == "SUNLU PETG @BBL P2S"
    assert "базового пресета SUNLU для P2S нет, беру Generic PETG" in r.notes_ru


def test_vendor_base_kept_when_available_or_unknown():
    cat = load_builtin()
    s = spool(line_id="sunlu-petg", brand="SUNLU")
    for bases in (None, frozenset({"SUNLU PETG @BBL P2S", "Generic PETG @BBL P2S"})):
        r = run(s, bases=bases, cat=cat)
        assert r.base == "SUNLU PETG @BBL P2S"
        assert r.base_fallback is None
        assert not any("базового пресета" in n for n in r.notes_ru)


def test_elegoo_rapid_petg_keeps_generic_petg_hf():
    cat = load_builtin()
    s = spool(line_id="elegoo-rapid-petg", brand="ELEGOO")
    r = run(s, bases=frozenset({"Generic PETG HF @BBL P2S", "Generic PETG @BBL P2S"}), cat=cat)
    assert r.base == "Generic PETG HF @BBL P2S"
    assert r.base_fallback is None


def test_silk_line_falls_back_to_generic_pla_silk():
    cat = load_builtin()
    s = spool(line_id="sunlu-silk-pla-plus", brand="SUNLU", material="PLA")
    r = run(s, bases=frozenset({"Generic PLA Silk @BBL P2S"}), cat=cat)
    assert r.base == "Generic PLA Silk @BBL P2S"


@pytest.mark.parametrize(
    ("material", "tags", "idx", "expected"),
    [
        ("PLA", ("silk",), None, "Generic PLA Silk"),
        ("PLA", ("hs",), None, "Generic PLA High Speed"),
        ("PETG", ("hs", "matte"), None, "Generic PETG HF"),
        ("PETG", (), "GFSNL08", "Generic PETG"),
        ("PLA", ("matte",), None, "Generic PLA"),
        ("PETG-CF", ("cf",), None, "Generic PETG-CF"),
        ("TPU", ("silk",), None, "Generic TPU"),
        ("PA", ("cf",), None, "Generic PA"),
        ("PLA", (), "GFL95", "Generic PLA High Speed"),
        ("PETG", ("hs",), "GFG99", "Generic PETG HF"),
        ("PLA", ("silk",), "GFL99", "Generic PLA Silk"),
        ("PLA", ("hs",), "GFL99", "Generic PLA High Speed"),
    ],
)
def test_fallback_base(material, tags, idx, expected):
    line = Line(id="x", brand="X", name="X", material=material, tags=tags, tray_info_idx=idx)
    assert fallback_base(line, SUFFIX) == expected + SUFFIX


def test_every_builtin_line_falls_back_to_a_built_in_material():
    keys = {m.key + SUFFIX for m in BUILT_IN}
    for line in load_builtin().lines.values():
        assert fallback_base(line, SUFFIX) in keys, line.id


def test_line_without_base_preset_uses_generic_with_note():
    cat = Catalogue({LINE.id: replace(LINE, base_preset=None)})
    r = run(cat=cat)
    assert r.base == "Generic PETG @BBL P2S"
    assert any("Generic PETG" in n for n in r.notes_ru)


def test_preset_name_plain_and_with_colour():
    assert run(spool(colour_slug=None)).preset_name == "BMCP ACME PETG @P2S 0.4"
    assert run(spool(colour_slug="black")).preset_name == "BMCP ACME PETG black @P2S 0.4"


def test_preset_name_sunlu_example():
    cat = load_builtin()
    r = run(spool(line_id="sunlu-petg", brand="SUNLU", colour_slug="black"), cat=cat)
    assert r.preset_name == "BMCP SUNLU PETG black @P2S 0.4"


def test_preset_name_with_batch_and_spool_layers():
    s = spool(colour_slug="black", batch="B12")
    cals = [cal("batch", "B12", nozzle="0.6"), cal("spool", "7", {"pressure_advance": 0.03}, nozzle="0.6")]
    r = run(s, cals, nozzle="0.6")
    assert r.preset_name == "BMCP ACME PETG black b-B12 #7 @P2S 0.6"
    # batch text without a batch calibration stays out of the name
    assert run(s).preset_name == "BMCP ACME PETG black @P2S 0.4"


def test_notes_have_no_em_dash_or_semicolon():
    cat = load_builtin()
    s = spool(line_id="sunlu-petg", brand="SUNLU", colour_slug=None)
    cals = [cal("colour", "black", line_id="sunlu-petg", nozzle="0.6")]
    r = run(s, cals, nozzle="0.6", bases=frozenset({"Generic PETG @BBL P2S"}), cat=cat)
    r2 = run(spool(colour_slug=None), [cal("colour", "black")], cat=Catalogue({LINE.id: replace(LINE, base_preset=None)}))
    notes = r.notes_ru + r2.notes_ru
    assert len(notes) >= 4
    for text in notes + tuple(v.source for v in run(cals=[cal()]).values.values()):
        assert "—" not in text and ";" not in text


def _sha6(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]


@pytest.mark.parametrize(
    ("batch", "token"),
    [
        ("B12", "B12"),
        ("lot-2026.12_a", "lot-2026.12_a"),
        ("A/B:C*?", "A-B-C-" + _sha6("A/B:C*?")),
        ("  lot 2026/12  ", "lot-2026-12-" + _sha6("  lot 2026/12  ")),
        ("/:*?", _sha6("/:*?")),
        ("x" * 40, "x" * 24 + "-" + _sha6("x" * 40)),
    ],
)
def test_batch_token_is_file_name_safe(batch, token):
    assert batch_token(batch) == token
    s = spool(colour_slug="black", batch=batch)
    r = run(s, [cal("batch", batch)])
    assert r.preset_name == f"BMCP ACME PETG black b-{token} @P2S 0.4"


def test_batch_tokens_do_not_collide():
    assert batch_token("A/B") != batch_token("A:B")
    assert batch_token("x" * 30 + "1") != batch_token("x" * 30 + "2")
    assert batch_token("/") != batch_token(":")
    assert batch_token("A/B") != batch_token("A-B")


def test_preset_name_has_no_windows_unsafe_characters():
    line = replace(LINE, brand='A<C>"ME', name="PETG/HF: x|y\\z")
    s = spool(colour_slug="black", batch="A/B:C*?")
    r = run(s, [cal("batch", "A/B:C*?"), cal("spool", "7")], cat=Catalogue({LINE.id: line}))
    assert not any(ch in r.preset_name for ch in '<>:"/\\|?*')
    assert r.preset_name.startswith("BMCP ")


UNKNOWN_BASES_NOTE = "ПК ещё не сообщил свои пресеты, база может смениться на Generic"


def test_vendor_base_with_unknown_bases_warns_it_may_change():
    cat = load_builtin()
    s = spool(line_id="sunlu-petg", brand="SUNLU")
    assert UNKNOWN_BASES_NOTE in run(s, bases=None, cat=cat).notes_ru
    assert UNKNOWN_BASES_NOTE not in run(s, bases=frozenset({"SUNLU PETG @BBL P2S"}), cat=cat).notes_ru
    assert UNKNOWN_BASES_NOTE not in run(bases=None).notes_ru  # a Generic base never changes


def test_invalid_verified_catalogue_values_raise_naming_the_line():
    for bad in (replace(LINE, density=99.0), replace(LINE, nozzle_c=(5, 900))):
        with pytest.raises(ValueError, match="line acme-petg"):
            run(cat=Catalogue({LINE.id: bad}))


def test_catalogue_reference_lists_only_unverified_values():
    assert catalogue_reference(LINE) == {}  # verified: applied as the catalogue layer instead
    assert catalogue_reference(replace(LINE, verified=False)) == {
        "nozzle_temperature_range_low": 230, "nozzle_temperature_range_high": 250, "filament_density": 1.27,
    }
    assert catalogue_reference(replace(LINE, verified=False, nozzle_c=None, density=None)) == {}
