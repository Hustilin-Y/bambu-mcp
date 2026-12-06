"""Candidate catalogue lines for a spool that has none yet. Read only: the owner confirms the link."""

from __future__ import annotations

import re

from bambu_mcp.catalogue import Catalogue, Line
from bambu_mcp.store.models import Spool

# Colour-name words (lower case) that point at a line tag.
_WORD_TAGS: dict[str, str] = {
    "шёлк": "silk", "шелк": "silk", "silk": "silk",
    "мат": "matte", "матовый": "matte", "matte": "matte",
}
_NON_LETTERS = re.compile(r"[^\w]+|[\d_]+")


def link_candidates(spool: Spool, catalogue: Catalogue, limit: int = 3) -> list[tuple[Line, list[str]]]:
    """Lines of the spool's brand and material, best first, each with the reasons it matched.

    Ranking: equal tray_info_idx, then colour-name words matching the line's tags, then researched
    lines, then id."""
    brand = spool.brand.strip().lower()
    material = spool.material.upper()
    words = list(dict.fromkeys(w for w in _NON_LETTERS.split(spool.color_name.lower()) if w in _WORD_TAGS))
    ranked: list[tuple[tuple[int, int, int, str], Line, list[str]]] = []
    for line in catalogue.lines.values():
        if line.brand.strip().lower() != brand or line.material != material:
            continue
        reasons = ["brand", "material"]
        tray = bool(spool.tray_info_idx) and line.tray_info_idx == spool.tray_info_idx
        if tray:
            reasons.append("tray_info_idx")
        hits = [w for w in words if _WORD_TAGS[w] in line.tags]
        reasons.extend(f"name word '{w}'" for w in hits)
        ranked.append(((not tray, -len(hits), not line.researched, line.id), line, reasons))
    ranked.sort(key=lambda item: item[0])
    return [(line, reasons) for _, line, reasons in ranked[:limit]]
