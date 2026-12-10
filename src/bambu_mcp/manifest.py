"""Reader for CAD Workshop print manifests (``out/<name>.print.json``, schema 1).

Strict on the fields the service needs, tolerant of extra fields.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

SCHEMA = 1
INFILL_PATTERNS = (
    "grid", "gyroid", "honeycomb", "cubic", "line",
    "rectilinear", "zig-zag", "adaptivecubic", "lightning",
)
# Print goals CAD Workshop may set in PRINT_HINTS["goal"]: one key or [primary, secondary].
# bambu_mcp.evaluation.GOALS holds their labels, base points and limits, in this order.
GOAL_KEYS = ("balanced", "speed", "strength", "quality", "cheap", "light", "fit", "watertight")
CHECK_BOOLS = ("failed", "overhang_warn", "base_warn", "supports_suggested")
CHECK_INTS = ("islands", "bodies_above_bed")
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_PLATES = 50
MAX_OBJECTS = 200
MAX_NUMBER = 1e9
NAME_RE = re.compile(r"[A-Za-z0-9._ -]{1,100}")
ROLES_SUFFIX = ".roles.json"
MAX_RULES = 20
MAX_COPIES = 50  # cad-workshop's cadlib.copies.MAX_COPIES


class ManifestError(ValueError):
    """The manifest is unusable. The message is safe to show to the owner."""


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: object) -> bool:
    if not isinstance(v, int | float) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v) and abs(v) <= MAX_NUMBER
    except OverflowError:
        return False


def is_goal(v: object) -> bool:
    """One goal key, or a list of one or two different keys (primary, secondary)."""
    if isinstance(v, str):
        return v in GOAL_KEYS
    return (
        isinstance(v, list)
        and 1 <= len(v) <= 2
        and all(isinstance(k, str) and k in GOAL_KEYS for k in v)
        and len(set(v)) == len(v)
    )


HINT_VALIDATORS = {
    "walls": (lambda v: _is_int(v) and 1 <= v <= 10, "an integer 1..10"),
    "infill_pct": (lambda v: _is_int(v) and 0 <= v <= 100, "an integer 0..100"),
    "infill_pattern": (lambda v: v in INFILL_PATTERNS, "one of " + ", ".join(INFILL_PATTERNS)),
    "supports": (lambda v: v in ("none", "auto", "tree", "normal"), "one of none, auto, tree, normal"),
    "brim": (lambda v: v in ("none", "auto", "outer"), "one of none, auto, outer"),
    "material": (lambda v: isinstance(v, str) and bool(v.strip()), "a non-empty string"),
    "material_reason": (lambda v: isinstance(v, str) and len(v) <= 200, "a string of at most 200 characters"),
    "goal": (is_goal, "one of " + ", ".join(GOAL_KEYS) + ", or a list of two different ones"),
    "goal_reason": (lambda v: isinstance(v, str) and len(v) <= 200, "a string of at most 200 characters"),
    "loads": (lambda v: isinstance(v, bool), "true or false"),  # the part carries a load: weak effects are warned about
}


@dataclass(frozen=True)
class FilamentInfo:
    """A filament the model uses: its number in the 3MF (1-based), material and colour (#RRGGBB)."""

    index: int
    material: str
    color: str
    name: str | None = None


@dataclass(frozen=True)
class PlateInfo:
    index: int
    objects: tuple[dict, ...]
    checks: dict
    hints: dict
    estimate_g: float
    hint_conflicts: tuple[str, ...] = ()  # hint keys the kit plate's parts disagree on
    filaments: tuple[int, ...] = ()  # indexes of the manifest filaments this plate uses


@dataclass(frozen=True)
class Manifest:
    schema: int
    kind: Literal["part", "kit"]
    name: str
    file: str
    file_sha256: str
    print_ready: bool
    material: str
    nozzle_mm: float
    plates: tuple[PlateInfo, ...]
    checks: dict
    hints: dict
    estimate_g: float
    source: dict = field(default_factory=dict)
    filaments: tuple[FilamentInfo, ...] = ()  # empty: a single-filament job, as before
    # The layer height the CAD side built the part for, and why its geometry needs exactly that
    # layer (magnet pockets, bridges one layer thick). A non-empty `layer_locked` keeps it.
    layer_mm: float | None = None
    layer_locked: tuple[str, ...] = ()
    # The role map sidecar's bare file name (CAD Workshop writes it next to the 3MF), and the
    # geometry rules it applied: {rule: {counter: n}}. Both optional, absent in older builds.
    roles: str | None = None
    rules: dict[str, dict[str, int]] = field(default_factory=dict)
    # The calibration print's block (filament KB stage 5): the variable under test and its values.
    calibration: CalibrationInfo | None = None
    # A part laid out N times on its plate (cad-workshop COPIES): an object per copy, placed by
    # cad-workshop, so Studio labels each and the printer can skip one. The role map describes one copy.
    copies: int = 1


# -- the calibration block (filament KB stage 5, cad-workshop cadlib/calibration.py) -----------------

CAL_TESTS = ("temp_tower", "retraction", "fit")
# The cad-workshop printer.toml keys a calibration run's fit coupon may set (the run's whitelist).
# A fit block naming another key (cad-workshop's `shaft_press_mm`) still parses, no run takes it.
FIT_KEYS = ("hole_clearance_mm", "press_fit_mm", "slide_fit_mm", "magnet_fit_mm", "thread_clearance_mm")
TOWER_VARIABLES = ("nozzle_temperature",)
RETRACTION_VARIABLES = ("filament_retraction_length", "filament_retraction_speed")
MAX_SECTIONS = 20
MAX_SAMPLES = 30
MAX_FIT_MM = 2.0
MAX_LABEL = 20
_FIT_KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,60}_mm")
_SHAPES = {"temp_tower": "sections", "retraction": "value", "fit": "samples"}
_Z_EPS = 1e-6


@dataclass(frozen=True)
class CalibrationInfo:
    """``sections``: (z_from_mm, z_to_mm, value) bottom-up for a tower, ``value``: one retraction
    print, ``samples``: (label, value) of a fit coupon. Exactly one is set, as ``test`` says."""

    test: str
    variable: str
    sections: tuple[tuple[float, float, int | float], ...] = ()
    value: float | int | None = None
    samples: tuple[tuple[str, float], ...] = ()


MAX_FILAMENTS = 16
MAX_LAYER_MM = 2.0
MAX_LOCK_REASONS = 20
MAX_LOCK_REASON_LEN = 300


def _layer(profile: dict) -> tuple[float | None, tuple[str, ...]]:
    """profile.layer_mm and profile.layer_locked, both optional (older CAD builds have neither)."""
    layer = profile.get("layer_mm")
    if layer is not None and (not _is_num(layer) or not 0 < layer <= MAX_LAYER_MM):
        raise ManifestError(f"profile.layer_mm must be a number in (0, {MAX_LAYER_MM:g}]")
    raw = profile.get("layer_locked", [])
    if not isinstance(raw, list) or len(raw) > MAX_LOCK_REASONS:
        raise ManifestError(f"profile.layer_locked must be a list of at most {MAX_LOCK_REASONS} reasons")
    reasons = []
    for r in raw:
        if not isinstance(r, str) or not r.strip() or len(r) > MAX_LOCK_REASON_LEN:
            raise ManifestError(f"profile.layer_locked: each reason is a non-empty string up to {MAX_LOCK_REASON_LEN} characters")
        reasons.append(r.strip())
    if reasons and layer is None:
        raise ManifestError("profile.layer_locked needs profile.layer_mm: the layer height to keep")
    return (float(layer) if layer is not None else None), tuple(reasons)
_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}")


def _filaments(value: object) -> tuple[FilamentInfo, ...]:
    if not isinstance(value, list) or not value:
        raise ManifestError("manifest filaments must be a non-empty list")
    if len(value) > MAX_FILAMENTS:
        raise ManifestError(f"manifest has too many filaments (max {MAX_FILAMENTS})")
    out: list[FilamentInfo] = []
    for pos, raw in enumerate(value):
        where = f"filaments[{pos}]"
        data = _obj(raw, where)
        index = _need(data, "index", where)
        if not _is_int(index) or not 1 <= index <= MAX_FILAMENTS:
            raise ManifestError(f"{where}: index must be an integer 1..{MAX_FILAMENTS}")
        material = _need(data, "material", where)
        if not isinstance(material, str) or not material.strip():
            raise ManifestError(f"{where}: material must be a non-empty string")
        color = _need(data, "color", where)
        if not isinstance(color, str) or not _COLOR_RE.fullmatch(color):
            raise ManifestError(f"{where}: color must be #RRGGBB")
        name = data.get("name")
        if name is not None and (not isinstance(name, str) or len(name) > 100):
            raise ManifestError(f"{where}: name must be a string of at most 100 characters")
        out.append(FilamentInfo(index, material.strip(), color.upper(), name))
    indexes = [f.index for f in out]
    if len(set(indexes)) != len(indexes):
        raise ManifestError("manifest filaments have duplicate indexes")
    return tuple(out)


def _plate_filaments(value: object, where: str, known: tuple[int, ...]) -> tuple[int, ...]:
    if not isinstance(value, list) or not value or not all(_is_int(i) for i in value):
        raise ManifestError(f"{where}: filaments must be a non-empty list of filament indexes")
    unknown = [i for i in value if i not in known]
    if unknown:
        raise ManifestError(f"{where}: filaments {unknown} are not in the manifest filaments")
    return tuple(dict.fromkeys(value))


def used_filaments(m: Manifest, plate: int | None = None) -> tuple[FilamentInfo, ...]:
    """The manifest's filaments, or those plate ``plate`` uses."""
    if plate is None:
        return m.filaments
    found = next((p for p in m.plates if p.index == plate), None)
    if found is None:
        return ()
    return tuple(f for f in m.filaments if f.index in found.filaments)


def needs_mapping(m: Manifest) -> bool:
    """The job prints with a slot per filament: several used, or one that is not the file's only
    filament (a ready 3MF using filament 3 of 4: the G-code calls that extruder)."""
    if is_multi(m):
        return True
    if not m.filaments:
        return False
    declared = m.source.get("declared_filaments")
    declared = declared if isinstance(declared, int) and not isinstance(declared, bool) else 1
    return m.filaments[0].index != 1 or declared > 1


def is_multi(m: Manifest, plate: int | None = None) -> bool:
    """More than one filament used (on the plate, when given)."""
    return len(used_filaments(m, plate)) > 1


def _roles(value: object) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not NAME_RE.fullmatch(value)
        or value.startswith(".")
        or not value.endswith(ROLES_SUFFIX)
    ):
        raise ManifestError(
            f"manifest roles must be a bare file name ending in {ROLES_SUFFIX}, not starting with a dot"
        )
    return value


def _rules(value: object) -> dict[str, dict[str, int]]:
    """Tolerant: keep a rule only when it is an object of positive int counts, at most MAX_RULES."""
    if not isinstance(value, dict):
        return {}
    out: dict[str, dict[str, int]] = {}
    for key, counts in value.items():
        if len(out) >= MAX_RULES:
            break
        if (
            isinstance(key, str)
            and isinstance(counts, dict)
            and counts
            and all(isinstance(k, str) and _is_int(n) and n > 0 for k, n in counts.items())
        ):
            out[key] = dict(counts)
    return out


def _copies(value: object, kind: str, plates: list) -> int:
    """The optional ``copies``: a part's, 1..MAX_COPIES, the count of its plate's objects."""
    if value is None:
        return 1
    if not _is_int(value) or not 1 <= value <= MAX_COPIES:
        raise ManifestError(f"manifest copies must be an integer 1..{MAX_COPIES}")
    if kind != "part":
        raise ManifestError("manifest copies are for a part: a kit counts its copies as objects")
    objects = len(plates[0].objects)
    if value != objects:
        raise ManifestError(f"manifest copies {value} do not match the plate's {objects} objects")
    return value


def _need(data: Mapping, key: str, where: str = "manifest") -> Any:
    if key not in data or data[key] is None:
        raise ManifestError(f"{where}: missing required field '{key}'")
    return data[key]


def _obj(value: object, what: str) -> Mapping:
    if not isinstance(value, dict):
        raise ManifestError(f"{what} must be an object")
    return value


def _hints(value: object, where: str) -> dict:
    hints = _obj(value, f"{where} hints")
    for key, v in hints.items():
        if key not in HINT_VALIDATORS:
            raise ManifestError(
                f"{where}: unknown hint '{key}' (allowed: {', '.join(HINT_VALIDATORS)})"
            )
        ok, allowed = HINT_VALIDATORS[key]
        if not ok(v):
            raise ManifestError(f"{where}: hint '{key}' must be {allowed}, got {v!r}")
    return dict(hints)


def _checks(value: object, where: str) -> dict:
    checks = _obj(value, f"{where} checks")
    for key in CHECK_BOOLS:
        if key in checks and not isinstance(checks[key], bool):
            raise ManifestError(f"{where}: checks.{key} must be true or false")
    for key in CHECK_INTS:
        if key in checks and (not _is_int(checks[key]) or checks[key] < 0):
            raise ManifestError(f"{where}: checks.{key} must be a non-negative integer")
    return dict(checks)


def _hint_conflicts(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(k, str) and k in HINT_VALIDATORS for k in value):
        raise ManifestError(
            f"{where}: hint_conflicts must be a list of hint names ({', '.join(HINT_VALIDATORS)})"
        )
    return tuple(dict.fromkeys(value))


def _grams(value: object, where: str) -> float:
    if not _is_num(value) or value < 0:  # type: ignore[operator]
        raise ManifestError(f"{where}: estimate grams must be a non-negative number")
    return float(value)  # type: ignore[arg-type]


def _estimate(data: Mapping, where: str) -> float | None:
    est = data.get("estimate")
    if isinstance(est, dict) and est.get("grams") is not None:
        return _grams(est["grams"], where)
    if data.get("estimate_g") is not None:
        return _grams(data["estimate_g"], where)
    return None


def _plate(
    raw: object, pos: int, top_checks: dict, top_hints: dict, top_grams: float | None, single: bool
) -> PlateInfo:
    where = f"plates[{pos}]"
    data = _obj(raw, where)
    index = _need(data, "index", where)
    if not _is_int(index) or index < 1:
        raise ManifestError(f"{where}: index must be a positive integer")
    objects = _need(data, "objects", where)
    if not isinstance(objects, list) or not objects or not all(isinstance(o, dict) for o in objects):
        raise ManifestError(f"{where}: objects must be a non-empty list of objects")
    if len(objects) > MAX_OBJECTS:
        raise ManifestError(f"{where}: too many objects (max {MAX_OBJECTS})")
    checks = _checks(data["checks"], where) if "checks" in data else top_checks
    hints = _hints(data["hints"], where) if "hints" in data else top_hints
    grams = _estimate(data, where)
    if grams is None:
        if not single or top_grams is None:
            raise ManifestError(f"{where}: missing estimate grams")
        grams = top_grams
    conflicts = _hint_conflicts(data["hint_conflicts"], where) if "hint_conflicts" in data else ()
    return PlateInfo(index, tuple(dict(o) for o in objects), checks, hints, grams, conflicts)


def _registry_value(variable: str, value: object, where: str) -> int | float:
    from bambu_profiles.filament_keys import FilamentKeyError, check_values

    try:
        return check_values({variable: value})[variable]
    except FilamentKeyError as e:
        raise ManifestError(f"calibration {where}: {e}") from None


def _tower_sections(raw: object, variable: str) -> tuple[tuple[float, float, int | float], ...]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SECTIONS:
        raise ManifestError(f"calibration sections must be a list of 1..{MAX_SECTIONS} sections")
    out: list[tuple[float, float, int | float]] = []
    z = 0.0
    for i, s in enumerate(raw):
        where = f"sections[{i}]"
        data = _obj(s, f"calibration {where}")
        lo, hi = _need(data, "z_from_mm", f"calibration {where}"), _need(data, "z_to_mm", f"calibration {where}")
        if not (_is_num(lo) and _is_num(hi)):
            raise ManifestError(f"calibration {where}: heights must be numbers")
        if abs(lo - z) > _Z_EPS:
            want = "start at 0" if i == 0 else "be contiguous"
            raise ManifestError(f"calibration {where}: sections must {want}, this one starts at {lo:g}")
        if not hi > lo + _Z_EPS:
            raise ManifestError(f"calibration {where}: z_to_mm {hi:g} must be above z_from_mm {lo:g}")
        value = _registry_value(variable, _need(data, "value", f"calibration {where}"), where)
        out.append((round(float(lo), 3), round(float(hi), 3), value))
        z = hi
    return tuple(out)


def _fit_samples(raw: object) -> tuple[tuple[str, float], ...]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SAMPLES:
        raise ManifestError(f"calibration samples must be a list of 1..{MAX_SAMPLES} samples")
    out: list[tuple[str, float]] = []
    for i, s in enumerate(raw):
        where = f"calibration samples[{i}]"
        data = _obj(s, where)
        label = _need(data, "label", where)
        if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL or not label.isprintable():
            raise ManifestError(f"{where}: label must be the printed text, 1..{MAX_LABEL} characters")
        value = _need(data, "value", where)
        if not _is_num(value) or not 0 <= value <= MAX_FIT_MM:
            raise ManifestError(f"{where}: value must be a number of mm in 0..{MAX_FIT_MM:g}")
        out.append((label.strip(), float(value)))
    return tuple(out)


def _calibration(raw: object) -> CalibrationInfo | None:
    """The optional ``calibration`` block, checked against the filament key registry."""
    if raw is None:
        return None
    data = _obj(raw, "manifest calibration")
    test = _need(data, "test", "calibration")
    if test not in CAL_TESTS:
        raise ManifestError(f"calibration test must be one of {', '.join(CAL_TESTS)}, got {test!r}")
    variable = _need(data, "variable", "calibration")
    allowed = {"temp_tower": TOWER_VARIABLES, "retraction": RETRACTION_VARIABLES}.get(test)
    if not isinstance(variable, str) or (
        variable not in allowed if allowed is not None else not _FIT_KEY_RE.fullmatch(variable)
    ):
        what = ", ".join(allowed) if allowed is not None else "a printer.toml key ending in _mm"
        raise ManifestError(f"calibration variable of a {test} must be {what}, got {variable!r}")
    shape = _SHAPES[test]
    given = {k for k in _SHAPES.values() if data.get(k) is not None}
    if given != {shape}:
        raise ManifestError(f"calibration {test} takes only {shape}")
    if test == "temp_tower":
        return CalibrationInfo(test, variable, sections=_tower_sections(data["sections"], variable))
    if test == "retraction":
        return CalibrationInfo(test, variable, value=_registry_value(variable, data["value"], "value"))
    return CalibrationInfo(test, variable, samples=_fit_samples(data["samples"]))


def _merge_checks(plates: list) -> dict:
    merged: dict = {k: False for k in CHECK_BOOLS} | {k: 0 for k in CHECK_INTS}
    for p in plates:
        c = p.get("checks") if isinstance(p, dict) else None
        if not isinstance(c, dict):
            continue
        for k in CHECK_BOOLS:
            merged[k] = merged[k] or c.get(k) is True
        for k in CHECK_INTS:
            merged[k] += c[k] if _is_int(c.get(k)) else 0
    return merged


def parse_manifest(data: object) -> Manifest:
    root = _obj(data, "manifest")
    schema = _need(root, "schema")
    if isinstance(schema, bool) or schema != SCHEMA:
        raise ManifestError(f"unsupported manifest schema {schema!r}, this service reads schema {SCHEMA}")
    kind = _need(root, "kind")
    if kind not in ("part", "kit"):
        raise ManifestError(f"manifest kind must be 'part' or 'kit', got {kind!r}")
    name = _need(root, "name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) or name.startswith(".") or not name.strip():
        raise ManifestError("manifest name must be 1..100 characters of A-Z a-z 0-9 . _ - space, not starting with a dot")
    file = _need(root, "file")
    if not isinstance(file, str) or not NAME_RE.fullmatch(file) or file.startswith("."):
        raise ManifestError("manifest file must be a bare file name (1..100 characters of A-Z a-z 0-9 . _ - space)")
    sha = _need(root, "file_sha256")
    if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha.lower()):
        raise ManifestError("manifest file_sha256 must be 64 hex characters")
    if _need(root, "print_ready") is not True:
        raise ManifestError(
            "manifest is not print_ready: rebuild the part with --print-ready (or make a kit) "
            "so the checked orientation is the printed one"
        )
    profile = _obj(_need(root, "profile"), "manifest profile")
    material = _need(profile, "material", "profile")
    if not isinstance(material, str) or not material.strip():
        raise ManifestError("profile.material must be a non-empty string")
    nozzle = _need(profile, "nozzle_mm", "profile")
    if not _is_num(nozzle) or nozzle <= 0:
        raise ManifestError("profile.nozzle_mm must be a positive number")
    layer_mm, layer_locked = _layer(profile)

    raw_plates = _need(root, "plates")
    if not isinstance(raw_plates, list) or not raw_plates:
        raise ManifestError("manifest plates must be a non-empty list")
    if len(raw_plates) > MAX_PLATES:
        raise ManifestError(f"manifest has too many plates (max {MAX_PLATES})")
    if kind == "part" and len(raw_plates) != 1:
        raise ManifestError("a part manifest must have exactly one plate")

    if "checks" in root:
        checks = _checks(root["checks"], "manifest")
    elif kind == "part":
        raise ManifestError("manifest: missing required field 'checks'")
    else:
        checks = _merge_checks(raw_plates)
    hints = _hints(root.get("hints", {}), "manifest")
    grams = _estimate(root, "manifest")
    if grams is None and kind == "part":
        raise ManifestError("manifest: missing required field 'estimate'")
    filaments = _filaments(root["filaments"]) if root.get("filaments") is not None else ()
    known = tuple(f.index for f in filaments)
    plates = [_plate(p, i, checks, hints, grams, kind == "part") for i, p in enumerate(raw_plates)]
    plates = [
        replace(
            p,
            filaments=_plate_filaments(raw["filaments"], f"plates[{i}]", known)
            if isinstance(raw, dict) and raw.get("filaments") is not None
            else known,
        )
        for i, (p, raw) in enumerate(zip(plates, raw_plates))
    ]
    if grams is None:
        grams = round(sum(p.estimate_g for p in plates), 3)
    indexes = [p.index for p in plates]
    if len(set(indexes)) != len(indexes):
        raise ManifestError("manifest plates have duplicate indexes")
    source = root.get("source", {})
    if not isinstance(source, dict):
        raise ManifestError("manifest source must be an object")

    return Manifest(
        schema=SCHEMA, kind=kind, name=name, file=file, file_sha256=sha.lower(),
        print_ready=True, material=material, nozzle_mm=float(nozzle),
        plates=tuple(plates), checks=checks, hints=hints, estimate_g=grams, source=dict(source),
        filaments=filaments, layer_mm=layer_mm, layer_locked=layer_locked,
        roles=_roles(root.get("roles")), rules=_rules(root.get("rules")),
        calibration=_calibration(root.get("calibration")),
        copies=_copies(root.get("copies"), kind, plates),
    )


def load_manifest(path: Path) -> Manifest:
    p = Path(path)
    try:
        with p.open("rb") as fh:
            raw = fh.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ManifestError(f"manifest {p.name} is too large (max {MAX_MANIFEST_BYTES} bytes)")
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ManifestError(f"cannot read manifest {p.name}: {type(exc).__name__}") from None
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise ManifestError(f"manifest {p.name} is not valid JSON") from None
    return parse_manifest(data)


def verify_file(manifest: Manifest, file_bytes: bytes) -> None:
    if hashlib.sha256(file_bytes).hexdigest() != manifest.file_sha256:
        raise ManifestError(
            f"{manifest.file} does not match the manifest sha256 (the file changed after the build): "
            "rebuild with --print-ready and upload again"
        )
