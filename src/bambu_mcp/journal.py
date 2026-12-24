"""Print journal: one row per print, opened and closed from events, updated from presses."""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from bambu_mcp.config import Settings
from bambu_mcp.cost import CostBreakdown, CurrencyMismatch, Money, full_cost, plastic_cost, print_kwh
from bambu_mcp.events import Event, EventKind, event_identity
from bambu_mcp.foreign import Plan, note_text
from bambu_mcp.messages import failure_buttons, post_print_buttons
from bambu_mcp.names import slug
from bambu_mcp.notify import Press
from bambu_mcp.printer.state import PrinterState
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Job, PrintRow, Spool

log = logging.getLogger(__name__)

TERMINAL_KINDS = frozenset({EventKind.FINISHED, EventKind.FAILED, EventKind.CANCELLED})
FIT_VALUES = frozenset({"ok", "tight", "loose", "failed"})
# Why a print failed or was cancelled: the Telegram buttons (messages.FAILURE_BUTTONS) and update_print.
FAILURE_REASONS = ("adhesion", "spaghetti", "layer_shift", "extrusion", "warping", "supports", "filament",
                   "owner", "other")
FAILURE_NOTE_MAX = 200
DEFAULT_MATERIAL = "PLA"
NO_SPOOL = "none"
# A multi-colour print's filaments the spool question answered (they had no spool): meta key plus the
# print id, the filament indexes comma-separated. A later answer moves or gives back only these.
SPOOL_ANSWER_META = "spool_answer:"
# The spools a print closed as interrupted unseen was booked to, JSON {filament index: spool id or null}
# ("0" for a single-colour print): meta key plus the print id. «Допечаталась» books them again.
LOST_SPOOLS_META = "lost_spools:"
# The open print's last seen progress, JSON {row, percent, layer, remaining, at}: after a restart or a
# link drop it tells a reprint of the same file from the screen (same name, task id "0") from the print
# the open row was opened for (``_reprinted``). One printer prints one thing at a time: one key.
# A weighing reads the percent: what was printed by then is on the scale already.
PROGRESS_META = "print_progress"
# Minutes the open print has spent paused, JSON {row, since (epoch s or null), min}: not printing time.
PAUSED_META = "print_paused"
# Which spool fed the open print from which percent on, JSON {row, feeds: [[slot, spool id or null, percent]]}.
FEEDS_META = "print_feeds"
MAX_REFILLS = 4  # more changes of the source than this are colours, not refills

Slot = tuple[int, int]  # (AMS unit, slot in the unit)

# Sliced files are ``<slug>-<job id>-p1`` (a part) or ``<slug>-<job id>-kit`` (ruling R2).
# Parsed from the right: the slug has dashes of its own. 18 digits stay inside SQLite's int.
_SLICED_NAME = re.compile(r"(?P<slug>.+)-(?P<job>[1-9][0-9]{0,17})-(?P<tag>p1|kit)", re.ASCII)
_SLICED_SUFFIXES = (".gcode.3mf", ".3mf")  # Studio usually sends the name without either
_KIND_TAGS = {"part": "p1", "kit": "kit"}
_UNSLICED = frozenset({"new", "slicing", "slice_failed"})  # every later status has a result


@dataclass(frozen=True)
class JobMatch:
    job_id: int
    plate: int | None  # None: a kit whose plate the printer did not report (ruling R2)
    grams: float  # the plate's predicted grams from the job's current result
    spool_id: int | None  # the spool in the job's slot at the start, else the one it was sliced for


def _utc(at: datetime) -> datetime:
    if at.tzinfo is None:
        raise ValueError("journal timestamps must be timezone-aware")
    return at.astimezone(UTC)


def spool_label(brand: str, material: str, color_name: str) -> str:
    return f"{brand} {material} {color_name}"


class Journal:
    def __init__(self, store: Store, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self._tz = ZoneInfo(settings.timezone)
        self._noted: tuple[tuple, bool, Slot | None] | None = None  # what note_state wrote last
        self.on_split: Callable[[PrintRow, list[tuple[Spool | None, float]]], None] | None = None

    # -- events --------------------------------------------------------------

    def on_event(
        self, event: Event, slot: Slot | None = None, first_seen: datetime | None = None
    ) -> int | None:
        """Open a row on ``started``, close it on a terminal event. Returns the row id.

        ``slot`` is the AMS slot the print fed from, if known: its mapped spool is
        recorded on the row and its material picks the average power. ``first_seen``
        is when the service first saw this job, the start time of a row opened late.
        """
        if event.kind is EventKind.STARTED:
            return self._open(event)
        if event.kind in TERMINAL_KINDS:
            return self._close(event, slot, first_seen)
        return None

    def note_state(self, state: PrinterState, slot: Slot | None, at: datetime) -> None:
        """After every state report: the open print's pauses, and the spool that feeds it. Written only
        when either changes, kept in meta, so a restart goes on from there."""
        if state.gcode_state not in ("PREPARE", "RUNNING", "PAUSE"):
            return
        # The first layer on: before it the printer may still report the last print's slot, or load.
        feeding = slot if state.gcode_state == "RUNNING" and (state.layer or 0) >= 1 else None
        paused = state.gcode_state == "PAUSE"
        identity = event_identity(state)
        if self._noted is not None and self._noted[:2] == (identity, paused) and feeding in (None, self._noted[2]):
            return
        row = next((r for r in self._store.open_prints() if r.identity == identity), None)
        if row is None:
            return
        self._note_pause(row.id, paused, at)
        if feeding is not None:
            self._note_feed(row.id, feeding, state.percent)
        self._noted = (identity, paused, feeding if feeding is not None else self._noted[2] if self._noted else None)

    def _row_meta(self, key: str, print_id: int) -> dict:
        try:
            kept = json.loads(self._store.get_meta(key) or "null")
        except ValueError:
            kept = None
        return kept if isinstance(kept, dict) and kept.get("row") == print_id else {"row": print_id}

    def _note_pause(self, print_id: int, paused: bool, at: datetime) -> None:
        kept = self._row_meta(PAUSED_META, print_id)
        since = kept.get("since")
        if paused == (since is not None):
            return
        if paused:
            kept["since"] = at.timestamp()
        else:
            kept.update(since=None, min=kept.get("min", 0.0) + max(at.timestamp() - since, 0.0) / 60)
        self._store.set_meta(PAUSED_META, json.dumps(kept))

    def _paused_min(self, print_id: int, ended: datetime) -> float:
        kept = self._row_meta(PAUSED_META, print_id)
        since = kept.get("since")
        return kept.get("min", 0.0) + (max(ended.timestamp() - since, 0.0) / 60 if since is not None else 0.0)

    def _note_feed(self, print_id: int, slot: Slot, percent: int | None) -> None:
        kept = self._row_meta(FEEDS_META, print_id)
        feeds = kept.get("feeds", [])
        if feeds and feeds[-1][0] == list(slot):
            return
        spool = self._store.slot_spool(*slot)
        feeds.append([list(slot), spool.id if spool is not None else None, percent if feeds else 0])
        self._store.set_meta(FEEDS_META, json.dumps({**kept, "feeds": feeds[: MAX_REFILLS + 2]}))

    def _split_feeds(self, print_id: int) -> None:
        """A single-colour print the AMS went on with from another spool (auto refill): its grams are
        shared by the percent of each change. Left alone when the changes are not known well enough."""
        row = self._store.print_by_id(print_id)
        feeds = self._row_meta(FEEDS_META, print_id).get("feeds", [])
        if row is None or not row.grams or self._store.print_spools(print_id) or not 2 <= len(feeds) <= MAX_REFILLS + 1:
            return
        end = 100.0 if row.outcome == str(EventKind.FINISHED) else row.end_percent
        starts = [p for _slot, _spool, p in feeds]
        if not end or any(p is None for p in starts) or starts != sorted(starts):
            return
        if row.job_id is not None and row.spool_id != feeds[0][1]:
            return  # it did not start from the spool it was booked to: no guess
        shares: dict[int | None, float] = {}
        for (_slot, spool_id, start), stop in zip(feeds, [*starts[1:], end], strict=True):
            shares[spool_id] = shares.get(spool_id, 0.0) + max(min(stop, end) - start, 0.0) / end
        parts = [(self._spool_by_id(i), round(row.grams * share, 1)) for i, share in shares.items() if share > 0]
        if len(parts) < 2:
            return
        costed = []
        for spool, grams in parts:
            cost = plastic_cost(grams, spool, row.currency)
            amount = cost.amount if cost is not None and not isinstance(cost, CurrencyMismatch) else None
            costed.append((spool.id if spool else None, grams, amount))
        self._store.split_print(print_id, costed)
        log.info("print %d: fed from %d spools, its grams shared", print_id, len(parts))
        if self.on_split is not None:
            self.on_split(row, parts)

    def _open(self, event: Event) -> int:
        row = self._store.print_by_identity(event.identity)
        if row is not None and row.ended_at is None:
            return row.id  # already open (dedupe key expired, or a repeated start)
        return self._open_row(event, event.at)

    def _open_row(self, event: Event, started_at: datetime) -> int:
        """A new row, matched to the sliced job its file name names (booked to the spool in its slot)."""
        print_id = self._store.open_print(event.identity, _utc(started_at), "external")
        # The row's costs are in the currency of its start: a later switch does not relabel them.
        self._store.set_print_fields(print_id, currency=self._store.currency()[0])
        try:
            with self._store.transaction():
                match = match_job(self._store, event.state)
                if match is not None:
                    self._book(print_id, match)
        except Exception:
            log.exception("matching a print to its sliced job failed, journalled as an external print")
        return print_id

    def _book(self, print_id: int, match: JobMatch) -> None:
        self._store.set_print_fields(print_id, source="job", job_id=match.job_id, plate=match.plate)
        job = self._store.job(match.job_id)
        per_filament = _result_filaments(job, match.plate or 1, self._store) if job is not None else None
        if per_filament:
            self._book_spools(print_id, per_filament)
            return
        spool = None
        if match.spool_id is not None:
            spool = self._spool_by_id(match.spool_id)
            if spool is None or not spool.active:
                log.warning(
                    "job %d: its spool %d is gone or retired, asked after the print",
                    match.job_id,
                    match.spool_id,
                )
                spool = None
        # Without the spool the grams wait for the slot's spool or the owner's answer (phase 1).
        rebook_grams(self._store, print_id, spool, match.grams)

    def _book_spools(self, print_id: int, per_filament: list[tuple[int, float, int | None]]) -> None:
        """A multi-colour print: each filament's grams from its own spool (``print_spools``)."""
        row = self._store.print_by_id(print_id)
        currency = row.currency if row is not None else self._store.currency()[0]
        for index, grams, spool_id in per_filament:
            spool = self._spool_by_id(spool_id)
            if spool is not None and not spool.active:
                spool = None
            self._rebook_spool(print_id, index, spool, grams, currency)

    def _rebook_spool(
        self, print_id: int, index: int, spool: Spool | None, grams: float | None, currency: str
    ) -> None:
        cost = plastic_cost(grams, spool, currency)
        if isinstance(cost, CurrencyMismatch):
            log.warning("print %d filament %d: plastic recorded without cost: %s", print_id, index, cost.reason)
            cost = None
        self._store.rebook_print_spool(
            print_id, index, spool.id if spool else None, grams, cost.amount if cost else None
        )

    def _repick_spools(self, row: PrintRow, plate: int) -> None:
        """A multi-colour kit print booked with plate 1's grams (its plate unknown at the start)
        takes the grams of the plate learnt now, per filament; a filament the plate does not
        use gives its plastic back."""
        if not self._store.print_spools(row.id):
            return
        job = self._store.job(row.job_id) if row.job_id is not None else None
        if job is None or job.kind != "kit":
            return
        per_filament = _result_filaments(job, plate, self._store)
        if not per_filament:
            return
        # A filament booked at the start keeps its spool: a slot remapped since does not move it.
        booked = {r.filament_index: r.spool_id for r in self._store.print_spools(row.id)}
        per_filament = [(index, grams, booked.get(index, spool_id)) for index, grams, spool_id in per_filament]
        self._store.set_print_fields(row.id, plate=plate)
        self._book_spools(row.id, per_filament)
        used = {index for index, _g, _s in per_filament}
        for r in self._store.print_spools(row.id):
            if r.filament_index not in used:
                self._rebook_spool(row.id, r.filament_index, self._spool_by_id(r.spool_id), 0.0, row.currency)

    def _settle_spools(self, row: PrintRow, event: Event) -> bool:
        """The end of a multi-colour print: each filament keeps the share printed. Without a
        percent the plastic goes back to every spool (the planned grams stay, without a spool)."""
        rows = self._store.print_spools(row.id)
        if not rows:
            return False
        if event.kind is EventKind.FINISHED:
            return True
        percent = event.state.percent
        known = percent is not None and 0 <= percent <= 100
        for r in rows:
            if r.grams is None:
                continue
            if known:
                grams = round(r.grams * percent / 100, 1)
                spool = self._spool_by_id(r.spool_id)
            else:
                grams, spool = r.grams, None
                log.warning("print %d: ended without a percent, filament %d given back", row.id, r.filament_index)
            self._rebook_spool(row.id, r.filament_index, spool, grams, row.currency)
        return True

    def _spool_by_id(self, spool_id: int | None) -> Spool | None:
        if spool_id is None:
            return None
        return next((s for s in self._store.spools(active_only=False) if s.id == spool_id), None)

    def _fill_snapshot_plate(self, row: PrintRow, job: Job, plate: int) -> None:
        """A snapshot written before the plate was known (``"plate": null``) learns it and its lint. Advisory."""
        try:
            snap = json.loads(row.slice_json) if row.slice_json else None
            if not isinstance(snap, dict) or snap.get("plate") is not None:
                return
            result = json.loads(job.result_json or "null")
            lint = result.get("lint") if isinstance(result, dict) else None
            snap["plate"] = plate
            snap["lint"] = lint.get(str(plate)) if isinstance(lint, dict) else None
            self._store.set_print_fields(row.id, slice_json=json.dumps(snap, ensure_ascii=False))
        except Exception:
            log.exception("print %d: filling the passport snapshot's plate failed", row.id)

    def _settle_job(self, row: PrintRow, event: Event) -> bool:
        """Fix a matched row's booking at its end. True when it was refunded (ask the owner).

        A kit plate learnt only now takes that plate's grams. A print that did not finish
        keeps the share it printed, or, without a percent, nothing: the spool question decides.
        Runs once per row: the caller only gets here for a row it is closing.
        """
        assert row.job_id is not None
        plate = event.state.plate
        if row.plate is None and plate is not None:
            self._repick_spools(row, plate)
        if self._settle_spools(row, event):
            return False
        grams = row.grams
        if row.plate is None and plate is not None:
            job = self._store.job(row.job_id)
            found = _result_plate(job, plate) if job is not None and job.kind == "kit" else None
            if found is not None:
                self._store.set_print_fields(row.id, plate=plate)
                grams = found[0]
                self._fill_snapshot_plate(row, job, plate)
        if event.kind is not EventKind.FINISHED and grams is not None:
            percent = event.state.percent
            if percent is None or not 0 <= percent <= 100:
                rebook_grams(self._store, row.id, None, grams)
                return True
            grams = round(grams * percent / 100, 1)
        if grams != row.grams:
            rebook_grams(self._store, row.id, self._spool_by_id(row.spool_id), grams)
        return False

    def _close(self, event: Event, slot: Slot | None, first_seen: datetime | None) -> int | None:
        row = self._store.print_by_identity(event.identity)
        if row is None:
            # The start was missed (e.g. a stale job identity): record it from the first sight.
            log.warning("no journal row for a %s print, opening one now", event.kind)
            self._open_row(event, first_seen or event.at)
            row = self._store.print_by_identity(event.identity)
            assert row is not None
        if row.ended_at is not None:
            return row.id
        ended = _utc(event.at)
        started = _utc(row.started_at)
        # Printing time: a pause of hours costs no energy worth the name and no wear.
        paused = self._paused_min(row.id, ended)
        minutes = None if event.end_unknown else max((ended - started).total_seconds() / 60 - paused, 0.0)
        self._store.close_print(row.id, str(event.kind), ended, minutes)
        percent = event.state.percent
        if percent is not None and 0 <= percent <= 100 and not event.lost:
            self._store.set_print_fields(row.id, end_percent=float(percent))

        refunded = False
        if event.lost and row.job_id is not None:
            booked = {r.filament_index: r.spool_id for r in self._store.print_spools(row.id)} or {0: row.spool_id}
            self._store.set_meta(f"{LOST_SPOOLS_META}{row.id}", json.dumps(booked))
        if row.job_id is not None:
            try:
                with self._store.transaction():
                    refunded = self._settle_job(row, event)
            except Exception:
                log.exception("settling the grams of a %s job print failed", event.kind)
            row = self._store.print_by_id(row.id) or row
        spool = self._store.slot_spool(*slot) if slot is not None else None
        multi = bool(self._store.print_spools(row.id))
        if spool is not None and row.spool_id is None and not refunded and not multi:
            # Grams given earlier without a spool are deducted from this one now.
            rebook_grams(self._store, row.id, spool, row.grams)
        if row.job_id is None:
            try:
                with self._store.transaction():
                    self.book_plan(row.id)  # a print started elsewhere whose file was read already
            except Exception:
                log.exception("booking the file grams of a %s print failed", event.kind)
        elif not event.lost and not refunded:
            try:
                with self._store.transaction():
                    self._split_feeds(row.id)
            except Exception:
                log.exception("sharing the grams of a %s print between its spools failed", event.kind)
        if minutes is None:
            return row.id  # no duration, so no energy or cost either
        try:
            self._record_power(row.id, started, minutes, spool, slot, event)
        except Exception:
            log.exception("print cost for a %s print failed, recorded without cost", event.kind)
        return row.id

    def _record_power(
        self,
        print_id: int,
        started: datetime,
        minutes: float,
        spool: Spool | None,
        slot: Slot | None,
        event: Event,
    ) -> None:
        material = DEFAULT_MATERIAL
        if spool is not None:
            material = spool.material
        elif slot is not None:
            tray = next((t for t in event.state.trays if (t.ams, t.slot) == slot), None)
            if tray is not None and tray.tray_type:
                material = tray.tray_type
        kwh = print_kwh(minutes, material, self._settings)
        self._store.set_print_fields(print_id, kwh=kwh)  # the energy, even when no cost can be given
        # The entries valid on the local date of the start, as the tariff always was.
        day = started.astimezone(self._tz).date()
        row = self._store.print_by_id(print_id)
        currency = row.currency if row is not None else self._store.currency()[0]
        cost = full_cost(
            None,
            None,  # the plastic is booked with the grams (rebook_grams)
            minutes,
            kwh,
            self._store.tariff_on(day),
            self._store.amortization_on(day),
            currency=currency,
            start=started,
            settings=self._settings,
        )
        if isinstance(cost, CurrencyMismatch):
            log.warning("print %d recorded without cost: %s", print_id, cost.reason)
            return
        assert cost.power is not None
        self._store.set_print_fields(
            print_id,
            cost_power_uah=cost.power.amount,
            cost_amort=cost.amort.amount if cost.amort is not None else None,
        )

    # -- prints started elsewhere ------------------------------------------------

    def set_plan(self, print_id: int, plan: Plan) -> None:
        """Keep what the print's file on the printer says (design 2026-11-29 section 2), and book
        it when the print has ended. Only for a print started elsewhere."""
        row = self._store.print_by_id(print_id)
        if row is None or row.source != "external" or row.job_id is not None:
            return
        with self._store.transaction():
            self._store.set_print_fields(print_id, plan_g=plan.grams, plan_note=plan.note)
            self.book_plan(print_id)

    def book_plan(self, print_id: int) -> None:
        """Book a print started elsewhere once both its plan and its end are known: finished takes
        the plate's grams, failed or cancelled the share printed, no percent nothing. Once only:
        a row that has grams already (booked, or given by the owner) is left alone."""
        row = self._store.print_by_id(print_id)
        if row is None or row.job_id is not None or row.ended_at is None:
            return
        if row.plan_g is None or row.grams is not None:
            return
        if row.outcome == str(EventKind.FINISHED):
            grams = row.plan_g
        elif row.end_percent is not None:
            grams = round(row.plan_g * row.end_percent / 100, 1)
        else:
            return
        rebook_grams(self._store, print_id, self._spool_by_id(row.spool_id), grams)
        self._split_feeds(print_id)

    def book_unseen_finish(self, print_id: int) -> bool:
        """The owner says a print closed as interrupted unseen did finish: book it as a FINISH
        found after a restart is booked. Outcome ``finished``, the plate's grams on the spool
        they were booked to at the start (or the file's grams of a print started
        elsewhere), the plastic's cost. A spool set by hand since is kept. The end time stays unknown, so no duration and no
        power cost. False when the row is gone or still open."""
        row = self._store.print_by_id(print_id)
        if row is None or row.ended_at is None:
            return False
        self._store.close_print(row.id, str(EventKind.FINISHED), row.ended_at, row.actual_min)
        if row.job_id is None:
            self.book_plan(row.id)
            return True
        raw = self._store.get_meta(f"{LOST_SPOOLS_META}{row.id}")
        if raw is not None:
            self._book_again(row, json.loads(raw))
            return True
        job = self._store.job(row.job_id)  # closed before the spools were kept
        match = _job_match(self._store, job, row.plate) if job is not None else None
        if match is not None:
            self._book(row.id, match)
        return True

    def _book_again(self, row: PrintRow, booked: dict[str, int | None]) -> None:
        """The grams given back at the close, taken from the same spools again. The spool in the slot
        by now may be another. One that was not known stays so: the spool question asks."""
        filaments = self._store.print_spools(row.id)
        for r in filaments:
            if r.spool_id is None:
                spool = self._spool_by_id(booked.get(str(r.filament_index)))
                self._rebook_spool(row.id, r.filament_index, spool, r.grams, row.currency)
        if not filaments and row.spool_id is None:
            rebook_grams(self._store, row.id, self._spool_by_id(booked.get("0")), row.grams)

    def cost_line(self, row: PrintRow) -> CostBreakdown | CurrencyMismatch | None:
        """The cost of a closed row as recorded, for the finished message. None: no power cost.

        A row whose cost was refused at the close (an input in another currency) gives the
        refusal, so the message can say why there is no cost.
        """
        if row.kwh is not None and row.cost_power_uah is None and row.actual_min is not None:
            return self._refusal(row)
        if row.kwh is None or row.cost_power_uah is None:
            return None
        currency = row.currency
        day = _utc(row.started_at).astimezone(self._tz).date()
        try:
            two_zone = self._store.tariff_on(day).night_uah is not None
        except LookupError:
            two_zone = False
        spool = self._spool_by_id(row.spool_id)
        if any(r.spool_id != row.spool_id for r in self._store.print_spools(row.id) if r.grams):
            spool = None  # plastic from several spools: no single "g × per kg" line adds up
        plastic = None if row.cost_filament_uah is None else Money(row.cost_filament_uah, currency)
        power = Money(row.cost_power_uah, currency)
        amort = None if row.cost_amort is None else Money(row.cost_amort, currency)
        minutes = row.actual_min
        hours = minutes / 60 if minutes else 0.0
        total = sum(m.amount for m in (plastic, power, amort) if m is not None)
        return CostBreakdown(
            plastic=plastic,
            power=power,
            amort=amort,
            total=Money(total, currency),
            currency=currency,
            grams=row.grams if plastic is not None else None,
            price_per_kg=spool.price_per_kg_uah if plastic is not None and spool is not None else None,
            kwh=row.kwh,
            power_rate=row.cost_power_uah / row.kwh if row.kwh > 0 else None,
            two_zone=two_zone,
            minutes=minutes,
            amort_rate=row.cost_amort / hours if row.cost_amort is not None and hours > 0 else None,
            plastic_note=note_text(row.plan_note) if plastic is None and row.grams is None else None,
        )

    def _refusal(self, row: PrintRow) -> CurrencyMismatch | None:
        """Why a closed row with energy has no power cost, when a currency refused it."""
        started = _utc(row.started_at)
        day = started.astimezone(self._tz).date()
        try:
            cost = full_cost(
                None, None, row.actual_min, row.kwh, self._store.tariff_on(day), self._store.amortization_on(day),
                currency=row.currency, start=started, settings=self._settings,
            )
        except Exception:
            log.exception("print %d: checking why it has no cost failed", row.id)
            return None
        return cost if isinstance(cost, CurrencyMismatch) else None

    # -- presses -------------------------------------------------------------

    def on_press(self, press: Press) -> str | None:
        """Apply a ``fit:``, ``fail:`` or ``spool:`` press. Returns the new message text, or None."""
        kind, sep, rest = press.button_id.partition(":")
        raw_id, sep2, value = rest.partition(":")
        if not sep or not sep2:
            return None
        try:
            print_id = int(raw_id)
        except ValueError:
            return None
        if kind == "fit":
            return self._fit(print_id, value)
        if kind == "fail":
            return self._failure(print_id, value)
        if kind == "spool":
            return self._spool(print_id, value)
        return None

    def _fit(self, print_id: int, value: str) -> str | None:
        if value not in FIT_VALUES:
            return None
        try:
            self._store.set_print_fields(print_id, fit=value)
        except KeyError:
            log.warning("fit press for unknown print %d ignored", print_id)
            return None
        labels = {b.id: b.text for row in post_print_buttons(print_id) for b in row}
        return f"Посадка: {labels[f'fit:{print_id}:{value}']}"

    def _failure(self, print_id: int, value: str) -> str | None:
        if value not in FAILURE_REASONS:
            return None
        try:
            self._store.set_print_fields(print_id, failure=value)
        except KeyError:
            log.warning("failure press for unknown print %d ignored", print_id)
            return None
        labels = {b.id: b.text for row in failure_buttons(print_id) for b in row}
        text = f"Причина: {labels[f'fail:{print_id}:{value}']}"
        if value == "other":
            text += ". Напиши ассистенту, что случилось: он запишет."
        return text

    def _spool(self, print_id: int, value: str) -> str | None:
        row = self._store.print_by_id(print_id)
        if row is None:
            log.warning("spool press for unknown print %d ignored", print_id)
            return None
        filaments = self._store.print_spools(print_id)
        spool: Spool | None = None
        if value != NO_SPOOL:
            try:
                spool_id = int(value)
            except ValueError:
                return None
            spool = next((s for s in self._store.spools(active_only=False) if s.id == spool_id), None)
            if spool is None:
                log.warning("spool press for unknown spool %d ignored", spool_id)
                return None
        if filaments:
            # A multi-colour print: only the filaments the question is about (no spool at the end, or
            # answered before), never the sum: the others were booked at the start and keep their spool.
            key = f"{SPOOL_ANSWER_META}{print_id}"
            answered = _indexes(self._store.get_meta(key)) | {r.filament_index for r in filaments if r.spool_id is None}
            for r in filaments:
                if r.filament_index in answered and r.grams:
                    self._rebook_spool(print_id, r.filament_index, spool, r.grams, row.currency)
            if answered:
                self._store.set_meta(key, ",".join(str(i) for i in sorted(answered)))
        else:
            rebook_grams(self._store, print_id, spool, row.grams)
        if spool is None:
            return "Катушка: не списывать"
        return f"Катушка: {spool_label(spool.brand, spool.material, spool.color_name)}"


def _indexes(text: str | None) -> set[int]:
    """The filament indexes of a ``SPOOL_ANSWER_META`` value."""
    return {int(part) for part in (text or "").split(",") if part.isdigit()}


def match_job(store: Store, state: PrinterState) -> JobMatch | None:
    """The sliced job and plate the print's file name names, or None (an external print).

    ``subtask_name`` is the file name, with or without ``.gcode.3mf`` / ``.3mf``. A part is
    plate 1; a kit's plate is the report's, and must be one the job's current result has.
    """
    name = state.subtask_name or ""
    for suffix in _SLICED_SUFFIXES:
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
            break
    parsed = _SLICED_NAME.fullmatch(name)
    if parsed is None:
        return None
    job = store.job(int(parsed["job"]))
    if (
        job is None
        or job.status in _UNSLICED
        or _KIND_TAGS.get(job.kind) != parsed["tag"]
        or slug(job.name) != parsed["slug"]
    ):
        return None
    return _job_match(store, job, 1 if job.kind == "part" else state.plate)


def _job_match(store: Store, job: Job, plate: int | None) -> JobMatch | None:
    """The job's ``plate`` (None: a kit's unknown plate, booked as plate 1) as a match, None
    when the job's result has no such plate."""
    found = _result_plate(job, plate or 1)
    if found is None:
        return None
    grams, spool_id = found
    try:
        result = json.loads(job.result_json or "null")
    except (ValueError, RecursionError):
        result = None
    slot = _sliced_slot(result.get("slot")) if isinstance(result, dict) else None
    return JobMatch(job.id, plate, grams, _spool_at_start(store, slot, spool_id))


def _sliced_slot(entry: object) -> Slot | None:
    """(AMS unit, slot) a slice result's slot entry names, None without one."""
    if not isinstance(entry, dict):
        return None
    ams, number = entry.get("ams"), entry.get("slot")
    return (ams, number) if type(ams) is int and type(number) is int else None


def _spool_at_start(store: Store, slot: Slot | None, sliced_id: int | None) -> int | None:
    """The spool a print books: the one mapped to its slot now (the pre-flight checked that one),
    else, with the slot empty, the one the job was sliced for."""
    spool = store.slot_spool(*slot) if slot is not None else None
    return spool.id if spool is not None else sliced_id


def _result_plate(job: Job, plate: int) -> tuple[float, int | None] | None:
    """(predicted grams of ``plate``, the job's spool id) from its result, None if absent."""
    try:
        result = json.loads(job.result_json or "null")
    except (ValueError, RecursionError):
        return None
    if not isinstance(result, dict) or not isinstance(result.get("plates"), list):
        return None
    entry = next(
        (
            p
            for p in result["plates"]
            if isinstance(p, dict) and type(p.get("index")) is int and p["index"] == plate
        ),
        None,
    )
    grams = entry.get("grams") if entry is not None else None
    if not isinstance(grams, dict) or not all(_grams_ok(g) for g in grams.values()):
        return None
    slot = result.get("slot")
    spool_id = slot.get("spool_id") if isinstance(slot, dict) else None
    return float(sum(grams.values())), spool_id if type(spool_id) is int else None


def _result_filaments(job: Job, plate: int, store: Store) -> list[tuple[int, float, int | None]] | None:
    """(filament index, grams, spool id) per filament of a multi-colour slice's ``plate``,
    None for a single-colour job (no ``slots`` in its result). The spool is the one in the
    filament's slot now, else the one it was sliced for."""
    try:
        result = json.loads(job.result_json or "null")
    except (ValueError, RecursionError):
        return None
    if not isinstance(result, dict) or not isinstance(result.get("slots"), dict) or not result["slots"]:
        return None
    entry = next(
        (p for p in result.get("plates") or [] if isinstance(p, dict) and p.get("index") == plate), None
    )
    grams = entry.get("grams") if entry is not None else None
    if not isinstance(grams, dict):
        return None
    out = []
    for key, g in sorted(grams.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
        if not (str(key).isdigit() and _grams_ok(g)):
            return None
        slot = result["slots"].get(str(key))
        spool_id = slot.get("spool_id") if isinstance(slot, dict) else None
        sliced_id = spool_id if type(spool_id) is int else None
        out.append((int(key), float(g), _spool_at_start(store, _sliced_slot(slot), sliced_id)))
    return out or None


def _grams_ok(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def rebook_grams(store: Store, print_id: int, spool: Spool | None, grams: float | None) -> None:
    """Point a print at ``spool`` with ``grams`` and move its spool deduction to match."""
    row = store.print_by_id(print_id)
    currency = row.currency if row is not None else store.currency()[0]
    cost = plastic_cost(grams, spool, currency)
    if isinstance(cost, CurrencyMismatch):
        log.warning("print %d: plastic recorded without cost: %s", print_id, cost.reason)
        cost = None
    store.rebook_print_grams(print_id, spool.id if spool else None, grams, cost.amount if cost else None)
