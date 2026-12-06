"""Calibration run planning (filament KB stage 5B): pure functions."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.calibration_runs import (
    RUN_PROCESS,
    calibration_test_text,
    fit_values,
    guard_lines,
    plan_retraction,
    plan_tower,
    run_process,
    tower_job_temps,
)
from bambu_mcp.catalogue import Line
from bambu_mcp.manifest import load_manifest
from bambu_mcp.store.models import CalibrationRun, Spool

FIX = Path(__file__).parent / "fixtures" / "manifest"
NOW = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
PETG = Line(id="sunlu-petg", brand="SUNLU", name="PETG", material="PETG", nozzle_c=(230, 260))
BARE = Line(id="x-pla", brand="X", name="PLA", material="PLA")


def run(**kw) -> CalibrationRun:
    data = dict(
        id=3, kind="temp_tower", line_id="sunlu-petg", spool_id=2, slot=1, nozzle_diameter="0.4",
        nozzle_type="standard", material="PETG", variable="nozzle_temperature",
        plan={"values": [260, 255, 250, 245, 240, 235, 230], "step": 5}, process=RUN_PROCESS["0.4"],
        status="ready", error=None, winner=None, calibration_id=None, fit_id=None, created_at=NOW, closed_at=None,
    )
    data.update(kw)
    return CalibrationRun(**data)


def spool(id: int) -> Spool:
    return Spool(id, "SUNLU", "PETG", "Black", "#000000", None, 700, 1000, 800, True, line_id="sunlu-petg")


def test_tower_from_the_line_range_hottest_first():
    assert plan_tower(PETG, None, None) == (260, 255, 250, 245, 240, 235, 230)


def test_tower_without_a_range_asks_for_start():
    with pytest.raises(ValueError, match="укажи start"):
        plan_tower(BARE, None, None)
    assert plan_tower(BARE, 220, 200) == (220, 215, 210, 205, 200)


def test_tower_clamps_and_orders():
    assert plan_tower(PETG, 330, 300, 10)[0] == 320
    assert plan_tower(PETG, 230, 250, 10) == (250, 240, 230)


@pytest.mark.parametrize("start, stop, step", [(260, 260, 5), (300, 200, 5), (260, 230, 0), (260, 230, 21)])
def test_tower_refuses_too_few_or_too_many_blocks_or_a_bad_step(start, stop, step):
    with pytest.raises(ValueError):
        plan_tower(PETG, start, stop, step)


def test_retraction_defaults_by_material():
    assert plan_retraction("PLA") == (0.2, 0.4, 0.6, 0.8, 1.0, 1.2)
    assert plan_retraction("PETG") == (0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4)
    assert plan_retraction("ABS") == (0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4)
    assert plan_retraction("pla") == (0.2, 0.4, 0.6, 0.8, 1.0, 1.2)


def test_retraction_values_and_ranges():
    assert plan_retraction("PETG", values=[0.5, 0.3]) == (0.3, 0.5)
    assert plan_retraction("PETG", start=0.4, stop=0.8, step=0.2) == (0.4, 0.6, 0.8)
    with pytest.raises(ValueError, match="filament_retraction_length"):
        plan_retraction("PETG", values=[11])
    with pytest.raises(ValueError):
        plan_retraction("PETG", values=[0.1 * i for i in range(1, 12)])


def test_retraction_speed_has_no_defaults():
    with pytest.raises(ValueError, match="speed"):
        plan_retraction("PETG", variable="speed")
    assert plan_retraction("PETG", values=[30, 40], variable="speed") == (30, 40)
    with pytest.raises(ValueError, match="filament_retraction_speed"):
        plan_retraction("PETG", values=[30.5], variable="speed")


def test_fit_values_match_the_coupon():
    assert fit_values("press") == (0.0, 0.05, 0.1, 0.15, 0.2, 0.25)
    assert fit_values("hole", 0.1, 0.3, 0.1) == (0.1, 0.2, 0.3)
    with pytest.raises(ValueError, match="hole"):
        fit_values("shaft")


def test_tower_job_temps_from_the_fixture():
    info = load_manifest(FIX / "temp_tower.print.json").calibration
    first, rest = tower_job_temps(info)
    assert first == 250
    assert rest == ((11.0, 245), (21.0, 240), (31.0, 235), (41.0, 230), (51.0, 225), (61.0, 220))


def test_guard():
    assert guard_lines(run(), spool(2)) == []
    assert guard_lines(run(), spool(5)) == ["прогон #3 для катушки 2, в слоте катушка 5"]
    assert guard_lines(run(), None) == ["прогон #3 для катушки 2, в слоте нет катушки"]
    assert guard_lines(run(status="cancelled"), spool(2)) == ["прогон #3 закрыт, задание не печатаю"]
    assert guard_lines(run(status="done"), spool(2)) == ["прогон #3 закрыт, задание не печатаю"]


def test_test_text():
    assert calibration_test_text(run()) == "temp tower run #3, 260-230 step 5, 0.20mm Standard @BBL P2S"
    retr = run(id=4, kind="retraction", variable="filament_retraction_length",
               plan={"values": [0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4]})
    assert calibration_test_text(retr) == "retraction run #4, 0.2-1.4 step 0.2, 0.20mm Standard @BBL P2S"
    speed = run(id=5, kind="retraction", variable="filament_retraction_speed", plan={"values": [30, 50]})
    assert calibration_test_text(speed) == "retraction speed run #5, 30, 50, 0.20mm Standard @BBL P2S"


def test_run_process():
    assert run_process("0.4") == "0.20mm Standard @BBL P2S"
    with pytest.raises(ValueError, match="только для сопла 0.4"):
        run_process("0.6")
