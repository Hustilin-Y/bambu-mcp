from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

JOB_STATUSES = ("new", "slicing", "sliced", "slice_failed")
CONFIRMATION_TTL_S = 600.0  # a print start or stop confirmation is valid 10 minutes
PRICE_STATUSES = ("ok", "no_price", "blocked", "error", "manual")


@dataclass(frozen=True)
class Spool:
    id: int
    brand: str
    material: str
    color_name: str
    color_hex: str
    filament_preset: str | None
    price_uah: float
    net_g: float
    remaining_g: float
    active: bool
    # For load_spool, copied once by the owner from `slice-agent flatten` output.
    tray_info_idx: str | None = None  # Bambu filament_id of the preset, e.g. "GFA00"
    nozzle_temp_min: int | None = None  # nozzle_temperature_range_low
    nozzle_temp_max: int | None = None  # nozzle_temperature_range_high
    currency: str = "UAH"  # ISO code of price_uah (the name predates currencies)
    # Catalogue line, spool kind (plastic, cardboard, refill), empty-spool tare and where it came from.
    line_id: str | None = None
    spool_kind: str | None = None
    tare_g: float | None = None
    tare_source: str | None = None
    batch: str | None = None
    seller: str | None = None
    bought_on: str | None = None  # ISO date
    colour_slug: str | None = None  # key of colour-scope calibrations, e.g. "jet-black"
    last_dried_on: str | None = None  # ISO date of the last drying
    low_stock_g: float | None = None  # per-spool low-stock threshold, 0 = off, None = the default
    low_notified_at: str | None = None  # when the low-stock notice was sent, empty until then

    @property
    def price_per_kg_uah(self) -> float:
        return self.price_uah / self.net_g * 1000


@dataclass(frozen=True)
class Weighing:
    """One weighing of a spool: what the scale said, and how far it was from the book."""

    id: int
    spool_id: int
    at: datetime
    gross_g: float
    tare_g: float
    remaining_g: float
    book_g: float
    drift_g: float  # remaining_g - book_g


@dataclass(frozen=True)
class Plate:
    id: int
    name: str
    bed_type: str
    is_default: bool


@dataclass(frozen=True)
class Tariff:
    valid_from: date
    day_uah: float
    night_uah: float | None
    currency: str = "UAH"  # ISO code of both rates (the names predate currencies)


@dataclass(frozen=True)
class Amortization:
    """The printer's wear per hour of printing, valid from ``valid_from`` on."""

    valid_from: date
    printer_price: float
    life_hours: float  # expected service life in hours of printing
    upkeep_per_hour: float  # nozzles, belts, plates
    currency: str

    @property
    def rate_per_hour(self) -> float:
        return self.printer_price / self.life_hours + self.upkeep_per_hour


@dataclass(frozen=True)
class PrintRow:
    id: int
    identity: tuple[str, str, str]
    source: str
    started_at: datetime
    ended_at: datetime | None
    outcome: str | None
    actual_min: float | None
    spool_id: int | None
    grams: float | None
    kwh: float | None
    cost_filament_uah: float | None
    cost_power_uah: float | None
    fit: str | None
    deducted_spool_id: int | None = None  # spool the recorded grams were removed from
    deducted_g: float | None = None  # grams actually removed (after the floor at 0)
    job_id: int | None = None  # the sliced job the print's file name matched
    plate: int | None = None  # its plate, None when the printer did not say
    cost_amort: float | None = None  # amortization for the actual minutes
    currency: str = "UAH"  # ISO code the row's costs are in
    plan_g: float | None = None  # a print started elsewhere: its plate's grams from the file on the printer
    plan_note: str | None = None  # why plan_g is unknown (foreign.NOTES), None when known or not looked up
    end_percent: float | None = None  # percent the print ended at, to book the share printed
    start_flags: str | None = None  # JSON of the print_flags sent with project_file (a print we started)
    firmware: str | None = None  # the printer's firmware (ota sw_ver) at the start, None when not reported
    slice_json: str | None = None  # JSON snapshot of the printed slice (settings, presets, lint of the plate)
    failure: str | None = None  # why it failed or was cancelled (journal.FAILURE_REASONS), None: not said
    failure_note: str | None = None  # the owner's words, for "other" mostly


@dataclass(frozen=True)
class OutboxRow:
    id: int
    kind: str  # event kind, "auth", "fit", "failure", "spool" or "tariff": for logs, never the text
    text: str
    buttons: list[list[dict[str, str]]] | None  # rows of {"id", "text"}
    snapshot: bool  # attach a camera snapshot taken at the first attempt
    dedupe: str
    created_at: float  # epoch seconds
    attempts: int
    next_attempt_at: float
    expires_at: float | None = None  # epoch seconds the buttons stop working (a confirmation's)
    ref: str | None = None  # what the message is for, to find its Telegram id later ("confirm:<id>", "control:<task>")
    keep_buttons: bool = False  # sent with once=false: the buttons stay on after a press


@dataclass(frozen=True)
class SentRef:
    """A sent message the service may need again: its id in service-notify and its text as sent."""

    message_id: str
    text: str


@dataclass(frozen=True)
class Job:
    id: int
    name: str  # the manifest name, unchanged
    kind: str  # "part" or "kit"
    manifest_json: str  # the manifest exactly as received
    file_sha256: str
    created_at: datetime
    status: str  # one of JOB_STATUSES
    settings_json: str | None
    result_json: str | None
    sliced_file: str | None  # a file name, never a path
    error: str | None
    slot: int | None = None  # the owner's AMS slot choice (1..16), None: chosen by material
    goal_json: str | None = None  # the owner's goal {"primary", "secondary", "source"}, None: not chosen
    variant_json: str | None = None  # the chosen evaluation variant's settings (a settings layer)
    variants_json: str | None = None  # the evaluated variants of the last run
    explicit_json: str | None = None  # the owner's explicit settings (ruling R2), a settings layer
    slots_json: str | None = None  # a multi-filament job's slots {"<filament index>": slot}, None: one filament
    compile_json: str | None = None  # the owner's compiler choices {"roles", "copies", "tower"}, None: none made


@dataclass(frozen=True)
class Confirmation:
    id: str  # 128-bit random hex, the button's callback id
    kind: str  # "start" or "stop"
    job_id: int | None
    plate: int | None
    gate_hash: str | None  # printgate.gate_hash at the time the button was sent
    payload_json: str  # what the press needs to act, opaque to the store
    created_at: float  # epoch seconds
    expires_at: float  # epoch seconds, claims at or after it fail
    state: str  # "pending", "used", "expired" or "cancelled"
    outcome: str | None  # what happened after the press, None until then


@dataclass(frozen=True)
class PrintSpool:
    """One filament of a multi-colour print: its spool, grams, plastic cost and deduction."""

    print_id: int
    filament_index: int
    spool_id: int | None
    grams: float | None
    cost_uah: float | None
    deducted_g: float | None


@dataclass(frozen=True)
class RunningGrams:
    """What a print still open takes from a spool: its planned grams, ``booked`` when they are
    deducted already (a print of ours, at its start)."""

    print_id: int
    filament_index: int  # 0: a single-colour print
    grams: float
    booked: bool


@dataclass(frozen=True)
class Calibration:
    """Calibrated filament preset values of a catalogue line, or of one colour, batch or spool of it."""

    id: int
    line_id: str
    scope: str  # line | colour | batch | spool
    scope_key: str  # "" for line, the colour slug, the batch text, the spool id as text
    printer_profile: str
    nozzle_diameter: str  # the machine_presets key, e.g. "0.4"
    nozzle_type: str  # standard | high-flow
    values: dict[str, float | int]
    test: str
    measured_on: date
    notes: str | None
    active: bool
    created_at: datetime


@dataclass(frozen=True)
class PriceLink:
    """An owner's shop link for a catalogue line (and colour) whose price is tracked."""

    id: int
    line_id: str
    colour_slug: str | None  # None: any colour of the line
    url: str
    host: str  # shop label, from the URL
    net_g: int | None  # override when the listing is not the line's default spool
    manual: bool  # never fetched, prices are entered by the owner
    added_at: datetime


@dataclass(frozen=True)
class PriceCheck:
    """One check of a link. Prices are integers in minor units (kopecks) of ``currency``."""

    id: int
    link_id: int
    checked_at: datetime
    status: str  # ok | no_price | blocked | error | manual
    price_minor: int | None  # the price (hotline: the lowest offer, else lowPrice)
    high_minor: int | None  # hotline highPrice, else None
    currency: str | None
    offers: int | None  # hotline offerCount, else None
    in_stock: bool | None  # None when unknown
    reason: str | None  # short English reason for a non-ok status


@dataclass(frozen=True)
class PriceOffer:
    """One shop's offer on a hotline page, kept for the latest check of a link only."""

    shop: str
    website: str | None
    price_minor: int
    url: str
    shipping: str | None


@dataclass(frozen=True)
class Scan:
    """A scan of a printed reference coupon, stored under data/scans/<file>."""

    id: int
    print_id: int
    coupon: str  # wall | seam | small | other
    file: str
    sha256: str
    layer_height_mm: float | None
    report_json: str | None  # banding.BandingReport as JSON, None when the coupon is not analysed
    created_at: datetime


@dataclass(frozen=True)
class CalibrationRun:
    """A calibration run (filament KB stage 5B): the recorded plan of a temperature tower, a
    retraction series or a fit coupon for the spool in a slot, and what the owner picked."""

    id: int
    kind: str  # temp_tower | retraction | fit
    line_id: str
    spool_id: int
    slot: int  # the owner's slot number the run prints from
    nozzle_diameter: str
    nozzle_type: str
    material: str  # the line's material (fit: the printer.toml [materials.*] key)
    variable: str  # registry key, or the printer.toml key for a fit
    plan: dict  # values, sections, feature, the range asked
    process: str  # the pinned process preset
    status: str  # building | ready | done | cancelled | failed
    error: str | None
    winner: float | None
    calibration_id: int | None
    fit_id: int | None
    created_at: datetime
    closed_at: datetime | None

    @property
    def open(self) -> bool:
        return self.status in ("building", "ready")


@dataclass(frozen=True)
class RunJob:
    run_id: int
    job_id: int
    value: float | None  # the value under test (None: a tower or coupon job carries all of them)


@dataclass(frozen=True)
class FitResult:
    """A fit coupon's winning clearance for a material and nozzle (cad-workshop printer.toml key)."""

    id: int
    material: str
    nozzle_diameter: str
    feature: str  # hole | press | slide | magnet | thread
    value: float
    run_id: int | None
    measured_on: date
    notes: str | None
    active: bool
    created_at: datetime
