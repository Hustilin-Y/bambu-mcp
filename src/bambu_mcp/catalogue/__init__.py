"""Filament catalogue: the lines (brand + product) the knowledge base knows, one TOML file per brand.

``parse_lines(text, origin)`` validates one TOML document (``[[line]]`` tables with nested
``[[line.spool]]``), ``merge`` joins documents into a ``Catalogue``, ``load_builtin`` reads every
``data/*.toml`` of this package. Any bad value raises ``CatalogueError`` naming the origin and line.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from importlib.resources.abc import Traversable
from types import MappingProxyType
from typing import Any

from bambu_mcp.effects import EFFECTS
from bambu_mcp.printer.link import TRAY_TYPES

SPOOL_KINDS: tuple[str, ...] = ("plastic", "cardboard", "refill")
HYGROSCOPIC: tuple[str, ...] = ("low", "medium", "high")
# Material defaults when a line states no level of its own (PLA family and anything else: low).
_HYGROSCOPIC_BY_MATERIAL = MappingProxyType(
    {"PA": "high", "PC": "high", "TPU": "high", "PVA": "high",
     "PETG": "medium", "PETG-CF": "medium", "ABS": "medium", "ASA": "medium"}
)
TIP_MAX_CHARS = 140
TIP_MAX_COUNT = 3
_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_LINE_KEYS = frozenset(
    {
        "id", "brand", "name", "material", "tags", "diameter_mm", "density", "nozzle_c", "bed_c",
        "base_preset", "tray_info_idx", "dry_c", "dry_h", "hygroscopic", "notes", "tips", "sources",
        "spool", "verified", "researched", "effect", "colour_effects",
    }
)
_SPOOL_KEYS = frozenset({"kind", "net_g", "tare_g", "tare_source"})


class CatalogueError(ValueError):
    """A catalogue document or line that fails validation."""


@dataclass(frozen=True)
class SpoolKind:
    kind: str
    net_g: float
    tare_g: float
    tare_source: str


@dataclass(frozen=True)
class Line:
    id: str
    brand: str
    name: str
    material: str
    tags: tuple[str, ...] = ()
    diameter_mm: float = 1.75
    density: float | None = None
    nozzle_c: tuple[int, int] | None = None
    bed_c: tuple[int, int] | None = None
    base_preset: str | None = None
    tray_info_idx: str | None = None
    dry_c: int | None = None
    dry_h: float | None = None
    hygroscopic: str | None = None
    notes: tuple[str, ...] = ()
    tips: tuple[str, ...] = ()  # short Russian hints for the owner, notes stay English research
    sources: tuple[str, ...] = ()
    spools: tuple[SpoolKind, ...] = ()
    verified: bool = False
    researched: bool = False
    local: bool = False
    effect: str | None = None  # a key of EFFECTS, None: the line does not state one
    colour_effects: Mapping[str, str] = field(default_factory=dict)  # colour slug -> effect, beats the line's

    def __post_init__(self) -> None:
        object.__setattr__(self, "colour_effects", MappingProxyType(dict(self.colour_effects)))

    def spool(self, kind: str) -> SpoolKind | None:
        return next((s for s in self.spools if s.kind == kind), None)


@dataclass(frozen=True)
class Catalogue:
    lines: Mapping[str, Line] = field(default_factory=dict)
    # Local entries left out because they fail validation: line id -> the error.
    broken: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "lines", MappingProxyType(dict(self.lines)))
        object.__setattr__(self, "broken", MappingProxyType(dict(self.broken)))

    def get(self, id: str) -> Line:
        """The line with this id, KeyError when there is none."""
        return self.lines[id]

    def tips(self, line_id: str | None) -> tuple[str, ...]:
        """The owner tips of a line: none for no line id or a line the catalogue no longer has."""
        line = self.lines.get(line_id) if line_id else None
        return line.tips if line is not None else ()

    def find(self, brand: str | None = None, material: str | None = None, text: str | None = None) -> list[Line]:
        """Lines matching every given filter: brand and material compare case-insensitively,
        ``text`` is a case-insensitive substring of the name or of a tag."""
        out = []
        for line in self.lines.values():
            if brand is not None and line.brand.lower() != brand.lower():
                continue
            if material is not None and line.material.lower() != material.lower():
                continue
            if text is not None:
                t = text.lower()
                if t not in line.name.lower() and not any(t in tag.lower() for tag in line.tags):
                    continue
            out.append(line)
        return out


def effective_hygroscopic(line: Line) -> str:
    """The line's own level, else the default of its material (``low`` for the PLA family)."""
    return line.hygroscopic or _material_hygroscopic(line.material)


def _material_hygroscopic(material: str) -> str:
    """A material's default level. A composite or a variant takes its base polymer's level
    (PA-CF, PAHT-CF, PA12 → high, PET-CF, PETG-HF → medium), so it is never silently ``low``."""
    kind = (material or "").strip().upper()
    if kind in _HYGROSCOPIC_BY_MATERIAL:
        return _HYGROSCOPIC_BY_MATERIAL[kind]
    base = kind.split("-", 1)[0]
    if base in _HYGROSCOPIC_BY_MATERIAL:
        return _HYGROSCOPIC_BY_MATERIAL[base]
    if base.startswith(("PA", "PPA")):  # the nylon family: PA6, PA12, PAHT, PPA
        return "high"
    if base.startswith("PET"):  # PET and the PETG variants
        return "medium"
    return "low"


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _str(raw: dict, key: str, *, required: bool = False) -> str | None:
    if key not in raw:
        if required:
            raise ValueError(f"missing key {key!r}")
        return None
    v = raw[key]
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return v


def _strs(raw: dict, key: str) -> tuple[str, ...]:
    v = raw.get(key, [])
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ValueError(f"{key} must be a list of non-empty strings")
    return tuple(v)


def _tips(raw: dict) -> tuple[str, ...]:
    tips = _strs(raw, "tips")
    if len(tips) > TIP_MAX_COUNT:
        raise ValueError(f"tips: at most {TIP_MAX_COUNT} allowed, got {len(tips)}")
    for tip in tips:
        if "—" in tip or ";" in tip:
            raise ValueError(f"tips: no em dash or semicolon allowed: {tip!r}")
        if len(tip) > TIP_MAX_CHARS:
            raise ValueError(f"tips: a tip is over {TIP_MAX_CHARS} characters ({len(tip)}): {tip[:30]!r}")
    return tips


def _flag(raw: dict, key: str) -> bool:
    v = raw.get(key, False)
    if not isinstance(v, bool):
        raise ValueError(f"{key} must be a boolean")
    return v


def _range(raw: dict, key: str) -> tuple[int, int] | None:
    if key not in raw:
        return None
    v = raw[key]
    if not (isinstance(v, list) and len(v) == 2 and all(_is_int(x) for x in v)):
        raise ValueError(f"{key} must be [low, high] integers")
    if v[0] > v[1]:
        raise ValueError(f"{key} low {v[0]} is above high {v[1]}")
    return (v[0], v[1])


def _bounded(raw: dict, key: str, lo: float, hi: float, *, required: bool = False, integer: bool = False) -> Any:
    if key not in raw:
        if required:
            raise ValueError(f"missing key {key!r}")
        return None
    v = raw[key]
    if not (_is_int(v) if integer else _is_num(v)) or not lo <= v <= hi:
        raise ValueError(f"{key} must be a number {lo:g}..{hi:g}")
    return v if integer else float(v)


def _effect_name(value: Any, key: str) -> str:
    if not isinstance(value, str) or value not in EFFECTS:
        raise ValueError(f"{key} must be one of {', '.join(EFFECTS)}, not {value!r}")
    return value


def _colour_effects(raw: dict) -> dict[str, str]:
    v = raw.get("colour_effects", {})
    if not isinstance(v, dict):
        raise ValueError("colour_effects must be a table of colour slug = effect")
    for slug, name in v.items():
        if not isinstance(slug, str) or not _ID_RE.match(slug):
            raise ValueError(f"colour_effects: colour {slug!r} must be a slug matching {_ID_RE.pattern}")
        _effect_name(name, f"colour_effects.{slug} effect")
    return dict(v)


def _spool(raw: Any) -> SpoolKind:
    if not isinstance(raw, dict):
        raise ValueError("spool must be a table")
    unknown = set(raw) - _SPOOL_KEYS
    if unknown:
        raise ValueError(f"unknown spool keys {', '.join(sorted(unknown))}")
    kind = _str(raw, "kind", required=True)
    if kind not in SPOOL_KINDS:
        raise ValueError(f"spool kind must be one of {', '.join(SPOOL_KINDS)}, not {kind!r}")
    return SpoolKind(
        kind=kind,
        net_g=_bounded(raw, "net_g", 1, 10000, required=True),
        tare_g=_bounded(raw, "tare_g", 0, 600, required=True),
        tare_source=_str(raw, "tare_source", required=True),
    )


def _line(raw: Any) -> Line:
    if not isinstance(raw, dict):
        raise ValueError("line must be a table")
    unknown = set(raw) - _LINE_KEYS
    if unknown:
        raise ValueError(f"unknown keys {', '.join(sorted(unknown))}")
    line_id = _str(raw, "id", required=True)
    if not _ID_RE.match(line_id):
        raise ValueError(f"id {line_id!r} must match {_ID_RE.pattern}")
    material = _str(raw, "material", required=True)
    if material not in TRAY_TYPES:
        raise ValueError(f"material must be one of {', '.join(TRAY_TYPES)}, not {material!r}")
    hygroscopic = _str(raw, "hygroscopic")
    if hygroscopic is not None and hygroscopic not in HYGROSCOPIC:
        raise ValueError(f"hygroscopic must be one of {', '.join(HYGROSCOPIC)}")
    raw_spools = raw.get("spool", [])
    if not isinstance(raw_spools, list):
        raise ValueError("spool must be an array of tables")
    spools = tuple(_spool(s) for s in raw_spools)
    kinds = [s.kind for s in spools]
    if len(set(kinds)) != len(kinds):
        raise ValueError("a spool kind is listed twice")
    diameter = _bounded(raw, "diameter_mm", 1, 3.5)
    return Line(
        id=line_id,
        brand=_str(raw, "brand", required=True),
        name=_str(raw, "name", required=True),
        material=material,
        tags=_strs(raw, "tags"),
        diameter_mm=1.75 if diameter is None else diameter,
        density=_bounded(raw, "density", 0.5, 3),
        nozzle_c=_range(raw, "nozzle_c"),
        bed_c=_range(raw, "bed_c"),
        base_preset=_str(raw, "base_preset"),
        tray_info_idx=_str(raw, "tray_info_idx"),
        dry_c=_bounded(raw, "dry_c", 0, 150, integer=True),
        dry_h=_bounded(raw, "dry_h", 0, 72),
        hygroscopic=hygroscopic,
        notes=_strs(raw, "notes"),
        tips=_tips(raw),
        sources=_strs(raw, "sources"),
        spools=spools,
        verified=_flag(raw, "verified"),
        researched=_flag(raw, "researched"),
        effect=_effect_name(raw["effect"], "effect") if "effect" in raw else None,
        colour_effects=_colour_effects(raw),
    )


def parse_lines(text: str, origin: str) -> list[Line]:
    """The lines of one TOML document. ``CatalogueError`` naming ``origin`` and the line on any problem."""
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise CatalogueError(f"{origin}: invalid TOML: {e}") from e
    unknown = set(doc) - {"line"}
    if unknown:
        raise CatalogueError(f"{origin}: unknown top-level keys {', '.join(sorted(unknown))}")
    raw_lines = doc.get("line", [])
    if not isinstance(raw_lines, list):
        raise CatalogueError(f"{origin}: line must be an array of tables")
    out: list[Line] = []
    seen: set[str] = set()
    for i, raw in enumerate(raw_lines):
        who = raw["id"] if isinstance(raw, dict) and isinstance(raw.get("id"), str) else f"line {i}"
        try:
            line = _line(raw)
        except ValueError as e:
            raise CatalogueError(f"{origin}: {who}: {e}") from e
        if line.id in seen:
            raise CatalogueError(f"{origin}: {line.id}: duplicate id")
        seen.add(line.id)
        out.append(line)
    return out


def merge(*line_lists: list[Line] | tuple[str, list[Line]]) -> Catalogue:
    """One catalogue from several line lists, each a plain list or an ``(origin, lines)`` pair.

    ``CatalogueError`` naming both origins (a plain list is "list N") when an id appears twice.
    """
    lines: dict[str, Line] = {}
    where: dict[str, str] = {}
    for n, part in enumerate(line_lists):
        origin, lst = part if isinstance(part, tuple) else (f"list {n}", part)
        for line in lst:
            if line.id in lines:
                raise CatalogueError(f"duplicate line id {line.id!r} in {where[line.id]} and {origin}")
            lines[line.id] = line
            where[line.id] = origin
    return Catalogue(lines)


def _load_dir(data: Traversable) -> Catalogue:
    parts = [
        (p.name, parse_lines(p.read_text(encoding="utf-8"), p.name))
        for p in sorted(data.iterdir(), key=lambda p: p.name)
        if p.name.endswith(".toml")
    ]
    return merge(*parts)


@cache
def load_builtin() -> Catalogue:
    """Every ``data/*.toml`` of this package, merged."""
    return _load_dir(files(__name__).joinpath("data"))
