"""The bambu add-in inside a real multiclaude core (the seam with multiclaude): run by
multiclaude/test.sh, which copies this file into a throwaway clone's tests/addons/ after
install.sh has put the add-in in. tests/router/ checks the router module against a fake
multiclaude: this file checks that the core it is deployed with still offers what the module
uses (the chat hooks and their names, feed_add and is_open, the person's entry, service-notify's
press_from_app) and still calls the hooks the module defines."""
import importlib
import time

import pytest
from conftest import ALICE_CHAT, read_json, write_json
from test_chat import CID, chat, message, open_page, session_transcript, shown  # noqa: F401 - chat is a fixture

ADDONS = ["chat", "service-notify", "bambu"]


@pytest.fixture
def bambu(r, desk, chat, monkeypatch):
    """The installed add-in on beside the chat, with no service set up (its client is None)."""
    write_json(r.paths.CONFIG, {**read_json(r.paths.CONFIG), "addons": ADDONS})
    module = importlib.import_module("multiclaude.addons.bambu")
    monkeypatch.setattr(module, "_people", {})
    monkeypatch.setattr(module, "make_client", lambda: None)
    return module


def tick(desk, chat, bambu):
    """One pass of the core's loop with the page open, the add-in's background read waited for."""
    from multiclaude import addons
    addons.call("on_tick", desk, time.time())
    deadline = time.time() + 5
    while bambu.reading() and time.time() < deadline:
        pass
    chat.on_tick(desk, time.time())  # the chat puts what was added


def test_the_core_finds_the_add_in_beside_its_own(r, bambu):
    from multiclaude import addons
    assert addons.enabled("bambu")
    assert bambu in addons.active()


def test_the_owner_gets_the_print_tab_from_the_core(r, desk, chat, bambu):
    session_transcript(r, desk.users["alice"])
    open_page(desk, chat)
    (settings,) = shown(chat, "settings")
    assert {"id": "bambu:print", "title": "Печать", "addon": "bambu", "module": "addons/bambu/print.js"} in settings["tabs"]


def test_the_core_loop_reads_the_service_and_feeds_the_tab(r, desk, chat, bambu):
    """on_tick, desk.users, the person's role, is_open and feed_add: a state for the open page."""
    session_transcript(r, desk.users["alice"])
    open_page(desk, chat)
    tick(desk, chat, bambu)
    states = [e for e in shown(chat, "addon_state") if e["addon"] == "bambu"]
    assert states and states[-1]["state"]["down"]


def test_a_tab_request_reaches_the_add_in_by_its_name(r, desk, chat, bambu):
    session_transcript(r, desk.users["alice"])
    open_page(desk, chat)
    desk.relay_inbound(message("go", kind="tab_action", action="bambu:capabilities", values={}))
    chat.on_tick(desk, time.time())
    (answer,) = [e for e in shown(chat, "assist_result") if e["client_id"] == CID]
    assert answer["error"] == bambu.DOWN_ERROR


def test_a_press_goes_to_service_notify_with_the_core_signature(r, desk, chat, bambu):
    """The tab's print button: press_from_app(user, service, message_id, index, now) in the real core.
    No message is kept for it here, so the core says why not, in its own words."""
    session_transcript(r, desk.users["alice"])
    open_page(desk, chat)
    tick(desk, chat, bambu)
    person = bambu._people["alice"]
    person.snapshot = {"pending": [{"message_id": "901", "kind": "start", "labels": ["Печатать", "Отмена"]}]}
    answer = bambu.chat_tab_action(desk.users["alice"], "confirm", {"message_id": "901", "index": 0})
    assert answer == {"error": "Не получилось нажать: unknown."}


def test_a_member_gets_no_tab(r, desk, chat, bambu):
    assert bambu.chat_tabs(desk.users["bob"]) == []
    assert desk.users["alice"].chat_id == int(ALICE_CHAT) or str(desk.users["alice"].chat_id) == ALICE_CHAT
