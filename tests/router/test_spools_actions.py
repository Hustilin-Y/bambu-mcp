"""The Print tab's spool and slot actions in the router (design 2026-11-28, 16.6)."""

import json

from bambu import client as bambu_client
from .test_hooks import MEMBER, OWNER, mc, states  # noqa: F401 - the fake multiclaude fixture


def inventory(n=2, retired=0):
    spools = [{"id": i + 1, "brand": "SUNLU", "material": "PETG", "key": "Generic PETG", "label": "PETG",
               "color_name": "синий", "color_hex": "#1E4FC8", "net_g": 1000, "remaining_g": 640.0, "price": 700,
               "currency": "UAH", "active": i >= retired, "slot": None} for i in range(n)]
    return {"spools": spools, "materials": [{"key": "Generic PETG", "label": "PETG", "type": "PETG"}],
            "defaults": {"Generic PETG": {"brand": "SUNLU", "price": 700, "net_g": 1000}}}


def serve(mc, body=None):
    asked = []

    def spools(all=False):
        asked.append(all)
        if mc.client.down:
            raise bambu_client.ServiceDown("x")
        return body if body is not None else inventory()
    mc.client.spools = spools
    return asked


def test_spools_action_puts_inventory(mc):
    asked = serve(mc)
    mc.chat.open = {"alice"}
    assert mc.bambu.chat_tab_action(OWNER, "spools", {})["text"]
    state = states(mc)[-1]
    assert [s["id"] for s in state["spools"]["spools"]] == [1, 2]
    assert state["spools"]["all"] is False and asked == [False]
    mc.bambu.chat_tab_action(OWNER, "spools", {"all": "1"})
    assert asked[-1] is True and states(mc)[-1]["spools"]["all"] is True


def test_spool_create_converts_strings(mc):
    serve(mc)
    mc.client.answers["/v1/spools"] = (200, {"id": 13})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {
        "brand": "SUNLU", "material": "Generic PETG", "color_name": "синий", "color_hex": "#1E4FC8",
        "price": "700", "net_g": "1000", "remaining_g": "", "id": ""})
    assert mc.client.posts[-1] == ("/v1/spools", {"brand": "SUNLU", "material": "Generic PETG", "color_name": "синий",
                                                  "color_hex": "#1E4FC8", "price": 700.0, "net_g": 1000.0})
    assert answer == {"text": "Катушка №13 добавлена. Напиши №13 на катушке."}


def test_spool_edit_sends_only_given_fields(mc):
    serve(mc)
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "remaining_g": "640,5", "active": "0"})
    assert mc.client.posts[-1] == ("/v1/spools/4", {"remaining_g": 640.5, "active": False})
    assert answer == {"text": "Катушка №4 сохранена."}


def test_spool_refusals(mc):
    serve(mc)
    assert "error" in mc.bambu.chat_tab_action(OWNER, "spool", {"id": "x"})
    assert "error" in mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "price": "дорого"})
    mc.client.answers["/v1/spools"] = (422, {"error": "такого материала нет"})
    assert mc.bambu.chat_tab_action(OWNER, "spool", {"material": "x", "brand": "b"}) == {"error": "такого материала нет"}


def test_slot_action_empty_sends_null(mc):
    serve(mc)
    mc.client.answers["/v1/slots/2"] = (200, {"slot": 2, "spool_id": None, "sent": False, "why": None})
    assert mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "2", "spool_id": ""}) == {"text": "Слот 2 пуст."}
    assert mc.client.posts[-1] == ("/v1/slots/2", {"spool_id": None})


def test_slot_answer_texts(mc):
    serve(mc)
    mc.client.answers["/v1/slots/2"] = (200, {"slot": 2, "spool_id": 12, "sent": True, "why": None})
    assert mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "2", "spool_id": "12"}) == {
        "text": "Слот 2: №12, отправил на принтер."}
    mc.client.answers["/v1/slots/0"] = (200, {"slot": 0, "spool_id": 12, "sent": False, "why": "Принтер занят."})
    assert mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "0", "spool_id": "12"}) == {
        "text": "Внешняя катушка: №12 сохранена. Принтер занят."}
    mc.client.answers["/v1/slots/3/send"] = (200, {"sent": True})
    assert mc.bambu.chat_tab_action(OWNER, "slotsend", {"slot": "3"}) == {"text": "Отправил на принтер."}
    mc.client.answers["/v1/slots/3/send"] = (409, {"error": "Принтер занят."})
    assert mc.bambu.chat_tab_action(OWNER, "slotsend", {"slot": "3"}) == {"error": "Принтер занят."}
    assert "error" in mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "-1", "spool_id": ""})


def test_slot_answer_passes_the_tips_on(mc):
    serve(mc)
    mc.client.answers["/v1/slots/2"] = (200, {"slot": 2, "spool_id": 12, "sent": True, "why": None,
                                              "tips": ["Совет один.", "Совет два."]})
    got = mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "2", "spool_id": "12"})
    assert got == {"text": "Слот 2: №12, отправил на принтер.", "tips": ["Совет один.", "Совет два."]}


def test_state_carries_inventory_or_catalog(mc):
    serve(mc, inventory(300, retired=40))
    mc.chat.open = {"alice"}
    mc.bambu.chat_tab_action(OWNER, "models", {})
    assert "models" in states(mc)[-1]
    mc.bambu.chat_tab_action(OWNER, "spools", {"all": "1"})
    state = states(mc)[-1]
    assert "models" not in state and "spools" in state
    assert len(json.dumps(state, ensure_ascii=False).encode()) <= bambu_client.STATE_MAX
    kept = state["spools"]["spools"]
    active_kept = sum(1 for s in kept if s["active"])
    if any(not s["active"] for s in kept):  # retired ones give way first: no active one is gone then
        assert active_kept == 260
    assert state["spools"]["materials"] and state["spools"]["defaults"]
    mc.bambu.chat_tab_action(OWNER, "models", {})
    assert "spools" not in states(mc)[-1]


def test_non_owner_refused_spool_actions(mc):
    serve(mc)
    for action in ("spools", "spool", "weigh", "slot", "slotsend"):
        assert mc.bambu.chat_tab_action(MEMBER, action, {}) == {"error": "Только для владельца."}
    assert mc.client.posts == []


def test_trimmed_inventory_keeps_the_newest_and_slotted(mc):
    data = inventory(300)
    data["spools"][0]["slot"] = 1  # №1 sits in slot 1
    serve(mc, data)
    mc.chat.open = {"alice"}
    mc.bambu.chat_tab_action(OWNER, "spools", {})
    inv = states(mc)[-1]["spools"]
    ids = [s["id"] for s in inv["spools"]]
    assert 300 in ids and 1 in ids and 2 not in ids
    assert inv["total"] == 300 and len(ids) < 300
    assert len(json.dumps(states(mc)[-1], ensure_ascii=False).encode()) <= bambu_client.STATE_MAX


def test_router_dry_actions_convert_strings(mc):
    mc.client.answers["/v1/ams/1/dry"] = (202, {"pending": True})
    assert mc.bambu.chat_tab_action(OWNER, "dry", {"unit": "1", "temp": "50", "hours": "3"}) == {
        "text": "Сушка AMS 1 запускается…"}
    assert mc.client.posts[-1] == ("/v1/ams/1/dry", {"temp": 50, "hours": 3})
    mc.bambu.chat_tab_action(OWNER, "dry", {"unit": "1", "temp": "", "hours": ""})
    assert mc.client.posts[-1] == ("/v1/ams/1/dry", {})
    mc.client.answers["/v1/ams/2/dry-stop"] = (200, {"stopped": True})
    assert mc.bambu.chat_tab_action(OWNER, "drystop", {"unit": "2"}) == {"text": "Сушка AMS 2 остановлена."}
    mc.client.answers["/v1/ams/1/dry"] = (409, {"error": "Во время печати сушка недоступна."})
    assert mc.bambu.chat_tab_action(OWNER, "dry", {"unit": "1"}) == {"error": "Во время печати сушка недоступна."}
    assert "error" in mc.bambu.chat_tab_action(OWNER, "dry", {"unit": "x"})
    assert "error" in mc.bambu.chat_tab_action(OWNER, "dry", {"unit": "1", "temp": "жарко"})


def test_poll_fast_while_drying_starts():
    snap = {"status": {"gcode_state": "IDLE"}, "printer": {"stoppable_states": ["RUNNING"]},
            "ams": [{"unit": 1, "starting": True}]}
    assert bambu_client.poll_every(snap) == bambu_client.POLL_ACTIVE
    snap["ams"][0]["starting"] = False
    assert bambu_client.poll_every(snap) == bambu_client.POLL_IDLE


def test_weigh_posts_gross_and_returns_the_result(mc):
    serve(mc)
    entry = {"id": 4, "remaining_g": 640.0, "tare_g": 250.0}
    mc.client.answers["/v1/spools/4/weigh"] = (200, {"spool": entry, "warn": True, "note": "Вес меньше."})
    answer = mc.bambu.chat_tab_action(OWNER, "weigh", {"id": "4", "gross_g": "890,5"})
    assert mc.client.posts[-1] == ("/v1/spools/4/weigh", {"gross_g": 890.5})
    assert answer["weigh"] == {"spool": entry, "warn": True, "note": "Вес меньше."}


def test_weigh_refusals(mc):
    serve(mc)
    assert "error" in mc.bambu.chat_tab_action(OWNER, "weigh", {"id": "x", "gross_g": "800"})
    assert "error" in mc.bambu.chat_tab_action(OWNER, "weigh", {"id": "4", "gross_g": "много"})
    assert mc.client.posts == []
    mc.client.answers["/v1/spools/4/weigh"] = (409, {"error": "Вес 150 г меньше тары катушки 189 г. Проверь вес и тару."})
    assert mc.bambu.chat_tab_action(OWNER, "weigh", {"id": "4", "gross_g": "100"}) == {
        "error": "Вес 150 г меньше тары катушки 189 г. Проверь вес и тару."}


def test_slot_answer_ignores_tips_that_are_not_a_list(mc):
    serve(mc)
    for bad in ("Совет", 5, {"a": 1}):
        mc.client.answers["/v1/slots/2"] = (200, {"slot": 2, "spool_id": 12, "sent": True, "why": None, "tips": bad})
        assert mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "2", "spool_id": "12"}) == {
            "text": "Слот 2: №12, отправил на принтер."}
