"""slice-agent entry point and HTTP API.

Subcommands: `flatten` (write the flattened presets), `serve` (HTTP API on cfg.listen) and
`compile <in.3mf> <directive.json> <out.3mf>` (write a part's compiled copy, slice_agent.compile).

API (bearer SLICE_AGENT_TOKEN on everything but /health):
- POST /slice: multipart with a `file` part (3MF, max 50 MB) and a `job` part (JSON, max 64 KB).
  200: {file, plates, slicer_version, sha256, toolpath, lint}, sha256 of the sliced file (lower-case hex),
  toolpath the name of its CWTP toolpath file (slice_agent.toolpath) or null, lint the G-code linter's
  findings (slice_agent.lint) as {"<plate>": {layers, outer_wall_mm_s, slowed_layers, slowed_ranges_mm,
  flow_limit_mm3_s, max_flow_mm3_s, over_flow_moves, cooling_layers, layer_time_s}} for each requested plate it could read, or null
  when none (a linter failure never fails the slice). Each plate:
  {index, minutes, grams, features?, layer_height?}, features = extruded mm³ per role (output.FEATURES),
  left out when the gcode could not be measured, layer_height in mm, left out when unknown.
  `filament`/`filaments` name a configured preset or any filament preset ending with the printer's
  suffix (flattened on demand, 400 naming it when it does not resolve). Optional `filament_overrides`
  (an object, or for `filaments` a list of objects or nulls) and `filament_names` (a string, or a list
  of strings or nulls) give a filament registry values (bambu_profiles.filament_keys) and a preset
  name, 400 {"error": "bad filament override: <key>..."} when invalid, before any slicing.
  Optional `compile` (a part only, slice_agent.compile): the directive that turns the upload into the
  compiled copy the CLI slices (seam paint, modifiers, copies, a tower), 422 with its reason when invalid.
  Optional `layer_temps` (a part with one filament only): [{z_from_mm, temp}, ...] ascending, each an
  `M104 S<temp>` at the first layer whose bottom is at or above z_from_mm (slice_agent.layer_temps), 422
  when invalid. The agent hands them to the CLI as a `--load-custom-gcodes` JSON file, so they
  compose with `compile` (the CLI slices the compiled copy with them).
  Optional `arrange` (a part only): false slices the part's objects where the upload places them
  (`--arrange 0`, a cad-workshop part with copies, an object per copy); absent, a part is arranged.
- GET /filament-bases: {"bases": [...]}, the sorted filament presets ending with the printer's suffix
  that resolve.
- GET /studio-presets: {"presets": [...]}, the Studio user filament presets (any account) with a
  string `inherits`: {name, inherits, account, values: {registry key: number}, other_keys: [names]}.
- POST /studio-presets/export: JSON {name, base, values} writes the Studio user preset
  `<account>/filament/<name>.json` (studio_presets.export). 200 {name, account, file}, 400
  {"error": "bad filament override: <key>..."} for a bad value, 409 {"error": "export_refused", detail}
  when the name is not `BMCP *`, the account folder is ambiguous or missing, the target is not an own
  BMCP preset or the base does not resolve, 409 {"error": "busy", detail} while a slice runs, 422 for
  a malformed body. Nothing is written on a refusal.
  /slice answers 409 {"error": "busy"} while another slice runs, and 409 {"error": "busy", "what":
  "sliced_file", detail} when the job's earlier sliced file stays open (the service is downloading it).
- GET /sliced/{name}: a sliced file from sliced_dir, only names the agent itself produces.
- GET /sliced/{name}/plate/{n}.png: the plate preview inside that file.
- GET /toolpaths/{name}: the toolpaths of a sliced file, `<out>.toolpath.bin`, built on the first request
  (and again when the sliced file is newer). 404 when there is nothing to draw, 409 while a slice runs.
- POST /calibration-builds: JSON {"kind": "model", "folder": "temp-tower"|"retraction", "set": {...}} or
  {"kind": "coupon", "feature", "material", "nozzle", "from"?, "to"?, "step"?} (slice_agent.build
  calibration_command whitelist). 202 {build_id}, 400 {"error": "bad_request", detail}, 409 busy. A done
  build's GET /builds/{id} names the model it wrote in `model`.
- GET /health: {"ok": true}.
Nothing from a request reaches a path or the CLI except validated names and whitelisted overrides.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import anyio.to_thread
import httpx
import uvicorn
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from bambu_mcp.manifest import NAME_RE
from bambu_profiles.filament_keys import FilamentKeyError, check_values
from slice_agent.build import BuildBusy, BuildRunner, ProcessRun, calibration_command, run_process
from slice_agent.models import DERIVED_BUILD_NOTES, ModelFile, read_manifest, scan_models
from slice_agent.compile import Directive, parse_directive, write_work_copy
from slice_agent.config import AgentConfig, load_config
from slice_agent.lease import PC_AGENT_URL, RENEW_S, Lease
from slice_agent.lint import lint_plate
from slice_agent.output import OutputError, PlateResult, check_output, read_output, read_plate_png
from slice_agent.profiles import UnknownFilament, filament_bases, filament_tray_info, flatten_all
from slice_agent import layer_temps, studio_presets
from slice_agent.runner import (
    OUT_SUFFIX,
    Overrides,
    SlicedFileBusy,
    base_path,
    build_command,
    check_out_name,
    has_copy,
    slice_isolated,
)
from slice_agent.toolpath import build_toolpaths

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_JOB_BYTES = 64 * 1024
MAX_PLATES = 50
SIDECAR_MAX_BYTES = 2 * 1024 * 1024  # rolemap.SIDECAR_MAX_BYTES, the server's cap on a role map
MODEL_FILE_MAX = 20 * 1024 * 1024  # bambu-service's job intake cap (jobs.MAX_FILE_BYTES)
MAX_JOB_ID = 10**12
MAX_NAME = 60  # keeps sliced_dir\.work-<out>\<out>.gcode.3mf well under MAX_PATH
INCOMING = ".incoming"
ZIP_MAGIC = b"PK\x03\x04"
_BODY_SLACK = 64 * 1024  # multipart boundaries and part headers
_DETAIL_MAX = 200
_REQUIRED = ("job_id", "name", "kit", "plates", "nozzle", "process_set", "filament", "plate_type")
_KNOWN = {*_REQUIRED, "overrides", "filaments", "colors", "filament_overrides", "filament_names", "compile",
          "layer_temps", "arrange"}
_FILAMENT_NAME_MAX = 200
_OUT_RE = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}-[0-9]{1,13}-(?:p1|kit)"
SLICED_RE = re.compile(_OUT_RE + re.escape(OUT_SUFFIX))
TOOLPATH_SUFFIX = ".toolpath.bin"
TOOLPATH_RE = re.compile(_OUT_RE + re.escape(TOOLPATH_SUFFIX))
TOOLPATH_DEADLINE_S = 150  # bambu-service waits 200 s for the answer (slicer.TOOLPATH_TIMEOUT)
LINT_DEADLINE_S = 60  # all plates of one /slice answer: past it the rest are skipped, the service reads them as unknown

log = logging.getLogger(__name__)

Slicer = Callable[..., tuple]


class BadRequest(Exception):
    """A request problem reported to the client as 422 with a short detail."""


class BadFilament(Exception):
    """A filament override, name or base problem, reported as 400 {"error": text, "detail": text}.

    A distinct status from 422: an agent of the previous release refuses the new fields with 422."""


def _detail(text: str) -> str:
    return text if len(text) <= _DETAIL_MAX else text[: _DETAIL_MAX - 3] + "..."


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class Job:
    job_id: int
    name: str
    kit: bool
    plates: tuple[int, ...]
    nozzle: str
    process_set: str
    filament: str
    plate_type: str
    overrides: Overrides
    filaments: tuple[str, ...] = ()  # a multi-filament slice: a preset per declared filament
    colors: tuple[str, ...] = ()
    # One entry per sliced filament (None: the plain base), both empty when no filament has one.
    filament_overrides: tuple[dict | None, ...] = ()
    filament_names: tuple[str | None, ...] = ()
    directive: Directive | None = None  # the part's compile directive, None: the upload is sliced as is
    # A temperature tower's (z_from_mm, temp) per section above the first (slice_agent.layer_temps).
    layer_temps: tuple[tuple[float, int], ...] = ()
    arrange: bool | None = None  # False: a part whose objects cad-workshop placed (copies), None: as before

    @property
    def out_name(self) -> str:
        return f"{self.name}-{self.job_id}-{'kit' if self.kit else 'p1'}"

    @property
    def bases(self) -> tuple[str, ...]:
        """The filament presets the slice loads."""
        return self.filaments if len(self.filaments) > 1 else (self.filament,)

    def filament_kwargs(self) -> dict:
        """The runner's per-filament fields, none when the job has none (today's call)."""
        if not self.filament_overrides:
            return {}
        return {"filament_overrides": self.filament_overrides, "filament_names": self.filament_names}


def _bad_filament(text: str) -> BadFilament:
    return BadFilament(_detail(f"bad filament override: {text}"))


def _filament_fields(data: dict, count: int) -> tuple[tuple, tuple]:
    """``filament_overrides`` and ``filament_names`` as one entry per sliced filament, values checked
    against the registry. Both empty when no filament gets one. Raises BadFilament."""
    raw_overrides = data.get("filament_overrides")
    raw_names = data.get("filament_names")
    if count > 1:
        for key, raw in (("filament_overrides", raw_overrides), ("filament_names", raw_names)):
            if raw is not None and (not isinstance(raw, list) or len(raw) != count):
                raise _bad_filament(f"{key} must be a list with one entry per filament")
        overrides = raw_overrides or [None] * count
        names = raw_names or [None] * count
    else:
        overrides, names = [raw_overrides], [raw_names]
    checked: list[dict | None] = []
    for raw in overrides:
        if raw is not None and not isinstance(raw, dict):
            raise _bad_filament("filament_overrides must be an object or null per filament")
        try:
            checked.append(None if raw is None else check_values(raw) or None)  # {} is no override
        except FilamentKeyError as e:
            raise _bad_filament(str(e)) from None
    for name in names:
        if name is not None and (
            not isinstance(name, str) or not 0 < len(name) <= _FILAMENT_NAME_MAX or not name.isprintable()
        ):
            raise _bad_filament(f"filament_names must be 1..{_FILAMENT_NAME_MAX} printable characters or null")
    if not has_copy(checked, names):
        return (), ()
    return tuple(checked), tuple(names)


def parse_job(raw: bytes, cfg: AgentConfig) -> Job:
    """Validate the `job` part. Raises BadRequest with a short, client-safe detail."""
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise BadRequest("job is not valid JSON") from None
    if not isinstance(data, dict):
        raise BadRequest("job must be a JSON object")
    unknown = sorted(str(k) for k in data if k not in _KNOWN)
    if unknown:
        raise BadRequest(f"unknown job field: {unknown[0]}")
    missing = [k for k in _REQUIRED if k not in data]
    if missing:
        raise BadRequest(f"missing job field: {missing[0]}")

    job_id = data["job_id"]
    if not _is_int(job_id) or not 0 < job_id < MAX_JOB_ID:
        raise BadRequest("job_id must be a positive integer")
    name = data["name"]
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) or name.startswith("."):
        raise BadRequest("name must be 1..100 characters of A-Z a-z 0-9 . _ - space, not starting with a dot")
    if len(name) > MAX_NAME:
        raise BadRequest(f"name must be at most {MAX_NAME} characters")
    try:
        check_out_name(name)  # no spaces, no reserved Windows names, no trailing dot
    except ValueError:
        raise BadRequest("name is not usable as a file name on the PC") from None
    kit = data["kit"]
    if not isinstance(kit, bool):
        raise BadRequest("kit must be true or false")
    plates = data["plates"]
    if (
        not isinstance(plates, list)
        or not 0 < len(plates) <= MAX_PLATES
        or not all(_is_int(p) and 1 <= p <= MAX_PLATES for p in plates)
        or len(set(plates)) != len(plates)
    ):
        raise BadRequest(f"plates must be a list of 1..{MAX_PLATES} distinct plate numbers 1..{MAX_PLATES}")
    if not kit and plates != [1]:
        raise BadRequest("a part is sliced onto plate 1: plates must be [1]")
    names = {}
    for key in ("nozzle", "process_set", "filament", "plate_type"):
        value = data[key]
        if not isinstance(value, str) or not 0 < len(value) <= 200:
            raise BadRequest(f"{key} must be a non-empty string")
        names[key] = value
    raw_overrides = data.get("overrides", {})
    if not isinstance(raw_overrides, dict):
        raise BadRequest("overrides must be a JSON object")
    filaments = data.get("filaments", [])
    colors = data.get("colors", [])
    if not isinstance(filaments, list) or not all(isinstance(f, str) for f in filaments):
        raise BadRequest("filaments must be a list of preset names")
    if not isinstance(colors, list) or not all(isinstance(c, str) for c in colors):
        raise BadRequest("colors must be a list of #RRGGBB")
    filament_overrides, filament_names = _filament_fields(data, len(filaments) if len(filaments) > 1 else 1)
    raw_directive = data.get("compile")
    if raw_directive is not None and kit:
        raise BadRequest("compile is for a part, not a kit")
    raw_layers = data.get("layer_temps")
    if raw_layers is not None and (kit or len(filaments) > 1):
        raise BadRequest("layer_temps is for a part with one filament, not a kit")
    arrange = data.get("arrange")
    if arrange is not None and not isinstance(arrange, bool):
        raise BadRequest("arrange must be true or false")
    if arrange is not None and kit:
        raise BadRequest("arrange is for a part: a kit is never arranged")
    try:
        layers = () if raw_layers is None else layer_temps.parse(raw_layers)
        directive = None if raw_directive is None else parse_directive(raw_directive)
        overrides = Overrides.parse(raw_overrides, names["nozzle"], cfg.profile)
        job = Job(
            job_id, name, kit, tuple(plates), overrides=overrides,
            filaments=tuple(filaments), colors=tuple(colors),
            filament_overrides=filament_overrides, filament_names=filament_names, directive=directive,
            layer_temps=layers, arrange=arrange, **names,
        )
        # The runner's own checks: out name, nozzle/process_set/filament/plate_type against the config.
        build_command(
            cfg, input_3mf=Path("upload.3mf"), out_name=job.out_name, kit=kit, overrides=overrides,
            filaments=job.filaments, colors=job.colors, **job.filament_kwargs(), **names,
        )
    except ValueError as e:
        raise BadRequest(_detail(str(e))) from None
    return job


class _Upload:
    """Streaming multipart parser: `file` goes straight to a temp file, `job` into a capped buffer."""

    def __init__(self, boundary: bytes, dest: Path, max_file: int, max_job: int) -> None:
        self.dest, self.max_file, self.max_job = dest, max_file, max_job
        self.job: bytearray | None = None
        self.path: Path | None = None
        self.size = 0
        self.head = b""
        self.ended = False
        self._fh = None
        self._part: str | None = None
        self._hname = b""
        self._hvalue = b""
        self._disposition = b""
        self._parser = MultipartParser(
            boundary,
            {
                "on_part_begin": self._part_begin,
                "on_header_field": self._header_field,
                "on_header_value": self._header_value,
                "on_header_end": self._header_end,
                "on_headers_finished": self._headers_finished,
                "on_part_data": self._part_data,
                "on_part_end": self._part_end,
                "on_end": self._end,
            },
            max_header_count=8,
            max_header_size=1024,
        )

    def _part_begin(self) -> None:
        self._part, self._disposition = None, b""

    def _header_field(self, data: bytes, start: int, end: int) -> None:
        self._hname += data[start:end]

    def _header_value(self, data: bytes, start: int, end: int) -> None:
        self._hvalue += data[start:end]

    def _header_end(self) -> None:
        if self._hname.lower() == b"content-disposition":
            self._disposition = self._hvalue
        self._hname, self._hvalue = b"", b""

    def _headers_finished(self) -> None:
        kind, options = parse_options_header(self._disposition)
        name = options.get(b"name")
        if kind != b"form-data" or name not in (b"file", b"job"):
            raise BadRequest("only the parts `file` and `job` are accepted")
        if name == b"file":
            if self.path is not None:
                raise BadRequest("more than one `file` part")
            fd, path = tempfile.mkstemp(prefix="upload-", suffix=".3mf", dir=self.dest)
            self.path = Path(path)
            self._fh = os.fdopen(fd, "wb")
            self._part = "file"
        else:
            if self.job is not None:
                raise BadRequest("more than one `job` part")
            self.job = bytearray()
            self._part = "job"

    def _part_data(self, data: bytes, start: int, end: int) -> None:
        chunk = data[start:end]
        if self._part == "file":
            self.size += len(chunk)
            if self.size > self.max_file:
                raise BadRequest(f"file is too large (max {self.max_file // (1024 * 1024) or 1} MB)")
            if len(self.head) < len(ZIP_MAGIC):
                self.head += chunk[: len(ZIP_MAGIC) - len(self.head)]
            self._fh.write(chunk)
        elif self._part == "job":
            if len(self.job) + len(chunk) > self.max_job:
                raise BadRequest(f"job part is too large (max {self.max_job // 1024} KB)")
            self.job.extend(chunk)

    def _part_end(self) -> None:
        if self._part == "file" and self._fh is not None:
            self._fh.close()
            self._fh = None
        self._part = None

    def _end(self) -> None:
        self.ended = True

    def write(self, chunk: bytes) -> None:
        try:
            self._parser.write(chunk)
        except BadRequest:
            raise
        except ValueError:  # python_multipart parse errors; an OSError here is ours (500)
            raise BadRequest("malformed multipart body") from None

    def finish(self) -> tuple[bytes, Path]:
        try:
            self._parser.finalize()
        except ValueError:
            raise BadRequest("malformed multipart body") from None
        if not self.ended:
            raise BadRequest("incomplete multipart body")
        if self.job is None:
            raise BadRequest("missing `job` part")
        if self.path is None:
            raise BadRequest("missing `file` part")
        if self.size == 0 or self.head != ZIP_MAGIC:
            raise BadRequest("file is not a 3MF (zip) file")
        return bytes(self.job), self.path

    def discard(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        if self.path is not None:
            with contextlib.suppress(OSError):  # e.g. a scanner still holds it: .incoming is cleared next time
                self.path.unlink(missing_ok=True)


def _clear_incoming(incoming: Path) -> None:
    """Remove uploads left by a crashed run. Called only while holding the slice lock."""
    incoming.mkdir(parents=True, exist_ok=True)
    for stale in incoming.iterdir():
        if stale.is_file():
            with contextlib.suppress(OSError):
                stale.unlink(missing_ok=True)


class Redactor:
    """Replace the PC's own paths in CLI text with placeholders before it leaves the agent."""

    def __init__(self, cfg: AgentConfig, home: Path | None = None, ignore_case: bool | None = None) -> None:
        home = home or Path(os.environ.get("USERPROFILE") or Path.home())
        ignore_case = sys.platform == "win32" if ignore_case is None else ignore_case
        named = [
            (cfg.profiles_dir, "<profiles>"),
            (cfg.studio_data, "<studio-data>"),
            (cfg.studio_resources, "<studio-resources>"),
            (cfg.studio_exe.parent, "<studio>"),
            (cfg.sliced_dir, "<sliced>"),
            *([(cfg.models_dir, "<models>")] if cfg.models_dir else []),
            (home, "~"),
        ]
        self._rules = []
        for path, placeholder in sorted(named, key=lambda item: len(str(item[0])), reverse=True):
            parts = [p for p in re.split(r"[\\/]+", str(path)) if p]
            if len(parts) < 2:
                continue  # ".", "/" or "C:" alone would match far too much
            lead = r"[\\/]+" if re.match(r"[\\/]", str(path)) else ""
            pattern = lead + r"[\\/]+".join(re.escape(p) for p in parts) + r"(?![A-Za-z0-9_.-])"
            self._rules.append((re.compile(pattern, re.IGNORECASE if ignore_case else 0), placeholder))

    def __call__(self, text: str) -> str:
        for pattern, placeholder in self._rules:
            text = pattern.sub(lambda _m, p=placeholder: p, text)
        return text


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _plate_body(p: PlateResult) -> dict:
    body: dict = {
        "index": p.index,
        "minutes": round(p.minutes, 2),
        "grams": {k: round(v, 2) for k, v in p.grams_by_filament.items()},
    }
    if p.features is not None:
        body["features"] = {k: round(v, 2) for k, v in p.features.items()}
    if p.layer_height is not None:
        body["layer_height"] = p.layer_height
    return body


def _error(status: int, error: str, **extra) -> JSONResponse:
    return JSONResponse({"error": error, **extra}, status_code=status)


class SliceAgent:
    def __init__(
        self,
        cfg: AgentConfig,
        *,
        slicer: Slicer,
        pc_agent: httpx.AsyncClient,
        lease_renew_s: float,
        max_file_bytes: int,
        max_job_bytes: int,
        build_run: ProcessRun = run_process,
    ) -> None:
        self.cfg = cfg
        self.slicer = slicer
        self.pc_agent = pc_agent
        self.lease_renew_s = lease_renew_s
        self.max_file_bytes = max_file_bytes
        self.max_job_bytes = max_job_bytes
        self.busy = threading.Lock()
        self.redact = Redactor(cfg)
        self.builds = BuildRunner(
            cfg.models_dir or Path("."), cfg.uv_path, run=build_run, redact=self.redact,
            lease=lambda: Lease(self.pc_agent, self.cfg.pc_agent_token, renew_s=self.lease_renew_s),
        )

    def authorized(self, request: Request) -> bool:
        expected = self.cfg.slice_token
        scheme, _, given = request.headers.get("authorization", "").partition(" ")
        if not expected or scheme.lower() != "bearer":
            return False
        return hmac.compare_digest(given.strip().encode(), expected.encode())

    @staticmethod
    def unauthorized() -> JSONResponse:
        return JSONResponse({"error": "unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})

    async def health(self, request: Request) -> Response:
        return JSONResponse({"ok": True})

    async def slice(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        if not self.busy.acquire(blocking=False):
            return _error(409, "busy")
        try:
            return await self._slice_locked(request)
        finally:
            self.busy.release()

    async def _read_upload(self, request: Request) -> _Upload:
        kind, options = parse_options_header(request.headers.get("content-type", ""))
        boundary = options.get(b"boundary")
        if kind != b"multipart/form-data" or not boundary:
            raise BadRequest("expected multipart/form-data")
        limit = self.max_file_bytes + self.max_job_bytes + _BODY_SLACK
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            raise BadRequest("request is too large")
        incoming = self.cfg.sliced_dir / INCOMING
        _clear_incoming(incoming)
        upload = _Upload(boundary, incoming, self.max_file_bytes, self.max_job_bytes)
        total = 0
        try:
            async for chunk in request.stream():
                total += len(chunk)
                if total > limit:
                    raise BadRequest("request is too large")
                upload.write(chunk)
        except BaseException:
            upload.discard()
            raise
        return upload

    async def _slice_locked(self, request: Request) -> Response:
        upload = None
        try:
            upload = await self._read_upload(request)
            raw_job, path = upload.finish()
            job = parse_job(raw_job, self.cfg)
        except BadFilament as e:
            upload.discard()
            log.info("slice request refused: %s", e)
            return _error(400, str(e), detail=str(e))
        except BadRequest as e:
            if upload is not None:
                upload.discard()
            log.info("slice request refused: %s", _detail(str(e)))
            return _error(422, "bad_request", detail=_detail(str(e)))
        except Exception:
            if upload is not None:
                upload.discard()
            log.exception("slice upload failed unexpectedly")
            return _error(500, "slice_failed", detail="internal error in slice-agent", log_tail="")
        try:
            try:
                await anyio.to_thread.run_sync(self._prepare_bases, job)
            except UnknownFilament as e:
                text = _detail(str(e))
                log.info("slice job %s refused: %s", job.job_id, text)
                return _error(400, text, detail=text)
            t0 = time.monotonic()
            log.info("slice job %s -> %s started (%d bytes)", job.job_id, job.out_name, upload.size)
            async with Lease(self.pc_agent, self.cfg.pc_agent_token, renew_s=self.lease_renew_s):
                status, body = await anyio.to_thread.run_sync(self._slice_sync, job, path)
            log.info(
                "slice job %s finished: HTTP %s in %.1f s (%s)",
                job.job_id, status, time.monotonic() - t0, body.get("file") or body.get("detail"),
            )
            return JSONResponse(body, status_code=status)
        except SlicedFileBusy:
            log.warning("slice job %s: %s stayed open, the earlier file is kept", job.job_id, job.out_name)
            return _error(409, "busy", what="sliced_file", detail="the previous sliced file is being downloaded")
        except Exception:
            log.exception("slice job %s failed unexpectedly", job.job_id)
            return _error(500, "slice_failed", detail="internal error in slice-agent", log_tail="")
        finally:
            upload.discard()

    def _prepare_bases(self, job: Job) -> None:
        """Flatten the job's bases that are not configured ones (cached). ``UnknownFilament``."""
        for name in dict.fromkeys(job.bases):
            base_path(self.cfg, name)

    async def bases(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        return JSONResponse({"bases": await anyio.to_thread.run_sync(filament_bases, self.cfg)})

    async def studio_presets(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        return JSONResponse({"presets": await anyio.to_thread.run_sync(studio_presets.scan, self.cfg)})

    async def studio_export(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        try:
            body = json.loads(await request.body())
        except (ValueError, UnicodeDecodeError):
            return _error(422, "bad_request", detail="body must be JSON")
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("name"), str)
            or not isinstance(body.get("base"), str)
            or not isinstance(body.get("values", {}), dict)
        ):
            return _error(422, "bad_request", detail="expected {name: str, base: str, values: object}")
        if not self.busy.acquire(blocking=False):  # the export flattens its base into profiles_dir
            return _error(409, "busy", detail="a slice is running, try again when it is done")
        try:
            path = await anyio.to_thread.run_sync(
                studio_presets.export, self.cfg, body["name"], body["base"], body.get("values", {})
            )
        except FilamentKeyError as e:
            return _error(400, _detail(f"bad filament override: {e}"), detail=_detail(str(e)))
        except ValueError as e:
            return _error(409, "export_refused", detail=_detail(self.redact(str(e))))
        finally:
            self.busy.release()
        return JSONResponse({"name": body["name"], "account": path.parent.parent.name, "file": path.name})

    def _failed(self, detail: str, log_tail: str) -> dict:
        return {"error": "slice_failed", "detail": _detail(self.redact(detail)), "log_tail": self.redact(log_tail)}

    def _toolpath_bytes(self, sliced: Path, dest: Path) -> bytes | None:
        """The toolpaths of a sliced file, built when missing or older than it. Never raises."""
        try:
            if not dest.is_file() or dest.stat().st_mtime < sliced.stat().st_mtime:
                info = build_toolpaths(sliced, dest, deadline_s=TOOLPATH_DEADLINE_S)
                log.info("toolpath %s: %s", dest.name, info)
                if info is None:
                    return None
            return dest.read_bytes()  # at most 4 MB: no open handle left to block the next slice's unlink
        except Exception as e:  # noqa: BLE001 - a preview, never a reason to fail anything
            log.warning("toolpath %s failed: %s", dest.name, type(e).__name__)
            with contextlib.suppress(OSError):
                dest.unlink(missing_ok=True)
            return None

    def _lint(self, sliced: Path, plates: tuple[int, ...]) -> dict | None:
        """Linter findings per requested plate, None when there are none. Never raises."""
        found = {}
        started = time.monotonic()
        for done, plate in enumerate(plates):
            if time.monotonic() - started > LINT_DEADLINE_S:
                log.warning("lint %s: over %d s, %d plate(s) skipped", sliced.name, LINT_DEADLINE_S, len(plates) - done)
                break
            try:
                result = lint_plate(sliced, plate)
            except Exception as e:  # noqa: BLE001 - a lint is advice, never a reason to fail the slice
                log.warning("lint %s plate %s failed: %s", sliced.name, plate, type(e).__name__)
                continue
            if result is not None:
                found[str(plate)] = result
        return found or None

    def _slice_sync(self, job: Job, upload: Path) -> tuple[int, dict]:
        stale = self.cfg.sliced_dir / f"{job.out_name}{TOOLPATH_SUFFIX}"
        with contextlib.suppress(OSError):  # held open on Windows: the newer sliced file rebuilds it anyway
            stale.unlink(missing_ok=True)  # a toolpath of an earlier slice must never pass for this one
        run, final = self.slicer(
            self.cfg,
            out_name=job.out_name,
            input_3mf=upload,
            nozzle=job.nozzle,
            process_set=job.process_set,
            filament=job.filament,
            plate_type=job.plate_type,
            kit=job.kit,
            overrides=job.overrides,
            **({"filaments": job.filaments, "colors": job.colors} if len(job.filaments) > 1 else {}),
            **job.filament_kwargs(),
            **({"directive": job.directive} if job.directive is not None else {}),
            **({"layer_temps": job.layer_temps} if job.layer_temps else {}),
            **({"arrange": job.arrange} if job.arrange is not None else {}),
        )
        if final is None:
            if run.error_string and run.error_string.rstrip(".").lower() != "success":  # Studio: "Success."
                detail = run.error_string
            elif run.return_code:
                detail = f"exit code {run.return_code}"
            else:
                detail = "the slicer produced no output file"
            return 500, self._failed(detail, run.log_tail)
        try:
            result = read_output(final, job.plates[0], feature_plates=job.plates)
            check_output(result, job.nozzle, self.cfg.profile)
            present = {p.index for p in result.plates}
            for plate in job.plates:
                if plate not in present:
                    raise OutputError(f"plate {plate} is not in the sliced file")
        except OutputError as e:
            final.unlink(missing_ok=True)  # never leave a file that failed the checks to be printed
            return 500, self._failed(str(e), run.log_tail)
        wanted = set(job.plates)
        plates = [_plate_body(p) for p in result.plates if p.index in wanted]
        body = {"file": final.name, "plates": plates, "slicer_version": result.slicer_version}
        try:
            body["sha256"] = _file_sha256(final)  # the server checks the file it prints against it
        except OSError as e:
            final.unlink(missing_ok=True)
            return 500, self._failed(f"cannot hash the sliced file: {type(e).__name__}", run.log_tail)
        body["lint"] = self._lint(final, job.plates)
        body["toolpath"] = stale.name  # built when bambu-service asks: a slice or a variant never waits for it
        return 200, body

    def _sliced_path(self, name: str) -> Path | None:
        if not SLICED_RE.fullmatch(name):
            return None
        root = self.cfg.sliced_dir.resolve()
        path = (root / name).resolve()
        if path.parent != root or not path.is_file():
            return None
        return path

    async def sliced(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        path = self._sliced_path(request.path_params["name"])
        if path is None:
            return _error(404, "not_found")
        return FileResponse(path, media_type="application/octet-stream")

    async def toolpaths(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        name = request.path_params["name"]
        if not TOOLPATH_RE.fullmatch(name):
            return _error(404, "not_found")
        sliced = self._sliced_path(name[: -len(TOOLPATH_SUFFIX)] + OUT_SUFFIX)
        if sliced is None:
            return _error(404, "not_found")
        if not self.busy.acquire(blocking=False):  # a slice may be replacing the file
            return _error(409, "busy")
        try:
            data = await anyio.to_thread.run_sync(self._toolpath_bytes, sliced, sliced.with_name(name))
        finally:
            self.busy.release()
        if data is None:
            return _error(404, "not_found")
        return Response(data, media_type="application/octet-stream")

    async def models(self, request: Request) -> Response:
        """The cad-workshop models with a preview under models_dir, for bambu-service's catalog."""
        if not self.authorized(request):
            return self.unauthorized()
        found = await anyio.to_thread.run_sync(scan_models, self.cfg.models_dir)
        return JSONResponse({"models": [
            {"id": m.id, "name": m.name, "folder": m.folder, "built_at": m.built_at,
             "preview_bytes": m.preview_bytes, "has_png": m.png is not None,
             "printable": m.manifest is not None, "file_sha256": m.file_sha256, "derived": m.derived}
            for m in found
        ]})

    async def _model(self, request: Request) -> ModelFile | None:
        found = await anyio.to_thread.run_sync(scan_models, self.cfg.models_dir)
        return next((m for m in found if m.id == request.path_params["id"]), None)

    async def build(self, request: Request) -> Response:
        """Build a model that has no print manifest yet (design 14.4). 202 with its build id."""
        if not self.authorized(request):
            return self.unauthorized()
        model = await self._model(request)
        if model is None or self.cfg.models_dir is None:
            return _error(404, "not_found")
        found = await anyio.to_thread.run_sync(scan_models, self.cfg.models_dir)
        kit = (self.cfg.models_dir / model.folder / "kit.py").is_file()
        # cad.py kit rebuilds every kit of the folder and drops their manifests first: a printable
        # sibling would be put at risk, so a kit folder builds only while none of its kits prints.
        if model.manifest is not None or kit and any(m.folder == model.folder and m.manifest for m in found):
            return _error(409, "printable", detail="the model (or a kit beside it) has a print manifest already")
        if model.derived is not None:  # the build would write another model's manifest, never this one's
            return _error(409, "not_buildable", detail=DERIVED_BUILD_NOTES[model.derived])
        try:
            build_id = self.builds.start(model)
        except BuildBusy:
            return _error(409, "busy", detail="another build is running")
        return JSONResponse({"build_id": build_id}, status_code=202)

    async def calibration_build(self, request: Request) -> Response:
        """A whitelisted calibration build (filament KB stage 5B). 202 with its build id, 400 with the
        refused part, 409 while another build runs, 404 without a models folder."""
        if not self.authorized(request):
            return self.unauthorized()
        if self.cfg.models_dir is None:
            return _error(404, "not_found")
        try:
            body = json.loads(await request.body())
        except (ValueError, UnicodeDecodeError, RecursionError):
            return _error(400, "bad_request", detail="body must be JSON")
        try:
            argv, out_dir = await anyio.to_thread.run_sync(
                calibration_command, body, self.cfg.models_dir, self.cfg.uv_path
            )
        except ValueError as e:
            return _error(400, "bad_request", detail=_detail(self.redact(str(e))))
        try:
            build_id = self.builds.start_calibration(argv, out_dir)
        except BuildBusy:
            return _error(409, "busy", detail="another build is running")
        return JSONResponse({"build_id": build_id}, status_code=202)

    async def build_status(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        status = self.builds.status(request.path_params["build_id"])
        if status is None:
            return _error(404, "not_found")
        return JSONResponse(status)

    async def model_manifest(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        model = await self._model(request)
        if model is None or model.manifest is None:
            return _error(404, "not_found")
        return FileResponse(model.manifest, media_type="application/json")

    async def model_3mf(self, request: Request) -> Response:
        """The 3MF a printable model's manifest names, only from the model's own ``out/``."""
        if not self.authorized(request):
            return self.unauthorized()
        model = await self._model(request)
        data = None if model is None or model.manifest is None else read_manifest(model.manifest)
        if data is None:
            return _error(404, "not_found")
        out = model.preview.parent
        try:
            path = (out / data["file"]).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            return _error(404, "not_found")
        if path.parent != out or not path.is_file():
            return _error(404, "not_found")
        if path.stat().st_size > MODEL_FILE_MAX:
            return _error(413, "too_large")
        return FileResponse(path, media_type="application/octet-stream")

    async def model_roles(self, request: Request) -> Response:
        """The role map sidecar a model's manifest names in ``roles``, only from the model's own ``out/``."""
        if not self.authorized(request):
            return self.unauthorized()
        model = await self._model(request)
        data = None if model is None or model.manifest is None else read_manifest(model.manifest)
        named = None if data is None else data.get("roles")
        if not isinstance(named, str) or not named:
            return _error(404, "not_found")
        out = model.preview.parent
        try:
            path = (out / named).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            return _error(404, "not_found")
        if path.parent != out or not path.is_file():
            return _error(404, "not_found")
        if path.stat().st_size > SIDECAR_MAX_BYTES:
            return _error(413, "too_large")
        return FileResponse(path, media_type="application/json")

    async def model_file(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        wanted, kind = request.path_params["id"], request.path_params["kind"]
        found = await anyio.to_thread.run_sync(scan_models, self.cfg.models_dir)
        model = next((m for m in found if m.id == wanted), None)
        path = None if model is None else model.preview if kind == "preview.bin" else model.png if kind == "png" else None
        if path is None:
            return _error(404, "not_found")
        return FileResponse(path, media_type="image/png" if kind == "png" else "application/octet-stream")

    async def plate_png(self, request: Request) -> Response:
        if not self.authorized(request):
            return self.unauthorized()
        path = self._sliced_path(request.path_params["name"])
        n = request.path_params["n"]
        if path is None or not 1 <= n <= MAX_PLATES:
            return _error(404, "not_found")
        try:
            png = await anyio.to_thread.run_sync(read_plate_png, path, n)
        except OutputError:
            png = None
        if png is None:
            return _error(404, "not_found")
        return Response(png, media_type="image/png")


def create_app(
    cfg: AgentConfig,
    *,
    slicer: Slicer = slice_isolated,
    pc_agent: httpx.AsyncClient | None = None,
    lease_renew_s: float = RENEW_S,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_job_bytes: int = MAX_JOB_BYTES,
    build_run: ProcessRun = run_process,
) -> Starlette:
    http = pc_agent or httpx.AsyncClient(base_url=PC_AGENT_URL, timeout=5.0, trust_env=False)
    agent = SliceAgent(
        cfg, slicer=slicer, pc_agent=http, lease_renew_s=lease_renew_s,
        max_file_bytes=max_file_bytes, max_job_bytes=max_job_bytes, build_run=build_run,
    )

    @contextlib.asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await http.aclose()

    return Starlette(
        routes=[
            Route("/health", agent.health, methods=["GET"]),
            Route("/slice", agent.slice, methods=["POST"]),
            Route("/filament-bases", agent.bases, methods=["GET"]),
            Route("/studio-presets", agent.studio_presets, methods=["GET"]),
            Route("/studio-presets/export", agent.studio_export, methods=["POST"]),
            Route("/sliced/{name}", agent.sliced, methods=["GET"]),
            Route("/sliced/{name}/plate/{n:int}.png", agent.plate_png, methods=["GET"]),
            Route("/toolpaths/{name}", agent.toolpaths, methods=["GET"]),
            Route("/models", agent.models, methods=["GET"]),
            Route("/models/{id}/build", agent.build, methods=["POST"]),
            Route("/models/{id}/manifest", agent.model_manifest, methods=["GET"]),
            Route("/models/{id}/file", agent.model_3mf, methods=["GET"]),
            Route("/models/{id}/roles", agent.model_roles, methods=["GET"]),
            Route("/builds/{build_id}", agent.build_status, methods=["GET"]),
            Route("/calibration-builds", agent.calibration_build, methods=["POST"]),
            Route("/models/{id}/{kind}", agent.model_file, methods=["GET"]),
        ],
        lifespan=lifespan,
    )


def _log_config() -> dict:
    config = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    config["loggers"]["slice_agent"] = {"handlers": ["default"], "level": "INFO", "propagate": False}
    return config


def serve(cfg: AgentConfig) -> int:
    if not cfg.slice_token:
        print("SLICE_AGENT_TOKEN is not set: refusing to start", file=sys.stderr)
        return 2
    if not cfg.pc_agent_token:
        print("warning: PC_AGENT_TOKEN is not set, the PC may sleep during a slice", file=sys.stderr)
    host, port = cfg.listen
    uvicorn.run(
        create_app(cfg),
        host=host,
        port=port,
        log_config=_log_config(),
        server_header=False,
        proxy_headers=False,
        limit_concurrency=16,
    )
    return 0


def flatten(cfg: AgentConfig) -> int:
    paths = flatten_all(cfg)
    for path in paths:
        print(f"wrote {path}")
    print("assertions OK")
    # The owner copies these into the server's spool records (add_spool / update_spool).
    for path in paths:
        if not path.name.startswith("filament-"):
            continue
        preset = json.loads(path.read_text(encoding="utf-8-sig"))
        info = filament_tray_info(preset)
        fields = " ".join(f"{k}={'?' if v is None else v}" for k, v in info.items())
        print(f"filament {preset.get('name')}: {fields}")
    return 0


def compile_part(src: str, directive: str, dest: str) -> int:
    """Write the compiled copy of a part 3MF, for the owner's check in the Studio GUI."""
    try:
        raw = json.loads(Path(directive).read_text(encoding="utf-8"))
        write_work_copy(Path(src), parse_directive(raw), Path(dest))
    except (OSError, ValueError) as e:  # DirectiveError and bad JSON are ValueErrors
        print(f"compile failed: {e}", file=sys.stderr)
        return 1
    print(f"wrote {dest}")
    return 0


_USAGE = "usage: slice-agent flatten | serve | compile <in.3mf> <directive.json> <out.3mf>"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "compile":
        if len(args) != 4:
            print(_USAGE, file=sys.stderr)
            return 2
        return compile_part(*args[1:])
    commands = {"flatten": flatten, "serve": serve}
    if len(args) != 1 or args[0] not in commands:
        print(_USAGE, file=sys.stderr)
        return 2
    return commands[args[0]](load_config())


if __name__ == "__main__":
    raise SystemExit(main())
