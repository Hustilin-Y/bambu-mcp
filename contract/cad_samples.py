"""Build the cad-workshop manifests bambu-mcp's intake is checked against (the seam between them).

    uv run --project CAD_WORKSHOP python contract/cad_samples.py CAD_WORKSHOP DEST
    uv run python -m bambu_mcp.contract DEST

Runs inside a cad-workshop checkout's environment (it imports cad.py) and builds the workshop's
own examples the way an agent does before a print, one sample per manifest shape this service
reads: a part with a role map and rules, copies, print hints with loads, a fit probe, a kit, the
three calibration shapes, a remix, colours and a names batch. Never the owner's models: they are
not in the public repository. Each sample's manifest and the files it names (3MF, role map,
preview) are copied into DEST/<sample>/. Exit 1 when a build fails or writes no manifest.

The recipe lives here, with the consumer: both repositories' CI run it (contract.yml), cad-workshop's
on its PR head against bambu-mcp's dev, this one on its PR head against cad-workshop's dev.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

# Two tiny throwaway models for the shapes no committed example has (written to a temp folder).
TWO_COLOURS = '''
from build123d import Align, Box, Pos

NAME = "contract-colours"
PRINT_HINTS = {"goal": "quality", "goal_reason": "contract sample"}
COLOURS = {"base": "#FFFFFF", "text": {"color": "#1E1E1E", "name": "black"}}


def build(p):
    low = (Align.MIN, Align.MIN, Align.MIN)
    plate = Box(40, 20, 3, align=low)
    mark = Pos(10, 5, 2) * Box(20, 10, 1, align=low)
    return {"base": plate - mark, "text": mark}
'''

TAG = '''
from build123d import Align, Box, Pos, extrude

from cadlib.text import label

NAME = "contract-tag"
TEXT_PARAM = "NAME_TEXT"
NAME_TEXT = "Ann"
PRINT_HINTS = {"goal": "quality", "goal_reason": "contract sample"}


def build(p):
    low = (Align.MIN, Align.MIN, Align.MIN)
    plate = Box(60, 20, 3, align=low)
    text = Pos(30, 10, 3) * extrude(label(NAME_TEXT, 7), amount=0.8)
    return plate + text
'''


def _samples(root: Path, scratch: Path) -> list[tuple[str, list[str], Path]]:
    """(sample, cad.py arguments, the folder its manifest lands in). A probe also rebuilds its part:
    its sample is the folder's ``*-probe`` manifest."""
    colours, tag = scratch / "contract-colours", scratch / "contract-tag"
    for folder, text in ((colours, TWO_COLOURS), (tag, TAG)):
        folder.mkdir(parents=True)
        (folder / "model.py").write_text(text, encoding="utf-8")
    bracket = root / "parts" / "example-bracket"
    return [
        ("part-roles", ["build", str(bracket), "--print-ready"], bracket / "out"),
        ("part-copies", ["build", str(bracket), "--print-ready", "--set", "COPIES=3"], bracket / "out"),
        ("part-probe", ["probe", str(bracket)], bracket / "out"),
        ("part-hints-loads", ["build", str(root / "parts" / "example-topology"), "--print-ready"],
         root / "parts" / "example-topology" / "out"),
        ("kit", ["kit", str(root / "parts" / "example-hanger-kit")], root / "parts" / "example-hanger-kit" / "out"),
        ("calibration-temp-tower", ["build", str(root / "calibration" / "temp-tower"), "--print-ready"],
         root / "calibration" / "temp-tower" / "out"),
        ("calibration-retraction", ["build", str(root / "calibration" / "retraction"), "--print-ready"],
         root / "calibration" / "retraction" / "out"),
        ("calibration-coupon", ["coupon", "press", "--print-ready"], root / "calibration" / "coupons" / "out"),
        ("remix", ["build", str(root / "remix" / "example-stub"), "--print-ready"],
         root / "remix" / "example-stub" / "out"),
        ("colours", ["build", str(colours), "--print-ready"], colours / "out"),
        ("names", ["names", str(tag), "Ann,Oleh"], tag / "out"),
    ]


def _collect(manifest: Path, dest: Path) -> None:
    """The manifest and the files bambu-mcp reads beside it: the 3MF, the role map, the preview."""
    dest.mkdir(parents=True, exist_ok=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    names = [manifest.name, data["file"], Path(data["file"]).stem + ".preview.bin"]
    if data.get("roles"):
        names.append(data["roles"])
    for name in names:
        if (manifest.parent / name).is_file():
            shutil.copy2(manifest.parent / name, dest / name)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip())
        return 2
    root, dest = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    if not (root / "cad.py").is_file():
        print(f"no cad-workshop checkout at {root}")
        return 2
    sys.path.insert(0, str(root))
    from cad import main as cad
    failed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="cad-contract-") as tmp:
        for sample, args, out in _samples(root, Path(tmp)):
            started = time.time() - 1
            print(f"== {sample}: cad.py {' '.join(Path(a).name if Path(a).is_absolute() else a for a in args)}", flush=True)
            code = cad(args)
            pattern = "*-probe.print.json" if args[0] == "probe" else "*.print.json"
            made = [m for m in out.glob(pattern) if m.stat().st_mtime >= started] if out.is_dir() else []
            if code != 0 or len(made) != 1:
                failed.append(f"{sample} (exit {code}, {len(made)} new manifests)")
                continue
            _collect(made[0], dest / sample)
    if failed:
        print("FAILED to build: " + ", ".join(failed))
        return 1
    print(f"samples in {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
