"""The tab's spool and slot endpoints, and the snapshot's slot extras (design 2026-11-28, 16.4, 16.5a)."""

import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from bambu_mcp.app_api import build_snapshot
from bambu_mcp.mcp_server import build_app
from bambu_mcp.printer.link import tray_setting
from bambu_mcp.printer.state import Tray
from test_app_api import ACCESS_CODE, APP, APP_TOKEN, BASE_URL, HOST, NOW, SECRETS, SERIAL, EndpointService, _env

PETG = {"brand": "SUNLU", "material": "Generic PETG", "color_name": "синий", "color_hex": "#1E4FC8",
        "price": 700, "net_g": 1000}


class SpoolService(EndpointService):
    def __init__(self, state, profile):
        super().__init__(state)
        self.state_fresh = True
        self.profile = profile
        self.trays_sent = []
        self.full_reports = 0

    def set_tray(self, **fields):
        self.trays_sent.append(fields)
        return tray_setting(**fields, profile=self.profile)

    def request_full_report(self):
        self.full_reports += 1


@pytest.fixture
def api(tmp_path):
    env = _env(tmp_path, trays=(Tray(0, 0, "PLA", "FF0000FF", 80, True), Tray(0, 1, None, None, None, False),
                                Tray(0, 2, "PETG", "1E4FC8FF", None, True), Tray(0, 3, None, None, None, True)))
    service = SpoolService(env.service.state, env.settings.profile)

    async def camera():
        return None

    app = build_app(service, env.store, SECRETS, env.settings, camera=camera)
    with TestClient(app, base_url=BASE_URL) as client:
        client.service, client.store, client.settings = service, env.store, env.settings
        yield client
    env.store.close()


def idle(api):
    api.service.state = replace(api.service.state, gcode_state="IDLE")


def create(api, **changes):
    r = api.post("/v1/spools", headers=APP, json={**PETG, **changes})
    assert r.status_code == 200, r.text
    return r.json()


def test_create_spool_from_material_key(api):
    spool = create(api)
    stored = api.store.spools()[0]
    assert (stored.filament_preset, stored.tray_info_idx, stored.nozzle_temp_min, stored.nozzle_temp_max) == (
        "Generic PETG @BBL P2S", "GFG99", 220, 270)
    assert stored.material == "PETG" and stored.remaining_g == 1000
    assert spool["id"] == stored.id and spool["key"] == "Generic PETG" and spool["label"] == "PETG"


def test_unknown_material_422(api):
    r = api.post("/v1/spools", headers=APP, json={**PETG, "material": "PETG free text"})
    assert r.status_code == 422 and r.json()["error"] == "такого материала нет"


@pytest.mark.parametrize("bad", [{"brand": ""}, {"color_hex": "blue"}, {"price": -1}, {"net_g": 0},
                                 {"net_g": 20000}, {"color_name": "x" * 41}, {"color_name": "Black\nСтоп"},
                                 {"brand": "a\tb"}])
def test_create_refuses_odd_fields(api, bad):
    assert api.post("/v1/spools", headers=APP, json={**PETG, **bad}).status_code == 422


@pytest.mark.parametrize("bad", [{"seller": "Rozetka\nx"}, {"seller": "x" * 41}, {"batch": "B1\rB2"},
                                 {"color_name": "a\u2028b"}])
def test_edit_refuses_text_off_one_line(api, bad):
    """The spool's text reaches Telegram: 1..40 characters on one line, as the MCP tools check."""
    spool = create(api)
    assert api.post(f"/v1/spools/{spool['id']}", headers=APP, json=bad).status_code == 422


def test_edit_spool_fields_and_material(api):
    spool = create(api)
    r = api.post(f"/v1/spools/{spool['id']}", headers=APP, json={"remaining_g": 640, "material": "Generic PLA Silk"})
    assert r.status_code == 200, r.text
    stored = api.store.spools()[0]
    assert stored.remaining_g == 640 and stored.material == "PLA" and stored.tray_info_idx == "GFL96"
    assert api.post(f"/v1/spools/{spool['id']}", headers=APP, json={"remaining_g": 1200}).status_code == 422
    assert api.post("/v1/spools/999", headers=APP, json={"remaining_g": 1}).status_code == 404


def _edit(api, spool_id, body):
    return api.post(f"/v1/spools/{spool_id}", headers=APP, json=body)


def test_edit_takes_the_kb_fields_and_clear(api):
    spool_id = create(api)["id"]
    r = _edit(api, spool_id, {"line_id": "sunlu-petg", "spool_kind": "plastic", "batch": " B1 ", "seller": "Rozetka",
                              "bought_on": "2026-11-30", "colour_slug": "jet-black", "low_stock_g": 150})
    assert r.status_code == 200, r.text
    stored = api.store.spools()[0]
    assert (stored.line_id, stored.spool_kind, stored.batch, stored.seller, stored.bought_on, stored.colour_slug,
            stored.low_stock_g) == ("sunlu-petg", "plastic", "B1", "Rozetka", "2026-11-30", "jet-black", 150)
    r = _edit(api, spool_id, {"clear": ["line_id", "batch", "low_stock_g"]})
    assert r.status_code == 200, r.text
    stored = api.store.spools()[0]
    assert (stored.line_id, stored.spool_kind, stored.batch, stored.low_stock_g) == (None, None, None, None)
    assert (stored.seller, stored.colour_slug) == ("Rozetka", "jet-black")
    assert r.json()["line_id"] is None


@pytest.mark.parametrize("body,reason", [
    ({"line_id": "nope"}, "линейка nope не найдена"),
    ({"bought_on": "2026-13-01"}, "дата покупки"),
    ({"bought_on": "2999-01-01"}, "дата покупки"),
    ({"low_stock_g": -5}, "порог"),
    ({"colour_slug": "Black"}, "colour_slug"),
    ({"clear": ["brand"]}, "нельзя очистить"),
    ({"clear": "batch"}, "список"),
    ({"clear": ["batch"], "batch": "x"}, "и задан, и очищается"),
    ({"spool_kind": "plastic"}, "тип катушки"),
])
def test_edit_refuses_bad_kb_fields_in_russian_and_saves_nothing(api, body, reason):
    spool_id = create(api)["id"]
    r = _edit(api, spool_id, {**body, "remaining_g": 100})
    assert r.status_code == 422 and reason in r.json()["error"]
    assert api.store.spools()[0].remaining_g == 1000


def test_edit_with_a_kb_field_checks_low_stock(api):
    spool_id = create(api)["id"]
    before = api.service.low_checks
    assert _edit(api, spool_id, {"low_stock_g": 300}).status_code == 200
    assert api.service.low_checks == before + 1


def test_spools_list_with_materials_and_defaults(api):
    old = create(api, brand="Elegoo", price=780)
    create(api, brand="SUNLU", price=700)
    create(api, material="Generic PLA", brand="Kingroon", price=500, net_g=1000)
    api.post(f"/v1/spools/{old['id']}", headers=APP, json={"active": False})
    newest = create(api, brand="555", price=600)
    api.post(f"/v1/spools/{newest['id']}", headers=APP, json={"active": False})
    body = api.get("/v1/spools", headers=APP).json()
    assert [s["brand"] for s in body["spools"]] == ["SUNLU", "Kingroon"]
    assert body["defaults"]["Generic PETG"] == {"brand": "555", "price": 600, "net_g": 1000}
    assert {"key": "Generic PETG", "label": "PETG", "type": "PETG"} in body["materials"]
    every = api.get("/v1/spools?all=1", headers=APP).json()["spools"]
    assert len(every) == 4


def test_spools_no_secrets(api):
    create(api)
    blob = json.dumps(api.get("/v1/spools", headers=APP).json(), ensure_ascii=False)
    for secret in (SERIAL, HOST, ACCESS_CODE, APP_TOKEN, str(api.settings.data_dir)):
        assert secret not in blob


def test_put_while_idle_sends_once(api):
    idle(api)
    spool = create(api)
    r = api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]})
    assert r.json() == {"slot": 2, "spool_id": spool["id"], "sent": True, "why": None, "tips": []}
    assert api.service.trays_sent == [dict(ams=0, slot=1, tray_info_idx="GFG99", tray_type="PETG",
                                           color_rgba="1E4FC8FF", nozzle_temp_min=220, nozzle_temp_max=270)]
    assert api.store.slot_spool(0, 1).id == spool["id"]


def test_put_of_a_linked_spool_answers_with_its_tips(api):
    idle(api)
    spool = create(api)
    api.store.update_spool(spool["id"], line_id="sunlu-petg", spool_kind="plastic")
    tips = api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]}).json()["tips"]
    assert 1 <= len(tips) <= 3 and tips[0].startswith("Если открыта дольше 48 часов")
    assert all("—" not in t and ";" not in t for t in tips)


def test_put_without_a_line_or_into_nothing_has_no_tips(api):
    idle(api)
    spool = create(api)
    assert api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]}).json()["tips"] == []
    assert api.post("/v1/slots/2", headers=APP, json={"spool_id": None}).json()["tips"] == []


def test_put_while_printing_maps_only(api):
    spool = create(api)
    r = api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]})
    assert r.status_code == 200
    assert r.json()["sent"] is False and "занят" in r.json()["why"]
    assert api.service.trays_sent == [] and api.store.slot_spool(0, 1).id == spool["id"]


def test_put_into_slot_in_use_refused(api):
    api.service.state = replace(api.service.state, tray_now=1)  # slot 2 feeds the print
    spool = create(api)
    r = api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]})
    assert r.status_code == 409 and r.json()["error"] == "слот печатает сейчас"
    assert api.post("/v1/slots/2", headers=APP, json={"spool_id": None}).status_code == 409


def test_retire_spool_in_use_refused(api):
    api.service.state = replace(api.service.state, tray_now=1)
    spool = create(api)
    api.store.map_slot(0, 1, spool["id"])
    r = api.post(f"/v1/spools/{spool['id']}", headers=APP, json={"active": False})
    assert r.status_code == 409 and r.json()["error"] == "катушка печатает сейчас"


def test_retire_empties_slots(api):
    spool = create(api)
    api.store.map_slot(0, 3, spool["id"])
    api.post(f"/v1/spools/{spool['id']}", headers=APP, json={"active": False})
    assert api.store.slot_spool(0, 3) is None


def test_put_moves_spool_from_other_slot(api):
    idle(api)
    spool = create(api)
    api.store.map_slot(255, 254, spool["id"])
    api.post("/v1/slots/1", headers=APP, json={"spool_id": spool["id"]})
    assert api.store.spool_slots(spool["id"]) == [(0, 0)]


def test_put_retired_spool_refused(api):
    spool = create(api)
    api.post(f"/v1/spools/{spool['id']}", headers=APP, json={"active": False})
    assert api.post("/v1/slots/1", headers=APP, json={"spool_id": spool["id"]}).status_code == 422


def test_empty_slot_answers_question(api):
    api.store.record_presence(0, 3, False, 1.0)
    api.store.record_presence(0, 3, True, 2.0)
    r = api.post("/v1/slots/4", headers=APP, json={"spool_id": None})
    assert r.json() == {"slot": 4, "spool_id": None, "sent": False, "why": None, "tips": []}
    assert api.store.slot_questions() == {}


@pytest.mark.parametrize("slot", [17, 99])
def test_bad_slot_number(api, slot):
    assert api.post(f"/v1/slots/{slot}", headers=APP, json={"spool_id": None}).status_code == 422


def test_send_refused_when_busy(api):
    spool = create(api)
    api.store.map_slot(0, 0, spool["id"])
    r = api.post("/v1/slots/1/send", headers=APP)
    assert r.status_code == 409 and "занят" in r.json()["error"]
    assert api.post("/v1/slots/4/send", headers=APP).status_code == 404


def test_send_when_idle(api):
    idle(api)
    spool = create(api)
    api.store.map_slot(0, 0, spool["id"])
    assert api.post("/v1/slots/1/send", headers=APP).json() == {"sent": True}
    assert len(api.service.trays_sent) == 1


def test_snapshot_slot_differs_and_ask(api):
    spool = create(api)
    for ams_slot in ((0, 0), (0, 1), (0, 2)):
        api.store.map_slot(*ams_slot, spool["id"])
    api.store.record_presence(0, 3, False, 1.0)
    api.store.record_presence(0, 3, True, 2.0)
    slots = {s["slot"]: s for s in build_snapshot(api.service, api.store, api.settings, NOW)["slots"]}
    assert slots[1]["differs"] is True  # PLA red reported, PETG blue mapped
    assert slots[2]["differs"] is False and slots[2]["present"] is False  # empty never differs
    assert slots[3]["differs"] is False  # matches
    assert slots[4]["ask"] is True and slots[1]["ask"] is False
    assert slots[1]["spool"]["id"] == spool["id"]


def test_snapshot_names_the_idle_states(api):
    assert build_snapshot(api.service, api.store, api.settings, NOW)["printer"]["idle_states"] == ["FAILED", "FINISH", "IDLE"]


def test_put_cannot_take_the_spool_feeding_the_print(api):
    api.service.state = replace(api.service.state, tray_now=1)  # slot 2 feeds the print
    spool = create(api)
    api.store.map_slot(0, 1, spool["id"])
    r = api.post("/v1/slots/3", headers=APP, json={"spool_id": spool["id"]})
    assert r.status_code == 409 and r.json()["error"] == f"№{spool['id']} сейчас печатает из слота 2"
    assert api.store.spool_slots(spool["id"]) == [(0, 1)]


def test_busy_text_does_not_promise_an_automatic_send(api):
    spool = create(api)
    why = api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]}).json()["why"]
    assert "отправлю" not in why and "Отправить на принтер" in why
    api.store.map_slot(0, 0, spool["id"])
    error = api.post("/v1/slots/1/send", headers=APP).json()["error"]
    assert "отправлю" not in error


def test_external_mapping_without_type_differs(tmp_path):
    env = _env(tmp_path, printer="a1", trays=(Tray(255, 254, None, None, None, False),))
    spool = env.store.add_spool("SUNLU", "PLA", "белый", "#FFFFFF", "Generic PLA @BBL A1", 500, 1000)
    env.store.map_slot(255, 254, spool)
    [slot] = build_snapshot(env.service, env.store, env.settings, NOW)["slots"]
    assert slot["slot"] == "external" and slot["differs"] is True
    env.store.close()


def test_net_weight_below_one_gram_refused(api):
    r = api.post("/v1/spools", headers=APP, json={**PETG, "net_g": 0.5})
    assert r.status_code == 422 and r.json()["error"] == "вес катушки: от 1 до 10000 г"
    assert create(api, net_g=1)["net_g"] == 1


def test_new_spool_refusal_names_the_missing_field(api):
    body = {k: v for k, v in PETG.items() if k != "price"}
    r = api.post("/v1/spools", headers=APP, json=body)
    assert r.status_code == 422 and r.json()["error"] == "не хватает полей катушки: цена"
    body = {k: v for k, v in PETG.items() if k not in ("brand", "net_g")}
    assert api.post("/v1/spools", headers=APP, json=body).json()["error"] == "не хватает полей катушки: бренд, вес катушки"


def test_spool_in_two_places_lists_both(api):
    spool = create(api)
    api.store.map_slot(0, 2, spool["id"])
    api.store.map_slot(255, 254, spool["id"])
    [entry] = api.get("/v1/spools", headers=APP).json()["spools"]
    assert entry["slots"] == [3, 0] and entry["slot"] == 0
    assert create(api)["slots"] == []


def test_put_into_a_missing_ams_unit_keeps_no_mapping(api):
    idle(api)
    spool = create(api)
    r = api.post("/v1/slots/5", headers=APP, json={"spool_id": spool["id"]})  # AMS 2, not in the report
    assert r.status_code == 409 and r.json()["error"] == "Принтер не видит этот AMS."
    assert api.store.slot_spool(1, 0) is None and api.store.spool_slots(spool["id"]) == []
    assert api.service.trays_sent == []


def test_put_of_the_spool_feeding_the_print_names_it(api):
    api.service.state = replace(api.service.state, tray_now=254)  # the external spool feeds the print
    spool = create(api)
    api.store.map_slot(255, 254, spool["id"])
    r = api.post("/v1/slots/3", headers=APP, json={"spool_id": spool["id"]})
    assert r.status_code == 409 and r.json()["error"] == f"№{spool['id']} сейчас печатает с внешней катушки"


def _with_tare(api, spool_id, tare=250.0):
    api.store.update_spool(spool_id, tare_g=tare, tare_source="measured")


def test_a_repeated_add_with_one_key_makes_one_spool(api):
    """The tab gives up after 5 s while the service still adds: the second tap is the same request."""
    first = api.post("/v1/spools", headers=APP, json={**PETG, "key": "abc-123"}).json()["id"]
    again = api.post("/v1/spools", headers=APP, json={**PETG, "key": "abc-123"})
    assert (again.status_code, again.json()["id"]) == (200, first)
    assert api.post("/v1/spools", headers=APP, json={**PETG, "key": "abc-124"}).json()["id"] != first
    assert api.post("/v1/spools", headers=APP, json=PETG).status_code == 200
    assert len(api.store.spools()) == 3
    assert api.post("/v1/spools", headers=APP, json={**PETG, "key": "x" * 65}).status_code == 422


def test_weigh_happy_path(api):
    spool_id = create(api)["id"]
    _with_tare(api, spool_id)
    api.store.update_spool(spool_id, remaining_g=640.0)
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 890})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["spool"]["remaining_g"] == 640.0
    assert body["spool"]["tare_g"] == 250.0 and body["spool"]["tare_source"] == "measured"
    assert body["warn"] is False and body["note"] == ""


def test_weigh_warns_on_drift(api):
    spool_id = create(api)["id"]
    _with_tare(api, spool_id)
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 700})
    assert r.status_code == 200
    assert r.json()["warn"] is True and "меньше" in r.json()["note"]


def test_weigh_during_a_print_says_what_it_still_takes(api):
    """The tab shows the note only with ``warn``: the grams left are not what the scale said."""
    spool_id = create(api)["id"]
    _with_tare(api, spool_id)
    print_id = api.store.open_print(("part", "1", ""), datetime.now(UTC), "job")
    api.store.rebook_print_grams(print_id, spool_id, 40.0, None)
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 1250}).json()
    assert r["spool"]["remaining_g"] == 960.0
    assert r["warn"] is True and "ещё 40 г" in r["note"]


def test_weigh_below_tare_409_russian(api):
    spool_id = create(api)["id"]
    _with_tare(api, spool_id)
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 100})
    assert r.status_code == 409
    assert r.json()["error"] == "Вес 100 г меньше тары катушки 250 г. Проверь вес и тару."


def test_weigh_without_tare_409(api):
    spool_id = create(api)["id"]
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 800})
    assert r.status_code == 409 and r.json()["error"].startswith(f"У катушки №{spool_id} нет тары")


@pytest.mark.parametrize("body", [{"gross_g": "890"}, {"gross_g": True}, {}, {"gross_g": None}, [1]])
def test_weigh_bad_body_400(api, body):
    spool_id = create(api)["id"]
    _with_tare(api, spool_id)
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json=body)
    assert r.status_code == 400


def test_weigh_unknown_spool_404(api):
    assert api.post("/v1/spools/999/weigh", headers=APP, json={"gross_g": 800}).status_code == 404


def test_spool_entry_tare_fields(api):
    spool_id = create(api)["id"]
    assert api.get("/v1/spools", headers=APP).json()["spools"][0]["tare_g"] is None
    _with_tare(api, spool_id)
    first = api.get("/v1/spools", headers=APP).json()["spools"][0]
    assert first["tare_g"] == 250.0 and first["tare_source"] == "measured" and first["line_id"] is None


def test_a_broken_local_catalogue_entry_does_not_break_the_tab(api):
    spool_id = create(api)["id"]
    api.store.update_spool(spool_id, line_id="sunlu-petg", spool_kind="plastic")
    api.store.put_local_line("sunlu-petg", {"material": "Unobtainium"})
    r = api.get("/v1/spools", headers=APP)
    assert r.status_code == 200, r.text
    assert r.json()["spools"][0]["tare_g"] == 180  # the built-in line's tare
    r = api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 1100})
    assert r.status_code == 200, r.text


def test_weigh_and_edit_check_low_stock(api):
    spool_id = create(api)["id"]
    _with_tare(api, spool_id)
    before = api.service.low_checks
    assert api.post(f"/v1/spools/{spool_id}/weigh", headers=APP, json={"gross_g": 890}).status_code == 200
    assert api.service.low_checks == before + 1
    assert api.post(f"/v1/spools/{spool_id}", headers=APP, json={"remaining_g": 100}).status_code == 200
    assert api.service.low_checks == before + 2
    api.post("/v1/spools/999", headers=APP, json={"remaining_g": 1})  # refused: nothing changed
    assert api.service.low_checks == before + 2


def test_put_still_places_and_answers_when_the_tips_fail(api, monkeypatch):
    idle(api)
    spool = create(api)

    def broken(_store):
        raise RuntimeError("corrupt local catalogue")

    monkeypatch.setattr("bambu_mcp.app_spools.catalogue_for", broken)
    r = api.post("/v1/slots/2", headers=APP, json={"spool_id": spool["id"]})
    assert r.status_code == 200 and r.json()["sent"] is True and r.json()["tips"] == []
    assert api.store.slot_spool(0, 1).id == spool["id"]


def test_spools_list_carries_badges_and_last_dried_on(api):
    spool_id = create(api)["id"]
    api.store.update_spool(spool_id, last_dried_on="2026-11-30")
    first = api.get("/v1/spools", headers=APP).json()["spools"][0]
    assert first["last_dried_on"] == "2026-11-30"
    assert "no_line" in first["badges"]


def test_spool_card_route(api):
    api.service.state = replace(api.service.state, nozzle_diameter=0.4)
    spool_id = create(api)["id"]
    _edit(api, spool_id, {"line_id": "sunlu-petg", "spool_kind": "plastic", "colour_slug": "jet-black"})
    r = api.get(f"/v1/spools/{spool_id}", headers=APP)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"spool", "print_as", "line", "weighings", "prices"}
    assert body["spool"]["id"] == spool_id and body["spool"]["colour_slug"] == "jet-black"
    assert body["line"]["id"] == "sunlu-petg" and body["weighings"] == []
    assert body["print_as"]["manual"] is False and body["print_as"]["nozzle"] == "0.4"
    assert "no_calibration" in body["spool"]["badges"]
    assert api.get("/v1/spools/999", headers=APP).json() == {"error": "нет такой катушки"}
    assert api.get("/v1/spools/999", headers=APP).status_code == 404


def test_spool_card_route_of_a_removed_line(api):  # Review Focus 1, through HTTP
    api.store.put_local_line("my-petg", {"brand": "Mine", "name": "PETG", "material": "PETG"})
    spool_id = create(api)["id"]
    assert _edit(api, spool_id, {"line_id": "my-petg"}).status_code == 200
    api.store.delete_local_line("my-petg")
    r = api.get(f"/v1/spools/{spool_id}", headers=APP)
    assert r.status_code == 200, r.text
    assert r.json()["print_as"]["notes"][0] == "линейка my-petg не найдена"
    assert api.get("/v1/spools", headers=APP).status_code == 200


def test_snapshot_slot_carries_badges(api):
    spool = create(api)
    api.store.map_slot(0, 2, spool["id"])
    slots = {s["slot"]: s for s in build_snapshot(api.service, api.store, api.settings, NOW)["slots"]}
    assert "no_line" in slots[3]["spool"]["badges"]
    assert slots[2]["spool"] is None


def test_snapshot_list_and_card_survive_a_broken_knowledge_base(api, monkeypatch):
    import bambu_mcp.spool_card as sc

    spool = create(api)
    api.store.map_slot(0, 2, spool["id"])

    def broken(_):
        raise TypeError("odd local data")

    monkeypatch.setattr(sc, "catalogue_for", broken)
    r = api.get("/v1/snapshot", headers=APP)
    assert r.status_code == 200, r.text
    assert {s["slot"]: s for s in r.json()["slots"]}[3]["spool"]["badges"] == []
    r = api.get("/v1/spools", headers=APP)
    assert r.status_code == 200 and r.json()["spools"][0]["badges"] == []
    r = api.get(f"/v1/spools/{spool['id']}", headers=APP)
    assert r.status_code == 200 and r.json()["print_as"]["notes"] == [sc.KB_BROKEN]


def test_snapshot_of_an_empty_ams_reads_no_knowledge_base(api, monkeypatch):
    import bambu_mcp.spool_card as sc

    reads = []
    monkeypatch.setattr(sc, "catalogue_for", reads.append)
    assert all(s["spool"] is None for s in build_snapshot(api.service, api.store, api.settings, NOW)["slots"])
    assert reads == []


def test_plain_edit_needs_no_catalogue(api, monkeypatch):
    # final review: a broken local knowledge base must not 500 an edit of price or grams
    spool_id = create(api)["id"]

    def broken(_store):
        raise RuntimeError("corrupt local catalogue")

    monkeypatch.setattr("bambu_mcp.app_spools.catalogue_for", broken)
    r = _edit(api, spool_id, {"price": 650, "remaining_g": 500, "batch": "B2", "clear": ["seller"]})
    assert r.status_code == 200, r.text
    saved = next(x for x in api.store.spools(active_only=False) if x.id == spool_id)
    assert saved.price_uah == 650 and saved.remaining_g == 500 and saved.batch == "B2"
    # a line needs the catalogue: refused in Russian, not a 500
    r = _edit(api, spool_id, {"line_id": "sunlu-petg"})
    assert r.status_code == 422 and "база филаментов" in r.json()["error"]
