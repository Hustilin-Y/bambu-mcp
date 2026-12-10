import json
from dataclasses import replace
from pathlib import Path

import pytest

from bambu_mcp.printer.state import (
    EXTERNAL_AMS,
    EXTERNAL_TRAY,
    NozzleKind,
    PrinterState,
    Tray,
    apply,
    identity,
    nozzle_hardened,
    parse_nozzle_type,
)
from bambu_profiles import load_profile

FIXTURES = Path(__file__).parent.parent / "fixtures" / "p2s"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_full_report_idle():
    report = load("pushall_idle")
    state = apply(PrinterState.empty(), report)
    assert state.gcode_state == report["print"]["gcode_state"].upper()
    assert state.nozzle_diameter == 0.4
    assert len(state.trays) == 5  # 4 AMS slots and the external spool (vir_slot)
    assert [t.tray_type for t in state.trays] == ["PETG", "PETG", "PETG", None, "PLA"]
    assert all(t.remain_pct is None for t in state.trays[:4])
    assert (state.trays[4].ams, state.trays[4].slot) == (EXTERNAL_AMS, EXTERNAL_TRAY)
    assert state.trays[1].color_rgba == "057748FF"
    assert (state.trays[0].ams, state.trays[3].slot) == (0, 3)


def test_idle_state_value():
    state = apply(PrinterState.empty(), {"print": {"gcode_state": "idle"}})
    assert state.gcode_state == "IDLE"
    assert state.raw_unknown_state is None


@pytest.mark.synthetic
def test_partial_report_keeps_other_fields():
    base = apply(PrinterState.empty(), load("pushall_idle"))
    state = apply(base, {"print": {"mc_percent": 5}})
    assert state.percent == 5
    assert state.trays == base.trays
    assert state.nozzle_diameter == base.nozzle_diameter
    assert state.gcode_state == base.gcode_state
    assert base.percent == 100  # input state is not mutated


@pytest.mark.synthetic
def test_nozzle_from_device_info_or_legacy_field():
    empty = PrinterState.empty()
    dev = {"print": {"device": {"nozzle": {"info": [{"id": 0, "diameter": 0.6}]}}}}
    assert apply(empty, dev).nozzle_diameter == 0.6
    assert apply(empty, {"print": {"nozzle_diameter": "0.4"}}).nozzle_diameter == 0.4
    both = {"print": {"nozzle_diameter": "0.4", **dev["print"]}}
    assert apply(empty, both).nozzle_diameter == 0.6


@pytest.mark.synthetic
def test_unknown_gcode_state():
    state = apply(PrinterState.empty(), {"print": {"gcode_state": "WEIRD"}})
    assert state.gcode_state == "UNKNOWN"
    assert state.raw_unknown_state == "WEIRD"


def test_identity_from_running_fixture():
    report = load("running_layer1")
    state = apply(PrinterState.empty(), report)
    name, task_id, start = identity(state)
    assert name == report["print"]["subtask_name"]
    assert task_id == report["print"]["task_id"]
    assert start == report["print"].get("gcode_start_time")
    assert (state.layer, state.total_layers) == (1, 100)
    assert (state.percent, state.remaining_min) == (24, 21)


def test_non_dict_or_info_messages_ignored():
    base = apply(PrinterState.empty(), load("running_mid"))
    assert apply(base, load("version")) == replace(base, firmware="01.03.00.00")  # only the firmware changes
    assert apply(base, load("gcode_line")) == base
    assert apply(base, ["not", "a", "dict"]) == base  # type: ignore[arg-type]
    assert apply(base, {"print": "nope"}) == base


@pytest.mark.synthetic
def test_a_command_echo_is_not_a_report():
    # The printer answers project_file by echoing the request, new job's name and task id
    # included, while it still reports the last job's FINISH: that is no state of the printer.
    base = apply(PrinterState.empty(), load("finish"))
    echo = {"print": {
        "command": "project_file", "sequence_id": "7", "result": "success",
        "param": "Metadata/plate_1.gcode", "subtask_name": "new-job-1-p1", "task_id": "1795862079",
    }}
    assert apply(base, echo) == base
    pushed = apply(base, {"print": {"command": "push_status", "gcode_state": "PREPARE", "task_id": "1795862079"}})
    assert (pushed.gcode_state, pushed.task_id) == ("PREPARE", "1795862079")


@pytest.mark.synthetic
def test_hms_and_error_parsed():
    report = {"print": {"hms": [{"attr": 5, "code": 7}, {"bad": 1}], "print_error": 3}}
    state = apply(PrinterState.empty(), report)
    assert [(h.attr, h.code) for h in state.hms] == [(5, 7)]
    assert state.print_error == 3


def test_plate_from_running_fixture():
    assert apply(PrinterState.empty(), load("running_layer0")).plate == 1
    assert PrinterState.empty().plate is None


@pytest.mark.synthetic
@pytest.mark.parametrize(
    ("fields", "plate"),
    [
        ({"plate_idx": 2, "plate_id": 3, "gcode_file": "/data/Metadata/plate_4.gcode"}, 2),
        ({"plate_idx": 0, "plate_id": 3, "gcode_file": "/data/Metadata/plate_4.gcode"}, 3),
        ({"plate_idx": "x", "gcode_file": "/data/Metadata/plate_4.gcode"}, 4),
        ({"gcode_file": "/data/Metadata/plate_12.gcode"}, 12),
        ({"plate_id": True, "gcode_file": "/sdcard/cube.gcode"}, None),
        ({"plate_idx": -1}, None),
    ],
)
def test_plate_order_of_fields(fields, plate):
    assert apply(PrinterState.empty(), {"print": fields}).plate == plate


@pytest.mark.synthetic
def test_plate_kept_by_partial_reports_and_dropped_with_a_new_job():
    base = apply(PrinterState.empty(), {"print": {"subtask_name": "a", "task_id": "1", "plate_idx": 2}})
    assert apply(base, {"print": {"mc_percent": 5}}).plate == 2
    assert apply(base, {"print": {"subtask_name": "a", "task_id": "1"}}).plate == 2  # same job
    assert apply(base, {"print": {"subtask_name": "b", "task_id": "2"}}).plate is None
    assert apply(base, {"print": {"subtask_name": "b", "plate_idx": 3}}).plate == 3


@pytest.mark.synthetic
def test_rfid_remain_percent():
    tray = {"id": "2", "tray_type": "PLA", "tray_color": "FF0000FF", "remain": 80}
    report = {"print": {"ams": {"ams": [{"id": "0", "tray": [tray]}]}}}
    (parsed,) = apply(PrinterState.empty(), report).trays
    assert (parsed.ams, parsed.slot, parsed.remain_pct) == (0, 2, 80)


def test_state_parses_sdcard_and_task_id():
    empty = PrinterState.empty()
    assert (empty.sdcard, empty.task_id) == (None, None)
    idle = apply(empty, load("pushall_idle"))
    assert (idle.sdcard, idle.task_id) == (False, "1473955007")
    running = apply(idle, load("running_mid"))
    assert (running.sdcard, running.task_id) == (True, "1795385329")
    finish = apply(empty, load("finish"))
    assert (finish.sdcard, finish.task_id) == (True, "1795385329")
    # A partial report keeps them, the nested upload.task_id never wins.
    assert apply(running, {"print": {"mc_percent": 5}}).sdcard is True
    assert apply(running, {"print": {"upload": {"task_id": ""}}}).task_id == "1795385329"


@pytest.mark.synthetic
@pytest.mark.parametrize(("raw", "parsed"), [(True, True), (False, False), (1, None), ("true", None), (None, None)])
def test_sdcard_only_a_boolean_counts(raw, parsed):
    known = apply(PrinterState.empty(), {"print": {"sdcard": True}})
    assert apply(known, {"print": {"sdcard": raw}}).sdcard is parsed


# -- external spool -------------------------------------------------------------------


def _ext(state):
    return [t for t in state.trays if t.ams == EXTERNAL_AMS]


@pytest.mark.synthetic
def test_vt_tray_parsed_as_external():
    report = {"print": {"vt_tray": {"id": "254", "tray_type": "PLA", "tray_color": "FFFFFFFF", "remain": 80}}}
    state = apply(PrinterState.empty(), report)
    assert state.trays == (Tray(EXTERNAL_AMS, EXTERNAL_TRAY, "PLA", "FFFFFFFF", 80, present=True),)


@pytest.mark.synthetic
def test_vir_slot_parsed_as_external():
    report = {"print": {"vir_slot": [{"id": "255", "tray_type": "PETG", "tray_color": "000000FF", "remain": -1}]}}
    state = apply(PrinterState.empty(), report)
    assert state.trays == (Tray(EXTERNAL_AMS, EXTERNAL_TRAY, "PETG", "000000FF", None, present=True),)


@pytest.mark.synthetic
def test_vt_tray_kept_when_ams_absent():
    state = apply(PrinterState.empty(), load("pushall_idle"))
    later = apply(state, {"print": {"ams": {"ams": [{"id": "0", "tray": [{"id": "0", "tray_type": "ABS"}]}]}}})
    assert _ext(later) == _ext(state)
    assert [t.tray_type for t in later.trays if t.ams == 0] == ["ABS"]


@pytest.mark.synthetic
def test_ams_kept_when_vt_tray_absent():
    state = apply(PrinterState.empty(), load("pushall_idle"))
    later = apply(state, {"print": {"vt_tray": {"id": "254", "tray_type": "TPU"}}})
    assert [t.tray_type for t in later.trays if t.ams == 0] == ["PETG", "PETG", "PETG", None]
    assert [t.tray_type for t in _ext(later)] == ["TPU"]


@pytest.mark.synthetic
def test_empty_vt_tray_is_empty():
    state = apply(PrinterState.empty(), {"print": {"vt_tray": {"id": "254", "tray_type": ""}}})
    assert [t.tray_type for t in _ext(state)] == [None]


@pytest.mark.synthetic
@pytest.mark.parametrize("raw", [None, "x", [], [{"tray_type": "PLA"}, {"tray_type": "PETG"}], {"tray_type": 5}])
def test_odd_external_blocks_keep_state(raw):
    state = apply(PrinterState.empty(), {"print": {"vt_tray": {"id": "254", "tray_type": "PLA"}}})
    later = apply(state, {"print": {"vir_slot": raw}})
    assert _ext(later) == _ext(state)


def test_bed_temperature_follows_reports():
    empty = PrinterState.empty()
    assert empty.bed_temp is None
    hot = apply(empty, {"print": {"bed_temper": 64.9}})
    assert hot.bed_temp == 64.9
    assert apply(hot, {"print": {"mc_percent": 100}}).bed_temp == 64.9  # a report without it keeps it
    for bad in ("nan", True, None, "warm"):
        assert apply(hot, {"print": {"bed_temper": bad}}).bed_temp == 64.9


# -- AMS drying -----------------------------------------------------------------------


@pytest.mark.synthetic
def test_drying_units_parsed():
    units = [{"id": "0", "dry_time": 719, "tray": []}, {"id": "1", "dry_time": 0, "tray": []}]
    state = apply(PrinterState.empty(), {"print": {"ams": {"ams": units}}})
    assert state.drying == (0,)


@pytest.mark.synthetic
def test_drying_cleared_when_it_stops_and_kept_without_an_ams_block():
    state = apply(PrinterState.empty(), {"print": {"ams": {"ams": [{"id": "0", "dry_time": 30}]}}})
    assert apply(state, {"print": {"mc_percent": 5}}).drying == (0,)
    assert apply(state, {"print": {"ams": {"ams": [{"id": "0", "dry_time": 0}]}}}).drying == ()


@pytest.mark.parametrize("raw, expected", [("3", 3), (0, 0), (254, 254), (255, 255), ("x", None)])
def test_tray_now_is_kept(raw, expected):
    state = apply(PrinterState.empty(), {"print": {"ams": {"tray_now": raw}}})
    assert state.tray_now == expected


def test_a_report_without_ams_keeps_tray_now():
    state = apply(PrinterState.empty(), {"print": {"ams": {"tray_now": "2"}}})
    state = apply(state, {"print": {"mc_percent": 5}})
    assert state.tray_now == 2


# -- slot presence (design 2026-11-28, 16.5a) ------------------------------------------


def test_tray_exist_bits_set_presence():
    state = apply(PrinterState.empty(), load("pushall_idle"))
    assert [t.present for t in state.trays if t.ams == 0] == [True, True, True, False]


def test_no_exist_bits_means_unknown():
    report = {"print": {"ams": {"ams": [{"id": "0", "tray": [{"id": "0", "tray_type": "PLA"}]}]}}}
    assert apply(PrinterState.empty(), report).trays[0].present is None


def test_bad_exist_bits_means_unknown():
    report = {"print": {"ams": {"tray_exist_bits": "zz", "ams": [{"id": "0", "tray": [{"id": "0"}]}]}}}
    assert apply(PrinterState.empty(), report).trays[0].present is None


def test_second_unit_uses_its_own_bits():
    report = {"print": {"ams": {"tray_exist_bits": "20", "ams": [{"id": "1", "tray": [{"id": "0"}, {"id": "1"}]}]}}}
    assert [t.present for t in apply(PrinterState.empty(), report).trays] == [False, True]


def test_external_presence_follows_its_type():
    report = {"print": {"vt_tray": {"id": "254", "tray_type": "PETG", "tray_color": "161616FF"}}}
    assert apply(PrinterState.empty(), report).trays[0].present is True
    report = {"print": {"vt_tray": {"id": "254", "tray_type": ""}}}
    assert apply(PrinterState.empty(), report).trays[0].present is False


def test_gcode_file_is_kept():
    from bambu_mcp.printer.state import PrinterState, apply

    state = apply(PrinterState.empty(), {"print": {"gcode_state": "RUNNING", "gcode_file": "/mnt/sdcard/cube.gcode.3mf"}})
    assert state.gcode_file == "/mnt/sdcard/cube.gcode.3mf"


# -- read-only telemetry for the Print tab (plan 2026-12-03-print-tab-visual, Task 1) ----------

def test_telemetry_from_a_running_report():
    s = apply(PrinterState.empty(), load("running_mid"))
    assert (s.nozzle_temp, s.nozzle_target, s.bed_temp, s.bed_target) == (255.0, 255.0, 70.0, 70.0)
    assert s.chamber_temp == 39.0
    assert (s.fan_part, s.fan_aux, s.fan_chamber) == (90, 50, 50)
    assert (s.speed_level, s.speed_percent) == (2, 100)


def test_idle_and_finish_targets_are_zero_not_none():
    assert apply(PrinterState.empty(), load("finish")).nozzle_target == 0.0
    idle = apply(PrinterState.empty(), load("pushall_idle"))
    assert (idle.bed_target, idle.fan_part, idle.chamber_temp) == (0.0, 0, 25.0)


@pytest.mark.synthetic
def test_packed_device_temps_when_plain_keys_are_absent():
    report = {"print": {"device": {"extruder": {"info": [{"id": 0, "temp": 9175180}]},
                                   "bed": {"info": {"temp": 4587590}}}}}
    s = apply(PrinterState.empty(), report)
    assert (s.nozzle_temp, s.nozzle_target, s.bed_temp, s.bed_target) == (140.0, 140.0, 70.0, 70.0)


@pytest.mark.synthetic
def test_plain_keys_win_over_packed_device_temps():
    report = {"print": {"nozzle_temper": 200.5, "nozzle_target_temper": 220,
                        "device": {"extruder": {"info": [{"id": 0, "temp": 9175180}]}}}}
    s = apply(PrinterState.empty(), report)
    assert (s.nozzle_temp, s.nozzle_target) == (200.5, 220.0)


@pytest.mark.synthetic
def test_chamber_and_fans_fall_back():
    report = {"print": {"info": {"temp": 31},
                        "device": {"airduct": {"parts": [{"id": 16, "state": 40}, {"id": 32, "state": 70}]}}}}
    s = apply(PrinterState.empty(), report)
    assert (s.chamber_temp, s.fan_part, s.fan_aux, s.fan_chamber) == (31.0, 40, 70, None)


@pytest.mark.synthetic
def test_a_delta_without_telemetry_keeps_the_last_values():
    s = apply(apply(PrinterState.empty(), load("running_mid")), {"print": {"mc_percent": 50}})
    assert (s.nozzle_temp, s.chamber_temp, s.fan_part, s.speed_level) == (255.0, 39.0, 90, 2)


@pytest.mark.synthetic
def test_garbage_telemetry_is_ignored():
    report = {"print": {"nozzle_temper": "hot", "bed_temper": 9999, "chamber_temper": None,
                        "cooling_fan_speed": "x", "big_fan1_speed": "16", "spd_lvl": 9, "spd_mag": True,
                        "device": {"ctc": {"info": {"temp": float("nan")}}}}}
    s = apply(PrinterState.empty(), report)
    assert (s.nozzle_temp, s.bed_temp, s.chamber_temp, s.fan_part, s.fan_aux, s.speed_level,
            s.speed_percent) == (None, None, None, None, None, None, None)


@pytest.mark.synthetic
def test_fan_scale_rounds_to_tens():
    def fan(raw):
        return apply(PrinterState.empty(), {"print": {"cooling_fan_speed": raw}}).fan_part
    assert [fan("0"), fan("1"), fan("7"), fan("13"), fan("15"), fan(15)] == [0, 10, 50, 90, 100, 100]


# -- stg_cur: the printer's step within a print (the stage waits for preparation) ---------------------------

def test_stage_from_the_recorded_reports():
    assert apply(PrinterState.empty(), load("running_layer0")).stage == 11  # identifying the build plate
    assert apply(PrinterState.empty(), load("running_layer1")).stage == 0
    assert apply(PrinterState.empty(), load("running_mid")).stage == 0
    assert apply(PrinterState.empty(), load("finish")).stage == -1
    assert apply(PrinterState.empty(), load("pushall_idle")).stage == -1
    assert PrinterState.empty().stage is None


@pytest.mark.synthetic
def test_a_delta_without_stg_cur_keeps_the_stage():
    s = apply(apply(PrinterState.empty(), load("running_layer0")), {"print": {"mc_percent": 1}})
    assert s.stage == 11
    assert apply(s, {"print": {"stg_cur": 0}}).stage == 0
    assert apply(s, {"print": {"stg_cur": "x"}}).stage is None


def test_sub_stage_from_mc_print_sub_stage():
    """mc_print_sub_stage is kept for the pause log (auto resume, owner 2026-12-10)."""
    assert apply(PrinterState.empty(), load("running_mid")).sub_stage == 0
    assert PrinterState.empty().sub_stage is None
    s = apply(PrinterState.empty(), {"print": {"mc_print_sub_stage": 3}})
    assert s.sub_stage == 3
    assert apply(s, {"print": {"mc_percent": 1}}).sub_stage == 3


def test_chamber_light_on_from_pushall():
    assert apply(PrinterState.empty(), load("pushall_idle")).chamber_light is True


def test_chamber_light_off():
    report = {"print": {"lights_report": [{"node": "chamber_light", "mode": "off"}]}}
    assert apply(PrinterState.empty(), report).chamber_light is False


def test_chamber_light_missing_keeps_previous():
    on = apply(PrinterState.empty(), load("pushall_idle"))
    assert apply(on, {"print": {"mc_percent": 5}}).chamber_light is True
    assert PrinterState.empty().chamber_light is None


def test_chamber_light_odd_report_is_unknown():
    report = {"print": {"lights_report": [{"node": "work_light", "mode": "on"}]}}
    assert apply(PrinterState.empty(), report).chamber_light is None


def test_get_version_sets_firmware():
    report = {"info": {"command": "get_version", "module": [
        {"name": "ota", "sw_ver": "01.03.00.00"}, {"name": "esp32", "sw_ver": "01.12.34.56"},
    ]}}
    state = apply(PrinterState.empty(), report)
    assert state.firmware == "01.03.00.00"
    assert apply(state, {"print": {"gcode_state": "IDLE"}}).firmware == "01.03.00.00"  # kept by later reports


def test_get_version_without_ota_leaves_firmware_unset():
    report = {"info": {"command": "get_version", "module": [{"name": "esp32", "sw_ver": "01.12.34.56"}]}}
    assert apply(PrinterState.empty(), report).firmware is None
    assert apply(PrinterState.empty(), {"info": {"command": "get_version"}}).firmware is None


@pytest.mark.parametrize("text,expected", [
    ("HS01", NozzleKind("hardened", "standard")),
    ("HS01-0.4", NozzleKind("hardened", "standard")),
    ("HH00-0.6", NozzleKind("stainless", "high-flow")),
    ("HU05", NozzleKind("tungsten", "tpu-high-flow")),
    ("HS05", NozzleKind("tungsten", "standard")),
    ("hardened_steel", NozzleKind("hardened", "standard")),
    ("stainless_steel", NozzleKind("stainless", "standard")),
    ("N/A", None), ("", None), (None, None), ("HZ99", None), ("HS", None), ("HS07", None),
])
def test_parse_nozzle_type(text, expected):
    assert parse_nozzle_type(text) == expected


def test_fixture_report_has_kind_cali_and_humidity():
    state = apply(PrinterState.empty(), load("pushall_idle"))
    assert state.nozzle_kind == NozzleKind("hardened", "standard")
    assert [t.cali_idx for t in state.trays if t.ams == 0][:3] == [7, -1, -1]
    assert state.dryers[0].humidity_pct == 13.0


def test_partial_report_keeps_nozzle_kind_and_reads_the_device_node():
    base = apply(PrinterState.empty(), load("pushall_idle"))
    assert apply(base, {"print": {"mc_percent": 5}}).nozzle_kind == base.nozzle_kind
    assert apply(base, {"print": {"nozzle_type": "N/A"}}).nozzle_kind is None
    device = {"device": {"nozzle": {"info": [{"id": 0, "type": "HH00-0.6"}]}}}
    assert apply(PrinterState.empty(), {"print": device}).nozzle_kind == NozzleKind("stainless", "high-flow")


def test_humidity_ignores_the_index_and_garbage():
    unit = {"id": "0", "humidity": "5", "humidity_raw": "n/a", "tray": []}
    state = apply(PrinterState.empty(), {"print": {"ams": {"ams": [unit]}}})
    assert state.dryers[0].humidity_pct is None


def test_nozzle_hardened_falls_back_to_profile():
    p2s = load_profile("p2s")
    empty = PrinterState.empty()
    assert nozzle_hardened(empty, p2s, "0.4") is True
    assert nozzle_hardened(empty, p2s, "0.2") is False
    assert nozzle_hardened(empty, load_profile("a1"), "0.4") is False
    assert nozzle_hardened(replace(empty, nozzle_kind=NozzleKind("stainless", "standard")), p2s, "0.4") is False
    assert nozzle_hardened(replace(empty, nozzle_kind=NozzleKind("tungsten", "standard")), load_profile("a1"), "0.4") is True
