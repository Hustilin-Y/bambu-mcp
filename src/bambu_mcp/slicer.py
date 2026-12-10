"""Clients for slicing on the owner's PC: wake it through orchestra-gateway, then talk to slice-agent.

slice-agent API (``slice_agent.app``): ``POST /slice`` (multipart ``file`` + ``job``),
``GET /sliced/<file>``, ``GET /sliced/<file>/plate/<n>.png``, ``GET /filament-bases``,
``GET /studio-presets``, ``POST /studio-presets/export`` and ``GET /health``, bearer token on all but /health.
Outcome details are safe to show to the owner: they never carry a token or a server path
(the agent redacts its own paths before answering).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import math
import os
import re
import secrets
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx

from bambu_mcp.evaluation import FEATURE_KEYS
from bambu_mcp.manifest import MAX_MANIFEST_BYTES
from bambu_mcp.rolemap import SIDECAR_MAX_BYTES

log = logging.getLogger(__name__)

WAKE_BUDGET_S = 120.0
POLL_S = 5.0
OUT_SUFFIX = ".gcode.3mf"
DETAIL_MAX = 200
MAX_JSON_BYTES = 256 * 1024
MAX_PNG_BYTES = 5 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_MODEL_ID_RE = re.compile(r"[0-9a-f]{16}")
MODEL_MANIFEST_MAX = MAX_MANIFEST_BYTES  # what the job intake takes
MODEL_3MF_MAX = 20 * 1024 * 1024  # the job intake cap (jobs.MAX_FILE_BYTES)
UNEXPECTED = "slice-agent answered with an unexpected result"
OVERSIZED = "slice-agent answered with an oversized body"
# A Studio slice may take 300 s, plus the upload and the pc-agent lease.
SLICE_TIMEOUT = httpx.Timeout(connect=10.0, read=420.0, write=120.0, pool=10.0)
HEALTH_TIMEOUT = httpx.Timeout(3.0)
WAKE_TIMEOUT = httpx.Timeout(10.0)
PNG_TIMEOUT = httpx.Timeout(30.0)
FILE_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
MAX_FILE_BYTES = 50 * 2**20
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SLICED_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}" + re.escape(OUT_SUFFIX))
TOOLPATH_SUFFIX = ".toolpath.bin"
_TOOLPATH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}" + re.escape(TOOLPATH_SUFFIX))
TOOLPATH_MAX = 5 * 2**20  # the agent writes at most 4 MB (slice_agent.toolpath.MAX_BYTES)
TOOLPATH_TIMEOUT = httpx.Timeout(connect=10.0, read=200.0, write=10.0, pool=10.0)  # the PC builds it on request
# A path left in an agent detail: a drive letter, or two or more separated segments.
# Placeholders such as <sliced> are not segments, so they survive.
_SEP = r"[\\/]"
_SEGMENT = r"""[^\s\\/<>"',;]+"""
_PATH_RE = re.compile(
    rf"""[A-Za-z]:{_SEP}[^\s<>"',;]*|{_SEP}*{_SEGMENT}(?:{_SEP}+{_SEGMENT})+{_SEP}*"""
)
PATH_PLACEHOLDER = "<path>"

Probe = Callable[[], Awaitable[bool]]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _TooLarge(Exception):
    pass


async def _read_capped(resp: httpx.Response, cap: int) -> bytes:
    """The body of a streamed response, read only up to ``cap`` bytes (``_TooLarge`` past it)."""
    declared = resp.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > cap:
        raise _TooLarge
    buf = bytearray()
    async for chunk in resp.aiter_bytes():
        buf += chunk
        if len(buf) > cap:
            raise _TooLarge
    return bytes(buf)


def _json(data: bytes) -> object:
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        return None


_TOO_LARGE_TEXT = "нарезанный файл с ПК больше допустимого размера"


SLICED_FILE_HELD = "sliced_file"  # a 409's `what`: the job's earlier sliced file is still open on the PC


class FetchError(Exception):
    """A sliced file could not be fetched. The message is English, safe to show: no token, no URL.

    ``text`` is the same for the owner: Russian, plain words, safe in Telegram Markdown.
    """

    def __init__(self, message: str, text: str = "ПК не отдал нарезанный файл") -> None:
        super().__init__(message)
        self.text = text


class WakeError(Exception):
    """The PC could not be asked to wake. ``kind``: ``refused``, ``unreachable`` or ``not_configured``.

    The message is English, safe to store and show: no key, no URL.
    """

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class GatewayWaker:
    """Wakes the PC through orchestra-gateway and waits until slice-agent answers.

    ``ready`` is the readiness probe (``SliceClient.health``). ``wake_and_wait`` is True
    when slice-agent answers, False when the budget ran out, and raises ``WakeError`` at
    once when the gateway refuses, does not answer or is not configured.
    """

    def __init__(
        self,
        url: str | None,
        key: str | None,
        http: httpx.AsyncClient,
        *,
        ready: Probe,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        poll_s: float = POLL_S,
    ) -> None:
        self._url = url.rstrip("/") if url else None
        self._key = key
        self._http = http
        self._ready = ready
        self._clock = clock
        self._sleep = sleep
        self._poll_s = poll_s

    async def wake_and_wait(self, budget_s: float = WAKE_BUDGET_S) -> bool:
        if await self._ready():
            return True
        if not self._url or not self._key:
            log.warning("slice-agent is down and no gateway is configured to wake the PC")
            raise WakeError("not_configured", "the PC is down and no gateway is configured to wake it")
        try:
            # Only the status matters: the body is never read.
            async with self._http.stream(
                "POST", f"{self._url}/wake", headers=_bearer(self._key), timeout=WAKE_TIMEOUT
            ) as resp:
                pass
        except httpx.HTTPError as exc:
            log.warning("gateway /wake failed: %s", type(exc).__name__)
            raise WakeError(
                "unreachable", f"the gateway did not answer the wake request ({type(exc).__name__})"
            ) from None
        if resp.status_code >= 400:
            log.warning("gateway /wake refused: HTTP %d", resp.status_code)
            raise WakeError("refused", f"the gateway refused the wake request (HTTP {resp.status_code})")
        deadline = self._clock() + budget_s
        while (left := deadline - self._clock()) > 0:
            await self._sleep(min(self._poll_s, left))
            if await self._ready():
                return True
        log.warning("the PC did not wake within %.0f s", budget_s)
        return False


@dataclass(frozen=True)
class SliceRequest:
    """The ``job`` part of ``POST /slice`` (``slice_agent.app.parse_job``)."""

    job_id: int
    name: str  # names.slug of the manifest name
    kit: bool
    plates: tuple[int, ...]
    nozzle: str
    process_set: str
    filament: str
    plate_type: str
    overrides: Mapping[str, object] = field(default_factory=dict)
    # A multi-filament slice: a preset and a colour per declared filament, in index order.
    filaments: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    # Generated presets of linked spools (filament KB stage 2): one entry per sliced filament
    # (one for a single-filament job, else aligned with ``filaments``), None for a plain preset.
    # Left out of the JSON when no entry has a copy, so an older agent slices unlinked spools.
    filament_overrides: tuple[Mapping[str, float | int] | None, ...] = ()
    filament_names: tuple[str | None, ...] = ()
    # The part compiler's directive (bambu_mcp.compiler.plan_roles), left out of the JSON when None:
    # a job without one is the same request an older agent knows.
    compile: Mapping | None = None
    # A temperature tower's (z_from_mm, temp) per section above the first (filament KB stage 5B),
    # left out of the JSON when empty: a job without them is the request an older agent knows.
    layer_temps: tuple[tuple[float, int], ...] = ()
    # False: a part whose objects cad-workshop placed (a part with copies), sliced where they lie.
    # Left out of the JSON when None: a job without it is the request an older agent knows.
    arrange: bool | None = None

    @property
    def has_copy(self) -> bool:
        return any(o is not None for o in self.filament_overrides) or any(n is not None for n in self.filament_names)

    def _copy_fields(self) -> dict[str, object]:
        if not self.has_copy:
            return {}
        overrides = [None if o is None else dict(o) for o in self.filament_overrides]
        names = list(self.filament_names)
        if len(self.filaments) > 1:
            return {"filament_overrides": overrides, "filament_names": names}
        return {"filament_overrides": overrides[0] if overrides else None, "filament_names": names[0] if names else None}

    @property
    def out_file(self) -> str:
        """The file the agent writes: ``slice_agent.app.Job.out_name`` plus the suffix."""
        return f"{self.name}-{self.job_id}-{'kit' if self.kit else 'p1'}{OUT_SUFFIX}"

    def to_json(self) -> bytes:
        return json.dumps(
            {
                "job_id": self.job_id,
                "name": self.name,
                "kit": self.kit,
                "plates": list(self.plates),
                "nozzle": self.nozzle,
                "process_set": self.process_set,
                "filament": self.filament,
                "plate_type": self.plate_type,
                "overrides": dict(self.overrides),
                **(
                    {"filaments": list(self.filaments), "colors": list(self.colors)}
                    if len(self.filaments) > 1
                    else {}
                ),
                **self._copy_fields(),
                **({"compile": dict(self.compile)} if self.compile is not None else {}),
                **(
                    {"layer_temps": [{"z_from_mm": z, "temp": t} for z, t in self.layer_temps]}
                    if self.layer_temps
                    else {}
                ),
                **({"arrange": self.arrange} if self.arrange is not None else {}),
            }
        ).encode("utf-8")


@dataclass(frozen=True)
class SliceOutcome:
    """``ok``: the file and its plates (``{"index", "minutes", "grams": {filament: g}}``, plus
    ``"features": {role: mm³}`` and ``"layer_height"`` when the agent measured them: an agent older
    than the evaluation, or a plate it could not measure, leaves them out).

    ``sha256``: of the sliced file, None from an agent older than phase 3 (such a job is
    sliced again before it is printed).
    ``toolpath``: the name of the file's toolpaths on the PC (spec 18.4), None when the agent
    wrote none (an older agent, nothing to draw, or it failed).
    ``busy``: another slice runs on the PC, or (``detail`` ``SLICED_FILE_HELD``) the job's earlier
    sliced file is still open there, being downloaded. ``failed``: the agent refused or the slice
    failed, ``detail`` says why. ``unreachable``: no answer (``detail`` is the error type).
    """

    status: Literal["ok", "busy", "failed", "unreachable"]
    file: str | None = None
    plates: tuple[dict, ...] = ()
    slicer_version: str | None = None
    detail: str = ""
    sha256: str | None = None
    toolpath: str | None = None
    lint: dict[str, dict] | None = None  # per plate (string key) the G-code linter's findings, None: none known


def _cap(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= DETAIL_MAX else text[: DETAIL_MAX - 3] + "..."


def _grams(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        value = float(value)  # a huge JSON int does not fit a float
    except OverflowError:
        return None
    return value if value >= 0 and math.isfinite(value) else None


def _features(raw: object) -> dict[str, float] | None:
    """The agent's feature volumes, or None when absent or unusable: they only feed the strength
    column of an evaluation, so a bad value costs that column, never the slice."""
    if raw is None:
        return None
    volumes = {k: _grams(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    if set(volumes) != set(FEATURE_KEYS) or any(v is None for v in volumes.values()):
        log.warning("slice-agent answered 200 with unusable features")
        return None
    return volumes  # type: ignore[return-value]


_LINT_COUNTS = ("layers", "slowed_layers", "over_flow_moves")
_LINT_SPEEDS = ("outer_wall_mm_s", "flow_limit_mm3_s", "max_flow_mm3_s")
# Sent by an agent with the cooling count only: an older agent's plate lacks them and stays usable.
_LINT_OPTIONAL_COUNTS = ("cooling_layers",)
_LINT_OPTIONAL_SPEEDS = ("layer_time_s",)
LINT_MAX_RANGES = 10
LINT_MAX_PLATES = 64
LINT_MAX_COUNT = 10_000_000


def _lint_plate(raw: object) -> dict | None:
    """One plate's linter answer, checked field by field, or None when anything is off."""
    if not isinstance(raw, dict):
        return None
    out: dict = {}
    for key in (*_LINT_COUNTS, *(k for k in _LINT_OPTIONAL_COUNTS if k in raw)):
        v = raw.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= LINT_MAX_COUNT:
            return None
        out[key] = v
    for key in (*_LINT_SPEEDS, *(k for k in _LINT_OPTIONAL_SPEEDS if k in raw)):
        v = raw.get(key)
        if v is None:  # the agent sends null on purpose: no outer wall, no limit, no closed flow window
            out[key] = None
            continue
        if isinstance(v, bool) or not isinstance(v, int | float) or not 0 <= v <= 1e6 or not math.isfinite(v):
            return None
        out[key] = v
    ranges = raw.get("slowed_ranges_mm")
    if not isinstance(ranges, list) or len(ranges) > LINT_MAX_RANGES:
        return None
    for r in ranges:
        if (not isinstance(r, list) or len(r) != 2
                or any(isinstance(x, bool) or not isinstance(x, int | float) or abs(x) > 1e6
                       or not math.isfinite(x) for x in r)) or not 0 <= r[0] <= r[1]:
            return None
    out["slowed_ranges_mm"] = [list(r) for r in ranges]
    return out


def _lint(raw: object, wanted: tuple[int, ...]) -> dict[str, dict] | None:
    """The agent's linter findings by plate, or None when absent or unusable. A plate whose entry is
    malformed is dropped on its own. Lint only informs the summary: it never fails a slice."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or len(raw) > LINT_MAX_PLATES:
        log.warning("slice-agent answered 200 with unusable lint")
        return None
    plates: dict[str, dict] = {}
    for key, value in raw.items():
        if value is None:  # the agent could not read this plate's G-code
            continue
        if key not in {str(p) for p in wanted}:
            log.warning("slice-agent answered 200 with lint for a plate that was not asked for")
            continue
        checked = _lint_plate(value)
        if checked is None:
            log.warning("slice-agent answered 200 with an unusable lint entry")
            continue
        plates[key] = checked
    if raw and not plates and not all(v is None for v in raw.values()):
        return None
    return plates


def _safe_lint(raw: object, wanted: tuple[int, ...]) -> dict[str, dict] | None:
    try:
        return _lint(raw, wanted)
    except (TypeError, ValueError, OverflowError):
        log.warning("slice-agent answered 200 with unusable lint")
        return None


def _plates(raw: object, wanted: tuple[int, ...]) -> tuple[dict, ...] | None:
    """The agent's plates, checked: exactly the plates asked for, sane numbers."""
    if not isinstance(raw, list):
        return None
    out = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        index, minutes, grams = item.get("index"), _grams(item.get("minutes")), item.get("grams")
        if isinstance(index, bool) or not isinstance(index, int) or minutes is None or not isinstance(grams, dict):
            return None
        by_filament = {}
        for key, value in grams.items():
            g = _grams(value)
            if not isinstance(key, str) or g is None:
                return None
            by_filament[key] = g
        plate = {"index": index, "minutes": minutes, "grams": by_filament}
        features = _features(item.get("features"))
        if features is not None:
            plate["features"] = features
        layer_height = _grams(item.get("layer_height"))
        if layer_height:  # zero is no layer height
            plate["layer_height"] = layer_height
        out.append(plate)
    if sorted(p["index"] for p in out) != sorted(wanted):
        return None
    return tuple(out)


OLD_AGENT_CALIBRATION = "slice-agent has no calibration builds: update slice-agent on the PC"
OLD_AGENT_CALIBRATION_TEXT = "обнови slice-agent на ПК: он не умеет калибровочные сборки"
_OLD_AGENT_STUDIO = "slice-agent has no Studio preset routes: update slice-agent on the PC"
OLD_AGENT_STUDIO_TEXT = "обнови slice-agent на ПК: он не знает пресеты Studio"


def _scanned(entry: object) -> bool:
    """A ``/studio-presets`` entry of the documented shape."""
    return (
        isinstance(entry, dict)
        and all(isinstance(entry.get(k), str) for k in ("name", "inherits", "account"))
        and isinstance(entry.get("values"), dict)
        and isinstance(entry.get("other_keys"), list)
    )


def _error_detail(status: int, body: object) -> str:
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, str) and detail.strip():
        return _cap(_PATH_RE.sub(PATH_PLACEHOLDER, detail))
    return f"slice-agent answered HTTP {status}"


class SliceClient:
    """Every answer body is read with a cap: JSON 256 KB, a PNG 5 MB."""

    def __init__(self, url: str, token: str, http: httpx.AsyncClient) -> None:
        self._url = url.rstrip("/")
        self._token = token
        self._http = http
        self._bases: frozenset[str] | None = None

    def known_bases(self) -> frozenset[str] | None:
        """The cached ``/filament-bases`` answer, without asking: None when not known (yet)."""
        return self._bases

    def forget_bases(self) -> None:
        """Drop the cached bases: the next ``bases()`` asks the agent again (a slice met an unknown base)."""
        self._bases = None

    async def bases(self) -> frozenset[str] | None:
        """The filament bases slice-agent can resolve (``GET /filament-bases``), asked once and kept
        until ``forget_bases`` (or the agent is seen down). None when it has no such route (an older
        agent) or did not answer usably: never kept, so an updated agent is asked next time."""
        if self._bases is not None:
            return self._bases
        try:
            async with self._http.stream(
                "GET", f"{self._url}/filament-bases", headers=_bearer(self._token), timeout=FILE_TIMEOUT
            ) as resp:
                status = resp.status_code
                data = await _read_capped(resp, MAX_JSON_BYTES * 4) if status == 200 else b""
        except (httpx.HTTPError, _TooLarge) as exc:
            log.warning("slice-agent /filament-bases failed: %s", type(exc).__name__)
            return None
        if status == 404:
            log.info("slice-agent has no /filament-bases: an older agent")
            return None
        body = _json(data) if status == 200 else None
        bases = body.get("bases") if isinstance(body, dict) else None
        if not isinstance(bases, list) or not all(isinstance(b, str) for b in bases):
            log.warning("slice-agent /filament-bases answered HTTP %d without a list", status)
            return None
        self._bases = frozenset(bases)
        return self._bases

    async def studio_presets(self) -> list[dict]:
        """The owner's Bambu Studio user filament presets (``GET /studio-presets``): each
        ``{name, inherits, account, values, other_keys}``, malformed entries left out.
        ``FetchError`` when the agent refuses, is too old or does not answer."""
        try:
            async with self._http.stream(
                "GET", f"{self._url}/studio-presets", headers=_bearer(self._token), timeout=FILE_TIMEOUT
            ) as resp:
                status = resp.status_code
                data = await _read_capped(resp, MAX_JSON_BYTES * 4) if status == 200 else b""
        except _TooLarge:
            raise FetchError(OVERSIZED, "ПК прислал слишком большой список пресетов") from None
        except httpx.HTTPError as exc:
            raise FetchError(f"slice-agent did not answer ({type(exc).__name__})", "слайсер на ПК не ответил") from None
        if status == 404:
            raise FetchError(_OLD_AGENT_STUDIO, OLD_AGENT_STUDIO_TEXT)
        body = _json(data) if status == 200 else None
        presets = body.get("presets") if isinstance(body, dict) else None
        if not isinstance(presets, list):
            raise FetchError(f"slice-agent answered HTTP {status} without a preset list", "ПК не отдал пресеты Studio")
        return [p for p in presets if _scanned(p)]

    async def _json_request(self, method: str, path: str, cap: int = MAX_JSON_BYTES, **kw: Any) -> tuple[int, object]:
        """(status, parsed JSON body) of a request, the body read streamed up to ``cap`` bytes. A body
        over the cap is cut off unread and gives None, as does an empty or bad one. httpx errors pass."""
        async with self._http.stream(method, f"{self._url}{path}", headers=_bearer(self._token), **kw) as resp:
            status = resp.status_code
            try:
                data = await _read_capped(resp, cap)
            except _TooLarge:
                log.warning("slice-agent answered %s %s with a body over %d bytes", method, path, cap)
                return status, None
        return status, (_json(data) if data else None)

    async def export_preset(self, name: str, base: str, values: Mapping[str, float | int]) -> dict:
        """Write the generated preset into Studio (``POST /studio-presets/export``): its
        ``{name, account, file}``. ``FetchError`` with the agent's reason (paths redacted) otherwise."""
        payload = {"name": name, "base": base, "values": dict(values)}
        try:
            status, body = await self._json_request(
                "POST", "/studio-presets/export", json=payload, timeout=FILE_TIMEOUT
            )
        except httpx.HTTPError as exc:
            raise FetchError(f"slice-agent did not answer ({type(exc).__name__})", "слайсер на ПК не ответил") from None
        if status == 404:
            raise FetchError(_OLD_AGENT_STUDIO, OLD_AGENT_STUDIO_TEXT)
        if status == 200 and isinstance(body, dict) and all(
            isinstance(body.get(k), str) for k in ("name", "account", "file")
        ):
            return {k: body[k] for k in ("name", "account", "file")}
        if status == 200:
            raise FetchError(UNEXPECTED, "ПК ответил непонятно")
        detail = _error_detail(status, body)
        raise FetchError(detail, detail)

    async def health(self) -> bool:
        """True when slice-agent answers. False drops the cached bases: the agent that comes back
        may be another version (the cache lives for one agent start)."""
        up = await self._health()
        if not up:
            self.forget_bases()
        return up

    async def _health(self) -> bool:
        try:
            async with self._http.stream("GET", f"{self._url}/health", timeout=HEALTH_TIMEOUT) as resp:
                if resp.status_code != 200:
                    return False
                return _json(await _read_capped(resp, MAX_JSON_BYTES)) == {"ok": True}
        except (httpx.HTTPError, _TooLarge):
            return False

    async def slice(self, job: SliceRequest, file_bytes: bytes) -> SliceOutcome:
        files = {
            "job": ("job.json", job.to_json(), "application/json"),
            "file": ("job.3mf", file_bytes, "application/octet-stream"),
        }
        try:
            async with self._http.stream(
                "POST", f"{self._url}/slice", files=files, headers=_bearer(self._token), timeout=SLICE_TIMEOUT
            ) as resp:
                status = resp.status_code
                if status == 401:
                    data = b""  # the answer is in the status
                else:
                    data = await _read_capped(resp, MAX_JSON_BYTES)
        except _TooLarge:
            log.warning("slice-agent answered with a body over %d bytes", MAX_JSON_BYTES)
            return SliceOutcome("failed", detail=OVERSIZED)
        except httpx.HTTPError as exc:
            log.warning("slice-agent /slice failed: %s", type(exc).__name__)
            return SliceOutcome("unreachable", detail=type(exc).__name__)
        if status == 409:
            body = _json(data)
            held = isinstance(body, dict) and body.get("what") == SLICED_FILE_HELD
            return SliceOutcome("busy", detail=SLICED_FILE_HELD if held else "")
        if status == 401:
            return SliceOutcome("failed", detail="slice-agent refused the token")
        if status != 200:
            return SliceOutcome("failed", detail=_error_detail(status, _json(data)))
        return self._ok(job, _json(data))

    @staticmethod
    def _ok(job: SliceRequest, body: object) -> SliceOutcome:
        if not isinstance(body, dict) or body.get("file") != job.out_file:
            log.warning("slice-agent answered 200 without the expected file")
            return SliceOutcome("failed", detail=UNEXPECTED)
        plates = _plates(body.get("plates"), job.plates)
        if plates is None:
            log.warning("slice-agent answered 200 with unusable plates")
            return SliceOutcome("failed", detail=UNEXPECTED)
        sha256 = body.get("sha256")
        if sha256 is not None and not (isinstance(sha256, str) and _SHA256_RE.fullmatch(sha256)):
            log.warning("slice-agent answered 200 with a malformed sha256")
            return SliceOutcome("failed", detail=UNEXPECTED)
        version = body.get("slicer_version")
        toolpath = body.get("toolpath")
        expected = job.out_file[: -len(OUT_SUFFIX)] + TOOLPATH_SUFFIX
        return SliceOutcome(
            "ok",
            file=job.out_file,
            plates=plates,
            slicer_version=version if isinstance(version, str) else None,
            sha256=sha256,
            toolpath=expected if toolpath == expected else None,
            lint=_safe_lint(body.get("lint"), job.plates),
        )

    async def fetch_png(self, name: str, plate: int) -> bytes | None:
        """The plate preview inside a sliced file, or None when there is none (or it is over 5 MB)."""
        if not _SLICED_RE.fullmatch(name) or isinstance(plate, bool) or not isinstance(plate, int) or plate < 1:
            return None
        try:
            async with self._http.stream(
                "GET", f"{self._url}/sliced/{name}/plate/{plate}.png", headers=_bearer(self._token),
                timeout=PNG_TIMEOUT,
            ) as resp:
                if resp.status_code != 200:
                    return None
                data = await _read_capped(resp, MAX_PNG_BYTES)
        except _TooLarge:
            log.warning("slice-agent plate picture is over %d bytes, sending the text alone", MAX_PNG_BYTES)
            return None
        except httpx.HTTPError as exc:
            log.warning("slice-agent plate picture failed: %s", type(exc).__name__)
            return None
        return data if data.startswith(PNG_MAGIC) else None

    async def list_models(self) -> list[dict] | None:
        """The cad-workshop models slice-agent lists (GET /models). None when it didn't answer with a
        list (asleep, an error, bad JSON): that is not "no models", so the cache must stay."""
        try:
            status, body = await self._json_request("GET", "/models", MAX_JSON_BYTES * 4, timeout=FILE_TIMEOUT)
        except httpx.HTTPError as exc:
            log.warning("slice-agent model list failed: %s", type(exc).__name__)
            return None
        models = body.get("models") if status == 200 and isinstance(body, dict) else None
        return models if isinstance(models, list) else None

    async def fetch_model_file(self, model: str, kind: str, dest: Path, max_bytes: int = MAX_FILE_BYTES) -> None:
        """Stream one model's preview (``preview.bin``) or PNG (``png``) into dest. ``FetchError`` when the
        agent refuses or the file is over max_bytes, ``ValueError`` for an id that isn't one."""
        if not _MODEL_ID_RE.fullmatch(model) or kind not in ("preview.bin", "png"):
            raise ValueError("not a model id or kind")
        await self._stream_model(model, kind, dest, max_bytes)

    async def fetch_model_manifest(self, model: str) -> bytes:
        """A printable PC model's print manifest (``GET /models/<id>/manifest``), at most the intake's 1 MiB."""
        if not _MODEL_ID_RE.fullmatch(model):
            raise ValueError("not a model id")
        try:
            async with self._http.stream(
                "GET", f"{self._url}/models/{model}/manifest", headers=_bearer(self._token), timeout=FILE_TIMEOUT
            ) as resp:
                if resp.status_code != 200:
                    raise FetchError(f"slice-agent answered HTTP {resp.status_code} for a manifest",
                                     "ПК не отдал файл для печати")
                return await _read_capped(resp, MODEL_MANIFEST_MAX)
        except _TooLarge:
            raise FetchError("a model manifest is too large", _TOO_LARGE_TEXT) from None
        except httpx.HTTPError as exc:
            raise FetchError(f"a manifest could not be fetched ({type(exc).__name__})",
                             "ПК не отдал файл для печати: нет связи") from None

    async def fetch_model_roles(self, model: str) -> bytes | None:
        """A printable PC model's role map sidecar (``GET /models/<id>/roles``), at most ``SIDECAR_MAX_BYTES``.
        None when the agent has none for it or is older (HTTP 404)."""
        if not _MODEL_ID_RE.fullmatch(model):
            raise ValueError("not a model id")
        try:
            async with self._http.stream(
                "GET", f"{self._url}/models/{model}/roles", headers=_bearer(self._token), timeout=FILE_TIMEOUT
            ) as resp:
                if resp.status_code == 404:
                    return None
                if resp.status_code != 200:
                    raise FetchError(f"slice-agent answered HTTP {resp.status_code} for a role map",
                                     "ПК не отдал карту ролей")
                return await _read_capped(resp, SIDECAR_MAX_BYTES)
        except _TooLarge:
            raise FetchError("a role map is too large", "карта ролей с ПК больше допустимого размера") from None
        except httpx.HTTPError as exc:
            raise FetchError(f"a role map could not be fetched ({type(exc).__name__})",
                             "ПК не отдал карту ролей: нет связи") from None

    async def fetch_model_3mf(self, model: str, dest: Path, max_bytes: int = MODEL_3MF_MAX) -> None:
        """Stream a printable PC model's 3MF (``GET /models/<id>/file``) into dest, never whole in memory."""
        if not _MODEL_ID_RE.fullmatch(model):
            raise ValueError("not a model id")
        await self._stream_model(model, "file", dest, max_bytes)

    async def start_build(self, model: str) -> str:
        """Ask slice-agent to build a PC model for print (``POST /models/<id>/build``). Its build id.
        ``FetchError`` with the Russian reason when it refuses or does not answer."""
        if not _MODEL_ID_RE.fullmatch(model):
            raise ValueError("not a model id")
        try:
            status, body = await self._json_request("POST", f"/models/{model}/build", timeout=FILE_TIMEOUT)
        except httpx.HTTPError as exc:
            raise FetchError(f"the build could not be asked for ({type(exc).__name__})",
                             "ПК не ответил на сборку") from None
        error = body.get("error") if isinstance(body, dict) else None
        if status == 202 and isinstance(body, dict) and isinstance(body.get("build_id"), str):
            return body["build_id"]
        if status == 404:
            raise FetchError("slice-agent does not know the model", "модель пропала с ПК")
        if status == 409 and error == "printable":
            raise FetchError("the model is printable already", "модель уже готова к печати")
        if status == 409 and error == "not_buildable":
            raise FetchError(_error_detail(status, body), "это превью не собирается отдельно: собери саму модель")
        if status == 409:
            raise FetchError("another build runs on the PC", "на ПК уже идёт сборка")
        raise FetchError(f"slice-agent answered HTTP {status} for a build", "ПК не принял сборку")

    async def start_calibration_build(self, body: Mapping[str, object]) -> str:
        """Ask slice-agent for a calibration build (``POST /calibration-builds``, filament KB stage 5B).
        Its build id. ``FetchError`` with the Russian reason when it refuses, is too old or does not answer."""
        try:
            status, data = await self._json_request("POST", "/calibration-builds", json=dict(body), timeout=FILE_TIMEOUT)
        except httpx.HTTPError as exc:
            raise FetchError(f"the calibration build could not be asked for ({type(exc).__name__})",
                             "ПК не ответил на сборку") from None
        error = data.get("error") if isinstance(data, dict) else None
        if status == 202 and isinstance(data, dict) and isinstance(data.get("build_id"), str):
            return data["build_id"]
        if status == 404 and error == "not_found":
            raise FetchError("slice-agent has no cad-workshop models folder",
                             "на ПК не настроена папка моделей cad-workshop (models_dir)")
        if status in (404, 405):
            raise FetchError(OLD_AGENT_CALIBRATION, OLD_AGENT_CALIBRATION_TEXT)
        if status == 400:
            detail = _error_detail(400, data)
            raise FetchError(detail, f"ПК отказал в калибровочной сборке: {detail}")
        if status == 409:
            raise FetchError("another build runs on the PC", "на ПК уже идёт другая сборка (вкладка или прошлый прогон)")
        raise FetchError(f"slice-agent answered HTTP {status} for a calibration build",
                         "ПК не принял калибровочную сборку")

    async def build_status(self, build_id: str) -> dict | None:
        """``GET /builds/<id>``: the build's status, None when the agent does not know it.
        ``FetchError`` when it does not answer."""
        if not _MODEL_ID_RE.fullmatch(build_id):
            return None
        try:
            status, body = await self._json_request("GET", f"/builds/{build_id}", timeout=FILE_TIMEOUT)
        except httpx.HTTPError as exc:
            raise FetchError(f"the build status did not come ({type(exc).__name__})", "ПК не ответил") from None
        if status == 404:
            return None
        if status != 200 or not isinstance(body, dict) or body.get("state") not in ("running", "done", "failed"):
            raise FetchError(f"slice-agent answered HTTP {status} for a build status", "ПК не ответил")
        return body

    async def _stream_model(self, model: str, kind: str, dest: Path, max_bytes: int) -> None:
        try:
            async with self._http.stream(
                "GET", f"{self._url}/models/{model}/{kind}", headers=_bearer(self._token), timeout=FILE_TIMEOUT
            ) as resp:
                if resp.status_code != 200:
                    raise FetchError(f"slice-agent answered HTTP {resp.status_code} for a model", "ПК не отдал модель")
                size = 0
                with Path(dest).open("wb") as f:
                    async for chunk in resp.aiter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError("a model file is too large", _TOO_LARGE_TEXT)
                        f.write(chunk)
        except httpx.HTTPError as exc:
            raise FetchError(f"a model could not be fetched ({type(exc).__name__})", "ПК не отдал модель: нет связи") from None

    async def fetch_toolpath(self, name: str, dest: Path, max_bytes: int = TOOLPATH_MAX) -> None:
        """Stream the toolpath file ``name`` to ``dest`` through a temporary file. ``FetchError``
        on an odd name, past ``max_bytes`` or on any failure, and then nothing is left."""
        if not _TOOLPATH_RE.fullmatch(name):
            raise FetchError("not a toolpath file name", "ПК не отдал траектории")
        tmp = dest.with_name(f".{dest.name}.{secrets.token_hex(8)}.part")
        try:
            async with self._http.stream(
                "GET", f"{self._url}/toolpaths/{name}", headers=_bearer(self._token), timeout=TOOLPATH_TIMEOUT
            ) as resp:
                if resp.status_code != 200:
                    raise FetchError(f"slice-agent answered HTTP {resp.status_code} for the toolpaths", "ПК не отдал траектории")
                size = 0
                with tmp.open("wb") as f:
                    async for chunk in resp.aiter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError(f"the toolpaths are over {max_bytes} bytes", _TOO_LARGE_TEXT)
                        f.write(chunk)
            os.replace(tmp, dest)
        except (httpx.HTTPError, OSError) as exc:
            raise FetchError(f"the toolpaths could not be fetched ({type(exc).__name__})", "ПК не отдал траектории") from None
        finally:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)

    async def fetch_file(self, name: str, dest: Path, max_bytes: int = MAX_FILE_BYTES) -> str:
        """Stream the sliced file ``name`` to ``dest`` and return its sha256 (lower-case hex).

        Never holds the whole body: chunks go to a temporary file next to ``dest`` (its own
        name per fetch, so two fetches of one file never mix), renamed over it once complete.
        ``FetchError`` past ``max_bytes`` or on any failure, and then nothing of this fetch is
        left beside ``dest``.
        """
        if not _SLICED_RE.fullmatch(name):
            raise FetchError("not a sliced file name", "ПК не отдал файл: имя не похоже на нарезанный файл")
        tmp = dest.with_name(f".{dest.name}.{secrets.token_hex(8)}.part")
        digest = hashlib.sha256()
        try:
            async with self._http.stream(
                "GET", f"{self._url}/sliced/{name}", headers=_bearer(self._token), timeout=FILE_TIMEOUT
            ) as resp:
                if resp.status_code != 200:
                    raise FetchError(
                        f"slice-agent answered HTTP {resp.status_code} for the sliced file",
                        f"ПК не отдал нарезанный файл (HTTP {resp.status_code})",
                    )
                declared = resp.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > max_bytes:
                    raise FetchError(f"the sliced file is over {max_bytes} bytes", _TOO_LARGE_TEXT)
                size = 0
                with tmp.open("wb") as f:
                    async for chunk in resp.aiter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError(f"the sliced file is over {max_bytes} bytes", _TOO_LARGE_TEXT)
                        digest.update(chunk)
                        f.write(chunk)
            os.replace(tmp, dest)
        except httpx.HTTPError as exc:
            log.warning("slice-agent sliced file fetch failed: %s", type(exc).__name__)
            raise FetchError(
                f"the sliced file could not be fetched ({type(exc).__name__})",
                "ПК не отдал нарезанный файл: нет связи",
            ) from None
        except OSError as exc:
            log.warning("writing the sliced file failed: %s", type(exc).__name__)
            raise FetchError(
                f"the sliced file could not be written ({type(exc).__name__})",
                "файл с ПК не удалось сохранить на сервере",
            ) from None
        finally:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
        return digest.hexdigest()
