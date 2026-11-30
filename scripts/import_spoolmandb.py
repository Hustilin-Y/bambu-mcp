"""Convert a SpoolmanDB brand file into catalogue TOML for review (dev tool, not packaged).

Usage: import_spoolmandb.py --brand sunlu|elegoo --ref COMMIT > src/bambu_mcp/catalogue/data/BRAND.toml

Downloads ``filaments/<brand>.json`` of https://github.com/Donkie/SpoolmanDB (MIT) at the given
commit and prints one ``[[line]]`` per filament, ``verified = false`` and ``researched = false``.
Materials outside the AMS tray types map to their family plus tags (``PLA+`` is PLA tagged
``plus``); a material with no family is listed in a comment block instead of a line. The tares are
SpoolmanDB's (``tare_source = "spoolmandb"``), a starting point only: researched lines replace them
by hand. Review the output before committing it, the script never edits the data files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request

from bambu_mcp.printer.link import TRAY_TYPES

# SpoolmanDB material -> (AMS family, tags).
MATERIAL_MAP: dict[str, tuple[str, tuple[str, ...]]] = {
    "PLA+": ("PLA", ("plus",)),
    "WOOD": ("PLA", ("wood",)),
    "TPU-90A": ("TPU", ("90a",)),
    "TPU-95A": ("TPU", ("95a",)),
    "PA6-CF": ("PA", ("cf", "pa6")),
    "PA12-CF": ("PA", ("cf", "pa12")),
    "PA6-GF": ("PA", ("gf", "pa6")),
    "PAHT-CF": ("PA", ("cf", "paht")),
    "ABS-GF": ("ABS", ("gf",)),
}

# Why a material gets no line. Anything else outside TRAY_TYPES and MATERIAL_MAP gets the default.
UNMAPPABLE_REASONS = {
    "PEEK": "no AMS tray type, and its 390-420 C nozzle is beyond the P2S",
    "PP": "no AMS tray type for PP",
    "PC+ABS": "a blend with no AMS tray type",
}
DEFAULT_REASON = "no AMS tray type"

BRANDS = {"sunlu": "SUNLU", "elegoo": "ELEGOO"}
REPO = "https://github.com/Donkie/SpoolmanDB"
FILL_TAGS = {"carbon fiber": "cf", "glass fiber": "gf"}
VERSION_RE = re.compile(r"^\d+(\.\d+)+$")


def source_url(brand: str, ref: str) -> str:
    return f"{REPO}/blob/{ref}/filaments/{brand.lower()}.json"


def _slug(text: str) -> str:
    text = text.lower().replace("+", " plus ")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _name(raw_name: str, material: str, glow: bool) -> str:
    words = [w for w in raw_name.replace("{color_name}", " ").split() if w != "-"]
    version = [w for w in words if VERSION_RE.match(w)]
    rest = [w for w in words if not VERSION_RE.match(w)]
    if glow:
        rest.insert(0, "Glow")
    return " ".join([*rest, material, *version])


def _tags(f: dict, name: str, family_tags: tuple[str, ...]) -> list[str]:
    tags = list(family_tags)
    lowered = name.lower()
    if "silk" in lowered:
        tags.append("silk")
    if "high speed" in lowered or "rapid" in lowered:
        tags.append("hs")
    if f.get("fill") in FILL_TAGS:
        tags.append(FILL_TAGS[f["fill"]])
    if isinstance(f.get("finish"), str):
        tags.append(f["finish"])
    if f.get("glow") is True:
        tags.append("glow")
    if f.get("translucent") is True:
        tags.append("translucent")
    if isinstance(f.get("pattern"), str):
        tags.append(f["pattern"])
    return list(dict.fromkeys(tags))


def _temp_range(f: dict, key: str) -> list[int] | None:
    rng = f.get(f"{key}_range")
    if isinstance(rng, list) and len(rng) == 2:
        return [int(rng[0]), int(rng[1])]
    single = f.get(key)
    if isinstance(single, (int, float)):
        return [int(single), int(single)]
    return None


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def _q(s: str) -> str:
    return json.dumps(s)  # a JSON string is a valid TOML basic string


def _qlist(items: list[str]) -> str:
    return "[" + ", ".join(_q(x) for x in items) + "]"


def _family(material: str) -> tuple[str, tuple[str, ...]] | None:
    if material in TRAY_TYPES:
        return material, ()
    return MATERIAL_MAP.get(material)


def convert(spoolman: dict, brand: str, *, ref: str = "main") -> str:
    """TOML text for every filament of a SpoolmanDB brand document. ``ValueError`` on a duplicate id."""
    url = source_url(brand, ref)
    prefix = _slug(brand)
    blocks: list[str] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for f in spoolman.get("filaments", []):
        material = f["material"]
        name = _name(f["name"], material, f.get("glow") is True)
        mapped = _family(material)
        if mapped is None:
            reason = UNMAPPABLE_REASONS.get(material, DEFAULT_REASON)
            skipped.append(f"#   {brand} {name} ({material}): {reason}")
            continue
        family, family_tags = mapped
        line_id = f"{prefix}-{_slug(name)}"
        if line_id in seen:
            raise ValueError(f"duplicate line id {line_id!r} in the SpoolmanDB {brand} file")
        seen.add(line_id)

        out = [
            "[[line]]",
            f"id = {_q(line_id)}",
            f"brand = {_q(brand)}",
            f"name = {_q(name)}",
            f"material = {_q(family)}",
        ]
        tags = _tags(f, name, family_tags)
        if tags:
            out.append(f"tags = {_qlist(tags)}")
        diameters = f.get("diameters") or []
        if diameters:
            out.append(f"diameter_mm = {_num(diameters[0])}")
        if isinstance(f.get("density"), (int, float)):
            out.append(f"density = {_num(f['density'])}")
        for key, field in (("extruder_temp", "nozzle_c"), ("bed_temp", "bed_c")):
            rng = _temp_range(f, key)
            if rng is not None:
                out.append(f"{field} = [{rng[0]}, {rng[1]}]")
        out.append(f"sources = {_qlist([url])}")
        out.append("verified = false")
        out.append("researched = false")
        kinds: set[str] = set()
        for w in f.get("weights", []):
            kind = w.get("spool_type", "plastic")
            if kind in kinds or "spool_weight" not in w or "weight" not in w:
                continue
            kinds.add(kind)
            out += [
                "",
                "[[line.spool]]",
                f"kind = {_q(kind)}",
                f"net_g = {_num(w['weight'])}",
                f"tare_g = {_num(w['spool_weight'])}",
                'tare_source = "spoolmandb"',
            ]
        blocks.append("\n".join(out))

    head = [
        f"# {brand} lines imported from SpoolmanDB ({REPO}, MIT), commit {ref}.",
        "# Generated by scripts/import_spoolmandb.py, then reviewed and edited by hand.",
        "# Tares with tare_source = \"spoolmandb\" are a starting point, not a weighing.",
    ]
    if skipped:
        head += ["#", "# Not imported, material outside the AMS tray types:", *skipped]
    return "\n".join(head) + "\n\n" + "\n\n".join(blocks) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--brand", required=True, choices=sorted(BRANDS))
    p.add_argument("--ref", required=True, help="SpoolmanDB commit to import from")
    args = p.parse_args(argv)
    url = f"https://raw.githubusercontent.com/Donkie/SpoolmanDB/{args.ref}/filaments/{args.brand}.json"
    with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310 (fixed https host)
        data = json.loads(resp.read().decode("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.write(convert(data, BRANDS[args.brand], ref=args.ref))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
