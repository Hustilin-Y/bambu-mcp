"""The Print tab's read-only `view` action in the router: a fixed table of GET paths, values checked first."""

import pytest

from .test_hooks import MEMBER, OWNER, mc, states  # noqa: F401 - the fake multiclaude fixture


def view(mc, **values):
    return mc.bambu.chat_tab_action(OWNER, "view", values)


@pytest.mark.parametrize("values, path", [
    ({"name": "spools"}, "/v1/spools"),
    ({"name": "spools", "all": "1"}, "/v1/spools?all=1"),
    ({"name": "spools", "all": "true"}, "/v1/spools?all=1"),
    ({"name": "spools", "all": "0"}, "/v1/spools"),
    ({"name": "spools", "all": "false"}, "/v1/spools"),
    ({"name": "spools", "all": True}, "/v1/spools?all=1"),
    ({"name": "spool", "id": "4"}, "/v1/spools/4"),
    ({"name": "spool", "id": "1000000000"}, "/v1/spools/1000000000"),
    ({"name": "lines"}, "/v1/catalogue/lines"),
    ({"name": "line", "id": "sunlu-pla-plus"}, "/v1/catalogue/lines/sunlu-pla-plus"),
    ({"name": "line", "id": "x1"}, "/v1/catalogue/lines/x1"),
    ({"name": "calibrations", "id": "sunlu-petg"}, "/v1/catalogue/lines/sunlu-petg/calibrations"),
    ({"name": "models"}, "/v1/models"),
])
def test_view_maps_to_its_path(mc, values, path):
    mc.client.json_answers[path] = {"marker": path}
    assert view(mc, **values) == {"text": "ok", "data": {"marker": path}}
    assert mc.client.reads == [path]


@pytest.mark.parametrize("values", [
    {},
    {"name": ""},
    {"name": "jobs"},
    {"name": "pause"},
    {"name": "spool"},                                   # id is required
    {"name": "spool", "id": ""},
    {"name": "spool", "id": "0"},
    {"name": "spool", "id": "1000000001"},
    {"name": "spool", "id": "-1"},
    {"name": "spool", "id": "1;2"},
    {"name": "spool", "id": "../../v1/pause"},
    {"name": "spool", "id": "4\n"},
    {"name": "spool", "id": "٤"},                   # a non-ASCII digit
    {"name": "spool", "id": True},
    {"name": "spool", "id": "4", "all": "1"},            # a value the view does not declare
    {"name": "spools", "id": "4"},
    {"name": "spools", "all": "yes"},
    {"name": "spools", "all": ""},
    {"name": "lines", "id": "x"},
    {"name": "line"},
    {"name": "line", "id": "../v1/pause"},
    {"name": "calibrations"},
    {"name": "calibrations", "id": "../pause"},
    {"name": "calibrations", "id": "Sunlu"},
    {"name": "calibrations", "id": "x", "all": "1"},
    {"name": "line", "id": "Sunlu"},
    {"name": "line", "id": "a--b"},
    {"name": "line", "id": "-a"},
    {"name": "line", "id": "a-"},
    {"name": "line", "id": "a/b"},
    {"name": "line", "id": "a\n"},
    {"name": "line", "id": "x", "extra": "1"},
    {"name": ["spools"]},
    {"name": "models", "all": "1"},                      # the catalog takes no values
    {"name": "models", "id": "1"},
])
def test_view_refused_without_a_call(mc, values):
    answer = mc.bambu.chat_tab_action(OWNER, "view", values)
    assert set(answer) == {"error"} and answer["error"]
    assert "—" not in answer["error"] and ";" not in answer["error"]
    assert mc.client.reads == [] and mc.client.posts == []


def test_view_service_down(mc):
    mc.client.down = True
    assert view(mc, name="spools") == {"error": mc.bambu.DOWN_ERROR}


def test_view_pushes_no_state(mc):
    mc.chat.open = {"alice"}
    view(mc, name="spools")
    assert states(mc) == []


def test_view_owner_only(mc):
    assert mc.bambu.chat_tab_action(MEMBER, "view", {"name": "spools"}) == {"error": "Только для владельца."}
    assert mc.client.reads == []


def test_reads_for_the_page_do_not_speed_up_polling(mc):
    """A view (and the old spools read) changes nothing on the printer: no quick read, no fast minute."""
    from .test_hooks import tick_and_wait
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)
    person = mc.bambu._people["alice"]
    due, fast = person.due, person.fast_until
    mc.client.json_answers["/v1/spools"] = {"spools": []}
    assert view(mc, name="spools")["text"] == "ok"
    assert mc.bambu.chat_tab_action(OWNER, "spools", {})["text"]
    assert (person.due, person.fast_until) == (due, fast)
    mc.bambu.chat_tab_action(OWNER, "prepare", {"job_id": "7", "plate": "1"})  # an action still does
    assert person.due == 0.0
