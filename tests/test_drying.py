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
                              "filament": None, "reasons": [], "humidity_pct": None, "start": "ignored", "why": "Принтер не принял команду сушки."}]


STOPPING = "10001043"


def stops(h):
    return [t for t in texts(h.notifier) if "раньше времени" in t]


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
    assert len(stops(h)) == 1 and ends(h) == []
    await h.feed_report(unit(info=DRYING, dry_time=2), minutes=288)  # it did dry to the end
    await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())
    assert len(stops(h)) == 1 and len(ends(h)) == 1
    await h.feed_report(unit(info=DRYING, dry_time=720), minutes=10)  # a new run from the printer's screen
    await h.feed_report(unit(info=DRYING, dry_time=1), minutes=719)
    await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())
    assert len(ends(h)) == 2


@pytest.mark.parametrize("cooling", [False, True])
async def test_a_run_stopped_on_the_screen_dries_no_spool(svc, cooling):
    h, service = svc
    spool_id = _slot(h, 0, "PETG")
    await h.feed_report(unit(info=DRYING, dry_time=715))
    if cooling:
        await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())
    assert ends(h) == []
    assert stops(h) == ["🌬 Сушка AMS 1 остановлена раньше времени, оставалось 11 ч 55 мин. Катушки сухими не отмечены."]
    assert next(s for s in h.store.spools() if s.id == spool_id).last_dried_on is None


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


# -- defaults from catalogue lines, dried-on dates (filament KB stage 4, task 3) ---------------

import dataclasses  # noqa: E402
from datetime import date  # noqa: E402

from bambu_mcp.catalogue import Catalogue, load_builtin  # noqa: E402
from bambu_mcp.config import Settings  # noqa: E402
from bambu_mcp.materials import dry_settings  # noqa: E402

RNG = Settings().profile.ams_drying


def lined(id, material, line_id):
    return dataclasses.replace(spool(id, material), line_id=line_id)


def cat(**lines):
    base = load_builtin().get("sunlu-petg")
    return Catalogue({k: dataclasses.replace(base, id=k, **v) for k, v in lines.items()})


def test_settings_lowest_temp_longest_hours_of_linked_lines():
    c = cat(a={"dry_c": 50, "dry_h": 8}, b={"dry_c": 65, "dry_h": 12})
    preset, temp, hours = dry_settings([lined(1, "PETG", "a"), lined(2, "PETG", "b")], c, RNG)
    assert (preset.type, temp, hours) == ("PETG", 50, 12)


def test_settings_unlinked_spool_keeps_material_preset():
    c = cat(a={"dry_c": 60, "dry_h": 6})
    _, temp, hours = dry_settings([lined(1, "PETG", "a"), spool(2, "PLA"), "PLA"], c, RNG)
    assert (temp, hours) == (45, 6)  # the PLA preset 45 is the lowest, hours from the line
    assert dry_settings([spool(1, "PETG"), "PLA"], c, RNG)[1:] == (45, 12)  # nothing linked: as before
    assert dry_settings([lined(1, "PETG", "gone")], c, RNG)[1:] == (65, 12)  # unknown line id: unlinked


def test_settings_line_without_dry_values_counts_as_unlinked():
    c = cat(a={"dry_c": None, "dry_h": None})
    assert dry_settings([lined(1, "PETG", "a")], c, RNG)[1:] == (65, 12)


def test_settings_clamped_to_the_profile_range():
    c = cat(a={"dry_c": 150, "dry_h": 99})
    _, temp, hours = dry_settings([lined(1, "PETG", "a")], c, RNG)
    assert (temp, hours) == (RNG.temp_max, RNG.hours_max)
    c = cat(a={"dry_c": 5, "dry_h": 0.2})
    _, temp, hours = dry_settings([lined(1, "PETG", "a")], c, RNG)
    assert (temp, hours) == (RNG.temp_min, 1)


def line_local(h, line_id, **values):
    h.store.put_local_line(line_id, values)


async def test_start_uses_lines_and_explicit_values_win(svc):
    h, service = svc
    line_local(h, "sunlu-petg", dry_c=50, dry_h=8)
    s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000, line_id="sunlu-petg")
    h.store.map_slot(0, 0, s)
    service.start_drying(0)
    assert (h.links[-1].dries[0]["temp"], h.links[-1].dries[0]["duration"]) == (50, 8)
    assert h.links[-1].dries[0]["filament"] == "PETG"
    service._dry_watch.clear()
    service.start_drying(0, temp=60)
    assert (h.links[-1].dries[1]["temp"], h.links[-1].dries[1]["duration"]) == (60, 8)


def _today(service):
    return service._clock().astimezone(service._tz).date().isoformat()


def _dried(h):
    return {s.id: s.last_dried_on for s in h.store.spools(active_only=False)}


async def test_natural_end_marks_every_active_mapped_spool(svc):
    h, service = svc
    a = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    b = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    gone = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    other_unit = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    h.store.map_slot(0, 0, a)
    h.store.map_slot(0, 1, b)
    h.store.map_slot(0, 2, gone)
    h.store.map_slot(1, 0, other_unit)
    h.store.update_spool(gone, active=False)
    await h.feed_report(unit(info=DRYING, dry_time=10))
    await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())  # slot 3 has no spool: nothing breaks
    assert _dried(h) == {a: _today(service), b: _today(service), gone: None, other_unit: None}


async def test_owner_stop_marks_nobody(svc):
    h, service = svc
    s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    h.store.map_slot(0, 0, s)
    await h.feed_report(unit(info=DRYING, dry_time=400))
    service.stop_drying(0)
    await h.feed_report(unit())
    assert _dried(h) == {s: None}


def test_mcp_mark_dried(h):
    s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    out = h.call("mark_dried", spool_id=s, dried_on="2026-11-30")
    assert out["last_dried_on"] == "2026-11-30"
    out = h.call("mark_dried", spool_id=s)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    assert out["last_dried_on"] == datetime.now(ZoneInfo(h.settings.timezone)).date().isoformat()


def test_mcp_mark_dried_validates(h):
    s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    assert h.call_raw("mark_dried", spool_id=s, dried_on="30.11.2026").get("isError")
    assert h.call_raw("mark_dried", spool_id=999).get("isError")
    assert h.store.spools()[0].last_dried_on is None


# -- daily drying reminder (filament KB stage 4, task 4) ----------------------------------------

from datetime import UTC, datetime, timedelta  # noqa: E402

from bambu_mcp.service import Service  # noqa: E402

from test_service import T0, until  # noqa: E402

CLOSING = "Сушить: попроси ассистента или нажми в Складе."


def _ago(days):
    return (T0.date() - timedelta(days=days)).isoformat()


def _slot(h, slot, material, dried_days=None, ams=0, line_id=None, color="c"):
    s = h.store.add_spool("x", material, color, "#FFFFFF", "p", 1, 1000, line_id=line_id)
    if dried_days is not None:
        h.store.update_spool(s, last_dried_on=_ago(dried_days))
    h.store.map_slot(ams, slot, s)
    return s


async def _fire(h, service, now=T0):
    """Run the check, let the outbox deliver, return the reminder text sent (None when none)."""
    before = len(h.notifier.sent)
    queued = service.check_drying_reminder(now)
    await until(lambda: h.store.outbox_count() == 0)
    sent = [m["text"] for m in h.notifier.sent[before:]]
    assert queued == bool(sent)
    return sent[0] if sent else None


async def test_reminder_waits_for_the_hour(svc):
    h, service = svc
    _slot(h, 0, "PA", 30)
    assert await _fire(h, service, T0.replace(hour=7)) is None  # 09:00 in Kyiv, the hour is 10
    assert h.store.get_meta("dry_remind_on") is None
    assert await _fire(h, service, T0.replace(hour=8)) is not None  # 10:00 sharp


async def test_reminder_high_limit_is_seven_days(svc):
    h, service = svc
    _slot(h, 0, "PA", 8, color="old")
    _slot(h, 1, "PA", 6, color="fresh")
    text = await _fire(h, service)
    assert "old" in text and "fresh" not in text and "8 дн." in text


async def test_reminder_medium_limit_is_twenty_one_days(svc):
    h, service = svc
    _slot(h, 0, "PETG", 22, color="old")
    _slot(h, 1, "PETG", 20, color="fresh")
    text = await _fire(h, service)
    assert "old" in text and "fresh" not in text and "22 дн." in text


async def test_reminder_unknown_date_and_exact_wording(svc):
    h, service = svc
    _slot(h, 0, "PA", None, color="mystery")
    text = await _fire(h, service)
    assert "mystery" in text and "когда сушилась, неизвестно" in text
    assert text.rstrip().endswith(CLOSING)


async def test_reminder_never_lists_low_or_spools_outside_slots(svc):
    h, service = svc
    _slot(h, 0, "PLA", 400, color="plain")
    h.store.add_spool("x", "PA", "shelf", "#FFFFFF", "p", 1, 1000)  # not in a slot
    off = _slot(h, 1, "PA", 400, color="retired")
    h.store.update_spool(off, active=False)
    assert await _fire(h, service) is None
    assert h.store.get_meta("dry_remind_on") is None


async def test_reminder_uses_the_catalogue_line_level(svc):
    h, service = svc
    line_local(h, "sunlu-petg", hygroscopic="high")
    _slot(h, 0, "PETG", 8, line_id="sunlu-petg", color="linked")  # medium by material, high by the line
    assert "linked" in await _fire(h, service)


async def test_reminder_groups_by_unit(svc):
    h, service = svc
    _slot(h, 0, "PA", 30, color="first")
    _slot(h, 0, "PA", 30, ams=1, color="second")
    report = unit(bits="FF")
    report["print"]["ams"]["ams"].append({"id": "1", "info": "10001003", "dry_time": 0, "dry_sf_reason": [],
                                          "tray": [{"id": str(i), "tray_type": "PA"} for i in range(4)]})
    await h.feed_report(report)
    text = await _fire(h, service)
    assert text.index("AMS 1") < text.index("first") < text.index("AMS 2") < text.index("second")


async def test_reminder_once_a_day_and_across_a_restart(svc):
    h, service = svc
    _slot(h, 0, "PA", 30)
    assert await _fire(h, service) is not None
    assert await _fire(h, service, T0 + timedelta(hours=1)) is None  # same day
    assert h.store.get_meta("dry_remind_on") == T0.astimezone(service._tz).date().isoformat()
    fresh = Service(service._secrets, h.settings, h.store, h.notifier, h._factory, service._camera, clock=h.clock)
    fresh._state = service._state  # the restarted service already heard the printer
    assert fresh.check_drying_reminder(T0 + timedelta(hours=2)) is False  # the message left the outbox, still no duplicate
    assert h.store.outbox_count() == 0
    assert await _fire(h, service, T0 + timedelta(days=1)) is not None  # next day: a new one


async def test_reminder_empty_list_sends_nothing(svc):
    h, service = svc
    assert await _fire(h, service) is None
    assert h.store.get_meta("dry_remind_on") is None


async def test_reminder_text_has_no_em_dash_or_semicolon(svc):
    h, service = svc
    _slot(h, 0, "PA", 30)
    _slot(h, 1, "PA", None)
    text = await _fire(h, service)
    assert "—" not in text and ";" not in text


async def test_reminder_skips_the_external_spool_and_an_ams_ht(svc):
    h, service = svc
    _slot(h, 0, "PA", 30, color="inside")
    _slot(h, 254, "PA", None, ams=255, color="outside")
    _slot(h, 0, "PA", None, ams=128, color="ht")
    rep = unit()
    rep["print"]["vt_tray"] = {"id": "254", "tray_type": "PA"}
    rep["print"]["ams"]["ams"].append({"id": "128", "info": "10001003", "dry_time": 0, "dry_sf_reason": [],
                                       "tray": [{"id": "0", "tray_type": "PA"}]})
    await h.feed_report(rep)
    assert {t.ams for t in service.state.trays} >= {0, 255}
    text = await _fire(h, service)
    assert "inside" in text and "outside" not in text and "ht" not in text.replace("AMS", "")
    assert "AMS 256" not in text and "AMS 129" not in text


async def test_reminder_skips_a_unit_that_is_drying_now(svc):
    h, service = svc
    _slot(h, 0, "PA", 30, color="busy")
    await h.feed_report(unit(info=DRYING, dry_time=100))
    assert await _fire(h, service) is None
    assert h.store.get_meta("dry_remind_on") is None


async def test_done_text_is_queued_even_when_marking_fails(svc, monkeypatch):
    h, service = svc

    def boom(*a, **k):
        raise RuntimeError("store down")

    monkeypatch.setattr(h.store, "mark_dried", boom)
    _slot(h, 0, "PETG")
    await h.feed_report(unit(info=DRYING, dry_time=10))
    await h.feed_report(unit(info=COOLING, dry_time=0))
    await h.feed_report(unit())
    assert ends(h) == ["🌬 Сушка AMS 1 закончилась."]


def test_mcp_mark_dried_refuses_a_future_date(h):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    s = h.store.add_spool("x", "PETG", "c", "#FFFFFF", "p", 1, 1000)
    today = datetime.now(ZoneInfo(h.settings.timezone)).date()
    assert h.call_raw("mark_dried", spool_id=s, dried_on=(today + timedelta(days=1)).isoformat()).get("isError")
    assert h.store.spools()[0].last_dried_on is None
    assert h.call("mark_dried", spool_id=s, dried_on=today.isoformat())["last_dried_on"] == today.isoformat()


from bambu_mcp.service import dry_due_days  # noqa: E402


@pytest.mark.parametrize("material,dried_days,line_level,due", [
    ("PA", 8, None, (True, 8)),
    ("PA", 7, None, (False, 7)),
    ("PETG", 22, None, (True, 22)),
    ("PETG", 21, None, (False, 21)),
    ("PA", None, None, (True, None)),  # never dried: due, the days unknown
    ("PLA", 400, None, (False, 400)),  # low: never due
    ("PA-CF", 8, None, (True, 8)),  # a composite takes its base polymer's level
    ("PETG", 8, "high", (True, 8)),  # the line's own level wins over the material's
])
def test_dry_due_days(material, dried_days, line_level, due):
    today = date(2026, 12, 2)
    s = spool(1, material)
    if dried_days is not None:
        s = dataclasses.replace(s, last_dried_on=(today - timedelta(days=dried_days)).isoformat())
    line = None
    if line_level is not None:
        line = dataclasses.replace(load_builtin().get("sunlu-petg"), hygroscopic=line_level)
        s = dataclasses.replace(s, line_id=line.id)
    assert dry_due_days(s, line, Settings(), today) == due
