from dataclasses import replace

import pytest

from bambu_mcp.pause_reason import EMERGENCY_STAGES, OWNER_STAGES, classify, raw_fields
from bambu_mcp.printer.state import Hms, PrinterState

PAUSED = replace(PrinterState.empty(), gcode_state="PAUSE", stage=0, sub_stage=0)
FATAL = Hms(attr=0x03000300, code=0x00010001)
SERIOUS = Hms(attr=0x03000300, code=0x00020001)
COMMON = Hms(attr=0x07000300, code=0x00030001)
INFO = Hms(attr=0x07000300, code=0x00040001)
XCAM_INFO = Hms(attr=0x0C000300, code=0x00040008)  # the AI camera's module, whatever its level


def pause(stage, **fields):
    return replace(PAUSED, stage=stage, **fields)


@pytest.mark.parametrize("stage", [16, 30, 5])
def test_the_owners_own_pauses_are_never_resumed(stage):
    reason = classify(pause(stage), resumable=(0,))
    assert reason.kind == "owner"
    assert reason.text == OWNER_STAGES[stage]


@pytest.mark.parametrize("stage", [6, 17, 20, 21, 23, 26, 27, 28, 32, 33, 34, 35])
def test_emergencies_are_never_resumed(stage):
    reason = classify(pause(stage), resumable=(0,))
    assert reason.kind == "emergency"
    assert reason.text == EMERGENCY_STAGES[stage]


def test_reasons_in_russian():
    assert classify(pause(6), resumable=()).text == "закончился филамент"
    assert classify(pause(35), resumable=()).text == "засор сопла"


def test_the_service_pause_button_is_the_owners_pause_whatever_the_stage():
    reason = classify(pause(0), resumable=(0,), owner_pause=True)
    assert reason.kind == "owner" and "Пауза" in reason.text


@pytest.mark.parametrize("hms", [FATAL, SERIOUS, COMMON, XCAM_INFO])
def test_an_hms_blocks_the_resume(hms):
    reason = classify(pause(0, hms=(hms,)), resumable=(0,))
    assert reason.kind == "emergency"
    assert "HMS" in reason.text


def test_an_info_hms_outside_the_camera_does_not_block():
    assert classify(pause(0, hms=(INFO,)), resumable=(0,)).kind == "resumable"


def test_a_print_error_blocks_the_resume():
    reason = classify(pause(0, print_error=0x0300400D), resumable=(0,))
    assert reason.kind == "emergency"
    assert "0300400D" in reason.text


@pytest.mark.parametrize("stage", [0, 99, None, -1, 255])
def test_an_unknown_stage_is_not_resumed(stage):
    reason = classify(pause(stage), resumable=())
    assert reason.kind == "unknown"


def test_a_configured_stage_is_resumed():
    reason = classify(pause(99), resumable=(99,))
    assert reason.kind == "resumable"
    assert "99" in reason.text


def test_raw_fields():
    state = pause(0, sub_stage=4, print_error=0x0300400D, hms=(FATAL,))
    assert raw_fields(state) == "stg_cur 0, mc_print_sub_stage 4, print_error 0300400D, HMS 0300_0300_0001_0001"
    assert raw_fields(pause(None, sub_stage=None)) == "stg_cur -, mc_print_sub_stage -, print_error 0, HMS -"
