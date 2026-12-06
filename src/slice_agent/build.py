"""Build a cad-workshop model for print on the PC, for the Mini App (design 2026-11-28, section 14.4).

Only two commands ever run for a model: ``<uv> run cad.py kit <folder>`` for a folder with ``kit.py``
and ``<uv> run cad.py build <folder> --print-ready`` otherwise, in ``models_dir``, with the folder
taken from the agent's own model scan. A calibration build (filament KB stage 5B) runs
``build calibration/<folder> --print-ready --set K=V ...`` or ``coupon <feature> --print-ready
--material M --nozzle N [--from --to --step]``, every part of it checked against the whitelist in
``calibration_command``. Nothing else from a request reaches the command line. One build at a time,
killed past its timeout. A build is done only when it wrote the model's print manifest.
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
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from slice_agent.models import MANIFEST_SUFFIX, PREVIEW_SUFFIX, ModelFile, model_id

log = logging.getLogger(__name__)

BUILD_TIMEOUT_S = 600.0
TAIL_LINES = 20
KEEP_FINISHED = 10
OUTPUT_MAX = 256 * 1024  # characters of output kept from a build, its tail is what matters

ProcessRun = Callable[[list[str], Path, float], tuple[int | None, str]]


class BuildBusy(Exception):
    """Another build is running."""


# -- calibration builds (filament KB stage 5B) -------------------------------------------------------

# folder under calibration/ -> parameter -> (kind, low, high) or ("choice", options)
CAL_MODELS: Mapping[str, Mapping[str, tuple]] = {
    "temp-tower": {"START_C": ("int", 150, 320), "STEP_C": ("int", 1, 20), "BLOCKS": ("int", 2, 12)},
    "retraction": {"VARIABLE": ("choice", ("length", "speed")), "VALUE": ("float", 0, 120)},
}
CAL_FEATURES = ("hole", "press", "slide", "magnet", "thread")
COUPON_OUT = "calibration/coupons/out"
FIT_RANGE_MM = (0.0, 2.0)
_MODEL_KEYS = {"kind", "folder", "set"}
_COUPON_KEYS = {"kind", "feature", "material", "nozzle", "from", "to", "step"}


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def _num(v: float) -> str:
    return f"{v:g}"


def _printer_toml(models_dir: Path) -> dict:
    try:
        with (models_dir / "printer.toml").open("rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        raise ValueError("printer.toml of cad-workshop could not be read") from None


def _model_argv(body: Mapping, uv: str, models_dir: Path) -> tuple[list[str], Path]:
    unknown = sorted(str(k) for k in body if k not in _MODEL_KEYS)
    if unknown:
        raise ValueError(f"unknown field: {unknown[0]}")
    folder = body.get("folder")
    if not isinstance(folder, str) or folder not in CAL_MODELS:
        raise ValueError(f"folder must be one of {', '.join(CAL_MODELS)}")
    params = body.get("set", {})
    if not isinstance(params, dict):
        raise ValueError("set must be an object of parameters")
    allowed = CAL_MODELS[folder]
    argv = [uv, "run", "cad.py", "build", f"calibration/{folder}", "--print-ready"]
    for key, value in params.items():
        rule = allowed.get(key) if isinstance(key, str) else None
        if rule is None:
            raise ValueError(f"set {key}: not a parameter of {folder} ({', '.join(allowed)})")
        if rule[0] == "choice":
            if value not in rule[1]:
                raise ValueError(f"set {key}: one of {', '.join(rule[1])}")
            text = str(value)
        else:
            kind, low, high = rule
            if not _is_number(value) or (kind == "int" and value != int(value)) or not low <= value <= high:
                raise ValueError(f"set {key}: {'an integer' if kind == 'int' else 'a number'} {low}..{high}")
            text = str(int(value)) if kind == "int" else _num(value)
        argv += ["--set", f"{key}={text}"]
    return argv, models_dir / "calibration" / folder / "out"


def _flag(argv: list[str], name: str) -> str | None:
    """The value after ``name`` in ``argv``, None without it."""
    return argv[argv.index(name) + 1] if name in argv[:-1] else None


def _coupon_argv(body: Mapping, uv: str, models_dir: Path) -> tuple[list[str], Path]:
    unknown = sorted(str(k) for k in body if k not in _COUPON_KEYS)
    if unknown:
        raise ValueError(f"unknown field: {unknown[0]}")
    feature = body.get("feature")
    if feature not in CAL_FEATURES:
        raise ValueError(f"feature must be one of {', '.join(CAL_FEATURES)}")
    printer = _printer_toml(models_dir)
    materials = sorted(k for k in (printer.get("materials") or {}) if isinstance(k, str))
    material = body.get("material")
    found = next((m for m in materials if isinstance(material, str) and m.casefold() == material.casefold()), None)
    if found is None:
        raise ValueError(f"material {material!r} is not in printer.toml, known: {', '.join(materials)}")
    nozzles = {str(k) for k in (printer.get("nozzles") or {})}
    nozzle = body.get("nozzle")
    if not _is_number(nozzle) or _num(nozzle) not in nozzles:
        raise ValueError(f"nozzle must be one of {', '.join(sorted(nozzles))}")
    argv = [uv, "run", "cad.py", "coupon", feature, "--print-ready", "--material", found, "--nozzle", _num(nozzle)]
    values = {}
    for key in ("from", "to", "step"):
        if body.get(key) is None:
            continue
        value = body[key]
        if not _is_number(value) or not FIT_RANGE_MM[0] <= value <= FIT_RANGE_MM[1]:
            raise ValueError(f"{key} must be a number of mm in {FIT_RANGE_MM[0]:g}..{FIT_RANGE_MM[1]:g}")
        if key == "step" and value <= 0:
            raise ValueError("step must be above 0")
        values[key] = value
        argv += [f"--{key}", _num(value)]
    if "from" in values and "to" in values and values["from"] > values["to"]:
        raise ValueError("from must not be above to")
    return argv, models_dir / COUPON_OUT


def calibration_command(body: object, models_dir: Path, uv: str) -> tuple[list[str], Path]:
    """The argv and out dir of a calibration build request. ``ValueError`` naming what is refused."""
    if not isinstance(body, dict):
        raise ValueError("body must be a JSON object")
    kind = body.get("kind")
    if kind == "model":
        return _model_argv(body, uv, models_dir)
    if kind == "coupon":
        return _coupon_argv(body, uv, models_dir)
    raise ValueError("kind must be model or coupon")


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
    model: ModelFile | None  # None: a calibration build, its model is known once it wrote one
    started: float  # monotonic
    started_wall: float
    state: str = "running"
    ended: float | None = None
    detail: str | None = None
    log_tail: str | None = None
    argv: list[str] | None = None  # a calibration build's command
    out_dir: Path | None = None  # where a calibration build writes its model
    made: str | None = None  # the id of the model a calibration build wrote
    material: str | None = None  # a coupon build's printer.toml material key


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
        return self._launch(_Build(secrets.token_hex(8), model, self._clock(), self._wall()))

    def start_calibration(self, argv: list[str], out_dir: Path) -> str:
        """Start a calibration build (``calibration_command``'s argv and out dir). ``BuildBusy``."""
        return self._launch(
            _Build(secrets.token_hex(8), None, self._clock(), self._wall(), argv=list(argv), out_dir=Path(out_dir),
                   material=_flag(argv, "--material"))
        )

    def _launch(self, build: _Build) -> str:
        if self._running is not None:
            raise BuildBusy(self._running.id)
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
        body: dict[str, Any] = {"id": build.id, "state": build.state, "elapsed_s": round(end - build.started, 1)}
        model = build.model.id if build.model is not None else build.made
        if model is not None:
            body["model"] = model
        if build.material is not None:
            body["material"] = build.material
        if build.detail is not None:
            body["detail"] = build.detail
        if build.log_tail is not None:
            body["log_tail"] = build.log_tail
        return body

    async def _go(self, build: _Build) -> None:
        argv = build.argv if build.argv is not None else self.command(build.model)  # type: ignore[arg-type]
        log.info("build %s started: %s", build.id, " ".join(argv[1:]))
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
        if build.model is None:
            build.made = self._new_model(build)
            fresh = build.made is not None
        else:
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

    def _new_model(self, build: _Build) -> str | None:
        """The id of the model whose manifest in the build's out dir is newest and written after the
        start, with its preview beside it (the scan lists a model by its preview). None otherwise."""
        assert build.out_dir is not None
        newest: tuple[float, Path] | None = None
        try:
            for manifest in build.out_dir.glob("*" + MANIFEST_SUFFIX):
                mtime = manifest.stat().st_mtime
                if mtime >= build.started_wall - 2 and (newest is None or mtime > newest[0]):
                    newest = (mtime, manifest)
            if newest is None:
                return None
            name = newest[1].name[: -len(MANIFEST_SUFFIX)]
            preview = newest[1].with_name(name + PREVIEW_SUFFIX)
            if not preview.is_file():
                return None
            relative = preview.resolve().relative_to(self.models_dir.resolve()).as_posix()
        except (OSError, ValueError):
            return None
        return model_id(relative)

    def _forget_old(self) -> None:
        finished = [b for b in self._builds.values() if b.state != "running"]
        for old in sorted(finished, key=lambda b: b.started)[:-KEEP_FINISHED]:
            del self._builds[old.id]
