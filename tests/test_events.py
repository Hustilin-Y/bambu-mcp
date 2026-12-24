import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bambu_mcp.events import EventDetector, EventKind
from bambu_mcp.printer.state import Hms, PrinterState, apply

FIXTURES = Path(__file__).parent / "fixtures" / "p2s"
AT = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
FATAL = Hms(attr=0x0C000300, code=0x00010001)
COMMON = Hms(attr=0x0C000300, code=0x00030001)
INFO = Hms(attr=0x0C000300, code=0x00040001)


class FakeSeen:
    def __init__(self) -> None:
        self.keys: set[str] = set()

    def seen_contains(self, key: str) -> bool:
        return key in self.keys

    def seen_add(self, key: str) -> None:
        self.keys.add(key)


def fx(name: str) -> PrinterState:
    report = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return apply(PrinterState.empty(), report)


def run(detector: EventDetector, states: list[PrinterState], start=None) -> list:
    prev = start or PrinterState.empty()
    events = []
    for state in states:
        events += detector.feed(prev, state, AT)
        prev = state
    return events


def kinds(events) -> list[EventKind]:
    return [e.kind for e in events]


def test_print_lifecycle():
    names = ("pushall_idle", "running_layer0", "running_layer1", "running_layer2", "finish")
    events = run(EventDetector(FakeSeen()), [fx(n) for n in names])
    assert kinds(events) == [EventKind.STARTED, EventKind.FIRST_LAYER_DONE, EventKind.FINISHED]
    assert events[0].identity[0] == "cube"


def test_first_finish_state_is_not_an_event():
    # pushall_idle is FINISH of an older job: as the first state it must not emit "finished".
    assert run(EventDetector(FakeSeen()), [fx("pushall_idle")]) == []


def test_reconnect_does_not_repeat_started():
    d = EventDetector(FakeSeen())
    l2 = fx("running_layer2")
    run(d, [fx("pushall_idle"), fx("running_layer0"), fx("running_layer1"), l2])
    assert run(d, [PrinterState.empty(), l2], start=l2) == []


def test_restart_keeps_dedupe():
    seen = FakeSeen()
    seq = [fx("running_layer0"), fx("running_layer1"), fx("running_layer2")]
    first = run(EventDetector(seen), seq)
    assert EventKind.STARTED in kinds(first)
    assert run(EventDetector(seen), seq) == []


@pytest.mark.synthetic
def test_empty_string_and_none_identity_are_equal():
    seen = FakeSeen()
    base = fx("running_layer0")
    d = EventDetector(seen)
    a = run(d, [replace(base, task_id=None, gcode_start_time=None)])
    b = run(d, [replace(base, task_id="", gcode_start_time="")])
    assert kinds(a) == [EventKind.STARTED]
    assert b == []


@pytest.mark.synthetic
def test_started_requires_job_identity():
    nameless = replace(fx("running_layer0"), subtask_name="", task_id=None)
    assert run(EventDetector(FakeSeen()), [nameless]) == []


@pytest.mark.synthetic
@pytest.mark.parametrize(("error", "kind"), [(50348044, EventKind.CANCELLED), (0, EventKind.FAILED)])
def test_cancel_vs_fail(error, kind):
    running = fx("running_layer1")
    failed = replace(running, gcode_state="FAILED", print_error=error)
    assert kinds(run(EventDetector(FakeSeen()), [failed], start=running)) == [kind]


@pytest.mark.synthetic
def test_pause_and_resume():
    running = fx("running_layer1")
    paused = replace(running, gcode_state="PAUSE")
    events = run(EventDetector(FakeSeen()), [paused, running], start=running)
    assert kinds(events) == [EventKind.PAUSED, EventKind.RESUMED]


@pytest.mark.synthetic
def test_hms_error_once_per_code():
    running = fx("running_layer1")
    with_hms = replace(running, hms=(FATAL,))
    events = run(EventDetector(FakeSeen()), [with_hms] * 5, start=running)
    assert kinds(events) == [EventKind.HMS_ERROR]
    assert events[0].hms == FATAL
    assert events[0].dedupe_key.endswith("|hms_error|0C00_0300_0001_0001")


@pytest.mark.synthetic
def test_hms_severity_mapping():
    running = fx("running_layer1")
    state = replace(running, hms=(COMMON, INFO))
    assert kinds(run(EventDetector(FakeSeen()), [state], start=running)) == [EventKind.HMS_WARNING]


def test_unknown_state_yields_no_event():
    unknown = apply(PrinterState.empty(), {"print": {"gcode_state": "WEIRD"}})
    assert unknown.gcode_state == "UNKNOWN"
    assert run(EventDetector(FakeSeen()), [unknown]) == []
    assert EventDetector(FakeSeen()).feed(fx("running_layer1"), unknown, AT) == []


@pytest.mark.synthetic
def test_repeated_pause_resume_at_different_layers_emitted():
    seen = FakeSeen()
    l1, l5 = fx("running_layer1"), replace(fx("running_layer1"), layer=5)
    seq = [
        replace(l1, gcode_state="PAUSE"),
        l1,
        replace(l5, gcode_state="PAUSE"),
        l5,
    ]
    all_events = run(EventDetector(seen), seq, start=l1)
    events = [e for e in all_events if e.kind != EventKind.FIRST_LAYER_DONE]
    assert kinds(events) == [EventKind.PAUSED, EventKind.RESUMED] * 2
    assert events[0].dedupe_key.endswith("|paused|L1")
    assert events[3].dedupe_key.endswith("|resumed|L5")


@pytest.mark.synthetic
def test_every_pause_on_one_layer_is_an_event_of_its_own():
    """A runout, then a clog on the same layer: the second pause must reach the owner too."""
    seen = FakeSeen()
    layer1 = fx("running_layer1")
    pause = replace(layer1, gcode_state="PAUSE")
    events = run(EventDetector(seen), [pause, pause, layer1, pause, layer1], start=layer1)
    assert kinds(events) == [EventKind.PAUSED, EventKind.RESUMED] * 2
    # Seen running again after a restart, then paused: a new pause as well.
    events += run(EventDetector(seen), [pause], start=layer1)
    keys = [e.dedupe_key for e in events]
    assert len(set(keys)) == len(keys) == 5  # the outbox and the add-in drop a repeated key


@pytest.mark.synthetic
def test_reconnect_does_not_repeat_hms_error():
    seen = FakeSeen()
    running = fx("running_layer1")
    with_hms = replace(running, hms=(FATAL,))
    d = EventDetector(seen)
    assert kinds(run(d, [running, with_hms])) == [EventKind.STARTED, EventKind.HMS_ERROR]
    assert run(d, [PrinterState.empty(), with_hms], start=with_hms) == []


@pytest.mark.synthetic
def test_active_to_idle_is_failed_with_previous_identity():
    running = fx("running_layer2")
    idle = replace(PrinterState.empty(), gcode_state="IDLE", subtask_name="", task_id="")
    events = run(EventDetector(FakeSeen()), [idle], start=running)
    assert kinds(events) == [EventKind.FAILED]
    assert events[0].identity == ("cube", "1795385329", "")
    assert events[0].state.subtask_name == "cube"


@pytest.mark.synthetic
def test_unknown_state_does_not_replace_last_known_state():
    d = EventDetector(FakeSeen())
    running = fx("running_layer2")
    unknown = replace(running, gcode_state="UNKNOWN", raw_unknown_state="WEIRD")
    finish = fx("finish")
    assert kinds(run(d, [running, unknown, finish])) == [
        EventKind.STARTED,
        EventKind.FIRST_LAYER_DONE,
        EventKind.FINISHED,
    ]


@pytest.mark.synthetic
def test_end_across_a_link_drop_is_not_announced():
    """After link_lost the first known state ends no print: the service closes it as after a restart."""
    d = EventDetector(FakeSeen())
    running = fx("running_layer2")
    unknown = replace(running, gcode_state="UNKNOWN")
    run(d, [running])
    d.link_lost()
    assert d.feed(running, unknown, AT) == []
    assert d.feed(unknown, fx("finish"), AT) == []
    # The gap is over: a later print ends live again.
    again = replace(running, task_id="2")
    assert kinds(run(d, [again, replace(again, gcode_state="FINISH")], start=fx("finish"))) == [
        EventKind.STARTED,
        EventKind.FINISHED,
    ]


@pytest.mark.synthetic
def test_unknown_blip_does_not_restart_the_print_even_with_fresh_dedupe():
    d = EventDetector(FakeSeen())
    running = fx("running_layer2")
    unknown = replace(running, gcode_state="UNKNOWN", raw_unknown_state="WEIRD")
    d.feed(PrinterState.empty(), running, AT)
    d._seen = FakeSeen()  # the transition alone must not emit "started" again
    assert d.feed(running, unknown, AT) == []
    assert d.feed(unknown, running, AT) == []


@pytest.mark.synthetic
def test_identity_change_while_active_emits_started():
    stale = replace(fx("running_layer0"), subtask_name="old-job", task_id="111")
    seen = FakeSeen()
    seen.seen_add("old-job|111||started")  # the previous job's start was already seen
    events = run(EventDetector(seen), [fx("pushall_idle"), stale, fx("running_layer0")])
    assert kinds(events) == [EventKind.STARTED]
    assert events[0].identity[0] == "cube"


@pytest.mark.synthetic
def test_identity_cleared_while_active_is_not_a_start():
    running = fx("running_layer1")
    cleared = replace(running, subtask_name="", task_id="")
    assert run(EventDetector(FakeSeen()), [cleared], start=running) == []


@pytest.mark.synthetic
def test_stale_identity_at_start_is_not_reported_as_the_old_job():
    # FINISH of job A, then RUNNING still naming A for one report, then B: only B starts,
    # even when A's start was never seen (no fake start for A).
    finished_a = fx("pushall_idle")
    stale = replace(fx("running_layer0"), subtask_name=finished_a.subtask_name, task_id=finished_a.task_id)
    events = run(EventDetector(FakeSeen()), [finished_a, stale, fx("running_layer0")])
    assert kinds(events) == [EventKind.STARTED]
    assert events[0].identity[0] == "cube"


@pytest.mark.synthetic
def test_reprint_with_unchanged_identity_starts_one_report_later():
    finished = fx("finish")
    again = replace(fx("running_layer0"), gcode_start_time="new")
    same = replace(fx("running_layer0"))
    events = run(EventDetector(FakeSeen()), [finished, same, same])
    assert kinds(events) == [EventKind.STARTED]
    events = run(EventDetector(FakeSeen()), [finished, again])
    assert kinds(events) == [EventKind.STARTED]


@pytest.mark.synthetic
def test_new_task_id_reported_while_finished_starts_at_once():
    # 2026-12-06 job 58: after job A finished the printer sent the new task id still in FINISH, then
    # PREPARE with that same identity. The new job starts on the PREPARE report, not one report later
    # (the start watch announced it meanwhile and the owner got "Печать началась" twice).
    finished_a = fx("pushall_idle")
    new_id_in_finish = replace(finished_a, subtask_name="cube", task_id="222", gcode_start_time="")
    preparing = replace(fx("running_layer0"), subtask_name="cube", task_id="222", gcode_start_time="")
    events = run(EventDetector(FakeSeen()), [finished_a, new_id_in_finish, preparing])
    assert kinds(events) == [EventKind.STARTED]
    assert events[0].state is preparing


@pytest.mark.synthetic
def test_reprint_waits_even_after_a_finish_report_repeats_the_old_job():
    # The deferral still holds for the job that ended: two FINISH reports of A, then RUNNING still naming A.
    finished_a = fx("pushall_idle")
    stale = replace(fx("running_layer0"), subtask_name=finished_a.subtask_name, task_id=finished_a.task_id,
                    gcode_start_time=finished_a.gcode_start_time)
    events = run(EventDetector(FakeSeen()), [finished_a, finished_a, stale])
    assert events == []


def test_plate_cooled_once_after_a_finish():
    finished = replace(fx("finish"), bed_temp=60.0)
    cooling = [replace(finished, bed_temp=t) for t in (50.0, 35.5, 35.0, 30.0, 36.0, 34.0)]
    events = run(EventDetector(FakeSeen()), cooling, start=finished)
    assert kinds(events) == [EventKind.PLATE_COOLED]
    assert events[0].state.bed_temp == 35.0


def test_plate_cooled_needs_a_finished_job_crossing_the_limit():
    detector = EventDetector(FakeSeen(), plate_cool_c=40.0)
    running = replace(fx("running_layer2"), bed_temp=45.0)
    assert EventKind.PLATE_COOLED not in kinds(run(detector, [replace(running, bed_temp=39.0)], start=running))
    finished = replace(fx("finish"), bed_temp=30.0)
    assert run(detector, [replace(finished, bed_temp=28.0)], start=finished) == []  # cool before the service saw it
    assert run(detector, [replace(finished, bed_temp=None)], start=replace(finished, bed_temp=60.0)) == []
    nameless = replace(finished, subtask_name=None, task_id=None, bed_temp=39.0)
    assert run(detector, [nameless], start=replace(nameless, bed_temp=60.0)) == []


def _at(percent, state="RUNNING", name="cube", task="5"):
    return replace(PrinterState.empty(), gcode_state=state, percent=percent, subtask_name=name, task_id=task)


def test_halfway_once_when_the_percent_crosses_50():
    d = EventDetector(FakeSeen())
    events = run(d, [_at(10), _at(49), _at(50), _at(51), _at(49), _at(60)], start=_at(5))
    assert kinds(events) == [EventKind.HALFWAY]  # the start was before the first state here
    assert events[0].state.percent == 50


@pytest.mark.parametrize(
    ("prev", "new"),
    [
        (_at(None), _at(70)),  # after a restart the percent is unknown before: no late halfway
        (_at(40), _at(60, state="PAUSE")),  # crossed while paused: not announced
        (_at(40), _at(60, name="", task="")),  # no job
    ],
)
def test_halfway_not_announced(prev, new):
    events = EventDetector(FakeSeen()).feed(prev, new, AT)
    assert EventKind.HALFWAY not in kinds(events)
