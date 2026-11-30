"""AMS drying in the service and the MCP tools (design 2026-11-28, 17.4)."""

import pytest

from bambu_mcp.drying import DryRefused
from bambu_mcp.materials import DRY_PRESETS, dry_preset
from bambu_mcp.printer.link import drying_setting, drying_stop
from bambu_mcp.store.models import Spool
from bambu_mcp.printer.link import LinkStatus
from test_service import FakeLink, _status, harness, texts  # noqa: F401 - the service harness fixture


class DryLink(FakeLink):
    def __init__(self, on_report, on_status):
        super().__init__(on_report, on_status)
        self.dries: list[dict] = []

    def dry(self, ams, filament, temp, hours, cooling_temp):
        payload = drying_setting(ams=ams, filament=filament, temp=temp, hours=hours, cooling_temp=cooling_temp)
        self.dries.append(payload["print"])
        return payload

    def dry_stop(self, ams):
        payload = drying_stop(ams=ams)
        self.dries.append(payload["print"])
        return payload


def unit(info="10001003", dry_time=0, reasons=(), bits="F", state="IDLE"):
    return {"print": {"gcode_state": state, "ams": {"tray_exist_bits": bits, "ams": [{
        "id": "0", "info": info, "dry_time": dry_time, "dry_sf_reason": list(reasons),
        "tray": [{"id": str(i), "tray_type": "PETG"} for i in range(4)]}]}}}


DRYING = "10001023"
COOLING = "10001033"


@pytest.fixture
async def svc(harness):
    harness.link_class = DryLink
    service = await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    await harness.feed_report(unit())
    return harness, service


def spool(id, material):
    return Spool(id=id, brand="x", material=material, color_name="c", color_hex="#FFFFFF", filament_preset="p",
                 price_uah=1, net_g=1000, remaining_g=1000, active=True)


def test_presets_cooling_at_least_45():
    assert all(p.cooling >= 45 for p in DRY_PRESETS.values())
    assert DRY_PRESETS["PETG"].temp == 65 and DRY_PRESETS["PLA"].temp == 45


def test_preset_is_lowest_among_unit_spools():
    assert dry_preset([spool(1, "PLA"), spool(2, "PETG")]).type == "PLA"
    assert dry_preset([spool(2, "PETG"), spool(3, "ABS")]).temp == 65
    assert dry_preset([]).type == "PLA"
    assert dry_preset([spool(4, "PETG-CF")]).type == "PETG"


async def test_start_sends_once_with_the_unit_preset(svc):
    h, service = svc
    for slot in range(2):
        s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
        h.store.map_slot(0, slot, s)
    service.start_drying(0)
    [sent] = h.links[-1].dries
    assert (sent["filament"], sent["temp"], sent["duration"], sent["cooling_temp"]) == ("PETG", 65, 12, 55)
    assert service.drying_watch()[0]["state"] == "starting"


async def test_start_with_owner_values(svc):
    h, service = svc
    service.start_drying(0, temp=50, hours=3)
    assert (h.links[-1].dries[0]["temp"], h.links[-1].dries[0]["duration"]) == (50, 3)
    with pytest.raises(DryRefused) as refused:
        service.start_drying(0, temp=90)
    assert refused.value.code == "range"


async def test_start_refused_while_printing(svc):
    h, service = svc
    await h.feed_report(unit(state="RUNNING"))
    with pytest.raises(DryRefused) as refused:
        service.start_drying(0)
    assert refused.value.code == "busy" and h.links[-1].dries == []


async def test_start_refused_with_printer_reason(svc):
    h, service = svc
    await h.feed_report(unit(reasons=[1]))
    with pytest.raises(DryRefused) as refused:
        service.start_drying(0)
    assert refused.value.code == "reason" and "мощности" in refused.value.text


async def test_start_refused_while_drying(svc):
    h, service = svc
    await h.feed_report(unit(info=DRYING, dry_time=400))
    with pytest.raises(DryRefused) as refused:
        service.start_drying(0)
    assert refused.value.code == "already"


async def test_unknown_unit_refused(svc):
    _, service = svc
    with pytest.raises(DryRefused) as refused:
        service.start_drying(2)
    assert refused.value.code == "no_unit"


async def test_status_after_start_means_started(svc):
    h, service = svc
    service.start_drying(0)
    await h.feed_report(unit(info=DRYING, dry_time=720))
    assert service.drying_watch()[0]["state"] == "started"


async def test_no_status_in_30s_reports_ignored(svc):
    h, service = svc
    service.start_drying(0)
    h.clock.advance(seconds=31)
    watch = service.drying_watch()[0]
    assert watch["state"] == "ignored" and "не принял" in watch["why"]
    assert len(h.links[-1].dries) == 1  # never resent


async def test_stop_only_while_drying(svc):
    h, service = svc
    with pytest.raises(DryRefused) as refused:
        service.stop_drying(0)
    assert refused.value.code == "not_drying"
    await h.feed_report(unit(info=DRYING, dry_time=400))
    service.stop_drying(0)
    assert h.links[-1].dries[-1]["mode"] == 0


async def test_end_text_once_and_not_after_our_stop(svc):
    h, service = svc
    await h.feed_report(unit(info=DRYING, dry_time=10))
    await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())
    await h.feed_report(unit())
    assert [t for t in texts(h.notifier) if "Сушка AMS 1 закончилась" in t] == ["🌬 Сушка AMS 1 закончилась."]
    await h.feed_report(unit(info=DRYING, dry_time=400), minutes=10)
    service.stop_drying(0)
    await h.feed_report(unit())
    assert len([t for t in texts(h.notifier) if "закончилась" in t]) == 1


async def test_a1_refuses(harness, tmp_path):
    from bambu_mcp.config import Settings
    harness.settings = Settings(data_dir=tmp_path, printer="a1")
    harness.link_class = DryLink
    service = await harness.start()
    await _status(harness, LinkStatus.CONNECTED)
    with pytest.raises(DryRefused) as refused:
        service.start_drying(0)
    assert refused.value.code == "unsupported"
    with pytest.raises(DryRefused) as refused:
        service.stop_drying(0)
    assert refused.value.code == "unsupported"
    assert harness.links[-1].dries == []  # nothing reached the printer


# -- MCP tools ----------------------------------------------------------------------------

from test_mcp_server import h  # noqa: E402,F401 - the MCP harness fixture


def test_mcp_start_drying_calls_the_service(h):
    calls = []
    h.service.start_drying = lambda ams, temp=None, hours=None: calls.append((ams, temp, hours)) or {"temp": 45}
    out = h.call("dry_ams", ams=0, temp=50, hours=2)
    assert calls == [(0, 50, 2)] and out["sent"] == {"temp": 45}


def test_mcp_drying_refusal_is_english(h):
    def refuse(ams, temp=None, hours=None):
        raise DryRefused("busy", "the printer is RUNNING: no drying during a print")
    h.service.start_drying = refuse
    result = h.call_raw("dry_ams", ams=0)
    assert result.get("isError") and "RUNNING" in str(result)


def test_mcp_stop_drying(h):
    calls = []
    h.service.stop_drying = calls.append
    h.call("stop_drying", ams=1)
    assert calls == [1]


def test_mcp_drying_tools_are_destructive_like_pause(h):
    tools = {t["name"]: t for t in h.rpc("tools/list")["tools"]}
    for name in ("dry_ams", "stop_drying"):
        hints = tools[name]["annotations"]
        assert hints["readOnlyHint"] is False and hints["destructiveHint"] is True


async def test_second_start_refused_while_the_first_is_unconfirmed(svc):
    h, service = svc
    service.start_drying(0)
    with pytest.raises(DryRefused) as refused:
        service.start_drying(0)
    assert refused.value.code == "already" and len(h.links[-1].dries) == 1


async def test_preset_counts_loaded_slots_without_a_spool(svc):
    h, service = svc
    s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    h.store.map_slot(0, 1, s)
    report = unit()
    report["print"]["ams"]["ams"][0]["tray"][0]["tray_type"] = "PLA"  # an RFID spool not in the inventory
    await h.feed_report(report)
    service.start_drying(0)
    assert h.links[-1].dries[0]["temp"] == 45


async def test_a_late_start_clears_the_ignored_note(svc):
    h, service = svc
    service.start_drying(0)
    h.clock.advance(seconds=31)
    assert service.drying_watch()[0]["state"] == "ignored"
    await h.feed_report(unit(info=DRYING, dry_time=700))
    assert service.drying_watch()[0]["state"] == "started"


def test_ams_status_shows_the_dryers_and_the_watch(h):
    from bambu_mcp.printer.state import AmsDryer
    h.service.state = h.service.state.__class__(**{**h.service.state.__dict__,
                                                   "dryers": (AmsDryer(0, "off", 0, None, None, None, ()),)})
    h.service.drying_watch = lambda: {0: {"state": "ignored", "why": "Принтер не принял команду сушки."}}
    out = h.call("ams_status")
    assert out["dryers"] == [{"ams": 0, "status": "off", "minutes_left": 0, "temp": None, "hours": None,
                              "filament": None, "reasons": [], "start": "ignored", "why": "Принтер не принял команду сушки."}]


STOPPING = "10001043"


def ends(h):
    return [t for t in texts(h.notifier) if "закончилась" in t]


async def test_end_text_once_per_run_when_the_status_flaps(svc):
    h, service = svc
    await h.feed_report(unit(info=DRYING, dry_time=300))
    await h.feed_report(unit(dry_time=0))
    await h.feed_report(unit(info=DRYING, dry_time=297), minutes=3)  # the same run reported again
    await h.feed_report(unit(dry_time=0), minutes=3)
    await h.feed_report(unit(info=DRYING, dry_time=290), minutes=3)
    await h.feed_report(unit(dry_time=0), minutes=3)
    assert len(ends(h)) == 1
    await h.feed_report(unit(info=DRYING, dry_time=720), minutes=10)  # a new run from the printer's screen
    await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())
    assert len(ends(h)) == 2


async def test_our_start_begins_a_new_run(svc):
    h, service = svc
    await h.feed_report(unit(info=DRYING, dry_time=5))
    await h.feed_report(unit())
    service.start_drying(0, hours=1)
    await h.feed_report(unit(info=DRYING, dry_time=5))  # the last minutes of a short run
    await h.feed_report(unit(), minutes=10)
    assert len(ends(h)) == 2


async def test_no_end_text_after_a_restart(svc):
    h, service = svc
    await h.feed_report(unit(info=DRYING, dry_time=400))
    await h.stop()
    await h.start()
    await _status(h, LinkStatus.CONNECTED)
    await h.feed_report(unit())  # it ended while the service was down
    await h.feed_report(unit())
    assert ends(h) == []


async def test_watch_ignores_reports_without_dryer_data(svc):
    h, service = svc
    service.start_drying(0)
    for _ in range(3):
        await h.feed_report({"print": {"gcode_state": "IDLE", "mc_percent": 0}}, minutes=0.1)
    assert service.drying_watch()[0]["state"] == "starting"  # 18 s: not yet
    await h.feed_report({"print": {"gcode_state": "IDLE"}}, minutes=0.25)
    watch = service.drying_watch()[0]
    assert watch["state"] == "ignored" and "не принял" in watch["why"]
    assert len(h.links[-1].dries) == 1


async def test_stop_while_starting_is_refused(svc):
    h, service = svc
    service.start_drying(0)
    with pytest.raises(DryRefused) as refused:
        service.stop_drying(0)
    assert refused.value.code == "not_drying"
    assert len(h.links[-1].dries) == 1 and service.drying_watch()[0]["state"] == "starting"


async def test_stop_while_stopping_is_refused(svc):
    h, service = svc
    await h.feed_report(unit(info=STOPPING, dry_time=0))
    with pytest.raises(DryRefused) as refused:
        service.stop_drying(0)
    assert refused.value.code == "stopping" and refused.value.text == "AMS уже останавливается."
    assert h.links[-1].dries == []
