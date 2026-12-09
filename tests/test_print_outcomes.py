"""Why a print failed (the buttons after a failed or cancelled print, update_print) and the fit question
only for parts with fits (ask_fit = "fits")."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from bambu_mcp.config import Settings
from bambu_mcp.events import CANCEL_ERROR
from bambu_mcp.journal import FAILURE_REASONS
from bambu_mcp.messages import FAILURE_BUTTONS, failure_buttons, failure_question
from bambu_mcp.rolemap import RoleMap, Zone, part_has_fits
from test_service import harness, report  # noqa: F401 - the service harness fixture


def test_buttons_cover_every_reason_two_a_row():
    rows = failure_buttons(7)
    ids = [b.id for row in rows for b in row]
    assert ids == [f"fail:7:{code}" for code in FAILURE_REASONS]
    assert [code for code, _ in FAILURE_BUTTONS] == list(FAILURE_REASONS)
    assert all(len(row) <= 2 for row in rows)
    assert "отменена" in failure_question("cube", True) and "прервана" in failure_question("cube", False)


# -- the fit question: which parts have fits ------------------------------------------------


def _manifest(kind="part", roles="cap.roles.json", goal=None, calibration=None):
    hints = {"goal": goal} if goal is not None else {}
    return SimpleNamespace(kind=kind, roles=roles, hints=hints, calibration=calibration)


def _map(*roles):
    zones = tuple(Zone(r, "press", (0, 0, 0), (1, 1, 1), False) for r in roles)
    return RoleMap(10, {r: (0, 2) for r in roles}, {r: 1.0 for r in roles}, zones), None


@pytest.mark.parametrize("manifest, loaded, expected", [
    (_manifest(), _map("mating", "cosmetic"), True),
    (_manifest(), _map("thread"), True),
    (_manifest(), _map("cosmetic", "bed"), False),
    (_manifest(), None, False),                                   # the role map did not load
    (_manifest(roles=None), _map("mating"), False),               # no role map at all
    (_manifest(roles=None, goal="fit"), None, True),              # the fit goal says so
    (_manifest(roles=None, goal=["strength", "fit"]), None, True),
    (_manifest(kind="kit"), _map("mating"), False),
    (_manifest(calibration=object()), _map("mating"), False),     # a coupon has its own questions
])
def test_part_has_fits(manifest, loaded, expected):
    assert part_has_fits(manifest, lambda: loaded) is expected


def test_ask_fit_modes(tmp_path):
    assert Settings().ask_fit == "fits"
    toml = tmp_path / "c.toml"
    for raw, value in (('ask_fit = "fits"', "fits"), ("ask_fit = true", True), ("ask_fit = false", False)):
        toml.write_text(raw + "\n")
        assert Settings.load(toml).ask_fit == value
    toml.write_text('ask_fit = "always"\n')
    with pytest.raises(ValueError, match="ask_fit"):
        Settings.load(toml)


async def test_default_asks_no_fit_for_a_print_started_elsewhere(harness):
    harness.settings = Settings(data_dir=harness.settings.data_dir)       # ask_fit = "fits"
    await harness.start()
    await harness.feed("running_layer0", "running_layer2", "finish")
    texts = [m["text"] for m in harness.notifier.sent]
    assert not any(t.startswith("Как села деталь") for t in texts)
    assert not any(t.startswith("Почему") for t in texts)


# -- the failure question -------------------------------------------------------------------


def _ended(error: int) -> dict:
    payload = report("finish")
    payload["print"].update(gcode_state="FAILED", print_error=error)
    return payload


@pytest.mark.parametrize("error, word", [(0x0300_8001, "прервана"), (CANCEL_ERROR, "отменена")])
async def test_failed_or_cancelled_print_asks_why(harness, error, word):
    await harness.start()
    await harness.feed("running_layer0", "running_layer2")
    await harness.feed_report(_ended(error))
    question = next(m for m in harness.notifier.sent if m["text"].startswith("Почему"))
    assert word in question["text"] and "cube" in question["text"]
    ids = [b.id for row in question["buttons"] for b in row]
    assert len(ids) == len(FAILURE_REASONS) and ids[0].startswith("fail:")
    assert not any(m["text"].startswith("Как села деталь") for m in harness.notifier.sent)

    row = harness.store.print_by_identity(("cube", "1795385329", None))
    text = harness.service._journal.on_press(SimpleNamespace(button_id=f"fail:{row.id}:adhesion", message_id=1))
    assert text == "Причина: 🧲 Отлипла от стола"
    assert harness.store.print_by_id(row.id).failure == "adhesion"
    other = harness.service._journal.on_press(SimpleNamespace(button_id=f"fail:{row.id}:other", message_id=1))
    assert other.startswith("Причина: ❓ Другое") and "ассистенту" in other
    assert harness.service._journal.on_press(SimpleNamespace(button_id=f"fail:{row.id}:gremlins", message_id=1)) is None
    assert harness.service._journal.on_press(SimpleNamespace(button_id="fail:999999:adhesion", message_id=1)) is None


# -- update_print and print_history ---------------------------------------------------------


def test_update_print_records_the_failure(tmp_path):
    from test_mcp_server import KYIV, _run_print
    from test_mcp_server import Harness as McpHarness

    h = McpHarness(tmp_path)
    with h.client:
        start = datetime(2027, 1, 2, 10, 0, tzinfo=KYIV)
        print_id = _run_print(h.store, h.settings, "gear", start, start.replace(hour=11))
        row = h.call("update_print", print_id=print_id, failure="warping", failure_note="  угол поднялся  ")
        assert (row["failure"], row["failure_note"]) == ("warping", "угол поднялся")
        assert h.call("print_history")["prints"][0]["failure"] == "warping"
        row = h.call("update_print", print_id=print_id, failure_note="")
        assert (row["failure"], row["failure_note"]) == ("warping", None)
        assert h.call_raw("update_print", print_id=print_id, failure="gremlins")["isError"] is True
        assert h.call_raw("update_print", print_id=print_id, failure_note="x" * 201)["isError"] is True
    h.store.close()
