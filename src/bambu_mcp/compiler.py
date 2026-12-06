"""The compiler plan: a part's roles, its facts and the print goal turned into what the slice applies.

Pure: no I/O, no service. `plan_roles` returns extra global overrides (role settings are global only,
so the passport stays truthful and a role never beats the owner unseen), a JSON directive for the
slice-agent (seam paint, reinforce modifiers, copies, a cooling tower) and Russian fragments for the
slice summary. A role key is added only when no layer above role defaults (`fixed`) has it.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from bambu_mcp.rolemap import RoleFacts, RoleMap

ZONE_WALLS = 4
MAX_ZONES = 64
COSMETIC_HEAVY = 0.5
SEAM_COVER_MIN = 0.9
OUTER_ACCEL_COSMETIC = 2000
SCARF = "all"
IRON_MIN_MM2 = 100.0
TOWER_MM = 15.0
MAX_COPIES = 4

_TOPMOST_SHARE = 0.95  # this much of the cosmetic flat top on the topmost plane irons `topmost`
_DEFAULT_WALLS = 2  # Studio's process default when the resolved settings do not name wall_loops

# Goal tiers: which role settings a goal takes on a cosmetic-heavy part. Every goal paints the seam
# and reinforces the zones. "fallback" (no goal chosen) counts as balanced.
_ACCEL_GOALS = frozenset({"balanced", "fallback", "quality"})
_SCARF_GOALS = _ACCEL_GOALS
_IRON_GOALS = frozenset({"quality"})


@dataclass(frozen=True)
class Small:
    copies: int = 1
    tower: bool = False


@dataclass(frozen=True)
class RolePlan:
    overrides: dict[str, object]
    directive: dict | None
    lines: tuple[str, ...]


def _ironing(facts: RoleFacts) -> str | None:
    top, topmost = facts.cosmetic_top_mm2, facts.cosmetic_topmost_mm2
    if topmost >= IRON_MIN_MM2 and topmost >= _TOPMOST_SHARE * top:
        return "topmost"
    if top >= IRON_MIN_MM2:
        return "top"
    return None


def _role_settings(rm: RoleMap, facts: RoleFacts, goal: str, fixed: Collection[str],
                   seam_zone: bool) -> tuple[dict[str, object], list[str]]:
    overrides: dict[str, object] = {}
    lines: list[str] = []
    if facts.cosmetic_share < COSMETIC_HEAVY:
        return overrides, lines
    if goal in _SCARF_GOALS and not seam_zone and "seam_slope_type" not in fixed:
        overrides["seam_slope_type"] = SCARF
        lines.append("скошенный шов")
    if goal in _ACCEL_GOALS and "outer_wall_acceleration" not in fixed:
        overrides["outer_wall_acceleration"] = OUTER_ACCEL_COSMETIC
        lines.append(f"внешняя стенка плавнее (ускорение {OUTER_ACCEL_COSMETIC})")
    if goal in _IRON_GOALS and "ironing_type" not in fixed:
        iron = _ironing(facts)
        if iron is not None:
            overrides["ironing_type"] = iron
            lines.append("разглаживание верха")
    return overrides, lines


def _paint(rm: RoleMap, seam_zone: bool) -> tuple[dict[str, list[list[int]]], list[str]]:
    seam, hidden = rm.ranges.get("seam"), rm.ranges.get("hidden")
    enforce = [list(r) for r in (seam, hidden) if r is not None]
    cosmetic = rm.ranges.get("cosmetic")
    block = [list(cosmetic)] if seam_zone and cosmetic is not None else []
    lines = ["шов в канале"] if seam else ["шов в скрытых гранях"] if hidden else []
    return {"enforce": enforce, "block": block}, lines


def _modifiers(rm: RoleMap, wall_loops: int) -> tuple[list[dict], list[str]]:
    if wall_loops >= ZONE_WALLS:
        return [], []
    clear = [z for z in rm.zones if not z.touches_cosmetic]
    touching = len(rm.zones) - len(clear)
    kept, over = clear[:MAX_ZONES], len(clear) - min(len(clear), MAX_ZONES)
    modifiers = [{"min": list(z.lo), "max": list(z.hi), "wall_loops": ZONE_WALLS} for z in kept]
    lines = []
    if modifiers:
        lines.append(f"{ZONE_WALLS} стенки у отверстий и резьбы ({len(modifiers)})")
    # The count goes last: "N зон" would need the plural form (compiler cannot import messages._plural,
    # messages -> evaluation -> compiler is a cycle).
    if touching:
        lines.append(f"зон без стенок у видимой грани: {touching}")
    if over:
        lines.append(f"зон без стенок сверх {MAX_ZONES}: {over}")
    return modifiers, lines


def plan_roles(rm: RoleMap | None, facts: RoleFacts | None, *, goal: str, settings: Mapping[str, object],
               fixed: Collection[str], file_sha256: str, height_mm: float, small: Small = Small()) -> RolePlan:
    """Plan what the roles and the small-part choice add to a slice. See the module docstring."""
    overrides: dict[str, object] = {}
    lines: list[str] = []
    paint: dict[str, list[list[int]]] = {"enforce": [], "block": []}
    modifiers: list[dict] = []
    if rm is not None:
        # The seam zone is the `seam` role, and only when it runs along nearly the whole height.
        seam_zone = "seam" in rm.ranges and facts is not None and facts.seam_cover >= SEAM_COVER_MIN
        paint, paint_lines = _paint(rm, seam_zone)
        lines += paint_lines
        if facts is not None:
            overrides, role_lines = _role_settings(rm, facts, goal, fixed, seam_zone)
            lines += role_lines
        walls = settings.get("wall_loops", _DEFAULT_WALLS)
        modifiers, zone_lines = _modifiers(rm, int(walls))  # type: ignore[call-overload]
        lines += zone_lines
    copies = max(1, min(MAX_COPIES, small.copies))
    if copies > 1:
        lines.append(f"{copies} копии на пластине")
    tower = {"size_mm": TOWER_MM, "height_mm": height_mm} if small.tower else None
    if tower is not None:
        lines.append("башня для охлаждения")
    if not (paint["enforce"] or paint["block"] or modifiers or copies > 1 or tower):
        return RolePlan(overrides, None, tuple(lines))
    directive = {
        "file_sha256": file_sha256,
        "triangles": rm.triangles if rm is not None else None,
        "paint": paint,
        "modifiers": modifiers,
        "copies": copies,
        "tower": tower,
    }
    return RolePlan(overrides, directive, tuple(lines))
