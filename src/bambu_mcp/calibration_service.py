"""Calibration runs in the service (filament KB stage 5B, spec 2026-12-01 section 7).

``RunDriver.start`` checks a run synchronously (a spool linked to a catalogue line in the slot, a
nozzle with a pinned process, the planned values), stores it ``building`` and drives it in the
background: per build a whitelisted calibration build on the PC, the model it wrote turned into a
job, the job's manifest checked against the plan, the job sliced from the run's slot. The run is
``ready`` once every job is sliced, ``failed`` with a Russian reason otherwise, and one Telegram
message says which. Nothing here starts a print: each run job prints on the owner's press.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import secrets
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from bambu_mcp import jobs as jobs_module
from bambu_mcp.calibration_runs import (
    FIT_FEATURES,
    KINDS,
    RETRACTION_VARIABLES,
    TOWER_STEP_C,
    TOWER_VARIABLE,
    fit_values,
    in_plan,
    plan_retraction,
    plan_tower,
    run_process,
    values_text,
)
from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.manifest import CalibrationInfo, ManifestError, parse_manifest
from bambu_mcp.messages import md_literal
from bambu_mcp.printgate import PrintRefused
from bambu_mcp.proposal import slot_position
from bambu_mcp.slicer import FetchError
from bambu_mcp.store.models import CalibrationRun

if TYPE_CHECKING:
    from bambu_mcp.service import Service

log = logging.getLogger(__name__)

NOZZLE_TYPE = "standard"
INTERRUPTED = "прервано остановкой сервиса"
RUN_JOB_FIXED = "задание калибровочного прогона: настройки не меняются"
_MODEL_RE = re.compile(r"[0-9a-f]{16}")
_KIND_RU = {"temp_tower": "башня температур", "retraction": "ретракт", "fit": "купон посадок"}
BUILD_ERRORS = {
    "timeout": "сборка на ПК не уложилась во время",
    "no print manifest": "сборка не записала манифест печати",
}


class RunFailed(Exception):
    """A run cannot go on. ``text`` is the Russian reason stored with the run."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def kind_text(run: CalibrationRun) -> str:
    if run.variable == RETRACTION_VARIABLES["speed"]:
        return "скорость ретракта"
    return _KIND_RU.get(run.kind, run.kind)


def value_text(run: CalibrationRun, value: float | None) -> str:
    """The value a run job tests, for the proposal line."""
    if run.kind == "temp_tower":
        return values_text(run.plan.get("values") or []).replace(" step ", " шаг ") + " °C"
    if run.kind == "fit":
        return f"{md_literal(run.variable)} {values_text(run.plan.get('values') or []).replace(' step ', ' шаг ')} мм"
    if value is None:
        return ""
    unit = "мм/с" if run.variable == RETRACTION_VARIABLES["speed"] else "мм"
    return f"{value:g} {unit}"


class RunDriver:
    """Starts, drives, cancels and closes calibration runs for ``service``."""

    def __init__(self, service: Service) -> None:
        self._svc = service

    @property
    def _store(self):
        return self._svc._store

    # -- start -----------------------------------------------------------------------------------

    def start(
        self,
        kind: str,
        slot: int,
        *,
        start: float | None = None,
        stop: float | None = None,
        step: float | None = None,
        values: Sequence[float] | None = None,
        feature: str | None = None,
        material: str | None = None,
        variable: str = "length",
    ) -> CalibrationRun:
        """Check and store a run, then build and slice it in the background. ``ValueError`` (Russian)
        or ``JobBusy`` before anything is stored."""
        from bambu_mcp.jobs import JobBusy

        svc = self._svc
        if kind not in KINDS:
            raise ValueError(f"kind: один из {', '.join(KINDS)}, а не {kind!r}")
        if svc._slicer is None:
            raise ValueError("слайсер на ПК не настроен: калибровочный прогон собирается и режется там")
        building = self._store.runs(limit=50, open_only=True)
        busy = next((r for r in building if r.status == "building"), None)
        if busy is not None:
            raise JobBusy(f"прогон #{busy.id} ещё собирается, дождись его или отмени")
        ams, tray = slot_position(slot, svc._settings.profile.max_slot_number)
        spool = self._store.slot_spool(ams, tray)
        if spool is None:
            raise ValueError(f"в слоте {slot} нет катушки: привяжи катушку к слоту (map_slot)")
        if not spool.line_id:
            raise ValueError(
                f"катушка №{spool.id} в слоте {slot} не привязана к линии каталога: "
                f"привяжи её (update_spool line_id), калибровка пишется в линию"
            )
        try:
            line = catalogue_for(self._store).get(spool.line_id)
        except KeyError:
            raise ValueError(f"линии {spool.line_id} катушки №{spool.id} нет в каталоге") from None
        reported = svc.state.nozzle_diameter
        if not reported:
            raise ValueError("принтер не сообщил диаметр сопла: повтори, когда он на связи")
        nozzle = f"{reported:g}"
        process = run_process(nozzle)
        run_material = line.material
        builds: list[tuple[float | None, dict[str, Any]]]
        if kind == "temp_tower":
            by = TOWER_STEP_C if step is None else step
            temps = plan_tower(line, start, stop, by)
            plan: dict[str, Any] = {"values": list(temps), "step": int(by),
                                    "asked": {"start": start, "stop": stop, "step": step}}
            run_variable = TOWER_VARIABLE
            body = {"kind": "model", "folder": "temp-tower",
                    "set": {"START_C": temps[0], "STEP_C": int(by), "BLOCKS": len(temps)}}
            builds = [(None, body)]
        elif kind == "retraction":
            series = plan_retraction(line.material, values, start, stop, step, variable)
            run_variable = RETRACTION_VARIABLES[variable]
            plan = {"values": list(series), "asked": {"start": start, "stop": stop, "step": step,
                                                       "values": list(values) if values else None}}
            builds = [(v, {"kind": "model", "folder": "retraction", "set": {"VARIABLE": variable, "VALUE": v}})
                      for v in series]
        else:
            if feature not in FIT_FEATURES:
                raise ValueError(f"feature: один из {', '.join(FIT_FEATURES)}, а не {feature!r}")
            samples = fit_values(feature, start, stop, step)
            used_step = step if step is not None else FIT_FEATURES[feature][1][2]
            run_variable = FIT_FEATURES[feature][0]
            run_material = (material or line.material).strip()
            plan = {"values": list(samples), "feature": feature, "step": used_step,
                    "asked": {"start": start, "stop": stop, "step": step}}
            body = {"kind": "coupon", "feature": feature, "material": run_material, "nozzle": float(nozzle),
                    "from": samples[0], "to": samples[-1], "step": used_step}
            builds = [(None, body)]
        run = self._store.add_run(
            kind=kind, line_id=line.id, spool_id=spool.id, slot=slot, nozzle_diameter=nozzle,
            nozzle_type=NOZZLE_TYPE, material=run_material, variable=run_variable, plan=plan, process=process,
            now=svc._clock(),
        )
        task = asyncio.create_task(self._drive(run, builds), name=f"bambu-calrun-{run.id}")
        svc._slice_tasks.add(task)
        task.add_done_callback(svc._slice_tasks.discard)
        log.info("calibration run %d (%s) started: %d build(s)", run.id, kind, len(builds))
        return run

    # -- drive -----------------------------------------------------------------------------------

    def _still_building(self, run_id: int) -> bool:
        found = self._store.run(run_id)
        return found is not None and found.status == "building"

    async def _drive(self, run: CalibrationRun, builds: list[tuple[float | None, dict[str, Any]]]) -> None:
        svc = self._svc
        slicer = svc._slicer
        try:
            await svc._wake_pc(slicer)
            for value, body in builds:
                if not self._still_building(run.id):
                    log.info("calibration run %d stopped: no longer building", run.id)
                    return
                await self._one(run, value, body, slicer)
            moved = self._store.set_run_status(run.id, "ready", now=svc._clock(), only_from=("building",))
            if moved:
                self._tell(run, "ready")
        except RunFailed as exc:
            self._fail(run, exc.text)
        except PrintRefused as exc:
            self._fail(run, ". ".join(line.rstrip(".") for line in exc.lines))
        except FetchError as exc:
            self._fail(run, exc.text)
        except asyncio.CancelledError:
            self._fail(run, INTERRUPTED, tell=False)
            raise
        except Exception:
            log.exception("calibration run %d failed", run.id)
            self._fail(run, "внутренняя ошибка сервиса")

    async def _one(self, run: CalibrationRun, value: float | None, body: dict[str, Any], slicer: Any) -> None:
        svc = self._svc
        build_id = await slicer.start_calibration_build(body)
        status = await svc._wait_build(slicer, build_id)
        if status is None:
            raise RunFailed("сборка пропала на ПК (slice-agent перезапускался?)")
        if status["state"] == "running":
            raise RunFailed("сборка на ПК не закончилась за 11 минут")
        if status["state"] != "done":
            detail = str(status.get("detail") or "")
            raise RunFailed(BUILD_ERRORS.get(detail, f"сборка не прошла ({detail or 'без причины'})"))
        model = status.get("model")
        if not isinstance(model, str) or not _MODEL_RE.fullmatch(model):
            raise RunFailed("ПК не назвал собранную модель: обнови slice-agent на ПК")
        matched = status.get("material")
        if run.kind == "fit" and isinstance(matched, str) and matched.casefold() == run.material.casefold():
            # The printer.toml key as cad-workshop spells it: fit results are keyed by it.
            self._store.set_run_material(run.id, matched)
        manifest = await slicer.fetch_model_manifest(model)
        incoming = jobs_module.incoming_dir(svc._settings)
        path = incoming / f".cal-{secrets.token_hex(8)}.3mf"
        try:
            await slicer.fetch_model_3mf(model, path)
            roles = await svc._pc_roles(model, manifest, slicer)
            try:
                info = parse_manifest(json.loads(manifest)).calibration
            except (ValueError, ManifestError) as e:
                raise RunFailed(f"манифест сборки не читается: {e}") from None
            self._check(run, value, info)
            if not self._still_building(run.id):
                log.info("calibration run %d stopped before its job was made", run.id)
                return
            try:
                job = await asyncio.to_thread(
                    jobs_module.create_job_from_files, self._store, svc._settings, manifest, path, roles
                )
            except jobs_module.JobError as e:
                raise RunFailed(f"задание не создано: {e}") from None
        finally:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        with self._store.transaction():
            if not self._still_building(run.id):
                return  # cancelled while the job was made: the job stays a plain job
            self._store.add_run_job(run.id, job.id, value)
        try:
            sliced = await svc.slice_job(job.id, slot=run.slot)
        except (KeyError, ValueError, jobs_module.JobBusy) as e:  # refused before the claim: nothing was sliced
            reason = str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)
            raise RunFailed(f"задание {job.id} не нарезано: {reason}") from None
        if sliced.status != "sliced":
            raise RunFailed(f"задание {job.id} не нарезалось, причина в сообщении о нарезке")

    def _check(self, run: CalibrationRun, value: float | None, info: CalibrationInfo | None) -> None:
        """The built model's calibration block is the plan's, else ``RunFailed``."""
        if info is None:
            raise RunFailed("в манифесте сборки нет блока calibration: обнови cad-workshop на ПК")
        if info.test != run.kind or info.variable != run.variable:
            raise RunFailed(f"сборка записала {info.test} {info.variable}, а прогон {run.kind}")
        planned = run.plan.get("values") or []
        if run.kind == "temp_tower":
            got = [int(v) for _lo, _hi, v in info.sections]
        elif run.kind == "fit":
            got = [v for _label, v in info.samples]
        else:
            got = [info.value]
            planned = [value]
        if len(got) != len(planned) or any(abs(float(a) - float(b)) > 1e-6 for a, b in zip(got, planned)):
            shown = ", ".join(f"{v:g}" for v in got if v is not None)
            raise RunFailed(f"сборка вышла со значениями {shown}, а в плане {', '.join(f'{v:g}' for v in planned)}")

    def _fail(self, run: CalibrationRun, text: str, *, tell: bool = True) -> None:
        moved = self._store.set_run_status(run.id, "failed", now=self._svc._clock(), error=text,
                                           only_from=("building",))
        log.warning("calibration run %d failed: %s", run.id, text)
        if moved and tell:
            self._tell(run, "failed", text)

    def _tell(self, run: CalibrationRun, status: str, reason: str = "") -> None:
        fresh = self._store.run(run.id) or run
        what = f"{kind_text(fresh)} {values_text(fresh.plan.get('values') or [])}".replace(" step ", " шаг ")
        if status == "ready":
            count = len(self._store.run_jobs(run.id))
            text = (
                f"🧪 Калибровочный прогон #{run.id} готов: {what}, заданий {count}, слот {run.slot}. "
                f"Каждое задание печатается своей кнопкой после prepare\\_print. "
                f"После печати назови победителя: calibration\\_run\\_pick"
            )
        else:
            text = f"⚠️ Калибровочный прогон #{run.id} не готов: {md_literal(reason)}"
        self._svc._enqueue("calibration_run", text, f"calrun|{run.id}|{status}")

    # -- cancel and close ------------------------------------------------------------------------

    def cancel(self, run_id: int) -> CalibrationRun:
        """Cancel an open run (building or ready). A cancelled run stays cancelled. ``KeyError``,
        ``ValueError`` for a done or failed run."""
        run = self._store.run(run_id)
        if run is None:
            raise KeyError(f"no calibration run {run_id}")
        if run.status == "cancelled":
            return run
        if not self._store.set_run_status(run_id, "cancelled", now=self._svc._clock(), only_from=("building", "ready")):
            fresh = self._store.run(run_id)
            if fresh is not None and fresh.status == "cancelled":
                return fresh
            raise ValueError(f"прогон #{run_id} уже закрыт ({run.status}), отменять нечего")
        log.info("calibration run %d cancelled", run_id)
        found = self._store.run(run_id)
        assert found is not None
        return found

    def fail_interrupted(self) -> list[int]:
        """Runs left ``building`` by a stop: their background task is gone with it. The owner hears
        of each, once."""
        failed = self._store.fail_runs("building", INTERRUPTED, self._svc._clock())
        for run_id in failed:
            run = self._store.run(run_id)
            if run is not None:
                self._tell(run, "failed", INTERRUPTED)
        return failed


def pinned_value(run: CalibrationRun, value: float) -> float | int:
    """The planned value the owner named, ``ValueError`` with the planned list otherwise."""
    found = in_plan(run, value)
    if found is None:
        listed = ", ".join(f"{v:g}" for v in run.plan.get("values") or [])
        raise ValueError(f"{value:g} не было в плане прогона #{run.id}: {listed}")
    return found
