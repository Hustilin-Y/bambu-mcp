"""Per-layer nozzle temperatures for a temperature tower (filament KB stage 5, spec section 7 item 2).

The slice job's ``layer_temps`` lists, for every tower section above the first, the height it starts
at and its temperature. ``write_json`` puts them in a file for the Studio CLI's ``--load-custom-gcodes``
(``{"mode", "gcodes": [{"type": "Custom", "print_z", "extruder", "color", "extra"}]}``), which replaces
the plate's per-layer custom G-code map. The CLI ignores ``Metadata/custom_gcode_per_layer.xml`` in a 3MF
it did not write (checked live 2026-12-07 on Studio 02.08 with a cad-workshop 3MF), so that member is
not used. ``--skip-modified-gcodes`` would drop these events: the runner never passes it.

Only ``M104 S<int>`` is ever written, the int in the registry range of ``nozzle_temperature``.
"""

from __future__ import annotations

import math
import json
from collections.abc import Sequence
from pathlib import Path

from bambu_profiles.filament_keys import KEYS

JSON_NAME = "layer_temps.json"  # the --load-custom-gcodes file in the work dir
MAX_ITEMS = 20
MAX_Z_MM = 400.0
_TEMP = KEYS["nozzle_temperature"]


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def parse(raw: object) -> tuple[tuple[float, int], ...]:
    """``[{"z_from_mm": z, "temp": t}, ...]`` as ((z, t), ...). ``ValueError`` with a short text."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ITEMS:
        raise ValueError(f"layer_temps must be a list of 1..{MAX_ITEMS} entries")
    out: list[tuple[float, int]] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"z_from_mm", "temp"}:
            raise ValueError("layer_temps entries must be {z_from_mm, temp}")
        z, temp = item["z_from_mm"], item["temp"]
        if not _is_number(z) or not 0 < z <= MAX_Z_MM:
            raise ValueError(f"layer_temps z_from_mm must be a number in (0, {MAX_Z_MM:g}]")
        if not _is_int(temp) or not _TEMP.low <= temp <= _TEMP.high:
            raise ValueError(f"layer_temps temp must be an integer {_TEMP.low:g}..{_TEMP.high:g}")
        if out and z <= out[-1][0]:
            raise ValueError("layer_temps must be in ascending z_from_mm")
        out.append((float(z), temp))
    return tuple(out)


def top_z(z_from: float, first_layer_h: float, layer_h: float) -> float:
    """The print_z of the first layer whose bottom is at or above ``z_from``.

    Layer k prints at ``first_layer_h + k * layer_h`` (k = 0 is the first layer), its bottom is the
    layer below's print_z. Rounded to 0.001 mm, as Studio compares heights."""
    if first_layer_h <= 0 or layer_h <= 0:
        raise ValueError("layer heights must be positive")
    n = max(0, math.ceil(round((z_from - first_layer_h) / layer_h, 6)))
    return round(first_layer_h + (n + 1) * layer_h, 3)


def gcode_json(items: Sequence[tuple[float, int]], first_layer_h: float, layer_h: float) -> str:
    """The ``--load-custom-gcodes`` file: one Custom event per section, on its first layer."""
    events: list[dict[str, object]] = []
    seen: set[float] = set()
    for z, temp in items:
        if not _is_int(temp) or not _TEMP.low <= temp <= _TEMP.high:
            raise ValueError(f"layer temperature {temp!r} is outside {_TEMP.low:g}..{_TEMP.high:g}")
        at = top_z(z, first_layer_h, layer_h)
        if at in seen:
            raise ValueError(f"two tower sections start on the layer at {at:g} mm")
        seen.add(at)
        events.append({"type": "Custom", "print_z": at, "extruder": 1, "color": "", "extra": f"M104 S{temp}"})
    return json.dumps({"mode": "SingleExtruder", "gcodes": events})


def write_json(dst: Path, items: Sequence[tuple[float, int]], first_layer_h: float, layer_h: float) -> None:
    """Write ``gcode_json`` to ``dst``; ``ValueError`` leaves nothing there."""
    text = gcode_json(items, first_layer_h, layer_h)
    dst.write_text(text, encoding="utf-8")


def process_heights(process: dict, overrides: dict[str, object]) -> tuple[float, float]:
    """(first layer height, layer height) of a flattened process preset; an override of
    ``layer_height`` wins. ``ValueError`` when the preset has no usable values."""

    def number(key: str) -> float:
        raw = process.get(key)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        try:
            value = float(raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError(f"the process preset has no usable {key}") from None
        if not math.isfinite(value) or not 0 < value <= 2:
            raise ValueError(f"the process preset has no usable {key}")
        return value

    layer = overrides.get("layer_height")
    layer_h = float(layer) if _is_number(layer) and 0 < layer <= 2 else number("layer_height")  # type: ignore[operator, arg-type]
    return number("initial_layer_print_height"), layer_h
