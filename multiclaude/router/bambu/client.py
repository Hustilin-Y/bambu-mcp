"""The Print tab's way to bambu-service: its /v1/ API with the app token, stdlib only.

Runs inside multiclaude's router (installed as multiclaude.addons.bambu), so it never imports
bambu_mcp. The token and the service's address stay on this machine: they are never in an
error, a log line or the tab's state.
"""
import json
import os
import stat
import time
import urllib.error
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".config" / "bambu" / "miniapp.json"  # {"url", "token"}, mode 600, written by setup
STATE_MAX = 60 * 1024  # the chat takes an add-in's state up to 64 KB
POLL_ACTIVE, POLL_IDLE = 5, 30  # seconds between reads while a print may change, and otherwise
DOWN_TEXT = "Сервис принтера не отвечает"
RESPONSE_MAX = 256 * 1024
FILE_TIMEOUT = 30  # a camera frame takes a few seconds


FILE_MAX = 8 * 1024 * 1024  # bytes of a file the relay takes
CHUNK = 64 * 1024


class ServiceDown(Exception):
    """bambu-service didn't answer usefully. The message names no address and no token."""


class FileRefused(Exception):
    """bambu-service answered a file request with a refusal it explains (status, its Russian error)."""

    def __init__(self, status, error):
        super().__init__(error)
        self.status = status


def load_config(path=CONFIG):
    """(url, token), or None when the file is missing, unreadable, malformed or (POSIX) open to others."""
    try:
        if os.name == "posix" and stat.S_IMODE(os.stat(path).st_mode) & 0o077:
            return None
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    url, token = (data.get("url"), data.get("token")) if isinstance(data, dict) else (None, None)
    if not (isinstance(url, str) and url.startswith("http") and isinstance(token, str) and token):
        return None
    return url.rstrip("/"), token


class AppClient:
    def __init__(self, url, token, timeout=5.0):
        self._url, self._token, self._timeout = url.rstrip("/"), token, timeout

    def snapshot(self):
        return self._get("/v1/snapshot")

    def models(self):
        """The 3D catalog: {"models": [...]}."""
        return self._get("/v1/models")

    def spools(self, all=False):
        """The spool inventory: {"spools", "materials", "defaults"} (retired ones too with all)."""
        return self._get("/v1/spools?all=1" if all else "/v1/spools")

    def capabilities(self):
        return self._get("/v1/capabilities")

    def post(self, path, body=None):
        """(HTTP status, JSON body) of a POST. ServiceDown on no answer or a 5xx."""
        data = json.dumps(body if body is not None else {}).encode()
        return self._call("POST", path, data)

    def get_file(self, path, dest):
        """Stream a GET's body into the file dest (at most FILE_MAX bytes): its content type.
        FileRefused for a 4xx with its error, ServiceDown when there is no answer, a 5xx or too much."""
        request = urllib.request.Request(self._url + path, method="GET")
        request.add_header("Authorization", f"Bearer {self._token}")
        try:
            response = urllib.request.urlopen(request, timeout=FILE_TIMEOUT)  # noqa: S310 - our own URL
        except urllib.error.HTTPError as e:
            try:
                error = json.loads(e.read(RESPONSE_MAX) or b"{}").get("error")
            except (ValueError, AttributeError, OSError):
                error = None
            if error and (e.code < 500 or e.code == 503):  # it said why (busy camera, no picture, a camera that didn't answer)
                raise FileRefused(e.code, str(error)) from None
            if e.code >= 500:
                raise ServiceDown(f"{path} answered {e.code}") from None
            raise FileRefused(e.code, f"Сервис ответил {e.code}.") from None
        except (OSError, ValueError) as e:
            raise ServiceDown(type(e).__name__) from None
        with response, open(dest, "wb") as out:
            total = 0
            while chunk := response.read(CHUNK):
                total += len(chunk)
                if total > FILE_MAX:
                    raise ServiceDown(f"{path} answered too much")
                out.write(chunk)
            return (response.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip()

    def _get(self, path):
        status, body = self._call("GET", path, None)
        if status != 200:
            raise ServiceDown(f"{path} answered {status}")
        return body

    def _call(self, method, path, data):
        request = urllib.request.Request(self._url + path, data=data, method=method)
        request.add_header("Authorization", f"Bearer {self._token}")
        request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310 - our own URL
                status, raw = response.status, response.read(RESPONSE_MAX + 1)
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read(RESPONSE_MAX + 1)
        except (OSError, ValueError) as e:
            raise ServiceDown(type(e).__name__) from None
        if status >= 500:
            raise ServiceDown(f"{path} answered {status}")
        if len(raw) > RESPONSE_MAX:
            raise ServiceDown(f"{path} answered too much")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            raise ServiceDown(f"{path} answered something that isn't JSON") from None
        return status, body if isinstance(body, dict) else {}


def tab_state(snapshot, last_ok, now, down):
    """The tab's state: the last good snapshot, when it was read, and a line when the last read failed.
    Cut to STATE_MAX by dropping history, then jobs from the oldest."""
    line = None
    if down is not None:
        line = DOWN_TEXT if last_ok is None else f"{DOWN_TEXT}, данные на {time.strftime('%H:%M', time.localtime(last_ok))}"
    state = {"snapshot": snapshot, "updated": last_ok, "down": line}
    if snapshot is None:
        return state
    snapshot = dict(snapshot)
    state["snapshot"] = snapshot

    def size():
        return len(json.dumps(state, ensure_ascii=False).encode())

    for key in ("history", "jobs"):
        if size() <= STATE_MAX:
            break
        items = list(snapshot.get(key) or [])
        while items and size() > STATE_MAX:
            items.pop()
            snapshot[key] = items
    return state


def poll_every(snapshot):
    """Seconds until the next read: short while the printer is in a state its profile can stop, and
    while a build, a job creation, a slice or the tab's prepare runs (design 14.7, 15.6)."""
    try:
        active = snapshot["status"]["gcode_state"] in snapshot["printer"]["stoppable_states"]
    except (KeyError, TypeError):
        return POLL_IDLE
    if not active and isinstance(snapshot, dict):
        tasks = snapshot.get("tasks") if isinstance(snapshot.get("tasks"), dict) else {}
        jobs = snapshot.get("jobs") if isinstance(snapshot.get("jobs"), list) else []
        active = (bool(snapshot.get("preparing"))  # the confirmation shows soon after it goes out
                  or any(isinstance(t, dict) and t.get("state") == "running" for t in tasks.values())
                  or any(isinstance(j, dict) and j.get("status") == "slicing" for j in jobs)
                  or any(isinstance(a, dict) and a.get("starting") for a in snapshot.get("ams") or []))
    return POLL_ACTIVE if active else POLL_IDLE
