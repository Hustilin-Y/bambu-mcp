import json
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from bambu_mcp.config import Settings
from bambu_mcp.events import Event, EventKind
from bambu_mcp.journal import Journal, rebook_grams
from bambu_mcp.notify import Press
from bambu_mcp.printer.state import PrinterState
from bambu_mcp.store.db import Store

T0 = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
IDENTITY = ("part", "42", "")


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def ev(kind: EventKind, at: datetime, **kw) -> Event:
    st = replace(PrinterState.empty(), subtask_name="part", task_id="42", gcode_state="FINISH")
    return Event(kind, IDENTITY, at, st, **kw)


def test_close_deducts_grams_set_earlier_without_spool(store):
    spool = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 600.0, 1000.0)
    store.map_slot(0, 1, spool)
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    rebook_grams(store, print_id, None, 30.0)  # grams via MCP before the spool was known

    journal.on_event(ev(EventKind.FINISHED, T0 + timedelta(hours=1)), slot=(0, 1))

    row = store.print_by_id(print_id)
    assert row.spool_id == spool
    assert row.deducted_spool_id == spool and row.deducted_g == pytest.approx(30.0)
    assert store.spools()[0].remaining_g == pytest.approx(970.0)
    assert row.cost_filament_uah == pytest.approx(30 * 0.6)


def test_close_without_open_row_opens_one_at_first_seen(store, caplog):
    journal = Journal(store, Settings())
    first_seen = T0 - timedelta(minutes=90)
    with caplog.at_level(logging.WARNING):
        print_id = journal.on_event(ev(EventKind.FINISHED, T0), first_seen=first_seen)
    assert print_id is not None
    row = store.print_by_id(print_id)
    assert row.started_at == first_seen
    assert row.outcome == "finished"
    assert row.actual_min == pytest.approx(90)


def test_cost_failure_still_closes_the_row(store, caplog):
    journal = Journal(store, Settings(power_w={"PETG": 150.0}))  # no PLA entry
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    with caplog.at_level(logging.ERROR):
        assert journal.on_event(ev(EventKind.FINISHED, T0 + timedelta(minutes=30))) == print_id
    row = store.print_by_id(print_id)
    assert row.ended_at is not None and row.actual_min == pytest.approx(30)
    assert row.kwh is None and row.cost_power_uah is None
    assert "cost" in caplog.text


# -- matching prints to sliced jobs (phase 2) ----------------------------------


def sliced_job(
    store,
    name="Lamp Arm",
    kind="part",
    plates=((1, {"Bambu PLA Basic": 12.5}),),
    spool_id=None,
    status="sliced",
) -> int:
    job_id = store.add_job(name, kind, "{}", "a" * 64, T0)
    result = {
        "plates": [{"index": i, "minutes": 30.0, "grams": g} for i, g in plates],
        "slot": {"ams": 0, "slot": 0, "spool_id": spool_id, "tray_type": "PLA", "color": "white"},
    }
    store.update_job(job_id, status=status, result_json=json.dumps(result))
    return job_id


KIT_PLATES = ((1, {"PLA": 10.0}), (2, {"PLA": 4.0, "PLA2": 1.5}))
LATER = T0 + timedelta(hours=1)


def job_ev(
    kind: EventKind,
    name: str,
    at: datetime = T0,
    plate: int | None = 1,
    percent: int | None = None,
    **kw,
) -> Event:
    st = replace(
        PrinterState.empty(),
        subtask_name=name,
        task_id="77",
        gcode_state="RUNNING",
        plate=plate,
        percent=percent,
    )
    return Event(kind, (name, "77", ""), at, st, **kw)


def add_spool(store) -> int:
    return store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)


def remaining(store, spool_id: int) -> float:
    return next(s.remaining_g for s in store.spools(active_only=False) if s.id == spool_id)


@pytest.mark.parametrize("suffix", ["", ".gcode.3mf", ".3mf", ".GCODE.3MF"])
def test_match_by_subtask_name(store, suffix):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool)
    journal = Journal(store, Settings())

    print_id = journal.on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1{suffix}", plate=3))

    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.plate) == ("job", job_id, 1)  # a part is plate 1
    assert row.spool_id == spool and row.grams == pytest.approx(12.5)
    assert row.deducted_spool_id == spool and row.deducted_g == pytest.approx(12.5)
    assert row.cost_filament_uah == pytest.approx(12.5 * 0.6)
    assert remaining(store, spool) == pytest.approx(987.5)

    # The close keeps the job's spool even when the feeding slot maps to another one.
    other = add_spool(store)
    store.map_slot(0, 1, other)
    finished = job_ev(EventKind.FINISHED, f"lamp-arm-{job_id}-p1{suffix}", LATER)
    journal.on_event(finished, slot=(0, 1))
    row = store.print_by_id(print_id)
    assert row.spool_id == spool and row.outcome == "finished"
    assert remaining(store, spool) == pytest.approx(987.5)
    assert remaining(store, other) == pytest.approx(1000.0)


def test_kit_plate_comes_from_the_report(store):
    spool = add_spool(store)
    job_id = sliced_job(store, name="Desk Kit", kind="kit", plates=KIT_PLATES, spool_id=spool)
    journal = Journal(store, Settings())

    print_id = journal.on_event(job_ev(EventKind.STARTED, f"desk-kit-{job_id}-kit", plate=2))

    row = store.print_by_id(print_id)
    assert (row.job_id, row.plate, row.spool_id) == (job_id, 2, spool)
    assert row.grams == pytest.approx(5.5)
    assert remaining(store, spool) == pytest.approx(994.5)


def test_kit_without_plate_in_the_report_uses_plate_1_grams(store):
    """Ruling R2: the job matches, the plate stays unknown, plate 1's grams are booked."""
    spool = add_spool(store)
    job_id = sliced_job(store, name="Desk Kit", kind="kit", plates=KIT_PLATES, spool_id=spool)
    started = job_ev(EventKind.STARTED, f"desk-kit-{job_id}-kit", plate=None)
    print_id = Journal(store, Settings()).on_event(started)
    row = store.print_by_id(print_id)
    assert (row.job_id, row.plate, row.grams) == (job_id, None, pytest.approx(10.0))


def test_kit_plate_outside_the_job_is_not_matched(store):
    spool = add_spool(store)
    job_id = sliced_job(store, name="Desk Kit", kind="kit", plates=KIT_PLATES, spool_id=spool)
    started = job_ev(EventKind.STARTED, f"desk-kit-{job_id}-kit", plate=3)
    print_id = Journal(store, Settings()).on_event(started)
    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.spool_id, row.grams) == ("external", None, None, None)
    assert remaining(store, spool) == pytest.approx(1000.0)


@pytest.mark.parametrize(
    "name",
    [
        "lamp-arm",  # the owner renamed the file in Studio
        "lamp-arm-v2",
        "lamp-arm-{id}-p1-copy",
        "lamp-arm-{id}-p2",  # a part is only ever p1
        "lamp-arm-{id}-kit",  # the job is a part
        "other-part-{id}-p1",  # the slug is not the job's
        "Lamp-Arm-{id}-p1",
        "lamp-arm-0{id}-p1",
        "lamp-arm-{id}-p1.stl",
        "-{id}-p1",
    ],
)
def test_renamed_file_falls_back_to_question(store, name):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool)
    journal = Journal(store, Settings())
    subtask = name.format(id=job_id)

    print_id = journal.on_event(job_ev(EventKind.STARTED, subtask))

    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.plate) == ("external", None, None)
    assert (row.spool_id, row.grams) == (None, None)
    assert remaining(store, spool) == pytest.approx(1000.0)
    # Phase 1 at the close: the slot's spool, else the question (spool_id stays None).
    journal.on_event(job_ev(EventKind.FINISHED, subtask, LATER))
    assert store.print_by_id(print_id).spool_id is None


@pytest.mark.parametrize("status", ["new", "slicing", "slice_failed"])
def test_job_not_sliced_is_not_matched(store, status):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool, status=status)
    print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert (row.job_id, row.spool_id) == (None, None)
    assert remaining(store, spool) == pytest.approx(1000.0)


@pytest.mark.parametrize("job_id", ["999", "9" * 18, "9" * 40])
def test_unknown_job_id_ignored(store, job_id):
    spool = add_spool(store)
    sliced_job(store, spool_id=spool)
    print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.spool_id) == ("external", None, None)
    assert remaining(store, spool) == pytest.approx(1000.0)


@pytest.mark.parametrize(
    "result",
    [
        None,
        "not json",
        "[]",
        json.dumps({"plates": [{"index": 2, "grams": {"PLA": 1.0}}], "slot": {"spool_id": None}}),
        json.dumps({"plates": [{"index": 1, "grams": {"PLA": "x"}}], "slot": {"spool_id": None}}),
        json.dumps({"plates": [{"index": 1, "grams": {"PLA": float("nan")}}]}),
        json.dumps({"plates": [{"index": True, "grams": {"PLA": 1.0}}]}),
        json.dumps({"plates": "nope"}),
    ],
)
def test_result_without_the_plate_keeps_phase_1(store, result):
    job_id = sliced_job(store)
    store.update_job(job_id, result_json=result)
    print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.grams) == ("external", None, None)


def test_resliced_job_uses_its_current_result(store):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool)
    sliced_job_result = json.loads(store.job(job_id).result_json)
    sliced_job_result["plates"][0]["grams"] = {"PLA": 20.0}
    store.update_job(job_id, result_json=json.dumps(sliced_job_result))
    print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    assert store.print_by_id(print_id).grams == pytest.approx(20.0)


@pytest.mark.parametrize("spool_id", [None, 999])
def test_job_without_its_spool_records_grams_and_keeps_the_question(store, spool_id):
    job_id = sliced_job(store, spool_id=spool_id)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert (row.job_id, row.plate, row.spool_id, row.grams) == (job_id, 1, None, pytest.approx(12.5))
    assert row.deducted_g is None

    # Phase 1 at the close: the slot's spool takes the predicted grams.
    spool = add_spool(store)
    store.map_slot(0, 1, spool)
    journal.on_event(job_ev(EventKind.FINISHED, f"lamp-arm-{job_id}-p1", LATER), slot=(0, 1))
    assert store.print_by_id(print_id).spool_id == spool
    assert remaining(store, spool) == pytest.approx(987.5)


def test_match_deducts_once_across_restart(tmp_path):
    path = tmp_path / "bambu.db"
    first = Store(path)
    first.migrate()
    spool = add_spool(first)
    job_id = sliced_job(first, spool_id=spool)
    name = f"lamp-arm-{job_id}-p1"
    print_id = Journal(first, Settings()).on_event(job_ev(EventKind.STARTED, name))
    first.close()

    second = Store(path)  # the service restarts mid-print and sees the start again
    second.migrate()
    journal = Journal(second, Settings())
    assert journal.on_event(job_ev(EventKind.STARTED, name, T0 + timedelta(minutes=5))) == print_id
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    rows = second.history(None, 10)
    assert [r.id for r in rows] == [print_id]
    assert rows[0].job_id == job_id and rows[0].deducted_g == pytest.approx(12.5)
    assert remaining(second, spool) == pytest.approx(987.5)
    second.close()


def test_close_without_start_matches_the_job(store):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool)
    print_id = Journal(store, Settings()).on_event(
        job_ev(EventKind.FINISHED, f"lamp-arm-{job_id}-p1", T0), first_seen=T0 - timedelta(minutes=30)
    )
    row = store.print_by_id(print_id)
    assert (row.job_id, row.spool_id, row.outcome) == (job_id, spool, "finished")
    assert remaining(store, spool) == pytest.approx(987.5)


def test_booking_failure_keeps_the_row_as_external(store, monkeypatch, caplog):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool)

    def broken(*args, **kwargs):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(store, "rebook_print_grams", broken)
    with caplog.at_level(logging.ERROR):
        print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.plate, row.spool_id) == ("external", None, None, None)
    assert remaining(store, spool) == pytest.approx(1000.0)
    assert "sliced job" in caplog.text


@pytest.mark.parametrize("kind", [EventKind.FAILED, EventKind.CANCELLED])
@pytest.mark.parametrize(("percent", "grams"), [(40, 5.0), (33, 4.1), (0, 0.0), (100, 12.5)])
def test_unfinished_match_keeps_the_printed_share(tmp_path, kind, percent, grams):
    path = tmp_path / "bambu.db"
    store = Store(path)
    store.migrate()
    spool = add_spool(store)
    other = add_spool(store)
    store.map_slot(0, 1, other)
    job_id = sliced_job(store, spool_id=spool)
    name = f"lamp-arm-{job_id}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))
    assert remaining(store, spool) == pytest.approx(987.5)

    journal.on_event(job_ev(kind, name, LATER, percent=percent), slot=(0, 1))

    row = store.print_by_id(print_id)
    assert (row.outcome, row.job_id, row.spool_id) == (str(kind), job_id, spool)  # no question
    assert row.grams == pytest.approx(grams)
    assert row.cost_filament_uah == pytest.approx(grams * 0.6)
    assert remaining(store, spool) == pytest.approx(1000.0 - grams)
    assert remaining(store, other) == pytest.approx(1000.0)
    store.close()

    again = Store(path)  # a restart replays the end: nothing moves twice
    again.migrate()
    Journal(again, Settings()).on_event(job_ev(kind, name, LATER, percent=percent), slot=(0, 1))
    assert again.print_by_id(print_id).grams == pytest.approx(grams)
    assert remaining(again, spool) == pytest.approx(1000.0 - grams)
    again.close()


@pytest.mark.parametrize("kind", [EventKind.FAILED, EventKind.CANCELLED])
@pytest.mark.parametrize("lost", [False, True])
def test_unfinished_match_without_percent_is_refunded_and_asked(tmp_path, kind, lost):
    path = tmp_path / "bambu.db"
    store = Store(path)
    store.migrate()
    spool = add_spool(store)
    other = add_spool(store)
    store.map_slot(0, 1, other)
    job_id = sliced_job(store, spool_id=spool)
    name = f"lamp-arm-{job_id}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))

    end = job_ev(kind, name, LATER, percent=None, end_unknown=lost, lost=lost)
    journal.on_event(end, slot=None if lost else (0, 1))

    row = store.print_by_id(print_id)
    # spool_id None: the service asks the phase 1 spool question, even with the slot's spool known.
    assert (row.outcome, row.job_id, row.spool_id) == (str(kind), job_id, None)
    assert row.grams == pytest.approx(12.5) and row.deducted_g is None
    assert row.cost_filament_uah is None
    assert remaining(store, spool) == pytest.approx(1000.0)
    assert remaining(store, other) == pytest.approx(1000.0)
    store.close()

    again = Store(path)
    again.migrate()
    Journal(again, Settings()).on_event(end, slot=None if lost else (0, 1))
    assert again.print_by_id(print_id).spool_id is None
    assert remaining(again, spool) == pytest.approx(1000.0)
    assert remaining(again, other) == pytest.approx(1000.0)
    again.close()


def test_kit_plate_learnt_at_the_close_rebooks_its_grams(store):
    spool = add_spool(store)
    job_id = sliced_job(store, name="Desk Kit", kind="kit", plates=KIT_PLATES, spool_id=spool)
    name = f"desk-kit-{job_id}-kit"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name, plate=None))
    assert remaining(store, spool) == pytest.approx(990.0)  # R2: plate 1 grams meanwhile

    journal.on_event(job_ev(EventKind.FINISHED, name, LATER, plate=2))

    row = store.print_by_id(print_id)
    assert (row.plate, row.spool_id) == (2, spool)
    assert row.grams == pytest.approx(5.5)
    assert remaining(store, spool) == pytest.approx(994.5)


def test_kit_plate_learnt_at_a_failed_close_takes_its_share(store):
    spool = add_spool(store)
    job_id = sliced_job(store, name="Desk Kit", kind="kit", plates=KIT_PLATES, spool_id=spool)
    name = f"desk-kit-{job_id}-kit"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name, plate=None))
    journal.on_event(job_ev(EventKind.FAILED, name, LATER, plate=2, percent=50))
    row = store.print_by_id(print_id)
    assert (row.plate, row.grams) == (2, pytest.approx(2.8))  # 5.5 * 50 % = 2.75
    assert remaining(store, spool) == pytest.approx(997.2)


def test_kit_plate_at_the_close_outside_the_result_keeps_the_row(store):
    spool = add_spool(store)
    job_id = sliced_job(store, name="Desk Kit", kind="kit", plates=KIT_PLATES, spool_id=spool)
    name = f"desk-kit-{job_id}-kit"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name, plate=None))
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER, plate=7))
    row = store.print_by_id(print_id)
    assert (row.plate, row.grams) == (None, pytest.approx(10.0))
    assert remaining(store, spool) == pytest.approx(990.0)


def test_inactive_spool_is_treated_as_gone(store):
    spool = add_spool(store)
    store.update_spool(spool, active=False)  # retired after the slice
    job_id = sliced_job(store, spool_id=spool)
    name = f"lamp-arm-{job_id}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))

    row = store.print_by_id(print_id)
    assert (row.source, row.job_id, row.plate, row.spool_id) == ("job", job_id, 1, None)
    assert row.deducted_g is None
    assert remaining(store, spool) == pytest.approx(1000.0)

    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))  # no slot: the question is asked
    assert store.print_by_id(print_id).spool_id is None
    assert remaining(store, spool) == pytest.approx(1000.0)


def test_end_unknown_closes_without_duration_or_cost(store):
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    journal.on_event(ev(EventKind.FINISHED, T0 + timedelta(days=2), end_unknown=True))
    row = store.print_by_id(print_id)
    assert row.outcome == "finished" and row.ended_at is not None
    assert row.actual_min is None and row.kwh is None and row.cost_power_uah is None


# -- full cost: amortization and currency (evaluation Task 2) -------------------


def test_journal_row_stores_amort_and_currency(store):
    # 22:30 UTC is 00:30 in Kyiv the next day: the local date picks the entries.
    start = datetime(2026, 11, 22, 22, 30, tzinfo=UTC)
    store.add_amortization(datetime(2026, 11, 23).date(), 30000.0, 5000.0, 2.0)  # 8.00 an hour
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, start))
    journal.on_event(ev(EventKind.FINISHED, start + timedelta(hours=1)))

    row = store.print_by_id(print_id)
    assert row.currency == "UAH"
    assert row.kwh == pytest.approx(0.25)  # 60 min at 200 W + 0.05 heat-up
    assert row.cost_power_uah == pytest.approx(0.25 * 4.32)
    assert row.cost_amort == pytest.approx(8.0)  # the actual minutes
    cost = journal.cost_line(row)
    assert cost.amort.amount == pytest.approx(8.0) and cost.amort_rate == pytest.approx(8.0)
    assert cost.minutes == pytest.approx(60) and cost.power_rate == pytest.approx(4.32)
    assert cost.total.amount == pytest.approx(0.25 * 4.32 + 8.0)


def test_journal_amortization_before_its_date_is_not_applied(store):
    start = datetime(2026, 11, 22, 21, 30, tzinfo=UTC)  # 23:30 Kyiv, still the 22nd
    store.add_amortization(datetime(2026, 11, 23).date(), 30000.0, 5000.0, 2.0)
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, start))
    journal.on_event(ev(EventKind.FINISHED, start + timedelta(hours=1)))
    row = store.print_by_id(print_id)
    assert row.cost_amort is None and row.cost_power_uah is not None
    assert journal.cost_line(row).amort is None


def test_journal_row_in_another_currency(store):
    store.set_currency("EUR", "€")
    store.add_tariff(datetime(2026, 1, 1).date(), 0.25, None)
    store.add_amortization(datetime(2026, 1, 1).date(), 600.0, 3000.0, 0.0)
    spool = store.add_spool("A", "PLA", "White", "#FFFFFF", None, 25.0, 1000.0)
    store.map_slot(0, 1, spool)
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    rebook_grams(store, print_id, None, 20.0)
    journal.on_event(ev(EventKind.FINISHED, T0 + timedelta(hours=1)), slot=(0, 1))
    row = store.print_by_id(print_id)
    assert row.currency == "EUR"
    assert row.cost_power_uah == pytest.approx(0.25 * 0.25)
    assert row.cost_amort == pytest.approx(0.2)
    assert row.cost_filament_uah == pytest.approx(0.5)


def test_journal_refuses_a_cost_in_mixed_currencies(store, caplog):
    store.set_currency("EUR", "€")  # the tariff and the spool stay in UAH
    spool = store.add_spool("A", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)
    store._conn().execute("UPDATE spools SET currency = 'UAH' WHERE id = ?", (spool,))
    store.map_slot(0, 1, spool)
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    rebook_grams(store, print_id, None, 20.0)
    with caplog.at_level(logging.WARNING):
        journal.on_event(ev(EventKind.FINISHED, T0 + timedelta(hours=1)), slot=(0, 1))
    row = store.print_by_id(print_id)
    assert row.currency == "EUR"
    assert row.kwh == pytest.approx(0.25)  # the energy is still recorded
    assert row.cost_power_uah is None and row.cost_amort is None and row.cost_filament_uah is None
    assert row.deducted_g == pytest.approx(20.0)  # the grams are deducted all the same
    assert "tariff from 2024-06-01 is in UAH" in caplog.text
    refused = journal.cost_line(row)  # the finished message says why there is no cost
    assert (refused.kind, refused.currency, refused.expected) == ("tariff", "UAH", "EUR")


# -- prints started elsewhere: grams from the file on the printer (2026-11-29) -------

from bambu_mcp.foreign import Plan  # noqa: E402


def _external(store, *, percent=None, kind=EventKind.FINISHED, slot=(0, 1), plan=None, plan_first=True):
    spool = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 600.0, 1000.0)
    store.map_slot(*slot, spool)
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    if plan_first and plan is not None:
        journal.set_plan(print_id, plan)
    end = ev(kind, T0 + timedelta(minutes=30))
    end = replace(end, state=replace(end.state, percent=percent))
    journal.on_event(end, slot=slot)
    if not plan_first and plan is not None:
        journal.set_plan(print_id, plan)
    return journal, print_id, spool


@pytest.mark.parametrize("plan_first", [True, False])
def test_external_finished_print_books_the_file_grams(store, plan_first):
    journal, print_id, spool = _external(store, plan=Plan(20.0), plan_first=plan_first, percent=100)
    row = store.print_by_id(print_id)
    assert row.source == "external" and row.plan_g == 20.0 and row.plan_note is None
    assert row.spool_id == spool and row.grams == pytest.approx(20.0)
    assert store.spools()[0].remaining_g == pytest.approx(980.0)
    assert row.cost_filament_uah == pytest.approx(20 * 0.6)
    cost = journal.cost_line(row)
    assert cost.plastic.amount == pytest.approx(12.0) and cost.grams == pytest.approx(20.0)


@pytest.mark.parametrize("kind", [EventKind.FAILED, EventKind.CANCELLED])
def test_external_unfinished_print_books_the_printed_share(store, kind):
    _journal, print_id, _spool = _external(store, plan=Plan(20.0), kind=kind, percent=40)
    row = store.print_by_id(print_id)
    assert row.end_percent == 40 and row.grams == pytest.approx(8.0)
    assert store.spools()[0].remaining_g == pytest.approx(992.0)


def test_external_unfinished_without_percent_books_nothing(store):
    _journal, print_id, _spool = _external(store, plan=Plan(20.0), kind=EventKind.FAILED, percent=None)
    row = store.print_by_id(print_id)
    assert row.grams is None and store.spools()[0].remaining_g == pytest.approx(1000.0)


def test_external_without_grams_keeps_the_note_and_deducts_nothing(store):
    _journal, print_id, spool = _external(store, plan=Plan(None, "no_file"), percent=100)
    row = store.print_by_id(print_id)
    assert row.plan_note == "no_file" and row.grams is None and row.spool_id == spool
    assert store.spools()[0].remaining_g == pytest.approx(1000.0)


def test_external_plan_books_once(store):
    journal, print_id, _spool = _external(store, plan=Plan(20.0), percent=100)
    journal.set_plan(print_id, Plan(20.0))
    journal.book_plan(print_id)
    assert store.spools()[0].remaining_g == pytest.approx(980.0)


def test_external_owner_answer_keeps_its_spool_and_grams(store):
    # the owner said "не списывать" before the plan came: the grams are still recorded
    spool = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 600.0, 1000.0)
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    end = ev(EventKind.FINISHED, T0 + timedelta(minutes=30))
    journal.on_event(replace(end, state=replace(end.state, percent=100)), slot=None)
    journal.set_plan(print_id, Plan(15.0))
    row = store.print_by_id(print_id)
    assert row.spool_id is None and row.grams == pytest.approx(15.0)  # the spool question deducts them
    assert store.spools()[0].remaining_g == pytest.approx(1000.0)
    assert spool


def test_job_prints_never_take_a_plan(store):
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    store.set_print_fields(print_id, source="job")
    journal.set_plan(print_id, Plan(99.0))
    assert store.print_by_id(print_id).plan_g is None


# -- multi-colour prints -----------------------------------------------------------------


def multi_job(store, white, red) -> int:
    job_id = store.add_job("Paw", "part", "{}", "a" * 64, T0)
    result = {
        "plates": [{"index": 1, "minutes": 30.0, "grams": {"1": 7.0, "3": 5.0}}],
        "slot": {"ams": 0, "slot": 2, "spool_id": white, "tray_type": "PLA", "color": "white"},
        "slots": {"1": {"ams": 0, "slot": 2, "spool_id": white, "tray_type": "PLA"},
                  "3": {"ams": 0, "slot": 3, "spool_id": red, "tray_type": "PLA"}},
        "declared": 4,
    }
    store.update_job(job_id, status="sliced", result_json=json.dumps(result))
    return job_id


def two_spools(store):
    white = store.add_spool("Elegoo", "PLA", "White", "#FFFFFF", None, 600.0, 1000.0)
    red = store.add_spool("Elegoo", "PLA", "Ruby", "#D32F2F", None, 800.0, 1000.0)
    return white, red


def test_multi_print_books_each_spool(store):
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert row.spool_id == white and row.grams == pytest.approx(12.0)
    assert row.deducted_spool_id is None  # the per-spool rows carry the deductions
    assert row.cost_filament_uah == pytest.approx(7 * 0.6 + 5 * 0.8)
    assert [(p.filament_index, p.spool_id, p.grams) for p in store.print_spools(print_id)] == [
        (1, white, pytest.approx(7.0)), (3, red, pytest.approx(5.0)),
    ]
    assert remaining(store, white) == pytest.approx(993.0)
    assert remaining(store, red) == pytest.approx(995.0)
    journal.on_event(job_ev(EventKind.FINISHED, f"paw-{job_id}-p1", LATER), slot=(0, 2))
    assert remaining(store, white) == pytest.approx(993.0)
    assert remaining(store, red) == pytest.approx(995.0)


def test_multi_failed_print_keeps_each_share(store):
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    journal.on_event(job_ev(EventKind.FAILED, f"paw-{job_id}-p1", LATER, percent=50), slot=(0, 2))
    assert [p.grams for p in store.print_spools(print_id)] == [pytest.approx(3.5), pytest.approx(2.5)]
    assert store.print_by_id(print_id).grams == pytest.approx(6.0)
    assert remaining(store, white) == pytest.approx(996.5)
    assert remaining(store, red) == pytest.approx(997.5)


def multi_kit(store, white, red) -> int:
    job_id = store.add_job("Paws", "kit", "{}", "a" * 64, T0)
    result = {
        "plates": [
            {"index": 1, "minutes": 30.0, "grams": {"1": 7.0, "3": 5.0}},
            {"index": 2, "minutes": 40.0, "grams": {"1": 2.0, "3": 9.0}},
        ],
        "slot": {"ams": 0, "slot": 2, "spool_id": white, "tray_type": "PLA", "color": "white"},
        "slots": {"1": {"ams": 0, "slot": 2, "spool_id": white, "tray_type": "PLA"},
                  "3": {"ams": 0, "slot": 3, "spool_id": red, "tray_type": "PLA"}},
        "declared": 4,
    }
    store.update_job(job_id, status="sliced", result_json=json.dumps(result))
    return job_id


def test_multi_kit_plate_learnt_at_the_close_rebooks_each_spool(store):
    white, red = two_spools(store)
    job_id = multi_kit(store, white, red)
    name = f"paws-{job_id}-kit"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name, plate=None))
    assert remaining(store, white) == pytest.approx(993.0)  # plate 1 grams meanwhile
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER, plate=2), slot=(0, 2))
    row = store.print_by_id(print_id)
    assert row.plate == 2 and row.grams == pytest.approx(11.0)
    assert [(p.filament_index, p.grams) for p in store.print_spools(print_id)] == [
        (1, pytest.approx(2.0)), (3, pytest.approx(9.0)),
    ]
    assert remaining(store, white) == pytest.approx(998.0)
    assert remaining(store, red) == pytest.approx(991.0)


def test_multi_kit_plate_learnt_at_a_failed_close_takes_its_share(store):
    white, red = two_spools(store)
    job_id = multi_kit(store, white, red)
    name = f"paws-{job_id}-kit"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name, plate=None))
    journal.on_event(job_ev(EventKind.FAILED, name, LATER, plate=2, percent=50), slot=(0, 2))
    assert [p.grams for p in store.print_spools(print_id)] == [pytest.approx(1.0), pytest.approx(4.5)]
    assert remaining(store, white) == pytest.approx(999.0)
    assert remaining(store, red) == pytest.approx(995.5)


def test_multi_failed_without_percent_gives_the_plastic_back(store):
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    journal.on_event(job_ev(EventKind.FAILED, f"paw-{job_id}-p1", LATER, percent=None), slot=(0, 2))
    assert remaining(store, white) == pytest.approx(1000.0)
    assert remaining(store, red) == pytest.approx(1000.0)
    assert all(p.spool_id is None for p in store.print_spools(print_id))


def test_multi_print_lost_then_said_finished_books_each_spool_again(store):
    """Closed as interrupted unseen (plastic given back), then the owner's «Допечаталась»."""
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    lost = job_ev(EventKind.FAILED, f"paw-{job_id}-p1", LATER, percent=None, end_unknown=True, lost=True)
    journal.on_event(lost)
    assert remaining(store, white) == pytest.approx(1000.0) and remaining(store, red) == pytest.approx(1000.0)

    assert journal.book_unseen_finish(print_id)
    row = store.print_by_id(print_id)
    assert row.outcome == "finished" and row.actual_min is None and row.cost_power_uah is None
    assert [(p.filament_index, p.spool_id, p.grams) for p in store.print_spools(print_id)] == [
        (1, white, pytest.approx(7.0)), (3, red, pytest.approx(5.0)),
    ]
    assert row.cost_filament_uah == pytest.approx(7 * 0.6 + 5 * 0.8)
    assert remaining(store, white) == pytest.approx(993.0) and remaining(store, red) == pytest.approx(995.0)


def test_external_print_lost_then_said_finished_books_its_file_grams(store):
    journal = Journal(store, Settings())
    print_id = journal.on_event(ev(EventKind.STARTED, T0))
    journal.set_plan(print_id, Plan(20.0))
    lost = ev(EventKind.FAILED, T0 + timedelta(minutes=30))
    journal.on_event(replace(lost, end_unknown=True, lost=True))
    assert store.print_by_id(print_id).grams is None

    assert journal.book_unseen_finish(print_id)
    row = store.print_by_id(print_id)
    # The spool is not known: the service asks the spool question, as after a FINISH.
    assert (row.outcome, row.grams, row.spool_id) == ("finished", pytest.approx(20.0), None)


def test_rebook_one_filament(store):
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    store.rebook_print_spool(print_id, 3, red, 6.0, 6.0 * 0.8)
    assert remaining(store, red) == pytest.approx(994.0)
    assert remaining(store, white) == pytest.approx(993.0)
    assert store.print_by_id(print_id).grams == pytest.approx(13.0)
    assert store.print_by_id(print_id).cost_filament_uah == pytest.approx(7 * 0.6 + 6 * 0.8)


def test_multi_print_cost_is_unknown_when_one_filament_cost_is(store):
    """A filament without a cost (its spool unknown) makes the print's plastic cost unknown,
    not the sum of the others."""
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    store.rebook_print_spool(print_id, 3, None, 5.0, None)
    row = store.print_by_id(print_id)
    assert row.grams == pytest.approx(12.0)
    assert row.cost_filament_uah is None
    store.rebook_print_spool(print_id, 3, red, 5.0, 5.0 * 0.8)
    assert store.print_by_id(print_id).cost_filament_uah == pytest.approx(7 * 0.6 + 5 * 0.8)
    store.rebook_print_spool(print_id, 3, None, 0.0, None)  # an unused filament costs nothing
    assert store.print_by_id(print_id).cost_filament_uah == pytest.approx(7 * 0.6)


def test_multi_print_cost_line_has_no_single_spool_formula(store):
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    store.close_print(print_id, "finished", LATER, 60.0)
    store.set_print_fields(print_id, kwh=0.1, cost_power_uah=0.5)
    cost = journal.cost_line(store.print_by_id(print_id))
    assert cost.plastic.amount == pytest.approx(7 * 0.6 + 5 * 0.8)
    assert cost.price_per_kg is None  # 12 g × 600/kg would not add up
    assert cost.grams == pytest.approx(12.0)
    store.rebook_print_spool(print_id, 3, white, 5.0, 5.0 * 0.6)  # both filaments from one spool
    cost = journal.cost_line(store.print_by_id(print_id))
    assert cost.price_per_kg == pytest.approx(600.0)
    assert cost.plastic.amount == pytest.approx(12 * 0.6)


def test_single_print_writes_no_spool_rows(store):
    spool = add_spool(store)
    job_id = sliced_job(store, spool_id=spool)
    print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    assert store.print_spools(print_id) == []


def test_multi_failed_without_percent_deducts_nothing_from_the_feeding_slot(store):
    white, red = two_spools(store)
    store.map_slot(0, 2, white)
    job_id = multi_job(store, white, red)
    journal = Journal(store, Settings())
    journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    journal.on_event(job_ev(EventKind.FAILED, f"paw-{job_id}-p1", LATER, percent=None), slot=(0, 2))
    assert remaining(store, white) == pytest.approx(1000.0)
    assert remaining(store, red) == pytest.approx(1000.0)


# -- the spool in the slot at the start, not the one sliced for ----------------------------


def test_match_books_the_spool_in_the_slot_at_the_start(store):
    """The slot was remapped after slicing (map_slot, no re-slice): its spool now takes the grams."""
    sliced_for = add_spool(store)
    job_id = sliced_job(store, spool_id=sliced_for)  # sliced for AMS 0 slot 0
    now_in_slot = store.add_spool("Elegoo", "PLA", "Ruby", "#D32F2F", None, 800.0, 1000.0)
    store.map_slot(0, 0, now_in_slot)
    print_id = Journal(store, Settings()).on_event(job_ev(EventKind.STARTED, f"lamp-arm-{job_id}-p1"))
    row = store.print_by_id(print_id)
    assert row.spool_id == now_in_slot and row.deducted_spool_id == now_in_slot
    assert row.cost_filament_uah == pytest.approx(12.5 * 0.8)
    assert remaining(store, now_in_slot) == pytest.approx(987.5)
    assert remaining(store, sliced_for) == pytest.approx(1000.0)


def test_multi_print_books_the_spools_in_the_slots_at_the_start(store):
    """Each filament: the spool in its slot now, else (an empty slot) the one sliced for."""
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)  # filament 1 in slot 2, filament 3 in slot 3
    black = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    store.map_slot(0, 3, black)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    assert [(p.filament_index, p.spool_id) for p in store.print_spools(print_id)] == [(1, white), (3, black)]
    assert remaining(store, black) == pytest.approx(995.0)
    assert remaining(store, red) == pytest.approx(1000.0)
    assert remaining(store, white) == pytest.approx(993.0)


def test_multi_kit_plate_learnt_at_the_close_keeps_the_spools_of_the_start(store):
    """A slot remapped during the print does not move the booking when the kit's plate is learnt."""
    white, red = two_spools(store)
    job_id = multi_kit(store, white, red)
    name = f"paws-{job_id}-kit"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name, plate=None))
    black = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    store.map_slot(0, 3, black)  # after the start
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER, plate=2), slot=(0, 2))
    assert [(p.filament_index, p.spool_id) for p in store.print_spools(print_id)] == [(1, white), (3, red)]
    assert remaining(store, red) == pytest.approx(991.0)
    assert remaining(store, black) == pytest.approx(1000.0)


@pytest.mark.parametrize("answer", ["spool", "none"])
def test_spool_press_on_a_multi_print_books_only_the_filament_without_a_spool(store, answer):
    """Filament 1's spool is gone, filament 3's is booked: the answer moves only filament 1's grams."""
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    store.update_spool(white, active=False)  # retired after the slice
    black = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    name = f"paw-{job_id}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    assert store.print_by_id(print_id).spool_id is None  # the service asks which spool

    value = str(black) if answer == "spool" else "none"
    text = journal.on_press(Press(1, "m1", f"spool:{print_id}:{value}", LATER))

    assert text is not None
    chosen = black if answer == "spool" else None
    assert [(p.filament_index, p.spool_id, p.grams) for p in store.print_spools(print_id)] == [
        (1, chosen, pytest.approx(7.0)), (3, red, pytest.approx(5.0)),
    ]
    row = store.print_by_id(print_id)
    assert row.grams == pytest.approx(12.0)
    assert row.deducted_spool_id is None and row.deducted_g is None  # the per-spool rows carry the deductions
    assert remaining(store, red) == pytest.approx(995.0)
    assert remaining(store, white) == pytest.approx(1000.0)
    if answer == "spool":
        assert remaining(store, black) == pytest.approx(993.0)
        assert row.cost_filament_uah == pytest.approx(7 * 0.5 + 5 * 0.8)
    else:
        assert remaining(store, black) == pytest.approx(1000.0)
        # filament 1 stays without a spool, so its cost is unknown and so is the print's (never a partial sum)
        assert row.cost_filament_uah is None


def _multi_answered(store, answer: int):
    """A multi-colour print whose filament 1 had no spool, answered with spool ``answer``.
    Returns (journal, print id, red)."""
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    store.update_spool(white, active=False)
    name = f"paw-{job_id}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    journal.on_press(Press(1, "m1", f"spool:{print_id}:{answer}", LATER))
    return journal, print_id, red


def test_no_spool_after_a_spool_answer_on_a_multi_print_gives_the_answer_back(store):
    """«Не списывать» after a spool answer undoes that answer, as on a single-colour print: filament 1's
    7 g go back to the spool, filament 3 booked at the start keeps its 5 g, the message says so."""
    black = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    journal, print_id, red = _multi_answered(store, black)
    assert remaining(store, black) == pytest.approx(993.0)

    text = journal.on_press(Press(2, "m1", f"spool:{print_id}:none", LATER))

    assert text == "Катушка: не списывать"
    assert [(p.filament_index, p.spool_id, p.grams, p.deducted_g) for p in store.print_spools(print_id)] == [
        (1, None, pytest.approx(7.0), None), (3, red, pytest.approx(5.0), pytest.approx(5.0)),
    ]
    assert remaining(store, black) == pytest.approx(1000.0)
    assert remaining(store, red) == pytest.approx(995.0)
    row = store.print_by_id(print_id)
    assert row.grams == pytest.approx(12.0) and row.cost_filament_uah is None  # unknown, as single-colour

    journal.on_press(Press(3, "m1", f"spool:{print_id}:{black}", LATER))  # and back again: booked once
    assert remaining(store, black) == pytest.approx(993.0)
    assert remaining(store, red) == pytest.approx(995.0)


def test_another_spool_answer_on_a_multi_print_moves_the_answered_grams(store):
    """A second spool answer moves what the first one booked, as on a single-colour print, never the
    filaments booked at the start, and never books twice."""
    black = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    green = store.add_spool("Elegoo", "PLA", "Green", "#00FF00", None, 600.0, 1000.0)
    journal, print_id, red = _multi_answered(store, black)

    text = journal.on_press(Press(2, "m1", f"spool:{print_id}:{green}", LATER))

    assert text is not None and "Green" in text
    assert [(p.filament_index, p.spool_id) for p in store.print_spools(print_id)] == [(1, green), (3, red)]
    assert remaining(store, black) == pytest.approx(1000.0)
    assert remaining(store, green) == pytest.approx(993.0)
    assert remaining(store, red) == pytest.approx(995.0)
    assert store.print_by_id(print_id).cost_filament_uah == pytest.approx(7 * 0.6 + 5 * 0.8)


def test_spool_answer_before_any_on_a_multi_print_changes_nothing_booked_at_the_start(store):
    """«Не списывать» first: nothing was answered, filament 3 keeps its spool."""
    white, red = two_spools(store)
    job_id = multi_job(store, white, red)
    store.update_spool(white, active=False)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, f"paw-{job_id}-p1"))
    journal.on_press(Press(1, "m1", f"spool:{print_id}:none", LATER))
    journal.on_press(Press(2, "m1", f"spool:{print_id}:none", LATER))
    assert [(p.filament_index, p.spool_id) for p in store.print_spools(print_id)] == [(1, None), (3, red)]
    assert remaining(store, red) == pytest.approx(995.0)
