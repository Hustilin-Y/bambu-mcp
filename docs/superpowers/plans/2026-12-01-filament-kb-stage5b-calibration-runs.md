# Filament KB stage 5, part B: calibration runs in bambu-mcp — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner starts a calibration run (temperature tower, retraction series, fit coupon) for
the spool in a slot; bambu-mcp builds the model on the PC, makes and slices the jobs with the value
under test, records the plan, guards each print against a swapped spool, and turns the owner's pick
into a calibration (or fit) record.

**Architecture:** The print manifest gets an optional `calibration` block (part A writes it). The
slice-agent gains a whitelisted calibration build endpoint and per-layer `M104` injection into its
work copy of the 3MF. The service keeps runs in three new tables (schema v22), drives a run as a
background task in a new module `calibration_service.py`, pins the process for run jobs, and adds a
spool guard to both pre-flight points. Four MCP tools plus one read tool expose it.

**Tech Stack:** Python 3.12, FastMCP, SQLite (forward-only migrations), httpx, Starlette (slice-agent),
pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md`, section 7 "Stage 5
decisions" (binding), plus sections 3 and 4 (calibrations, presets) for the record it writes.
Part A plan: `docs/superpowers/plans/2026-12-01-filament-kb-stage5a-cad-models.md` (the manifest
block contract and the model parameter names are defined there).

## Global Constraints

- Branch from `dev`, PR into `dev`, changelog fragment `changes/<branch>.md`.
- Owner-facing text Russian, no em dash, no semicolon. Code, docs, commits English.
- Every new MCP tool declares all four hints (`READ`, `WRITE`, `WRITE_IDEMPOTENT` presets in mcp_server).
- DB: forward-only migration 22 in `store/db.py`, existing rows untouched.
- Nothing here starts, resumes or stops a print. A print starts only on the owner's Telegram press
  (spec 2026-11-22 sections 9 and 16); the spool guard only adds a refusal.
- Slice-agent runs on Windows: pathlib, files it writes are written by its own process.
- Owner data (runs, fit results) only in the service DB.
- Run jobs: default process for the nozzle, no goal, no variant, no last-job settings (spec item 12).
- Allowed per-layer command: only `M104 S<int>` with the int in the registry range of
  `nozzle_temperature` (150..320).
- Default values (spec item 8): tower from the line's `nozzle_c` range, hottest first, step 5 °C,
  clamped to 150..320. Retraction length by material: PLA 0.2..1.2, PETG and all others 0.2..1.4,
  step 0.2. Fit: the coupon's own default range.
- A run needs a spool linked to a catalogue line (`line_id`) in the chosen slot; tower and
  retraction write `calibrations` (scope `line` by default), fit writes `fit_results`.
- Fit coupon features in scope: `hole`, `press`, `slide`, `magnet`, `thread`.

## Review Focus

1. The service restarts while a run is building or slicing: the run must end `failed` with a reason
   on start (like `_fail_interrupted_jobs`), never stay `building` forever. Test in Task B6.
2. A run job sliced again by the owner with `slice_job` (other slot, explicit settings): the run
   pinning still applies (process, value, layer temps), explicit settings are refused. Test in B6.
3. The owner picks a value that was not in the run's plan (typo "0.7" in a 0.2-step series):
   refused with the planned list. Test in B8.
4. The tower's line has no `nozzle_c` range and no start given: refused with a request for
   `start`/`stop`, not a crash. Test in B5.
5. An older slice-agent without `layer_temps` or the calibration build route: a Russian "обнови
   slice-agent" message, not a raw HTTP error. Tests in B2 and B3.

---

### Task B1: manifest `calibration` block (consumer side)

**Files:**
- Modify: `src/bambu_mcp/manifest.py` (new dataclass, field on `Manifest`, parsing in `parse_manifest`)
- Create: `tests/fixtures/manifest/temp_tower.print.json`, `retraction.print.json`, `coupon_press.print.json`
- Test: `tests/test_manifest.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class CalibrationInfo: test: str; variable: str;
  sections: tuple[tuple[float, float, float], ...] = (); value: float | None = None;
  samples: tuple[tuple[str, float], ...] = ()` and `Manifest.calibration: CalibrationInfo | None = None`.
- Produces: `FIT_KEYS = ("hole_clearance_mm", "press_fit_mm", "slide_fit_mm", "magnet_fit_mm",
  "thread_clearance_mm")`, `CAL_TESTS = ("temp_tower", "retraction", "fit")`.

Validation (`ManifestError` naming the field): tower variable `nozzle_temperature`, sections 1..20,
contiguous, ascending, values int in the registry range (`bambu_profiles.filament_keys`); retraction
variable `filament_retraction_length` or `filament_retraction_speed`, value in its registry range;
fit variable in `FIT_KEYS`, samples 1..30, value 0..2 mm. Exactly one of sections/value/samples.

- [ ] **Step 1: Failing tests**: the three fixtures parse to the expected `CalibrationInfo`;
  `part.print.json` gives `calibration is None`; a tower section at 400 °C, a gap between sections,
  a retraction with `sections`, a fit variable `infill` are each `ManifestError`.
- [ ] **Step 2: Run** `pytest tests/test_manifest.py -q`, expect FAIL.
- [ ] **Step 3: Implement** in `manifest.py`.
- [ ] **Step 4: Run**, expect PASS, full `pytest -q` green.
- [ ] **Step 5: Commit** `feat: read the calibration block of a print manifest`

### Task B2: per-layer temperatures in the slice-agent

**Files:**
- Create: `src/slice_agent/layer_temps.py`
- Modify: `src/slice_agent/app.py` (`parse_job`: optional `layer_temps`; the slice uses the rewritten copy)
- Modify: `src/bambu_mcp/slicer.py` (`SliceRequest.layer_temps`, left out of JSON when empty)
- Modify: `src/bambu_mcp/service.py` (`_slice_once`: old-agent text for `unknown job field: layer_temps`)
- Test: `tests/slice_agent/test_layer_temps.py`, `tests/test_slicer.py`

**Interfaces:**
- Produces: `SliceRequest.layer_temps: tuple[tuple[float, int], ...] = ()` — (z_from_mm, temp) for
  every section above the first; JSON `"layer_temps": [{"z_from_mm": 11.0, "temp": 245}, ...]`.
- Produces: `layer_temps.parse(raw: object) -> tuple[tuple[float, int], ...]` (`ValueError`),
  `layer_temps.top_z(z_from: float, first_layer_h: float, layer_h: float) -> float`,
  `layer_temps.inject(src: Path, dst: Path, items: Sequence[tuple[float, int]], first_layer_h: float,
  layer_h: float) -> None`.
- Consumes: the process values the agent already loads for the job (`layer_height`,
  `initial_layer_print_height`, an override of `layer_height` wins).

`top_z`: the print_z of the first layer whose bottom is at or above `z_from`; layer print_z values
are `first_layer_h + k*layer_h`, rounded to 0.001. `inject` copies the zip, adds
`Metadata/custom_gcode_per_layer.xml` in the format Bambu Studio writes (bbs_3mf.cpp
`_add_custom_gcode_per_print_z_file_to_archive`):

```xml
<?xml version="1.0" encoding="utf-8"?>
<custom_gcodes_per_layer><plate><plate_info id="1"/>
<layer top_z="11.2" type="4" extruder="1" color="" extra="M104 S245" gcode="M104 S245"/>
<mode value="SingleExtruder"/></plate></custom_gcodes_per_layer>
```

(type 4 = `CustomGCode::Custom`; 0 colour change, 1 pause, 2 tool change, as `readymade.py` already
reads them). An input that already has that member is refused ("input already has per-layer G-code").
Never passes `--skip-modified-gcodes` or `--load-custom-gcodes`.

- [ ] **Step 1: Failing tests**: `top_z(11.0, 0.2, 0.2) == 11.2`, `top_z(10.0, 0.2, 0.2) == 10.2`;
  `parse` refuses `{"temp": 400}`, a non-ascending list, more than 20 entries, a non-int temp;
  `inject` on a fixture 3MF writes the XML above (parsed back with ElementTree: one `layer` per item,
  `type="4"`, `gcode == extra == "M104 S<t>"`), keeps every other member byte-equal; `parse_job` with
  `layer_temps` on a kit job is refused; `SliceRequest(...).to_json()` has no `layer_temps` key when
  empty and the list when set.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement**; in `app.py` the rewritten copy goes next to the upload in the work dir
  and is the CLI input.
- [ ] **Step 4: Run**, expect PASS, full suite green.
- [ ] **Step 5: Commit** `feat: per-layer temperature changes in the slice-agent`

### Task B3: calibration builds on the PC

**Files:**
- Modify: `src/slice_agent/build.py` (`BuildRunner.start_calibration`, status carries `model`)
- Modify: `src/slice_agent/app.py` (route `POST /calibration-builds`)
- Modify: `src/bambu_mcp/slicer.py` (`SliceClient.start_calibration_build`)
- Test: `tests/slice_agent/test_build.py` (extend), `tests/slice_agent/test_app_calibration_build.py`, `tests/test_slicer.py`

**Interfaces:**
- Produces (agent): `POST /calibration-builds` JSON body, one of
  `{"kind": "model", "folder": "temp-tower", "set": {"START_C": 250, "STEP_C": 5, "BLOCKS": 7}}`,
  `{"kind": "model", "folder": "retraction", "set": {"VARIABLE": "length", "VALUE": 0.6}}`,
  `{"kind": "coupon", "feature": "press", "material": "PETG", "nozzle": 0.4, "from": 0.0, "to": 0.25, "step": 0.05}`
  (from/to/step optional). 202 `{"build_id"}`, 400 `{"error": "bad_request", "detail"}`, 409 busy.
- Produces (agent): `GET /builds/{id}` for a done calibration build adds `"model": "<16 hex id>"` —
  the scanned model whose `.print.json` in the build's out dir is newest and written after the start.
- Produces (service): `SliceClient.start_calibration_build(body: Mapping[str, object]) -> str`
  (`FetchError`; 404/405 → text "обнови slice-agent на ПК: он не умеет калибровочные сборки").

Whitelist (agent, constants in `build.py`): folders `temp-tower` (keys START_C int 150..320, STEP_C
int 1..20, BLOCKS int 2..12) and `retraction` (VARIABLE in length/speed, VALUE float 0..120);
coupon features `hole press slide magnet thread`; `material` must be a `[materials.*]` key of
`<models_dir>/printer.toml` (read with tomllib per request; unknown → 400 with the known list);
nozzle in the printer profile's nozzles; from/to/step floats 0..2, step > 0. argv:
`[uv, "run", "cad.py", "build", "calibration/<folder>", "--print-ready", "--set", "K=V", ...]` or
`[uv, "run", "cad.py", "coupon", feature, "--print-ready", "--material", M, "--nozzle", N, ...]`.
Out dir: `calibration/<folder>/out` or `calibration/coupons/out`.

- [ ] **Step 1: Failing tests**: argv built exactly as above for each kind (fake `run`); a key outside
  the whitelist, `BLOCKS=13`, folder `../parts`, material `PLA-CF` (not in a fixture printer.toml) are
  400; a second build while one runs is 409; a done build's status names the model id of the new
  manifest; a stale manifest older than the start gives state `failed`, detail `no print manifest`;
  the client maps 202/400/404/409.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement.** `start_calibration(argv, out_dir)` shares the one-at-a-time slot and
  `_go` with `start`; `_decide` looks in `out_dir` instead of the model's own path.
- [ ] **Step 4: Run**, expect PASS.
- [ ] **Step 5: Commit** `feat: whitelisted calibration builds in the slice-agent`

### Task B4: store — runs, run jobs, fit results (schema v22)

**Files:**
- Modify: `src/bambu_mcp/store/db.py` (migration 22, `_SCHEMA_VERSION = 22`, methods)
- Modify: `src/bambu_mcp/store/models.py` (`CalibrationRun`, `RunJob`, `FitResult`)
- Test: `tests/store/test_calibration_runs.py`

**Interfaces:**
- Tables: `calibration_runs` (id, kind CHECK in temp_tower/retraction/fit, line_id, spool_id,
  slot INTEGER, nozzle_diameter TEXT, nozzle_type TEXT, material TEXT, variable TEXT,
  plan_json TEXT (values, sections, feature, range asked), process TEXT, status CHECK in
  building/ready/done/cancelled/failed, error TEXT, winner REAL, calibration_id INTEGER,
  fit_id INTEGER, created_at, closed_at); `calibration_run_jobs` (run_id, job_id UNIQUE, value REAL,
  PRIMARY KEY (run_id, job_id)); `fit_results` (id, material, nozzle_diameter, feature, value REAL,
  run_id, measured_on, notes, active, created_at).
- Produces: `Store.add_run(...) -> CalibrationRun`, `run(run_id) -> CalibrationRun | None`,
  `runs(limit: int = 20, open_only: bool = False) -> list[CalibrationRun]`,
  `set_run_status(run_id, status, error: str | None = None, now)`, `add_run_job(run_id, job_id, value)`,
  `run_jobs(run_id) -> list[RunJob]`, `run_for_job(job_id) -> tuple[CalibrationRun, float | None] | None`,
  `close_run_with_calibration(run_id, winner: float, calibration_fields: dict, notes, now) -> Calibration`
  (one transaction: `add_calibration` + run done), `close_run_with_fit(run_id, winner, measured_on, notes, now) -> FitResult`
  (deactivates the previous active row of the same material, nozzle, feature),
  `fit_results(material: str | None = None, active_only: bool = True) -> list[FitResult]`.
- `CalibrationRun.plan` is the parsed `plan_json` dict.

- [ ] **Step 1: Failing tests**: migration from a v21 DB keeps rows and adds the tables;
  `run_for_job` finds the run and value; closing with a calibration leaves the run `done` with
  `calibration_id` set and the calibration active (rollback when `add_calibration` raises leaves the
  run open); a second fit for PETG 0.4 press deactivates the first, PLA untouched.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** (reuse `add_calibration`'s SQL through a shared private method in the same
  transaction).
- [ ] **Step 4: Run**, expect PASS.
- [ ] **Step 5: Commit** `feat: store calibration runs and fit results`

### Task B5: run planning (pure functions)

**Files:**
- Create: `src/bambu_mcp/calibration_runs.py`
- Test: `tests/test_calibration_runs.py`

**Interfaces:**
- Produces: `plan_tower(line: Line, start: int | None, stop: int | None, step: int = 5) -> tuple[int, ...]`
  (hottest first; default `start` = high end of `line.nozzle_c`, `stop` = low end; clamped 150..320;
  2..12 values; `ValueError` in Russian when the line has no range and none is given).
- Produces: `plan_retraction(material: str, values: Sequence[float] | None, start, stop, step) -> tuple[float, ...]`
  (defaults by material as in Global Constraints, rounded to 0.01, 1..10 values, each in the registry range).
  A retraction speed run (`variable="speed"`) has no defaults: `values` or start/stop/step are required.
- Produces: `tower_job_temps(info: CalibrationInfo) -> tuple[int, tuple[tuple[float, int], ...]]` —
  the first section's value and the (z_from, value) of the rest, for `SliceRequest.layer_temps`.
- Produces: `guard_lines(run: CalibrationRun, spool_in_slot: Spool | None) -> list[str]` — empty when
  the run is open (`ready`) and the slot holds the run's spool, else one Russian line:
  `"прогон #{id} для катушки {spool_id}, в слоте катушка {other}"`, `"... в слоте нет катушки"`,
  `"прогон #{id} закрыт, задание не печатаю"`.
- Produces: `calibration_test_text(run: CalibrationRun) -> str`, e.g.
  `"temp tower run #3, 260-230 step 5, 0.20mm Standard @BBL P2S"`,
  `"retraction run #4, 0.2-1.4 step 0.2, 0.20mm Standard @BBL P2S"`.
- Produces: `RUN_PROCESS = {"0.4": "0.20mm Standard @BBL P2S"}` and a lookup that refuses other nozzles
  ("калибровка пока только для сопла 0.4").

- [ ] **Step 1: Failing tests**: SUNLU PETG line with `nozzle_c` 230..260 → `(260, 255, ..., 230)`;
  `plan_tower(line_without_range, None, None)` raises with "укажи start"; `start=330` clamps to 320;
  PLA retraction default `(0.2, 0.4, 0.6, 0.8, 1.0, 1.2)`, PETG `... 1.4`; `values=[0.3, 0.5]` kept;
  `values=[11]` refused; guard: same spool → `[]`, other spool, empty slot, cancelled run → one line each;
  `tower_job_temps` on the fixture → `(250, ((11.0, 245), ...))`.
- [ ] **Step 2–4: Run FAIL, implement, run PASS.**
- [ ] **Step 5: Commit** `feat: plan calibration run values`

### Task B6: run orchestration in the service

**Files:**
- Create: `src/bambu_mcp/calibration_service.py` (class `RunDriver`)
- Modify: `src/bambu_mcp/service.py` (construct the driver, `_plan` pinning, `_slice_once` run fields,
  `_proposal` line, refuse evaluate/choose_variant/explicit for run jobs, fail interrupted runs on start,
  extract the build polling loop of `_build` into `_wait_build(slicer, build_id) -> dict | None`)
- Test: `tests/test_calibration_service.py`

**Interfaces:**
- Consumes: B3 `start_calibration_build`, B4 store, B5 planners, existing `jobs.create_job_from_files`,
  `slicer.fetch_model_manifest/fetch_model_3mf`, `Service.start_slice`.
- Produces: `Service.start_calibration_run(kind: str, slot: int, *, start: float | None = None,
  stop: float | None = None, step: float | None = None, values: Sequence[float] | None = None,
  feature: str | None = None, material: str | None = None, variable: str = "length") -> CalibrationRun`
  — checks synchronously (slot has a spool linked to a line, nozzle 0.4, values planned, fit material
  = `material` or the line's material), stores the run `building`, then a background task: per value
  (tower and fit: one build) → `start_calibration_build` → `_wait_build` → fetch manifest and 3MF of
  the returned model → `create_job_from_files` → check the manifest's `calibration` matches the plan
  (value, sections, variable) → `add_run_job` → `start_slice(job_id, slot=run.slot)`; the run is
  `ready` when every job is sliced, `failed` with the Russian reason otherwise, and one Telegram
  message (`_enqueue`, dedupe `calrun|<id>|<status>`) says which.
- Produces: in `_plan`, a run job gets `goal` fallback, no variant, no last settings, no explicit
  settings, `named_set` = the run's process, and the run's slot; `explicit` passed for a run job →
  `ValueError("задание калибровочного прогона: настройки не меняются")`.
- Produces: in `_slice_once`, a run job's resolution overrides get `{variable: value}` (retraction) or
  `{"nozzle_temperature": t0, "nozzle_temperature_initial_layer": t0}` plus `layer_temps` (tower),
  and its preset name gets the suffix `f" cal{run.id}"`; fit jobs slice as they are.
- Produces: `_proposal` adds `"Калибровка: прогон #{id}, {что} {значение}"`.

- [ ] **Step 1: Failing tests** (fake slicer as in `test_model_jobs.py`): a retraction run of 3 values
  makes 3 jobs sliced with `filament_overrides["filament_retraction_length"]` 0.2/0.4/0.6 and the
  pinned process; a tower run makes 1 job with `layer_temps` and both temperature overrides; a
  manifest whose value differs from the plan fails the run; a build failure fails the run with its
  reason and sends one message; `evaluate_job`/`choose_variant`/`slice_job(explicit=...)` on a run job
  are refused; a service start with a run `building` marks it `failed` ("прервано остановкой сервиса");
  re-slicing a run job keeps the pinned fields (Review Focus 2); a slot with an unlinked spool is
  refused before anything is stored.
- [ ] **Step 2–4: Run FAIL, implement, run PASS** (full suite, `_build` behaviour unchanged).
- [ ] **Step 5: Commit** `feat: drive calibration runs`

### Task B7: spool guard at prepare and at the start press

**Files:**
- Modify: `src/bambu_mcp/service.py` (`_fetch_and_check`, `_preflight_or_refuse`)
- Test: `tests/test_calibration_service.py` (extend) or `tests/test_printgate.py` style service test

**Interfaces:**
- Consumes: `store.run_for_job`, `calibration_runs.guard_lines`.
- In both places, after `preflight(...)`, a run job adds `guard_lines(run, target.spool)` to the
  blocking lines (so `PrintRefused` / `_StartRefused("preflight", ...)` carry them).

- [ ] **Step 1: Failing tests**: `prepare_print` of a run job with another spool in the slot raises
  `PrintRefused` with "прогон #N для катушки 2, в слоте катушка 5" and stores no confirmation; the
  start press of an already sent confirmation is refused the same way when the spool was swapped in
  between; a non-run job is unaffected; a cancelled run's job is refused.
- [ ] **Step 2–4: Run FAIL, implement, run PASS.**
- [ ] **Step 5: Commit** `feat: refuse a calibration print on a swapped spool`

### Task B8: MCP tools — start, list, pick, cancel, fit results

**Files:**
- Modify: `src/bambu_mcp/mcp_server.py`
- Modify: `src/bambu_mcp/service.py` (`pick_run_winner`, `cancel_run`) or keep them in `calibration_service.py`
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- `calibration_run_start(kind: str, slot: int, start: float | None = None, stop: float | None = None,
  step: float | None = None, values: list[float] | None = None, feature: str | None = None,
  material: str | None = None, variable: str = "length")` — WRITE; returns the run view.
- `calibration_runs(run_id: int | None = None, open_only: bool = False)` — READ; a run view lists
  plan, status, jobs with value, sliced/printed, winner and the record it made.
- `calibration_run_pick(run_id: int, value: float, scope: str = "line", scope_key: str | None = None,
  notes: str | None = None)` — WRITE; tower/retraction: `checked_calibration(line, nozzle,
  {variable_key: value}, calibration_test_text(run), scope, scope_key, run.nozzle_type, None)` then
  `store.close_run_with_calibration`; fit: `close_run_with_fit`, the answer names the `printer.toml`
  key and material ("в cad-workshop: press_fit_mm для PETG, правило clearance_add_mm там же").
  A value not in the plan → ToolError with the planned list. The answer lists values never printed
  (`store.job_printed`). Only a `ready` run can be picked.
- `calibration_run_cancel(run_id: int)` — WRITE_IDEMPOTENT; open or building → cancelled.
- `fit_results(material: str | None = None, include_inactive: bool = False)` — READ.
- Every tool declares all four hints; docstrings in English, `ToolError` texts Russian.

- [ ] **Step 1: Failing tests**: hints present on all five; pick of a planned value writes an active
  calibration with `test` from `calibration_test_text` and closes the run; pick of 0.7 in a 0.2-step
  plan is refused with the list (Review Focus 3); pick on a cancelled run refused; fit pick stores
  the raw value and names the key; cancel twice is fine.
- [ ] **Step 2–4: Run FAIL, implement, run PASS.**
- [ ] **Step 5: Commit** `feat: calibration run tools`

### Task B9: docs, changelog, acceptance

**Files:**
- Create: `changes/<branch>.md` (`### Added`: runs, tools, per-layer temperatures, calibration builds;
  `### Changed`: pre-flight refuses a swapped spool for run jobs)
- Create: `docs/filament-kb-stage5-check.md` (owner checklist, as `filament-kb-stage4-check.md`)
- Modify: the tool list in README / docs where MCP tools are listed; slice-agent update and restart
  steps for the owner (PC side changed: layer temps and calibration builds; cad-workshop must be on
  the part A commit)

Acceptance (spec): a real tower slice of the owner's PETG whose sliced G-code has `M104 S<t>` at each
section's first layer (check `plate_1.gcode` in the output 3MF at the expected `; Z_HEIGHT`), one
retraction job sliced with the test value visible in the output's filament settings
(`project_settings.config` `filament_retraction_length`), a coupon run recorded, a picked winner
visible in `calibrations` / `calibration_resolve` and `fit_results`.

- [ ] **Step 1:** Write the docs and the fragment.
- [ ] **Step 2:** `pytest -q` green, `ruff` as the repo runs it.
- [ ] **Step 3: Commit** `docs: filament KB stage 5 changelog and check list`
