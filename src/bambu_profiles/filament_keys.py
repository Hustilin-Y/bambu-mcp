"""Registry of Bambu Studio filament preset keys the service and the slice-agent may set.

Both sides validate calibration values against ``KEYS``, so an out-of-range value or an unknown
key never reaches a generated preset. Stdlib only.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Key:
    name: str
    kind: Literal["float", "int"]
    low: float
    high: float


class FilamentKeyError(ValueError):
    """A filament key is unknown or its value is invalid. The message names the key."""


def _keys() -> dict[str, Key]:
    rows: list[Key] = [
        Key("filament_flow_ratio", "float", 0.7, 1.3),
        Key("pressure_advance", "float", 0.0, 0.3),
        Key("filament_max_volumetric_speed", "float", 1, 60),
    ]
    for name in (
        "nozzle_temperature",
        "nozzle_temperature_initial_layer",
        "nozzle_temperature_range_low",
        "nozzle_temperature_range_high",
    ):
        rows.append(Key(name, "int", 150, 320))
    for plate in ("hot_plate_temp", "textured_plate_temp", "cool_plate_temp", "eng_plate_temp"):
        rows.append(Key(plate, "int", 0, 120))
        rows.append(Key(f"{plate}_initial_layer", "int", 0, 120))
    rows += [
        Key("filament_retraction_length", "float", 0, 10),
        Key("filament_retraction_speed", "int", 1, 120),
        Key("fan_min_speed", "int", 0, 100),
        Key("fan_max_speed", "int", 0, 100),
        Key("overhang_fan_speed", "int", 0, 100),
        Key("filament_density", "float", 0.5, 3.0),
        Key("slow_down_layer_time", "int", 0, 60),
    ]
    return {k.name: k for k in rows}


KEYS: Mapping[str, Key] = _keys()


def _check_one(key: Key, value: object) -> float | int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FilamentKeyError(f"{key.name}: expected a number, got {value!r}")
    if isinstance(value, float) and not math.isfinite(value):
        raise FilamentKeyError(f"{key.name}: value must be finite, got {value!r}")
    if not key.low <= value <= key.high:
        raise FilamentKeyError(f"{key.name}: {value!r} is outside {key.low}..{key.high}")
    if key.kind == "int":
        if value != int(value):
            raise FilamentKeyError(f"{key.name}: expected an integer, got {value!r}")
        return int(value)
    return float(value)


def check_values(values: Mapping[str, object]) -> dict[str, float | int]:
    """Validate ``values`` against the registry. Raises FilamentKeyError naming the key."""
    out: dict[str, float | int] = {}
    for name, value in values.items():
        key = KEYS.get(name)
        if key is None:
            raise FilamentKeyError(f"{name}: unknown filament key")
        out[name] = _check_one(key, value)
    return out


def _fmt(value: float | int) -> str:
    if isinstance(value, int):
        return str(value)
    return f"{value:.10g}"


def preset_values(values: Mapping[str, float | int]) -> dict[str, list[str]]:
    """Studio form of validated values: one-element string lists, no trailing zeros."""
    checked = check_values(values)
    out = {name: [_fmt(v)] for name, v in checked.items()}
    if "pressure_advance" in out:
        out["enable_pressure_advance"] = ["1"]
    return out
