"""Grams of a print started elsewhere (Bambu Studio, the printer screen), read from its file.

The printer reports no weight. Bambu Studio uploads the sliced ``.gcode.3mf`` to the USB stick and
starts it from there, and a print from the printer screen runs a file on the stick too. That file's
``Metadata/slice_info.config`` has the grams per filament of each plate, the same numbers our own
prints take from slice-agent. No file, or not exactly one that fits: no guess, a note says why.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from slice_agent.output import OutputError, read_output

FOREIGN_DIR = "foreign"  # under data_dir: the file of a print started elsewhere while it is read, its toolpaths

# Why a print started elsewhere has no grams: a code on the journal row, words for the owner.
NOTES: dict[str, str] = {
    "no_usb": "в принтере нет флешки",
    "no_file": "файла печати нет на флешке принтера",
    "too_big": "файл печати на флешке слишком большой",
    "ftps_failed": "файл с принтера не прочитался",
    "unreadable": "файл с принтера не читается",
    "no_plate": "в файле нет пластины, которую печатал принтер",
    "multi_filament": "несколько филаментов, по катушкам не делится",
}

_SLICED = (".gcode.3mf",)
_SUFFIXES = (".gcode.3mf", ".3mf")


def note_text(code: str | None) -> str | None:
    """The owner's words for a note code, None for none."""
    if code is None:
        return None
    return NOTES.get(code, "граммы неизвестны")


def _stem(name: str) -> str:
    low = name.casefold()
    for suffix in _SUFFIXES:
        if low.endswith(suffix):
            return low[: -len(suffix)]
    return low


def file_picker(subtask_name: str | None, gcode_file: str | None) -> Callable[[list[str]], str | None]:
    """A ``pick`` for ``ftps.download``: the stick's ``.3mf`` the print runs, None when unsure.

    The file the report's ``gcode_file`` names wins when it is a ``.3mf`` in the root. Otherwise the
    one whose name without ``.gcode.3mf``/``.3mf`` is the print's name (case-insensitive), a sliced
    ``.gcode.3mf`` before a plain ``.3mf``. Two equally good ones: None.
    """
    wanted = _stem(subtask_name or "")
    direct = (gcode_file or "").rsplit("/", 1)[-1]

    def pick(names: list[str]) -> str | None:
        files = [n for n in names if n.casefold().endswith(".3mf")]
        if direct and direct.casefold().endswith(".3mf") and direct in files:
            return direct
        if not wanted:
            return None
        found = [n for n in files if _stem(n) == wanted]
        sliced = [n for n in found if n.casefold().endswith(_SLICED)]
        best = sliced or found
        return best[0] if len(best) == 1 else None

    return pick


@dataclass(frozen=True)
class Plan:
    grams: float | None  # the plate's grams, None when ``note`` says why not
    note: str | None = None  # a NOTES code


def plate_plan(path: Path, plate: int | None) -> Plan:
    """The grams of ``plate`` (1 when the printer did not say) in the sliced file at ``path``."""
    index = plate or 1
    try:
        result = read_output(Path(path), index)
    except (OutputError, OSError, RuntimeError, EOFError, ValueError):
        return Plan(None, "unreadable")
    found = next((p for p in result.plates if p.index == index), None)
    if found is None:
        return Plan(None, "no_plate")
    used = {fid: g for fid, g in found.grams_by_filament.items() if g > 0}
    if len(used) > 1:
        return Plan(None, "multi_filament")
    return Plan(round(sum(used.values()), 2))


# The 3D stage of the Print tab for a print started elsewhere (plan 2026-12-03-print-tab-visual, Task 13): the
# toolpaths of the same file, built in the service's own process. bambu-service runs under MemoryMax=200M (about
# 84 MB idle, 150 MB at the peak of a long print), so the caps are tighter than the slice agent's: 1.5M segments
# read peaked at about +13 MB on the PC (measured 2026-12-03, an 18.6 MB kit refused at the cap, a 17.4 MB one of
# 1.1M segments written), 8M would be about +100 MB.
TOOLPATH_SEGMENTS = 1_500_000
TOOLPATH_MAX_FILE = 40 * 1024 * 1024  # a bigger .gcode.3mf is not read for toolpaths at all
TOOLPATH_DEADLINE_S = 180.0  # the old laptop reads slower than the PC (an 18 MB kit took 26 s there)
TOOLPATH_SUFFIX = ".toolpath.bin"


def toolpath_file(folder: Path, print_id: int) -> Path:
    """Where the toolpaths of the print with this journal id live, under the service's foreign folder."""
    return folder / f"print-{print_id}{TOOLPATH_SUFFIX}"


def foreign_toolpaths(sliced: Path, folder: Path, print_id: int) -> dict | None:
    """Build the toolpaths of ``sliced`` for this print, dropping any other print's first (at most the current
    one's stays on disk). None, with nothing written, when the file is over ``TOOLPATH_MAX_FILE`` or
    ``build_toolpaths`` gives up (over ``TOOLPATH_SEGMENTS``, past ``TOOLPATH_DEADLINE_S``, nothing to draw).
    Blocking: the caller runs it in a thread."""
    from slice_agent.toolpath import build_toolpaths  # read only for a print started elsewhere

    dest = toolpath_file(folder, print_id)
    for old in folder.glob(f"print-*{TOOLPATH_SUFFIX}"):
        if old != dest:
            old.unlink(missing_ok=True)
    if sliced.stat().st_size > TOOLPATH_MAX_FILE:
        return None
    return build_toolpaths(sliced, dest, deadline_s=TOOLPATH_DEADLINE_S, max_segments=TOOLPATH_SEGMENTS)
