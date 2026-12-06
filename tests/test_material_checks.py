from __future__ import annotations

from datetime import date

import pytest

from bambu_mcp.catalogue import Line
from bambu_mcp.config import Settings
from bambu_mcp.effects import EFFECTS
from bambu_mcp.material_checks import (
    abrasive_problem,
    dry_due_days,
    drying_note,
    printer_k_note,
    strength_note,
    stronger_spool,
)
from bambu_mcp.store.models import Spool

TODAY = date(2026, 12, 6)
SETTINGS = Settings()


def mk(id=1, material="PLA", color="Красный", remaining=1000.0, active=True, **kw) -> Spool:
    return Spool(id=id, brand="x", material=material, color_name=color, color_hex="#FFFFFF", filament_preset="p",
                 price_uah=1, net_g=1000, remaining_g=remaining, active=active, **kw)


def petg_line(**kw) -> Line:
    return Line(id="l", brand="x", name="n", material="PETG", **kw)


def test_abrasive_texts():
    assert abrasive_problem(EFFECTS["cf"], "0.2", hardened=True, spool_id=1).startswith("⛔")
    assert "не закалённое" in abrasive_problem(EFFECTS["glow"], "0.4", hardened=False, spool_id=1)
    assert "сопло 0.6 мм не закалённое" in abrasive_problem(EFFECTS["wood"], "0.6", hardened=False, spool_id=1)
    assert abrasive_problem(EFFECTS["cf"], "0.4", hardened=True, spool_id=1) is None
    assert abrasive_problem(EFFECTS["silk"], "0.2", hardened=False, spool_id=1) is None


def test_abrasive_exact_texts():
    assert abrasive_problem(EFFECTS["cf"], "0.2", True, spool_id=7) == (
        "⛔ Катушка №7 (с углеволокном) абразивная: сопло 0.2 мм забьётся и сотрётся. "
        "Нужно закалённое сопло 0.4 или больше.")
    assert abrasive_problem(EFFECTS["glow"], "0.4", False, spool_id=7) == (
        "⛔ Катушка №7 (светящийся) абразивная, а сопло 0.4 мм не закалённое: сотрёт его.")


def test_strength_note_text_and_stronger():
    s = mk(3, "PLA")
    assert strength_note(s, EFFECTS["silk"], "line", goal="strength", loads=False, stronger=None,
                         warn_factor=0.85) == "⚠️ Катушка №3: шёлк, прочность между слоями около 70 % от обычного PLA (оценка)."
    other = mk(9, "PLA", color="Чёрный")
    assert strength_note(s, EFFECTS["silk"], "line", goal="balanced", loads=True, stronger=other,
                         warn_factor=0.85).endswith(" Прочнее: катушка №9 Чёрный.")


def test_strength_note_silent_for_plain_or_other_goals():
    spool = mk()
    assert strength_note(spool, EFFECTS["silk"], "line", goal="balanced", loads=False, stronger=None, warn_factor=0.85) is None
    assert strength_note(spool, EFFECTS["plain"], "default", goal="strength", loads=True, stronger=None, warn_factor=0.85) is None


def test_stronger_spool_same_material_enough_left():
    silk_pla = mk(1, "PLA")
    plain_40 = mk(2, "PLA", remaining=40)
    plain_500 = mk(3, "PLA", remaining=500)
    plain_petg = mk(4, "PETG")
    cands = [(silk_pla, EFFECTS["silk"]), (plain_40, EFFECTS["plain"]), (plain_500, EFFECTS["plain"]),
             (plain_petg, EFFECTS["plain"])]
    assert stronger_spool(silk_pla, cands, grams=60, warn_factor=0.85).id == plain_500.id
    assert stronger_spool(silk_pla, cands, grams=600, warn_factor=0.85) is None


def test_stronger_spool_skips_empty_spool_with_zero_grams():
    silk = mk(1, "PLA")
    empty = mk(2, "PLA", remaining=0)
    assert stronger_spool(silk, [(silk, EFFECTS["silk"]), (empty, EFFECTS["plain"])], grams=0, warn_factor=0.85) is None


def test_gf_spool_refused_on_02_nozzle():
    text = abrasive_problem(EFFECTS["gf"], "0.2", True, spool_id=5)
    assert text is not None and "со стекловолокном" in text and "0.2" in text


def test_notes_print_material_upper_cased():
    petg = mk(3, " petg ")
    assert "от обычного PETG (оценка)" in strength_note(petg, EFFECTS["silk"], "line", goal="strength", loads=False,
                                                       stronger=None, warn_factor=0.85)
    assert "Катушка №3 PETG ни разу" in drying_note(petg, None, SETTINGS, TODAY, None)


def test_stronger_spool_rules():
    chosen = mk(1, "PLA")
    inactive = mk(2, "pla", active=False)
    weak = mk(3, "pla")  # factor under warn_factor
    ok_less = mk(4, "pla", remaining=100)
    ok_more = mk(5, "PLA", remaining=800)
    cands = [(chosen, EFFECTS["wood"]), (inactive, EFFECTS["plain"]), (weak, EFFECTS["matte"]),
             (ok_less, EFFECTS["plain"]), (ok_more, EFFECTS["plain"])]
    assert stronger_spool(chosen, cands, 50, 0.85).id == 5  # same factor: the most left
    cands.append((mk(6, "PLA", remaining=10), EFFECTS["natural"]))
    assert stronger_spool(chosen, cands, 5, 0.85).id == 5
    assert stronger_spool(chosen, [(chosen, EFFECTS["marble"]), (mk(7, "PLA"), EFFECTS["marble"])], 5, 0.85) is None


def test_stronger_spool_chosen_absent_from_candidates():
    chosen = mk(1, "PLA")
    cands = [(mk(2, "PLA"), EFFECTS["marble"]), (mk(3, "PLA", remaining=900), EFFECTS["plain"])]
    # the chosen factor is unknown: any candidate at or above warn_factor counts, the highest wins
    assert stronger_spool(chosen, cands, 50, 0.85).id == 3
    assert stronger_spool(chosen, [(mk(2, "PLA"), EFFECTS["silk"])], 50, 0.85) is None


def test_drying_never_dried_with_line_settings():
    line = petg_line(dry_c=65, dry_h=6)
    assert drying_note(mk(2, "PETG"), line, SETTINGS, TODAY, None) == (
        "⚠️ Катушка №2 PETG ни разу не сушилась, а она впитывает влагу. Сушка 65 °C 6 ч.")
    assert drying_note(mk(2, "PETG"), petg_line(), SETTINGS, TODAY, None) == (
        "⚠️ Катушка №2 PETG ни разу не сушилась, а она впитывает влагу.")
    assert drying_note(mk(2, "PETG"), None, SETTINGS, TODAY, None).endswith("влагу.")
    assert "Сушка 65 °C 4.5 ч." in drying_note(mk(2, "PETG"), petg_line(dry_c=65, dry_h=4.5), SETTINGS, TODAY, None)


def test_drying_overdue_and_humidity():
    s = mk(2, "PETG", last_dried_on="2026-11-01")  # 35 days, medium limit 21
    assert drying_note(s, None, SETTINGS, TODAY, 30) == "⚠️ Катушка №2 PETG сушилась 35 дн. назад, норма 21 дн."
    assert drying_note(s, None, SETTINGS, TODAY, 45.4).endswith(" В AMS влажность 45 %.")
    never = drying_note(mk(2, "PETG"), None, SETTINGS, TODAY, 50)
    assert never.endswith("влагу. В AMS влажность 50 %.")


def test_drying_humidity_alone_and_silent_cases():
    fresh = mk(2, "PETG", last_dried_on="2026-12-01")
    assert drying_note(fresh, None, SETTINGS, TODAY, 41) == "⚠️ В AMS влажность 41 %, катушка №2 PETG впитывает влагу."
    assert drying_note(fresh, None, SETTINGS, TODAY, 40) is None  # not above the limit
    assert drying_note(fresh, None, SETTINGS, TODAY, None) is None
    assert drying_note(mk(1, "PLA"), None, SETTINGS, TODAY, 90) is None  # low level


def test_drying_bad_date_is_unknown():
    assert "ни разу" in drying_note(mk(last_dried_on="2027-13-01", material="PETG"), petg_line(), SETTINGS, TODAY, None)
    assert drying_note(mk(last_dried_on="2099-01-01", material="PETG"), petg_line(), SETTINGS, TODAY, None) is not None
    assert dry_due_days(mk(material="PETG", last_dried_on="garbage"), None, SETTINGS, TODAY) == (True, None)
    assert dry_due_days(mk(material="PETG", last_dried_on="2099-01-01"), None, SETTINGS, TODAY) == (True, None)


def test_printer_k_note():
    assert printer_k_note(None, None) is None
    assert printer_k_note(-1, 0.02) is None
    assert printer_k_note(0, None) == "Принтер держит для слота свою калибровку K #0."
    assert printer_k_note(3, 0.04) == ("Принтер держит для слота свою калибровку K #3, "
                                       "пресет тоже задаёт K 0.04: скорее всего в печати будет K из пресета.")


@pytest.mark.parametrize("fn", ["dry_due_days"])
def test_service_reexport(fn):
    from bambu_mcp import service
    assert getattr(service, fn) is dry_due_days
