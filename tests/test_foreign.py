import io
import json
import zipfile
from pathlib import Path

import pytest

from bambu_mcp.foreign import NOTES, file_picker, note_text, plate_plan


def sliced(plates) -> bytes:
    parts = ["<config>"]
    for idx, filaments in plates:
        parts += ["<plate>", f'<metadata key="index" value="{idx}"/>', '<metadata key="prediction" value="600"/>']
        for fid, grams in filaments:
            parts.append(f'<filament id="{fid}" type="PLA" color="#FFFFFF" used_m="1" used_g="{grams}"/>')
        parts.append("</plate>")
    parts.append("</config>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Metadata/slice_info.config", "\n".join(parts))
        z.writestr("Metadata/project_settings.config", json.dumps({"nozzle_diameter": ["0.4"], "printable_area": ["0x0", "256x0", "256x256", "0x256"]}))
        for idx, _ in plates:
            z.writestr(f"Metadata/plate_{idx}.gcode", "G1\n")
    return buf.getvalue()


def write(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "f.gcode.3mf"
    path.write_bytes(data)
    return path


def test_picker_matches_the_print_name():
    pick = file_picker("PolyMaker_Spool_Ring", "/data/Metadata/plate_1.gcode")
    assert pick(["other.gcode.3mf", "polymaker_spool_ring.gcode.3mf", "notes.txt"]) == "polymaker_spool_ring.gcode.3mf"


def test_picker_prefers_the_sliced_file_over_a_project():
    pick = file_picker("cube", None)
    assert pick(["cube.3mf", "cube.gcode.3mf"]) == "cube.gcode.3mf"
    assert pick(["cube.3mf"]) == "cube.3mf"


def test_picker_takes_the_reported_file_first():
    pick = file_picker("Cube", "/mnt/sdcard/model_plate_2.gcode.3mf")
    assert pick(["cube.gcode.3mf", "model_plate_2.gcode.3mf"]) == "model_plate_2.gcode.3mf"


def test_picker_never_guesses():
    assert file_picker("cube", None)(["cube.gcode.3mf", "CUBE.gcode.3mf"]) is None
    assert file_picker("cube", None)(["sphere.gcode.3mf"]) is None
    assert file_picker("", None)(["cube.gcode.3mf"]) is None
    assert file_picker("cube", None)(["cube.gcode"]) is None  # only 3MF files carry slice info


def test_plan_reads_the_plate(tmp_path):
    path = write(tmp_path, sliced([(1, [("1", "3.0")]), (2, [("1", "12.345")])]))
    assert plate_plan(path, 2).grams == 12.35 and plate_plan(path, 2).note is None
    assert plate_plan(path, None).grams == 3.0  # no plate reported: plate 1


def test_plan_ignores_unused_filaments(tmp_path):
    path = write(tmp_path, sliced([(1, [("1", "7.5"), ("2", "0")])]))
    assert plate_plan(path, 1).grams == 7.5


@pytest.mark.parametrize(
    ("data", "plate", "note"),
    [
        (sliced([(1, [("1", "3"), ("2", "4")])]), 1, "multi_filament"),
        (sliced([(1, [("1", "3")])]), 3, "no_plate"),
        (b"not a zip", 1, "unreadable"),
    ],
)
def test_plan_says_why_not(tmp_path, data, plate, note):
    plan = plate_plan(write(tmp_path, data), plate)
    assert plan.grams is None and plan.note == note


def test_every_note_has_words():
    assert all(note_text(code) for code in NOTES)
    assert note_text(None) is None
    assert ";" not in "".join(NOTES.values()) and "—" not in "".join(NOTES.values())
