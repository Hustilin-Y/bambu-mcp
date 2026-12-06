"""The part compiler's time gate: does `balanced` with roles stay within +10 % print time?

Run on the PC (the slice-agent's machine, Studio CLI installed):

    uv run python scripts/roles_time_gate.py <folder>... [--out DIR]

Each folder is a cad-workshop part built with ``--print-ready``: its ``<name>.print.json`` (in the
folder or in its ``out/``) names a role map. The part is sliced twice with the `balanced` base point,
once as today (plain) and once with the compiler's plan (role overrides and the compiled work copy),
one slice at a time and only while no ``bambu-studio.exe`` runs (the owner's Studio or the
slice-agent's own slice). Prints ``name, minutes plain, minutes roles, ratio`` and exits 1 when a
ratio is above 1.10, 2 when a part cannot be sliced.

The sliced files go to ``--out`` (a new temporary folder by default), never to the slice-agent's
sliced folder. ``roles_default`` stays false whatever this prints: switching it on is the owner's
word after the gate and a print.
"""

from __future__ import annotations

import argparse
import dataclasses
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from bambu_mcp.compiler import plan_roles
from bambu_mcp.evaluation import goal_base
from bambu_mcp.manifest import load_manifest
from bambu_mcp.rolemap import parse_sidecar, role_facts
from slice_agent.compile import parse_directive
from slice_agent.config import AgentConfig, load_config
from slice_agent.output import read_output
from slice_agent.runner import Overrides, slice_isolated

GOAL = "balanced"
MAX_RATIO = 1.10
STUDIO_EXE = "bambu-studio.exe"
WAIT_S = 5.0


def studio_running() -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {STUDIO_EXE}", "/NH"], capture_output=True, text=True, check=False
    ).stdout
    return STUDIO_EXE in out.lower()


def wait_for_studio() -> None:
    """Block while any Studio process runs. Never stops one."""
    told = False
    while studio_running():
        if not told:
            print(f"{STUDIO_EXE} is running, waiting", flush=True)
            told = True
        time.sleep(WAIT_S)


def find_manifest(folder: Path) -> Path:
    for where in (folder, folder / "out"):
        found = sorted(where.glob("*.print.json"))
        if found:
            return found[0]
    raise SystemExit(f"{folder}: no *.print.json in it or in its out/")


def plan_part(manifest_path: Path) -> tuple[Path, dict, dict, dict | None, dict]:
    """(3MF, plain overrides, role overrides, directive, role map summary) for the balanced slice."""
    m = load_manifest(manifest_path)
    if m.kind != "part" or m.roles is None:
        raise SystemExit(f"{manifest_path.name}: a part with a role map is needed (kind {m.kind}, roles {m.roles})")
    folder = manifest_path.parent
    model = folder / m.file
    rm = parse_sidecar((folder / m.roles).read_bytes(), m)
    facts = role_facts(model, rm)
    base = goal_base(GOAL)
    plan = plan_roles(
        rm, facts, goal=GOAL, settings=base, fixed=frozenset(base), file_sha256=m.file_sha256,
        height_mm=facts.height_mm,
    )
    summary = {
        "roles": sorted(rm.ranges),
        "zones": len(rm.zones),
        "cosmetic_share": round(facts.cosmetic_share, 3),
        "seam_cover": round(facts.seam_cover, 3),
        "role_overrides": plan.overrides,
        "lines": list(plan.lines),
    }
    return model, base, {**base, **plan.overrides}, plan.directive, summary


def slice_minutes(cfg: AgentConfig, args: argparse.Namespace, out_name: str, model: Path,
                  overrides: dict, directive: dict | None) -> float:
    wait_for_studio()
    run, final = slice_isolated(
        cfg, out_name=out_name, input_3mf=model, nozzle=args.nozzle, process_set=args.process_set,
        filament=args.filament, plate_type=args.plate_type, kit=False,
        overrides=Overrides.parse(overrides, args.nozzle, cfg.profile),
        directive=parse_directive(directive) if directive is not None else None,
    )
    if final is None:
        raise RuntimeError(f"{out_name}: slice failed ({run.return_code}: {run.error_string})\n{run.log_tail[-600:]}")
    return sum(p.minutes for p in read_output(final, 1).plates)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folders", nargs="+", type=Path, help="cad-workshop part folders built with --print-ready")
    ap.add_argument("--out", type=Path, help="where the sliced files go (default: a new temporary folder)")
    ap.add_argument("--nozzle", default="0.4")
    ap.add_argument("--process-set", default="standard")
    ap.add_argument("--filament", default="Generic PLA @BBL P2S")
    ap.add_argument("--plate-type", default="Textured PEI Plate")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # the plan's summary fragments are Russian, the console may be cp1252

    cfg = load_config()
    out = (args.out or Path(tempfile.mkdtemp(prefix="roles-gate-"))).resolve()
    if out == cfg.sliced_dir.resolve():
        raise SystemExit(f"--out must not be the slice-agent's sliced folder ({cfg.sliced_dir})")
    out.mkdir(parents=True, exist_ok=True)
    cfg = dataclasses.replace(cfg, sliced_dir=out)
    print(f"sliced files: {out}", flush=True)

    rows: list[tuple[str, float, float, float]] = []
    failed = False
    for folder in args.folders:
        manifest_path = find_manifest(folder)
        name = manifest_path.name.removesuffix(".print.json")
        model, plain, roles, directive, summary = plan_part(manifest_path)
        print(f"{name}: {summary}", flush=True)
        try:
            minutes_plain = slice_minutes(cfg, args, f"gate-{name}-plain", model, plain, None)
            minutes_roles = slice_minutes(cfg, args, f"gate-{name}-roles", model, roles, directive)
        except RuntimeError as e:
            print(e, file=sys.stderr, flush=True)
            failed = True
            continue
        rows.append((name, minutes_plain, minutes_roles, minutes_roles / minutes_plain))

    print()
    print("| Part | Minutes plain | Minutes roles | Ratio |")
    print("|---|---|---|---|")
    for name, a, b, ratio in rows:
        print(f"| {name} | {a:.1f} | {b:.1f} | {ratio:.3f} |")
    if failed:
        return 2
    return 1 if any(ratio > MAX_RATIO for *_, ratio in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
