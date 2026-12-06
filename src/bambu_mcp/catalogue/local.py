"""The owner's local layer over the built-in catalogue.

A local entry is a dict of the same keys a TOML ``[[line]]`` has. For a built-in id it overrides only the
keys it sets (its ``spool`` list replaces kinds one by one, each a full spool kind), for a new id it must be
a complete line. Both go through the catalogue's own validation.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import TYPE_CHECKING, Any

from bambu_mcp.catalogue import Catalogue, CatalogueError, Line, _line, load_builtin

if TYPE_CHECKING:
    from bambu_mcp.store.db import Store

log = logging.getLogger(__name__)

_OPTIONAL = (
    "density", "nozzle_c", "bed_c", "base_preset", "tray_info_idx", "dry_c", "dry_h", "hygroscopic", "effect",
)


def _raw(line: Line) -> dict[str, Any]:
    """A built-in line as the dict ``_line`` parses."""
    raw: dict[str, Any] = {
        "id": line.id, "brand": line.brand, "name": line.name, "material": line.material,
        "tags": list(line.tags), "diameter_mm": line.diameter_mm, "notes": list(line.notes),
        "tips": list(line.tips),
        "sources": list(line.sources), "verified": line.verified, "researched": line.researched,
        "spool": [dataclasses.asdict(s) for s in line.spools],
    }
    for key in _OPTIONAL:
        value = getattr(line, key)
        if value is not None:
            raw[key] = list(value) if isinstance(value, tuple) else value
    if line.colour_effects:
        raw["colour_effects"] = dict(line.colour_effects)
    return raw


def _overlay(raw: dict[str, Any], local: dict) -> dict[str, Any]:
    out = {**raw, **{k: v for k, v in local.items() if k != "spool"}}
    if "spool" in local:
        new = local["spool"]
        if not isinstance(new, list) or not all(isinstance(s, dict) for s in new):
            raise ValueError("spool must be an array of tables")
        by_kind = {s["kind"]: s for s in raw.get("spool", [])}
        for s in new:
            by_kind[s.get("kind")] = s
        out["spool"] = list(by_kind.values())
    return out


def local_line(builtin: Catalogue, line_id: str, data: Any) -> Line:
    """One local entry applied to ``builtin``. ``CatalogueError`` naming the id when it is invalid."""
    try:
        if not isinstance(data, dict):
            raise ValueError("entry must be a table")
        if data.get("id", line_id) != line_id:
            raise ValueError(f"id {data['id']!r} differs from {line_id!r}")
        base = _raw(builtin.lines[line_id]) if line_id in builtin.lines else {"id": line_id}
        line = _line(_overlay(base, {**data, "id": line_id}))
    except ValueError as e:
        raise CatalogueError(f"local: {line_id}: {e}") from e
    return dataclasses.replace(line, local=True)


def merged(builtin: Catalogue, local: dict[str, dict]) -> Catalogue:
    """``builtin`` with the local entries applied. An invalid entry is left out (a built-in line
    keeps its repo values), logged, and named in ``broken``, so one bad row breaks nothing else;
    ``remove_catalogue_line`` or a valid ``add_catalogue_line`` repairs it."""
    lines = dict(builtin.lines)
    broken: dict[str, str] = {}
    for line_id, data in local.items():
        try:
            lines[line_id] = local_line(builtin, line_id, data)
        except CatalogueError as e:
            log.warning("catalogue: skipping invalid %s", e)
            broken[line_id] = str(e)
    return Catalogue(lines, broken)


def catalogue_for(store: Store) -> Catalogue:
    """The built-in catalogue with the store's local layer applied."""
    return merged(load_builtin(), store.local_lines())
