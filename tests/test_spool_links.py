from __future__ import annotations

from bambu_mcp.catalogue import Catalogue, Line
from bambu_mcp.spool_links import link_candidates
from bambu_mcp.store.models import Spool


def _spool(brand="ELEGOO", material="PLA", color_name="Grey", tray_info_idx=None) -> Spool:
    return Spool(id=1, brand=brand, material=material, color_name=color_name, color_hex="#808080",
                 filament_preset=None, price_uah=500, net_g=1000, remaining_g=1000, active=True,
                 tray_info_idx=tray_info_idx)


def _cat(*lines: Line) -> Catalogue:
    return Catalogue(lines={line.id: line for line in lines})


PLA = Line(id="elegoo-pla", brand="Elegoo", name="PLA", material="PLA")
PLA_PLUS = Line(id="elegoo-pla-plus", brand="Elegoo", name="PLA+", material="PLA", researched=True)
SILK = Line(id="elegoo-silk", brand="Elegoo", name="Silk PLA", material="PLA", tags=("silk",))
MATTE = Line(id="elegoo-matte", brand="Elegoo", name="Matte PLA", material="PLA", tags=("matte",))
PETG = Line(id="elegoo-petg", brand="Elegoo", name="PETG", material="PETG")
OTHER = Line(id="sunlu-pla", brand="Sunlu", name="PLA", material="PLA")
CAT = _cat(PLA, PLA_PLUS, SILK, MATTE, PETG, OTHER)


def test_candidates_need_brand_and_material():
    found = link_candidates(_spool(brand=" elegoo "), CAT, limit=10)
    assert found and all(line.brand.lower() == "elegoo" and line.material == "PLA" for line, _ in found)
    assert all(r[:2] == ["brand", "material"] for _, r in found)


def test_unknown_brand_has_no_candidates():
    assert link_candidates(_spool(brand="555", material="PETG"), CAT) == []


def test_tray_info_idx_ranks_first():
    cat = _cat(PLA, Line(id="elegoo-x", brand="Elegoo", name="X", material="PLA", tray_info_idx="GFA00"))
    top, reasons = link_candidates(_spool(tray_info_idx="GFA00"), cat)[0]
    assert top.id == "elegoo-x" and "tray_info_idx" in reasons


def test_colour_word_matches_tag():
    top, reasons = link_candidates(_spool(color_name="Шёлк золото"), CAT)[0]
    assert top.id == "elegoo-silk" and "name word 'шёлк'" in reasons
    top, reasons = link_candidates(_spool(color_name="Мат серый"), CAT)[0]
    assert top.id == "elegoo-matte" and "name word 'мат'" in reasons


def test_researched_then_id_and_limit():
    found = link_candidates(_spool(), CAT, limit=2)
    assert [line.id for line, _ in found] == ["elegoo-pla-plus", "elegoo-matte"]


def test_lowercase_spool_material_matches():
    assert [line.id for line, _ in link_candidates(_spool(material="pla"), CAT, limit=1)] == ["elegoo-pla-plus"]


def test_repeated_colour_word_counts_once():
    _, reasons = link_candidates(_spool(color_name="silk silk gold"), CAT)[0]
    assert reasons.count("name word 'silk'") == 1
