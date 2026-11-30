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


@pytest.mark.parametrize("gross", [0, -5, 12000.5])
def test_gross_range(store: Store, gross: float):
    sid = _spool(store)
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, gross, NOW)
    assert e.value.code == "range"


def test_inactive_refused(store: Store):
    sid = _spool(store)
    store.update_spool(sid, active=False)
    with pytest.raises(WeighRefused) as e:
        weigh(store, CAT, Settings(), sid, 800, NOW)
    assert e.value.code == "inactive"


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
