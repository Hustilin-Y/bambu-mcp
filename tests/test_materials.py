"""The material table for the spool inventory (design 2026-11-28, 16.3)."""

import pytest

from bambu_mcp.materials import BUILT_IN, material_key, material_of, materials, preset_name, preset_suffix
from bambu_mcp.printer.link import TRAY_TYPES
from bambu_mcp.store.models import Spool
from bambu_profiles import load_profile

P2S = load_profile("p2s")


def spool(preset, material="PETG", idx="GFG99", low=220, high=270, id=1):
    return Spool(id=id, brand="SUNLU", material=material, color_name="синий", color_hex="#1E4FC8",
                 filament_preset=preset, price_uah=700, net_g=1000, remaining_g=1000, active=True,
                 tray_info_idx=idx, nozzle_temp_min=low, nozzle_temp_max=high)


def test_built_in_within_tray_types():
    assert {m.tray_type for m in BUILT_IN} <= set(TRAY_TYPES)
    assert len({m.key for m in BUILT_IN}) == len(BUILT_IN) == 13
    assert BUILT_IN[0].key == "Generic PLA"


def test_built_in_values_match_studio():
    by_key = {m.key: m for m in BUILT_IN}
    silk = by_key["Generic PLA Silk"]
    assert (silk.tray_type, silk.tray_info_idx, silk.nozzle_min, silk.nozzle_max) == ("PLA", "GFL96", 190, 240)
    pc = by_key["Generic PC"]
    assert (pc.tray_type, pc.tray_info_idx, pc.nozzle_min, pc.nozzle_max) == ("PC", "GFC99", 260, 290)


def test_preset_name_uses_profile_suffix():
    petg = next(m for m in BUILT_IN if m.key == "Generic PETG")
    assert preset_suffix(P2S) == " @BBL P2S"
    assert preset_name(petg, P2S) == "Generic PETG @BBL P2S"
    assert preset_name(petg, load_profile("a1")) == "Generic PETG @BBL A1"


def test_owner_presets_join_the_list():
    owner = spool("Bambu PLA Basic @BBL P2S", material="PLA", idx="GFA00", low=190, high=230)
    listed = materials(P2S, [owner])
    assert listed[-1].key == "Bambu PLA Basic @BBL P2S"
    assert (listed[-1].tray_type, listed[-1].tray_info_idx) == ("PLA", "GFA00")
    assert preset_name(listed[-1], P2S) == "Bambu PLA Basic @BBL P2S"
    assert len(materials(P2S, [spool("Generic PETG @BBL P2S")])) == 13


def test_incomplete_or_foreign_owner_presets_are_left_out():
    assert len(materials(P2S, [spool("Odd @BBL P2S", idx=None)])) == 13
    assert len(materials(P2S, [spool("Wood @BBL P2S", material="WOOD")])) == 13


def test_material_of_unknown_key():
    with pytest.raises(KeyError):
        material_of("Generic Unobtainium", P2S, [])
    assert material_of("Generic PETG", P2S, []).tray_info_idx == "GFG99"


def test_material_key_of_spool():
    assert material_key(spool("Generic PETG @BBL P2S"), P2S) == "Generic PETG"
    assert material_key(spool("Bambu PLA Basic @BBL P2S"), P2S) == "Bambu PLA Basic @BBL P2S"
    assert material_key(spool(None), P2S) is None
