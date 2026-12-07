"""Calibration run planning (filament KB stage 5B, spec 2026-12-01 section 7): pure functions.

A run tests one variable for the spool in a slot: a temperature tower (one print, per-layer
``M104``), a retraction series (one print per value) or a fit coupon (one print, labelled samples).
This module picks the values, checks a run's spool before a print and names the run in the
calibration it ends in. Owner-facing errors are Russian.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from bambu_mcp.catalogue import Line
from bambu_mcp.manifest import FIT_KEYS, CalibrationInfo
from bambu_mcp.store.models import CalibrationRun, Spool
from bambu_profiles.filament_keys import KEYS, FilamentKeyError, check_values

KINDS = ("temp_tower", "retraction", "fit")
# The default process per nozzle a run job is sliced with (spec item 12): no goal, no variant.
RUN_PROCESS = {"0.4": "0.20mm Standard @BBL P2S"}
TOWER_STEP_C = 5
TOWER_STEP_RANGE = (1, 20)  # cad-workshop temp-tower STEP_RANGE
TOWER_BLOCKS = (2, 12)  # cad-workshop temp-tower BLOCKS_RANGE
RETRACTION_STEP = 0.2
RETRACTION_DEFAULTS = {"PLA": (0.2, 1.2)}  # every other material: OTHER_RETRACTION
OTHER_RETRACTION = (0.2, 1.4)
RETRACTION_VALUES = (1, 10)
RETRACTION_VARIABLES = {"length": "filament_retraction_length", "speed": "filament_retraction_speed"}
TOWER_VARIABLE = "nozzle_temperature"
# The fit coupons a run takes and their own default range (cad-workshop cadlib/coupon.py FEATURES),
# feature -> (printer.toml key, (from, to, step)).
FIT_FEATURES = {
    "hole": ("hole_clearance_mm", (0.0, 0.5, 0.1)),
    "press": ("press_fit_mm", (0.0, 0.25, 0.05)),
    "slide": ("slide_fit_mm", (0.05, 0.4, 0.05)),
    "magnet": ("magnet_fit_mm", (0.0, 0.3, 0.05)),
    "thread": ("thread_clearance_mm", (0.1, 0.4, 0.05)),
}
assert tuple(k for k, _ in FIT_FEATURES.values()) == FIT_KEYS
FIT_MAX_MM = 2.0
FIT_SAMPLES = (1, 30)
_TEMP = KEYS[TOWER_VARIABLE]


def run_process(nozzle: str) -> str:
    """The pinned process of a run on ``nozzle``. ``ValueError`` for a nozzle without one."""
    process = RUN_PROCESS.get(nozzle)
    if process is None:
        raise ValueError(f"калибровка пока только для сопла {', '.join(RUN_PROCESS)}, а стоит {nozzle}")
    return process


def _whole(value: float | None, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
        raise ValueError(f"{name} для башни: целое число градусов, а не {value!r}")
    return int(value)


def plan_tower(line: Line, start: float | None, stop: float | None, step: float | None = None) -> tuple[int, ...]:
    """Tower temperatures hottest first: ``start`` down to ``stop`` by ``step`` (default 5 °C).
    Defaults from the line's catalogue ``nozzle_c`` range (unverified is fine: it only sets the
    test range), clamped to the registry range. ``ValueError`` in Russian."""
    hot, cold, by = _whole(start, "start"), _whole(stop, "stop"), _whole(step, "step")
    by = TOWER_STEP_C if by is None else by
    if not TOWER_STEP_RANGE[0] <= by <= TOWER_STEP_RANGE[1]:
        raise ValueError(f"шаг башни {by}: от {TOWER_STEP_RANGE[0]} до {TOWER_STEP_RANGE[1]} °C")
    if hot is None or cold is None:
        if line.nozzle_c is None:
            raise ValueError(
                f"у линии {line.id} нет диапазона температур сопла в каталоге: укажи start и stop"
            )
        low, high = line.nozzle_c
        hot = high if hot is None else hot
        cold = low if cold is None else cold
    hot, cold = max(hot, cold), min(hot, cold)
    hot = int(min(max(hot, _TEMP.low), _TEMP.high))
    cold = int(min(max(cold, _TEMP.low), _TEMP.high))
    values = tuple(range(hot, cold - 1, -by))
    if not TOWER_BLOCKS[0] <= len(values) <= TOWER_BLOCKS[1]:
        raise ValueError(
            f"башня {hot}-{cold} с шагом {by} даёт {len(values)} блоков, "
            f"нужно от {TOWER_BLOCKS[0]} до {TOWER_BLOCKS[1]}: поменяй start, stop или step"
        )
    return values


def _series(start: float, stop: float, step: float, digits: int) -> list[float]:
    """start, start + step ... stop inclusive, as cad-workshop's coupon ``values`` steps."""
    if step <= 0:
        raise ValueError("шаг должен быть больше нуля")
    if stop < start:
        start, stop = stop, start
    n = int(math.floor((stop - start) / step + 1e-6)) + 1
    return [round(start + i * step, digits) for i in range(n)]


def plan_retraction(
    material: str,
    values: Sequence[float] | None = None,
    start: float | None = None,
    stop: float | None = None,
    step: float | None = None,
    variable: str = "length",
) -> tuple[float | int, ...]:
    """The retraction values of a run, ascending, each checked against the registry. Length defaults
    by material (PLA 0.2-1.2, every other 0.2-1.4, step 0.2). A speed run has no defaults."""
    key = RETRACTION_VARIABLES.get(variable)
    if key is None:
        raise ValueError(f"variable: length или speed, а не {variable!r}")
    if values:
        raw = list(values)
    elif variable == "speed" and None in (start, stop, step):
        raise ValueError("для прогона скорости ретракта (speed) укажи values или start, stop и step")
    else:
        low, high = RETRACTION_DEFAULTS.get(material.strip().upper(), OTHER_RETRACTION)
        raw = _series(low if start is None else start, high if stop is None else stop,
                      RETRACTION_STEP if step is None else step, 2)
    try:
        checked = [check_values({key: v})[key] for v in raw]
    except FilamentKeyError as e:
        raise ValueError(f"значение вне допустимого: {e}") from None
    out = sorted({round(v, 2) if isinstance(v, float) else v for v in checked})
    if not RETRACTION_VALUES[0] <= len(out) <= RETRACTION_VALUES[1]:
        raise ValueError(f"в прогоне ретракта от {RETRACTION_VALUES[0]} до {RETRACTION_VALUES[1]} значений, а вышло {len(out)}")
    return tuple(out)


def fit_values(
    feature: str, start: float | None = None, stop: float | None = None, step: float | None = None
) -> tuple[float, ...]:
    """The samples of a fit coupon: the given range, else the coupon's own (0.001 mm, as cad-workshop)."""
    if feature not in FIT_FEATURES:
        raise ValueError(f"feature: одна из {', '.join(FIT_FEATURES)}, а не {feature!r}")
    lo, hi, st = FIT_FEATURES[feature][1]
    first, last, by = (lo if start is None else start), (hi if stop is None else stop), (st if step is None else step)
    for name, v in (("start", first), ("stop", last), ("step", by)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= FIT_MAX_MM:
            raise ValueError(f"{name} для купона: число мм от 0 до {FIT_MAX_MM:g}")
    if first > last:
        raise ValueError("start купона больше stop")
    out = tuple(_series(float(first), float(last), float(by), 3))
    if not FIT_SAMPLES[0] <= len(out) <= FIT_SAMPLES[1]:
        raise ValueError(f"на купоне от {FIT_SAMPLES[0]} до {FIT_SAMPLES[1]} образцов, а вышло {len(out)}")
    return out


def tower_job_temps(info: CalibrationInfo) -> tuple[int, tuple[tuple[float, int], ...]]:
    """The first (bottom) section's temperature and (z_from_mm, temp) of every section above it."""
    if info.test != "temp_tower" or not info.sections:
        raise ValueError("not a temperature tower")
    first = int(info.sections[0][2])
    return first, tuple((float(z), int(v)) for z, _top, v in info.sections[1:])


def guard_lines(run: CalibrationRun, spool_in_slot: Spool | None) -> list[str]:
    """Why a run job must not print now: empty when the run is ready and its spool is in the slot."""
    if run.status != "ready":
        return [f"прогон #{run.id} закрыт, задание не печатаю" if not run.open
                else f"прогон #{run.id} ещё собирается, задание не печатаю"]
    if spool_in_slot is None:
        return [f"прогон #{run.id} для катушки {run.spool_id}, в слоте нет катушки"]
    if spool_in_slot.id != run.spool_id:
        return [f"прогон #{run.id} для катушки {run.spool_id}, в слоте катушка {spool_in_slot.id}"]
    return []


def _fmt(v: float | int) -> str:
    return f"{v:g}"


def values_text(values: Sequence[float | int]) -> str:
    """'260-230 step 5' for an even series of three or more, else the values by comma."""
    if len(values) >= 3:
        steps = {round(b - a, 6) for a, b in zip(values, values[1:])}
        if len(steps) == 1:
            return f"{_fmt(values[0])}-{_fmt(values[-1])} step {_fmt(abs(steps.pop()))}"
    return ", ".join(_fmt(v) for v in values)


_KIND_TEXT = {"temp_tower": "temp tower", "retraction": "retraction", "fit": "fit"}


def calibration_test_text(run: CalibrationRun) -> str:
    """The calibration's ``test``: the run, its values and the process it was measured under."""
    kind = _KIND_TEXT.get(run.kind, run.kind)
    if run.variable == RETRACTION_VARIABLES["speed"]:
        kind = "retraction speed"
    values = run.plan.get("values") or []
    return f"{kind} run #{run.id}, {values_text(values)}, {run.process}"


def planned(run: CalibrationRun) -> list[float | int]:
    return list(run.plan.get("values") or [])


def in_plan(run: CalibrationRun, value: float) -> float | int | None:
    """The planned value equal to ``value`` (to 0.001), None when the plan has none."""
    return next((v for v in planned(run) if abs(v - value) < 1e-3), None)
