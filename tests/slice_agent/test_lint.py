import json
import zipfile
from pathlib import Path

import pytest

from slice_agent import app as app_mod
from slice_agent.lint import lint_plate

from test_app import AUTH, FakeSlicer, files, harness, job

SETTINGS = {"filament_diameter": ["1.75"], "filament_max_volumetric_speed": ["12"]}


def build(tmp_path: Path, gcode: str, settings=SETTINGS, filament_id="1", name="out.gcode.3mf") -> Path:
    path = tmp_path / name
    info = (f'<config><plate><metadata key="index" value="1"/><filament id="{filament_id}" type="PLA"/>'
            "</plate></config>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Metadata/slice_info.config", info)
        if settings is not None:
            z.writestr("Metadata/project_settings.config", json.dumps(settings))
        z.writestr("Metadata/plate_1.gcode", gcode)
    return path


def layers(speeds: list[float], e: float = 0.2, length: float = 10.0) -> str:
    """One layer per speed (mm/s): the outer wall is two moves of `length` mm, F is set on the first only."""
    out = ["G90", "M83", "G1 X0 Y0 F9000"]
    for n, speed in enumerate(speeds, start=1):
        z = round(0.2 * n, 3)
        out += ["; CHANGE_LAYER", f"; Z_HEIGHT: {z}", f"G1 Z{z}", "; FEATURE: Outer wall",
                f"G1 X{length} Y0 E{e} F{speed * 60:g}", f"G1 X0 Y0 E{e}", "; FEATURE: Sparse infill",
                "G1 X5 Y5 E0.1 F12000", "G1 X0 Y0 F9000"]  # the travel home keeps the next layer's walls 10 mm long
    return "\n".join(out) + "\n"


def test_steady_walls_no_slowdown(tmp_path):
    r = lint_plate(build(tmp_path, layers([100] * 8)), 1)
    assert r["layers"] == 8 and r["outer_wall_mm_s"] == 100.0
    assert r["slowed_layers"] == 0 and r["slowed_ranges_mm"] == []
    assert r["flow_limit_mm3_s"] == 12.0
    assert r["over_flow_moves"] == 0


def test_slowed_layers_found_and_ranged(tmp_path):
    speeds = [100] * 4 + [60] * 3 + [100] * 3  # layers 5-7
    r = lint_plate(build(tmp_path, layers(speeds)), 1)
    assert r["layers"] == 10 and r["outer_wall_mm_s"] == 100.0
    assert r["slowed_layers"] == 3
    assert r["slowed_ranges_mm"] == [[1.0, 1.4]]


def test_two_runs_make_two_ranges_and_at_most_ten(tmp_path):
    r = lint_plate(build(tmp_path, layers([100, 50, 100, 50, 100, 100, 100])), 1)
    assert r["slowed_ranges_mm"] == [[0.4, 0.4], [0.8, 0.8]]
    assert r["slowed_layers"] == 2
    many = [100, 50] * 30 + [100] * 5
    r = lint_plate(build(tmp_path, layers(many), name="many.gcode.3mf"), 1)
    assert r["slowed_layers"] == 30 and len(r["slowed_ranges_mm"]) == 10


def test_over_flow_counted(tmp_path):
    # 10 mm at 100 mm/s with E 1.0: 1.0 * 2.405 mm3 / 0.1 s = 24 mm3/s, over the 12 limit
    r = lint_plate(build(tmp_path, layers([100] * 3, e=1.0)), 1)
    assert r["over_flow_moves"] == 6  # both outer wall moves of 3 layers: F is modal
    assert r["max_flow_mm3_s"] > 24.0


def test_flow_at_the_limit_is_not_over(tmp_path):
    r = lint_plate(build(tmp_path, layers([100] * 3, e=0.5)), 1)  # 12 mm3/s
    assert r["over_flow_moves"] == 0 and 11.9 < r["max_flow_mm3_s"] < 12.1


def test_no_outer_wall_silent(tmp_path):
    gcode = "M83\nG1 X0 Y0 F6000\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n; FEATURE: Sparse infill\nG1 X5 Y0 E0.1\n"
    r = lint_plate(build(tmp_path, gcode), 1)
    assert r["layers"] == 1 and r["outer_wall_mm_s"] is None and r["slowed_layers"] == 0


def test_no_flow_limit_silent(tmp_path):
    r = lint_plate(build(tmp_path, layers([100] * 3, e=1.0), settings={"filament_diameter": ["1.75"]}), 1)
    assert r["flow_limit_mm3_s"] is None and r["over_flow_moves"] == 0 and r["max_flow_mm3_s"] is None
    assert r["outer_wall_mm_s"] == 100.0


def test_first_filament_of_the_plate_is_used(tmp_path):
    settings = {"filament_diameter": ["1.75", "1.75"], "filament_max_volumetric_speed": ["12", "30"]}
    r = lint_plate(build(tmp_path, layers([100] * 3, e=1.0), settings=settings, filament_id="2"), 1)
    assert r["flow_limit_mm3_s"] == 30.0 and r["over_flow_moves"] == 0


def test_absolute_e_g92_and_modal_f(tmp_path):
    gcode = ("M82\nG92 E0\nG1 X0 Y0 F6000\n; CHANGE_LAYER\n; Z_HEIGHT: 0.1\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n; FEATURE: Outer wall\n"
             "G1 X10 Y0 E0.2\nG1 X20 Y0 E0.4\nG92 E0\nG1 X30 Y0 E0.2 F3000\n")
    r = lint_plate(build(tmp_path, gcode), 1)
    assert r["outer_wall_mm_s"] == 100.0  # median of 100, 100, 50
    assert r["over_flow_moves"] == 0


def test_zero_length_and_no_f_do_not_divide(tmp_path):
    gcode = ("M83\n; CHANGE_LAYER\n; Z_HEIGHT: 0.1\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n; FEATURE: Outer wall\n"
             "G1 X10 Y0 E0.2\nG1 X10 Y0 E0.2 F6000\nG1 X20 Y0 E0.2\n")
    r = lint_plate(build(tmp_path, gcode), 1)
    assert r["layers"] == 2 and r["outer_wall_mm_s"] == 100.0


def test_overlong_line_skipped(tmp_path):
    gcode = layers([100] * 2) + "; " + "x" * 10000 + "\n" + layers([100] * 2)
    assert lint_plate(build(tmp_path, gcode), 1)["layers"] == 4


def test_first_layer_is_not_a_slowdown(tmp_path):
    r = lint_plate(build(tmp_path, layers([50] + [100] * 7)), 1)  # initial_layer_speed
    assert r["slowed_layers"] == 0 and r["slowed_ranges_mm"] == [] and r["outer_wall_mm_s"] == 100.0


def test_slow_down_layers_are_left_out_too(tmp_path):
    settings = {**SETTINGS, "slow_down_layers": "3"}
    r = lint_plate(build(tmp_path, layers([50, 60, 70] + [100] * 7), settings=settings), 1)
    assert r["slowed_layers"] == 0 and r["outer_wall_mm_s"] == 100.0
    r = lint_plate(build(tmp_path, layers([50, 60, 70] + [100] * 7), name="b.gcode.3mf"), 1)  # no such key
    assert r["slowed_layers"] == 2 and r["slowed_ranges_mm"] == [[0.4, 0.6]]


def _run(segments: list[float], step: float, f: int = 6000) -> str:
    """One layer, one outer wall run of `step` mm moves with the given E per move (relative E)."""
    out = ["M83", f"G1 X0 Y0 F{f}", "; CHANGE_LAYER", "; Z_HEIGHT: 0.2", "; FEATURE: Outer wall"]
    out += [f"G1 X{step * n:.3f} Y0 E{e:.5f}" for n, e in enumerate(segments, start=1)]
    return "\n".join(out) + "\n"


def test_jittering_short_segments_are_not_over_flow(tmp_path):
    # mean flow 10 mm3/s (limit 12) but single 0.05 mm moves alternate between ~17 and ~3
    r = lint_plate(build(tmp_path, _run([0.0036, 0.0006] * 20, 0.05)), 1)
    assert r["over_flow_moves"] == 0 and 9 < r["max_flow_mm3_s"] < 11


def test_sustained_over_flow_is_counted_in_windows(tmp_path):
    # 14.4 mm3/s = 1.2 x limit, as 5 moves of 2 mm
    r = lint_plate(build(tmp_path, _run([0.11975] * 5, 2.0)), 1)
    assert r["over_flow_moves"] == 5 and 14.3 < r["max_flow_mm3_s"] < 14.5


def test_arc_flow_uses_the_arc_length(tmp_path):
    gcode = ("M83\nG1 X10 Y0 F6000\n; CHANGE_LAYER\n; Z_HEIGHT: 0.2\n; FEATURE: Outer wall\n"
             "G3 X0 Y10 I-10 J0 E0.75\n")  # quarter circle, r 10: 15.708 mm, the chord is 14.142 mm
    r = lint_plate(build(tmp_path, gcode), 1)
    assert 11.4 < r["max_flow_mm3_s"] < 11.6 and r["over_flow_moves"] == 0


def test_unreadable_plate_none(tmp_path):
    ok = build(tmp_path, layers([100]))
    assert lint_plate(ok, 2) is None  # no such member
    bad = tmp_path / "bad.gcode.3mf"
    bad.write_bytes(b"not a zip")
    assert lint_plate(bad, 1) is None
    assert lint_plate(tmp_path / "missing.gcode.3mf", 1) is None


def test_over_the_byte_cap_none(tmp_path, monkeypatch):
    from slice_agent import lint

    monkeypatch.setattr(lint, "MAX_GCODE_BYTES", 100)
    assert lint_plate(build(tmp_path, layers([100] * 5)), 1) is None


def test_slice_answer_carries_lint(tmp_path):
    cfg, slicer, pc, client = harness(tmp_path, slicer=FakeSlicer(gcode=layers([100] * 3)))
    r = client.post("/slice", files=files(), headers=AUTH)
    assert r.status_code == 200, r.text
    body = r.json()
    assert list(body["lint"]) == ["1"] and body["lint"]["1"]["layers"] == 3
    assert body["lint"]["1"]["outer_wall_mm_s"] == 100.0


def test_one_failing_plate_keeps_the_others(tmp_path, monkeypatch):
    real = app_mod.lint_plate

    def flaky(sliced, plate):
        if plate == 2:
            raise RuntimeError("x")
        return real(sliced, plate)

    monkeypatch.setattr(app_mod, "lint_plate", flaky)
    cfg, slicer, pc, client = harness(tmp_path, slicer=FakeSlicer(plates=(1, 2), gcode=layers([100] * 3)))
    r = client.post("/slice", files=files(job(kit=True, plates=[1, 2], name="kit")), headers=AUTH)
    assert r.status_code == 200, r.text
    assert list(r.json()["lint"]) == ["1"]


def test_a_failing_linter_never_fails_the_slice(tmp_path, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(app_mod, "lint_plate", boom)
    cfg, slicer, pc, client = harness(tmp_path)
    r = client.post("/slice", files=files(), headers=AUTH)
    assert r.status_code == 200 and r.json()["lint"] is None
    assert "RuntimeError" in caplog.text and "secret detail" not in caplog.text


# -- cooling slowdown -------------------------------------------------------------------------------

COOLING = {"filament_diameter": ["1.75"], "filament_max_volumetric_speed": ["21"], "slow_down_layer_time": ["8"],
           "outer_wall_speed": ["200"], "outer_wall_line_width": "0.42", "layer_height": "0.2"}
_Z_F = 600  # the layer change's Z move: 0.2 mm at 10 mm/s


def timed(layers_: list[tuple[float, float]]) -> str:
    """One layer per (outer wall speed mm/s, layer time s): a Z move, then the outer wall out and back,
    long enough for the layer to take that time."""
    out = ["G90", "M83", "G1 X0 Y0 F9000"]
    for n, (speed, seconds) in enumerate(layers_, start=1):
        z = round(0.2 * n, 3)
        half = (seconds - 0.2 / (_Z_F / 60)) * speed / 2
        out += ["; CHANGE_LAYER", f"; Z_HEIGHT: {z}", f"G1 Z{z} F{_Z_F}", "; FEATURE: Outer wall",
                f"G1 X{half:.4f} Y0 E0.1 F{speed * 60:g}", "G1 X0 Y0 E0.1"]
    return "\n".join(out) + "\n"


def test_cooling_layers_are_counted(tmp_path):
    # expected outer speed min(200, 21 / (0.42 * 0.2) = 250) = 200 mm/s, slow_down_layer_time 8 s
    gcode = timed([(200, 3.0)] * 2 + [(20, 8.1)] * 18)
    found = lint_plate(build(tmp_path, gcode, settings=COOLING), 1)
    assert found["layers"] == 20
    assert found["cooling_layers"] == 18
    assert found["layer_time_s"] == pytest.approx(8.1, abs=0.05)


def test_a_large_part_has_no_cooling_layers(tmp_path):
    found = lint_plate(build(tmp_path, timed([(200, 30.0)] * 10), settings=COOLING), 1)
    assert found["cooling_layers"] == 0 and found["layer_time_s"] == pytest.approx(30.0, abs=0.05)


def test_a_slow_wall_on_a_short_layer_is_not_cooling(tmp_path):
    # the layer ends before slow_down_layer_time (under 0.95 x 8 s): the slicer did not stretch it
    found = lint_plate(build(tmp_path, timed([(20, 7.5)] * 10), settings=COOLING), 1)
    assert found["cooling_layers"] == 0


def test_flow_limit_lowers_the_expected_speed(tmp_path):
    # limit 4.2 -> 4.2 / 0.084 = 50 mm/s expected: walls at 50 mm/s are not slowed
    settings = {**COOLING, "filament_max_volumetric_speed": ["4.2"]}
    found = lint_plate(build(tmp_path, timed([(50, 8.1)] * 10), settings=settings), 1)
    assert found["cooling_layers"] == 0


def test_cooling_uses_the_plates_filament(tmp_path):
    settings = {**COOLING, "filament_diameter": ["1.75", "1.75"], "filament_max_volumetric_speed": ["21", "21"],
                "slow_down_layer_time": ["30", "8"]}
    found = lint_plate(build(tmp_path, timed([(20, 8.1)] * 10), settings=settings, filament_id="2"), 1)
    assert found["cooling_layers"] == 9  # the first layer is left out


@pytest.mark.parametrize("missing", ["slow_down_layer_time", "outer_wall_speed", "outer_wall_line_width",
                                     "layer_height", "filament_max_volumetric_speed"])
def test_missing_settings_count_no_cooling(tmp_path, missing):
    settings = {k: v for k, v in COOLING.items() if k != missing}
    found = lint_plate(build(tmp_path, timed([(20, 8.1)] * 10), settings=settings), 1)
    assert found["cooling_layers"] == 0 and found["layer_time_s"] == pytest.approx(8.1, abs=0.05)


def test_a_short_layer_at_the_min_speed_floor_is_cooling(tmp_path):
    # Studio hit slow_down_min_speed (20 mm/s) and stopped: the layer stays under 0.95 x 8 s
    settings = {**COOLING, "slow_down_min_speed": ["20"]}
    found = lint_plate(build(tmp_path, timed([(20, 5.0)] * 10), settings=settings), 1)
    assert found["cooling_layers"] == 9  # the first layer is left out
    found = lint_plate(build(tmp_path, timed([(20, 5.0)] * 10), settings=COOLING, name="b.gcode.3mf"), 1)
    assert found["cooling_layers"] == 0  # no slow_down_min_speed: the branch never fires


def test_a_floor_at_the_expected_speed_is_not_cooling(tmp_path):
    # slow_down_min_speed equals the speed asked for: a wall there is not slowed
    settings = {**COOLING, "slow_down_min_speed": ["200"]}
    found = lint_plate(build(tmp_path, timed([(200, 5.0)] * 10), settings=settings), 1)
    assert found["cooling_layers"] == 0
