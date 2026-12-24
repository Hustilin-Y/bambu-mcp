"""The Print tab's spool and slot actions in the router (design 2026-11-28, 16.6)."""

from bambu import client as bambu_client
from .test_hooks import MEMBER, OWNER, mc, states, tick_and_wait  # noqa: F401 - the fake multiclaude fixture


def inventory(n=2, retired=0):
    spools = [{"id": i + 1, "brand": "SUNLU", "material": "PETG", "key": "Generic PETG", "label": "PETG",
               "color_name": "синий", "color_hex": "#1E4FC8", "net_g": 1000, "remaining_g": 640.0, "price": 700,
               "currency": "UAH", "active": i >= retired, "slot": None} for i in range(n)]
    return {"spools": spools, "materials": [{"key": "Generic PETG", "label": "PETG", "type": "PETG"}],
            "defaults": {"Generic PETG": {"brand": "SUNLU", "price": 700, "net_g": 1000}}}


def serve(mc, body=None):
    """The list the service answers for any /v1/spools read, and each spool's card. Returns the paths asked."""
    data = body if body is not None else inventory()
    mc.client.json_answers["/v1/spools"] = data
    mc.client.json_answers["/v1/spools?all=1"] = data
    for entry in data.get("spools", []):
        mc.client.json_answers[f"/v1/spools/{entry['id']}"] = card(entry)
    return mc.client.reads


def card(entry):
    """GET /v1/spools/{id}: the spool's card (print tab v2, design 2 and 3)."""
    return {"spool": entry, "print_as": {"preset": "Generic PETG @BBL P2S", "base": None, "nozzle": None, "manual": True,
                                         "rows": [], "notes": []}, "line": None, "weighings": []}


def test_spools_action_answers_with_data_and_pushes_nothing(mc):
    asked = serve(mc)
    mc.chat.open = {"alice"}
    answer = mc.bambu.chat_tab_action(OWNER, "spools", {})
    assert answer == {"text": "Катушек: 2.", "data": inventory()} and asked == ["/v1/spools"]
    mc.bambu.chat_tab_action(OWNER, "spools", {"all": "1"})
    assert asked[-1] == "/v1/spools?all=1"
    assert states(mc) == []


def test_spool_create_converts_strings(mc):
    serve(mc)
    mc.client.answers["/v1/spools"] = (200, {"id": 13})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {
        "brand": "SUNLU", "material": "Generic PETG", "color_name": "синий", "color_hex": "#1E4FC8",
        "price": "700", "net_g": "1000", "remaining_g": "", "id": ""})
    assert mc.client.posts[-1] == ("/v1/spools", {"brand": "SUNLU", "material": "Generic PETG", "color_name": "синий",
                                                  "color_hex": "#1E4FC8", "price": 700.0, "net_g": 1000.0})
    assert answer["text"] == "Катушка №13 добавлена. Напиши №13 на катушке."
    assert answer["data"] == {"spool": None, "spools": inventory()}  # №13 has no card in this fake
    assert mc.client.reads == ["/v1/spools?all=1", "/v1/spools/13"]


def test_spool_create_passes_the_sheets_key_on(mc):
    serve(mc)
    mc.client.answers["/v1/spools"] = (200, {"id": 13})
    mc.bambu.chat_tab_action(OWNER, "spool", {"brand": "SUNLU", "key": "a1b2-c3"})
    assert mc.client.posts[-1] == ("/v1/spools", {"brand": "SUNLU", "key": "a1b2-c3"})
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "brand": "X", "key": "a1b2-c3"})
    assert mc.client.posts[-1] == ("/v1/spools/4", {"brand": "X"})  # an edit is safe to repeat


def test_spool_edit_sends_only_given_fields(mc):
    serve(mc)
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "remaining_g": "640,5", "active": "0"})
    assert mc.client.posts[-1] == ("/v1/spools/4", {"remaining_g": 640.5, "active": False})
    assert answer["text"] == "Катушка №4 сохранена."
    assert answer["data"]["spool"] is None and answer["data"]["spools"] == inventory()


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
    # the chat host passes only text, error and data of an answer to the page: the tips ride in data
    assert got == {"text": "Слот 2: №12, отправил на принтер.", "data": {"tips": ["Совет один.", "Совет два."]}}


def test_state_carries_neither_catalog_nor_inventory(mc):
    serve(mc)
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)
    mc.bambu.chat_tab_action(OWNER, "view", {"name": "models"})
    mc.bambu.chat_tab_action(OWNER, "spools", {"all": "1"})
    mc.client.answers["/v1/spools/1"] = (200, {"id": 1})
    mc.bambu.chat_tab_action(OWNER, "spool", {"id": "1", "remaining_g": "5"})
    tick_and_wait(mc, now=10**10)
    assert states(mc) and all("spools" not in x and "models" not in x for x in states(mc))


def test_non_owner_refused_spool_actions(mc):
    serve(mc)
    for action in ("spools", "spool", "weigh", "slot", "slotsend"):
        assert mc.bambu.chat_tab_action(MEMBER, action, {}) == {"error": "Только для владельца."}
    assert mc.client.posts == []


def test_spool_answer_carries_the_card_and_the_list(mc):
    serve(mc)
    mc.client.answers["/v1/spools/2"] = (200, {"id": 2})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "2", "remaining_g": "5"})
    # design 2: data.spool is the card of GET /v1/spools/{id}, data.spools the list
    assert answer["data"] == {"spool": card(inventory()["spools"][1]), "spools": inventory()}
    assert mc.client.reads == ["/v1/spools?all=1", "/v1/spools/2"]


def test_spool_answer_without_the_card_when_its_read_fails(mc):
    serve(mc)
    mc.client.answers["/v1/spools/2"] = (200, {"id": 2})
    for broken in ({}, {"spool": "x"}, ["not", "a", "card"]):
        mc.client.json_answers["/v1/spools/2"] = broken
        answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "2", "remaining_g": "5"})
        assert answer["data"] == {"spool": None, "spools": inventory()}
    real_get = mc.client.get_json

    def card_down(path):
        if path == "/v1/spools/2":
            raise bambu_client.ServiceDown("/v1/spools/2 answered 404")
        return real_get(path)

    mc.client.get_json = card_down
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "2", "remaining_g": "5"})
    assert answer["text"] == "Катушка №2 сохранена." and answer["data"] == {"spool": None, "spools": inventory()}


def test_spool_edit_forwards_the_knowledge_base_fields(mc):
    serve(mc)
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {
        "id": "4", "line_id": "sunlu-petg", "spool_kind": " plastic ", "batch": "B12", "colour_slug": "jet-black",
        "seller": "Rozetka", "bought_on": "2026-11-01", "low_stock_g": "150,5", "clear": ""})
    assert mc.client.posts[-1] == ("/v1/spools/4", {
        "line_id": "sunlu-petg", "spool_kind": "plastic", "batch": "B12", "colour_slug": "jet-black", "seller": "Rozetka",
        "bought_on": "2026-11-01", "low_stock_g": 150.5})
    assert answer["text"] == "Катушка №4 сохранена."
    # empty strings are "not given", as for the old fields: clearing goes only through clear
    mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "line_id": "", "batch": "", "low_stock_g": "", "remaining_g": "5"})
    assert mc.client.posts[-1] == ("/v1/spools/4", {"remaining_g": 5.0})


def test_spool_clear_travels_as_a_comma_list_and_goes_on_as_a_json_list(mc):
    # The chat host takes only str/bool values (at most 20) from the page: clear is "line_id,spool_kind" there,
    # the router splits it, checks every name and posts a list.
    serve(mc)
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "clear": " line_id, seller ,,line_id"})
    assert mc.client.posts[-1] == ("/v1/spools/4", {"clear": ["line_id", "seller"]})
    mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "clear": "low_stock_g", "batch": "B1"})
    assert mc.client.posts[-1] == ("/v1/spools/4", {"batch": "B1", "clear": ["low_stock_g"]})


def test_spool_clear_refuses_unknown_names_and_sends_nothing(mc):
    serve(mc)
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    for bad in ("line_id,price", "brand", "LINE_ID", True):
        answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "clear": bad})
        assert "error" in answer, bad
        assert not any(ch in answer["error"] for ch in ";\u2014"), answer["error"]
    assert mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "clear": "line_id,price"}) == {
        "error": "Нельзя очистить поле price."}
    assert "error" in mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "low_stock_g": "мало"})
    assert mc.client.posts == []


def test_router_clearable_names_match_the_service():
    from bambu import CLEARABLE

    from bambu_mcp.spool_edit import CLEARABLE as SERVICE_CLEARABLE
    assert tuple(CLEARABLE) == tuple(SERVICE_CLEARABLE)


def test_spool_action_values_fit_the_host_limit():
    # multiclaude's assist_request takes at most 20 values from the page: every key the spool action reads
    from bambu import SPOOL_KB_NUMBERS, SPOOL_KB_TEXT, SPOOL_NUMBERS, SPOOL_TEXT
    keys = {"id", "active", "clear", "key", *SPOOL_TEXT, *SPOOL_NUMBERS, *SPOOL_KB_TEXT, *SPOOL_KB_NUMBERS}
    assert len(keys) <= 20, sorted(keys)


def test_slot_actions_read_no_inventory(mc):
    serve(mc)
    mc.client.answers["/v1/slots/2"] = (200, {"slot": 2, "spool_id": 12, "sent": True, "why": None})
    mc.client.answers["/v1/slots/3/send"] = (200, {"sent": True})
    mc.bambu.chat_tab_action(OWNER, "slot", {"slot": "2", "spool_id": "12"})
    mc.bambu.chat_tab_action(OWNER, "slotsend", {"slot": "3"})
    assert mc.client.reads == []


def test_write_succeeds_without_the_list_when_the_list_read_fails(mc):
    mc.client.answers["/v1/spools/4/weigh"] = (200, {"spool": {"id": 4}, "warn": False, "note": ""})
    mc.client.down = True
    answer = mc.bambu.chat_tab_action(OWNER, "weigh", {"id": "4", "gross_g": "800"})
    assert answer == {"text": "Катушка №4 взвешена.", "data": {"weigh": {"spool": {"id": 4}, "warn": False, "note": ""}}}
    mc.client.answers["/v1/spools/4"] = (200, {"id": 4})
    answer = mc.bambu.chat_tab_action(OWNER, "spool", {"id": "4", "remaining_g": "5"})
    assert answer["text"] == "Катушка №4 сохранена." and "data" not in answer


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
    serve(mc, inventory(4))
    entry = {"id": 4, "remaining_g": 640.0, "tare_g": 250.0}
    mc.client.answers["/v1/spools/4/weigh"] = (200, {"spool": entry, "warn": True, "note": "Вес меньше."})
    answer = mc.bambu.chat_tab_action(OWNER, "weigh", {"id": "4", "gross_g": "890,5"})
    assert mc.client.posts[-1] == ("/v1/spools/4/weigh", {"gross_g": 890.5})
    assert set(answer) == {"text", "data"}  # the chat host drops any other key on its way to the page
    assert answer["data"]["weigh"] == {"spool": entry, "warn": True, "note": "Вес меньше."}
    assert set(answer["data"]) == {"spool", "spools", "weigh"} and answer["data"]["spool"] == card(inventory(4)["spools"][3])
    assert [x["id"] for x in answer["data"]["spools"]["spools"]] == [1, 2, 3, 4]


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
