"""Turn consecutive PrinterState snapshots into print events, deduplicated persistently."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from bambu_mcp.printer.hms import hms_code, severity
from bambu_mcp.printer.state import Hms, PrinterState

CANCEL_ERROR = 50348044
HALFWAY_PERCENT = 50
_START_FROM = frozenset({"IDLE", "FINISH", "FAILED", "UNKNOWN"})
_ACTIVE = frozenset({"PREPARE", "RUNNING", "PAUSE"})
_ENDED = frozenset({"FINISH", "FAILED"})


class EventKind(StrEnum):
    STARTED = "started"
    FIRST_LAYER_DONE = "first_layer_done"
    HALFWAY = "halfway"  # the percent crossed 50 while printing, once per print
    PAUSED = "paused"
    RESUMED = "resumed"
    HMS_WARNING = "hms_warning"
    HMS_ERROR = "hms_error"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PLATE_COOLED = "plate_cooled"


def event_identity(state: PrinterState) -> tuple[str, str, str]:
    """Job identity with None and "" treated as equal."""
    return (state.subtask_name or "", state.task_id or "", state.gcode_start_time or "")


@dataclass(frozen=True)
class Event:
    kind: EventKind
    identity: tuple
    at: datetime
    state: PrinterState
    hms: Hms | None = None
    end_unknown: bool = False  # the service did not see the print end (reconciled later)
    lost: bool = False  # ...and the printer no longer knows the job: interrupted unseen
    repeat: int = 1  # the print's Nth pause (or resume) on this layer

    @property
    def dedupe_key(self) -> str:
        name, task_id, start = (part or "" for part in self.identity)
        key = f"{name}|{task_id}|{start}|{self.kind}"
        if self.hms is not None:
            key += f"|{hms_code(self.hms)}"
        if self.kind in (EventKind.PAUSED, EventKind.RESUMED):
            key += f"|L{self.state.layer or 0}"
            if self.repeat > 1:
                key += f"|{self.repeat}"
        return key


class SeenStore(Protocol):
    def seen_contains(self, key: str) -> bool: ...

    def seen_add(self, key: str) -> None: ...


def next_repeat(event: Event, seen: SeenStore) -> Event:
    """A pause or resume with the first number on its layer that was not announced yet."""
    while seen.seen_contains(event.dedupe_key):
        event = replace(event, repeat=event.repeat + 1)
    return event


class EventDetector:
    """Detects events between two states. Keeps the last known state across UNKNOWN blips."""

    def __init__(self, seen: SeenStore, plate_cool_c: float = 35.0) -> None:
        self._seen = seen
        self._plate_cool_c = plate_cool_c
        self._last_known: PrinterState | None = None  # last state that was not UNKNOWN
        self._deferred_start = False  # a start whose job identity may still be the old job's
        self._ended_identity: tuple[str, str, str] | None = None  # the job that last ended
        self._gap = False  # the link dropped: the next known state may follow unseen changes

    def link_lost(self) -> None:
        """The link dropped. A print that ended during the gap is not announced live from the
        next known state: the service closes it as after a restart (end unknown, or lost)."""
        self._gap = True

    def _before(self, prev: PrinterState) -> PrinterState:
        # An unrecognised gcode_state is not a state change: compare with the last known one.
        if prev.gcode_state == "UNKNOWN" and self._last_known is not None:
            return self._last_known
        return prev

    def starts(self, prev: PrinterState, new: PrinterState) -> bool:
        """Whether feeding ``new`` after ``prev`` announces a new print. Changes nothing: the service
        asks first, to stamp a print the printer gives no start time (``service._stamp_start``)."""
        return self._start(self._before(prev), new)[0]

    def feed(self, prev: PrinterState, new: PrinterState, at: datetime) -> list[Event]:
        before = self._before(prev)
        gap = self._gap and new.gcode_state != "UNKNOWN"
        out: list[Event] = []
        for kind, hms, state in self._detect(before, prev, new):
            if gap and kind in (EventKind.FINISHED, EventKind.FAILED, EventKind.CANCELLED):
                continue
            event = Event(kind, event_identity(state), at, state, hms)
            if kind in (EventKind.PAUSED, EventKind.RESUMED):
                # A change of state seen between two reports: each one is news, on the same layer too.
                event = next_repeat(event, self._seen)
            key = event.dedupe_key
            if self._seen.seen_contains(key):
                continue
            self._seen.seen_add(key)
            out.append(event)
        if new.gcode_state != "UNKNOWN":
            self._last_known = new
            self._gap = False
        return out

    def _start(self, before_state: PrinterState, new: PrinterState) -> tuple[bool, bool]:
        """(a new print starts, its start waits one report) for ``new`` after ``before_state``."""
        before, now = before_state.gcode_state, new.gcode_state
        if not (new.subtask_name or new.task_id):
            return False, False
        new_identity = event_identity(new)
        if before != now and now in ("PREPARE", "RUNNING") and before in _START_FROM:
            ended = self._ended_identity if self._ended_identity is not None else event_identity(before_state)
            if before in _ENDED and new_identity == ended:
                # The printer may report RUNNING one report before the new job's name and
                # task id: wait one report rather than announce the old job again.
                return False, True
            return True, False
        if now in _ACTIVE and (
            (before in _ACTIVE and new_identity != event_identity(before_state)) or self._deferred_start
        ):
            return True, False  # a new job while active, or the deferred start
        return False, False

    def _detect(
        self, before_state: PrinterState, prev: PrinterState, new: PrinterState
    ) -> list[tuple[EventKind, Hms | None, PrinterState]]:
        found: list[tuple[EventKind, Hms | None, PrinterState]] = []
        before, now = before_state.gcode_state, new.gcode_state
        changed = before != now
        has_job = bool(new.subtask_name or new.task_id)

        # The job that ended: its identity on the first FINISH/FAILED report. A later report in that
        # state may already carry the next job's task id (2026-12-06), which is not the ended job.
        if now in _ENDED and (before not in _ENDED or self._ended_identity is None):
            self._ended_identity = event_identity(new)

        start, defer = self._start(before_state, new)
        if defer:
            self._deferred_start = True
        elif start or now not in _ACTIVE:
            self._deferred_start = False
        if start:
            found.append((EventKind.STARTED, None, new))

        if (new.layer or 0) >= 2 and (prev.layer or 0) < 2 and now in _ACTIVE:
            found.append((EventKind.FIRST_LAYER_DONE, None, new))
        if (
            now == "RUNNING"
            and has_job
            and prev.percent is not None  # unknown before (a restart): never a late halfway
            and new.percent is not None
            and prev.percent < HALFWAY_PERCENT <= new.percent
        ):
            found.append((EventKind.HALFWAY, None, new))
        if changed and now == "PAUSE" and before in ("PREPARE", "RUNNING"):
            found.append((EventKind.PAUSED, None, new))
        if changed and before == "PAUSE" and now == "RUNNING":
            found.append((EventKind.RESUMED, None, new))

        known = set(prev.hms)
        for h in new.hms:
            if h in known:
                continue
            sev = severity(h)
            if sev in ("fatal", "serious"):
                found.append((EventKind.HMS_ERROR, h, new))
            elif sev == "common":
                found.append((EventKind.HMS_WARNING, h, new))

        # Once per finished job (the dedupe key): the bed has cooled enough to take the print off.
        if now == "FINISH" and has_job and _cooled_past(prev.bed_temp, new.bed_temp, self._plate_cool_c):
            found.append((EventKind.PLATE_COOLED, None, new))

        # Terminal events only for transitions seen while a print was active, so a FINISH
        # seen as the first state after start/reconnect (an older job) is not "finished";
        # the service reconciles those against the journal.
        if changed and before in _ACTIVE:
            # The job is the one that was running when the printer no longer names it.
            ended = new if has_job and now != "IDLE" else before_state
            if now == "FINISH":
                found.append((EventKind.FINISHED, None, ended))
            elif now == "FAILED":
                cancelled = new.print_error == CANCEL_ERROR
                kind = EventKind.CANCELLED if cancelled else EventKind.FAILED
                found.append((kind, None, ended))
            elif now == "IDLE":
                found.append((EventKind.FAILED, None, ended))
        return found


def _cooled_past(before: float | None, after: float | None, limit: float) -> bool:
    return before is not None and after is not None and before > limit >= after
