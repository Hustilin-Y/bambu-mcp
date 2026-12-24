"""Grams of a print against what a scale or the owner said later: each gram leaves a spool once."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta

import pytest
from test_journal import LATER, T0, job_ev, multi_job, remaining, sliced_job, two_spools

from bambu_mcp.catalogue import load_builtin
from bambu_mcp.config import Settings
from bambu_mcp.events import EventKind
from bambu_mcp.foreign import Plan
from bambu_mcp.journal import PROGRESS_META, Journal, rebook_grams
from bambu_mcp.store.db import Store
from bambu_mcp.weighing import weigh

TARE = 200.0
AFTER = LATER + timedelta(minutes=10)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


@pytest.fixture
def spools(store):
    pair = two_spools(store)
    for spool_id in pair:
        store.update_spool(spool_id, tare_g=TARE, tare_source="measured")
    return pair


def spool(store, spool_id):
    return next(s for s in store.spools(active_only=False) if s.id == spool_id)


def scale(store, spool_id, left, at):
    """The spool on the scale with ``left`` grams of plastic on it."""
    return weigh(store, load_builtin(), Settings(), spool_id, TARE + left, at)


def started(store, spool_id):
    """A sliced job's print of 12.5 g, booked at its start. Returns (journal, print id, name)."""
    name = f"lamp-arm-{sliced_job(store, spool_id=spool_id)}-p1"
    journal = Journal(store, Settings())
    return journal, journal.on_event(job_ev(EventKind.STARTED, name)), name


def progress(store, print_id, percent):
    store.set_meta(PROGRESS_META, json.dumps({"row": print_id, "percent": percent}))


# -- weighed after the print ended -------------------------------------------------------


def test_a_correction_of_a_print_older_than_the_weighing_leaves_the_spool(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    scale(store, white, 950.0, AFTER)

    rebook_grams(store, print_id, spool(store, white), 50.0)

    row = store.print_by_id(print_id)
    assert (row.grams, row.cost_filament_uah) == (50.0, pytest.approx(50 * 0.6))
    assert remaining(store, white) == pytest.approx(950.0)


def test_a_print_moved_off_a_weighed_spool_is_taken_from_the_other_only(store, spools):
    white, red = spools
    journal, print_id, name = started(store, white)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    scale(store, white, 990.0, AFTER)

    rebook_grams(store, print_id, spool(store, red), 12.5)

    assert remaining(store, white) == pytest.approx(990.0)
    assert remaining(store, red) == pytest.approx(987.5)


def test_one_filament_of_a_print_older_than_the_weighing_leaves_the_spool(store, spools):
    white, red = spools
    name = f"paw-{multi_job(store, white, red)}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    scale(store, red, 990.0, AFTER)

    store.rebook_print_spool(print_id, 3, red, 9.0, 7.2)
    store.rebook_print_spool(print_id, 1, white, 8.0, 4.8)

    assert remaining(store, red) == pytest.approx(990.0)  # weighed since
    assert remaining(store, white) == pytest.approx(992.0)  # not weighed: corrected as always


def test_a_weight_the_owner_set_settles_older_prints_too(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    store.set_spool_weight(white, 800.0)

    rebook_grams(store, print_id, spool(store, white), 50.0)

    assert remaining(store, white) == pytest.approx(800.0)


def test_an_edit_that_repeats_the_book_settles_nothing(store, spools):
    """The tab may send the grams it showed along with another field."""
    white, _red = spools
    journal, print_id, name = started(store, white)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    store.update_spool(white, batch="B1", remaining_g=987.5)

    rebook_grams(store, print_id, spool(store, white), 50.0)

    assert remaining(store, white) == pytest.approx(950.0)


def test_a_print_after_the_weighing_is_booked_as_always(store, spools):
    white, _red = spools
    scale(store, white, 900.0, T0 - timedelta(hours=1))
    journal, print_id, name = started(store, white)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    assert remaining(store, white) == pytest.approx(887.5)
    rebook_grams(store, print_id, spool(store, white), 20.0)
    assert remaining(store, white) == pytest.approx(880.0)


def test_weighings_from_before_the_update_count(tmp_path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    white, _red = two_spools(s)
    s.update_spool(white, tare_g=TARE, tare_source="measured")
    journal, print_id, name = started(s, white)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    scale(s, white, 950.0, AFTER)
    s._conn().executescript("BEGIN; DROP TABLE spool_counts; DROP TABLE print_counted; PRAGMA user_version = 26; COMMIT;")
    s.migrate()
    rebook_grams(s, print_id, spool(s, white), 50.0)
    assert remaining(s, white) == pytest.approx(950.0)
    s.close()


# -- weighed while the print runs ---------------------------------------------------------


def test_weighing_mid_print_still_books_the_rest(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    progress(store, print_id, 20)  # 2.5 of 12.5 g are printed

    result = scale(store, white, 997.5, T0 + timedelta(minutes=10))

    assert result.weighing.remaining_g == pytest.approx(997.5)  # what the scale said
    assert result.weighing.drift_g == pytest.approx(0.0) and not result.warn  # the book was right
    assert "10 г" in result.note_ru
    assert remaining(store, white) == pytest.approx(987.5)  # the rest of the plate stays reserved
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    assert remaining(store, white) == pytest.approx(987.5)


def test_a_print_cancelled_after_a_weighing_takes_only_what_it_printed_since(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    progress(store, print_id, 20)
    scale(store, white, 997.5, T0 + timedelta(minutes=10))

    journal.on_event(job_ev(EventKind.CANCELLED, name, LATER, percent=40))  # 5 g in all

    assert store.print_by_id(print_id).grams == pytest.approx(5.0)
    assert remaining(store, white) == pytest.approx(995.0)


def test_weighing_one_spool_of_a_running_multi_colour_print(store, spools):
    white, red = spools
    name = f"paw-{multi_job(store, white, red)}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))
    progress(store, print_id, 50)
    scale(store, red, 997.5, T0 + timedelta(minutes=10))
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    assert remaining(store, red) == pytest.approx(995.0)
    assert remaining(store, white) == pytest.approx(993.0)


def test_weighing_during_a_print_started_elsewhere(store, spools):
    white, _red = spools
    store.map_slot(0, 1, white)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, "from-studio"))
    journal.set_plan(print_id, Plan(20.0))
    progress(store, print_id, 25)  # 5 of 20 g are printed
    scale(store, white, 995.0, T0 + timedelta(minutes=10))
    assert remaining(store, white) == pytest.approx(995.0)  # booked at its end only

    journal.on_event(job_ev(EventKind.FINISHED, "from-studio", LATER), slot=(0, 1))

    assert store.print_by_id(print_id).grams == pytest.approx(20.0)
    assert remaining(store, white) == pytest.approx(980.0)


# -- «Допечаталась» -------------------------------------------------------------------------


def lost(journal, name):
    journal.on_event(job_ev(EventKind.FAILED, name, LATER, end_unknown=True, lost=True))


def test_said_finished_books_the_spool_that_printed_not_the_one_in_the_slot_now(store, spools):
    white, red = spools
    store.map_slot(0, 0, white)
    journal, print_id, name = started(store, white)
    lost(journal, name)
    store.map_slot(0, 0, red)

    assert journal.book_unseen_finish(print_id)

    row = store.print_by_id(print_id)
    assert (row.spool_id, row.cost_filament_uah) == (white, pytest.approx(12.5 * 0.6))
    assert remaining(store, white) == pytest.approx(987.5)
    assert remaining(store, red) == pytest.approx(1000.0)


def test_said_finished_books_each_colour_to_the_spool_that_printed(store, spools):
    white, red = spools
    other = store.add_spool("Elegoo", "PLA", "Black", "#000000", None, 500.0, 1000.0)
    store.map_slot(0, 2, white)
    store.map_slot(0, 3, red)
    name = f"paw-{multi_job(store, white, red)}-p1"
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, name))
    lost(journal, name)
    store.map_slot(0, 3, other)

    assert journal.book_unseen_finish(print_id)

    assert [(p.filament_index, p.spool_id) for p in store.print_spools(print_id)] == [(1, white), (3, red)]
    assert remaining(store, other) == pytest.approx(1000.0)


def test_said_finished_after_a_weighing_leaves_the_spool(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    lost(journal, name)
    scale(store, white, 987.5, AFTER)

    assert journal.book_unseen_finish(print_id)

    row = store.print_by_id(print_id)
    assert (row.spool_id, row.grams) == (white, pytest.approx(12.5))
    assert remaining(store, white) == pytest.approx(987.5)


def test_said_finished_keeps_a_correction_made_before_the_answer(store, spools):
    white, red = spools
    journal, print_id, name = started(store, white)
    lost(journal, name)
    rebook_grams(store, print_id, spool(store, red), 9.0)

    assert journal.book_unseen_finish(print_id)

    row = store.print_by_id(print_id)
    assert (row.outcome, row.spool_id, row.grams) == ("finished", red, 9.0)
    assert remaining(store, white) == pytest.approx(1000.0)
    assert remaining(store, red) == pytest.approx(991.0)


# -- the AMS goes on from another spool (auto refill) -----------------------------------------


def running(journal, name, slot, percent, *, state="RUNNING", minutes=5, layer=2):
    event = job_ev(EventKind.STARTED, name, percent=percent)
    journal.note_state(replace(event.state, gcode_state=state, layer=layer), slot, T0 + timedelta(minutes=minutes))


def test_a_refilled_print_is_shared_between_its_spools(store, spools):
    white, red = spools
    store.map_slot(0, 0, white)
    store.map_slot(0, 1, red)
    told = []
    journal, print_id, name = started(store, white)
    journal.on_split = lambda row, parts: told.append([(s.id, g) for s, g in parts])
    running(journal, name, (0, 0), 1)
    running(journal, name, (0, 1), 40)

    journal.on_event(job_ev(EventKind.FINISHED, name, LATER), slot=(0, 1))

    assert [(p.spool_id, p.grams, p.cost_uah) for p in store.print_spools(print_id)] == [
        (white, 5.0, pytest.approx(3.0)), (red, 7.5, pytest.approx(6.0))]
    row = store.print_by_id(print_id)
    assert (row.grams, row.cost_filament_uah) == (pytest.approx(12.5), pytest.approx(9.0))
    assert remaining(store, white) == pytest.approx(995.0)
    assert remaining(store, red) == pytest.approx(992.5)
    assert told == [[(white, 5.0), (red, 7.5)]]


def test_a_refilled_print_cancelled_later_shares_what_it_printed(store, spools):
    white, red = spools
    store.map_slot(0, 0, white)
    store.map_slot(0, 1, red)
    journal, print_id, name = started(store, white)
    running(journal, name, (0, 0), 1)
    running(Journal(store, Settings()), name, (0, 1), 20)  # after a restart of the service
    journal.on_event(job_ev(EventKind.CANCELLED, name, LATER, percent=40), slot=(0, 1))  # 5 g
    assert [(p.spool_id, p.grams) for p in store.print_spools(print_id)] == [(white, 2.5), (red, 2.5)]
    assert (remaining(store, white), remaining(store, red)) == (pytest.approx(997.5), pytest.approx(997.5))


def test_a_print_started_elsewhere_and_refilled_is_shared_too(store, spools):
    white, red = spools
    store.map_slot(0, 0, white)
    store.map_slot(0, 1, red)
    journal = Journal(store, Settings())
    print_id = journal.on_event(job_ev(EventKind.STARTED, "from-studio"))
    running(journal, "from-studio", (0, 0), 1)
    running(journal, "from-studio", (0, 1), 95)
    journal.on_event(job_ev(EventKind.FINISHED, "from-studio", LATER), slot=(0, 1))
    journal.set_plan(print_id, Plan(100.0))  # its file read after the end
    assert remaining(store, white) == pytest.approx(905.0)
    assert remaining(store, red) == pytest.approx(995.0)


@pytest.mark.parametrize("feeds", [[(0, 0)], [(0, 0), (0, 0)], [(0, 1), (0, 0)], [(0, 0), (0, 1)] * 4])
def test_no_refill_is_guessed(store, spools, feeds):
    """One source, a print that began elsewhere than booked, or a colour print's many changes."""
    white, red = spools
    store.map_slot(0, 0, white)
    store.map_slot(0, 1, red)
    journal, print_id, name = started(store, white)
    for i, slot in enumerate(feeds):
        running(journal, name, slot, 10 * i + 1)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    assert store.print_spools(print_id) == []
    assert remaining(store, white) == pytest.approx(987.5)


def test_the_slot_of_the_last_print_before_the_first_layer_is_no_refill(store, spools):
    white, red = spools
    store.map_slot(0, 0, white)
    store.map_slot(0, 1, red)
    journal, print_id, name = started(store, white)
    running(journal, name, (0, 1), 0, state="PREPARE", layer=0)
    running(journal, name, (0, 1), 0, layer=0)
    running(journal, name, (0, 0), 1, layer=1)
    journal.on_event(job_ev(EventKind.FINISHED, name, LATER))
    assert store.print_spools(print_id) == []


# -- pauses are not printing time -------------------------------------------------------------


def test_a_pause_costs_no_energy(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    running(journal, name, None, 10, minutes=10)
    running(journal, name, None, 10, minutes=15, state="PAUSE")
    after = Journal(store, Settings())  # the service restarted during the pause
    running(after, name, None, 10, minutes=40, state="PAUSE")
    running(after, name, None, 10, minutes=45)
    after.on_event(job_ev(EventKind.FINISHED, name, LATER))
    row = store.print_by_id(print_id)
    assert row.actual_min == pytest.approx(30.0)
    assert row.kwh == pytest.approx(started_kwh(30))


def test_a_print_cancelled_while_paused_counts_to_the_pause(store, spools):
    white, _red = spools
    journal, print_id, name = started(store, white)
    running(journal, name, None, 10, minutes=10)
    running(journal, name, None, 10, minutes=20, state="PAUSE")
    journal.on_event(job_ev(EventKind.CANCELLED, name, LATER, percent=10))
    assert store.print_by_id(print_id).actual_min == pytest.approx(20.0)


def started_kwh(minutes):
    from bambu_mcp.cost import print_kwh

    return print_kwh(minutes, "PLA", Settings())
