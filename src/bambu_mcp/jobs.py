"""Print jobs: intake of a CAD Workshop manifest and its 3MF, and the job's files.

A job's files live in ``data_dir/jobs/<id>/`` as ``manifest.json`` and the 3MF under
the manifest's ``file`` name. They are written into a staging folder under
``data_dir/jobs/.incoming/`` and renamed into place in the same transaction that
inserts the row, so neither a row without files nor a half written file under the
final name survives a failure.

Error messages (``JobError``) are shown to clients: they never contain server paths.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from python_multipart.multipart import MultipartParser, parse_options_header

from bambu_mcp import rolemap
from bambu_mcp.config import Settings
from bambu_mcp.manifest import (
    MAX_MANIFEST_BYTES,
    Manifest,
    ManifestError,
    load_manifest,
    parse_manifest,
    verify_file,
)
from bambu_mcp.readymade import (
    DENSITY,
    ReadyError,
    ascii_name,
    manifest_for,
    read_and_clean_3mf,
)
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Job

log = logging.getLogger(__name__)

# The service holds a job's 3MF in memory through a slice (MemoryMax 150M): 20 MB, while
# the slice-agent on the PC keeps its own 50 MB cap.
MAX_FILE_BYTES = 20 * 1024 * 1024
MANIFEST_NAME = "manifest.json"
JOBS_DIR = "jobs"
INCOMING = ".incoming"
ROLES_NOTE_FILE = "roles-note.txt"  # one line: why a role map the manifest names was not kept
STALE_INCOMING_S = 3600  # older staging entries belong to no upload in progress


class JobError(ValueError):
    """The job cannot be created. The message is safe to show to the client."""


class JobTooLarge(JobError):
    """The manifest or the 3MF is over its size cap."""


class JobBusy(Exception):
    """The job is being sliced (or evaluated) already."""


class EvaluationFailed(Exception):
    """An evaluation run failed at its baseline. The message is English, safe to show."""


@dataclass(frozen=True)
class SliceStart:
    """A claimed job whose slice runs in the background, and the slot warning it runs with."""

    job: Job
    warning: str | None  # proposal.SlotChoice.warning: a material mismatch, Russian, Markdown-escaped


def _size(n: int) -> str:
    return f"{n / (1024 * 1024):g} MB" if n >= 1024 * 1024 else f"{n} bytes"


def jobs_root(settings: Settings) -> Path:
    return Path(settings.data_dir) / JOBS_DIR


def incoming_dir(settings: Settings) -> Path:
    """Staging area for uploads and new job folders (same file system as the job folders)."""
    path = jobs_root(settings) / INCOMING
    path.mkdir(parents=True, exist_ok=True)
    return path


TOOLPATH_FILE = "toolpath.bin"  # the slice's toolpaths for the Mini App (spec 18.4)
TOOLPATH_FAILED = "toolpath.failed"  # empty: the slice named toolpaths but they did not come


def job_dir(settings: Settings, job_id: int) -> Path:
    return jobs_root(settings) / str(int(job_id))


def roles_note(settings: Settings, job_id: int) -> str | None:
    """The one line of the job's ``roles-note.txt``: why the role map its manifest names was not kept.
    None without one."""
    try:
        text = (job_dir(settings, job_id) / ROLES_NOTE_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return text.strip() or None


def role_map_state(settings: Settings, job: Job) -> str | None:
    """The job's role map for a client: ``kept`` or ``unread`` for a part whose manifest names one, None
    for any other job (a kit's roles never apply). ``unread``: not kept at intake, or its files no longer load."""
    try:
        manifest = parse_manifest(json.loads(job.manifest_json))
    except (ValueError, RecursionError):
        return None
    if manifest.kind == "kit" or manifest.roles is None:
        return None
    return "kept" if rolemap.load(job_dir(settings, job.id)) is not None else "unread"


def load_job_manifest(settings: Settings, job: Job) -> Manifest:
    return load_manifest(job_dir(settings, job.id) / MANIFEST_NAME)


def read_job_file(settings: Settings, job: Job) -> bytes:
    """The job's 3MF, as checked against the manifest sha256 at intake."""
    return (job_dir(settings, job.id) / load_job_manifest(settings, job).file).read_bytes()


def _clear_stale(incoming: Path, now: float) -> None:
    for entry in incoming.iterdir():
        with contextlib.suppress(OSError):
            if now - entry.stat().st_mtime < STALE_INCOMING_S:
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)


def _keep_roles(staging: Path, manifest: Manifest, read_roles: Callable[[Manifest], bytes] | None) -> None:
    """Keep the manifest's role map sidecar and the facts from the staged 3MF in ``staging``.

    A role map problem never refuses the job: it stays a plain job and ``roles-note.txt`` says why.
    """
    if manifest.roles is None:
        return
    try:
        if read_roles is None:
            raise JobError("the role map was not sent")
        sidecar = read_roles(manifest)
        rm = rolemap.parse_sidecar(sidecar, manifest)
        facts = rolemap.role_facts(staging / manifest.file, rm, manifest.copies)
        rolemap.save(staging, sidecar, facts)
    except Exception as exc:  # noqa: BLE001 -- zipfile and zlib raise more than ValueError. A role map never fails the job.
        reason = str(exc) if isinstance(exc, (JobError, rolemap.RoleMapError)) else type(exc).__name__
        for name in (rolemap.ROLES_FILE, rolemap.FACTS_FILE):
            for leftover in (staging / name, staging / (name + ".tmp")):
                with contextlib.suppress(OSError):
                    leftover.unlink(missing_ok=True)
        note = f"role map {manifest.roles} not kept: {reason}".replace("\n", " ")
        with contextlib.suppress(OSError):
            (staging / ROLES_NOTE_FILE).write_text(note + "\n", encoding="utf-8")
        log.info("%s (%s)", note, manifest.name)


# One intake at a time, whichever thread runs it: the role facts pass is slow, so callers on the event
# loop run intake in a worker thread (asyncio.to_thread) and this lock keeps intakes from interleaving.
_INTAKE_LOCK = threading.Lock()


def _create(
    store: Store,
    settings: Settings,
    manifest_bytes: bytes,
    read_file: Callable[[Manifest], bytes],
    read_roles: Callable[[Manifest], bytes] | None = None,
) -> Job:
    with _INTAKE_LOCK:
        return _create_locked(store, settings, manifest_bytes, read_file, read_roles)


def _create_locked(
    store: Store,
    settings: Settings,
    manifest_bytes: bytes,
    read_file: Callable[[Manifest], bytes],
    read_roles: Callable[[Manifest], bytes] | None,
) -> Job:
    if len(manifest_bytes) > MAX_MANIFEST_BYTES:
        raise JobTooLarge(f"manifest is too large (max {_size(MAX_MANIFEST_BYTES)})")
    incoming = incoming_dir(settings)
    _clear_stale(incoming, time.time())
    staging = Path(tempfile.mkdtemp(prefix="job-", dir=incoming))
    final: Path | None = None
    try:
        manifest_path = staging / MANIFEST_NAME
        manifest_path.write_bytes(manifest_bytes)
        try:
            manifest = load_manifest(manifest_path)
        except ManifestError as exc:
            raise JobError(str(exc)) from None
        # Windows drops trailing dots and spaces and ignores case.
        if manifest.file.rstrip(". ").lower() == MANIFEST_NAME:
            raise JobError(f"manifest file may not be named {MANIFEST_NAME}")
        _refuse_failed_checks(manifest)
        file_bytes = read_file(manifest)
        if len(file_bytes) > MAX_FILE_BYTES:
            raise JobTooLarge(f"{manifest.file} is too large (max {_size(MAX_FILE_BYTES)})")
        try:
            verify_file(manifest, file_bytes)
        except ManifestError as exc:
            raise JobError(str(exc)) from None
        (staging / manifest.file).write_bytes(file_bytes)
        _keep_roles(staging, manifest, read_roles)

        with store.transaction():
            job_id = store.add_job(
                manifest.name,
                manifest.kind,
                manifest_bytes.decode("utf-8"),  # load_manifest has decoded it already
                manifest.file_sha256,
                datetime.now(UTC),
            )
            final = job_dir(settings, job_id)
            if final.exists():
                # No row owns it: left by a crash between the rename and the commit.
                log.warning("job %d: replacing an orphaned job folder", job_id)
                shutil.rmtree(final)
            os.replace(staging, final)
    except BaseException:
        # Any failure here means the transaction did not commit: no row owns `final`.
        shutil.rmtree(staging, ignore_errors=True)
        if final is not None:
            shutil.rmtree(final, ignore_errors=True)
        raise
    log.info("job %d created: %s (%s, %d bytes)", job_id, manifest.name, manifest.kind, len(file_bytes))
    job = store.job(job_id)
    assert job is not None
    return job


def _refuse_failed_checks(manifest: Manifest) -> None:
    """A model cad-workshop marked ``checks.failed`` (the whole model or one kit plate) is not printed."""
    where = ""
    if manifest.checks.get("failed") is not True:
        failed = [p.index for p in manifest.plates if p.checks.get("failed") is True]
        if not failed:
            return
        where = " (plate " + ", ".join(str(i) for i in failed) + ")"
    raise JobError(f"the model failed its checks in cad-workshop{where}: fix and rebuild")


def create_job_from_bytes(
    store: Store, settings: Settings, manifest_bytes: bytes, file_bytes: bytes, roles: bytes | None = None
) -> Job:
    """A job from an uploaded manifest and 3MF (and the role map sidecar when sent).
    Raises ``JobError`` (safe message)."""
    return _create(store, settings, manifest_bytes, lambda _m: file_bytes, lambda _m: _sent(roles))


def create_job_from_files(
    store: Store, settings: Settings, manifest_bytes: bytes, file_path: Path, roles: bytes | None = None
) -> Job:
    """A job from a manifest and a 3MF already on disk (a PC model streamed by the service)."""
    return _create(
        store, settings, manifest_bytes,
        lambda m: _read_capped(Path(file_path), MAX_FILE_BYTES, m.file), lambda _m: _sent(roles),
    )


def _sent(roles: bytes | None) -> bytes:
    if roles is None:
        raise JobError("the role map was not sent")
    return roles


def _read_capped(path: Path, cap: int, what: str) -> bytes:
    try:
        if not path.is_file():
            raise JobError(f"{what} is not a regular file")
        with path.open("rb") as fh:
            data = fh.read(cap + 1)
    except OSError as exc:
        raise JobError(f"cannot read {what}: {type(exc).__name__}") from None
    if len(data) > cap:
        raise JobTooLarge(f"{what} is too large (max {_size(cap)})")
    return data


def _inside(path: Path, root: Path, what: str) -> Path:
    """``path`` with every link resolved, refused unless it stays inside ``root``."""
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError):
        raise JobError(f"{what} not found") from None
    if not resolved.is_relative_to(root):
        raise JobError(f"{what} is outside the allowed jobs root")
    return resolved


def create_job_from_path(
    store: Store, settings: Settings, manifest_path: Path, allowed_root: Path
) -> Job:
    """A job from a manifest on this machine and the 3MF next to it.

    Both must resolve (links followed) inside ``allowed_root``. A relative
    ``manifest_path`` is taken relative to ``allowed_root``.
    """
    try:
        root = Path(allowed_root).resolve(strict=True)
    except (OSError, RuntimeError):
        raise JobError("the allowed jobs root does not exist") from None
    manifest_file = _inside(root / Path(manifest_path), root, "manifest")
    manifest_bytes = _read_capped(manifest_file, MAX_MANIFEST_BYTES, "manifest")

    def read_file(m: Manifest) -> bytes:
        file_path = _inside(manifest_file.parent / m.file, root, m.file)
        return _read_capped(file_path, MAX_FILE_BYTES, m.file)

    def read_roles(m: Manifest) -> bytes:
        assert m.roles is not None
        return _read_capped(_inside(manifest_file.parent / m.roles, root, m.roles), rolemap.SIDECAR_MAX_BYTES, m.roles)

    job = _create(store, settings, manifest_bytes, read_file, read_roles)
    _keep_preview(settings, job, manifest_file.parent, root)
    return job


PREVIEW_MAX = 8 * 1024 * 1024


def _keep_preview(settings: Settings, job: Job, folder: Path, root: Path) -> None:
    """Copy ``<name>.preview.bin`` from beside the job's 3MF (cad.py build writes it) into the job's
    folder, for the Mini App's 3D view. A missing or unreadable one is fine: the job works without."""
    try:
        name = load_job_manifest(settings, job).file
        if not name.lower().endswith(".3mf"):
            return
        source = _inside(folder / (name[: -len(".3mf")] + ".preview.bin"), root, "preview")
        if source.stat().st_size > PREVIEW_MAX:
            return
        shutil.copyfile(source, job_dir(settings, job.id) / "preview.bin")
    except (JobError, OSError, ManifestError):
        return


# -- HTTP upload ---------------------------------------------------------------------


class JobUpload:
    """Streaming parser for ``POST /jobs``: parts ``manifest`` and ``file``, each exactly once, and an optional ``roles`` (the role map sidecar).

    ``manifest`` goes into a capped buffer, ``file`` straight to a temp file in
    ``dest``. Client file names are ignored. Raises ``JobTooLarge`` past a cap and
    ``JobError`` for anything else wrong with the body.
    """

    def __init__(
        self, boundary: bytes, dest: Path, max_file: int, max_manifest: int, max_roles: int = rolemap.SIDECAR_MAX_BYTES
    ) -> None:
        self.dest, self.max_file, self.max_manifest, self.max_roles = dest, max_file, max_manifest, max_roles
        self.manifest: bytearray | None = None
        self.roles: bytearray | None = None
        self.path: Path | None = None
        self.size = 0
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
        if kind != b"form-data" or name not in (b"manifest", b"file", b"roles"):
            raise JobError("only the parts `manifest`, `file` and `roles` are accepted")
        if name == b"file":
            if self.path is not None:
                raise JobError("more than one `file` part")
            fd, path = tempfile.mkstemp(prefix="upload-", suffix=".part", dir=self.dest)
            self.path = Path(path)
            self._fh = os.fdopen(fd, "wb")
            self._part = "file"
        elif name == b"roles":
            if self.roles is not None:
                raise JobError("more than one `roles` part")
            self.roles = bytearray()
            self._part = "roles"
        else:
            if self.manifest is not None:
                raise JobError("more than one `manifest` part")
            self.manifest = bytearray()
            self._part = "manifest"

    def _part_data(self, data: bytes, start: int, end: int) -> None:
        chunk = data[start:end]
        if self._part == "file":
            self.size += len(chunk)
            if self.size > self.max_file:
                raise JobTooLarge(f"file is too large (max {_size(self.max_file)})")
            self._fh.write(chunk)
        elif self._part == "roles":
            if len(self.roles) + len(chunk) > self.max_roles:
                raise JobTooLarge(f"roles is too large (max {_size(self.max_roles)})")
            self.roles.extend(chunk)
        elif self._part == "manifest":
            if len(self.manifest) + len(chunk) > self.max_manifest:
                raise JobTooLarge(f"manifest is too large (max {_size(self.max_manifest)})")
            self.manifest.extend(chunk)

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
        except JobError:
            raise
        except ValueError:  # python_multipart parse errors; an OSError here is ours (500)
            raise JobError("malformed multipart body") from None

    def finish(self) -> tuple[bytes, Path]:
        try:
            self._parser.finalize()
        except ValueError:
            raise JobError("malformed multipart body") from None
        if not self.ended:
            raise JobError("incomplete multipart body")
        if self.manifest is None:
            raise JobError("missing `manifest` part")
        if self.path is None:
            raise JobError("missing `file` part")
        return bytes(self.manifest), self.path

    def discard(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        if self.path is not None:
            with contextlib.suppress(OSError):  # stale entries are cleared at the next intake
                self.path.unlink(missing_ok=True)


def ready_job_parts(data: bytes, original_name: str, name: str | None = None) -> tuple[bytes, bytes]:
    """(manifest bytes, cleaned 3MF) for a ready 3MF. ``JobError`` with the Russian reason."""
    try:
        info, clean = read_and_clean_3mf(data)
    except ReadyError as exc:
        raise JobError(exc.text) from None
    except ValueError as exc:  # a malformed value the reader did not name: a refusal, never a traceback
        log.warning("ready 3MF %s refused: %s", original_name, exc)
        raise JobError("файл 3MF испорчен: в нём неверное значение") from None
    except Exception:  # a broken archive or one shaped to trip the reader: the log has what and where
        log.exception("ready 3MF %s could not be read", original_name)
        raise JobError("файл 3MF испорчен: не читается") from None
    title = name or Path(original_name).stem
    file = f"{ascii_name(title)}.3mf"
    manifest = manifest_for(
        info,
        title,
        file,
        hashlib.sha256(clean).hexdigest(),
        hashlib.sha256(data).hexdigest(),
        original_name,
        DENSITY,
    )
    return json.dumps(manifest, ensure_ascii=False).encode("utf-8"), clean


def create_job_from_3mf(
    store: Store, settings: Settings, path: Path, allowed_root: Path, name: str | None = None
) -> Job:
    """A job from a ready 3MF (MakerWorld and the like) inside ``allowed_root``: the file is
    cleaned of its author's process settings and gets a manifest built from its contents."""
    try:
        root = Path(allowed_root).resolve(strict=True)
    except (OSError, RuntimeError):
        raise JobError("the ready 3MF root does not exist") from None
    file_path = _inside(root / Path(path), root, "3MF")
    data = _read_capped(file_path, MAX_FILE_BYTES, "3MF")
    manifest_bytes, clean = ready_job_parts(data, Path(path).name, name)
    return _create(store, settings, manifest_bytes, lambda _m: clean)
