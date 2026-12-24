"""The Print tab's hooks in multiclaude's router (design 2026-11-28, 6.3 and 6.4), with multiclaude faked."""

import importlib
import sys
import threading
import time
import types
from types import SimpleNamespace

import pytest

from bambu import client as bambu_client


class FakeChat:
    def __init__(self):
        self.open = set()
        self.events = []
        self.accept = True

    def is_open(self, user):
        return user.name in self.open

    def feed_add(self, user, event):
        if not self.accept:
            return False
        self.events.append((user.name, event))
        return True


class FakeClient:
    def __init__(self, snapshot=None):
        self.snap = snapshot if snapshot is not None else SNAPSHOT
        self.down = False
        self.sleep = 0.0
        self.posts = []
        self.answers = {}
        self.gets, self.dests = [], []
        self.reads, self.json_answers = [], {}  # get_json: the paths asked, and the body per path
        self.model_list = [{"id": f"s-{i:016x}", "name": f"m{i}", "folder": f"parts/m{i}", "source": "server",
                            "built_at": 1000 - i, "has_png": True, "synced_at": None} for i in range(100)]
        self.files = {"/v1/camera.jpg": (b"\xff\xd8cam", "image/jpeg"), "/v1/jobs/7/plates/1.png": (b"\x89PNG", "image/png"),
                      "/v1/models/s-0000000000000001/preview.bin": (b"CWPV", "application/octet-stream"),
                      "/v1/models/s-0000000000000001/png": (b"\x89PNGm", "image/png")}

    def snapshot(self):
        if self.sleep:
            time.sleep(self.sleep)
        if self.down:
            raise bambu_client.ServiceDown("ConnectionRefusedError")
        return self.snap

    def get_json(self, path):
        self.reads.append(path)
        if self.down:
            raise bambu_client.ServiceDown("x")
        if path == "/v1/models" and path not in self.json_answers:
            return {"models": list(self.model_list), "total": len(self.model_list)}
        return self.json_answers.get(path, {})

    def capabilities(self):
        return {"tools": [{"name": "printer_status", "class": "read", "summary": "x"}]}

    def post(self, path, body=None):
        self.posts.append((path, body))
        return self.answers.get(path, (202, {"pending": True}))

    def get_file(self, path, dest):
        self.gets.append(path)
        answer = self.files.get(path)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            raise bambu_client.FileRefused(404, "нет картинки стола, нарежь заново")
        data, content_type = answer
        with open(dest, "wb") as f:
            f.write(data)
        self.dests.append(dest)
        return content_type


SNAPSHOT = {
    "status": {"gcode_state": "RUNNING"},
    "printer": {"stoppable_states": ["PAUSE", "PREPARE", "RUNNING"]},
    "jobs": [],
    "history": [],
    "pending": [{"message_id": "901", "kind": "start", "text": "Print?", "labels": ["Стол чистый, печатать", "Отмена"],
                 "expires_at": None}],
}

OWNER = SimpleNamespace(name="alice", entry={"role": "owner"}, chat_id=100)
MEMBER = SimpleNamespace(name="bob", entry={"role": "member"}, chat_id=101)


@pytest.fixture
def mc(monkeypatch, tmp_path):
    """A fake multiclaude: chat on, service-notify's press_from_app recorded, logs kept. No logo file
    unless a test writes one at mc.logo."""
    chat = FakeChat()
    pressed, logs = [], []
    reason = {"value": None}

    def press_from_app(user, service, message_id, index, now):
        pressed.append((user.name, service, message_id, index))
        return reason["value"]

    root = types.ModuleType("multiclaude")
    addons = types.ModuleType("multiclaude.addons")
    addons.enabled = lambda name: name == "chat"
    chat_module = types.ModuleType("multiclaude.addons.chat")
    chat_module.is_open, chat_module.feed_add = chat.is_open, chat.feed_add
    put = {"key": "K" * 32, "calls": []}

    def put_file(user, addon, path, content_type):
        with open(path, "rb") as f:
            put["calls"].append((user.name, addon, f.read(), content_type))
        return put["key"]
    chat_module.put_file = put_file
    sn = types.ModuleType("multiclaude.addons.service_notify")
    taps = types.ModuleType("multiclaude.addons.service_notify.taps")
    taps.press_from_app = press_from_app
    log_module = types.ModuleType("multiclaude.log")
    log_module.log = logs.append
    for name, module in {
        "multiclaude": root, "multiclaude.addons": addons, "multiclaude.addons.chat": chat_module,
        "multiclaude.addons.service_notify": sn, "multiclaude.addons.service_notify.taps": taps,
        "multiclaude.log": log_module,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    import bambu
    bambu = importlib.reload(bambu)
    fake = FakeClient()
    monkeypatch.setattr(bambu, "make_client", lambda: fake)
    logo = tmp_path / "tab-logo.png"
    monkeypatch.setattr(bambu, "LOGO", logo)  # never the real ~/.config/bambu one
    frames_due = bambu._frames_due
    monkeypatch.setattr(bambu, "_frames_due", lambda *a: [])  # camera frames: only in the tests that turn them on
    return SimpleNamespace(bambu=bambu, chat=chat, client=fake, pressed=pressed, logs=logs, reason=reason, put=put, logo=logo,
                           frames_on=lambda: monkeypatch.setattr(bambu, "_frames_due", frames_due))


def desk(*users):
    return SimpleNamespace(users={u.name: u for u in users})


def tick_and_wait(mc, now=None, users=(OWNER, MEMBER)):
    mc.bambu.on_tick(desk(*users), time.time() if now is None else now)
    deadline = time.time() + 3
    while mc.bambu.reading() and time.time() < deadline:
        time.sleep(0.01)


def catalog(mc):
    """The tab's catalog read (print tab v2 step 5): a view, never pushed."""
    return mc.bambu.chat_tab_action(OWNER, "view", {"name": "models"})


def states(mc, name="alice"):
    return [e["state"] for who, e in mc.chat.events if who == name and e["kind"] == "addon_state"]


def test_tab_only_for_owner(mc):
    assert mc.bambu.chat_tabs(OWNER) == [{"id": "print", "title": "Печать", "module": "print.js"}]
    assert mc.bambu.chat_tabs(MEMBER) == []


def test_non_owner_gets_no_state(mc):
    mc.chat.open = {"alice", "bob"}
    tick_and_wait(mc)
    assert states(mc, "bob") == [] and mc.bambu.chat_backfill(MEMBER) == []
    assert mc.bambu.chat_tab_action(MEMBER, "pause", {}) == {"error": "Только для владельца."}
    assert mc.client.posts == []


def test_state_put_only_on_change(mc):
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)
    tick_and_wait(mc, now=10**10)
    (state,) = states(mc)
    assert state["snapshot"] == SNAPSHOT and state["down"] is None
    assert mc.bambu.chat_backfill(OWNER) == [{"kind": "addon_state", "addon": "bambu", "state": state}]


def test_no_read_while_page_closed(mc):
    tick_and_wait(mc)
    assert states(mc) == []


def test_service_down_keeps_last_state(mc):
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)
    mc.client.down = True
    tick_and_wait(mc, now=10**10)
    last = states(mc)[-1]
    assert last["snapshot"] == SNAPSHOT and last["down"].startswith("Сервис принтера не отвечает, данные на ")
    mc.client.down = False
    tick_and_wait(mc, now=2 * 10**10)
    assert states(mc)[-1]["down"] is None


def test_tick_never_blocks(mc):
    mc.chat.open = {"alice"}
    mc.client.sleep = 0.5
    start = time.perf_counter()
    mc.bambu.on_tick(desk(OWNER), 0)
    mc.bambu.on_tick(desk(OWNER), 10**10)  # a read is running: not a second one
    assert time.perf_counter() - start < 0.05
    tick_and_wait(mc, now=10**10)
    assert len(states(mc)) == 1


def test_actions_post_to_the_service(mc):
    assert mc.bambu.chat_tab_action(OWNER, "pause", {}) == {"text": "Пауза отправлена."}
    assert mc.bambu.chat_tab_action(OWNER, "prepare", {"job_id": "7", "plate": "2"})["text"].startswith("Готовлю")
    assert mc.bambu.chat_tab_action(OWNER, "stop", {})["text"]
    assert mc.bambu.chat_tab_action(OWNER, "snapshot", {})["text"]
    assert [p for p, _ in mc.client.posts] == ["/v1/pause", "/v1/prepare", "/v1/request-stop", "/v1/snapshot-to-telegram"]
    assert mc.client.posts[1][1] == {"job_id": 7, "plate": 2}


def test_action_refusal_and_bad_values(mc):
    mc.client.answers["/v1/pause"] = (409, {"error": "the printer is IDLE: pause works only while RUNNING"})
    assert mc.bambu.chat_tab_action(OWNER, "pause", {}) == {"error": "the printer is IDLE: pause works only while RUNNING"}
    assert "error" in mc.bambu.chat_tab_action(OWNER, "prepare", {"job_id": "x", "plate": "1"})
    assert "error" in mc.bambu.chat_tab_action(OWNER, "nonsense", {})
    mc.client.down = True
    mc.client.post = lambda *a: (_ for _ in ()).throw(bambu_client.ServiceDown("x"))
    assert mc.bambu.chat_tab_action(OWNER, "pause", {}) == {"error": "Сервис принтера не отвечает."}


def test_capabilities_action(mc):
    answer = mc.bambu.chat_tab_action(OWNER, "capabilities", {})
    assert "printer_status" in answer["text"]


def test_confirm_presses_a_pending_button(mc):
    mc.chat.open = {"alice"}
    tick_and_wait(mc)
    assert mc.bambu.chat_tab_action(OWNER, "confirm", {"message_id": "901", "index": "0"}) == {
        "text": "Нажато: Стол чистый, печатать"}
    assert mc.pressed == [("alice", "bambu", 901, 0)]


def test_confirm_rejects_unknown_message(mc):
    mc.chat.open = {"alice"}
    tick_and_wait(mc)
    for values in ({"message_id": "902", "index": "0"}, {"message_id": "901", "index": "2"},
                   {"message_id": "901", "index": "-1"}, {"message_id": "901"}, {}):
        assert "error" in mc.bambu.chat_tab_action(OWNER, "confirm", values)
    assert mc.pressed == []


def test_confirm_presses_only_the_button_the_page_showed(mc, monkeypatch):
    """The first button of a print's message is Pause or Resume by the printer's state: a press on
    «Продолжить» after the print went on must not pause it."""
    mc.client.snap = {**SNAPSHOT, "pending": [{"message_id": "905", "kind": "control", "text": "t",
                                               "labels": ["▶️ Продолжить", "⏹ Остановить…"], "expires_at": None}]}
    mc.chat.open = {"alice"}
    tick_and_wait(mc)
    now = {"text": "▶️ Продолжить"}
    messages = types.ModuleType("multiclaude.addons.service_notify.messages")
    messages.read_kept = lambda chat, msg_id: {"buttons": [[{"id": "x", "text": now["text"]}]]} if now["text"] else None
    monkeypatch.setitem(sys.modules, "multiclaude.addons.service_notify.messages", messages)
    press = {"message_id": "905", "index": "0", "label": "▶️ Продолжить"}
    assert "text" in mc.bambu.chat_tab_action(OWNER, "confirm", press)
    assert mc.pressed == [("alice", "bambu", 905, 0)]
    for text in ("⏸ Пауза", None):
        now["text"] = text
        assert "неактуальна" in mc.bambu.chat_tab_action(OWNER, "confirm", press)["error"]
    assert len(mc.pressed) == 1


def test_confirm_maps_refusal_to_text(mc):
    mc.chat.open = {"alice"}
    tick_and_wait(mc)
    mc.reason["value"] = "answered"
    assert mc.bambu.chat_tab_action(OWNER, "confirm", {"message_id": "901", "index": "0"}) == {"error": "Уже нажато."}
    mc.reason["value"] = "expired"
    assert mc.bambu.chat_tab_action(OWNER, "confirm", {"message_id": "901", "index": "0"}) == {
        "error": "Кнопка истекла, нажми «Печать» снова."}
    mc.reason["value"] = "other_service"
    assert mc.bambu.chat_tab_action(OWNER, "confirm", {"message_id": "901", "index": "0"}) == {
        "error": "Не получилось нажать: other_service."}


def test_action_makes_the_next_read_due(mc):
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)
    mc.client.snap = {**SNAPSHOT, "status": {"gcode_state": "PAUSE"}}
    tick_and_wait(mc, now=1)  # not due yet
    assert len(states(mc)) == 1
    mc.bambu.chat_tab_action(OWNER, "pause", {})
    tick_and_wait(mc, now=1)
    assert states(mc)[-1]["snapshot"]["status"]["gcode_state"] == "PAUSE"


def test_threads_are_daemons(mc):
    mc.chat.open = {"alice"}
    mc.client.sleep = 0.2
    mc.bambu.on_tick(desk(OWNER), 0)
    readers = [t for t in threading.enumerate() if t.name.startswith("bambu-tab")]
    assert readers and all(t.daemon for t in readers)
    tick_and_wait(mc, now=0)



def test_action_during_a_read_still_makes_the_next_read_due(mc):
    mc.chat.open = {"alice"}
    mc.client.sleep = 0.3
    mc.client.snap = {**SNAPSHOT, "status": {"gcode_state": "PAUSE"}}
    mc.bambu.on_tick(desk(OWNER), time.time())  # a read starts
    mc.bambu.chat_tab_action(OWNER, "pause", {})  # while it runs
    tick_and_wait(mc, now=time.time())
    mc.client.sleep = 0
    mc.client.snap = {**SNAPSHOT, "status": {"gcode_state": "FINISH"}}
    tick_and_wait(mc, now=time.time())  # due at once, not in 5 or 30 s
    assert states(mc)[-1]["snapshot"]["status"]["gcode_state"] == "FINISH"


def test_reads_are_fast_for_a_minute_after_an_action(mc):
    idle = {**SNAPSHOT, "status": {"gcode_state": "IDLE"}}
    mc.client.snap = idle
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)
    person = mc.bambu._people["alice"]
    assert person.due - time.time() > 20  # idle: 30 s
    mc.bambu.chat_tab_action(OWNER, "prepare", {"job_id": "7", "plate": "1"})
    tick_and_wait(mc, now=time.time())
    assert person.due - time.time() <= 5.5  # just asked: 5 s



# -- files (phase 2) ------------------------------------------------------------------------


def test_camera_puts_the_picture_and_the_state_gets_its_key(mc):
    import os
    mc.chat.open = {"alice"}
    assert mc.bambu.chat_tab_action(OWNER, "camera", {}) == {"text": "Снимок готов."}
    assert mc.put["calls"] == [("alice", "bambu", b"\xff\xd8cam", "image/jpeg")]
    assert not any(os.path.exists(d) for d in mc.client.dests)  # the temp file is gone
    files = states(mc)[-1]["files"]
    assert files[0]["name"] == "camera" and files[0]["key"] == "K" * 32 and files[0]["at"] > 0


def test_plate_puts_its_picture(mc):
    mc.chat.open = {"alice"}
    assert mc.bambu.chat_tab_action(OWNER, "plate", {"job_id": "7", "plate": "1"}) == {"text": "Картинка стола готова."}
    assert mc.client.gets == ["/v1/jobs/7/plates/1.png"]
    assert states(mc)[-1]["files"][0]["name"] == "plate:7:1"


def test_file_refusals(mc):
    mc.chat.open = {"alice"}
    assert mc.bambu.chat_tab_action(OWNER, "plate", {"job_id": "7", "plate": "2"}) == {
        "error": "нет картинки стола, нарежь заново"}
    mc.client.files["/v1/camera.jpg"] = bambu_client.FileRefused(409, "камера занята")
    assert mc.bambu.chat_tab_action(OWNER, "camera", {}) == {"error": "камера занята"}
    mc.client.files["/v1/camera.jpg"] = bambu_client.ServiceDown("x")
    assert mc.bambu.chat_tab_action(OWNER, "camera", {}) == {"error": "Сервис принтера не отвечает."}
    assert "error" in mc.bambu.chat_tab_action(OWNER, "plate", {"job_id": "x", "plate": "1"})
    assert mc.put["calls"] == []


def test_no_relay_means_no_files(mc):
    mc.chat.open = {"alice"}
    mc.put["key"] = None
    assert mc.bambu.chat_tab_action(OWNER, "camera", {}) == {"error": "Файлы недоступны: relay не принял картинку."}


def test_files_kept_newest_first_and_bounded(mc):
    mc.chat.open = {"alice"}
    for job in range(1, 13):
        mc.client.files[f"/v1/jobs/{job}/plates/1.png"] = (b"png", "image/png")
        mc.bambu.chat_tab_action(OWNER, "plate", {"job_id": str(job), "plate": "1"})
    mc.bambu.chat_tab_action(OWNER, "plate", {"job_id": "12", "plate": "1"})  # again: one entry per picture
    names = [f["name"] for f in states(mc)[-1]["files"]]
    assert len(names) == 10 and names[0] == "plate:12:1" and names.count("plate:12:1") == 1



# -- 3D models (phase 3) ------------------------------------------------------------------


def test_models_view_answers_the_catalog_and_pushes_nothing(mc):
    mc.chat.open = {"alice"}
    answer = catalog(mc)
    assert answer["text"] == "ok" and answer["data"]["total"] == 100
    assert answer["data"]["models"][0]["id"] == "s-0000000000000000"
    assert mc.client.reads == ["/v1/models"]
    assert states(mc) == []


def test_models_action_is_gone(mc):
    assert mc.bambu.chat_tab_action(OWNER, "models", {}) == {"error": "Вкладка попросила 'models', такого действия нет."}
    assert mc.client.reads == []


def test_model_puts_its_preview(mc):
    mc.chat.open = {"alice"}
    assert mc.bambu.chat_tab_action(OWNER, "model", {"id": "s-0000000000000001"}) == {"text": "Модель готова."}
    assert mc.put["calls"][-1] == ("alice", "bambu", b"CWPV", "application/octet-stream")
    assert states(mc)[-1]["files"][0]["name"] == "model:s-0000000000000001"
    assert mc.bambu.chat_tab_action(OWNER, "modelpng", {"id": "s-0000000000000001"}) == {"text": "Картинка модели готова."}
    assert states(mc)[-1]["files"][0]["name"] == "modelpng:s-0000000000000001"


def test_model_refusals(mc):
    mc.chat.open = {"alice"}
    for bad in ("", "x-1", "s-../../x", "p-ZZZZ", "j-0"):
        assert "error" in mc.bambu.chat_tab_action(OWNER, "model", {"id": bad})
    assert mc.bambu.chat_tab_action(OWNER, "model", {"id": "p-00000000000000aa"}) == {
        "error": "нет картинки стола, нарежь заново"}  # the fake's refusal for an unknown file
    assert mc.client.gets == ["/v1/models/p-00000000000000aa/preview.bin"]
    assert mc.bambu.chat_tab_action(OWNER, "model", {"id": "j-12"})["error"]



def test_state_has_no_models_and_keeps_jobs(mc):
    """The catalog no longer shares the 64 KB state: the snapshot's jobs are not cut for it."""
    mc.chat.open = {"alice"}
    mc.client.snap = {**SNAPSHOT, "jobs": [{"id": i, "name": "j" * 300} for i in range(120)]}
    mc.client.model_list = [{"id": f"s-{i:016x}", "name": "модель" * 20, "folder": "папка/" * 33, "source": "server",
                             "built_at": 1000 - i, "has_png": True, "synced_at": None} for i in range(100)]
    tick_and_wait(mc, now=0)
    before = len(states(mc)[-1]["snapshot"]["jobs"])
    catalog(mc)
    tick_and_wait(mc, now=10**10)
    assert all("models" not in state for state in states(mc))
    assert len(states(mc)[-1]["snapshot"]["jobs"]) == before


# -- from a model to a print (design 14.7) ------------------------------------------------------

MODEL = "p-" + "a" * 16


def _with_goals(mc):
    mc.client.snap = {**SNAPSHOT, "goals": [{"key": "speed", "label": "Быстро"}, {"key": "strength", "label": "Прочно"}]}
    mc.chat.open = {"alice"}
    tick_and_wait(mc, now=0)


def test_build_and_job_actions(mc):
    assert mc.bambu.chat_tab_action(OWNER, "build", {"model": MODEL}) == {"text": "Собираю на ПК…"}
    assert mc.client.posts[-1] == (f"/v1/models/{MODEL}/build", None)
    mc.client.answers[f"/v1/models/{MODEL}/job"] = (200, {"job_id": 18})
    assert mc.bambu.chat_tab_action(OWNER, "job", {"model": MODEL}) == {"text": "Задание j18 создано."}
    mc.client.answers[f"/v1/models/{MODEL}/job"] = (202, {"pending": True})
    assert mc.bambu.chat_tab_action(OWNER, "job", {"model": MODEL}) == {"text": "Создаю задание, ПК просыпается…"}


@pytest.mark.parametrize("model", ["j-5", "../x", "p-" + "a" * 15, "", None, "s-" + "G" * 16])
def test_build_and_job_refuse_odd_models(mc, model):
    for action in ("build", "job"):
        assert "error" in mc.bambu.chat_tab_action(OWNER, action, {"model": model})
    assert mc.client.posts == []


def test_slice_evaluate_and_variant_actions(mc):
    _with_goals(mc)
    assert mc.bambu.chat_tab_action(OWNER, "slice", {"job_id": "3", "slot": "0", "goal": "speed"}) == {"text": "Нарезаю…"}
    assert mc.client.posts[-1] == ("/v1/jobs/3/slice", {"slot": 0, "goal": "speed"})
    assert mc.bambu.chat_tab_action(OWNER, "slice", {"job_id": "3", "slot": "", "goal": ""})["text"]
    assert mc.client.posts[-1] == ("/v1/jobs/3/slice", {})
    assert mc.bambu.chat_tab_action(OWNER, "evaluate", {"job_id": "3", "slot": "2"}) == {"text": "Подбираю варианты…"}
    assert mc.client.posts[-1] == ("/v1/jobs/3/evaluate", {"slot": 2})
    assert mc.bambu.chat_tab_action(OWNER, "variant", {"job_id": "3", "n": "2"}) == {"text": "Вариант 2 выбран, нарезаю…"}
    assert mc.client.posts[-1] == ("/v1/jobs/3/variant", {"n": 2})


@pytest.mark.parametrize("action, values", [
    ("slice", {"job_id": "x"}), ("slice", {"job_id": "3", "slot": "-1"}), ("slice", {"job_id": "3", "goal": "rocket"}),
    ("evaluate", {"job_id": "3", "slot": "1.5"}), ("variant", {"job_id": "3", "n": "0"}), ("variant", {"job_id": "3"}),
])
def test_flow_actions_refuse_bad_values(mc, action, values):
    _with_goals(mc)
    assert "error" in mc.bambu.chat_tab_action(OWNER, action, values)
    assert mc.client.posts == []


def test_flow_action_shows_the_service_refusal(mc):
    mc.client.answers["/v1/jobs/3/evaluate"] = (422, {"error": "варианты подбираются только для детали, не для набора"})
    assert mc.bambu.chat_tab_action(OWNER, "evaluate", {"job_id": "3"}) == {
        "error": "варианты подбираются только для детали, не для набора"}


def test_flow_actions_are_owner_only(mc):
    assert mc.bambu.chat_tab_action(MEMBER, "build", {"model": MODEL}) == {"error": "Только для владельца."}
    assert mc.client.posts == []


# -- UX step 2: thumbnails (design 15.4, 15.7) ---------------------------------------------------


def _thumbs_done(mc, timeout=3):
    deadline = time.time() + timeout
    while mc.bambu.thumbing() and time.time() < deadline:
        time.sleep(0.01)


def _png(mc, *names):
    for name in names:
        _, job, plate = name.split(":")
        mc.client.files[f"/v1/jobs/{job}/plates/{plate}.png"] = (b"\x89PNG" + name.encode(), "image/png")


def test_thumbs_put_once_and_land_in_the_state(mc):
    mc.chat.open = {"alice"}
    _png(mc, "plate:7:1", "plate:8:1", "plate:9:2")
    assert "text" in mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": "plate:7:1,plate:8:1,plate:9:2"})
    _thumbs_done(mc)
    assert len(mc.put["calls"]) == 3
    thumbs = states(mc)[-1]["thumbs"]
    assert set(thumbs) == {"plate:7:1", "plate:8:1", "plate:9:2"} and thumbs["plate:7:1"]["key"] == "K" * 32
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": "plate:7:1"})
    _thumbs_done(mc)
    assert len(mc.put["calls"]) == 3  # kept: not fetched again


@pytest.mark.parametrize("names", ["plate:7", "model:x", "plate:7:1,../x", "plate:a:1", ",".join(f"plate:{i}:1" for i in range(13))])
def test_thumbs_refuse_odd_or_too_many_names(mc, names):
    assert "error" in mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": names})
    _thumbs_done(mc)
    assert mc.client.gets == []


def test_a_missing_thumb_is_not_asked_again_for_an_hour(mc):
    mc.chat.open = {"alice"}
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": "plate:5:1"})
    _thumbs_done(mc)
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": "plate:5:1"})
    _thumbs_done(mc)
    assert mc.client.gets == ["/v1/jobs/5/plates/1.png"]
    assert "plate:5:1" not in (states(mc)[-1].get("thumbs") or {}) if states(mc) else True


def test_thumbs_keep_the_newest_sixty(mc):
    mc.chat.open = {"alice"}
    names = [f"plate:{i}:1" for i in range(1, 62)]
    _png(mc, *names)
    for start in range(0, 61, 12):
        mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": ",".join(names[start:start + 12])})
        _thumbs_done(mc)
    thumbs = states(mc)[-1]["thumbs"]
    assert len(thumbs) == 60 and "plate:61:1" in thumbs


def test_thumbs_survive_the_state_cut(mc):
    import json as _json
    mc.chat.open = {"alice"}
    mc.client.snap = {**SNAPSHOT, "jobs": [{"id": i, "name": "j" * 300} for i in range(120)]}
    tick_and_wait(mc)
    names = [f"plate:{i}:1" for i in range(1, 13)]
    _png(mc, *names)
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": ",".join(names)})
    _thumbs_done(mc)
    state = states(mc)[-1]
    assert len(_json.dumps(state, ensure_ascii=False).encode()) <= bambu_client.STATE_MAX
    assert len(state["thumbs"]) == 12



def test_old_thumbs_leave_the_state(mc, monkeypatch):
    mc.chat.open = {"alice"}
    _png(mc, "plate:7:1")
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": "plate:7:1"})
    _thumbs_done(mc)
    later = time.time() + mc.bambu.THUMB_FRESH_S
    monkeypatch.setattr(mc.bambu.time, "time", lambda: later)
    person = mc.bambu._people["alice"]
    assert "plate:7:1" not in mc.bambu._state(person)["thumbs"]


def test_a_job_that_is_no_longer_sliced_loses_its_thumbs(mc):
    mc.chat.open = {"alice"}
    _png(mc, "plate:7:1", "plate:8:1")
    mc.client.snap = {**SNAPSHOT, "jobs": [{"id": 7, "status": "sliced"}, {"id": 8, "status": "sliced"}]}
    tick_and_wait(mc, now=0)
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": "plate:7:1,plate:8:1"})
    _thumbs_done(mc)
    mc.client.snap = {**SNAPSHOT, "jobs": [{"id": 7, "status": "slicing"}, {"id": 8, "status": "sliced"}]}
    tick_and_wait(mc, now=10**10)
    assert set(states(mc)[-1]["thumbs"]) == {"plate:8:1"}


# -- camera frames (design 15.6, step 4) ----------------------------------------------------------


def _framed(mc, timeout=3):
    deadline = time.time() + timeout
    while (mc.bambu.reading() or mc.bambu.framing()) and time.time() < deadline:
        time.sleep(0.01)


def _read_now(mc, now=None):
    mc.frames_on()
    for person in mc.bambu._people.values():
        person.due = 0.0
    tick_and_wait(mc, now)
    _framed(mc)


def _idle(mc, pending=True):
    mc.client.snap = {**SNAPSHOT, "status": {"gcode_state": "IDLE"}, **({} if pending else {"pending": []})}


def _names(mc):
    return [f["name"] for f in states(mc)[-1]["files"]]


def test_a_new_start_confirmation_gets_one_frame(mc):
    mc.chat.open = {"alice"}
    _idle(mc)
    _read_now(mc)
    assert mc.client.gets == ["/v1/camera.jpg"] and "confirm:901" in _names(mc)
    _read_now(mc)
    assert mc.client.gets == ["/v1/camera.jpg"]  # once per confirmation


def test_a_refused_start_frame_is_asked_again_after_a_minute(mc, monkeypatch):
    mc.chat.open = {"alice"}
    _idle(mc)
    clock = [1000.0]
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    mc.client.files["/v1/camera.jpg"] = bambu_client.FileRefused(409, "камера занята")
    _read_now(mc)
    clock[0] += 30
    _read_now(mc)
    assert mc.client.gets == ["/v1/camera.jpg"] and mc.put["calls"] == [] and mc.logs == []
    mc.client.files["/v1/camera.jpg"] = (b"\xff\xd8cam", "image/jpeg")
    clock[0] += 31
    _read_now(mc)
    assert len(mc.client.gets) == 2 and "confirm:901" in _names(mc)
    clock[0] += 120
    _read_now(mc)
    assert len(mc.client.gets) == 2  # it has its frame


def test_a_start_frame_pushed_out_by_newer_pictures_is_taken_again(mc, monkeypatch):
    mc.chat.open = {"alice"}
    _idle(mc)
    clock = [1000.0]
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    _read_now(mc)
    person = mc.bambu._people["alice"]
    person.files = [f for f in person.files if f["name"] != "confirm:901"]  # ten newer pictures came
    clock[0] += 61
    _read_now(mc)
    assert len(mc.client.gets) == 2 and "confirm:901" in _names(mc)


def test_printing_refreshes_the_camera_once_a_minute(mc, monkeypatch):
    mc.chat.open = {"alice"}
    mc.client.snap = {**SNAPSHOT, "pending": []}
    clock = [1000.0]
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    _read_now(mc)
    assert mc.client.gets == ["/v1/camera.jpg"] and "camera" in _names(mc)
    clock[0] += 30
    _read_now(mc)
    assert len(mc.client.gets) == 1
    clock[0] += 31
    _read_now(mc)
    assert len(mc.client.gets) == 2


def test_a_busy_camera_while_printing_waits_a_minute(mc, monkeypatch):
    mc.chat.open = {"alice"}
    mc.client.snap = {**SNAPSHOT, "pending": []}
    mc.client.files["/v1/camera.jpg"] = bambu_client.FileRefused(409, "камера занята")
    clock = [1000.0]
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    _read_now(mc)
    clock[0] += 10
    _read_now(mc)
    assert mc.client.gets == ["/v1/camera.jpg"] and mc.logs == []


def test_idle_or_closed_page_takes_no_frames(mc):
    _idle(mc, pending=False)
    mc.chat.open = {"alice"}
    _read_now(mc)
    mc.client.snap = {**SNAPSHOT, "pending": []}
    mc.chat.open = set()
    _read_now(mc)
    assert mc.client.gets == []


def test_a_failing_camera_is_logged_once(mc):
    mc.chat.open = {"alice"}
    _idle(mc)
    mc.client.files["/v1/camera.jpg"] = RuntimeError("boom")
    _read_now(mc)
    assert len(mc.logs) == 1 and mc.put["calls"] == []


# -- model pictures in the grid (design 15.7, step 5) ---------------------------------------------

M1, M2 = "s-0000000000000001", "p-00000000000000aa"


def test_a_model_picture_is_fetched_from_its_png(mc):
    mc.chat.open = {"alice"}
    mc.client.files[f"/v1/models/{M2}/png"] = (b"\x89PNGpc", "image/png")
    _png(mc, "plate:7:1")
    assert "text" in mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": f"model:{M1},plate:7:1,model:{M2}"})
    _thumbs_done(mc)
    assert set(mc.client.gets) == {f"/v1/models/{M1}/png", "/v1/jobs/7/plates/1.png", f"/v1/models/{M2}/png"}
    assert {f"model:{M1}", f"model:{M2}", "plate:7:1"} <= set(states(mc)[-1]["thumbs"])


@pytest.mark.parametrize("name", ["model:j-7", "model:s-1", "model:../x", "model:"])
def test_odd_model_names_are_refused(mc, name):
    assert "error" in mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": name})
    assert mc.client.gets == []


def test_a_rebuilt_model_loses_its_picture(mc, monkeypatch):
    mc.chat.open = {"alice"}
    clock = [1000.0]
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    mc.client.model_list = [{"id": M1, "name": "a", "source": "server", "built_at": 900, "has_png": True}]
    catalog(mc)
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": f"model:{M1}"})
    _thumbs_done(mc)
    assert f"model:{M1}" in states(mc)[-1]["thumbs"]
    catalog(mc)  # same build: kept
    assert f"model:{M1}" in states(mc)[-1]["thumbs"]
    mc.client.model_list = [{"id": M1, "name": "a", "source": "server", "built_at": 1500, "has_png": True}]
    catalog(mc)
    assert f"model:{M1}" not in states(mc)[-1]["thumbs"]


def test_a_rebuild_is_seen_whatever_the_pc_clock_says(mc, monkeypatch):
    mc.chat.open = {"alice"}
    clock = [10_000.0]  # the server's clock, ahead of the PC's
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    mc.client.model_list = [{"id": M1, "name": "a", "source": "pc", "built_at": 500, "has_png": True}]
    catalog(mc)
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": f"model:{M1}"})
    _thumbs_done(mc)
    mc.client.model_list = [{"id": M1, "name": "a", "source": "pc", "built_at": 600, "has_png": True}]  # still before "at"
    catalog(mc)
    assert f"model:{M1}" not in states(mc)[-1]["thumbs"]


def test_a_missing_model_picture_is_asked_again_after_a_rebuild(mc):
    mc.chat.open = {"alice"}
    mc.client.model_list = [{"id": M2, "name": "b", "source": "pc", "built_at": 500, "has_png": True}]
    catalog(mc)
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": f"model:{M2}"})  # no PNG yet: failed
    _thumbs_done(mc)
    mc.client.model_list = [{"id": M2, "name": "b", "source": "pc", "built_at": 600, "has_png": True}]
    catalog(mc)
    mc.client.files[f"/v1/models/{M2}/png"] = (b"\x89PNGb", "image/png")
    mc.bambu.chat_tab_action(OWNER, "thumbs", {"names": f"model:{M2}"})
    _thumbs_done(mc)
    assert f"model:{M2}" in states(mc)[-1]["thumbs"]


# -- toolpaths (spec 18.4) ----------------------------------------------------------------


def test_toolpath_puts_the_file_under_its_name(mc):
    mc.chat.open = {"alice"}
    mc.client.files["/v1/jobs/7/toolpath.bin"] = (b"CWTP", "application/octet-stream")
    assert mc.bambu.chat_tab_action(OWNER, "toolpath", {"job_id": "7"}) == {"text": "Траектории готовы."}
    assert mc.client.gets[-1] == "/v1/jobs/7/toolpath.bin"
    assert mc.put["calls"][-1] == ("alice", "bambu", b"CWTP", "application/octet-stream")
    assert states(mc)[-1]["files"][0]["name"] == "toolpath:7"


def test_toolpath_refusals(mc):
    mc.chat.open = {"alice"}
    for bad in ("", "x", "-1", "0"):
        assert "error" in mc.bambu.chat_tab_action(OWNER, "toolpath", {"job_id": bad})
    mc.client.files["/v1/jobs/8/toolpath.bin"] = bambu_client.FileRefused(404, "траекторий нет, нарежь заново")
    assert mc.bambu.chat_tab_action(OWNER, "toolpath", {"job_id": "8"}) == {"error": "траекторий нет, нарежь заново"}
    assert mc.put["calls"] == []


def test_toolpath_of_a_print_started_elsewhere(mc):
    """Addressed by the journal's print id: the service's route, never a path on the server."""
    mc.chat.open = {"alice"}
    mc.client.files["/v1/prints/12/toolpath.bin"] = (b"CWTP", "application/octet-stream")
    assert mc.bambu.chat_tab_action(OWNER, "toolpath", {"print_id": "12"}) == {"text": "Траектории готовы."}
    assert mc.client.gets[-1] == "/v1/prints/12/toolpath.bin"
    assert states(mc)[-1]["files"][0]["name"] == "toolpath:p12"
    for bad in ("", "x", "-1", "0", "../12", "12/../../etc"):
        assert mc.bambu.chat_tab_action(OWNER, "toolpath", {"print_id": bad}) == {"error": "Не понял, какая печать."}
    mc.client.files["/v1/prints/13/toolpath.bin"] = bambu_client.FileRefused(404, "траекторий этой печати нет")
    assert mc.bambu.chat_tab_action(OWNER, "toolpath", {"print_id": "13"}) == {"error": "траекторий этой печати нет"}
    assert mc.client.posts == []  # a read: nothing sent to the printer


# -- the tab's private logo (plan 2026-12-03-print-tab-visual, Task 3) ---------------------------

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


def test_a_logo_file_is_put_once_and_named_in_the_state(mc):
    import os
    mc.chat.open = {"alice"}
    _idle(mc, pending=False)  # no camera frames in the way
    mc.logo.write_bytes(PNG)
    _read_now(mc)
    assert mc.put["calls"][-1] == ("alice", "bambu", PNG, "image/png")
    state = states(mc)[-1]
    assert state["logo"]["key"] == "K" * 32 and state["logo"]["at"] > 0
    assert all(f["name"] != "logo" for f in state["files"])  # never one of the pictures that change
    calls = len(mc.put["calls"])
    _read_now(mc)
    assert len(mc.put["calls"]) == calls
    mc.logo.write_bytes(PNG + b"new")  # replaced: another size and time
    os.utime(mc.logo, (2_000_000_000, 2_000_000_000))
    _read_now(mc)
    assert mc.put["calls"][-1][2] == PNG + b"new"


def test_no_logo_file_means_no_logo_and_the_read_goes_on(mc):
    mc.chat.open = {"alice"}
    _idle(mc, pending=False)
    _read_now(mc)
    state = states(mc)[-1]
    assert "logo" not in state and state["snapshot"]["status"]["gcode_state"] == "IDLE"
    assert mc.put["calls"] == [] and mc.logs == []


@pytest.mark.parametrize("data", [b"just some text", b"<svg onload=alert(1)>", PNG + b"x" * (200 * 1024)])
def test_a_bad_logo_file_shows_nothing_and_is_logged_once(mc, data):
    mc.chat.open = {"alice"}
    _idle(mc, pending=False)
    mc.logo.write_bytes(data)
    _read_now(mc)
    _read_now(mc)
    assert "logo" not in states(mc)[-1] and mc.put["calls"] == []
    assert len(mc.logs) == 1


def test_a_logo_the_relay_refuses_is_left_out(mc):
    mc.chat.open = {"alice"}
    _idle(mc, pending=False)
    mc.logo.write_bytes(PNG)
    mc.put["key"] = None
    _read_now(mc)
    assert "logo" not in states(mc)[-1]


def test_a_removed_logo_file_leaves_the_state(mc):
    mc.chat.open = {"alice"}
    _idle(mc, pending=False)
    mc.logo.write_bytes(PNG)
    _read_now(mc)
    assert "logo" in states(mc)[-1]
    mc.logo.unlink()
    _read_now(mc)
    assert "logo" not in states(mc)[-1]


def test_an_old_logo_is_put_again_before_the_relay_drops_it(mc, monkeypatch):
    mc.chat.open = {"alice"}
    _idle(mc, pending=False)
    mc.logo.write_bytes(PNG)
    clock = [1000.0]
    monkeypatch.setattr(mc.bambu.time, "time", lambda: clock[0])
    _read_now(mc)
    clock[0] += mc.bambu.THUMB_STALE_S + 1
    _read_now(mc)
    assert len(mc.put["calls"]) == 2


def test_new_camera_frames_never_push_the_logo_out(mc):
    mc.chat.open = {"alice"}
    mc.logo.write_bytes(PNG)
    _read_now(mc)
    for _ in range(mc.bambu.FILES_KEPT + 1):
        mc.bambu.chat_tab_action(OWNER, "camera", {})
    assert states(mc)[-1]["logo"]["key"] == "K" * 32


@pytest.mark.parametrize("head, kind", [
    (PNG, "image/png"), (b"\xff\xd8\xff\xe0rest", "image/jpeg"), (b"RIFF\0\0\0\0WEBPVP8 ", "image/webp"),
    (b"<svg xmlns=", None), (b"GIF89a", None), (b"", None),
])
def test_logo_type_by_its_first_bytes(mc, head, kind):
    assert mc.bambu._logo_type(head) == kind


# -- the empty-plate check (plan 2026-12-04-plate-check) ------------------------------------------


def _judged(mc, frame=True):
    pending = [{**SNAPSHOT["pending"][0], "facts": {"plate_check": {"status": "occupied", "frame": frame}}}]
    mc.client.snap = {**SNAPSHOT, "status": {"gcode_state": "IDLE"}, "pending": pending}


def test_a_judged_start_shows_the_verdict_frame(mc):
    mc.chat.open = {"alice"}
    _judged(mc)
    mc.client.files["/v1/plate-frame/901.jpg"] = (b"\xff\xd8judged", "image/jpeg")
    _read_now(mc)
    assert mc.client.gets == ["/v1/plate-frame/901.jpg"]
    (frame,) = [f for f in states(mc)[-1]["files"] if f["name"] == "confirm:901"]
    assert frame["checked"] is True
    _read_now(mc)
    assert mc.client.gets == ["/v1/plate-frame/901.jpg"]  # once per confirmation


def test_a_missing_verdict_frame_falls_back_to_a_fresh_one(mc):
    mc.chat.open = {"alice"}
    _judged(mc)  # the service says it has one, but answers 404
    _read_now(mc)
    assert mc.client.gets == ["/v1/plate-frame/901.jpg", "/v1/camera.jpg"]
    (frame,) = [f for f in states(mc)[-1]["files"] if f["name"] == "confirm:901"]
    assert "checked" not in frame and mc.logs == []


def test_no_verdict_frame_asks_only_the_camera(mc):
    mc.chat.open = {"alice"}
    _judged(mc, frame=False)
    _read_now(mc)
    assert mc.client.gets == ["/v1/camera.jpg"]


def test_plateref_posts_the_plate_type(mc):
    mc.client.answers["/v1/plate-reference"] = (200, {"plate_type": "Cool Plate", "taken_at": 1.0, "replaced": True})
    answer = mc.bambu.chat_tab_action(OWNER, "plateref", {"plate_type": "Cool Plate"})
    assert mc.client.posts[-1] == ("/v1/plate-reference", {"plate_type": "Cool Plate"})
    assert answer == {"text": "Пустой стол запомнен. Следующая проверка сравнит с ним."}


def test_plateref_refused_shows_the_service_error(mc):
    mc.client.answers["/v1/plate-reference"] = (409, {"error": "Принтер печатает."})
    answer = mc.bambu.chat_tab_action(OWNER, "plateref", {"plate_type": "Cool Plate"})
    assert answer == {"error": "Принтер печатает."}


@pytest.mark.parametrize("values", [{}, {"plate_type": ""}, {"plate_type": 5}, {"plate_type": "x" * 65}])
def test_plateref_rejects_a_bad_plate_type(mc, values):
    answer = mc.bambu.chat_tab_action(OWNER, "plateref", values)
    assert answer == {"error": "Не понял, какая пластина."} and mc.client.posts == []


def test_plateref_is_owner_only(mc):
    assert mc.bambu.chat_tab_action(MEMBER, "plateref", {"plate_type": "Cool Plate"}) == {"error": "Только для владельца."}
