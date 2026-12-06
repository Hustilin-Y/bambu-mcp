"""The compiler plan: a part's roles and the print goal to overrides, a 3MF directive and summary lines."""

from __future__ import annotations

import pytest

from bambu_mcp.compiler import MAX_ZONES, RolePlan, Small, plan_roles
from bambu_mcp.rolemap import RoleFacts, RoleMap, Zone

ZONE = Zone("mating", "press", (1.0, 1.0, -3.0), (13.0, 13.0, 33.0), False)


def _areas(**kw: float) -> dict[str, float]:
    return {role: kw.get(role, 0.0) for role in ("bed", "mating", "thread", "cosmetic", "hidden", "seam")}


def _facts(share: float = 0.8, cover: float = 1.0, top: float = 144.0, topmost: float = 144.0) -> RoleFacts:
    return RoleFacts(height_mm=30.0, cosmetic_share=share, seam_cover=cover, cosmetic_bed_mm2=0.0,
                     cosmetic_top_mm2=top, cosmetic_topmost_mm2=topmost)


@pytest.fixture
def seam_part():
    rm = RoleMap(12, {"bed": (0, 2), "cosmetic": (2, 10), "seam": (10, 12)},
                 _areas(bed=144.0, cosmetic=1440.0, seam=72.0), (ZONE,))
    return rm, _facts()


@pytest.fixture
def plain_cosmetic_part():
    rm = RoleMap(12, {"bed": (0, 2), "cosmetic": (2, 12)}, _areas(bed=144.0, cosmetic=1584.0), ())
    return rm, _facts(cover=0.0)


@pytest.fixture
def touching_zone_part():
    zone = Zone("thread", None, (1.0, 1.0, 0.0), (5.0, 5.0, 10.0), True)
    rm = RoleMap(12, {"bed": (0, 2), "cosmetic": (2, 10), "seam": (10, 12)},
                 _areas(bed=144.0, cosmetic=1440.0, seam=72.0), (zone,))
    return rm, _facts()


@pytest.fixture
def mostly_hidden_part():
    rm = RoleMap(12, {"bed": (0, 2), "cosmetic": (2, 4), "hidden": (4, 12)},
                 _areas(bed=144.0, cosmetic=144.0, hidden=1440.0), ())
    return rm, _facts(share=0.1, cover=0.0)


def plan(rm_facts, goal="balanced", settings=None, fixed=(), **kw):
    rm, facts = rm_facts
    return plan_roles(rm, facts, goal=goal, settings=settings or {"wall_loops": 2}, fixed=fixed,
                      file_sha256="a" * 64, height_mm=30.0, **kw)


def test_speed_paints_and_reinforces_only(seam_part):
    p = plan(seam_part, goal="speed")
    assert p.overrides == {}
    assert p.directive["paint"] == {"enforce": [[10, 12]], "block": [[2, 10]]}
    assert p.directive["modifiers"][0]["wall_loops"] == 4


def test_directive_shape(seam_part):
    p = plan(seam_part, goal="speed")
    assert p.directive == {
        "file_sha256": "a" * 64, "triangles": 12,
        "paint": {"enforce": [[10, 12]], "block": [[2, 10]]},
        "modifiers": [{"min": [1.0, 1.0, -3.0], "max": [13.0, 13.0, 33.0], "wall_loops": 4}],
        "copies": 1, "tower": None}
    assert p.lines == ("шов в канале", "4 стенки у отверстий и резьбы (1)")


def test_balanced_adds_acceleration_not_scarf_when_a_seam_zone_exists(seam_part):
    p = plan(seam_part)
    assert p.overrides == {"outer_wall_acceleration": 2000}
    assert "внешняя стенка плавнее (ускорение 2000)" in p.lines
    assert "скошенный шов" not in p.lines


def test_fallback_counts_as_balanced(seam_part):
    assert plan(seam_part, goal="fallback").overrides == {"outer_wall_acceleration": 2000}


def test_balanced_scarf_without_a_seam_zone(plain_cosmetic_part):
    p = plan(plain_cosmetic_part)
    assert p.overrides == {"outer_wall_acceleration": 2000, "seam_slope_type": "all"}
    assert p.directive is None or p.directive["paint"]["block"] == []
    assert "скошенный шов" in p.lines


def test_short_seam_neither_blocks_nor_skips_the_scarf(seam_part):
    rm, _ = seam_part
    p = plan((rm, _facts(cover=0.5)))
    assert p.directive["paint"] == {"enforce": [[10, 12]], "block": []}
    assert p.overrides == {"outer_wall_acceleration": 2000, "seam_slope_type": "all"}


def test_hidden_only_paint(mostly_hidden_part):
    p = plan(mostly_hidden_part)
    assert p.directive["paint"] == {"enforce": [[4, 12]], "block": []}
    assert p.lines == ("шов в скрытых гранях",)


def test_quality_irons_a_cosmetic_flat_top(seam_part):
    p = plan(seam_part, goal="quality")
    assert p.overrides["ironing_type"] == "topmost"
    assert "разглаживание верха" in p.lines


def test_quality_irons_top_when_not_all_is_topmost(seam_part):
    rm, _ = seam_part
    assert plan((rm, _facts(top=300.0, topmost=144.0)), goal="quality").overrides["ironing_type"] == "top"


def test_quality_skips_a_small_top(seam_part):
    rm, _ = seam_part
    p = plan((rm, _facts(top=50.0, topmost=50.0)), goal="quality")
    assert "ironing_type" not in p.overrides
    assert "разглаживание верха" not in p.lines


def test_owner_keys_win(seam_part):
    p = plan(seam_part, goal="quality", fixed={"outer_wall_acceleration", "ironing_type"})
    assert "outer_wall_acceleration" not in p.overrides and "ironing_type" not in p.overrides
    assert not any("разглаж" in line or "ускорен" in line for line in p.lines)


def test_owner_scarf_key_wins(plain_cosmetic_part):
    p = plan(plain_cosmetic_part, fixed={"seam_slope_type"})
    assert "seam_slope_type" not in p.overrides and "скошенный шов" not in p.lines


def test_zones_never_lower_walls(seam_part):
    p = plan(seam_part, settings={"wall_loops": 4})
    assert p.directive["modifiers"] == []
    assert not any("отверстий" in line or "зон без стенок" in line for line in p.lines)


def test_zone_touching_a_cosmetic_face_is_skipped_and_counted(touching_zone_part):
    p = plan(touching_zone_part)
    assert p.directive["modifiers"] == []
    assert "зон без стенок у видимой грани: 1" in p.lines


def test_zones_over_the_cap_are_counted(seam_part):
    rm, facts = seam_part
    many = RoleMap(rm.triangles, rm.ranges, rm.areas_mm2, (ZONE,) * (MAX_ZONES + 3))
    p = plan((many, facts))
    assert len(p.directive["modifiers"]) == MAX_ZONES
    assert "зон без стенок сверх 64: 3" in p.lines
    assert all("—" not in line and ";" not in line for line in p.lines)
    assert f"4 стенки у отверстий и резьбы ({MAX_ZONES})" in p.lines


def test_not_cosmetic_heavy_gets_no_role_settings(mostly_hidden_part):
    assert plan(mostly_hidden_part, goal="quality").overrides == {}


def test_strength_keeps_its_own_logic(seam_part):
    assert plan(seam_part, goal="strength").overrides == {}


def test_small_choice_without_roles():
    p = plan_roles(None, None, goal="balanced", settings={}, fixed=(), file_sha256="a" * 64,
                   height_mm=8.0, small=Small(tower=True))
    assert p.directive["triangles"] is None and p.directive["tower"] == {"size_mm": 15.0, "height_mm": 8.0}
    assert p.directive["paint"] == {"enforce": [], "block": []} and p.directive["modifiers"] == []
    assert p.lines == ("башня для охлаждения",)


def test_copies_are_clamped():
    p = plan_roles(None, None, goal="balanced", settings={}, fixed=(), file_sha256="a" * 64,
                   height_mm=8.0, small=Small(copies=9))
    assert p.directive["copies"] == 4 and p.lines == ("4 копии на пластине",)


def test_nothing_to_do_is_no_directive():
    assert plan_roles(None, None, goal="balanced", settings={}, fixed=(), file_sha256="a" * 64,
                      height_mm=8.0) == RolePlan({}, None, ())
