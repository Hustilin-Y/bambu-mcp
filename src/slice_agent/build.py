"""Build a cad-workshop model for print on the PC, for the Mini App (design 2026-11-28, section 14.4).

Only two commands ever run: ``<uv> run cad.py kit <folder>`` for a folder with ``kit.py`` and
``<uv> run cad.py build <folder> --print-ready`` otherwise, in ``models_dir``, with the folder taken
from the agent's own model scan. Nothing from a request reaches the command line. One build at a
time, killed past its timeout. A build is done only when it wrote the model's print manifest.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import secrets
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from slice_agent.models import ModelFile

log = logging.getLogger(__name__)

BUILD_TIMEOUT_S = 600.0
TAIL_LINES = 20
KEEP_FINISHED = 10
OUTPUT_MAX = 256 * 1024  # characters of output kept from a build, its tail is what matters

ProcessRun = Callable[[list[str], Path, float], tuple[int | None, str]]


class BuildBusy(Exception):
    """Another build is running."""


def run_process(argv: list[str], cwd: Path, timeout_s: float) -> tuple[int | None, str]:
    """Run ``argv`` in ``cwd``: (exit code, output), or (None, output) when it was killed past
    ``timeout_s``. The whole process tree goes (``uv run`` starts python as a child)."""
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(  # noqa: S603 - argv is built by BuildRunner.command, never from a request
        argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace", **kwargs,
    )
    try:
        output, _ = proc.communicate(timeout=timeout_s)
        return proc.returncode, output or ""
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        with contextlib.suppress(subprocess.TimeoutExpired):
            output, _ = proc.communicate(timeout=10)
            return None, output or ""
        return None, ""


def _kill_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],  # noqa: S603, S607
                           capture_output=True, timeout=10, check=False)
    else:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        proc.kill()


@dataclass
class _Build:
    id: str
    model: ModelFile
    started: float  # monotonic
    started_wall: float
    state: str = "running"
    ended: float | None = None
    detail: str | None = None
    log_tail: str | None = None


class _NoLease:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: object) -> None:
        return None


class BuildRunner:
    """Runs one build at a time in a worker thread, under ``lease`` (keeps the PC awake)."""

    def __init__(
        self,
        models_dir: Path,
        uv: str,
        *,
        run: ProcessRun = run_process,
        timeout_s: float = BUILD_TIMEOUT_S,
        redact: Callable[[str], str] = lambda text: text,
        lease: Callable[[], Any] = _NoLease,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.models_dir = Path(models_dir)
        self.uv = uv
        self._run, self._timeout_s, self._redact, self._lease = run, timeout_s, redact, lease
        self._clock, self._wall = clock, wall
        self._builds: dict[str, _Build] = {}
        self._running: _Build | None = None
        self._tasks: set[asyncio.Task] = set()

    def command(self, model: ModelFile) -> list[str]:
        folder = model.folder
        if (self.models_dir / folder / "kit.py").is_file():
            return [self.uv, "run", "cad.py", "kit", folder]
        return [self.uv, "run", "cad.py", "build", folder, "--print-ready"]

    def start(self, model: ModelFile) -> str:
        """Start building ``model`` (from the scan) in the background. Its build id. ``BuildBusy``."""
        if self._running is not None:
            raise BuildBusy(self._running.id)
        build = _Build(secrets.token_hex(8), model, self._clock(), self._wall())
        self._running = build
        self._builds[build.id] = build
        task = asyncio.get_running_loop().create_task(self._go(build), name=f"build-{build.id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return build.id

    def status(self, build_id: str) -> dict[str, Any] | None:
        build = self._builds.get(build_id)
        if build is None:
            return None
        end = build.ended if build.ended is not None else self._clock()
        body: dict[str, Any] = {"id": build.id, "model": build.model.id, "state": build.state,
                                "elapsed_s": round(end - build.started, 1)}
        if build.detail is not None:
            body["detail"] = build.detail
        if build.log_tail is not None:
            body["log_tail"] = build.log_tail
        return body

    async def _go(self, build: _Build) -> None:
        argv = self.command(build.model)
        log.info("build %s of %s started: %s", build.id, build.model.folder, " ".join(argv[1:]))
        try:
            async with self._lease():
                code, output = await asyncio.to_thread(self._run, argv, self.models_dir, self._timeout_s)
            self._decide(build, code, output)
        except Exception as exc:  # noqa: BLE001 - a build that could not run is a failed build
            log.exception("build %s could not run", build.id)
            build.state, build.detail = "failed", f"could not run: {type(exc).__name__}"
        finally:
            build.ended = self._clock()
            self._running = None
            self._forget_old()
        log.info("build %s: %s (%s) in %.0f s", build.id, build.state, build.detail or "ok",
                 build.ended - build.started)

    def _decide(self, build: _Build, code: int | None, output: str) -> None:
        tail = "\n".join(self._redact(output[-OUTPUT_MAX:]).splitlines()[-TAIL_LINES:])
        manifest = self.models_dir / build.model.folder / "out" / f"{build.model.name}.print.json"
        try:
            fresh = manifest.is_file() and manifest.stat().st_mtime >= build.started_wall - 2
        except OSError:
            fresh = False
        if code is None:
            build.state, build.detail, build.log_tail = "failed", "timeout", tail
        elif code != 0:
            build.state, build.detail, build.log_tail = "failed", f"exit code {code}", tail
        elif not fresh:
            build.state, build.detail, build.log_tail = "failed", "no print manifest", tail
        else:
            build.state = "done"

    def _forget_old(self) -> None:
        finished = [b for b in self._builds.values() if b.state != "running"]
        for old in sorted(finished, key=lambda b: b.started)[:-KEEP_FINISHED]:
            del self._builds[old.id]
