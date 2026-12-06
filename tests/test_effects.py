from __future__ import annotations

import dataclasses

import pytest

from bambu_mcp.catalogue import Line
from bambu_mcp.effects import EFFECTS, effect_of


def _line_with(**kw) -> Line:
    return Line(id="x", brand="B", name="N", material="PLA", **kw)


def test_effect_table_matches_spec():
    assert set(EFFECTS) == {"plain", "natural", "silk", "matte", "metallic", "glitter", "wood", "marble", "glow", "cf", "gf"}
    assert EFFECTS["plain"].factor == EFFECTS["natural"].factor == 1.0
    assert {n for n, e in EFFECTS.items() if e.abrasive} == {"glow", "cf", "metallic", "glitter", "wood", "gf"}
    assert {n: e.factor for n, e in EFFECTS.items()} == {
        "plain": 1.0, "natural": 1.0, "matte": 0.8, "silk": 0.7, "metallic": 0.85, "glitter": 0.8,
        "wood": 0.6, "marble": 0.85, "glow": 0.8, "cf": 0.7, "gf": 0.8,
    }


def test_effect_of_colour_beats_line():
    line = _line_with(effect="matte", colour_effects={"glow-green": "glow"})
    assert effect_of(line, "glow-green") == (EFFECTS["glow"], "colour")
    assert effect_of(line, "black") == (EFFECTS["matte"], "line")
    assert effect_of(line, None) == (EFFECTS["matte"], "line")
    assert effect_of(None, None) == (EFFECTS["plain"], "default")
    assert effect_of(_line_with(), "black") == (EFFECTS["plain"], "default")


def test_colour_effects_are_read_only():
    line = _line_with(colour_effects={"a": "glow"})
    with pytest.raises(TypeError):
        line.colour_effects["b"] = "cf"  # type: ignore[index]
    assert dataclasses.replace(line, effect="silk").colour_effects == {"a": "glow"}
