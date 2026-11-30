"""Spool defaults and empty-spool tare derived from catalogue lines."""

from __future__ import annotations

from typing import Any

from bambu_mcp.catalogue import Catalogue, Line
from bambu_mcp.store.models import Spool


def spool_defaults(line: Line, kind: str | None) -> dict[str, Any]:
    """Spool fields a line implies. A line selling several kinds needs one named."""
    sold = ", ".join(s.kind for s in line.spools)
    if kind is None:
        if len(line.spools) == 1:
            chosen = line.spools[0]
        elif not line.spools:
            raise ValueError(f"line {line.id} has no spool kinds")
        else:
            raise ValueError(f"line {line.id} sells several spool kinds: {sold}; name one")
    else:
        chosen = line.spool(kind)
        if chosen is None:
            raise ValueError(f"line {line.id} does not sell spool kind {kind!r}, it sells: {sold}")
    return {
        "brand": line.brand,
        "material": line.material,
        "net_g": chosen.net_g,
        "tare_g": chosen.tare_g,
        "tare_source": chosen.tare_source if line.local else "catalogue",
        "spool_kind": chosen.kind,
    }


def effective_tare(spool: Spool, catalogue: Catalogue) -> tuple[float, str] | None:
    """(tare_g, source): the spool's own tare first, else its line's kind tare, else None."""
    if spool.tare_g is not None:
        return spool.tare_g, spool.tare_source or "measured"
    if spool.line_id is None or spool.spool_kind is None:
        return None
    try:
        line = catalogue.get(spool.line_id)
    except KeyError:
        return None
    kind = line.spool(spool.spool_kind)
    if kind is None:
        return None
    return kind.tare_g, kind.tare_source if line.local else "catalogue"
