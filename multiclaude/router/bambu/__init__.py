"""The bambu add-in in multiclaude's router: the Print tab of the chat Mini App, owner only.

Installed by bambu-mcp's multiclaude/install.sh as multiclaude.addons.bambu. The chat add-in asks
for these hooks by name, and without it none is ever called. The tab's data comes only through the
chat's signed feed (addon_state). The token and the service's address stay in this process.

Starting, resuming and stopping a print are never requests to bambu-service: they are presses on
the buttons the service itself sent to Telegram, made through service-notify's press_from_app
(design 2026-11-28, section 6.3).
"""
import importlib
import json
import os
import re
import tempfile
import threading
import time

from . import client

TAB = {"id": "print", "title": "Печать", "module": "print.js"}
ADDON = "bambu"
SERVICE = "bambu"  # the service's name in service-notify
DOWN_ERROR = "Сервис принтера не отвечает."
OWNER_ONLY = "Только для владельца."
FILES_KEPT = 10  # pictures the state names, newest first
FILES = {  # action -> (what the tab shows when the picture is there)
    "camera": "Снимок готов.",
    "plate": "Картинка стола готова.",
    "model": "Модель готова.",
    "modelpng": "Картинка модели готова.",
    "toolpath": "Траектории готовы.",  # a sliced job's toolpaths (spec 18.4)
}
MODEL_ID_RE = re.compile(r"[sp]-[0-9a-f]{16}|j-[1-9][0-9]{0,9}")
CATALOG_ID_RE = re.compile(r"[sp]-[0-9a-f]{16}")  # build and job take only server and PC models
FLOW = ("build", "job", "slice", "evaluate", "variant")  # from a model to a print (design 14.7)
THUMB_RE = re.compile(r"plate:([1-9][0-9]{0,9}):([1-9][0-9]{0,2})")  # a job's plate picture (design 15.4)
MODEL_THUMB_RE = re.compile(r"model:([sp]-[0-9a-f]{16})")  # a catalog model's picture (design 15.7)
THUMBS_ASKED = 12  # names in one request
THUMBS_KEPT = 60
THUMB_FRESH_S = 24 * 3600  # the relay keeps a file a day
THUMB_STALE_S = THUMB_FRESH_S - 3600  # shown no longer than this: the page asks again before the relay drops it
THUMB_RETRY_S = 3600  # a picture the service has not: asked again after this
NO_FILES = "Файлы недоступны: relay не принял картинку."
# The owner's logo for the tab's header: private, so a file on this machine beside miniapp.json, never in
# the repo or relay-public. Put for the page like a camera frame, shown when present (plan 2026-12-03-print-tab-visual).
LOGO = client.CONFIG.parent / "tab-logo.png"
LOGO_MAX = 200 * 1024
LOGO_TYPES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))
CAMERA_EVERY = 60  # seconds between frames while printing with the page open (design 15.6)
CAMERA_STATES = ("RUNNING", "PAUSE")
FAST_FOR = 60  # seconds of quick reads after an action: its outcome shows soon, not at the next idle read
STALE_BUTTON = "Эта кнопка уже неактуальна, обнови вкладку."
PRESS_REFUSALS = {"answered": "Уже нажато.", "expired": "Кнопка истекла, нажми «Печать» снова."}
POSTS = {  # action -> (path, what the tab shows when the service took it)
    "pause": ("/v1/pause", "Пауза отправлена."),
    "stop": ("/v1/request-stop", "Подтверди остановку: кнопки появятся здесь и в Telegram."),
    "snapshot": ("/v1/snapshot-to-telegram", "Снимок придёт в Telegram."),
    "prepare": ("/v1/prepare", "Готовлю печать. Подтверждение появится здесь и в Telegram."),
    # the empty-plate check's reference (plan 2026-12-04-plate-check): a fresh frame of the empty bed
    "plateref": ("/v1/plate-reference", "Пустой стол запомнен. Следующая проверка сравнит с ним."),
    # shop prices (plan 2026-12-05-prices): {link_id} comes from the checked values
    "pricelink": ("/v1/price-links", "Ссылка добавлена"),
    "pricelinkdel": ("/v1/price-links/{link_id}/remove", "Ссылка удалена"),
    "pricecheck": ("/v1/price-links/{link_id}/check", "Цена обновлена"),
    "priceset": ("/v1/price-links/{link_id}/price", "Цена записана"),
}
PLATE_TYPE_MAX = 64
PRICE_POSTS = ("pricelink", "pricelinkdel", "pricecheck", "priceset")
PRICE_CHECKING = "Проверяю цену, результат появится через минуту"  # the service answered 202: the check goes on
PRICE_CHECK_FAILED = {  # a finished check that read no price: its status -> what the tab shows
    "blocked": "Магазин блокирует проверку, введи цену вручную",
    "no_price": "Цену на странице найти не удалось",
    "error": "Цену прочитать не удалось",
}
URL_MAX = 2000
NET_G_MAX = 10000
PRICE_UAH_MAX = 100000

_people = {}  # person -> _Person, the owner's only in practice
_lock = threading.Lock()


class _Person:
    def __init__(self):
        self.snapshot = None   # the last good snapshot
        self.last_ok = None    # when it was read
        self.down = None       # why the last read failed, None when it didn't
        self.state = None      # the state last put on the page
        self.due = 0.0         # when to read again
        self.reading = False
        self.dirty = False     # an action came during a read: read again as soon as it ends
        self.fast_until = 0.0  # read every POLL_ACTIVE seconds until then
        self.files = []        # [{"name", "key", "at"}], pictures put for the page, newest first
        self.built = {}        # model id -> built_at from the tab's last catalog read: never pushed
        self.thumbs = {}       # name -> {"key", "at"} or {"failed": at}, small pictures, insertion order = age
        self.framing = False   # a camera frame is being fetched
        self.framed = {}       # message id of a start confirmation -> when its frame was last asked
        self.lock = threading.RLock()  # files and the state put on the page: one writer at a time
        self.camera_tried = 0.0  # when the camera was last asked while printing
        self.logo = None       # {"key", "at", "stamp"}: the logo put for the page, stamp = the file's (mtime, size)
        self.logo_bad = None   # the stamp of a logo file already logged as unusable


def make_client():
    """The service's client from the file setup writes, None when it's missing (the tests replace this)."""
    config = client.load_config()
    return client.AppClient(*config) if config else None


def is_owner(user):
    return (getattr(user, "entry", None) or {}).get("role") == "owner"


def chat_tabs(user):
    return [dict(TAB)] if is_owner(user) else []


def chat_backfill(user):
    person = _people.get(user.name)
    if not is_owner(user) or person is None or person.state is None:
        return []
    return [_event(person.state)]


def on_tick(desk, now):
    """While the owner's page is open, read the service's snapshot when due, in the background."""
    chat = _chat()
    if chat is None:
        return
    for user in list(desk.users.values()):
        if not is_owner(user) or not chat.is_open(user):
            continue
        with _lock:
            person = _people.setdefault(user.name, _Person())
            if now < person.due or person.reading:
                continue
            person.reading = True
        threading.Thread(target=_read, args=(chat, user, person), name="bambu-tab-read", daemon=True).start()


def reading():
    """Whether a read is running (for the tests)."""
    return any(p.reading for p in _people.values())


def chat_tab_action(user, action, values):
    """A request from the Print tab: {"text"} or {"error"}, and {"data"} for the page, within the client's timeout.
    The chat host passes only these three keys on to the page: anything else for it goes into data."""
    if not is_owner(user):
        return {"error": OWNER_ONLY}
    values = values if isinstance(values, dict) else {}
    try:
        if action == "confirm":
            answer = _confirm(user, values)
        elif action == "capabilities":
            service = _service()
            answer = {"text": json.dumps(service.capabilities(), ensure_ascii=False)}
        elif action in POSTS:
            answer = _post(action, values)
        elif action in FILES:
            answer = _file(user, action, values)
        elif action == "view":
            return _view(user, values)  # a read: nothing about the printer changed, no quick reads after it
        elif action == "spools":
            return _spool_action(user, action, values)  # a read as well
        elif action in SPOOL_ACTIONS:
            answer = _spool_action(user, action, values)
        elif action in ("dry", "drystop"):
            answer = _dry(action, values)
        elif action in FLOW:
            answer = _flow(user, action, values)
        elif action == "thumbs":
            return _thumbs(user, values)  # no quick reads after it: nothing about the printer changed
        else:
            return {"error": f"Вкладка попросила {action!r}, такого действия нет."}
    except client.ServiceDown:
        return {"error": DOWN_ERROR}
    if "text" in answer:
        _read_soon(user)
    return answer


def _post(action, values):
    path, done = POSTS[action]
    body = None
    if action == "prepare":
        job_id, plate = _number(values.get("job_id")), _number(values.get("plate"))
        if job_id is None or plate is None:
            return {"error": "Не понял, какое задание и какой стол."}
        body = {"job_id": job_id, "plate": plate}
    elif action == "plateref":
        plate_type = values.get("plate_type")
        if not isinstance(plate_type, str) or not 1 <= len(plate_type) <= PLATE_TYPE_MAX:
            return {"error": "Не понял, какая пластина."}
        body = {"plate_type": plate_type}
    elif action in PRICE_POSTS:
        checked = _price_body(action, values)
        if "error" in checked:
            return checked
        path, body = path.replace("{link_id}", str(checked.pop("link_id", ""))), checked["body"]
    status, answer = _service().post(path, body)
    if action in PRICE_POSTS and status in (200, 202):
        text = done
        if action == "pricecheck":
            check = answer.get("check") if isinstance(answer.get("check"), dict) else {}
            if status == 202:
                text = PRICE_CHECKING
            elif check.get("status") != "ok":
                text = PRICE_CHECK_FAILED.get(check.get("status"), PRICE_CHECK_FAILED["error"])
        return {"text": text, "data": answer}
    if status in (200, 202):
        return {"text": done}
    return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}


def _bool(value):
    """True, False, or None when the tab's value is neither."""
    if isinstance(value, bool):
        return value
    return BOOLS.get(value) if isinstance(value, str) else None


def _price_body(action, values):
    """The checked values of a price action: {"body", "link_id"?} or {"error"}. The service checks again."""
    if action == "pricelink":
        url = values.get("url")
        if (not isinstance(url, str) or not url.startswith("https://") or len(url) > URL_MAX
                or any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7f for c in url)):
            return {"error": "Не понял ссылку: нужна ссылка https:// не длиннее 2000 символов."}
        line_id = values.get("line_id")
        if not isinstance(line_id, str) or not SLUG_RE.fullmatch(line_id):
            return {"error": "Не понял, какая линейка."}
        body = {"line_id": line_id, "url": url}
        colour = values.get("colour_slug")
        if colour not in (None, ""):
            if not isinstance(colour, str) or not SLUG_RE.fullmatch(colour):
                return {"error": "Не понял цвет."}
            body["colour_slug"] = colour
        if values.get("net_g") not in (None, ""):
            net_g = _number(values.get("net_g"))
            if net_g is None or net_g > NET_G_MAX:
                return {"error": f"Не понял граммы: целое число от 1 до {NET_G_MAX}."}
            body["net_g"] = net_g
        if values.get("manual") not in (None, ""):
            manual = _bool(values.get("manual"))
            if manual is None:
                return {"error": "Не понял, только ли вручную."}
            body["manual"] = manual
        return {"body": body}
    raw = values.get("link_id")
    link_id = _view_value("int", str(raw) if type(raw) is int else raw)
    if link_id is None:
        return {"error": "Не понял, какая ссылка."}
    if action != "priceset":
        return {"body": None, "link_id": link_id}
    price = _float(values.get("price_uah"))
    if price is None or not 1 <= price <= PRICE_UAH_MAX:
        return {"error": f"Не понял цену: число от 1 до {PRICE_UAH_MAX}."}
    body = {"price_uah": price}
    if values.get("in_stock") not in (None, ""):
        in_stock = _bool(values.get("in_stock"))
        if in_stock is None:
            return {"error": "Не понял, есть ли в наличии."}
        body["in_stock"] = in_stock
    return {"body": body, "link_id": link_id}


def _file(user, action, values):
    """A picture from the service, streamed through a temp file to the relay for this person's page.
    Its key goes into the tab's state, the page fetches it with api.file."""
    if action == "camera":
        name, path = "camera", "/v1/camera.jpg"
    elif action in ("model", "modelpng"):
        model = str(values.get("id") or "")
        if not MODEL_ID_RE.fullmatch(model):
            return {"error": "Не понял, какая это модель."}
        kind = "preview.bin" if action == "model" else "png"
        name, path = f"{action}:{model}", f"/v1/models/{model}/{kind}"
    elif action == "toolpath" and "print_id" in values:  # a print started elsewhere, by its journal id
        print_id = _number(values.get("print_id"))
        if print_id is None:
            return {"error": "Не понял, какая печать."}
        name, path = f"toolpath:p{print_id}", f"/v1/prints/{print_id}/toolpath.bin"
    elif action == "toolpath":
        job_id = _number(values.get("job_id"))
        if job_id is None:
            return {"error": "Не понял, какое задание."}
        name, path = f"toolpath:{job_id}", f"/v1/jobs/{job_id}/toolpath.bin"
    else:
        job_id, plate = _number(values.get("job_id")), _number(values.get("plate"))
        if job_id is None or plate is None:
            return {"error": "Не понял, какое задание и какой стол."}
        name, path = f"plate:{job_id}:{plate}", f"/v1/jobs/{job_id}/plates/{plate}.png"
    fd, temp = tempfile.mkstemp(prefix="bambu-tab-")
    os.close(fd)
    try:
        try:
            content_type = _service().get_file(path, temp)
        except client.FileRefused as e:
            return {"error": str(e)}
        key = _chat_module().put_file(user, ADDON, temp, content_type)
    finally:
        try:
            os.unlink(temp)
        except OSError:
            pass
    if key is None:
        return {"error": NO_FILES}
    person = _people.setdefault(user.name, _Person())
    with person.lock:
        _keep_files(person, [name], key)
        _put_state(user, person)
    return {"text": FILES[action]}


def _keep_files(person, names, key, **extra):
    now = time.time()
    person.files = [*({"name": name, "key": key, "at": now, **extra} for name in names),
                    *[f for f in person.files if f["name"] not in names]][:FILES_KEPT]


def framing():
    """Whether a camera frame is being fetched (for the tests)."""
    return any(p.framing for p in _people.values())


def _frames_due(person, snapshot, now):
    """The names a camera frame is wanted for now: each new start confirmation once, and the camera
    once a minute while printing or paused. Called only while the page is open."""
    if not isinstance(snapshot, dict):
        return []
    starts = {str(p.get("message_id")) for p in snapshot.get("pending") or []
              if isinstance(p, dict) and p.get("kind") == "start" and str(p.get("message_id") or "").isdigit()}
    person.framed = {m: at for m, at in person.framed.items() if m in starts}  # gone confirmations are forgotten
    kept = {f["name"] for f in person.files}
    # a frame refused (camera busy) or pushed out by newer pictures is asked again, at most once a minute
    names = [f"confirm:{m}" for m in sorted(starts)
             if f"confirm:{m}" not in kept and now - person.framed.get(m, float("-inf")) >= CAMERA_EVERY]
    for name in names:
        person.framed[name.split(":", 1)[1]] = now
    state = (snapshot.get("status") or {}).get("gcode_state") if isinstance(snapshot.get("status"), dict) else None
    if state in CAMERA_STATES and now - person.camera_tried >= CAMERA_EVERY:
        shown = next((f["at"] for f in person.files if f["name"] == "camera"), 0.0)
        if now - shown >= CAMERA_EVERY:
            names.append("camera")
    if "camera" in names:
        person.camera_tried = now
    return names


def _judged(snapshot):
    """Message ids of start questions whose plate verdict has a frame the service kept (the tab shows that one)."""
    out = set()
    for p in (snapshot or {}).get("pending") or [] if isinstance(snapshot, dict) else []:
        check = ((p.get("facts") or {}).get("plate_check") or {}) if isinstance(p, dict) else {}
        if isinstance(check, dict) and check.get("frame") is True:
            out.add(str(p.get("message_id")))
    return out


def _fetch_frame(user, person, names, judged=frozenset()):
    """The frame each start question's plate verdict was made on, else one camera frame put once, its key
    under every other wanted name. A busy camera or a missing verdict frame is skipped quietly."""
    try:
        taken = []
        for name in names:
            message = name.split(":", 1)[1] if name.startswith("confirm:") else None
            if message in judged and _put_frame(user, person, f"/v1/plate-frame/{message}.jpg", [name], checked=True):
                taken.append(name)
        names = [n for n in names if n not in taken]
        if names:
            _put_frame(user, person, "/v1/camera.jpg", names)
    finally:
        person.framing = False


def _put_frame(user, person, path, names, **extra):
    """One picture from the service put for the page under ``names``: whether it was put."""
    fd, temp = tempfile.mkstemp(prefix="bambu-frame-")
    os.close(fd)
    try:
        try:
            content_type = _service().get_file(path, temp)
            key = _chat_module().put_file(user, ADDON, temp, content_type)
        except client.FileRefused:
            key = None
        except Exception as e:  # noqa: BLE001 - a background frame: logged, tried at the next minute
            key = None
            _log(f"bambu: a camera frame failed: {e!r}")
        if key:
            with person.lock:
                _keep_files(person, names, key, **extra)
                _put_state(user, person)
        return bool(key)
    finally:
        try:
            os.unlink(temp)
        except OSError:
            pass


_thumbing = [0]  # thumbs fetches started and not finished


def thumbing():
    return _thumbing[0] > 0


def _thumbs(user, values):
    """Small pictures for rows on the page: fetched and put in the background, their keys in the
    state's thumbs. Answers at once (a dozen pictures would outlast a tab action)."""
    names = [n for n in str(values.get("names") or "").split(",") if n]
    if not names or len(names) > THUMBS_ASKED or not all(THUMB_RE.fullmatch(n) or MODEL_THUMB_RE.fullmatch(n) for n in names):
        return {"error": "Не понял, какие картинки нужны."}
    person = _people.setdefault(user.name, _Person())
    now = time.time()
    wanted = []
    for name in dict.fromkeys(names):
        kept = person.thumbs.get(name) or {}
        if kept.get("key") and now - kept["at"] < THUMB_STALE_S:
            continue
        if kept.get("failed") and now - kept["failed"] < THUMB_RETRY_S:
            continue
        wanted.append(name)
    if wanted:
        with _lock:
            _thumbing[0] += 1
        threading.Thread(target=_fetch_thumbs, args=(user, person, wanted), daemon=True).start()
    return {"text": f"Картинок: {len(wanted)}."}


def _fetch_thumbs(user, person, names):
    try:
        with _thumb_lock:
            for name in names:
                fd, temp = tempfile.mkstemp(prefix="bambu-thumb-")
                os.close(fd)
                try:
                    content_type = _service().get_file(_thumb_path(name), temp)
                    key = _chat_module().put_file(user, ADDON, temp, content_type)
                except Exception as e:  # noqa: BLE001 - one picture failing leaves the others
                    if not isinstance(e, client.FileRefused):
                        _log(f"bambu: a thumbnail failed: {e!r}")
                    key = None
                finally:
                    try:
                        os.unlink(temp)
                    except OSError:
                        pass
                thumbs = dict(person.thumbs)  # a new dict swapped in whole: _state reads the old one meanwhile
                thumbs.pop(name, None)
                thumbs[name] = {"key": key, "at": time.time()} if key else {"failed": time.time()}
                if name.startswith("model:"):  # the build it shows, compared as a value: the PC's clock is not ours
                    thumbs[name]["built"] = _built_at(person, name[6:])
                while len(thumbs) > THUMBS_KEPT:
                    thumbs.pop(next(iter(thumbs)))
                person.thumbs = thumbs
            _put_state(user, person)
    finally:
        with _lock:
            _thumbing[0] -= 1


_thumb_lock = threading.Lock()


def _thumb_path(name):
    model = MODEL_THUMB_RE.fullmatch(name)
    if model:
        return f"/v1/models/{model.group(1)}/png"
    job, plate = THUMB_RE.fullmatch(name).groups()
    return f"/v1/jobs/{job}/plates/{plate}.png"


def _built_at(person, model_id):
    return person.built.get(model_id)


def _drop_rebuilt_thumbs(person, built):
    """A model built again since its picture was asked (or found missing) shows a new one: the old entry goes.
    built: model id -> built_at, as the catalog read just listed them."""
    stale = [name for name, kept in person.thumbs.items() if name.startswith("model:") and name[6:] in built
             and kept.get("built") != built[name[6:]]]
    if stale:
        person.thumbs = {name: kept for name, kept in person.thumbs.items() if name not in stale}


def _drop_unsliced_thumbs(person, snapshot):
    """A job re-sliced (or failed) shows a new plate: its old pictures go, the page asks again."""
    gone = {str(j.get("id")) for j in (snapshot or {}).get("jobs") or [] if isinstance(j, dict) and j.get("status") != "sliced"}

    def dropped(name):
        return name.startswith("plate:") and name.split(":")[1] in gone
    if gone and any(dropped(name) for name in person.thumbs):
        person.thumbs = {name: kept for name, kept in person.thumbs.items() if not dropped(name)}


def _flow(user, action, values):
    """Build a PC model, make a job, slice, evaluate or choose a variant: the service answers at once,
    the progress comes with the next reads."""
    if action in ("build", "job"):
        model = str(values.get("model") or "")
        if not CATALOG_ID_RE.fullmatch(model):
            return {"error": "Не понял, какая это модель."}
        status, answer = _service().post(f"/v1/models/{model}/{action}")
        if status == 200 and action == "job" and isinstance(answer.get("job_id"), int):
            return {"text": f"Задание j{answer['job_id']} создано."}
        if status in (200, 202):
            return {"text": "Собираю на ПК…" if action == "build" else "Создаю задание, ПК просыпается…"}
        return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
    job_id = _number(values.get("job_id"))
    if job_id is None:
        return {"error": "Не понял, какое задание."}
    if action == "variant":
        n = _number(values.get("n"))
        if n is None:
            return {"error": "Не понял, какой вариант."}
        body, done = {"n": n}, f"Вариант {n} выбран, нарезаю…"
    else:
        body = _choice(user, values)
        if body is None:
            return {"error": "Не понял слот или цель."}
        done = "Нарезаю…" if action == "slice" else "Подбираю варианты…"
    status, answer = _service().post(f"/v1/jobs/{job_id}/{action}", body)
    if status in (200, 202):
        return {"text": done}
    return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}


def _choice(user, values):
    """{slot?, goal?} from the tab's strings: an empty one is "not chosen". The goal must be one the
    last snapshot listed. None when either is odd."""
    body = {}
    slot, goal = values.get("slot"), values.get("goal")
    if slot not in (None, ""):
        number = _number(slot, minimum=0)
        if number is None:
            return None
        body["slot"] = number
    if goal not in (None, ""):
        person = _people.get(user.name)
        goals = ((person.snapshot or {}).get("goals") or []) if person else []
        if not any(isinstance(g, dict) and g.get("key") == goal for g in goals):
            return None
        body["goal"] = goal
    return body


def _remember_builds(user, data):
    """After the tab read the catalog: keep each model's build time (for its thumbnail, never pushed) and drop
    the pictures of models built again since. The page sees a dropped picture by the next push, put now."""
    listed = data.get("models") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        return
    person = _people.setdefault(user.name, _Person())
    built = {m.get("id"): m.get("built_at") for m in listed if isinstance(m, dict)}
    before = person.thumbs
    person.built = built
    _drop_rebuilt_thumbs(person, built)
    if person.thumbs is not before:
        _put_state(user, person)


def _put_state(user, person):
    """Put the person's state on the page now (after a picture), as a read would."""
    chat = _chat()
    if chat is None:
        return
    with person.lock:
        state = _state(person)
        if chat.feed_add(user, _event(state)):
            person.state = state


def _state(person):
    state = client.tab_state(person.snapshot, person.last_ok, time.time(), person.down)
    state["files"] = list(person.files)
    if person.logo:
        state["logo"] = {"key": person.logo["key"], "at": person.logo["at"]}
    fresh = time.time() - THUMB_STALE_S
    thumbs = {name: kept for name, kept in list(person.thumbs.items()) if kept.get("key") and kept["at"] > fresh}
    state["thumbs"] = thumbs
    if _size(state) > client.STATE_MAX and state.get("snapshot"):  # the chat takes a state up to 64 KB
        state.update(client.tab_state(_trimmed(state["snapshot"], state), person.last_ok, time.time(), person.down),
                     files=state["files"], thumbs=thumbs)
    while thumbs and _size(state) > client.STATE_MAX:  # the thumbnails give way last
        thumbs.pop(next(iter(thumbs)))
    return state


SPOOL_ACTIONS = ("spools", "spool", "weigh", "slot", "slotsend")
VIEWS = {  # name -> (the service's path, {value: type}): what the page may read, and with which values
    "spools": ("/v1/spools", {"all": "bool"}),
    "spool": ("/v1/spools/{id}", {"id": "int"}),
    "lines": ("/v1/catalogue/lines", {}),
    "line": ("/v1/catalogue/lines/{id}", {"id": "slug"}),
    "calibrations": ("/v1/catalogue/lines/{id}/calibrations", {"id": "slug"}),  # a line's history (tab step 7)
    "models": ("/v1/models", {}),  # the 3D catalog, newest first, capped by the service (print tab v2 step 5)
    "prices": ("/v1/prices", {"line_id": "slug", "colour_slug": "slug", "spool_id": "int"}),  # a line's shop links (plan 2026-12-05-prices)
}
VIEW_REQUIRED = {"prices": ("line_id",)}  # values a view needs that are not in its path
VIEW_OPTIONAL_EMPTY = {"prices"}  # views where an empty value means "not given" (a spool without a colour)
SLUG_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
INT_RE = re.compile(r"[0-9]{1,10}")
INT_MAX = 10**9
BOOLS = {"1": True, "true": True, "0": False, "false": False}
BAD_VIEW = "Не понял, что показать."


def _view_value(kind, value):
    """The value of a view parameter as it goes into the path, or None when it isn't of that type."""
    if kind == "bool":
        if isinstance(value, bool):
            return value
        return BOOLS.get(value) if isinstance(value, str) else None
    if not isinstance(value, str):
        return None
    if kind == "int":
        return str(int(value)) if INT_RE.fullmatch(value) and 1 <= int(value) <= INT_MAX else None
    return value if SLUG_RE.fullmatch(value) else None


def _view(user, values):
    """A read for the page: the answer of one of the VIEWS' paths. Checked before any call:
    an unknown name, a value the view doesn't declare or one of the wrong type is refused."""
    name = values.get("name")
    view = VIEWS.get(name) if isinstance(name, str) else None
    if view is None:
        return {"error": BAD_VIEW}
    template, declared = view
    given = {k: v for k, v in values.items() if k != "name"}
    if name in VIEW_OPTIONAL_EMPTY:
        given = {k: v for k, v in given.items() if v != ""}
    if not set(given) <= set(declared) or not set(VIEW_REQUIRED.get(name, ())) <= set(given):
        return {"error": BAD_VIEW}
    path, query = template, ""
    for key, kind in declared.items():
        if key not in given:
            if "{" + key + "}" in template:
                return {"error": BAD_VIEW}
            continue
        value = _view_value(kind, given[key])
        if value is None:
            return {"error": BAD_VIEW}
        if kind == "bool":
            query = f"?{key}=1" if value else ""
        elif "{" + key + "}" in template:
            path = path.replace("{" + key + "}", value)
        else:  # a slug or a number: nothing to encode
            query += ("&" if query else "?") + f"{key}={value}"
    data = _service().get_json(path + query)
    if name == "models":
        _remember_builds(user, data)
    return {"text": "ok", "data": data}


def _dry(action, values):
    """Start or stop drying an AMS unit (design 17.5). The tab counts units from 1."""
    unit = _number(values.get("unit"))
    if unit is None:
        return {"error": "Не понял, какой AMS."}
    if action == "drystop":
        status, answer = _service().post(f"/v1/ams/{unit}/dry-stop")
        if status == 200:
            return {"text": f"Сушка AMS {unit} остановлена."}
        return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
    body = {}
    for key in ("temp", "hours"):
        if values.get(key) in (None, ""):
            continue
        number = _number(values.get(key))
        if number is None:
            return {"error": "Не понял температуру или время."}
        body[key] = number
    status, answer = _service().post(f"/v1/ams/{unit}/dry", body)
    if status in (200, 202):
        return {"text": f"Сушка AMS {unit} запускается…"}
    return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
SPOOL_TEXT = ("brand", "material", "color_name", "color_hex")
SPOOL_NUMBERS = ("price", "net_g", "remaining_g")
# The knowledge-base fields of an edit (print tab v2, step 3). The service checks them (spool_edit, shared with
# MCP update_spool), the router only converts: an empty string is "not given", clearing goes through "clear".
SPOOL_KB_TEXT = ("line_id", "spool_kind", "batch", "colour_slug", "seller", "bought_on")
SPOOL_KB_NUMBERS = ("low_stock_g",)
# A copy of bambu_mcp.spool_edit.CLEARABLE (the router never imports bambu_mcp, a test keeps them equal).
CLEARABLE = ("line_id", "spool_kind", "batch", "colour_slug", "seller", "bought_on", "low_stock_g")


def _clear_names(raw):
    """The names of a "clear" value: the chat host passes the page's values as strings only, so the page sends
    them comma-separated ("line_id,spool_kind"). (names without blanks or repeats, None), or (None, the
    Russian error) when a name is not one the service can clear."""
    if not isinstance(raw, str):
        return None, "Не понял, какие поля очистить."
    names = []
    for name in (part.strip() for part in raw.split(",")):
        if not name or name in names:
            continue
        if name not in CLEARABLE:
            return None, f"Нельзя очистить поле {name}."
        names.append(name)
    return names, None


def _spool_action(user, action, values):
    """The Склад page and the slot strip (design 16.6): read the inventory, add or change a spool,
    put a spool into a slot or empty it, send a slot to the printer. Writes answer with the fresh inventory."""
    if action == "spools":
        listed = _service().get_json("/v1/spools?all=1" if values.get("all") in ("1", True) else "/v1/spools")
        return {"text": f"Катушек: {len(listed.get('spools') or [])}.", "data": listed}
    if action == "spool":
        spool_id = None
        if values.get("id") not in (None, ""):
            spool_id = _number(values.get("id"))
            if spool_id is None:
                return {"error": "Не понял, какая катушка."}
        body = {k: str(values[k]).strip() for k in SPOOL_TEXT if values.get(k) not in (None, "")}
        for key in SPOOL_NUMBERS:
            if values.get(key) in (None, ""):
                continue
            number = _float(values[key])
            if number is None:
                return {"error": "Не понял число: цена и граммы пишутся цифрами."}
            body[key] = number
        body.update({k: str(values[k]).strip() for k in SPOOL_KB_TEXT if values.get(k) not in (None, "")})
        for key in SPOOL_KB_NUMBERS:
            if values.get(key) in (None, ""):
                continue
            number = _float(values[key])
            if number is None:
                return {"error": "Не понял порог «мало»: пиши граммы цифрами."}
            body[key] = number
        if values.get("clear") not in (None, ""):
            names, refused = _clear_names(values["clear"])
            if refused:
                return {"error": refused}
            if names:
                body["clear"] = names
        if spool_id is None and values.get("key") not in (None, ""):
            body["key"] = str(values["key"])  # the sheet's own: a repeated add is one spool
        if values.get("active") not in (None, ""):
            body["active"] = values["active"] in ("1", True)
        status, answer = _service().post(f"/v1/spools/{spool_id}" if spool_id else "/v1/spools", body)
        if status != 200:
            return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
        number = answer.get("id", spool_id)
        text = f"Катушка №{number} сохранена." if spool_id else f"Катушка №{number} добавлена. Напиши №{number} на катушке."
        return {"text": text, **_spool_data(number)}
    if action == "weigh":
        spool_id = _number(values.get("id"))
        gross = _float(values.get("gross_g"))
        if spool_id is None:
            return {"error": "Не понял, какая катушка."}
        if gross is None:
            return {"error": "Не понял вес: пиши граммы цифрами."}
        status, answer = _service().post(f"/v1/spools/{spool_id}/weigh", {"gross_g": gross})
        if status != 200:
            return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
        weighed = {"spool": answer.get("spool") or {}, "warn": bool(answer.get("warn")), "note": str(answer.get("note") or "")}
        listed = _spool_data(spool_id).get("data", {})
        return {"text": f"Катушка №{spool_id} взвешена.", "data": {**listed, "weigh": weighed}}
    slot = _number(values.get("slot"), minimum=0)
    if slot is None:
        return {"error": "Не понял, какой слот."}
    name = "Внешняя катушка" if slot == 0 else f"Слот {slot}"
    if action == "slotsend":
        status, answer = _service().post(f"/v1/slots/{slot}/send")
        if status != 200:
            return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
        return {"text": "Отправил на принтер."}
    spool_id = None
    if values.get("spool_id") not in (None, ""):
        spool_id = _number(values.get("spool_id"))
        if spool_id is None:
            return {"error": "Не понял, какая катушка."}
    status, answer = _service().post(f"/v1/slots/{slot}", {"spool_id": spool_id})
    if status != 200:
        return {"error": str(answer.get("error") or f"Сервис ответил {status}.")}
    if spool_id is None:
        return {"text": f"{name} пуст." if slot else "Внешняя катушка снята."}
    if answer.get("sent"):
        text = f"{name}: №{spool_id}, отправил на принтер."
    else:
        text = " ".join(filter(None, [f"{name}: №{spool_id} сохранена.", answer.get("why")]))
    raw = answer.get("tips")
    tips = [t for t in raw if isinstance(t, str)] if isinstance(raw, list) else []
    return {"text": text, "data": {"tips": tips}} if tips else {"text": text}


def _spool_data(spool_id):
    """After a write: {"data": {"spool", "spools"}} (design 2): "spools" is the fresh list, retired spools
    included, "spool" the spool's card (GET /v1/spools/{id}: the spool, print_as, line, weighings), None when
    the card can't be read. A failed list read gives {}: the write went through, the page asks again."""
    try:
        listed = _service().get_json("/v1/spools?all=1")
    except client.ServiceDown:
        return {}
    card = None
    if spool_id is not None:
        try:
            card = _service().get_json(f"/v1/spools/{spool_id}")
        except client.ServiceDown:
            card = None
    if not isinstance(card, dict) or not isinstance(card.get("spool"), dict):
        card = None
    return {"data": {"spool": card, "spools": listed}}


def _float(value):
    """A non-negative number from the tab's text ("640,5" too), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
    else:
        try:
            number = float(str(value).strip().replace(",", ".").replace(" ", ""))
        except ValueError:
            return None
    return number if number == number and 0 <= number < 1e9 else None


def _size(state):
    return len(json.dumps(state, ensure_ascii=False).encode())


def _trimmed(snapshot, state):
    """The snapshot cut so that it fits beside the state's files and thumbnails."""
    extra = _size({"files": state["files"], "thumbs": state.get("thumbs", {}), "logo": state.get("logo")})
    cut = dict(snapshot)
    for key in ("history", "jobs"):
        items = list(cut.get(key) or [])
        while items and len(json.dumps(cut, ensure_ascii=False).encode()) + extra > client.STATE_MAX - 512:
            items.pop()
            cut[key] = items
    return cut


def _chat_module():
    return importlib.import_module("multiclaude.addons.chat")


def _button_now(user, message_id, index):
    """The text of a sent message's button as it is now, None without it. The service changes a print's
    first button between Pause and Resume, and the page may still show the other one."""
    from multiclaude.addons.service_notify import messages
    kept = messages.read_kept(str(user.chat_id), int(message_id)) or {}
    buttons = [b for row in kept.get("buttons") or [] for b in row]
    return buttons[index].get("text") if index < len(buttons) else None


def _confirm(user, values):
    """A press on a button of a message the last snapshot listed as pending, by its position. With
    "label", only while the button there still says that."""
    message_id, index = str(values.get("message_id") or ""), _number(values.get("index"), minimum=0)
    person = _people.get(user.name)
    pending = ((person.snapshot or {}).get("pending") or []) if person else []
    entry = next((p for p in pending if str(p.get("message_id")) == message_id), None)
    if entry is None or index is None or index >= len(entry.get("labels") or []) or not message_id.isdigit():
        return {"error": STALE_BUTTON}
    from multiclaude.addons.service_notify import taps
    label = values.get("label")
    if label not in (None, "") and _button_now(user, message_id, index) != label:
        return {"error": STALE_BUTTON}
    reason = taps.press_from_app(user, SERVICE, int(message_id), index, time.time())
    if reason is not None:
        return {"error": PRESS_REFUSALS.get(reason, f"Не получилось нажать: {reason}.")}
    return {"text": f"Нажато: {entry['labels'][index]}"}


def _read(chat, user, person):
    try:
        service = make_client()
        if service is None:
            raise client.ServiceDown("not configured")
        snapshot = service.snapshot()
        person.snapshot, person.last_ok, person.down = snapshot, time.time(), None
        _drop_unsliced_thumbs(person, snapshot)
    except client.ServiceDown as e:
        person.down = str(e)
    except Exception as e:  # noqa: BLE001 - a background read: logged, tried again later
        person.down = type(e).__name__
        _log(f"bambu: reading the printer's snapshot failed: {e!r}")
    _ensure_logo(user, person)
    try:
        now = time.time()
        every = client.POLL_ACTIVE if now < person.fast_until else client.poll_every(person.snapshot)
        again = 0.0 if person.dirty else now + every
        person.dirty = False
        with person.lock:  # built and put together: a frame put meanwhile is never overwritten by an older state
            state = _state(person)
            same = person.state is not None and {**person.state, "updated": 0} == {**state, "updated": 0}
            if not same:
                if chat.feed_add(user, _event(state)):
                    person.state = state
                else:
                    again = 0.0  # the page closed meanwhile: read again when it opens
        person.due = again
        if person.down is None and not person.framing and chat.is_open(user):
            names = _frames_due(person, person.snapshot, now)
            if names:
                person.framing = True
                threading.Thread(target=_fetch_frame, args=(user, person, names, _judged(person.snapshot)),
                                 name="bambu-tab-frame", daemon=True).start()
    finally:
        person.reading = False


def _logo_type(head):
    """The logo's content type from its first bytes: PNG, JPEG or WebP, None for anything else (SVG too)."""
    for magic, kind in LOGO_TYPES:
        if head.startswith(magic):
            return kind
    return "image/webp" if head[:4] == b"RIFF" and head[8:12] == b"WEBP" else None


def _ensure_logo(user, person):
    """Put the logo file for the page when it is new, changed or about to expire on the relay. A missing
    file clears it quietly, an unusable one is logged once. Never fails the read."""
    try:
        info = LOGO.stat()
    except OSError:
        person.logo = None
        return
    stamp = (info.st_mtime, info.st_size)
    kept = person.logo
    if kept and kept["stamp"] == stamp and time.time() - kept["at"] < THUMB_STALE_S:
        return
    try:
        if not LOGO.is_file() or info.st_size > LOGO_MAX:
            raise ValueError(f"not a file or over {LOGO_MAX} bytes")
        with open(LOGO, "rb") as f:
            kind = _logo_type(f.read(16))
        if kind is None:
            raise ValueError("not a PNG, JPEG or WebP")
        key = _chat_module().put_file(user, ADDON, str(LOGO), kind)
    except Exception as e:  # noqa: BLE001 - the logo is decoration: the tab works without it
        person.logo = None
        if person.logo_bad != stamp:
            person.logo_bad = stamp
            _log(f"bambu: the tab's logo is not used: {e!r}")
        return
    with person.lock:
        person.logo = {"key": key, "at": time.time(), "stamp": stamp} if key else None


def _read_soon(user):
    """After an action: read at once (or as soon as a running read ends), then quickly for a minute."""
    person = _people.get(user.name)
    if person is not None:
        person.fast_until = time.time() + FAST_FOR
        person.dirty = person.reading
        person.due = 0.0


def _event(state):
    return {"kind": "addon_state", "addon": ADDON, "state": state}


def _service():
    service = make_client()
    if service is None:
        raise client.ServiceDown("not configured")
    return service


def _number(value, minimum=1):
    """A whole number at least minimum from a tab's value (strings, as the relay passes them), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.strip().lstrip("-").isdigit():
        number = int(value.strip())
    else:
        return None
    return number if number >= minimum else None


def _chat():
    """The chat add-in's module while it's on, else None."""
    from multiclaude import addons
    if not addons.enabled("chat"):
        return None
    return importlib.import_module("multiclaude.addons.chat")


def _log(message):
    from multiclaude.log import log
    log(message)
