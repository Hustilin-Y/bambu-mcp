"""One printer-write path for MCP load_spool and the tab (design 2026-11-28, 16.4)."""

from dataclasses import replace

import pytest

from bambu_mcp.config import Settings
from bambu_mcp.spools import RU, SpoolRefused, load_tray
from bambu_mcp.store.db import Store
from test_mcp_server import FakeService, h  # noqa: F401 - the harness fixture


@pytest.fixture
def env(tmp_path):
    settings = Settings(data_dir=tmp_path, printer="p2s")
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    service = FakeService()
    service.profile = settings.profile
    yield service, store, settings.profile
    store.close()


def _spool(store, **changes):
    spool_id = store.add_spool("SUNLU", "PETG", "синий", "#1E4FC8", "Generic PETG @BBL P2S", 700, 1000,
                               tray_info_idx="GFG99", nozzle_temp_min=220, nozzle_temp_max=270)
    if changes:
        store.update_spool(spool_id, **changes)
    return next(s for s in store.spools(active_only=False) if s.id == spool_id)


def _idle(service):
    service.state = replace(service.state, gcode_state="IDLE")


def test_load_tray_sends_once_and_places(env):
    service, store, profile = env
    _idle(service)
    spool = _spool(store)
    store.map_slot(255, 254, spool.id)
    sent = load_tray(service, store, profile, spool, 0, 1, place=True)
    assert service.trays_sent == [dict(ams=0, slot=1, tray_info_idx="GFG99", tray_type="PETG",
                                       color_rgba="1E4FC8FF", nozzle_temp_min=220, nozzle_temp_max=270)]
    assert "sequence_id" not in sent and sent["tray_type"] == "PETG"
    assert store.spool_slots(spool.id) == [(0, 1)]
    assert service.full_reports == 1


def test_load_tray_refuses_while_running_and_sends_nothing(env):
    service, store, profile = env
    spool = _spool(store)
    with pytest.raises(SpoolRefused) as refused:
        load_tray(service, store, profile, spool, 0, 1, place=True)
    assert refused.value.code == "busy" and "RUNNING" in refused.value.reason
    assert service.trays_sent == [] and store.slot_spool(0, 1) is None


def test_load_tray_link_error_is_not_retried(env):
    service, store, profile = env
    _idle(service)
    calls = []
    original = service.set_tray

    def failing(**fields):
        calls.append(fields)
        raise ValueError("tray_type must be one of …")

    service.set_tray = failing
    with pytest.raises(SpoolRefused) as refused:
        load_tray(service, store, profile, _spool(store), 0, 1, place=True)
    assert refused.value.code == "refused" and len(calls) == 1
    service.set_tray = original


def test_load_tray_refuses_retired_spool(env):
    service, store, profile = env
    _idle(service)
    with pytest.raises(SpoolRefused) as refused:
        load_tray(service, store, profile, _spool(store, active=False), 0, 1, place=False)
    assert refused.value.code == "spool"


def test_every_code_has_a_russian_line():
    for code in ("busy", "offline", "stale", "no_unit", "no_external", "bad_slot", "spool", "refused"):
        assert RU[code]


def test_mcp_load_spool_answers_question(h):
    h.service.state = replace(h.service.state, gcode_state="IDLE")
    spool = h.call("add_spool", brand="SUNLU", material="PETG", color_name="синий", color_hex="#1E4FC8",
                   price_uah=700, net_g=1000, filament_preset="Generic PETG @BBL P2S", tray_info_idx="GFG99",
                   nozzle_temp_min=220, nozzle_temp_max=270)
    h.store.record_presence(0, 1, False, 1.0)
    h.store.record_presence(0, 1, True, 2.0)
    h.call("load_spool", spool_id=spool["id"], ams=0, slot=1)
    assert h.store.slot_questions() == {}


def test_mcp_map_slot_answers_question(h):
    h.store.record_presence(0, 2, False, 1.0)
    h.store.record_presence(0, 2, True, 2.0)
    h.call("map_slot", ams=0, slot=2, spool_id=None)
    assert h.store.slot_questions() == {}
