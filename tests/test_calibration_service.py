"""Calibration runs in the service (filament KB stage 5B): orchestration, pinning, spool guard."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_service import (
    MANIFESTS,
    PLATES,
    T0,
    THREE_MF,
    FakeSlicer,
    add_spool,
    confirmations,
    harness,
    job_service,
    press,
    pressed_to_the_end,
    print_harness,
    until,
)

from bambu_mcp.jobs import JobBusy
from bambu_mcp.printgate import PrintRefused
from bambu_mcp.service import OLD_AGENT_LAYERS_TEXT
from bambu_mcp.slicer import FetchError, SliceOutcome
from bambu_mcp.store.db import Store

SUNLU = "SUNLU PETG @BBL P2S"
GENERIC = "Generic PETG @BBL P2S"
FIX = Path(__file__).parent / "fixtures" / "manifest"
MODEL = "c" * 16


def manifest(name: str, calibration: dict, body: bytes = THREE_MF) -> bytes:
    data = json.loads((FIX / f"{name}.print.json").read_text(encoding="utf-8"))
    data["calibration"] = calibration
    data["file_sha256"] = hashlib.sha256(body).hexdigest()
    return json.dumps(data).encode("utf-8")


def tower_block(temps, height=10.0):
    z = [0.0]
    for _ in temps:
        z.append(z[-1] + height)
    return {"test": "temp_tower", "variable": "nozzle_temperature",
            "sections": [{"z_from_mm": z[i], "z_to_mm": z[i + 1], "value": t} for i, t in enumerate(temps)]}


class RunSlicer(FakeSlicer):
    """slice-agent with calibration builds: each build's model is the manifest ``made`` returns."""

    def __init__(self, *outcomes, made=None, build_state="done", build_error=None, **kw):
        super().__init__(*(outcomes or (SliceOutcome("ok", file="x-1-p1.gcode.3mf", plates=PLATES,
                                                      slicer_version="02.08.02.61"),)),
                         bases=frozenset({SUNLU, GENERIC}), **kw)
        self.made = made or self.echo
        self.build_state, self.build_error = build_state, build_error
        self.builds: list[dict] = []
        self.current: bytes | None = None

    @staticmethod
    def echo(body):
        if body["kind"] == "model" and body["folder"] == "retraction":
            key = {"length": "filament_retraction_length", "speed": "filament_retraction_speed"}[body["set"]["VARIABLE"]]
            return manifest("retraction", {"test": "retraction", "variable": key, "value": body["set"]["VALUE"]})
        if body["kind"] == "model":
            s = body["set"]
            temps = [s["START_C"] - i * s["STEP_C"] for i in range(s["BLOCKS"])]
            return manifest("temp_tower", tower_block(temps))
        values = []
        v = body["from"]
        while v <= body["to"] + 1e-9:
            values.append(round(v, 3))
            v += body["step"]
        samples = [{"label": f"{x:.2f}"[1:], "value": x} for x in values]
        return manifest("coupon_press", {"test": "fit", "variable": "press_fit_mm", "samples": samples})

    async def start_calibration_build(self, body):
        if self.build_error is not None:
            raise self.build_error
        self.builds.append(body)
        self.current = self.made(body)
        return "b" * 16

    async def build_status(self, build_id):
        body = {"id": build_id, "state": self.build_state, "elapsed_s": 2.0}
        if self.build_state == "done":
            body["model"] = MODEL
            if getattr(self, "matched_material", None) and self.builds and self.builds[-1]["kind"] == "coupon":
                body["material"] = self.matched_material
        else:
            body.update(detail="exit code 1", log_tail="FAIL")
        return body

    async def fetch_model_manifest(self, model):
        assert model == MODEL
        return self.current

    async def fetch_model_3mf(self, model, dest, max_bytes=0):
        Path(dest).write_bytes(THREE_MF)

    async def fetch_model_roles(self, model):
        return None


def setup(tmp_path, slicer=None, *, linked=True):
    slicer = slicer or RunSlicer()
    service, store, _notifier = job_service(tmp_path, slicer=slicer)
    service._state = replace(service._state, nozzle_diameter=0.4)
    spool = add_spool(store)  # slot 1 (AMS 0, tray 0)
    if linked:
        store.update_spool(spool, line_id="sunlu-petg", colour_slug="black")
    return service, store, slicer, spool


async def done(service, store, run_id):
    await until(lambda: store.run(run_id).status not in ("building",), timeout=5)
    await until(lambda: not service._slice_tasks, timeout=5)
    return store.run(run_id)


def outbox(store: Store) -> list[str]:
    return [r["text"] for r in store._conn().execute("SELECT text FROM outbox ORDER BY id")]


async def test_a_retraction_run_makes_a_job_per_value(tmp_path):
    service, store, slicer, spool = setup(tmp_path)
    run = service.start_calibration_run("retraction", 1, values=[0.2, 0.4, 0.6])
    assert run.status == "building" and run.plan["values"] == [0.2, 0.4, 0.6]
    assert run.process == "0.20mm Standard @BBL P2S" and run.spool_id == spool and run.material == "PETG"
    run = await done(service, store, run.id)
    assert run.status == "ready", run.error
    assert [b["set"] for b in slicer.builds] == [{"VARIABLE": "length", "VALUE": v} for v in (0.2, 0.4, 0.6)]
    jobs = store.run_jobs(run.id)
    assert [j.value for j in jobs] == [0.2, 0.4, 0.6]
    assert all(store.job(j.job_id).status == "sliced" for j in jobs)
    assert len(slicer.requests) == 3
    for req, value in zip(slicer.requests, (0.2, 0.4, 0.6)):
        assert req.filament == SUNLU
        assert req.filament_overrides[0]["filament_retraction_length"] == value
        assert req.filament_names[0].endswith(f" cal{run.id}")
        assert req.overrides == {} or "wall_loops" not in req.overrides  # the named set, no goal base point
        assert req.compile is None and req.layer_temps == ()
    assert any(f"прогон #{run.id}" in text and "готов" in text for text in outbox(store))


async def test_a_tower_run_makes_one_job_with_layer_temps(tmp_path):
    service, store, slicer, _ = setup(tmp_path)
    run = service.start_calibration_run("temp_tower", 1)  # SUNLU PETG nozzle_c 240..260
    assert run.plan["values"] == [260, 255, 250, 245, 240]
    run = await done(service, store, run.id)
    assert run.status == "ready", run.error
    assert slicer.builds == [{"kind": "model", "folder": "temp-tower", "set": {"START_C": 260, "STEP_C": 5, "BLOCKS": 5}}]
    (req,) = slicer.requests
    assert req.filament_overrides[0]["nozzle_temperature"] == 260
    assert req.filament_overrides[0]["nozzle_temperature_initial_layer"] == 260
    assert req.layer_temps == ((10.0, 255), (20.0, 250), (30.0, 245), (40.0, 240))
    assert json.loads(req.to_json())["layer_temps"][0] == {"z_from_mm": 10.0, "temp": 255}
    (job,) = store.run_jobs(run.id)
    assert job.value is None


async def test_a_fit_run_builds_the_coupon(tmp_path):
    service, store, slicer, _ = setup(tmp_path)
    run = service.start_calibration_run("fit", 1, feature="press")
    assert run.material == "PETG" and run.variable == "press_fit_mm" and run.plan["feature"] == "press"
    run = await done(service, store, run.id)
    assert run.status == "ready", run.error
    assert slicer.builds == [{"kind": "coupon", "feature": "press", "material": "PETG", "nozzle": 0.4,
                              "from": 0.0, "to": 0.25, "step": 0.05}]
    (req,) = slicer.requests
    assert req.layer_temps == () and "filament_retraction_length" not in (req.filament_overrides[0] or {})


async def test_a_manifest_off_plan_fails_the_run(tmp_path):
    slicer = RunSlicer(made=lambda body: manifest(
        "retraction", {"test": "retraction", "variable": "filament_retraction_length", "value": 0.9}))
    service, store, slicer, _ = setup(tmp_path, slicer)
    run = await done(service, store, service.start_calibration_run("retraction", 1, values=[0.2]).id)
    assert run.status == "failed" and "0.9" in run.error
    assert store.run_jobs(run.id) == [] and slicer.requests == []


async def test_a_build_failure_fails_the_run_once(tmp_path):
    service, store, slicer, _ = setup(tmp_path, RunSlicer(build_state="failed"))
    run = await done(service, store, service.start_calibration_run("retraction", 1, values=[0.2, 0.4]).id)
    assert run.status == "failed" and "сборка" in run.error
    assert len(slicer.builds) == 1
    texts = [t for t in outbox(store) if f"прогон #{run.id}" in t]
    assert len(texts) == 1 and "не готов" in texts[0]


async def test_an_old_agent_fails_the_run_with_its_text(tmp_path):
    error = FetchError("old", "обнови slice-agent на ПК: он не умеет калибровочные сборки")
    service, store, _slicer, _ = setup(tmp_path, RunSlicer(build_error=error))
    run = await done(service, store, service.start_calibration_run("retraction", 1, values=[0.2]).id)
    assert run.status == "failed" and "обнови slice-agent" in run.error


async def test_an_old_agent_without_layer_temps(tmp_path):
    old = SliceOutcome("failed", detail="unknown job field: layer_temps")
    service, store, _slicer, _ = setup(tmp_path, RunSlicer(old))
    run = await done(service, store, service.start_calibration_run("temp_tower", 1).id)
    assert run.status == "failed"
    (job,) = store.run_jobs(run.id)
    assert store.job(job.job_id).status == "slice_failed"
    assert any(OLD_AGENT_LAYERS_TEXT in t for t in outbox(store))


async def test_run_jobs_refuse_evaluation_variants_and_settings(tmp_path):
    service, store, _slicer, _ = setup(tmp_path)
    run = await done(service, store, service.start_calibration_run("retraction", 1, values=[0.2]).id)
    (rj,) = store.run_jobs(run.id)
    with pytest.raises(ValueError, match="калибровочного прогона"):
        service.start_evaluate(rj.job_id)
    with pytest.raises(ValueError, match="калибровочного прогона"):
        await service.choose_variant(rj.job_id, 1)
    with pytest.raises(ValueError, match="калибровочного прогона"):
        await service.slice_job(rj.job_id, {"wall_loops": 4})
    with pytest.raises(ValueError, match="калибровочного прогона"):
        await service.slice_job(rj.job_id, goal="strength")
    with pytest.raises(ValueError, match="слота 1"):
        await service.slice_job(rj.job_id, slot=2)


async def test_reslicing_a_run_job_keeps_the_pinned_fields(tmp_path):
    service, store, slicer, _ = setup(tmp_path)
    run = await done(service, store, service.start_calibration_run("retraction", 1, values=[0.4]).id)
    (rj,) = store.run_jobs(run.id)
    await service.slice_job(rj.job_id)
    first, again = slicer.requests
    assert again.filament_overrides == first.filament_overrides and again.filament_names == first.filament_names
    assert again.overrides == first.overrides


async def test_an_unlinked_spool_is_refused_before_anything_is_stored(tmp_path):
    service, store, slicer, _ = setup(tmp_path, linked=False)
    with pytest.raises(ValueError, match="не привязана"):
        service.start_calibration_run("retraction", 1)
    with pytest.raises(ValueError, match="нет катушки"):
        service.start_calibration_run("retraction", 3)
    assert store.runs() == [] and slicer.builds == []


async def test_start_refusals(tmp_path):
    service, store, _slicer, _ = setup(tmp_path)
    with pytest.raises(ValueError, match="kind"):
        service.start_calibration_run("flow", 1)
    with pytest.raises(ValueError, match="feature"):
        service.start_calibration_run("fit", 1, feature="shaft")
    with pytest.raises(ValueError, match="speed"):
        service.start_calibration_run("retraction", 1, variable="speed")
    assert store.runs() == []


async def test_a_second_run_while_one_builds_is_refused(tmp_path):
    import asyncio

    gate = asyncio.Event()
    slicer = RunSlicer(gate=gate)
    service, store, _slicer, _ = setup(tmp_path, slicer)
    first = service.start_calibration_run("retraction", 1, values=[0.2])
    with pytest.raises(JobBusy, match=f"#{first.id}"):
        service.start_calibration_run("retraction", 1, values=[0.4])
    gate.set()
    await done(service, store, first.id)


async def test_a_service_start_fails_a_building_run(tmp_path):
    service, store, _slicer, spool = setup(tmp_path)
    run = store.add_run(kind="retraction", line_id="sunlu-petg", spool_id=spool, slot=1, nozzle_diameter="0.4",
                        nozzle_type="standard", material="PETG", variable="filament_retraction_length",
                        plan={"values": [0.2]}, process="0.20mm Standard @BBL P2S", now=T0)
    service._fail_interrupted_runs()
    failed = store.run(run.id)
    assert failed.status == "failed" and failed.error == "прервано остановкой сервиса"
    news = [t for t in outbox(store) if f"прогон #{run.id}" in t]
    assert len(news) == 1 and "не готов" in news[0] and "прервано остановкой сервиса" in news[0]
    key = store._conn().execute("SELECT dedupe FROM outbox WHERE text = ?", (news[0],)).fetchone()[0]
    assert key == f"calrun|{run.id}|failed"


async def test_cancel_during_a_build_stops_the_run(tmp_path):
    import asyncio

    gate = asyncio.Event()
    service, store, slicer, _ = setup(tmp_path, RunSlicer(gate=gate))
    run = service.start_calibration_run("retraction", 1, values=[0.2, 0.4])
    await until(lambda: len(slicer.requests) == 1)
    assert service.cancel_calibration_run(run.id).status == "cancelled"
    gate.set()
    await until(lambda: not service._slice_tasks, timeout=5)
    assert store.run(run.id).status == "cancelled"
    assert len(slicer.builds) == 1


async def test_cancel_before_the_job_is_made_leaves_no_job(tmp_path):
    import asyncio

    gate = asyncio.Event()
    service, store, slicer, _ = setup(tmp_path)
    real = slicer.fetch_model_3mf

    async def held(model, dest, max_bytes=0):
        await gate.wait()
        await real(model, dest, max_bytes)

    slicer.fetch_model_3mf = held
    run = service.start_calibration_run("retraction", 1, values=[0.2, 0.4])
    await until(lambda: len(slicer.builds) == 1)
    service.cancel_calibration_run(run.id)
    gate.set()
    await until(lambda: not service._slice_tasks, timeout=5)
    assert store.run(run.id).status == "cancelled"
    assert store.jobs(50) == [] and store.run_jobs(run.id) == []
    assert slicer.requests == []


def test_manifests_dir_is_the_fixture_dir():
    assert MANIFESTS.is_dir()


def bind_run(harness, job, *, status="ready") -> int:
    """A tower run of the harness spool in slot 1, with ``job`` as its job."""
    store = harness.store
    run = store.add_run(kind="temp_tower", line_id="sunlu-petg", spool_id=harness.spool, slot=1,
                        nozzle_diameter="0.4", nozzle_type="standard", material="PETG",
                        variable="nozzle_temperature", plan={"values": [250, 245]},
                        process="0.20mm Standard @BBL P2S", now=T0)
    store.add_run_job(run.id, job.id, None)
    if status != "building":
        store.set_run_status(run.id, "ready", now=T0)
    if status not in ("building", "ready"):
        store.set_run_status(run.id, status, now=T0)
    return run.id


def swap_spool(harness) -> int:
    other = harness.store.add_spool("Elegoo", "petg", "белый", "#FFFFFF", None, 550.0, 1000.0)
    harness.store.map_slot(0, 0, other)
    return other


async def test_prepare_refuses_a_run_job_after_a_spool_swap(harness):
    service, job, _printer = await print_harness(harness)
    run_id = bind_run(harness, job)
    other = swap_spool(harness)
    with pytest.raises(PrintRefused) as info:
        await service.prepare_print(job.id)
    assert f"прогон #{run_id} для катушки {harness.spool}, в слоте катушка {other}" in info.value.lines
    assert confirmations(harness.store) == 0


async def test_prepare_of_a_run_job_with_its_spool_goes_on(harness):
    service, job, _printer = await print_harness(harness)
    bind_run(harness, job)
    result = await service.prepare_print(job.id)
    assert result.confirm_id and confirmations(harness.store) == 1


@pytest.mark.parametrize("status", ["building", "cancelled", "done"])
async def test_prepare_refuses_a_job_of_a_run_that_is_not_ready(harness, status):
    service, job, _printer = await print_harness(harness)
    run_id = bind_run(harness, job, status=status)
    with pytest.raises(PrintRefused) as info:
        await service.prepare_print(job.id)
    assert any(f"прогон #{run_id}" in line for line in info.value.lines)
    assert confirmations(harness.store) == 0


async def test_the_start_press_refuses_a_run_job_after_a_swap(harness):
    service, job, _printer = await print_harness(harness)
    run_id = bind_run(harness, job)
    cid = (await service.prepare_print(job.id)).confirm_id
    swap_spool(harness)
    await press(harness, f"start:{cid}:go")
    assert await pressed_to_the_end(harness, cid) == "refused:preflight"
    assert f"прогон #{run_id}" in harness.notifier.sent[-1]["text"]
    assert harness.uploader.calls == [] and harness.links[-1].projects == []


async def test_an_unknown_nozzle_is_refused_before_anything_is_stored(tmp_path):
    service, store, _slicer, _ = setup(tmp_path)
    service._state = replace(service._state, nozzle_diameter=None)
    with pytest.raises(ValueError, match="диаметр сопла"):
        service.start_calibration_run("retraction", 1, values=[0.2])
    assert store.runs() == []


async def test_a_slice_refused_before_the_claim_names_its_reason(tmp_path, monkeypatch):
    from bambu_mcp.jobs import JobBusy as Busy

    service, store, _slicer, _ = setup(tmp_path)

    async def busy(job_id, **kw):
        raise Busy("задание уже режется")

    monkeypatch.setattr(service, "slice_job", busy)
    run = await done(service, store, service.start_calibration_run("retraction", 1, values=[0.2]).id)
    assert run.status == "failed" and "задание уже режется" in run.error
    assert "внутренняя ошибка" not in run.error


async def test_a_fit_run_takes_the_material_key_the_pc_matched(tmp_path):
    service, store, slicer, _ = setup(tmp_path)
    slicer.matched_material = "PETG"
    run = service.start_calibration_run("fit", 1, feature="press", material="petg")
    run = await done(service, store, run.id)
    assert run.status == "ready", run.error
    assert run.material == "PETG"

