"""The tab's spool card and badges (print tab v2 step 3, design 3)."""

import json
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

import pytest

from bambu_mcp.catalogue import load_builtin
from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.config import Settings
from bambu_mcp.printer.state import PrinterState
from bambu_mcp.spool_card import BADGE_LABELS, badges, card, current_nozzle, line_entry, lines_list
from bambu_mcp.store.db import Store

TODAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


@dataclass
class CardService:
    state: PrinterState
    bases: frozenset[str] | None = None
    woke: int = 0

    def known_bases(self):
        return self.bases

    async def awake_slicer(self):  # opening a card must never get here
        self.woke += 1
        raise AssertionError("the card woke the PC")


@pytest.fixture
def env(tmp_path):
    settings = Settings(data_dir=tmp_path, printer="p2s")
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    service = CardService(replace(PrinterState.empty(), nozzle_diameter=0.4))
    yield store, settings, service
    store.close()


def _spool(store, **kw):
    fields = {"line_id": "sunlu-petg", "spool_kind": "plastic", **kw}
    spool_id = store.add_spool("SUNLU", "PETG", "чёрный", "#000000", "Generic PETG @BBL P2S", 700, 1000,
                               **{k: v for k, v in fields.items() if k != "last_dried_on"})
    if "last_dried_on" in kw:
        store.update_spool(spool_id, last_dried_on=kw["last_dried_on"])
    return next(s for s in store.spools(active_only=False) if s.id == spool_id)


def _calibrate(store, settings, values=None, scope="line", key="", nozzle="0.4", on=date(2026, 11, 20)):
    store.add_calibration("sunlu-petg", scope, key, settings.profile.name, nozzle, "standard",
                          values or {"filament_flow_ratio": 0.97, "pressure_advance": 0.04}, "flow", on, None, NOW)


def _badges(store, settings, spool, nozzle="0.4", today=TODAY):
    return badges(spool, catalogue_for(store), store.calibrations(), settings, nozzle, today)


# -- badges -------------------------------------------------------------------


def test_a_healthy_calibrated_spool_has_no_badges(env):
    store, settings, _ = env
    _calibrate(store, settings)
    spool = _spool(store, last_dried_on=TODAY.isoformat())
    assert _badges(store, settings, spool) == []


def test_low_uses_the_spool_threshold_then_the_default(env):
    store, settings, _ = env
    _calibrate(store, settings)
    spool = _spool(store, last_dried_on=TODAY.isoformat())
    store.update_spool(spool.id, remaining_g=settings.low_stock_g)
    assert _badges(store, settings, store.spools()[0]) == ["low"]
    store.update_spool(spool.id, low_stock_g=100)
    assert _badges(store, settings, store.spools()[0]) == []
    store.update_spool(spool.id, low_stock_g=0, remaining_g=1)  # 0 turns it off
    assert _badges(store, settings, store.spools()[0]) == []


def test_dry_due_follows_the_reminder_rule_for_any_spool(env):
    store, settings, _ = env
    _calibrate(store, settings)
    old = (TODAY - timedelta(days=settings.dry_remind_days_medium + 1)).isoformat()
    fresh = (TODAY - timedelta(days=settings.dry_remind_days_medium)).isoformat()
    assert _badges(store, settings, _spool(store, last_dried_on=old)) == ["dry_due"]  # not in a slot
    assert _badges(store, settings, _spool(store, last_dried_on=fresh)) == []
    assert _badges(store, settings, _spool(store)) == ["dry_due"]  # never dried
    pla = _spool(store, line_id=None, spool_kind=None)
    store.update_spool(pla.id, material="PLA")
    assert _badges(store, settings, next(s for s in store.spools() if s.id == pla.id)) == ["no_line"]


def test_no_calibration_for_the_current_nozzle(env):
    store, settings, _ = env
    _calibrate(store, settings, nozzle="0.6")
    spool = _spool(store, last_dried_on=TODAY.isoformat())
    assert _badges(store, settings, spool) == ["no_calibration"]
    assert _badges(store, settings, spool, nozzle="0.6") == []
    assert _badges(store, settings, spool, nozzle=None) == []  # nozzle unknown: no claim either way


def test_unlinked_and_missing_line_spools_are_no_line(env):
    store, settings, _ = env
    unlinked = _spool(store, line_id=None, spool_kind=None, last_dried_on=TODAY.isoformat())
    assert _badges(store, settings, unlinked) == ["no_line"]
    store.put_local_line("my-petg", {"brand": "Mine", "name": "PETG", "material": "PETG"})
    gone = _spool(store, line_id="my-petg", spool_kind=None, last_dried_on=TODAY.isoformat())
    store.delete_local_line("my-petg")
    assert _badges(store, settings, gone) == ["no_line"]


def test_retired_spools_carry_no_badges(env):
    store, settings, _ = env
    spool = _spool(store, line_id=None, spool_kind=None)
    store.update_spool(spool.id, active=False, remaining_g=0)
    assert _badges(store, settings, store.spools(active_only=False)[0]) == []


def test_badge_labels():
    assert BADGE_LABELS == {"low": "мало", "dry_due": "пора сушить", "no_calibration": "нет калибровки",
                            "no_line": "без линейки"}


# -- the card -----------------------------------------------------------------


def test_card_print_as_rows_with_calibration_catalogue_and_base_sources(env, monkeypatch):
    store, settings, service = env
    verified = {"verified": True}  # the catalogue layer applies only for a verified line
    store.put_local_line("sunlu-petg", verified)
    _calibrate(store, settings, {"filament_flow_ratio": 0.97, "nozzle_temperature": 245})
    spool = _spool(store, colour_slug="jet-black", batch="B1", seller="Rozetka",
                   bought_on="2026-11-01", last_dried_on="2026-11-30")
    out = card(spool, store, settings, service)
    assert service.woke == 0
    p = out["print_as"]
    assert p["manual"] is False and p["preset"].startswith("BMCP SUNLU PETG jet-black")
    assert p["base"] == "SUNLU PETG @BBL P2S" and p["nozzle"] == "0.4"
    rows = {r["key"]: r for r in p["rows"]}
    assert [r["label"] for r in p["rows"][:6]] == ["поток", "K", "сопло", "стол", "ретракт", "макс. расход"]
    assert rows["filament_flow_ratio"]["value"] == 0.97
    assert rows["filament_flow_ratio"]["source"] == "калибровка 20.11, flow"
    assert rows["filament_flow_ratio"]["layer"] == "line"
    assert "value" not in rows["pressure_advance"]
    assert rows["pressure_advance"]["source"] == "базовый пресет SUNLU PETG"
    assert p["rows"][3]["key"] == "textured_plate_temp"  # no default plate: the service's Textured PEI
    assert rows["nozzle_temperature_range_low"]["value"] == 240
    assert rows["nozzle_temperature_range_low"]["source"] == "каталог"
    assert any("Generic" in n for n in p["notes"])  # bases unknown: the base may change
    s = out["spool"]
    assert (s["colour_slug"], s["batch"], s["seller"], s["bought_on"], s["last_dried_on"]) == (
        "jet-black", "B1", "Rozetka", "2026-11-01", "2026-11-30")
    assert s["spool_kind"] == "plastic" and s["tare_g"] == 180.0 and s["tare_source"] == "catalogue"
    assert s["low_stock_g"] is None and s["low_stock_default"] == settings.low_stock_g
    assert "badges" in s
    assert out["line"]["id"] == "sunlu-petg" and out["line"]["reference"] == {}
    assert out["line"]["values"]["nozzle_c"] == [240, 260]


def test_card_plate_row_follows_the_default_plate(env):
    store, settings, service = env
    store.set_default_plate(store.add_plate("гладкая", "Cool Plate"))
    out = card(_spool(store), store, settings, service)
    assert out["print_as"]["rows"][3] == {"key": "cool_plate_temp", "label": "стол",
                                          "source": "базовый пресет SUNLU PETG"}


def test_card_of_an_unlinked_spool_is_manual(env):
    store, settings, service = env
    spool = _spool(store, line_id=None, spool_kind=None)
    out = card(spool, store, settings, service)
    assert out["print_as"] == {"preset": "Generic PETG @BBL P2S", "base": None, "nozzle": "0.4",
                               "manual": True, "rows": [], "notes": []}
    assert out["line"] is None and out["spool"]["badges"][-1] == "no_line"


def test_card_of_a_spool_whose_line_was_removed(env):  # Review Focus 1
    store, settings, service = env
    store.put_local_line("my-petg", {"brand": "Mine", "name": "PETG", "material": "PETG"})
    spool = _spool(store, line_id="my-petg", spool_kind=None)
    store.delete_local_line("my-petg")
    out = card(spool, store, settings, service)
    assert out["line"] is None
    assert out["print_as"]["manual"] is True and out["print_as"]["preset"] == "Generic PETG @BBL P2S"
    assert out["print_as"]["notes"][0] == "линейка my-petg не найдена"
    assert out["spool"]["line_id"] == "my-petg"


def test_card_with_values_that_fail_the_registry_has_a_note(env):
    store, settings, service = env
    _calibrate(store, settings, {"filament_flow_ratio": 5.0})  # stored before a registry change
    out = card(_spool(store), store, settings, service)
    assert out["print_as"]["rows"] == [] and out["print_as"]["preset"] is None
    assert "не прошли проверку" in out["print_as"]["notes"][0]


def test_card_without_a_nozzle_report(env):
    store, settings, service = env
    service.state = replace(service.state, nozzle_diameter=None)
    out = card(_spool(store), store, settings, service)
    assert out["print_as"]["nozzle"] is None and out["print_as"]["rows"] == []
    assert out["print_as"]["notes"] == ["принтер ещё не сообщил сопло"]


def test_card_cleared_line_keeps_the_colour_slug(env):  # Review Focus 2
    store, settings, service = env
    _calibrate(store, settings, scope="colour", key="jet-black")
    spool = _spool(store, colour_slug="jet-black")
    store.update_spool(spool.id, line_id=None, spool_kind=None)
    out = card(next(s for s in store.spools() if s.id == spool.id), store, settings, service)
    assert out["print_as"]["manual"] is True and out["print_as"]["preset"] == "Generic PETG @BBL P2S"
    assert out["spool"]["colour_slug"] == "jet-black"


def test_card_weighings_last_ten_newest_first(env):
    store, settings, service = env
    spool = _spool(store, tare_g=180.0, tare_source="measured")
    for i in range(12):
        store.add_weighing(spool.id, NOW + timedelta(days=i), 1000 - i, 180, 820 - i, 830 - i)
    out = card(spool, store, settings, service)
    w = out["weighings"]
    assert len(w) == 10
    assert w[0] == {"at": (NOW + timedelta(days=11)).isoformat(), "date": "2026-12-13", "gross_g": 989,
                    "remaining_g": 809.0, "drift_g": -10.0}


def test_card_without_weighings_is_an_empty_list(env):  # Review Focus 5
    store, settings, service = env
    assert card(_spool(store), store, settings, service)["weighings"] == []


def test_current_nozzle(env):
    _, settings, service = env
    assert current_nozzle(service, settings) == "0.4"
    service.state = replace(service.state, nozzle_diameter=0.25)
    assert current_nozzle(service, settings) is None  # no machine preset for it
    service.state = replace(service.state, nozzle_diameter=None)
    assert current_nozzle(service, settings) is None


# -- lines ----------------------------------------------------------------------


def test_lines_list_is_compact_and_small_with_the_real_catalogue():
    catalogue = load_builtin()
    out = lines_list(catalogue)
    assert len(out["lines"]) == len(catalogue.lines)
    assert set(out["lines"][0]) == {"id", "brand", "name", "material", "tags", "local"}
    assert len(json.dumps(out, ensure_ascii=False).encode("utf-8")) < 32 * 1024


def test_line_entry_puts_unverified_values_under_reference():
    line = load_builtin().get("sunlu-petg")
    out = line_entry(line)
    assert out["verified"] is False and out["values"] == {}
    assert out["reference"] == {"nozzle_c": [240, 260], "bed_c": [50, 70], "density": 1.27}
    assert out["reference_label"] == "справка, не применяется"
    assert out["drying"] == {"c": 60, "h": 8.0} and out["hygroscopic"] == "medium"
    assert out["tips"] == list(line.tips) and out["sources"] == list(line.sources)
    assert out["spools"] == [{"kind": "plastic", "net_g": 1000.0, "tare_g": 180.0, "tare_source": "community"}]
    for text in out["tips"] + [out["reference_label"]]:
        assert "—" not in text and ";" not in text


def test_card_of_an_uncalibrated_linked_spool_says_so(env):  # minor 5
    store, settings, service = env
    out = card(_spool(store), store, settings, service)
    assert "калибровки для сопла 0.4 нет" in out["print_as"]["notes"]
    assert "no_calibration" in out["spool"]["badges"]


def test_badge_reader_reads_nothing_until_asked(env, monkeypatch):
    store, settings, service = env
    import bambu_mcp.spool_card as sc

    reads = []
    monkeypatch.setattr(sc, "catalogue_for", lambda s: reads.append(s) or catalogue_for(s))
    reader = sc.BadgeReader(store, settings, service)
    assert reads == []
    reader(_spool(store))
    reader(_spool(store))
    assert len(reads) == 1


def test_badge_reader_never_raises(env, monkeypatch):
    store, settings, service = env
    import bambu_mcp.spool_card as sc

    spool = _spool(store)

    def broken(_):
        raise TypeError("odd local data")

    monkeypatch.setattr(sc, "catalogue_for", broken)
    assert sc.BadgeReader(store, settings, service)(spool) == []
    monkeypatch.undo()

    def boom(*a, **k):
        raise RuntimeError("resolve broke")

    monkeypatch.setattr(sc, "resolve", boom)
    assert sc.BadgeReader(store, settings, service)(spool) == []


def test_card_degrades_when_the_knowledge_base_breaks(env, monkeypatch):
    store, settings, service = env
    import bambu_mcp.spool_card as sc

    spool = _spool(store)

    def boom(*a, **k):
        raise RuntimeError("resolve broke")

    monkeypatch.setattr(sc, "resolve", boom)
    out = card(spool, store, settings, service)
    assert out["print_as"]["notes"] == [sc.KB_BROKEN] and out["print_as"]["manual"] is True
    assert out["line"] is None and out["spool"]["badges"] == []
    monkeypatch.setattr(sc, "catalogue_for", lambda _: (_ for _ in ()).throw(TypeError("bad")))
    out = card(spool, store, settings, service)
    assert out["print_as"]["notes"] == [sc.KB_BROKEN] and out["spool"]["tare_g"] is None


def test_row_labels_are_russian_and_distinct_for_every_preset_key():
    # final review: an extra row never shows a raw English key, and one label table (messages.value_word)
    import re

    from bambu_profiles.filament_keys import KEYS

    from bambu_mcp.spool_card import OTHER_KEY, row_label
    labels = {key: row_label(key) for key in KEYS}
    for key, label in labels.items():
        assert not re.search(r"[A-Za-z]", label.replace("K", "", 1) if key == "pressure_advance" else label), (key, label)
    assert len(set(labels.values())) == len(labels), labels
    assert labels["textured_plate_temp_initial_layer"] == "стол, текстурный, первый слой"
    assert labels["nozzle_temperature_range_low"] == "диапазон сопла, от"
    assert row_label("filament_some_future_key") == OTHER_KEY
    assert not re.search(r"[A-Za-z]", OTHER_KEY)
