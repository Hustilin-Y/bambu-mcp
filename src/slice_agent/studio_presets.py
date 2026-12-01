"""Bambu Studio user filament presets: scan them for import, export generated ``BMCP`` presets.

User presets live in ``<studio_data>/user/<account>/filament/*.json`` (accounts are the numeric
Bambu cloud user id, or ``default`` when not signed in). Studio stores most values as lists, one
entry per extruder variant, ``"nil"`` meaning "inherit this variant from the parent".

Export writes only files named ``BMCP *.json`` (planner's call 7) and never deletes anything.
No ``.info`` file is written: Studio creates it when it first loads the preset.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from bambu_profiles.filament_keys import KEYS, FilamentKeyError, check_values, preset_values
from slice_agent.config import AgentConfig
from slice_agent.profiles import UnknownFilament, _index, _resolve, flatten_filament, preset_roots
from slice_agent.runner import check_filament_name

PREFIX = "BMCP "
NAME_MAX = 120
NIL = "nil"
VARIANT_KEY = "filament_extruder_variant"
STANDARD = "Direct Drive Standard"
# Preset identity and bookkeeping, not settings: neither imported nor listed as other keys.
IDENTITY_KEYS = frozenset({
    "name", "inherits", "from", "version", "filament_settings_id", "is_custom_defined", VARIANT_KEY,
    "setting_id", "filament_id", "base_id", "instantiation", "type", "user_id", "updated_time",
})
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_ACCOUNT_RE = re.compile(r"[0-9]+")
READ_MAX = 1024 * 1024  # a preset file larger than this is not read (Studio's are a few KB)
# What resolving a damaged preset tree can raise (a missing preset, a loop, odd JSON shapes).
_RESOLVE_ERRORS = (KeyError, ValueError, OSError, TypeError, AttributeError, RecursionError)


def _variant_index(variants: object) -> int:
    """Index of the standard nozzle's variant (calibrations are for nozzle_type "standard"), 0 without one."""
    if isinstance(variants, list) and STANDARD in variants:
        return variants.index(STANDARD)
    return 0


def _pick(value: object, index: int) -> tuple[object, bool]:
    """``(value, other_variant)``: the Standard variant's entry of a list value (None when ``nil``),
    and whether only another variant sets it. A single-element list or a plain value is taken as is."""
    if not isinstance(value, list):
        return value, False
    if len(value) <= 1:
        return (value[0] if value and value[0] != NIL else None), False
    picked = value[index] if index < len(value) else value[0]
    if picked != NIL:
        return picked, False
    return None, any(v != NIL for v in value)


def _number(key: str, value: object) -> float | int | None:
    """A registry value as a checked number, None when it does not parse or is out of range."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        num = float(value)
        return check_values({key: num})[key]
    except (ValueError, FilamentKeyError):
        return None


def _read(path: Path) -> dict | None:
    """A preset file as an object, None when it is not a regular file up to READ_MAX, or not an object."""
    try:
        if not path.is_file() or path.stat().st_size > READ_MAX:
            return None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def scan(cfg: AgentConfig) -> list[dict]:
    """Every user filament preset with a string ``inherits``, sorted by account and name.

    Each: ``{name, inherits, account, values, other_keys}``. ``values`` holds the registry keys it
    sets as numbers. Only the Standard variant counts (controller ruling R8): a multi-variant list
    gives its entry at the index of "Direct Drive Standard" in the preset's own, else the inherited
    base's, ``filament_extruder_variant`` (index 0 without one). A registry key set only for another
    variant is listed as ``"<key> (other variant)"``. A registry value that does not parse or is out
    of range, and every key outside the registry, is listed by name in ``other_keys``. Keys set only
    to ``nil`` are left out. Import never copies other keys (planner's call 8).
    """
    out = []
    idx = None
    base_variants: dict[str, object] = {}

    def inherited_variants(name: str) -> object:
        nonlocal idx
        if name not in base_variants:
            try:  # any failure: no inherited variant list, index 0
                idx = idx if idx is not None else _index(preset_roots(cfg))
                base_variants[name] = _resolve("filament", name, idx).get(VARIANT_KEY)
            except _RESOLVE_ERRORS:
                base_variants[name] = None
        return base_variants[name]

    for path in sorted((cfg.studio_data / "user").glob("*/filament/*.json")):
        data = _read(path)
        if data is None or not isinstance(data.get("inherits"), str) or not data["inherits"]:
            continue
        variants = data.get(VARIANT_KEY)
        if not isinstance(variants, list) and any(
            isinstance(v, list) and len(v) > 1 for k, v in data.items() if k in KEYS
        ):
            variants = inherited_variants(data["inherits"])
        index = _variant_index(variants)
        values: dict[str, float | int] = {}
        other: list[str] = []
        for key, raw in data.items():
            if key in IDENTITY_KEYS:
                continue
            value, other_variant = _pick(raw, index)
            if other_variant and key in KEYS:
                other.append(f"{key} (other variant)")
                continue
            if value is None:
                if other_variant:
                    other.append(key)
                continue
            num = _number(key, value) if key in KEYS else None
            if num is None:
                other.append(key)
            else:
                values[key] = num
        name = data.get("name")
        out.append({
            "name": name if isinstance(name, str) and name else path.stem,
            "inherits": data["inherits"],
            "account": path.parent.parent.name,
            "values": values,
            "other_keys": sorted(other),
        })
    out.sort(key=lambda p: (p["account"], p["name"]))
    return out


def check_name(name: object) -> str:
    """A BMCP preset name usable as a Windows file name. ``ValueError``."""
    if not isinstance(name, str) or not name.startswith(PREFIX) or not name[len(PREFIX):].strip():
        raise ValueError(f"preset name must start with {PREFIX!r}: {name!r}")
    if len(name) > NAME_MAX:
        raise ValueError(f"preset name longer than {NAME_MAX} characters")
    if _FORBIDDEN.search(name) or name.endswith((".", " ")):
        raise ValueError(f"preset name is not a valid file name: {name!r}")
    return name


def account_dir(cfg: AgentConfig) -> Path:
    """The account folder exports go to: ``studio_user_dir``, else the only numeric one. ``ValueError``."""
    user = cfg.studio_data / "user"
    configured = cfg.studio_user_dir
    if configured is not None:
        if not configured or configured in (".", "..") or Path(configured).name != configured:
            raise ValueError(f"studio_user_dir is not a folder name: {configured!r}")
        folder = user / configured
        if not folder.is_dir():
            raise ValueError(f"studio_user_dir {configured!r} has no folder under Studio's user folder")
        return folder
    found = sorted(d.name for d in user.glob("*") if d.is_dir() and _ACCOUNT_RE.fullmatch(d.name))
    if not found:
        raise ValueError("no Studio account folder (sign in to Studio once, or set studio_user_dir)")
    if len(found) > 1:
        raise ValueError(f"several Studio account folders: {', '.join(found)}, set studio_user_dir")
    return user / found[0]


def _studio_values(base: dict, values: dict) -> dict[str, list[str]]:
    """Override values in Studio form, multi-variant where the base key is: ``[v, "nil", ...]``."""
    variants = base.get(VARIANT_KEY)
    count = len(variants) if isinstance(variants, list) and len(variants) > 1 else 1
    out: dict[str, list[str]] = {}
    for key, value in preset_values(values).items():
        base_value = base.get(key)
        if count > 1 and isinstance(base_value, list) and len(base_value) == count:
            value = value + [NIL] * (count - 1)
        out[key] = value
    if any(len(v) > 1 for v in out.values()):
        out = {VARIANT_KEY: list(variants), **out}
    return out


def _check_target(folder: Path, name: str, target: Path) -> None:
    """Refuse when the target is not an own BMCP preset or another file holds the same name."""
    if target.exists() or target.is_symlink():
        data = _read(target) if target.is_file() and not target.is_symlink() else None
        own = data is not None and isinstance(data.get("name"), str) and data["name"].startswith(PREFIX)
        if not own:
            raise ValueError(f"{target.name} exists and is not a BMCP preset, left as it is")
    for other in sorted(folder.glob("*.json")):
        if os.path.normcase(other.name) == os.path.normcase(target.name):
            continue
        data = _read(other)
        other_name = data.get("name") if data is not None else None
        if isinstance(other_name, str) and other_name.casefold() == name.casefold():
            raise ValueError(f"{other.name} already holds a preset named {name!r}, left as it is")


def export(cfg: AgentConfig, name: str, base: str, values: dict) -> Path:
    """Write the Studio user preset ``<account>/filament/<name>.json`` and return its path.

    The file holds ``name``, ``inherits`` = base, ``from`` = ``User``, ``filament_settings_id``,
    ``version`` of the base, and the registry override values only. An existing own ``BMCP`` file
    of that name is replaced. ``ValueError`` (``FilamentKeyError`` for a bad value) before any write
    when the name is not a ``BMCP`` file name, a value is invalid, the account folder is ambiguous
    or missing, the target is not an own ``BMCP`` preset, or the base does not resolve.
    """
    name = check_name(name)
    if not isinstance(values, dict):
        raise ValueError("values must be an object")
    check_values(values)
    folder = account_dir(cfg) / "filament"
    target = folder / f"{name}.json"
    if folder.exists():
        _check_target(folder, name, target)
    try:
        check_filament_name(cfg, base)
    except ValueError as e:
        raise ValueError(f"unknown base preset: {base!r}") from e
    try:
        flat = json.loads(flatten_filament(cfg, base).read_text(encoding="utf-8-sig"))
    except (UnknownFilament, UnicodeDecodeError, *_RESOLVE_ERRORS) as e:
        raise ValueError(f"base preset does not resolve: {base!r}") from e
    if not isinstance(flat, dict):
        raise ValueError(f"base preset does not resolve: {base!r}")
    preset: dict = {"name": name, "inherits": base, "from": "User", "filament_settings_id": [name]}
    if isinstance(flat.get("version"), str):
        preset["version"] = flat["version"]
    preset.update(_studio_values(flat, values))
    tmp = folder / f"{name}.json.tmp"
    try:
        folder.mkdir(exist_ok=True)
        try:
            tmp.write_text(json.dumps(preset, indent=4), encoding="utf-8", newline="\n")
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as e:  # the reason only: no paths of other files
        raise ValueError(f"could not write the preset file: {e.strerror or type(e).__name__}") from e
    return target
