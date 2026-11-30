"""The tab's drying endpoints and the snapshot's ams list (design 2026-11-28, 17.5)."""

from dataclasses import replace

import pytest

from bambu_mcp.app_api import build_snapshot
from bambu_mcp.drying import DryRefused
from bambu_mcp.printer.state import AmsDryer, Tray
from test_app_api import APP, NOW, _env
from test_app_spools import SpoolService, api  # noqa: F401 - the endpoint fixture


class DryService(SpoolService):
    def __init__(self, state, profile):
        super().__init__(state, profile)
        self.dry_calls, self.refuse = [], None
        self.watch = {}

    def start_drying(self, ams, temp=None, hours=None):
        self.dry_calls.append(("start", ams, temp, hours))
        if self.refuse:
            raise self.refuse
        return {}

    def stop_drying(self, ams):
        self.dry_calls.append(("stop", ams))
        if self.refuse:
            raise self.refuse

    def drying_watch(self):
        return self.watch

    def unit_spools(self, ams):
        return []


@pytest.fixture
def dry(api):
    service = DryService(api.service.state, api.settings.profile)
    service.state = replace(service.state, gcode_state="IDLE",
                            dryers=(AmsDryer(0, "drying", 460, 65, 12, "PETG", ()),))
    api.service.__class__ = DryService
    api.service.__dict__.update(service.__dict__)
    return api


def test_dry_endpoint_202(dry):
    r = dry.post("/v1/ams/1/dry", headers=APP, json={"temp": 50, "hours": 3})
    assert r.status_code == 202
    assert dry.service.dry_calls == [("start", 0, 50, 3)]  # the tab counts AMS from 1


def test_dry_endpoint_refusals(dry):
    dry.service.refuse = DryRefused("busy", "x")
    r = dry.post("/v1/ams/1/dry", headers=APP, json={})
    assert r.status_code == 409 and r.json()["error"] == "Во время печати сушка недоступна."
    dry.service.refuse = DryRefused("reason", "x", "Не хватает мощности")
    assert dry.post("/v1/ams/1/dry", headers=APP, json={}).json()["error"] == "Не хватает мощности"
    assert dry.post("/v1/ams/1/dry", headers=APP, json={"temp": "hot"}).status_code == 422
    assert dry.post("/v1/ams/0/dry", headers=APP, json={}).status_code == 422


def test_dry_stop_endpoint(dry):
    assert dry.post("/v1/ams/1/dry-stop", headers=APP).status_code == 200
    assert dry.service.dry_calls == [("stop", 0)]


def test_snapshot_ams_shape(dry):
    dry.service.watch = {0: {"state": "started", "why": None}}
    [entry] = build_snapshot(dry.service, dry.store, dry.settings, NOW)["ams"]
    assert entry == {"unit": 1, "status": "drying", "minutes_left": 460, "temp": 65, "hours": 12, "filament": "PETG",
                     "reasons": [], "why": None, "starting": False, "ignored": None,
                     "preset": {"type": "PLA", "temp": 45, "hours": 12}}
    assert build_snapshot(dry.service, dry.store, dry.settings, NOW)["printer"]["ams_drying"] == {
        "temp_min": 45, "temp_max": 65, "hours_max": 24}


def test_snapshot_reasons_in_russian(dry):
    dry.service.state = replace(dry.service.state, dryers=(AmsDryer(0, "off", 0, None, None, None, (3,)),))
    [entry] = build_snapshot(dry.service, dry.store, dry.settings, NOW)["ams"]
    assert entry["why"] == "Филамент в выходе AMS: выгрузи его"


def test_snapshot_a1_has_no_ams(tmp_path):
    env = _env(tmp_path, printer="a1", trays=(Tray(255, 254, "PLA", "FFFFFFFF", None, True),))
    snap = build_snapshot(env.service, env.store, env.settings, NOW)
    assert snap["ams"] == [] and snap["printer"]["ams_drying"] is None
    env.store.close()


def test_snapshot_lists_only_the_profile_units(dry):
    dry.service.state = replace(dry.service.state, dryers=(AmsDryer(0, "off", 0, None, None, None, ()),
                                                           AmsDryer(128, "off", 0, None, None, None, ())))
    assert [e["unit"] for e in build_snapshot(dry.service, dry.store, dry.settings, NOW)["ams"]] == [1]


def test_dry_stop_while_stopping_409(dry):
    dry.service.refuse = DryRefused("stopping", "x")
    r = dry.post("/v1/ams/1/dry-stop", headers=APP)
    assert r.status_code == 409 and r.json()["error"] == "AMS уже останавливается."
