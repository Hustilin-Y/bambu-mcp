from __future__ import annotations

import contextlib
import json
import math
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from bambu_mcp.store.models import (
    PRICE_STATUSES,
    Calibration,
    CalibrationRun,
    FitResult,
    RunJob,
    CONFIRMATION_TTL_S,
    JOB_STATUSES,
    Amortization,
    Confirmation,
    Job,
    OutboxRow,
    Plate,
    PriceCheck,
    PriceLink,
    PriceOffer,
    PrintRow,
    PrintSpool,
    RunningGrams,
    Scan,
    SentRef,
    Spool,
    Tariff,
    Weighing,
)

_SCHEMA = Path(__file__).with_name("schema.sql")
_CONFIRMATION_ID_RE = re.compile(r"[0-9a-f]{32}", re.ASCII)
_SCHEMA_VERSION = 27
# schema.sql is the version-1 schema; each later version is one migration script.
_MIGRATIONS = {
    2: "ALTER TABLE prints ADD COLUMN deducted_spool_id INTEGER REFERENCES spools(id);\n"
    "ALTER TABLE prints ADD COLUMN deducted_g REAL;",
    # Telegram messages waiting to be delivered, oldest first. A snapshot is a flag:
    # the picture is taken at the first attempt, never stored.
    3: "CREATE TABLE outbox (\n"
    "    id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
    "    kind TEXT NOT NULL,\n"
    "    text TEXT NOT NULL,\n"
    "    buttons TEXT,\n"
    "    snapshot INTEGER NOT NULL DEFAULT 0,\n"
    "    dedupe TEXT NOT NULL UNIQUE,\n"
    "    created_at REAL NOT NULL,\n"
    "    attempts INTEGER NOT NULL DEFAULT 0,\n"
    "    next_attempt_at REAL NOT NULL\n"
    ");",
    # Print jobs from CAD Workshop manifests. Their files live in data_dir/jobs/<id>/.
    4: "CREATE TABLE jobs (\n"
    "    id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
    "    name TEXT NOT NULL,\n"
    "    kind TEXT NOT NULL CHECK (kind IN ('part', 'kit')),\n"
    "    manifest_json TEXT NOT NULL,\n"
    "    file_sha256 TEXT NOT NULL,\n"
    "    created_at TEXT NOT NULL,\n"
    "    status TEXT NOT NULL DEFAULT 'new'"
    " CHECK (status IN ('new', 'slicing', 'sliced', 'slice_failed')),\n"
    "    settings_json TEXT,\n"
    "    result_json TEXT,\n"
    "    sliced_file TEXT,\n"
    "    error TEXT\n"
    ");\n"
    "CREATE INDEX jobs_name ON jobs (name);",
    # The sliced job a print was matched to by its file name, and the plate printed.
    5: "ALTER TABLE prints ADD COLUMN job_id INTEGER REFERENCES jobs(id);\n"
    "ALTER TABLE prints ADD COLUMN plate INTEGER;",
    # What load_spool sends to the AMS: the preset's filament_id and nozzle range.
    6: "ALTER TABLE spools ADD COLUMN tray_info_idx TEXT;\n"
    "ALTER TABLE spools ADD COLUMN nozzle_temp_min INTEGER;\n"
    "ALTER TABLE spools ADD COLUMN nozzle_temp_max INTEGER;",
    # The AMS slot the owner chose for a job (1..16 as the owner counts), NULL: by material.
    7: "ALTER TABLE jobs ADD COLUMN slot INTEGER CHECK (slot BETWEEN 1 AND 16);",
    # Telegram buttons that start or stop a print. Single use: a press claims the row.
    8: "CREATE TABLE confirmations (\n"
    "    id TEXT PRIMARY KEY,\n"
    "    kind TEXT NOT NULL CHECK (kind IN ('start', 'stop')),\n"
    "    job_id INTEGER REFERENCES jobs(id),\n"
    "    plate INTEGER,\n"
    "    gate_hash TEXT,\n"
    "    payload_json TEXT NOT NULL,\n"
    "    created_at REAL NOT NULL,\n"
    "    expires_at REAL NOT NULL,\n"
    "    state TEXT NOT NULL DEFAULT 'pending'"
    " CHECK (state IN ('pending', 'used', 'expired', 'cancelled')),\n"
    "    outcome TEXT\n"
    ");",
    # Money: every price, rate and journal row keeps its ISO currency, nothing is converted.
    # The printer's amortization has a history by valid_from, like the tariff.
    9: "ALTER TABLE spools ADD COLUMN currency TEXT NOT NULL DEFAULT 'UAH';\n"
    "ALTER TABLE tariffs ADD COLUMN currency TEXT NOT NULL DEFAULT 'UAH';\n"
    "ALTER TABLE prints ADD COLUMN currency TEXT NOT NULL DEFAULT 'UAH';\n"
    "ALTER TABLE prints ADD COLUMN cost_amort REAL;\n"
    "CREATE TABLE amortization (\n"
    "    valid_from TEXT PRIMARY KEY,\n"
    "    printer_price REAL NOT NULL CHECK (printer_price >= 0),\n"
    "    life_hours REAL NOT NULL CHECK (life_hours > 0),\n"
    "    upkeep_per_hour REAL NOT NULL DEFAULT 0 CHECK (upkeep_per_hour >= 0),\n"
    "    currency TEXT NOT NULL\n"
    ");\n"
    "INSERT OR IGNORE INTO meta (key, value) VALUES"
    " ('currency', 'UAH'), ('currency_symbol', 'грн'), ('country', 'UA');",
    # When a message's buttons stop working (a start or stop confirmation's expiry), NULL: never.
    10: "ALTER TABLE outbox ADD COLUMN expires_at REAL;",
    # The owner's print goal, the chosen evaluation variant (a settings layer) and the
    # evaluated variants, all JSON. NULL: none yet.
    11: "ALTER TABLE jobs ADD COLUMN goal_json TEXT;\n"
    "ALTER TABLE jobs ADD COLUMN variant_json TEXT;\n"
    "ALTER TABLE jobs ADD COLUMN variants_json TEXT;",
    # The owner's explicit settings (their words, ruling R2), kept as their own layer. NULL: none.
    12: "ALTER TABLE jobs ADD COLUMN explicit_json TEXT;",
    # What a queued message is for, and the Telegram message each one became once sent
    # (a confirmation's, a print's control buttons), so the Mini App can press its buttons.
    13: "ALTER TABLE outbox ADD COLUMN ref TEXT;\n"
    "CREATE TABLE sent_refs (\n"
    "    ref TEXT PRIMARY KEY,\n"
    "    message_id TEXT NOT NULL,\n"
    "    text TEXT NOT NULL,\n"
    "    sent_at REAL NOT NULL\n"
    ");",
    # Slot 0 is the external spool (the A1's holder): SQLite can't change a CHECK, so swap the column.
    14: "ALTER TABLE jobs ADD COLUMN slot_any INTEGER CHECK (slot_any BETWEEN 0 AND 16);\n"
    "UPDATE jobs SET slot_any = slot;\n"
    "ALTER TABLE jobs DROP COLUMN slot;\n"
    "ALTER TABLE jobs RENAME COLUMN slot_any TO slot;",
    # Whether each slot held filament at the last report, and since when a slot loaded after
    # being empty waits for the owner to say which spool it is (NULL: no question).
    15: "CREATE TABLE slot_presence (\n"
    "    ams INTEGER NOT NULL,\n"
    "    slot INTEGER NOT NULL,\n"
    "    present INTEGER NOT NULL,\n"
    "    ask_since REAL,\n"
    "    PRIMARY KEY (ams, slot)\n"
    ");",
    # A print started elsewhere: its plate's grams read from the file on the printer (plan_g),
    # or why there are none (plan_note), and the percent it ended at, to book the share printed.
    # keep_buttons: the message goes out with once=false (a snapshot button stays on).
    16: "ALTER TABLE prints ADD COLUMN plan_g REAL;\n"
    "ALTER TABLE prints ADD COLUMN plan_note TEXT;\n"
    "ALTER TABLE prints ADD COLUMN end_percent REAL;\n"
    "ALTER TABLE outbox ADD COLUMN keep_buttons INTEGER NOT NULL DEFAULT 0;",
    # A multi-filament job's slots, {"<filament index>": <slot 1..16>}; NULL: one filament (slot).
    17: "ALTER TABLE jobs ADD COLUMN slots_json TEXT;",
    # A multi-colour print: grams, cost and deduction per filament and its spool. The prints row
    # keeps the totals (grams, cost_filament_uah) and the first filament's spool.
    18: "CREATE TABLE print_spools (\n"
    "    print_id INTEGER NOT NULL REFERENCES prints(id),\n"
    "    filament_index INTEGER NOT NULL,\n"
    "    spool_id INTEGER REFERENCES spools(id),\n"
    "    grams REAL,\n"
    "    cost_uah REAL,\n"
    "    deducted_g REAL,\n"
    "    deducted_spool_id INTEGER REFERENCES spools(id),\n"
    "    PRIMARY KEY (print_id, filament_index)\n"
    ");",
    # A spool's catalogue line, kind, tare and purchase; each weighing (gross, tare, what the
    # book said, the drift); the owner's local layer over the built-in catalogue (JSON per line).
    19: "ALTER TABLE spools ADD COLUMN line_id TEXT;\n"
    "ALTER TABLE spools ADD COLUMN spool_kind TEXT;\n"
    "ALTER TABLE spools ADD COLUMN tare_g REAL;\n"
    "ALTER TABLE spools ADD COLUMN tare_source TEXT;\n"
    "ALTER TABLE spools ADD COLUMN batch TEXT;\n"
    "ALTER TABLE spools ADD COLUMN seller TEXT;\n"
    "ALTER TABLE spools ADD COLUMN bought_on TEXT;\n"
    "CREATE TABLE weighings (\n"
    "    id INTEGER PRIMARY KEY,\n"
    "    spool_id INTEGER NOT NULL REFERENCES spools(id),\n"
    "    at TEXT NOT NULL,\n"
    "    gross_g REAL NOT NULL,\n"
    "    tare_g REAL NOT NULL,\n"
    "    remaining_g REAL NOT NULL,\n"
    "    book_g REAL NOT NULL,\n"
    "    drift_g REAL NOT NULL\n"
    ");\n"
    "CREATE INDEX weighings_spool ON weighings (spool_id, at);\n"
    "CREATE TABLE catalogue_local (\n"
    "    line_id TEXT PRIMARY KEY,\n"
    "    data_json TEXT NOT NULL,\n"
    "    updated_at TEXT NOT NULL\n"
    ");",
    # A spool's colour slug; calibrated filament values per line/colour/batch/spool, per printer,
    # nozzle diameter and type. History is kept: a new record deactivates the previous one.
    20: "ALTER TABLE spools ADD COLUMN colour_slug TEXT;\n"
    "CREATE TABLE calibrations (\n"
    "    id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
    "    line_id TEXT NOT NULL,\n"
    "    scope TEXT NOT NULL CHECK (scope IN ('line','colour','batch','spool')),\n"
    "    scope_key TEXT NOT NULL DEFAULT '',\n"
    "    printer_profile TEXT NOT NULL,\n"
    "    nozzle_diameter TEXT NOT NULL,\n"
    "    nozzle_type TEXT NOT NULL DEFAULT 'standard' CHECK (nozzle_type IN ('standard','high-flow')),\n"
    "    values_json TEXT NOT NULL,\n"
    "    test TEXT NOT NULL,\n"
    "    measured_on TEXT NOT NULL,\n"
    "    notes TEXT,\n"
    "    active INTEGER NOT NULL DEFAULT 1,\n"
    "    created_at TEXT NOT NULL\n"
    ");\n"
    "CREATE INDEX calibrations_line ON calibrations (line_id, active);",
    # Drying and low-stock care: the last drying date (ISO), a per-spool low-stock threshold in grams
    # (0 turns the notice off) and when the low-stock notice was sent (empty until it is).
    21: "ALTER TABLE spools ADD COLUMN last_dried_on TEXT;\n"
    "ALTER TABLE spools ADD COLUMN low_stock_g REAL;\n"
    "ALTER TABLE spools ADD COLUMN low_notified_at TEXT;",
    # Shop prices: the owner's links per catalogue line (and colour), each check's result in minor
    # units, and the per-shop offers of the latest hotline check of a link.
    22: "CREATE TABLE price_links (\n"
    "    id INTEGER PRIMARY KEY,\n"
    "    line_id TEXT NOT NULL,\n"
    "    colour_slug TEXT,\n"
    "    url TEXT NOT NULL UNIQUE,\n"
    "    host TEXT NOT NULL,\n"
    "    net_g INTEGER,\n"
    "    manual INTEGER NOT NULL DEFAULT 0,\n"
    "    added_at TEXT NOT NULL\n"
    ");\n"
    "CREATE TABLE price_checks (\n"
    "    id INTEGER PRIMARY KEY,\n"
    "    link_id INTEGER NOT NULL REFERENCES price_links(id) ON DELETE CASCADE,\n"
    "    checked_at TEXT NOT NULL,\n"
    "    status TEXT NOT NULL,\n"
    "    price_minor INTEGER,\n"
    "    high_minor INTEGER,\n"
    "    currency TEXT,\n"
    "    offers INTEGER,\n"
    "    in_stock INTEGER,\n"
    "    reason TEXT\n"
    ");\n"
    "CREATE INDEX price_checks_link ON price_checks(link_id, checked_at);\n"
    "CREATE TABLE price_offers (\n"
    "    check_id INTEGER REFERENCES price_checks(id) ON DELETE CASCADE,\n"
    "    shop TEXT,\n"
    "    website TEXT,\n"
    "    price_minor INTEGER,\n"
    "    url TEXT,\n"
    "    shipping TEXT\n"
    ");\n"
    "CREATE INDEX price_offers_check ON price_offers(check_id);",
    # Print quality program: scans of reference coupons (the file is `<id>.<ext>` under data/scans) and
    # their analysis, and the print passport's columns on prints: the start flags, the firmware and a snapshot
    # of the printed slice.
    23: "CREATE TABLE scans (\n"
    "    id INTEGER PRIMARY KEY,\n"
    "    print_id INTEGER NOT NULL REFERENCES prints(id),\n"
    "    coupon TEXT NOT NULL,\n"
    "    file TEXT NOT NULL,\n"
    "    sha256 TEXT NOT NULL,\n"
    "    layer_height_mm REAL,\n"
    "    report_json TEXT,\n"
    "    created_at TEXT NOT NULL\n"
    ");\n"
    "CREATE INDEX scans_print ON scans (print_id);\n"
    # The print passport: the print_flags sent with project_file (JSON), the printer firmware at the start
    # and a JSON snapshot of the printed slice.
    "ALTER TABLE prints ADD COLUMN start_flags TEXT;\n"
    "ALTER TABLE prints ADD COLUMN firmware TEXT;\n"
    "ALTER TABLE prints ADD COLUMN slice_json TEXT;",
    # Part compiler: the owner's compiler choices of a job {"roles", "copies", "tower"}, NULL: none made.
    24: "ALTER TABLE jobs ADD COLUMN compile_json TEXT;",
    # Filament KB stage 5B: calibration runs (the recorded plan), the job of each tested value, and the
    # winning clearance of fit coupons per material, nozzle and feature (history kept, one active).
    25: "CREATE TABLE IF NOT EXISTS calibration_runs (\n"
    "    id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
    "    kind TEXT NOT NULL CHECK (kind IN ('temp_tower','retraction','fit')),\n"
    "    line_id TEXT NOT NULL,\n"
    "    spool_id INTEGER NOT NULL,\n"
    "    slot INTEGER NOT NULL,\n"
    "    nozzle_diameter TEXT NOT NULL,\n"
    "    nozzle_type TEXT NOT NULL,\n"
    "    material TEXT NOT NULL,\n"
    "    variable TEXT NOT NULL,\n"
    "    plan_json TEXT NOT NULL,\n"
    "    process TEXT NOT NULL,\n"
    "    status TEXT NOT NULL DEFAULT 'building'"
    " CHECK (status IN ('building','ready','done','cancelled','failed')),\n"
    "    error TEXT,\n"
    "    winner REAL,\n"
    "    calibration_id INTEGER,\n"
    "    fit_id INTEGER,\n"
    "    created_at TEXT NOT NULL,\n"
    "    closed_at TEXT\n"
    ");\n"
    "CREATE INDEX IF NOT EXISTS calibration_runs_status ON calibration_runs (status);\n"
    "CREATE TABLE IF NOT EXISTS calibration_run_jobs (\n"
    "    run_id INTEGER NOT NULL REFERENCES calibration_runs(id),\n"
    "    job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id),\n"
    "    value REAL,\n"
    "    PRIMARY KEY (run_id, job_id)\n"
    ");\n"
    "CREATE TABLE IF NOT EXISTS fit_results (\n"
    "    id INTEGER PRIMARY KEY AUTOINCREMENT,\n"
    "    material TEXT NOT NULL,\n"
    "    nozzle_diameter TEXT NOT NULL,\n"
    "    feature TEXT NOT NULL,\n"
    "    value REAL NOT NULL,\n"
    "    run_id INTEGER REFERENCES calibration_runs(id),\n"
    "    measured_on TEXT NOT NULL,\n"
    "    notes TEXT,\n"
    "    active INTEGER NOT NULL DEFAULT 1,\n"
    "    created_at TEXT NOT NULL\n"
    ");\n"
    "CREATE INDEX IF NOT EXISTS fit_results_key ON fit_results (material, nozzle_diameter, feature, active);",
    # Why a print failed or was cancelled (journal.FAILURE_REASONS), and the owner's words for "other".
    26: "ALTER TABLE prints ADD COLUMN failure TEXT;\n"
    "ALTER TABLE prints ADD COLUMN failure_note TEXT;",
    # When a spool's remaining grams were last weighed or set by the owner: a print that ended before
    # is in that figure already. And the grams of a running print that were on the scale by then.
    27: "CREATE TABLE IF NOT EXISTS spool_counts (\n"
    "    spool_id INTEGER PRIMARY KEY REFERENCES spools(id),\n"
    "    at TEXT NOT NULL\n"
    ");\n"
    "INSERT OR REPLACE INTO spool_counts (spool_id, at)"
    " SELECT spool_id, MAX(at) FROM weighings GROUP BY spool_id;\n"
    "CREATE TABLE IF NOT EXISTS print_counted (\n"
    "    print_id INTEGER NOT NULL REFERENCES prints(id),\n"
    "    filament_index INTEGER NOT NULL,\n"
    "    spool_id INTEGER NOT NULL REFERENCES spools(id),\n"
    "    grams REAL NOT NULL,\n"
    "    PRIMARY KEY (print_id, filament_index, spool_id)\n"
    ");",
}
_SEEN_TTL_S = 30 * 24 * 3600
_SAME_G = 0.05  # a remaining weight this close to the book's is the book's, shown rounded
_DEFAULT_TARIFF = (date(2024, 6, 1), 4.32, None)
DEFAULT_CURRENCY = ("UAH", "грн")
DEFAULT_COUNTRY = "UA"

_SPOOL_FIELDS = frozenset(
    {
        "brand",
        "material",
        "color_name",
        "color_hex",
        "filament_preset",
        "price_uah",
        "net_g",
        "remaining_g",
        "active",
        "tray_info_idx",
        "nozzle_temp_min",
        "nozzle_temp_max",
        "line_id",
        "spool_kind",
        "tare_g",
        "tare_source",
        "batch",
        "seller",
        "bought_on",
        "colour_slug",
        "last_dried_on",
        "low_stock_g",
        "low_notified_at",
    }
)
_PRICE_CHECK_FIELDS = frozenset(
    {"price_minor", "high_minor", "currency", "offers", "in_stock", "reason"}
)
_PRINT_FIELDS = frozenset(
    {
        "spool_id",
        "grams",
        "kwh",
        "cost_filament_uah",
        "cost_power_uah",
        "cost_amort",
        "currency",
        "fit",
        "source",
        "job_id",
        "plate",
        "plan_g",
        "plan_note",
        "end_percent",
        "start_flags",
        "firmware",
        "slice_json",
        "failure",
        "failure_note",
    }
)
_JOB_FIELDS = frozenset({
    "status", "settings_json", "result_json", "sliced_file", "error", "slot",
    "goal_json", "variant_json", "variants_json", "explicit_json", "slots_json", "compile_json",
})


def _norm(identity: tuple) -> tuple[str, str, str]:
    name, task_id, start = (part or "" for part in identity)
    return name, task_id, start


def _spool(row: sqlite3.Row) -> Spool:
    return Spool(
        id=row["id"],
        brand=row["brand"],
        material=row["material"],
        color_name=row["color_name"],
        color_hex=row["color_hex"],
        filament_preset=row["filament_preset"],
        price_uah=row["price_uah"],
        net_g=row["net_g"],
        remaining_g=row["remaining_g"],
        active=bool(row["active"]),
        tray_info_idx=row["tray_info_idx"],
        nozzle_temp_min=row["nozzle_temp_min"],
        nozzle_temp_max=row["nozzle_temp_max"],
        currency=row["currency"],
        line_id=row["line_id"],
        spool_kind=row["spool_kind"],
        tare_g=row["tare_g"],
        tare_source=row["tare_source"],
        batch=row["batch"],
        seller=row["seller"],
        bought_on=row["bought_on"],
        colour_slug=row["colour_slug"],
        last_dried_on=row["last_dried_on"],
        low_stock_g=row["low_stock_g"],
        low_notified_at=row["low_notified_at"],
    )


def _calibration(row: sqlite3.Row) -> Calibration:
    return Calibration(
        id=row["id"],
        line_id=row["line_id"],
        scope=row["scope"],
        scope_key=row["scope_key"],
        printer_profile=row["printer_profile"],
        nozzle_diameter=row["nozzle_diameter"],
        nozzle_type=row["nozzle_type"],
        values=json.loads(row["values_json"]),
        test=row["test"],
        measured_on=date.fromisoformat(row["measured_on"]),
        notes=row["notes"],
        active=bool(row["active"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _run(row: sqlite3.Row) -> CalibrationRun:
    return CalibrationRun(
        id=row["id"],
        kind=row["kind"],
        line_id=row["line_id"],
        spool_id=row["spool_id"],
        slot=row["slot"],
        nozzle_diameter=row["nozzle_diameter"],
        nozzle_type=row["nozzle_type"],
        material=row["material"],
        variable=row["variable"],
        plan=json.loads(row["plan_json"]),
        process=row["process"],
        status=row["status"],
        error=row["error"],
        winner=row["winner"],
        calibration_id=row["calibration_id"],
        fit_id=row["fit_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        closed_at=datetime.fromisoformat(row["closed_at"]) if row["closed_at"] else None,
    )


def _fit(row: sqlite3.Row) -> FitResult:
    return FitResult(
        id=row["id"],
        material=row["material"],
        nozzle_diameter=row["nozzle_diameter"],
        feature=row["feature"],
        value=row["value"],
        run_id=row["run_id"],
        measured_on=date.fromisoformat(row["measured_on"]),
        notes=row["notes"],
        active=bool(row["active"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _scan(row: sqlite3.Row) -> Scan:
    return Scan(
        id=row["id"],
        print_id=row["print_id"],
        coupon=row["coupon"],
        file=row["file"],
        sha256=row["sha256"],
        layer_height_mm=row["layer_height_mm"],
        report_json=row["report_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _weighing(row: sqlite3.Row) -> Weighing:
    return Weighing(
        id=row["id"],
        spool_id=row["spool_id"],
        at=datetime.fromisoformat(row["at"]),
        gross_g=row["gross_g"],
        tare_g=row["tare_g"],
        remaining_g=row["remaining_g"],
        book_g=row["book_g"],
        drift_g=row["drift_g"],
    )


def _price_link(row: sqlite3.Row) -> PriceLink:
    return PriceLink(
        id=row["id"],
        line_id=row["line_id"],
        colour_slug=row["colour_slug"],
        url=row["url"],
        host=row["host"],
        net_g=row["net_g"],
        manual=bool(row["manual"]),
        added_at=datetime.fromisoformat(row["added_at"]),
    )


def _price_check(row: sqlite3.Row) -> PriceCheck:
    in_stock = row["in_stock"]
    return PriceCheck(
        id=row["id"],
        link_id=row["link_id"],
        checked_at=datetime.fromisoformat(row["checked_at"]),
        status=row["status"],
        price_minor=row["price_minor"],
        high_minor=row["high_minor"],
        currency=row["currency"],
        offers=row["offers"],
        in_stock=None if in_stock is None else bool(in_stock),
        reason=row["reason"],
    )


def _utc_iso(at: datetime) -> str:
    """A timestamp as UTC ISO text, so text order is time order. Naive datetimes are refused."""
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError(f"naive datetime {at!r}: pass an aware one")
    return at.astimezone(timezone.utc).isoformat()


def _price_host(url: str) -> str:
    """The shop label of a link: the URL's host name, lower case, without a leading ``www.``."""
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        raise ValueError(f"no host in {url!r}")
    return host.removeprefix("www.")


def _tariff(row: sqlite3.Row) -> Tariff:
    return Tariff(
        date.fromisoformat(row["valid_from"]), row["day_uah"], row["night_uah"], row["currency"]
    )


def _amortization(row: sqlite3.Row) -> Amortization:
    return Amortization(
        valid_from=date.fromisoformat(row["valid_from"]),
        printer_price=row["printer_price"],
        life_hours=row["life_hours"],
        upkeep_per_hour=row["upkeep_per_hour"],
        currency=row["currency"],
    )


def _print(row: sqlite3.Row) -> PrintRow:
    ended = row["ended_at"]
    return PrintRow(
        id=row["id"],
        identity=(row["name"], row["task_id"], row["gcode_start"]),
        source=row["source"],
        started_at=datetime.fromisoformat(row["started_at"]),
        ended_at=datetime.fromisoformat(ended) if ended else None,
        outcome=row["outcome"],
        actual_min=row["actual_min"],
        spool_id=row["spool_id"],
        grams=row["grams"],
        kwh=row["kwh"],
        cost_filament_uah=row["cost_filament_uah"],
        cost_power_uah=row["cost_power_uah"],
        fit=row["fit"],
        deducted_spool_id=row["deducted_spool_id"],
        deducted_g=row["deducted_g"],
        job_id=row["job_id"],
        plate=row["plate"],
        cost_amort=row["cost_amort"],
        currency=row["currency"],
        plan_g=row["plan_g"],
        plan_note=row["plan_note"],
        end_percent=row["end_percent"],
        start_flags=row["start_flags"],
        firmware=row["firmware"],
        slice_json=row["slice_json"],
        # absent in a database stopped at an older migration (tests open those)
        failure=row["failure"] if "failure" in row.keys() else None,
        failure_note=row["failure_note"] if "failure_note" in row.keys() else None,
    )


def _confirmation(row: sqlite3.Row) -> Confirmation:
    return Confirmation(
        id=row["id"],
        kind=row["kind"],
        job_id=row["job_id"],
        plate=row["plate"],
        gate_hash=row["gate_hash"],
        payload_json=row["payload_json"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        state=row["state"],
        outcome=row["outcome"],
    )


def _job(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        name=row["name"],
        kind=row["kind"],
        manifest_json=row["manifest_json"],
        file_sha256=row["file_sha256"],
        created_at=datetime.fromisoformat(row["created_at"]),
        status=row["status"],
        settings_json=row["settings_json"],
        result_json=row["result_json"],
        sliced_file=row["sliced_file"],
        error=row["error"],
        slot=row["slot"],
        goal_json=row["goal_json"],
        variant_json=row["variant_json"],
        variants_json=row["variants_json"],
        explicit_json=row["explicit_json"],
        slots_json=row["slots_json"],
        compile_json=row["compile_json"],
    )


class SchemaTooNew(RuntimeError):
    """The database was migrated by newer code."""


class Store:
    """SQLite store. One connection per thread (asyncio loop + paho thread), WAL mode."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._conns: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            # Each connection is only used by its own thread; close() runs from another one.
            conn = sqlite3.connect(self._path, timeout=10, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
            with self._lock:
                self._conns.append(conn)
        return conn

    @contextlib.contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """A write transaction, or a savepoint inside the thread's open ``transaction()``."""
        conn = self._conn()
        depth = getattr(self._local, "depth", 0)
        if depth == 0:
            with conn:  # commits, or rolls back on an exception
                if not conn.in_transaction:
                    # At once: a deferred one fails with "database is locked", without waiting, when
                    # another thread commits between its first read and its first write.
                    conn.execute("BEGIN IMMEDIATE")
                self._local.depth = 1
                try:
                    yield conn
                finally:
                    self._local.depth = 0
            return
        name = f"sp{depth}"
        conn.execute(f"SAVEPOINT {name}")
        self._local.depth = depth + 1
        try:
            yield conn
        except BaseException:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
            raise
        else:
            conn.execute(f"RELEASE {name}")
        finally:
            self._local.depth = depth

    def transaction(self) -> contextlib.AbstractContextManager[sqlite3.Connection]:
        """Group several store calls into one atomic write. Nested calls are savepoints.

        Synchronous code only: never hold it across an ``await``, since other tasks on
        the same thread share the connection.
        """
        return self._tx()

    def close(self) -> None:
        """Close every connection. Call when no other thread is using the store."""
        with self._lock:
            conns, self._conns = self._conns, []
        for conn in conns:
            conn.close()
        self._local = threading.local()

    # -- schema ---------------------------------------------------------

    def migrate(self) -> None:
        """Bring the database to this code's schema, a copy of the old file kept beside it. Refuses one
        that newer code has migrated: this code would misread it, or write what the newer misreads."""
        conn = self._conn()
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > _SCHEMA_VERSION:
            raise SchemaTooNew(
                f"{self._path.name} has schema v{version}, this code knows up to v{_SCHEMA_VERSION}: "
                f"run the newer code, or restore the copy it left ({self._path.name}.before-v{version})"
            )
        if 1 <= version < _SCHEMA_VERSION:
            conn.commit()  # a copy never ends over this connection's own open write
            self._back_up(conn, self._path.with_name(f"{self._path.name}.before-v{_SCHEMA_VERSION}"))
        if version < 1:
            conn.executescript(
                "BEGIN;\n" + _SCHEMA.read_text(encoding="utf-8") + "\nPRAGMA user_version = 1;\nCOMMIT;"
            )
            version = 1
        for target in range(version + 1, _SCHEMA_VERSION + 1):
            conn.executescript(
                f"BEGIN;\n{_MIGRATIONS[target]}\nPRAGMA user_version = {target};\nCOMMIT;"
            )
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO tariffs (valid_from, day_uah, night_uah) VALUES (?, ?, ?)",
                (_DEFAULT_TARIFF[0].isoformat(), _DEFAULT_TARIFF[1], _DEFAULT_TARIFF[2]),
            )
            conn.execute("DELETE FROM seen WHERE seen_at < ?", (time.time() - _SEEN_TTL_S,))

    @staticmethod
    def _back_up(conn: sqlite3.Connection, dest: Path) -> None:
        """A whole copy at ``dest`` (WAL included), for the owner's eyes only like the database."""
        part = dest.with_name(dest.name + ".part")
        part.unlink(missing_ok=True)
        part.touch(mode=0o600)
        with contextlib.closing(sqlite3.connect(part)) as copy:
            conn.backup(copy)
        part.replace(dest)

    # -- dedupe keys (SeenStore) ------------------------------------------

    def seen_contains(self, key: str) -> bool:
        row = self._conn().execute("SELECT 1 FROM seen WHERE key = ?", (key,)).fetchone()
        return row is not None

    def seen_add(self, key: str) -> None:
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO seen (key, seen_at) VALUES (?, ?)", (key, time.time()))

    # -- meta ------------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        row = self._conn().execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # -- currency and country --------------------------------------------

    def currency(self) -> tuple[str, str]:
        """The current ISO currency code and its symbol. New prices and rates are in it."""
        return (
            self.get_meta("currency") or DEFAULT_CURRENCY[0],
            self.get_meta("currency_symbol") or DEFAULT_CURRENCY[1],
        )

    def set_currency(self, code: str, symbol: str) -> None:
        with self._tx():
            self.set_meta("currency", code)
            self.set_meta("currency_symbol", symbol)

    def country(self) -> str:
        """ISO country code: the default timezone and whether the tariff reminder runs."""
        return self.get_meta("country") or DEFAULT_COUNTRY

    def set_country(self, code: str) -> None:
        self.set_meta("country", code)

    # -- spools ----------------------------------------------------------

    def add_spool(
        self,
        brand: str,
        material: str,
        color_name: str,
        color_hex: str,
        filament_preset: str | None,
        price_uah: float,
        net_g: float,
        *,
        tray_info_idx: str | None = None,
        nozzle_temp_min: int | None = None,
        nozzle_temp_max: int | None = None,
        line_id: str | None = None,
        spool_kind: str | None = None,
        tare_g: float | None = None,
        tare_source: str | None = None,
        batch: str | None = None,
        seller: str | None = None,
        bought_on: str | None = None,
        colour_slug: str | None = None,
    ) -> int:
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO spools (brand, material, color_name, color_hex, filament_preset,"
                " price_uah, net_g, remaining_g, tray_info_idx, nozzle_temp_min, nozzle_temp_max,"
                " currency, line_id, spool_kind, tare_g, tare_source, batch, seller, bought_on, colour_slug)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    brand,
                    material,
                    color_name,
                    color_hex,
                    filament_preset,
                    price_uah,
                    net_g,
                    net_g,
                    tray_info_idx,
                    nozzle_temp_min,
                    nozzle_temp_max,
                    self.currency()[0],
                    line_id,
                    spool_kind,
                    tare_g,
                    tare_source,
                    batch,
                    seller,
                    bought_on,
                    colour_slug,
                ),
            )
            return int(cur.lastrowid)

    def update_spool(self, id: int, **fields: Any) -> None:
        unknown = set(fields) - _SPOOL_FIELDS
        if unknown:
            raise ValueError(f"unknown spool fields: {sorted(unknown)}")
        if not fields:
            return
        if "active" in fields:
            fields["active"] = int(bool(fields["active"]))
        if "price_uah" in fields:  # a new price is in the current currency
            fields["currency"] = self.currency()[0]
        assignments = ", ".join(f"{name} = ?" for name in fields)
        with self._tx() as conn:
            before = conn.execute("SELECT remaining_g FROM spools WHERE id = ?", (id,)).fetchone()
            if before is None:
                raise KeyError(f"no spool {id}")
            conn.execute(f"UPDATE spools SET {assignments} WHERE id = ?", (*fields.values(), id))
            if "remaining_g" in fields and abs(fields["remaining_g"] - before["remaining_g"]) > _SAME_G:
                self._count_spool(conn, id, datetime.now(UTC))

    def mark_dried(self, spool_ids: Iterable[int], on: date) -> None:
        """Record the drying date of the given spools in one transaction."""
        rows = [(on.isoformat(), int(i)) for i in spool_ids]
        with self._tx() as conn:
            conn.executemany("UPDATE spools SET last_dried_on = ? WHERE id = ?", rows)

    def spools(self, active_only: bool = True) -> list[Spool]:
        sql = "SELECT * FROM spools" + (" WHERE active = 1" if active_only else "") + " ORDER BY id"
        return [_spool(r) for r in self._conn().execute(sql)]

    def adjust_spool(self, id: int, used_g: float) -> None:
        """Subtract used grams from the remaining weight (floored at 0)."""
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE spools SET remaining_g = MAX(remaining_g - ?, 0) WHERE id = ?", (used_g, id)
            )
            if cur.rowcount == 0:
                raise KeyError(f"no spool {id}")

    def set_spool_weight(self, id: int, remaining_g: float) -> None:
        with self._tx() as conn:
            self.update_spool(id, remaining_g=remaining_g)
            self._count_spool(conn, id, datetime.now(UTC))

    @staticmethod
    def _count_spool(conn: sqlite3.Connection, spool_id: int, at: datetime) -> None:
        """The spool's remaining grams are a measured or stated figure of ``at``."""
        conn.execute("INSERT OR REPLACE INTO spool_counts (spool_id, at) VALUES (?, ?)", (spool_id, at.isoformat()))

    # -- weighings and the local catalogue layer --------------------------

    def running_grams(self, spool_id: int) -> list[RunningGrams]:
        """What the prints still open take from the spool, a multi-colour print per filament. A print
        started elsewhere is booked at its end, to a spool not known yet: it may be this one."""
        rows = self._conn().execute(
            "SELECT id, 0 AS filament_index, COALESCE(grams, plan_g) AS g, deducted_spool_id IS NOT NULL AS booked"
            " FROM prints WHERE ended_at IS NULL AND COALESCE(grams, plan_g) IS NOT NULL"
            " AND (deducted_spool_id = ? OR (deducted_spool_id IS NULL AND job_id IS NULL))"
            " UNION ALL SELECT s.print_id, s.filament_index, s.grams, 1 FROM print_spools s"
            " JOIN prints p ON p.id = s.print_id WHERE p.ended_at IS NULL AND s.deducted_spool_id = ?",
            (spool_id, spool_id),
        )
        return [RunningGrams(r["id"], r["filament_index"], r["g"], bool(r["booked"])) for r in rows]

    def add_weighing(
        self, spool_id: int, at: datetime, gross_g: float, tare_g: float, remaining_g: float, book_g: float,
        running: Sequence[tuple[RunningGrams, float]] = (),
    ) -> Weighing:
        """Record a weighing and set the spool's remaining grams to it; drift is weighed minus booked.

        ``running``: the open prints on the spool, each with the grams it had printed by now. Those
        are on the scale. The rest of a print booked at its start stays deducted from the spool."""
        drift = remaining_g - book_g
        with self._tx() as conn:
            left = remaining_g
            for use, printed in running:
                conn.execute(
                    "INSERT OR REPLACE INTO print_counted (print_id, filament_index, spool_id, grams)"
                    " VALUES (?, ?, ?, ?)",
                    (use.print_id, use.filament_index, spool_id, printed),
                )
                if not use.booked:
                    continue
                rest = min(max(use.grams - printed, 0.0), max(left, 0.0))
                left -= rest
                if use.filament_index:
                    conn.execute(
                        "UPDATE print_spools SET deducted_g = ? WHERE print_id = ? AND filament_index = ?",
                        (rest, use.print_id, use.filament_index),
                    )
                else:
                    conn.execute("UPDATE prints SET deducted_g = ? WHERE id = ?", (rest, use.print_id))
            cur = conn.execute("UPDATE spools SET remaining_g = ? WHERE id = ?", (left, spool_id))
            if cur.rowcount == 0:
                raise KeyError(f"no spool {spool_id}")
            self._count_spool(conn, spool_id, at)
            cur = conn.execute(
                "INSERT INTO weighings (spool_id, at, gross_g, tare_g, remaining_g, book_g, drift_g)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (spool_id, at.isoformat(), gross_g, tare_g, remaining_g, book_g, drift),
            )
            return Weighing(int(cur.lastrowid), spool_id, at, gross_g, tare_g, remaining_g, book_g, drift)

    def weighings(self, spool_id: int, limit: int = 20) -> list[Weighing]:
        """The spool's weighings, newest first."""
        rows = self._conn().execute(
            "SELECT * FROM weighings WHERE spool_id = ? ORDER BY at DESC, id DESC LIMIT ?", (spool_id, limit)
        )
        return [_weighing(r) for r in rows]

    # -- calibrations ------------------------------------------------------

    _CAL_KEY = (
        "line_id = ? AND scope = ? AND scope_key = ? AND printer_profile = ?"
        " AND nozzle_diameter = ? AND nozzle_type = ?"
    )

    def add_calibration(
        self,
        line_id: str,
        scope: str,
        scope_key: str,
        printer_profile: str,
        nozzle_diameter: str,
        nozzle_type: str,
        values: dict[str, float | int],
        test: str,
        measured_on: date,
        notes: str | None,
        now: datetime,
    ) -> Calibration:
        """Store a calibration as the active one of its key; the previous active one is kept inactive."""
        key = (line_id, scope, scope_key, printer_profile, nozzle_diameter, nozzle_type)
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO calibrations (line_id, scope, scope_key, printer_profile, nozzle_diameter,"
                " nozzle_type, values_json, test, measured_on, notes, active, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (*key, json.dumps(values), test, measured_on.isoformat(), notes, now.isoformat()),
            )
            new_id = int(cur.lastrowid)
            conn.execute(f"UPDATE calibrations SET active = 0 WHERE {self._CAL_KEY} AND active = 1", key)
            conn.execute("UPDATE calibrations SET active = 1 WHERE id = ?", (new_id,))
            return _calibration(conn.execute("SELECT * FROM calibrations WHERE id = ?", (new_id,)).fetchone())

    def calibrations(self, line_id: str | None = None, active_only: bool = True) -> list[Calibration]:
        """Calibrations, newest first, optionally of one line and only the active ones."""
        where = []
        args: list[Any] = []
        if line_id is not None:
            where.append("line_id = ?")
            args.append(line_id)
        if active_only:
            where.append("active = 1")
        sql = "SELECT * FROM calibrations" + (" WHERE " + " AND ".join(where) if where else "")
        rows = self._conn().execute(sql + " ORDER BY created_at DESC, id DESC", args)
        return [_calibration(r) for r in rows]

    # -- calibration runs (filament KB stage 5B) -----------------------------

    _OPEN_RUN = ("building", "ready")
    _CLOSED_RUN = ("done", "cancelled", "failed")

    def add_run(
        self,
        *,
        kind: str,
        line_id: str,
        spool_id: int,
        slot: int,
        nozzle_diameter: str,
        nozzle_type: str,
        material: str,
        variable: str,
        plan: Mapping[str, Any],
        process: str,
        now: datetime,
    ) -> CalibrationRun:
        """A new run in status ``building``."""
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO calibration_runs (kind, line_id, spool_id, slot, nozzle_diameter, nozzle_type,"
                " material, variable, plan_json, process, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, line_id, spool_id, slot, nozzle_diameter, nozzle_type, material, variable,
                 json.dumps(dict(plan)), process, now.isoformat()),
            )
            return _run(conn.execute("SELECT * FROM calibration_runs WHERE id = ?", (cur.lastrowid,)).fetchone())

    def run(self, run_id: int) -> CalibrationRun | None:
        row = self._conn().execute("SELECT * FROM calibration_runs WHERE id = ?", (run_id,)).fetchone()
        return _run(row) if row else None

    def runs(self, limit: int = 20, open_only: bool = False) -> list[CalibrationRun]:
        """Runs, newest first."""
        where = " WHERE status IN ('building', 'ready')" if open_only else ""
        rows = self._conn().execute(f"SELECT * FROM calibration_runs{where} ORDER BY id DESC LIMIT ?", (limit,))
        return [_run(r) for r in rows]

    def set_run_status(
        self,
        run_id: int,
        status: str,
        *,
        now: datetime,
        error: str | None = None,
        only_from: Collection[str] | None = None,
    ) -> bool:
        """Move a run to ``status`` (a closing one sets ``closed_at``). With ``only_from`` only a run in
        one of those statuses moves. True when it moved."""
        closed = now.isoformat() if status in self._CLOSED_RUN else None
        sql = "UPDATE calibration_runs SET status = ?, error = ?, closed_at = ? WHERE id = ?"
        args: list[Any] = [status, error, closed, run_id]
        if only_from is not None:
            sql += f" AND status IN ({', '.join('?' * len(only_from))})"
            args += list(only_from)
        with self._tx() as conn:
            return conn.execute(sql, args).rowcount == 1

    def fail_runs(self, status: str, error: str, now: datetime) -> list[int]:
        """Fail every run in ``status`` (a service start: builds interrupted by the stop). Their ids."""
        with self._tx() as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM calibration_runs WHERE status = ?", (status,))]
            conn.execute(
                "UPDATE calibration_runs SET status = 'failed', error = ?, closed_at = ? WHERE status = ?",
                (error, now.isoformat(), status),
            )
            return ids

    def add_run_job(self, run_id: int, job_id: int, value: float | None) -> None:
        with self._tx() as conn:
            conn.execute("INSERT INTO calibration_run_jobs (run_id, job_id, value) VALUES (?, ?, ?)",
                         (run_id, job_id, value))

    def run_jobs(self, run_id: int) -> list[RunJob]:
        rows = self._conn().execute(
            "SELECT * FROM calibration_run_jobs WHERE run_id = ? ORDER BY job_id", (run_id,))
        return [RunJob(r["run_id"], r["job_id"], r["value"]) for r in rows]

    def set_run_material(self, run_id: int, material: str) -> None:
        """The run's material as the PC matched it (a fit coupon's printer.toml key)."""
        with self._tx() as conn:
            conn.execute("UPDATE calibration_runs SET material = ? WHERE id = ?", (material, run_id))

    def run_for_job(self, job_id: int) -> tuple[CalibrationRun, float | None] | None:
        """The run a job belongs to and the value it tests, None for a job of no run."""
        row = self._conn().execute(
            "SELECT r.*, j.value AS job_value FROM calibration_run_jobs j"
            " JOIN calibration_runs r ON r.id = j.run_id WHERE j.job_id = ?", (job_id,)).fetchone()
        return (_run(row), row["job_value"]) if row else None

    def _ready_run(self, conn: sqlite3.Connection, run_id: int) -> CalibrationRun:
        row = conn.execute("SELECT * FROM calibration_runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"no calibration run {run_id}")
        run = _run(row)
        if run.status != "ready":
            raise ValueError(f"run {run_id} is {run.status}, only a ready run can be closed")
        return run

    def close_run_with_calibration(
        self, run_id: int, winner: float, calibration: Mapping[str, Any], notes: str | None,
        measured_on: date, now: datetime,
    ) -> Calibration:
        """In one transaction: the winner's calibration (``add_calibration`` fields) and the run done."""
        with self._tx() as conn:
            self._ready_run(conn, run_id)
            cal = self.add_calibration(**calibration, measured_on=measured_on, notes=notes, now=now)
            conn.execute(
                "UPDATE calibration_runs SET status = 'done', winner = ?, calibration_id = ?, closed_at = ?"
                " WHERE id = ?", (winner, cal.id, now.isoformat(), run_id))
            return cal

    def close_run_with_fit(
        self, run_id: int, winner: float, measured_on: date, notes: str | None, now: datetime
    ) -> FitResult:
        """In one transaction: the fit result of the run's material, nozzle and feature (the previous
        active one of that key turns inactive) and the run done."""
        with self._tx() as conn:
            run = self._ready_run(conn, run_id)
            feature = str(run.plan.get("feature") or "")
            key = (run.material, run.nozzle_diameter, feature)
            conn.execute(
                "UPDATE fit_results SET active = 0 WHERE material = ? COLLATE NOCASE AND nozzle_diameter = ? AND feature = ?"
                " AND active = 1", key)
            cur = conn.execute(
                "INSERT INTO fit_results (material, nozzle_diameter, feature, value, run_id, measured_on, notes,"
                " active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
                (*key, winner, run_id, measured_on.isoformat(), notes, now.isoformat()))
            fit_id = int(cur.lastrowid)
            conn.execute(
                "UPDATE calibration_runs SET status = 'done', winner = ?, fit_id = ?, closed_at = ? WHERE id = ?",
                (winner, fit_id, now.isoformat(), run_id))
            return _fit(conn.execute("SELECT * FROM fit_results WHERE id = ?", (fit_id,)).fetchone())

    def fit_results(self, material: str | None = None, active_only: bool = True) -> list[FitResult]:
        """Fit results, newest first, of one material (case-insensitive) and only the active ones."""
        where, args = [], []
        if material is not None:
            where.append("material = ? COLLATE NOCASE")
            args.append(material)
        if active_only:
            where.append("active = 1")
        sql = "SELECT * FROM fit_results" + (" WHERE " + " AND ".join(where) if where else "")
        return [_fit(r) for r in self._conn().execute(sql + " ORDER BY id DESC", args)]

    def set_calibration_active(self, id: int, active: bool) -> None:
        """Switch a calibration on or off. Switching one on switches off the active one of its key."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM calibrations WHERE id = ?", (id,)).fetchone()
            if row is None:
                raise KeyError(f"no calibration {id}")
            if active:
                key = tuple(row[c] for c in (
                    "line_id", "scope", "scope_key", "printer_profile", "nozzle_diameter", "nozzle_type"))
                conn.execute(
                    f"UPDATE calibrations SET active = 0 WHERE {self._CAL_KEY} AND active = 1 AND id != ?",
                    (*key, id),
                )
            conn.execute("UPDATE calibrations SET active = ? WHERE id = ?", (int(active), id))

    def local_lines(self) -> dict[str, dict]:
        """The owner's local catalogue entries: line id -> the keys they set."""
        rows = self._conn().execute("SELECT line_id, data_json FROM catalogue_local ORDER BY line_id")
        return {r["line_id"]: json.loads(r["data_json"]) for r in rows}

    def delete_local_line(self, line_id: str) -> bool:
        """Remove a line's local entry. False when it had none."""
        with self._tx() as conn:
            cur = conn.execute("DELETE FROM catalogue_local WHERE line_id = ?", (line_id,))
            return cur.rowcount > 0

    def put_local_line(self, line_id: str, data: dict) -> None:
        """Set a line's local entry, replacing the previous one. Validated when merged, not here."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO catalogue_local (line_id, data_json, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(line_id) DO UPDATE SET data_json = excluded.data_json,"
                " updated_at = excluded.updated_at",
                (line_id, json.dumps(data, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
            )

    # -- shop prices -------------------------------------------------------

    def add_price_link(
        self,
        line_id: str,
        url: str,
        *,
        colour_slug: str | None = None,
        net_g: int | None = None,
        manual: bool = False,
        now: datetime | None = None,
    ) -> PriceLink:
        """Add a shop link to a catalogue line (any colour when ``colour_slug`` is None).

        The URL is stored as given and must be unique (``sqlite3.IntegrityError`` otherwise).
        The caller validates it (``prices.fetch.check_url``) before it gets here.
        """
        host = _price_host(url)
        added = _utc_iso(now or datetime.now(timezone.utc))
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO price_links (line_id, colour_slug, url, host, net_g, manual, added_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (line_id, colour_slug, url, host, net_g, int(manual), added),
            )
            row = conn.execute("SELECT * FROM price_links WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _price_link(row)

    def price_link(self, id: int) -> PriceLink | None:
        row = self._conn().execute("SELECT * FROM price_links WHERE id = ?", (id,)).fetchone()
        return _price_link(row) if row else None

    def price_links(self, line_id: str | None = None) -> list[PriceLink]:
        """Price links, oldest first, optionally of one line."""
        if line_id is None:
            rows = self._conn().execute("SELECT * FROM price_links ORDER BY id")
        else:
            rows = self._conn().execute("SELECT * FROM price_links WHERE line_id = ? ORDER BY id", (line_id,))
        return [_price_link(r) for r in rows]

    def delete_price_link(self, id: int) -> bool:
        """Remove a link with its checks and offers. False when there was no such link."""
        with self._tx() as conn:
            check_ids = "SELECT id FROM price_checks WHERE link_id = ?"
            conn.execute(f"DELETE FROM price_offers WHERE check_id IN ({check_ids})", (id,))
            conn.execute("DELETE FROM price_checks WHERE link_id = ?", (id,))
            return conn.execute("DELETE FROM price_links WHERE id = ?", (id,)).rowcount > 0

    def add_price_check(
        self, link_id: int, *, status: str, checked_at: datetime | None = None, **fields: Any
    ) -> PriceCheck:
        """Record one check of a link. ``fields``: price_minor, high_minor, currency, offers,
        in_stock, reason. Prices are integers in minor units (kopecks)."""
        if status not in PRICE_STATUSES:
            raise ValueError(f"unknown price status {status!r}")
        bad = set(fields) - _PRICE_CHECK_FIELDS
        if bad:
            raise ValueError(f"unknown price check fields: {sorted(bad)}")
        for key in ("price_minor", "high_minor", "offers"):
            value = fields.get(key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise TypeError(f"{key} must be an int, got {value!r}")
        if fields.get("in_stock") is not None:
            fields["in_stock"] = int(bool(fields["in_stock"]))
        at = _utc_iso(checked_at or datetime.now(timezone.utc))
        cols = ["link_id", "checked_at", "status", *fields]
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM price_links WHERE id = ?", (link_id,)).fetchone() is None:
                raise KeyError(f"no price link {link_id}")
            cur = conn.execute(
                f"INSERT INTO price_checks ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                (link_id, at, status, *fields.values()),
            )
            row = conn.execute("SELECT * FROM price_checks WHERE id = ?", (cur.lastrowid,)).fetchone()
            return _price_check(row)

    def price_checks(self, link_id: int, since: datetime | None = None) -> list[PriceCheck]:
        """A link's checks, oldest first, optionally only those at or after ``since``."""
        sql = "SELECT * FROM price_checks WHERE link_id = ?"
        args: list[Any] = [link_id]
        if since is not None:
            sql += " AND checked_at >= ?"
            args.append(_utc_iso(since))
        rows = self._conn().execute(sql + " ORDER BY checked_at, id", args)
        return [_price_check(r) for r in rows]

    def last_price_check(self, link_id: int) -> PriceCheck | None:
        row = self._conn().execute(
            "SELECT * FROM price_checks WHERE link_id = ? ORDER BY checked_at DESC, id DESC LIMIT 1",
            (link_id,),
        ).fetchone()
        return _price_check(row) if row else None

    def prune_price_checks(self, before: datetime) -> int:
        """Delete checks older than ``before`` (and their offers). Returns how many checks went."""
        with self._tx() as conn:
            cutoff = _utc_iso(before)
            old = "SELECT id FROM price_checks WHERE checked_at < ?"
            conn.execute(f"DELETE FROM price_offers WHERE check_id IN ({old})", (cutoff,))
            return conn.execute("DELETE FROM price_checks WHERE checked_at < ?", (cutoff,)).rowcount

    def replace_price_offers(self, check_id: int, offers: Iterable[PriceOffer]) -> list[PriceOffer]:
        """Store the per-shop offers of a check. Offers of the link's earlier checks are deleted:
        only the latest list is kept, the history stays in ``price_checks``."""
        offers = list(offers)
        with self._tx() as conn:
            row = conn.execute("SELECT link_id FROM price_checks WHERE id = ?", (check_id,)).fetchone()
            if row is None:
                raise KeyError(f"no price check {check_id}")
            conn.execute(
                "DELETE FROM price_offers WHERE check_id IN (SELECT id FROM price_checks WHERE link_id = ?)",
                (row["link_id"],),
            )
            conn.executemany(
                "INSERT INTO price_offers (check_id, shop, website, price_minor, url, shipping)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                [(check_id, o.shop, o.website, o.price_minor, o.url, o.shipping) for o in offers],
            )
        return self.price_offers(check_id)

    def price_offers(self, check_id: int) -> list[PriceOffer]:
        """A check's per-shop offers, cheapest first."""
        rows = self._conn().execute(
            "SELECT * FROM price_offers WHERE check_id = ? ORDER BY price_minor, rowid", (check_id,)
        )
        return [PriceOffer(r["shop"], r["website"], r["price_minor"], r["url"], r["shipping"]) for r in rows]

    # -- AMS slots -------------------------------------------------------

    def map_slot(self, ams: int, slot: int, spool_id: int | None) -> None:
        """Map an AMS slot to a spool, replacing any previous mapping. None clears the slot."""
        with self._tx() as conn:
            if spool_id is None:
                conn.execute("DELETE FROM slots WHERE ams = ? AND slot = ?", (ams, slot))
            else:
                conn.execute(
                    "INSERT INTO slots (ams, slot, spool_id) VALUES (?, ?, ?) "
                    "ON CONFLICT(ams, slot) DO UPDATE SET spool_id = excluded.spool_id",
                    (ams, slot, spool_id),
                )

    def slot_spool(self, ams: int, slot: int) -> Spool | None:
        row = (
            self._conn()
            .execute(
                "SELECT s.* FROM slots m JOIN spools s ON s.id = m.spool_id"
                " WHERE m.ams = ? AND m.slot = ?",
                (ams, slot),
            )
            .fetchone()
        )
        return _spool(row) if row else None

    def place_spool(self, ams: int, slot: int, spool_id: int | None) -> None:
        """Put a spool into a slot and out of every other one (a spool sits in one place), or empty
        the slot with None. Either answers the slot's question."""
        with self._tx() as conn:
            if spool_id is not None:
                conn.execute("DELETE FROM slots WHERE spool_id = ? AND NOT (ams = ? AND slot = ?)",
                             (spool_id, ams, slot))
            self.map_slot(ams, slot, spool_id)
            self.answer_slot(ams, slot)

    def spool_slots(self, spool_id: int) -> list[tuple[int, int]]:
        rows = self._conn().execute(
            "SELECT ams, slot FROM slots WHERE spool_id = ? ORDER BY ams, slot", (spool_id,))
        return [(r["ams"], r["slot"]) for r in rows]

    def all_slot_mappings(self) -> dict[int, list[tuple[int, int]]]:
        """Spool id -> the slots it is mapped to, in slot order."""
        out: dict[int, list[tuple[int, int]]] = {}
        for r in self._conn().execute("SELECT ams, slot, spool_id FROM slots ORDER BY ams, slot"):
            out.setdefault(r["spool_id"], []).append((r["ams"], r["slot"]))
        return out

    def retire_spool(self, spool_id: int) -> None:
        """active = 0 and out of every slot, together."""
        with self._tx() as conn:
            self.update_spool(spool_id, active=False)
            conn.execute("DELETE FROM slots WHERE spool_id = ?", (spool_id,))

    # -- slot presence (design 2026-11-28, 16.5a) ---------------------------

    def record_presence(self, ams: int, slot: int, present: bool, now: float) -> bool:
        """Store whether a slot holds filament. True only when it was empty and now is loaded: the
        slot then asks which spool it is. Emptied: the question goes. A first record only records."""
        with self._tx() as conn:
            row = conn.execute("SELECT present FROM slot_presence WHERE ams = ? AND slot = ?",
                               (ams, slot)).fetchone()
            inserted = row is not None and not row["present"] and present
            if row is None:
                conn.execute("INSERT INTO slot_presence (ams, slot, present) VALUES (?, ?, ?)",
                             (ams, slot, int(present)))
            elif inserted:
                conn.execute("UPDATE slot_presence SET present = 1, ask_since = ? WHERE ams = ? AND slot = ?",
                             (now, ams, slot))
            elif bool(row["present"]) != present:
                conn.execute("UPDATE slot_presence SET present = ?, ask_since = NULL WHERE ams = ? AND slot = ?",
                             (int(present), ams, slot))
            return inserted

    def slot_questions(self) -> dict[tuple[int, int], float]:
        rows = self._conn().execute("SELECT ams, slot, ask_since FROM slot_presence WHERE ask_since IS NOT NULL")
        return {(r["ams"], r["slot"]): r["ask_since"] for r in rows}

    def answer_slot(self, ams: int, slot: int) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE slot_presence SET ask_since = NULL WHERE ams = ? AND slot = ?", (ams, slot))

    # -- plates ----------------------------------------------------------

    def add_plate(self, name: str, bed_type: str) -> int:
        with self._tx() as conn:
            cur = conn.execute("INSERT INTO plates (name, bed_type) VALUES (?, ?)", (name, bed_type))
            return int(cur.lastrowid)

    def plates(self) -> list[Plate]:
        rows = self._conn().execute("SELECT * FROM plates ORDER BY id")
        return [Plate(r["id"], r["name"], r["bed_type"], bool(r["is_default"])) for r in rows]

    def set_default_plate(self, id: int) -> None:
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM plates WHERE id = ?", (id,)).fetchone() is None:
                raise KeyError(f"no plate {id}")
            conn.execute("UPDATE plates SET is_default = (id = ?)", (id,))

    # -- tariffs ---------------------------------------------------------

    def add_tariff(self, valid_from: date, day_uah: float, night_uah: float | None) -> None:
        """Rates in the current currency."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO tariffs (valid_from, day_uah, night_uah, currency) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(valid_from) DO UPDATE SET day_uah = excluded.day_uah,"
                " night_uah = excluded.night_uah, currency = excluded.currency",
                (valid_from.isoformat(), day_uah, night_uah, self.currency()[0]),
            )

    def tariff_on(self, d: date) -> Tariff:
        row = (
            self._conn()
            .execute(
                "SELECT * FROM tariffs WHERE valid_from <= ? ORDER BY valid_from DESC LIMIT 1",
                (d.isoformat(),),
            )
            .fetchone()
        )
        if row is None:
            raise LookupError(f"no tariff valid on {d.isoformat()}")
        return _tariff(row)

    # -- amortization ----------------------------------------------------

    def add_amortization(
        self,
        valid_from: date,
        printer_price: float,
        life_hours: float,
        upkeep_per_hour: float = 0.0,
    ) -> None:
        """The printer's amortization from ``valid_from`` on, in the current currency."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO amortization (valid_from, printer_price, life_hours, upkeep_per_hour,"
                " currency) VALUES (?, ?, ?, ?, ?) ON CONFLICT(valid_from) DO UPDATE SET"
                " printer_price = excluded.printer_price, life_hours = excluded.life_hours,"
                " upkeep_per_hour = excluded.upkeep_per_hour, currency = excluded.currency",
                (valid_from.isoformat(), printer_price, life_hours, upkeep_per_hour, self.currency()[0]),
            )

    def amortization_on(self, d: date) -> Amortization | None:
        """The entry valid on ``d``, None when none is set yet (no amortization line)."""
        row = (
            self._conn()
            .execute(
                "SELECT * FROM amortization WHERE valid_from <= ? ORDER BY valid_from DESC LIMIT 1",
                (d.isoformat(),),
            )
            .fetchone()
        )
        return _amortization(row) if row else None

    # -- print journal ---------------------------------------------------

    def open_print(
        self, identity: tuple, started_at: datetime, source: Literal["external", "job"]
    ) -> int:
        name, task_id, start = _norm(identity)
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO prints (name, task_id, gcode_start, source, started_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, task_id, start, source, started_at.isoformat()),
            )
            return int(cur.lastrowid)

    def close_print(
        self, id: int, outcome: str, ended_at: datetime, actual_min: float | None
    ) -> None:
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE prints SET outcome = ?, ended_at = ?, actual_min = ? WHERE id = ?",
                (outcome, ended_at.isoformat(), actual_min, id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"no print {id}")

    def set_print_fields(self, id: int, **fields: Any) -> None:
        unknown = set(fields) - _PRINT_FIELDS
        if unknown:
            raise ValueError(f"unknown print fields: {sorted(unknown)}")
        if not fields:
            return
        assignments = ", ".join(f"{name} = ?" for name in fields)
        with self._tx() as conn:
            cur = conn.execute(f"UPDATE prints SET {assignments} WHERE id = ?", (*fields.values(), id))
            if cur.rowcount == 0:
                raise KeyError(f"no print {id}")

    def print_by_identity(self, identity: tuple) -> PrintRow | None:
        """Latest journal row for this identity (None and "" are equal)."""
        row = (
            self._conn()
            .execute(
                "SELECT * FROM prints WHERE name = ? AND task_id = ? AND gcode_start = ?"
                " ORDER BY id DESC LIMIT 1",
                _norm(identity),
            )
            .fetchone()
        )
        return _print(row) if row else None

    def print_spools(self, print_id: int) -> list[PrintSpool]:
        rows = self._conn().execute(
            "SELECT * FROM print_spools WHERE print_id = ? ORDER BY filament_index", (print_id,)
        ).fetchall()
        return [
            PrintSpool(r["print_id"], r["filament_index"], r["spool_id"], r["grams"], r["cost_uah"], r["deducted_g"])
            for r in rows
        ]

    @staticmethod
    def _move_grams(
        conn: sqlite3.Connection, print_id: int, filament_index: int, old: sqlite3.Row | None,
        spool_id: int | None, grams: float | None,
    ) -> tuple[int | None, float | None]:
        """Give ``old``'s deduction back to its spool and take ``grams`` from ``spool_id``, at most its
        remaining weight. Returns the new deduction: (spool, grams), or (None, None).

        A spool weighed or set after the print ended is left alone: its figure has the print in it,
        whatever the book said. Of a print weighed while it ran only the rest is taken."""
        ended = conn.execute("SELECT ended_at FROM prints WHERE id = ?", (print_id,)).fetchone()["ended_at"]

        def settled(spool: int) -> bool:
            row = conn.execute("SELECT at FROM spool_counts WHERE spool_id = ?", (spool,)).fetchone()
            return (
                ended is not None and row is not None
                and datetime.fromisoformat(ended) <= datetime.fromisoformat(row["at"])
            )

        if old is not None and old["deducted_spool_id"] is not None and old["deducted_g"]:
            if not settled(old["deducted_spool_id"]):
                conn.execute(
                    "UPDATE spools SET remaining_g = remaining_g + ? WHERE id = ?",
                    (old["deducted_g"], old["deducted_spool_id"]),
                )
        if spool_id is None:
            return None, None
        spool = conn.execute("SELECT remaining_g FROM spools WHERE id = ?", (spool_id,)).fetchone()
        if spool is None:
            raise KeyError(f"no spool {spool_id}")  # rolls the refund back
        if not grams or settled(spool_id):
            return None, None
        counted = conn.execute(
            "SELECT grams FROM print_counted WHERE print_id = ? AND filament_index = ? AND spool_id = ?",
            (print_id, filament_index, spool_id),
        ).fetchone()
        need = max(grams - counted["grams"], 0.0) if counted is not None else grams
        deducted = min(need, max(spool["remaining_g"], 0.0))
        conn.execute("UPDATE spools SET remaining_g = remaining_g - ? WHERE id = ?", (deducted, spool_id))
        return spool_id, deducted

    def rebook_print_spool(
        self, print_id: int, filament_index: int, spool_id: int | None, grams: float | None, cost_uah: float | None
    ) -> None:
        """Set one filament of a multi-colour print to ``spool_id`` and ``grams``, moving its own
        deduction as ``rebook_print_grams`` does, then the print's totals: grams and plastic cost
        summed (the cost unknown when a used filament's is), the spool of its first filament."""
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM prints WHERE id = ?", (print_id,)).fetchone() is None:
                raise KeyError(f"no print {print_id}")
            old = conn.execute(
                "SELECT deducted_spool_id, deducted_g FROM print_spools WHERE print_id = ? AND filament_index = ?",
                (print_id, filament_index),
            ).fetchone()
            deducted_spool, deducted = self._move_grams(conn, print_id, filament_index, old, spool_id, grams)
            conn.execute(
                "INSERT INTO print_spools (print_id, filament_index, spool_id, grams, cost_uah, deducted_g,"
                " deducted_spool_id) VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(print_id, filament_index) DO UPDATE SET spool_id = excluded.spool_id,"
                " grams = excluded.grams, cost_uah = excluded.cost_uah, deducted_g = excluded.deducted_g,"
                " deducted_spool_id = excluded.deducted_spool_id",
                (print_id, filament_index, spool_id, grams, cost_uah, deducted, deducted_spool),
            )
            # The plastic cost is unknown when one filament's is: an unused filament (0 g) costs nothing.
            totals = conn.execute(
                "SELECT SUM(grams) AS g,"
                " CASE WHEN SUM(cost_uah IS NULL AND (grams IS NULL OR grams <> 0)) > 0 THEN NULL"
                " ELSE TOTAL(cost_uah) END AS c,"
                " (SELECT spool_id FROM print_spools WHERE print_id = ? ORDER BY filament_index LIMIT 1) AS s"
                " FROM print_spools WHERE print_id = ?",
                (print_id, print_id),
            ).fetchone()
            conn.execute(
                "UPDATE prints SET spool_id = ?, grams = ?, cost_filament_uah = ? WHERE id = ?",
                (totals["s"], totals["g"], totals["c"], print_id),
            )

    def split_print(
        self, print_id: int, parts: Sequence[tuple[int | None, float, float | None]]
    ) -> None:
        """A single-colour print fed from several spools (AMS auto refill): its deduction goes back, then
        each part (spool, grams, plastic cost) becomes a row of ``print_spools``, 1 on."""
        with self._tx() as conn:
            self.rebook_print_grams(print_id, None, None, None)
            for index, (spool_id, grams, cost) in enumerate(parts, 1):
                # What a scale saw of the print by then stays counted.
                conn.execute(
                    "UPDATE print_counted SET filament_index = ? WHERE print_id = ? AND filament_index = 0"
                    " AND spool_id = ?", (index, print_id, spool_id),
                )
                self.rebook_print_spool(print_id, index, spool_id, grams, cost)

    def rebook_print_grams(
        self,
        id: int,
        spool_id: int | None,
        grams: float | None,
        cost_filament_uah: float | None,
    ) -> None:
        """Set a print's spool and grams and move its spool deduction, in one transaction.

        The grams removed earlier (``deducted_g``, after the floor at 0) go back to
        the spool they were removed from (``deducted_spool_id``). Then ``grams`` are
        removed from ``spool_id`` (at most its remaining weight) and recorded. A spool
        weighed since the print ended is left as it is (``_move_grams``).
        """
        with self._tx() as conn:
            row = conn.execute(
                "SELECT deducted_spool_id, deducted_g FROM prints WHERE id = ?", (id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"no print {id}")
            deducted_spool, deducted = self._move_grams(conn, id, 0, row, spool_id, grams)
            conn.execute(
                "UPDATE prints SET spool_id = ?, grams = ?, cost_filament_uah = ?,"
                " deducted_spool_id = ?, deducted_g = ? WHERE id = ?",
                (spool_id, grams, cost_filament_uah, deducted_spool, deducted, id),
            )

    def open_prints(self) -> list[PrintRow]:
        """Rows without an end, oldest first."""
        rows = self._conn().execute("SELECT * FROM prints WHERE ended_at IS NULL ORDER BY id")
        return [_print(r) for r in rows]

    def print_by_id(self, id: int) -> PrintRow | None:
        row = self._conn().execute("SELECT * FROM prints WHERE id = ?", (id,)).fetchone()
        return _print(row) if row else None

    def job_printed(self, job_id: int) -> bool:
        """A print in the journal came from this job (jobs have no printed status of their own)."""
        row = self._conn().execute("SELECT 1 FROM prints WHERE job_id = ? LIMIT 1", (job_id,)).fetchone()
        return row is not None

    def history(self, part: str | None, limit: int) -> list[PrintRow]:
        """Newest first. `part` is a case-insensitive substring of the job name."""
        sql = "SELECT * FROM prints"
        args: list[Any] = []
        if part:
            escaped = part.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            sql += " WHERE name LIKE ? ESCAPE '\\'"
            args.append(f"%{escaped}%")
        sql += " ORDER BY started_at DESC, id DESC LIMIT ?"
        args.append(limit)
        return [_print(r) for r in self._conn().execute(sql, args)]

    # -- outbox ----------------------------------------------------------

    def outbox_add(
        self,
        kind: str,
        text: str,
        dedupe: str,
        *,
        buttons: list[list[dict[str, str]]] | None = None,
        snapshot: bool = False,
        now: float,
        expires_at: float | None = None,
        ref: str | None = None,
        keep_buttons: bool = False,
    ) -> bool:
        """Queue a message. False when one with the same dedupe key is already waiting.

        ``expires_at`` (epoch seconds): when its buttons stop working, None for the add-in's default.
        """
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO outbox (kind, text, buttons, snapshot, dedupe, created_at,"
                " next_attempt_at, expires_at, ref, keep_buttons) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    kind,
                    text,
                    json.dumps(buttons, ensure_ascii=False) if buttons else None,
                    int(snapshot),
                    dedupe,
                    now,
                    now,
                    expires_at,
                    ref,
                    int(keep_buttons),
                ),
            )
            return cur.rowcount == 1

    def record_sent(self, ref: str, message_id: str, text: str, now: float) -> None:
        """Remember the message ``ref`` became (replacing an older one with the same ref)."""
        with self._tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sent_refs (ref, message_id, text, sent_at) VALUES (?, ?, ?, ?)",
                (ref, message_id, text, now),
            )

    def sent_message(self, ref: str) -> SentRef | None:
        row = self._conn().execute("SELECT message_id, text FROM sent_refs WHERE ref = ?", (ref,)).fetchone()
        return SentRef(row["message_id"], row["text"]) if row else None

    def outbox_head(self) -> OutboxRow | None:
        """The oldest waiting message: delivery is strictly in order."""
        row = self._conn().execute("SELECT * FROM outbox ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        return OutboxRow(
            id=row["id"],
            kind=row["kind"],
            text=row["text"],
            buttons=json.loads(row["buttons"]) if row["buttons"] else None,
            snapshot=bool(row["snapshot"]),
            dedupe=row["dedupe"],
            created_at=row["created_at"],
            attempts=row["attempts"],
            next_attempt_at=row["next_attempt_at"],
            expires_at=row["expires_at"],
            ref=row["ref"],
            keep_buttons=bool(row["keep_buttons"]),
        )

    def outbox_defer(self, id: int, attempts: int, next_attempt_at: float) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE outbox SET attempts = ?, next_attempt_at = ? WHERE id = ?",
                (attempts, next_attempt_at, id),
            )

    def outbox_delete(self, id: int) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM outbox WHERE id = ?", (id,))

    def outbox_dedupes(self) -> set[str]:
        """Dedupe keys of every waiting message."""
        return {r["dedupe"] for r in self._conn().execute("SELECT dedupe FROM outbox")}

    def outbox_count(self) -> int:
        return int(self._conn().execute("SELECT COUNT(*) FROM outbox").fetchone()[0])

    # -- jobs ------------------------------------------------------------

    def add_job(
        self, name: str, kind: str, manifest_json: str, file_sha256: str, created_at: datetime
    ) -> int:
        """A new job in status ``new``. Its files are handled by ``bambu_mcp.jobs``."""
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO jobs (name, kind, manifest_json, file_sha256, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (name, kind, manifest_json, file_sha256, created_at.isoformat()),
            )
            return int(cur.lastrowid)

    def add_scan(
        self,
        print_id: int,
        coupon: str,
        ext: str,
        sha256: str,
        layer_height_mm: float | None,
        report_json: str | None,
        created_at: datetime,
    ) -> Scan:
        """A scan row. Its file name is `<id>.<ext>`, known only once the row has an id."""
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO scans (print_id, coupon, file, sha256, layer_height_mm, report_json, created_at)"
                " VALUES (?, ?, '', ?, ?, ?, ?)",
                (print_id, coupon, sha256, layer_height_mm, report_json, created_at.isoformat()),
            )
            new_id = int(cur.lastrowid)
            conn.execute("UPDATE scans SET file = ? WHERE id = ?", (f"{new_id}.{ext}", new_id))
            return _scan(conn.execute("SELECT * FROM scans WHERE id = ?", (new_id,)).fetchone())

    def scans_for_print(self, print_id: int) -> list[Scan]:
        """Oldest first."""
        rows = self._conn().execute("SELECT * FROM scans WHERE print_id = ? ORDER BY id", (print_id,))
        return [_scan(r) for r in rows]

    def job(self, id: int) -> Job | None:
        row = self._conn().execute("SELECT * FROM jobs WHERE id = ?", (id,)).fetchone()
        return _job(row) if row else None

    def jobs(self, limit: int) -> list[Job]:
        """Newest first."""
        rows = self._conn().execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))
        return [_job(r) for r in rows]

    def jobs_with_status(self, status: str) -> list[Job]:
        """Oldest first."""
        rows = self._conn().execute("SELECT * FROM jobs WHERE status = ? ORDER BY id", (status,))
        return [_job(r) for r in rows]

    @staticmethod
    def _job_assignments(fields: dict[str, Any]) -> str:
        unknown = set(fields) - _JOB_FIELDS
        if unknown:
            raise ValueError(f"unknown job fields: {sorted(unknown)}")
        if "status" in fields and fields["status"] not in JOB_STATUSES:
            raise ValueError(f"job status must be one of {', '.join(JOB_STATUSES)}")
        return ", ".join(f"{name} = ?" for name in fields)

    def update_job(self, id: int, **fields: Any) -> None:
        assignments = self._job_assignments(fields)
        if not fields:
            return
        with self._tx() as conn:
            cur = conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", (*fields.values(), id))
            if cur.rowcount == 0:
                raise KeyError(f"no job {id}")

    def transition_job(self, id: int, from_statuses: tuple[str, ...], **fields: Any) -> bool:
        """Update the job only while its status is one of ``from_statuses``, in one statement.

        False when the job is in another status (or does not exist): nothing changed.
        """
        if not fields or not from_statuses:
            raise ValueError("transition_job needs fields and from_statuses")
        assignments = self._job_assignments(fields)
        marks = ", ".join("?" for _ in from_statuses)
        with self._tx() as conn:
            cur = conn.execute(
                f"UPDATE jobs SET {assignments} WHERE id = ? AND status IN ({marks})",
                (*fields.values(), id, *from_statuses),
            )
            return cur.rowcount == 1

    # -- confirmations ---------------------------------------------------

    def add_confirmation(
        self,
        id: str | None,
        kind: str,
        *,
        job_id: int | None,
        plate: int | None,
        gate_hash: str | None,
        payload_json: str,
        now: float,
        ttl_s: float = CONFIRMATION_TTL_S,
    ) -> Confirmation:
        """A new ``pending`` confirmation, valid from ``now`` for ``ttl_s`` seconds.

        ``id`` None makes a random 128-bit one (``printgate.new_confirmation_id``), a given
        one must be 32 lower-case hex characters. ``ttl_s`` is over 0 and at most 10 minutes.
        """
        if id is None:
            id = secrets.token_hex(16)
        elif not (isinstance(id, str) and _CONFIRMATION_ID_RE.fullmatch(id)):
            raise ValueError("a confirmation id is 32 lower-case hex characters")
        if not (isinstance(ttl_s, int | float) and math.isfinite(ttl_s) and 0 < ttl_s <= CONFIRMATION_TTL_S):
            raise ValueError(f"ttl_s must be over 0 and at most {CONFIRMATION_TTL_S:g} seconds")
        with self._tx() as conn:
            row = conn.execute(
                "INSERT INTO confirmations (id, kind, job_id, plate, gate_hash, payload_json,"
                " created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *",
                (id, kind, job_id, plate, gate_hash, payload_json, now, now + ttl_s),
            ).fetchone()
            return _confirmation(row)

    def confirmation(self, id: str) -> Confirmation | None:
        row = self._conn().execute("SELECT * FROM confirmations WHERE id = ?", (id,)).fetchone()
        return _confirmation(row) if row else None

    def claim_confirmation(self, id: str, now: float) -> Confirmation | None:
        """Move a pending, unexpired confirmation to ``used`` and return it, in one statement.

        At most one caller ever gets it, also across connections. A pending one past
        its expiry is marked ``expired``. None for expired, used, cancelled or unknown.
        """
        with self._tx() as conn:
            row = conn.execute(
                "UPDATE confirmations SET state = 'used'"
                " WHERE id = ? AND state = 'pending' AND expires_at > ? RETURNING *",
                (id, now),
            ).fetchone()
            if row is not None:
                return _confirmation(row)
            conn.execute(
                "UPDATE confirmations SET state = 'expired'"
                " WHERE id = ? AND state = 'pending' AND expires_at <= ?",
                (id, now),
            )
            return None

    def set_confirmation_outcome(self, id: str, outcome: str) -> None:
        """What a press led to: ``started``, ``unconfirmed``, ``refused:<reason>`` or ``cancelled``."""
        with self._tx() as conn:
            cur = conn.execute("UPDATE confirmations SET outcome = ? WHERE id = ?", (outcome, id))
            if cur.rowcount == 0:
                raise KeyError("no such confirmation")  # the id stays out of logs and errors

    def pending_confirmations(self, now: float) -> list[Confirmation]:
        """Pending confirmations still valid at ``now``, newest first."""
        rows = self._conn().execute(
            "SELECT * FROM confirmations WHERE state = 'pending' AND expires_at > ? ORDER BY created_at DESC",
            (now,),
        )
        return [_confirmation(r) for r in rows]

    def undecided_confirmations(self, kind: str) -> list[Confirmation]:
        """``used`` confirmations of ``kind`` with no outcome: a press a restart cut off. Oldest first."""
        rows = self._conn().execute(
            "SELECT * FROM confirmations WHERE kind = ? AND state = 'used' AND outcome IS NULL"
            " ORDER BY created_at",
            (kind,),
        )
        return [_confirmation(r) for r in rows]

    def expire_pending_confirmations(self, job_id: int, kind: str, outcome: str) -> int:
        """Expire the job's pending confirmations of ``kind`` now, with ``outcome`` saying why.

        Returns how many. A press on one is then answered as spent.
        """
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE confirmations SET state = 'expired', outcome = ?"
                " WHERE job_id = ? AND kind = ? AND state = 'pending'",
                (outcome, job_id, kind),
            )
            return cur.rowcount

    def cancel_confirmation(self, id: str) -> bool:
        """Cancel a pending confirmation. False when it is not pending (or unknown)."""
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE confirmations SET state = 'cancelled' WHERE id = ? AND state = 'pending'",
                (id,),
            )
            return cur.rowcount == 1
