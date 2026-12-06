"""Builds of PC models and jobs from catalog models (design 2026-11-28, sections 14.4 and 14.5)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from roles_fixtures import part

from bambu_mcp import rolemap
from bambu_mcp.config import Settings
from bambu_mcp.jobs import ROLES_NOTE_FILE, JobBusy, job_dir
from bambu_mcp.printer.state import PrinterState
from bambu_mcp.service import Service
from bambu_mcp.slicer import FetchError
from bambu_mcp.store.db import Store
from test_service import (
    SECRETS,
    THREE_MF,
    TRAYS,
    T0,
    Camera,
    Clock,
    FakeLink,
    FakeSlicer,
    FakeWaker,
    RecordingNotifier,
    Sleeps,
    manifest_for,
    until,
)

SHA = json.loads(manifest_for())["file_sha256"]
PC_ID = "a" * 16


class ModelSlicer(FakeSlicer):
    """slice-agent with one PC model, builds and model files. Never a network call."""

    def __init__(self, *, printable=False, build_states=("running", "done"), build_error=None):
        super().__init__()
        self.printable = printable
        self.build_states = list(build_states)
        self.build_error = build_error
        self.builds: list[str] = []
        self.status_calls = 0
        self.manifests = 0
        self.files: list[Path] = []

    async def list_models(self):
        return [{"id": PC_ID, "name": "lamp", "folder": "parts/lamp", "built_at": 100.0, "preview_bytes": 8,
                 "has_png": False, "printable": self.printable, "file_sha256": SHA if self.printable else None}]

    async def fetch_model_file(self, model, kind, dest, max_bytes=0):
        Path(dest).write_bytes(b"CWPVlamp")

    async def start_build(self, model):
        if self.build_error is not None:
            raise self.build_error
        self.builds.append(model)
        return "b" * 16

    async def build_status(self, build_id):
        self.status_calls += 1
        state = self.build_states.pop(0) if len(self.build_states) > 1 else self.build_states[0]
        body = {"id": build_id, "model": PC_ID, "state": state, "elapsed_s": 3.0}
        if state == "failed":
            body.update(detail="exit code 1", log_tail="FAIL: wall 0.8 mm < 1.2 mm")
        if state == "done":
            self.printable = True
        return body

    async def fetch_model_manifest(self, model):
        self.manifests += 1
        return manifest_for()

    async def fetch_model_3mf(self, model, dest, max_bytes=0):
        Path(dest).write_bytes(THREE_MF)
        self.files.append(Path(dest))


def model_service(tmp_path, slicer=None, waker=None):
    root = tmp_path / "cad"
    root.mkdir(exist_ok=True)
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    settings = Settings(data_dir=tmp_path / "data", jobs_root_allowed=root, power_w={"PLA": 200.0, "PETG": 230.0})
    service = Service(
        SECRETS, settings, store, RecordingNotifier(), FakeLink, Camera(), clock=Clock(T0), sleep=Sleeps(),
        slicer=slicer or ModelSlicer(), waker=waker or FakeWaker(),
    )
    service._state = replace(PrinterState.empty(), trays=TRAYS)
    return service, store, root


def server_model(root: Path, *, printable=True) -> None:
    out = root / "parts" / "bracket" / "out"
    out.mkdir(parents=True)
    manifest = json.loads(manifest_for())
    stem = manifest["file"].removesuffix(".3mf")  # cad.py names the preview after the 3MF
    (out / f"{stem}.preview.bin").write_bytes(b"CWPVbracket")
    if printable:
        (out / f"{stem}.print.json").write_text(json.dumps(manifest), encoding="utf-8")
        (out / manifest["file"]).write_bytes(THREE_MF)


def server_id(service) -> str:
    return next(e["id"] for e in service.catalog.entries() if e["source"] == "server")


async def finished(service, model_id):
    await until(lambda: service.model_tasks().get(model_id, {}).get("state") not in (None, "running"), timeout=5)
    return service.model_tasks()[model_id]


# -- builds ----------------------------------------------------------------------------------------


async def test_a_pc_model_builds_and_the_catalog_syncs(tmp_path):
    slicer, waker = ModelSlicer(), FakeWaker()
    service, store, _ = model_service(tmp_path, slicer, waker)
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    assert service.model_tasks()["p-" + PC_ID]["state"] == "running"
    task = await finished(service, "p-" + PC_ID)
    assert task["kind"] == "build" and task["state"] == "done"
    assert slicer.builds == [PC_ID] and waker.budgets == [120]
    assert service.catalog.resolve("p-" + PC_ID)["printable"] is True  # synced before "done"
    store.close()


async def test_a_failed_build_carries_its_reason_and_tail(tmp_path):
    slicer = ModelSlicer(build_states=("running", "failed"))
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    task = await finished(service, "p-" + PC_ID)
    assert task["state"] == "failed"
    assert task["error"] == "сборка не прошла проверки модели"
    assert task["log_tail"] == "FAIL: wall 0.8 mm < 1.2 mm"
    store.close()


async def test_a_build_that_never_ends_is_given_up(tmp_path):
    slicer = ModelSlicer(build_states=("running",))
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    task = await finished(service, "p-" + PC_ID)
    assert task["state"] == "failed" and "не закончилась" in task["error"]
    store.close()


async def test_a_refused_build_says_why(tmp_path):
    slicer = ModelSlicer(build_error=FetchError("busy", "на ПК уже идёт сборка"))
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    task = await finished(service, "p-" + PC_ID)
    assert task["state"] == "failed" and task["error"] == "на ПК уже идёт сборка"
    store.close()


async def test_only_unprintable_pc_models_build(tmp_path):
    service, store, root = model_service(tmp_path, ModelSlicer(printable=True))
    server_model(root, printable=False)
    await service.sync_models()
    with pytest.raises(ValueError, match="модель с ПК"):
        service.start_build(server_id(service))
    with pytest.raises(ValueError, match="уже готова"):
        service.start_build("p-" + PC_ID)
    with pytest.raises(KeyError):
        service.start_build("p-" + "0" * 16)
    store.close()


async def test_one_build_at_a_time(tmp_path):
    slicer = ModelSlicer(build_states=("running",))
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    with pytest.raises(JobBusy):
        service.start_build("p-" + PC_ID)
    await finished(service, "p-" + PC_ID)
    store.close()


# -- jobs from models --------------------------------------------------------------------------


async def test_a_server_model_makes_a_job_at_once(tmp_path):
    service, store, root = model_service(tmp_path)
    server_model(root)
    job_id = await service.start_model_job(server_id(service))
    job = store.job(job_id)
    assert job is not None and job.status == "new" and job.file_sha256 == SHA
    assert (job_dir(service._settings, job_id) / "preview.bin").read_bytes() == b"CWPVbracket"
    store.close()


async def test_a_pc_model_makes_a_job_in_the_background(tmp_path):
    slicer, waker = ModelSlicer(printable=True), FakeWaker()
    service, store, _ = model_service(tmp_path, slicer, waker)
    await service.sync_models()
    assert await service.start_model_job("p-" + PC_ID) is None
    task = await finished(service, "p-" + PC_ID)
    assert task["kind"] == "job" and task["state"] == "done"
    job = store.job(task["job_id"])
    assert job.file_sha256 == SHA and waker.budgets == [120]
    assert (job_dir(service._settings, job.id) / "preview.bin").read_bytes() == b"CWPVlamp"
    assert not any(p.exists() for p in slicer.files)  # the streamed 3MF was moved or removed
    store.close()


async def test_the_same_model_twice_gives_the_same_job_without_waking(tmp_path):
    slicer, waker = ModelSlicer(printable=True), FakeWaker()
    service, store, _ = model_service(tmp_path, slicer, waker)
    await service.sync_models()
    await service.start_model_job("p-" + PC_ID)
    first = (await finished(service, "p-" + PC_ID))["job_id"]
    assert await service.start_model_job("p-" + PC_ID) == first
    assert waker.budgets == [120] and slicer.manifests == 1
    store.close()


async def test_a_printed_job_is_not_reused(tmp_path):
    service, store, root = model_service(tmp_path)
    server_model(root)
    first = await service.start_model_job(server_id(service))
    row = store.open_print(("bracket", "1", None), T0, "job")
    store.set_print_fields(row, job_id=first)
    assert store.job_printed(first)
    assert await service.start_model_job(server_id(service)) != first
    store.close()


async def test_a_job_needs_a_printable_model(tmp_path):
    service, store, root = model_service(tmp_path, ModelSlicer(printable=False))
    server_model(root, printable=False)
    await service.sync_models()
    with pytest.raises(ValueError, match="не готова к печати"):
        await service.start_model_job(server_id(service))
    with pytest.raises(ValueError, match="не готова к печати"):
        await service.start_model_job("p-" + PC_ID)
    store.close()


async def test_a_pc_job_while_one_is_made_is_pending(tmp_path):
    slicer = ModelSlicer(printable=True)
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    assert await service.start_model_job("p-" + PC_ID) is None
    assert await service.start_model_job("p-" + PC_ID) is None  # the same creation, not a second one
    await finished(service, "p-" + PC_ID)
    assert slicer.manifests == 1
    store.close()


# -- slot before an evaluation, evaluation progress (14.6) --------------------------------------

from bambu_mcp.proposal import SlotUnusable  # noqa: E402
from test_service import STRENGTH_HINTS, EvalSlicer, add_job, add_spool, job_service  # noqa: E402


async def test_a_slot_stored_before_an_evaluation_is_used(tmp_path):
    slicer = EvalSlicer()
    service, store, notifier = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    await service.start_evaluate(job.id, slot=1)
    assert store.job(job.id).slot == 1
    with pytest.raises(SlotUnusable):
        service.start_evaluate(job.id, slot=0)  # no spool on the external holder here
    assert store.job(job.id).slot == 1


async def test_a_refused_evaluation_keeps_the_slot(tmp_path):
    service, store, _ = job_service(tmp_path, EvalSlicer())
    add_spool(store)
    kit = add_job(store, service._settings, kind="kit")
    with pytest.raises(ValueError):
        service.start_evaluate(kit.id, slot=1)
    part = add_job(store, service._settings, hints=STRENGTH_HINTS)
    with pytest.raises(ValueError):
        service.start_evaluate(part.id, goal="rocket", slot=1)
    assert store.job(kit.id).slot is None and store.job(part.id).slot is None
    store.close()


async def test_evaluation_progress_is_visible_while_it_runs(tmp_path):
    seen = []

    class Watching(EvalSlicer):
        async def slice(self, job, file_bytes):
            seen.append(service.eval_progress(job.job_id))
            return await super().slice(job, file_bytes)

    slicer = Watching()
    service, store, _ = job_service(tmp_path, slicer)
    add_spool(store)
    job = add_job(store, service._settings, hints=STRENGTH_HINTS)
    assert service.eval_progress(job.id) is None
    await service.evaluate(job.id)
    assert [p["done"] for p in seen] == list(range(len(seen)))
    assert all(p["total"] == len(seen) for p in seen)
    last = seen[-1]["variants"]
    assert len(last) == len(seen) - 1 and {"n", "minutes", "grams", "cost"} <= set(last[0])
    assert service.eval_progress(job.id) is None  # dropped when the run ends
    store.close()


async def test_a_build_survives_a_failed_status_read(tmp_path):
    class Blip(ModelSlicer):
        async def build_status(self, build_id):
            if self.status_calls == 0:
                self.status_calls += 1
                raise FetchError("blip", "ПК не ответил")
            return await super().build_status(build_id)

    slicer = Blip(build_states=("done",))
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    assert (await finished(service, "p-" + PC_ID))["state"] == "done"
    store.close()


async def test_a_build_gives_up_after_several_failed_reads(tmp_path):
    class Gone(ModelSlicer):
        async def build_status(self, build_id):
            raise FetchError("down", "ПК не ответил")

    service, store, _ = model_service(tmp_path, Gone())
    await service.sync_models()
    service.start_build("p-" + PC_ID)
    task = await finished(service, "p-" + PC_ID)
    assert task["state"] == "failed" and task["error"] == "ПК не ответил"
    store.close()


# -- the role map of a PC model --------------------------------------------------------------

class PartSlicer(ModelSlicer):
    """A PC model that is a cad-workshop part, with or without a role map to give."""

    def __init__(self, tmp_path, *, names_roles=True, roles="ok"):
        super().__init__(printable=True)
        self.model, self.sidecar, manifest = part(tmp_path / "pc")
        if names_roles:
            manifest["roles"] = "box.roles.json"
        self.manifest = json.dumps(manifest).encode()
        self.roles = roles
        self.roles_asked = 0

    async def fetch_model_manifest(self, model):
        return self.manifest

    async def fetch_model_3mf(self, model, dest, max_bytes=0):
        Path(dest).write_bytes(self.model.read_bytes())

    async def fetch_model_roles(self, model):
        self.roles_asked += 1
        if self.roles == "error":
            raise FetchError("down", "ПК не отдал карту ролей")
        return None if self.roles == "none" else self.sidecar


@pytest.mark.parametrize(
    ("kwargs", "kept", "asked"),
    [({}, True, 1), ({"roles": "none"}, False, 1), ({"roles": "error"}, False, 1), ({"names_roles": False}, False, 0)],
    ids=["kept", "agent-has-none", "agent-errors", "manifest-names-none"],
)
async def test_a_pc_job_keeps_the_role_map(tmp_path, kwargs, kept, asked):
    (tmp_path / "pc").mkdir()
    slicer = PartSlicer(tmp_path, **kwargs)
    service, store, _ = model_service(tmp_path, slicer)
    await service.sync_models()
    assert await service.start_model_job("p-" + PC_ID) is None
    await finished(service, "p-" + PC_ID)
    job_id = service.model_tasks()["p-" + PC_ID]["job_id"]
    folder = job_dir(service._settings, job_id)
    assert (rolemap.load(folder) is not None) is kept
    assert (folder / ROLES_NOTE_FILE).exists() is (not kept and "names_roles" not in kwargs)
    assert slicer.roles_asked == asked
    store.close()


async def test_a_server_model_job_reads_its_facts_off_the_event_loop(tmp_path, monkeypatch):
    import asyncio

    from bambu_mcp import jobs as jobs_module

    seen: list[bool] = []
    real = jobs_module.create_job_from_path

    def recording(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append(True)
        except RuntimeError:
            seen.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(jobs_module, "create_job_from_path", recording)
    service, store, root = model_service(tmp_path)
    server_model(root)
    first, second = await asyncio.gather(
        service.start_model_job(server_id(service)), service.start_model_job(server_id(service))
    )
    assert first == second  # two presses at once still give one job
    assert seen == [False]
    store.close()
