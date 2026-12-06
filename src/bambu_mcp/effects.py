"""Filament effects: what a surface or filler effect does to part strength, and whether it wears a nozzle.

The factors are estimates (a multiplier on the plain filament's strength), not measurements. A line
states its effect (``Line.effect``), a colour of the line may override it (``Line.colour_effects``,
colour slug -> effect). ``effect_of`` resolves the one that applies.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bambu_mcp.catalogue import Line


@dataclass(frozen=True)
class Effect:
    name: str
    factor: float  # strength multiplier against the plain filament, an estimate
    abrasive: bool  # wears a brass nozzle
    label_ru: str


EFFECTS: Mapping[str, Effect] = MappingProxyType(
    {
        e.name: e
        for e in (
            Effect("plain", 1.0, False, "обычный"),
            Effect("natural", 1.0, False, "натуральный"),
            Effect("matte", 0.8, False, "матовый"),
            Effect("silk", 0.7, False, "шёлк"),
            Effect("metallic", 0.85, True, "металлик"),
            Effect("glitter", 0.8, True, "с блёстками"),
            Effect("wood", 0.6, True, "с древесным наполнителем"),
            Effect("marble", 0.85, False, "мрамор"),
            Effect("glow", 0.8, True, "светящийся"),
            Effect("cf", 0.7, True, "с углеволокном"),
            Effect("gf", 0.8, True, "со стекловолокном"),
        )
    }
)


def effect_of(line: Line | None, colour_slug: str | None) -> tuple[Effect, str]:
    """The effect that applies and where it came from: ``colour`` (the colour's own entry), ``line``
    (the line's effect) or ``default`` (nothing stated: plain)."""
    if line is not None:
        if colour_slug is not None and colour_slug in line.colour_effects:
            return EFFECTS[line.colour_effects[colour_slug]], "colour"
        if line.effect is not None:
            return EFFECTS[line.effect], "line"
    return EFFECTS["plain"], "default"
