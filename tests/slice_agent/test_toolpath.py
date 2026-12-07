import struct
import zipfile
from pathlib import Path

import pytest

from slice_agent.output import FEATURES
from slice_agent.toolpath import build_toolpaths


def read_cwtp(path: Path) -> dict:
    """A test-side CWTP reader, independent of the writer."""
    data = path.read_bytes()
    assert data[:4] == b"CWTP"
    version, flags, nplates = struct.unpack_from("<HHH", data, 4)
    assert version == 2
    pos = 10
    plates = []
    for _ in range(nplates):
        index, nlayers = struct.unpack_from("<HI", data, pos)
        pos += 6
        layers = []
        for _ in range(nlayers):
            z, number = struct.unpack_from("<fI", data, pos)
            counts = list(struct.unpack_from("<8I", data, pos + 8))
            pos += 40
            layers.append({"z": z, "number": number, "counts": counts})
        plates.append({"index": index, "layers": layers})
    for plate in plates:
        for layer in plate["layers"]:
            layer["segs"] = []
            for f, count in enumerate(layer["counts"]):
                for _ in range(count):
                    x0, y0, x1, y1 = struct.unpack_from("<4H", data, pos)
                    pos += 8
                    layer["segs"].append((FEATURES[f], x0 / 100, y0 / 100, x1 / 100, y1 / 100))
    assert pos == len(data)
    return {"simplified": bool(flags & 1), "plates": plates}


def sliced(tmp_path: Path, plates: dict[int, str], name="out.gcode.3mf") -> Path:
    path = tmp_path / name
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Metadata/slice_info.config", "<config/>")
        for index, gcode in plates.items():
            z.writestr(f"Metadata/plate_{index}.gcode", gcode)
    return path


START = """; HEADER_BLOCK_START
G90
M83
G1 X10 Y10 E5 ; purge before the first layer, not drawn
"""

TWO_LAYERS = START + """; CHANGE_LAYER
; Z_HEIGHT: 0.2
; LAYER_HEIGHT: 0.2
G1 Z0.2
; FEATURE: Outer wall
G1 X20 Y10 E0.5
G1 X20 Y20 E0.5
; FEATURE: Sparse infill
G1 X30 Y20 E0.4
; CHANGE_LAYER
; Z_HEIGHT: 0.4
G1 Z0.4
; FEATURE: Inner wall
G1 X30.123 Y25.456 E0.3
"""


def test_two_layers_read_back(tmp_path):
    src = sliced(tmp_path, {1: TWO_LAYERS})
    dest = tmp_path / "out.toolpath.bin"
    info = build_toolpaths(src, dest)
    assert info == {"plates": 1, "layers": 2, "segments": 4, "simplified": False}
    got = read_cwtp(dest)
    assert got["simplified"] is False
    (plate,) = got["plates"]
    assert plate["index"] == 1
    l0, l1 = plate["layers"]
    assert l0["z"] == pytest.approx(0.2)
    assert l1["z"] == pytest.approx(0.4)
    assert l0["counts"][FEATURES.index("outer_wall")] == 2
    assert l0["counts"][FEATURES.index("sparse_infill")] == 1
    assert l0["segs"][0] == ("outer_wall", 10, 10, 20, 10)
    assert l0["segs"][2] == ("sparse_infill", 20, 20, 30, 20)
    (seg,) = l1["segs"]
    assert seg[0] == "inner_wall"
    assert seg[3] == pytest.approx(30.12, abs=0.011)
    assert seg[4] == pytest.approx(25.46, abs=0.011)


def test_orca_layer_marker_and_z(tmp_path):
    gcode = START + ";LAYER_CHANGE\n;Z:0.28\n;TYPE:External perimeter\nG1 X20 Y10 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    (layer,) = read_cwtp(dest)["plates"][0]["layers"]
    assert layer["z"] == pytest.approx(0.28)
    assert layer["counts"][FEATURES.index("other")] == 1


def test_z_falls_back_to_last_z_move(tmp_path):
    gcode = START + "; CHANGE_LAYER\nG1 Z0.6\n; FEATURE: Outer wall\nG1 X20 Y10 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    (layer,) = read_cwtp(dest)["plates"][0]["layers"]
    assert layer["z"] == pytest.approx(0.6)


@pytest.mark.parametrize("mode", ["relative", "absolute"])
def test_travel_retract_and_wipe_not_drawn(tmp_path, mode):
    if mode == "relative":
        body = """M83
; CHANGE_LAYER
; Z_HEIGHT: 0.2
; FEATURE: Outer wall
G1 X20 Y10 E1
G1 E-0.8 ; retract
G0 X50 Y50 ; travel
G1 X60 Y50 F3000 ; travel with G1
G1 X70 Y50 E-0.2 ; wipe while retracting
G1 E0.8 ; unretract
G1 X80 Y50 E1
"""
    else:
        body = """M82
G92 E0
; CHANGE_LAYER
; Z_HEIGHT: 0.2
; FEATURE: Outer wall
G1 X20 Y10 E1
G1 E0.2 ; retract
G0 X50 Y50
G1 X60 Y50 F3000
G1 X70 Y50 E0.0 ; wipe while retracting
G1 E1 ; unretract
G1 X80 Y50 E2
"""
    gcode = "G90\nG1 X10 Y10\n" + body
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    (layer,) = read_cwtp(dest)["plates"][0]["layers"]
    assert [s[1:] for s in layer["segs"]] == [(10, 10, 20, 10), (70, 50, 80, 50)]


def test_arc_becomes_chords(tmp_path):
    # a half circle of radius 10 around (20, 10), counterclockwise from (30, 10) to (10, 10)
    gcode = "G90\nM83\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n; FEATURE: Outer wall\nG1 X30 Y10\nG3 X10 Y10 I-10 J0 E2\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    segs = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert len(segs) >= 18  # 180 degrees in chords of at most 10
    assert segs[0][1:3] == (30, 10)
    assert segs[-1][3:5] == (10, 10)
    top = max(s[4] for s in segs)
    assert top == pytest.approx(20, abs=0.02)  # counterclockwise goes over the top


def test_clockwise_arc_goes_under(tmp_path):
    gcode = "G90\nM83\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\nG1 X30 Y20\nG2 X10 Y20 I-10 J0 E2\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    segs = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert min(s[4] for s in segs) == pytest.approx(10, abs=0.02)


def test_kit_with_two_plates(tmp_path):
    other = START + "; CHANGE_LAYER\n; Z_HEIGHT: 0.3\n; FEATURE: Support\nG1 X40 Y40 E1\n"
    dest = tmp_path / "t.bin"
    info = build_toolpaths(sliced(tmp_path, {1: TWO_LAYERS, 2: other}), dest)
    assert info["plates"] == 2
    p1, p2 = read_cwtp(dest)["plates"]
    assert (p1["index"], p2["index"]) == (1, 2)
    assert len(p2["layers"]) == 1
    assert p2["layers"][0]["z"] == pytest.approx(0.3)
    assert p2["layers"][0]["counts"][FEATURES.index("support")] == 1


def dense_plate(layers: int, lines: int) -> str:
    out = ["G90", "M83"]
    for n in range(layers):
        out += ["; CHANGE_LAYER", f"; Z_HEIGHT: {0.2 * (n + 1):.2f}", "; FEATURE: Sparse infill"]
        for i in range(lines):
            # a zigzag: no two neighbours collinear, none shorter than 0.4 mm
            out.append(f"G1 X{10 + (i % 2) * 50} Y{10 + i * 0.5:.2f} E0.1")
        out.append("; FEATURE: Outer wall")
        for i in range(lines // 4):
            out.append(f"G1 X{100 + (i % 2) * 20} Y{10 + i * 0.6:.2f} E0.1")
    return "\n".join(out) + "\n"


def test_big_plate_is_thinned_under_budget(tmp_path):
    # about 100 layers x 1250 segments x 8 bytes = 1 MB raw, budget 300 KB
    dest = tmp_path / "t.bin"
    info = build_toolpaths(sliced(tmp_path, {1: dense_plate(100, 1000)}), dest, max_bytes=300_000)
    assert info["simplified"] is True
    assert dest.stat().st_size <= 300_000
    got = read_cwtp(dest)
    assert got["simplified"] is True
    walls = sum(layer["counts"][FEATURES.index("outer_wall")] for layer in got["plates"][0]["layers"])
    assert walls > 0


def test_layers_carry_their_real_numbers(tmp_path):
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: TWO_LAYERS}), dest)
    assert [layer["number"] for layer in read_cwtp(dest)["plates"][0]["layers"]] == [1, 2]


def test_thinning_keeps_the_top_layer_and_the_real_numbers(tmp_path):
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: dense_plate(100, 1000)}), dest, max_bytes=300_000)
    layers = read_cwtp(dest)["plates"][0]["layers"]
    assert len(layers) < 100
    numbers = [layer["number"] for layer in layers]
    assert numbers[0] == 1 and numbers[-1] == 100  # the top layer stays, and says it is the 100th
    assert numbers == sorted(set(numbers))
    assert layers[-1]["z"] == pytest.approx(20.0)
    for layer in layers:
        assert layer["z"] == pytest.approx(0.2 * layer["number"], abs=1e-4)


def test_thinning_never_leaves_a_plate_with_its_first_layer_only(tmp_path):
    # a short plate next to a tall one: the stride the tall one needs is past the short one's height
    dest = tmp_path / "t.bin"
    info = build_toolpaths(sliced(tmp_path, {1: dense_plate(3, 1000), 2: dense_plate(64, 1000)}), dest, max_bytes=150_000)
    assert info is not None and dest.stat().st_size <= 150_000
    short, tall = read_cwtp(dest)["plates"]
    assert [layer["number"] for layer in short["layers"]] == [1, 3]
    assert tall["layers"][-1]["number"] == 64


def test_thinning_gives_up_rather_than_keep_the_first_layer_only(tmp_path):
    # 4 layers: the first and the top one are over the budget, the first alone would fit
    dest = tmp_path / "t.bin"
    assert build_toolpaths(sliced(tmp_path, {1: dense_plate(4, 1000)}), dest, max_bytes=11_000) is None
    assert not dest.exists()


def test_collinear_and_short_segments_merge_first(tmp_path):
    # one straight wall cut into 100 pieces of 0.1 mm: thinning merges it into one segment
    moves = "\n".join(f"G1 X{10 + i * 0.1:.1f} Y10 E0.01" for i in range(1, 101))
    gcode = "G90\nM83\nG1 X10 Y10\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n; FEATURE: Outer wall\n" + moves + "\n"
    dest = tmp_path / "t.bin"
    info = build_toolpaths(sliced(tmp_path, {1: gcode}), dest, max_bytes=500)
    assert info["simplified"] is True
    segs = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert [s[1:] for s in segs] == [(10, 10, 20, 10)]


def test_small_plate_is_not_thinned(tmp_path):
    dest = tmp_path / "t.bin"
    info = build_toolpaths(sliced(tmp_path, {1: dense_plate(3, 20)}), dest)
    assert info["simplified"] is False
    assert info["segments"] == 3 * 25


def test_file_without_gcode_gives_none(tmp_path):
    dest = tmp_path / "t.bin"
    assert build_toolpaths(sliced(tmp_path, {}), dest) is None
    assert not dest.exists()


def test_not_a_zip_gives_none(tmp_path):
    bad = tmp_path / "bad.gcode.3mf"
    bad.write_bytes(b"not a zip")
    assert build_toolpaths(bad, tmp_path / "t.bin") is None


def test_written_through_temp_file(tmp_path):
    dest = tmp_path / "t.bin"
    dest.write_bytes(b"old")
    build_toolpaths(sliced(tmp_path, {1: TWO_LAYERS}), dest)
    assert dest.read_bytes()[:4] == b"CWTP"
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith("t.bin")] == ["t.bin"]


def test_coordinates_off_the_bed_are_clamped(tmp_path):
    gcode = "G90\nM83\nG1 X-5 Y10\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\nG1 X700 Y10 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    (seg,) = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert seg[1:] == (0, 10, 655.35, 10)


def test_g91_makes_e_relative_too(tmp_path):
    # Absolute E (M82) at 10, then G91: E1 extrudes and E-0.5 retracts; back under G90, E is absolute
    # again and counts from where the relative moves left it (10.5).
    gcode = (
        "G90\nM82\nG92 E0\nG1 X10 Y10\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\nG1 X20 Y10 E10\n"
        "G91\nG1 X5 Y0 E1\nG1 X0 Y5 E-0.5\nG90\nG1 X30 Y20 E10.4\nG1 X40 Y20 E11\n"
    )
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    segs = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert [s[1:] for s in segs] == [(10, 10, 20, 10), (20, 10, 25, 10), (30, 20, 40, 20)]


def test_g90_keeps_m83(tmp_path):
    # M82/M83 set E alone: G91 then G90 leaves E relative as M83 said (Bambu Studio always emits M83)
    gcode = "G90\nM83\nG1 X10 Y10\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\nG91\nG1 Z0.4\nG90\nG1 X20 Y10 E1\nG1 X30 Y10 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    segs = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert [s[1:] for s in segs] == [(10, 10, 20, 10), (20, 10, 30, 10)]


def test_relative_positioning(tmp_path):
    gcode = "G90\nM83\nG1 X10 Y10\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\nG91\nG1 X5 Y0 E1\nG90\nG1 X20 Y20 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    segs = read_cwtp(dest)["plates"][0]["layers"][0]["segs"]
    assert [s[1:] for s in segs] == [(10, 10, 15, 10), (15, 10, 20, 20)]


def test_overlong_lines_are_skipped(tmp_path):
    gcode = "G90\nM83\nG1 X10 Y10\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n;" + "x" * 10000 + "\nG1 X20 Y10 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    assert len(read_cwtp(dest)["plates"][0]["layers"][0]["segs"]) == 1


def test_z_hop_does_not_move_the_layer(tmp_path):
    gcode = START + "; CHANGE_LAYER\nG1 Z0.6\nG1 Z1.0\nG1 Z0.6\n; FEATURE: Outer wall\nG1 X20 Y10 E1\n"
    dest = tmp_path / "t.bin"
    build_toolpaths(sliced(tmp_path, {1: gcode}), dest)
    (layer,) = read_cwtp(dest)["plates"][0]["layers"]
    assert layer["z"] == pytest.approx(0.6)


def test_too_many_segments_gives_none(tmp_path, monkeypatch):
    from slice_agent import toolpath

    monkeypatch.setattr(toolpath, "MAX_SEGMENTS", 50)
    dest = tmp_path / "t.bin"
    assert build_toolpaths(sliced(tmp_path, {1: dense_plate(3, 20)}), dest) is None
    assert not dest.exists()


def test_a_lower_segment_cap_is_the_callers(tmp_path):
    src = sliced(tmp_path, {1: dense_plate(3, 20)})
    dest = tmp_path / "t.bin"
    assert build_toolpaths(src, dest, max_segments=50) is None
    assert not dest.exists()
    assert build_toolpaths(src, dest, max_segments=10_000) is not None


def test_gcode_without_extrusion_gives_none(tmp_path):
    dest = tmp_path / "t.bin"
    assert build_toolpaths(sliced(tmp_path, {1: "G1 X0\n; CHANGE_LAYER\nG1 X5 Y5\n"}), dest) is None
    assert not dest.exists()



def test_a_build_past_its_deadline_gives_none(tmp_path):
    dest = tmp_path / "t.bin"
    assert build_toolpaths(sliced(tmp_path, {1: dense_plate(3, 20)}), dest, deadline_s=0) is None
    assert not dest.exists()
