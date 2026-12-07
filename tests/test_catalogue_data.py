"""The shipped catalogue data: both brands imported, the owner's core lines researched."""

import re

import pytest

from bambu_mcp.catalogue import HYGROSCOPIC, SPOOL_KINDS, load_builtin
from bambu_mcp.effects import EFFECTS

CYRILLIC = re.compile("[А-Яа-яЁё]")
TARE_SOURCES = {"maker", "community", "spoolmandb"}

RESEARCHED = [
    "sunlu-petg",
    "sunlu-pla",
    "sunlu-pla-plus",
    "sunlu-pla-plus-2-0",
    "sunlu-silk-pla-plus",
    "sunlu-matte-pla",
    "sunlu-high-speed-pla",
    "sunlu-petg-2-0",
    "sunlu-high-speed-matte-petg",
    "elegoo-pla",
    "elegoo-pla-plus",
    "elegoo-silk-pla",
    "elegoo-matte-pla",
    "elegoo-rapid-pla-plus",
    "elegoo-pro-petg",
    "elegoo-rapid-petg",
]


def test_builtin_has_both_brands():
    cat = load_builtin()
    assert len(cat.find(brand="SUNLU")) >= 30
    assert len(cat.find(brand="ELEGOO")) >= 9


def test_every_line_has_a_source_and_known_tare_sources():
    for line in load_builtin().lines.values():
        assert line.sources, line.id
        assert line.verified is False, line.id
        for s in line.spools:
            assert s.kind in SPOOL_KINDS
            assert s.tare_source in TARE_SOURCES, (line.id, s.tare_source)


@pytest.mark.parametrize("line_id", RESEARCHED)
def test_researched_lines(line_id):
    line = load_builtin().get(line_id)
    assert line.researched is True
    assert len(line.sources) >= 1
    assert line.spools, "a researched line names at least one spool kind"
    for s in line.spools:
        assert s.tare_source != "spoolmandb", s.kind
    assert line.dry_c is not None
    assert line.dry_h is not None
    assert line.base_preset
    assert line.tray_info_idx
    assert line.notes
    assert line.hygroscopic in HYGROSCOPIC
    assert 1 <= len(line.tips) <= 3
    for tip in line.tips:
        assert CYRILLIC.search(tip), tip
        assert len(tip) <= 140, tip


def test_researched_list_matches_the_catalogue():
    flagged = sorted(i for i, line in load_builtin().lines.items() if line.researched)
    assert flagged == sorted(RESEARCHED)

_EFFECT_WORDS = {"cf": ("cf", "carbon"), "gf": ("gf", "glass")}
_EFFECT_ALLOWLIST: dict[str, str] = {}  # line id -> why its effect is not in the name


def test_builtin_effects():
    cat = load_builtin()
    assert cat.get("sunlu-silk-pla-plus").effect == "silk"
    assert cat.get("elegoo-paht-cf").effect == "cf"
    assert cat.get("sunlu-pla").effect is None
    assert cat.get("sunlu-pa6-gf").effect == cat.get("sunlu-abs-gf").effect == "gf"
    for line in cat.lines.values():  # an effect is stated only where name or tags say it
        assert line.effect is None or line.effect in EFFECTS
        if line.effect is not None and line.id not in _EFFECT_ALLOWLIST:  # a tag alone does not state an effect
            words = _EFFECT_WORDS.get(line.effect, (line.effect,))
            assert any(w in line.name.lower() for w in words), f"{line.id}: effect {line.effect} not in the name"
