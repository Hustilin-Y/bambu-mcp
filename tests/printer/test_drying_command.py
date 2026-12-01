"""AMS drying: the command, the allowlist and the report (design 2026-11-28, 17.2 and 17.3).

The payload follows Bambu Studio's DevDryer.cpp and ha-bambulab. Checked live on the P2S
on 2026-12-01 (AC7.7, checks D1 to D4).
"""

import pytest

from bambu_mcp.printer.link import _is_allowed, drying_setting, drying_stop
from bambu_mcp.printer.state import AmsDryer, PrinterState, apply
from bambu_profiles import load_profile

P2S, A1 = load_profile("p2s"), load_profile("a1")


def test_profile_drying_range():
    assert (P2S.ams_drying.temp_min, P2S.ams_drying.temp_max, P2S.ams_drying.hours_max) == (45, 65, 24)
    assert "ams_drying" not in P2S.unverified  # checked live 2026-12-01 (D1-D4)


def test_a1_has_no_drying():
    assert A1.ams_drying is None
    with pytest.raises(ValueError):
        drying_setting(ams=0, filament="PLA", temp=45, hours=1, cooling_temp=45, profile=A1)


def test_drying_payload_matches_studio():
    assert drying_setting(ams=0, filament="PETG", temp=65, hours=12, cooling_temp=55, profile=P2S) == {"print": {
        "sequence_id": "0", "command": "ams_filament_drying", "ams_id": 0, "zone_id": 0, "mode": 1,
        "filament": "PETG", "temp": 65, "duration": 12, "humidity": 0, "rotate_tray": False,
        "cooling_temp": 55, "close_power_conflict": False}}


@pytest.mark.parametrize("bad", [dict(temp=44), dict(temp=66), dict(hours=0), dict(hours=25), dict(filament="WOOD"),
                                 dict(ams=4), dict(ams=-1), dict(temp=50.5), dict(hours=True)])
def test_drying_refuses_out_of_range(bad):
    kw = dict(ams=0, filament="PLA", temp=45, hours=1, cooling_temp=45, profile=P2S) | bad
    with pytest.raises(ValueError):
        drying_setting(**kw)


def test_cooling_temp_raised_to_45():
    assert drying_setting(ams=1, filament="TPU", temp=65, hours=12, cooling_temp=40, profile=P2S)["print"]["cooling_temp"] == 45


def test_stop_payload():
    assert drying_stop(ams=2, profile=P2S) == {"print": {
        "sequence_id": "0", "command": "ams_filament_drying", "ams_id": 2, "mode": 0, "filament": "", "temp": 0,
        "duration": 0, "humidity": 0, "rotate_tray": False, "cooling_temp": 0, "close_power_conflict": False}}


def test_allowlist_admits_drying_only():
    start = drying_setting(ams=0, filament="PLA", temp=45, hours=1, cooling_temp=45, profile=P2S)
    assert _is_allowed(start, P2S) and _is_allowed(drying_stop(ams=0, profile=P2S), P2S)
    hot = {"print": {**start["print"], "temp": 90}}
    assert not _is_allowed(hot, P2S)
    humid = {"print": {**start["print"], "mode": 2}}
    assert not _is_allowed(humid, P2S)
    extra = {"print": {**start["print"], "anything": 1}}
    assert not _is_allowed(extra, P2S)
    assert not _is_allowed(start, A1)


def _unit(**fields):
    return {"print": {"ams": {"ams": [{"id": "0", "tray": [], **fields}]}}}


def test_dryer_status_from_info():
    off = apply(PrinterState.empty(), _unit(info="10001003", dry_time=0)).dryers
    assert off == (AmsDryer(0, "off", 0, None, None, None, ()),)
    drying = apply(PrinterState.empty(), _unit(info="10001023", dry_time=460,
                                               dry_setting={"dry_filament": "PETG", "dry_temperature": 65, "dry_duration": 12},
                                               dry_sf_reason=[])).dryers[0]
    assert (drying.status, drying.minutes_left, drying.temp, drying.hours, drying.filament) == ("drying", 460, 65, 12, "PETG")


def test_dry_setting_minus_one_is_none():
    dryer = apply(PrinterState.empty(), _unit(info="10001003", dry_setting={"dry_filament": "", "dry_temperature": -1,
                                                                             "dry_duration": -1})).dryers[0]
    assert (dryer.temp, dryer.hours, dryer.filament) == (None, None, None)


def test_reasons_and_unknown_info():
    dryer = apply(PrinterState.empty(), _unit(info="zz", dry_sf_reason=[1, "3", 99])).dryers[0]
    assert dryer.status == "unknown" and dryer.reasons == (1, 3, 99)


def test_garbage_dry_time_is_dropped():
    assert apply(PrinterState.empty(), _unit(info="10001023", dry_time=715827)).dryers[0].minutes_left is None


def test_cooling_temp_has_an_upper_bound():
    from bambu_mcp.materials import DRY_PRESETS
    from bambu_mcp.printer.link import DRY_COOLING_MAX
    for preset in DRY_PRESETS.values():  # every Studio preset still goes out
        assert drying_setting(ams=0, filament="PLA", temp=45, hours=1, cooling_temp=preset.cooling, profile=P2S)
    with pytest.raises(ValueError):
        drying_setting(ams=0, filament="PLA", temp=45, hours=1, cooling_temp=DRY_COOLING_MAX + 1, profile=P2S)
    start = drying_setting(ams=0, filament="PLA", temp=45, hours=1, cooling_temp=45, profile=P2S)
    assert not _is_allowed({"print": {**start["print"], "cooling_temp": 400}}, P2S)
