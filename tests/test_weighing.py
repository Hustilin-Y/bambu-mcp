from datetime import datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.catalogue import load_builtin
from bambu_mcp.config import Settings
from bambu_mcp.store.db import Store
from bambu_mcp.weighing import RU, WeighRefused, weigh

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
CAT = load_builtin()


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def _spool(store: Store, *, tare: float | None = 189, source: str | None = "measured", remaining: float = 1000) -> int:
    sid = store.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    store.update_spool(sid, remaining_g=remaining)
    if tare is not None:
        store.update_spool(sid, tare_g=tare, tare_source=source)
    return sid


def _remaining(store: Store, sid: int) -> float:
    return next(s for s in store.spools(active_only=False) if s.id == sid).remaining_g


def test_weigh_sets_remaining(store: Store):
    sid = _spool(store)
    r = weigh(store, CAT, Settings(), sid, 829, NOW)
    assert r.weighing.remaining_g == 640
    assert r.tare_source == "measured"
    assert _remaining(store, sid) == 640


def test_below_tare_refused_and_stores_nothing(store: Store):
    sid = _spool(store, remaining=500)
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, 150, NOW)
    assert e.value.code == "below_tare"
    assert e.value.ru == "Вес 150 г меньше тары катушки 189 г. Проверь вес и тару."
    assert store.weighings(sid) == []
    assert _remaining(store, sid) == 500
    r = weigh(store, CAT, Settings(), sid, 189, NOW)
    assert r.weighing.remaining_g == 0


def test_no_tare_refused(store: Store):
    sid = _spool(store, tare=None)
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, 800, NOW)
    assert e.value.code == "no_tare"
    assert "set_spool_tare" in e.value.reason and "line_id" in e.value.reason
    assert e.value.ru == f"У катушки №{sid} нет тары. Укажи линейку каталога или задай тару вручную."


@pytest.mark.parametrize("gross", [0, -5, 12000.5])
def test_gross_range(store: Store, gross: float):
    sid = _spool(store)
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, gross, NOW)
    assert e.value.code == "range"
    assert e.value.ru.startswith(f"Вес {gross:g} г вне диапазона")


def test_inactive_refused(store: Store):
    sid = _spool(store)
    store.update_spool(sid, active=False)
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, 800, NOW)
    assert e.value.code == "inactive"
    assert e.value.ru == f"Катушка №{sid} списана, её нельзя взвешивать."


def test_unknown_spool(store: Store):
    with pytest.raises(KeyError):
        weigh(store, CAT, Settings(), 999, 800, NOW)


@pytest.mark.parametrize(
    "book,measured,warn", [(100, 110, False), (100, 80, True), (800, 770, False), (800, 755, True)]
)
def test_drift_threshold(store: Store, book: float, measured: float, warn: bool):
    sid = _spool(store, remaining=book)
    r = weigh(store, CAT, Settings(), sid, 189 + measured, NOW)
    assert r.warn is warn
    assert r.weighing.drift_g == measured - book
    assert (r.note_ru != "") is warn


def test_note_ru(store: Store):
    sid = _spool(store, tare=189, source="catalogue", remaining=800)
    r = weigh(store, CAT, Settings(), sid, 189 + 755, NOW)
    assert "45" in r.note_ru
    assert "поток или плотность в пресете, неучтённая печать, неверная тара" in r.note_ru
    assert "тара из каталога, взвесь пустую катушку" in r.note_ru
    for text in (r.note_ru, *RU.values()):
        assert "—" not in text and ";" not in text


def test_note_ru_measured_has_no_catalogue_hint(store: Store):
    sid = _spool(store, remaining=800)
    r = weigh(store, CAT, Settings(), sid, 189 + 755, NOW)
    assert "тара из каталога" not in r.note_ru


def test_below_a_catalogue_tare_suggests_weighing_the_empty_spool(store: Store):
    sid = _spool(store, source="catalogue")
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, 150.5, NOW)
    assert e.value.ru == (
        "Вес 150.5 г меньше тары катушки 189 г. Проверь вес и тару. Тара из каталога, взвесь пустую катушку."
    )


def test_remaining_above_net_warns_of_a_wrong_tare_or_kind(store: Store):
    sid = _spool(store, remaining=1000)
    store.update_spool(sid, net_g=800)  # the book agrees with the scale, the net does not
    r = weigh(store, CAT, Settings(), sid, 189 + 1000, NOW)
    assert r.warn is True and r.weighing.drift_g == 0
    assert r.note_ru == (
        "Остаток 1000 г больше веса нетто катушки 800 г. Вероятно, неверная тара или тип катушки."
    )


def test_remaining_above_net_joins_the_drift_note(store: Store):
    sid = _spool(store, remaining=1000)
    r = weigh(store, CAT, Settings(), sid, 189 + 1100, NOW)
    assert r.warn is True
    assert "на 100 г больше, чем в учёте" in r.note_ru and "больше веса нетто катушки 1000 г" in r.note_ru
    assert "—" not in r.note_ru and ";" not in r.note_ru


def test_remaining_slightly_above_net_is_fine(store: Store):
    sid = _spool(store, remaining=1000)
    r = weigh(store, CAT, Settings(), sid, 189 + 1010, NOW)
    assert r.warn is False and r.note_ru == ""
