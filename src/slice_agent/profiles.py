"""Flatten Bambu Studio presets into the self-contained JSON files the Studio CLI needs.

Recipe verified in phase 0 (docs/phase0-report.md, "CLI recipe"): resolve `inherits`, then
`include` templates, then own keys. Mark the result as a user preset that inherits the system
preset of the same name, set the *_settings_id keys, drop machine keys from process and filament.
Generated files live outside the repo (Bambu presets are AGPL data).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from bambu_profiles import PrinterProfile
from slice_agent.config import AgentConfig

KINDS = ("machine", "process", "filament")
# Keys of a template that must not leak into the preset including it.
_TEMPLATE_SKIP = {"name", "type", "from", "instantiation", "setting_id"}
# Machine keys that stay in process and filament (identity, not machine settings).
_MACHINE_KEEP = {"name", "inherits", "compatible_printers", "from", "type", "setting_id", "instantiation"}
_ID_KEY = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}

Index = dict[str, dict[str, Path]]
# What resolving a damaged preset tree can raise (a missing preset, a loop, odd JSON shapes).
RESOLVE_ERRORS = (KeyError, ValueError, OSError, TypeError, AttributeError, RecursionError)
# Studio's per-extruder-variant lists: one entry per filament_extruder_variant, "nil" = inherit.
VARIANT_KEY = "filament_extruder_variant"
STANDARD = "Direct Drive Standard"
NIL = "nil"


def variant_index(variants: object) -> int:
    """Index of the standard nozzle's variant (calibrations are for nozzle_type "standard"), 0 without one."""
    if isinstance(variants, list) and STANDARD in variants:
        return variants.index(STANDARD)
    return 0


def variant_values(base: dict, values: dict[str, list[str]], fill: str | None = None) -> dict[str, list[str]]:
    """One-element Studio values shaped like ``base``: a key the base holds per variant (a list as
    long as its ``filament_extruder_variant``, 2 or more) gets the value at the Standard variant's
    index and, elsewhere, the base's own entries (``fill`` None, a full preset for the CLI) or
    ``fill`` (``"nil"`` in a user preset that inherits the base). Other keys stay one element."""
    variants = base.get(VARIANT_KEY)
    count = len(variants) if isinstance(variants, list) and len(variants) > 1 else 1
    index = variant_index(variants)
    out: dict[str, list[str]] = {}
    for key, value in values.items():
        base_value = base.get(key)
        if count > 1 and isinstance(base_value, list) and len(base_value) == count and len(value) == 1:
            full = list(base_value) if fill is None else [fill] * count
            full[index] = value[0]
            value = full
        out[key] = value
    return out


def preset_roots(cfg: AgentConfig) -> list[Path]:
    """Preset roots in lookup order: Studio system presets, user presets, install resources."""
    data = cfg.studio_data
    return [data / "system" / "BBL", *sorted((data / "user").glob("*")), cfg.studio_resources]


def _index(roots: list[Path]) -> Index:
    idx: Index = {k: {} for k in KINDS}
    for kind in KINDS:
        for root in roots:
            for f in sorted((root / kind).glob("*.json")):
                try:  # skip what is not a readable preset object (a stray directory, a JSON list)
                    data = json.loads(f.read_text(encoding="utf-8-sig"))
                except (OSError, ValueError, UnicodeDecodeError):
                    continue
                if not isinstance(data, dict):
                    continue
                name = data.get("name", f.stem)
                if isinstance(name, str):
                    idx[kind].setdefault(name, f)  # earlier roots win
    return idx


def _resolve(kind: str, name: str, idx: Index, seen: tuple[str, ...] = ()) -> dict:
    if name in seen:
        raise ValueError(f"inherits loop: {' -> '.join((*seen, name))}")
    try:
        path = idx[kind][name]
    except KeyError:
        raise KeyError(f"{kind} preset not found: {name!r}") from None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    parent = data.get("inherits")
    merged = _resolve(kind, parent, idx, (*seen, name)) if parent else {}
    for inc in data.get("include", []):  # order: parent < included templates < own keys
        tpl = _resolve(kind, inc, idx, (*seen, name))
        merged.update({k: v for k, v in tpl.items() if k not in _TEMPLATE_SKIP})
    merged.update(data)
    merged.pop("inherits", None)
    merged.pop("include", None)
    return merged


def resolve_preset(kind: str, name: str, roots: list[Path]) -> dict:
    return _resolve(kind, name, _index(roots))


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _finish(kind: str, name: str, data: dict, machine_keys: set[str]) -> dict:
    data["inherits"] = name  # the CLI identifies the system preset through inherits
    if kind != "machine":
        for k in machine_keys:  # the CLI applies every key of every loaded file
            data.pop(k, None)
    data["from"] = "User"  # the CLI refuses system presets passed as files
    data[_ID_KEY[kind]] = [name] if kind == "filament" else name  # empty ids fail with -17
    return data


def _check_machine(nozzle: str, m: dict, profile: PrinterProfile) -> None:
    area = m.get("printable_area") or []
    if profile.bed_area not in area:
        raise AssertionError(f"unexpected bed {area}, expected {profile.bed_area}")
    if m.get("printable_height") != profile.bed_height:
        raise AssertionError(f"unexpected printable_height {m.get('printable_height')!r}")
    if m.get("nozzle_diameter") != [nozzle]:
        raise AssertionError(f"unexpected nozzle {m.get('nozzle_diameter')!r}, expected {[nozzle]}")


def _first(value: object) -> object:
    """Bambu stores most filament keys as one-element lists."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _temp(value: object) -> int | None:
    value = _first(value)
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def filament_tray_info(preset: dict) -> dict[str, object]:
    """What the server's spool record needs for load_spool, from a flattened filament preset.

    Keys are named as the spool tool parameters (``material`` is the preset's filament_type).
    """
    filament_id = preset.get("filament_id")
    material = _first(preset.get("filament_type"))
    return {
        "tray_info_idx": filament_id if isinstance(filament_id, str) and filament_id else None,
        "nozzle_temp_min": _temp(preset.get("nozzle_temperature_range_low")),
        "nozzle_temp_max": _temp(preset.get("nozzle_temperature_range_high")),
        "material": material if isinstance(material, str) and material else None,
    }


class UnknownFilament(ValueError):
    """A filament base the Studio presets cannot resolve. The message names it."""


def preset_suffix(profile: PrinterProfile) -> str:
    """The text from " @" on of the profile's first filament preset (" @BBL P2S"), "" without one.

    Mirrors ``bambu_mcp.materials.preset_suffix`` (a test keeps them equal) without importing the
    service's printer link into the slice-agent.
    """
    first = profile.filaments[0] if profile.filaments else ""
    at = first.find(" @")
    return first[at:] if at >= 0 else ""


def base_file(cfg: AgentConfig, name: str) -> Path:
    """Where the flattened filament preset ``name`` lives in profiles_dir.

    The slug plus a short hash of the exact name: Studio names can share a slug ("Bambu PLA Tough"
    and "Bambu PLA Tough+"), and one must never overwrite the other's file.
    """
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return cfg.profiles_dir / f"filament-{_slug(name)}-{digest}.json"


def adopt_legacy_base(cfg: AgentConfig, name: str) -> bool:
    """Copy the configured base ``name`` from its pre-hash file ``filament-<slug>.json`` to
    ``base_file`` when that file was flattened from ``name``: the presets stay as the owner pinned
    them. False when there is none (or it holds another preset of the same slug)."""
    legacy = cfg.profiles_dir / f"filament-{_slug(name)}.json"
    try:
        data = json.loads(legacy.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("inherits") != name:
        return False
    _write_json(base_file(cfg, name), data)
    return True


def _machine_keys(cfg: AgentConfig, idx: Index) -> tuple[dict[str, dict], set[str]]:
    machines = {n: _resolve("machine", name, idx) for n, name in cfg.machine.items()}
    keys: set[str] = set()
    for m in machines.values():
        keys |= set(m) - _MACHINE_KEEP
    return machines, keys


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def flatten_filament(cfg: AgentConfig, name: str) -> Path:
    """The flattened filament preset ``name`` in profiles_dir, flattened on first use and cached.

    A cached file is reused only when it was flattened from ``name``.
    ``UnknownFilament`` when the Studio presets cannot resolve it.
    """
    path = base_file(cfg, name)
    try:
        if json.loads(path.read_text(encoding="utf-8-sig")).get("inherits") == name:
            return path
    except (OSError, ValueError, AttributeError):
        pass
    idx = _index(preset_roots(cfg))
    try:
        data = _resolve("filament", name, idx)
    except (KeyError, ValueError) as e:
        raise UnknownFilament(f"unknown filament base: {name!r}") from e
    _, machine_keys = _machine_keys(cfg, idx)
    cfg.profiles_dir.mkdir(parents=True, exist_ok=True)
    _write_json(path, _finish("filament", name, data, machine_keys))
    return path


def filament_bases(cfg: AgentConfig) -> list[str]:
    """Sorted filament presets whose name ends with the printer's suffix and that resolve."""
    suffix = preset_suffix(cfg.profile)
    if not suffix:
        return []
    idx = _index(preset_roots(cfg))
    out = []
    for name in idx["filament"]:
        if not name.endswith(suffix):
            continue
        try:
            _resolve("filament", name, idx)
        except RESOLVE_ERRORS:  # a damaged preset is not a base, never a 500
            continue
        out.append(name)
    return sorted(out)


def flatten_all(cfg: AgentConfig) -> list[Path]:
    """Write machine-<nozzle>, process-<set> and filament-<slug>-<hash> JSON files; return their paths.

    Filament files flattened on demand earlier are removed, so they are rebuilt from the current
    Studio presets on their next use.
    """
    idx = _index(preset_roots(cfg))
    machines, machine_keys = _machine_keys(cfg, idx)
    cfg.profiles_dir.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []

    def write(file: str, data: dict) -> None:
        path = cfg.profiles_dir / file
        path.write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
        out.append(path)

    for nozzle, name in cfg.machine.items():
        data = _finish("machine", name, machines[nozzle], machine_keys)
        _check_machine(nozzle, data, cfg.profile)
        write(f"machine-{nozzle}.json", data)
    for key, name in cfg.process_sets.items():
        write(f"process-{key}.json", _finish("process", name, _resolve("process", name, idx), machine_keys))
    for name in cfg.filaments:
        write(base_file(cfg, name).name, _finish("filament", name, _resolve("filament", name, idx), machine_keys))
    for stale in set(cfg.profiles_dir.glob("filament-*.json")) - set(out):
        stale.unlink(missing_ok=True)
    return out
