# Print tab, phase 4 (from a model to a print) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From the Print tab the owner takes a cad-workshop model to a started print (build on the PC if needed, job, slot and goal, slice, evaluate, choose, Печать), and a sliced plate starts while the PC sleeps.

**Architecture:** bambu-service keeps every freshly sliced file in its print cache and checks it before waking the PC. slice-agent gains a build runner (`cad.py build --print-ready` or `cad.py kit`, folders from its model scan only) and serves a printable model's manifest and 3MF. bambu-service runs builds, job creation from PC models, slices and evaluations in the background, shows their progress in the `/v1/snapshot`, and takes the new actions on `/v1/` (control scope). The router module forwards the tab's actions and reads quickly while something runs. The tab adds the model-to-print flow.

**Tech Stack:** Starlette and httpx (bambu-service, slice-agent), asyncio subprocess (build runner), stdlib Python (router), plain ES module (`print.js`), pytest, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 14 (with sections 6.3 and 8 for what it builds on).

## Global Constraints

- One repository: bambu-mcp, worktree `E:\Projects\wt-bambu-phase4`, branch `feat/print-tab-phase4` off main 3160d2f. cad-workshop and multiclaude are not changed.
- No new path to start a print: a start stays the owner's press on the service's button (6.3). No `/v1/` endpoint, router action or slice-agent route starts, resumes or uploads a print.
- slice-agent's build runs only `<uv> run cad.py build <folder> --print-ready` or `<uv> run cad.py kit <folder>`, `cwd` = `models_dir`, the folder from its own scan, no argument from the request. One build at a time, timeout 600 s, under a `Lease` like a slice.
- A build is `done` only on exit 0 and a manifest `out/<name>.print.json` with mtime after the build's start. Builds are offered only for PC models with `printable: false`.
- Sliced-file cache: `data_dir/print-cache`, `PRINT_CACHE_KEEP = 20`, a file named by a pending start confirmation is never pruned.
- Files are streamed to disk, never held whole in memory (3MF cap 20 MB, `MAX_FILE_BYTES`).
- No serial, IP, access code, token or path in any new `/v1/` answer, state or tab text (PN3).
- `print.js` at most 60 KB gzip (PN4). Everything from the profile, no P2S or AMS assumption (PN5).
- Commit, push, merge, deploy, restart and Cloudflare only on the owner's word in this session.
- Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. The PC asleep and the slice-agent unreachable: Печать on a job sliced since this phase sends the confirmation and the start uploads from the cache, with no wake call. A job sliced before this phase still wakes the PC and works.
2. A build whose model fails its checks or writes no 3MF: the build ends `failed` with the output tail, the catalog still says not printable, nothing else on the PC changes.
3. «Создать задание» pressed twice fast, or for a model that already has an unfinished job: one job, the PC not woken the second time.
4. Slot chosen, evaluate, choose variant: the variants and the slice of the chosen one use that slot, and the old start confirmations expire as today.
5. A restart of bambu-service in the middle of a build, a job creation or an evaluation: the snapshot does not show it running forever, and the job is not stuck in `slicing` (the existing `_fail_interrupted_jobs` covers jobs).

---

### Task 1: the sliced file stays on the server

**Files:** Modify `src/bambu_mcp/service.py` (`_slice_claimed` success path, `_fetch_and_check`, `_prune_print_cache`, `PRINT_CACHE_KEEP`), `src/bambu_mcp/app_api.py` (`_job`). Test `tests/test_service.py` (or a new `tests/test_print_cache.py`), `tests/test_app_api.py`.

**Interfaces:**
- Produces: `Service._keep_sliced(job: Job, file: str, sha256: str | None) -> None` (async, never raises, logs), `Service.sliced_on_server(job: Job) -> bool` (the cached file exists and its size is non-zero, no hashing on the snapshot path; the sha is checked in `_fetch_and_check`). Snapshot job entry gains `on_server: bool`.

- [ ] Tests first:
  - `test_slice_keeps_sliced_file`: after a successful `slice_job` with a fake slicer whose `fetch_file` writes bytes with the result's sha, `print-cache/<file>` exists.
  - `test_keep_fails_quietly`: `fetch_file` raising `FetchError` leaves the job `sliced` and the message sent.
  - `test_prepare_uses_cache_without_wake`: cached file with the right sha, waker and `fetch_file` that fail the test if called, `prepare_print` returns a confirmation.
  - `test_prepare_wakes_when_cache_differs`: wrong sha in the cache, the waker and `fetch_file` are called.
  - `test_prune_keeps_20_and_pending`: 25 files plus one named by a pending start confirmation (older than all), after a prune 20 newest remain and the pending one too.
  - `test_snapshot_job_on_server`.
  - `test_eval_variants_do_not_keep`: an evaluation run's variant slices do not call `_keep_sliced` (if the evaluation never goes through `_slice_claimed`, this test pins that).
- [ ] Run, watch them fail.
- [ ] Implement. `_keep_sliced` runs after the transition to `sliced`, outside the transaction, with the PC still leased by the slice. `_fetch_and_check` hashes the cached file in a thread and skips `_wake_pc` and the fetch when it matches `target.expected_sha256` (None: old path).
- [ ] `uv run pytest -q`, commit "Keep the sliced file on the server and print without waking the PC".

### Task 2: slice-agent builds models and serves printable ones

**Files:** Create `src/slice_agent/build.py`. Modify `src/slice_agent/config.py` (`uv_path: str = "uv"` from TOML `uv_path`), `src/slice_agent/models.py` (`ModelFile` gains `manifest: Path | None`, `file_sha256: str | None` read from it, at most 64 KB, bad JSON: None), `src/slice_agent/app.py` (routes). Test `tests/slice_agent/test_build.py`, `tests/slice_agent/test_agent_models.py`, `tests/slice_agent/test_app.py`.

**Interfaces:**
- `class BuildRunner(models_dir: Path, uv: str, timeout_s: float = 600, run=asyncio.create_subprocess_exec)`: `start(model: ModelFile) -> str` (build id, 16 hex, raises `BuildBusy`), `status(build_id) -> dict | None` = `{"id", "model", "state": "running"|"done"|"failed", "elapsed_s", "detail"?, "log_tail"?}`. Keeps the last 10 finished builds.
- Command: `[uv, "run", "cad.py", "kit", folder]` when `models_dir/folder/kit.py` exists, else `[uv, "run", "cad.py", "build", folder, "--print-ready"]`. Output redacted with the agent's `Redactor`, tail 20 lines. Timeout kills the process tree (`proc.kill()`, then wait).
- Routes (bearer): `POST /models/{id}/build` → 202 `{"build_id"}`, 404 unknown id, 409 busy. `GET /builds/{build_id}` → status, 404 unknown. `GET /models/{id}/manifest` and `GET /models/{id}/file` → 404 when not printable, the 3MF the manifest names must resolve inside the model's `out/`, capped 20 MB (413 over). `/models` entries gain `printable` and `file_sha256`.
- The model's folder for a build: `ModelFile.folder` (already relative to the root). For a kit preview in `parts/<set>/out/`, the folder is `parts/<set>`, where `kit.py` lies.

- [ ] Tests first (fake `run` that records argv and exits with a chosen code, writing or not writing the manifest):
  - kit folder gives the `kit` argv, a part gives `build ... --print-ready`, `cwd` is `models_dir`.
  - exit 0 with a fresh manifest is `done`, exit 0 without one is `failed` "no print manifest", exit 1 is `failed` with the redacted tail.
  - a second `start` while running raises `BuildBusy` (route: 409), a run past the timeout is killed and `failed` "timeout".
  - route 404 for an unknown id, 401 without the token.
  - `/models` reports `printable` and `file_sha256`. `/models/{id}/file` refuses a manifest whose `file` is `../x.3mf` or a link out of `out/`.
- [ ] Run, watch them fail.
- [ ] Implement. The build runs under `Lease(self.pc_agent, ...)` held by a background task for its whole duration.
- [ ] `uv run pytest tests/slice_agent -q`, then the full suite, commit "slice-agent: build models for print and serve printable ones".

### Task 3: the service's client and catalog know printable models

**Files:** Modify `src/bambu_mcp/slicer.py` (`SliceClient`), `src/bambu_mcp/models.py` (`sync_pc`, `Catalog.entries`, `ModelSource`). Test `tests/test_slicer.py`, `tests/test_model_catalog.py`.

**Interfaces:**
- `SliceClient.start_build(model: str) -> str` (raises `FetchError` with Russian `text`: busy "на ПК уже идёт сборка", unknown "модель пропала с ПК"), `SliceClient.build_status(build_id: str) -> dict | None`, `SliceClient.fetch_model_manifest(model: str) -> bytes` (capped `MAX_MANIFEST_BYTES`), `SliceClient.fetch_model_3mf(model: str, dest: Path) -> None` (streamed, `MAX_FILE_BYTES`).
- Catalog entries gain `printable: bool` and `file_sha256: str | None` for both sources. Server: from `scan_models` (shared code, Task 2). PC: from the index written by `sync_pc`. Jobs: `printable: False`.
- `Catalog.resolve(model_id: str) -> dict | None`: the entry plus, for a server model, `manifest: Path`.
- `Catalog.sync_soon()`: the next `_models_loop` pass runs now (an `asyncio.Event`).

- [ ] Tests first: each client call against `httpx.MockTransport` (ok, 404, 409, over the cap), `sync_pc` stores `printable` and `file_sha256`, entries show them, a sha that isn't 64 hex is dropped.
- [ ] Fail, implement, full suite, commit "Catalog and client: printable models, builds and model files".

### Task 4: builds and jobs from models in the service

**Files:** Modify `src/bambu_mcp/service.py` (new section "models to jobs"), `src/bambu_mcp/jobs.py` (`create_job_from_files(store, settings, manifest_bytes, file_path) -> Job`, the upload path's staging logic reused). Test `tests/test_model_jobs.py`.

**Interfaces:**
- `Service.start_build(model_id: str) -> None`: PC models only (`ValueError` otherwise, "собрать можно только модель с ПК"), not printable (`ValueError` "модель уже готова к печати"), one at a time (`JobBusy`). Background: wake the PC (`_wake_pc`), `start_build`, poll `build_status` every 3 s up to 660 s, then `catalog.sync_soon()`.
- `Service.start_model_job(model_id: str) -> int | None`: returns an existing job id at once when an unfinished job has the entry's name and `file_sha256` (unfinished: status `new`, `slicing` or `sliced`, and no print row in the journal with its `job_id`; jobs have no printed status, so the journal decides). A store helper `Store.job_printed(job_id) -> bool` is added with a test. Server model: `create_job_from_path` now, returns its id. PC model: background (wake, fetch manifest, stream the 3MF into `jobs/.incoming`, `create_job_from_files`, copy the cached preview into the job), returns None. One creation per model at a time.
- `Service.model_tasks() -> dict[str, dict]`: `{model_id: {"kind": "build"|"job", "state": "running"|"done"|"failed", "started_at", "elapsed_s", "job_id"?, "error"?, "log_tail"?}}`, finished entries kept 10 minutes, nothing persisted (a restart forgets them, Review Focus 5).

- [ ] Tests first: server model makes a job at once, PC model makes one in the background with the 3MF streamed (the fake source yields chunks and the test checks no single read exceeds the chunk size), the same model twice returns the same job without a second wake, a server or printable model refuses a build, a second build is `JobBusy`, a failed build carries the tail, a done build triggers `sync_soon`.
- [ ] Fail, implement, full suite, commit "Service: build PC models and create jobs from catalog models".

### Task 5: slice, evaluate and choose from `/v1/`, with progress

**Files:** Modify `src/bambu_mcp/service.py` (`set_job_slot(job_id, slot)`, evaluation progress), `src/bambu_mcp/app_api.py` (routes, snapshot). Test `tests/test_app_api.py`, `tests/test_evaluation.py`.

**Interfaces:**
- `Service.set_job_slot(job_id: int, slot: int) -> None`: stores the slot as `propose` does (`_chosen_fields`), sends nothing, `JobBusy` while slicing, `SlotUnusable` and `KeyError` as `propose`.
- `Service.eval_progress(job_id: int) -> dict | None`: `{"done": int, "total": int, "variants": [{"n", "minutes", "grams", "cost"}]}`, updated as each variant finishes, dropped when the run ends.
- Routes (control scope, JSON bodies, answers within 5 s):
  - `POST /v1/models/{id}/build` → 202 `{"pending": true}`.
  - `POST /v1/models/{id}/job` → 200 `{"job_id"}` or 202 `{"pending": true}`.
  - `POST /v1/jobs/{id}/slice {slot?, goal?}` → 202, via `start_slice`.
  - `POST /v1/jobs/{id}/evaluate {slot?, goal?}` → 202, `set_job_slot` first when given, then `start_evaluate`.
  - `POST /v1/jobs/{id}/variant {n}` → 202, `choose_variant` then `start_slice`.
  - Errors: 404 unknown job or model, 409 `JobBusy` and busy builds, 422 bad slot, goal, n or a kit to evaluate, each `{"error": "<Russian reason>"}`.
- Snapshot gains `tasks` (from `model_tasks`), `goals` (`[{"key", "label"}]` from `evaluation.GOALS`, Russian labels as the Telegram goal buttons use), job entries gain `slot`, `goal`, `progress` (from `eval_progress`) and `variants` (the last evaluation's `[{"n", "minutes", "grams", "cost", "chosen", "ok"}]`). `_cut` drops variants before jobs when over the size cap.

- [ ] Tests first: each route's happy path and each error code, the slot stored before an evaluation and used by its plan, progress visible mid-run with a fake slicer that waits on an event, the snapshot stays under `SNAPSHOT_MAX` with 20 jobs of 6 variants, the `miniapp` token reaches the routes and an MCP token gets 403 (AC1.1 extended).
- [ ] Fail, implement, full suite, commit "/v1/: slice, evaluate, choose, build and create jobs, with progress".

### Task 6: router actions

**Files:** Modify `multiclaude/router/bambu/__init__.py`, `multiclaude/router/bambu/client.py`. Test `tests/router/test_hooks.py`, `tests/router/test_client.py`.

**Interfaces:**
- Actions: `build {model}`, `job {model}`, `slice {job_id, slot?, goal?}`, `evaluate {job_id, slot?, goal?}`, `variant {job_id, n}`. Model ids checked against `^[sp]-[0-9a-f]{16}$` (build and job take only these) before any request. Values come as strings: numbers through `_number`, `slot` may be `0` (the external spool), `goal` from the snapshot's goal keys only.
- Answers: `{"text": "<Russian>"}` on 200 or 202 (`"Собираю на ПК…"`, `"Задание j<id> создано."`, `"Создаю задание, ПК просыпается…"`, `"Нарезаю…"`, `"Подбираю варианты…"`, `"Вариант <n> выбран, нарезаю…"`), the service's error otherwise.
- `client.poll_every(snapshot)` returns `POLL_ACTIVE` also while `snapshot["tasks"]` has a running entry or a job is `slicing`.

- [ ] Tests first: each action's request path and body, a bad model id or slot never reaches the service, `slot=0` passes, `poll_every` with a running task.
- [ ] Fail, implement, `uv run pytest tests/router -q`, full suite, commit "Router: model-to-print actions".

### Task 7: the tab

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test `tests/tab/print.test.mjs`.

**Interfaces:** `view(state)` gains, per model, `printable`, `task` (from `state.tasks`), per job `on_server`, `slot`, `goal`, `progress`, `variants`. No new module.

Layout as spec 14.7:
- A model in the 3D list: «Собрать на ПК» for a PC model that is not printable, «Собрать для печати можно через ассистента» for a server one, «Создать задание» when printable. A running build shows «Сборка… m:ss», a failed one its tail under a «Подробнее» toggle.
- A job: slot select (the snapshot's slots, the external spool included), goal select (`state.goals`), «Нарезать», «Подобрать варианты» (parts only), progress «Варианты k/N», variants with time, grams and cost and «Выбрать» on the ok ones, «Нарезано · печать без ПК» or «· разбудит ПК», then the existing «Печать».
- Buttons disabled while the job is `slicing` or a task for it runs.

- [ ] Tests first (`view` and `mount` with fake `api`): each button appears only in its state, the actions send the right values (slot `0` kept), progress and variants render, the size budget (gzip of `print.js` at most 60 KB).
- [ ] Fail, implement, `node --test tests/tab/`, commit "Tab: from a model to a print".

### Task 8: docs and the owner's checks

**Files:** Create `docs/miniapp-phase4-check.md`. Modify the spec (a "Built" note under 14), `README.md` or the slice-agent docs (`uv_path`, `uv` on the scheduled task's PATH, Smart App Control note).

- [ ] The owner's checks: AC4.2 (start while the PC sleeps), AC4.4 (build a PC model from the tab), AC4.7 (the whole path from the phone), plus "the build works under the scheduled task" checked on the PC before the deploy.
- [ ] `uv run pytest -q` and `node --test tests/tab/` green, commit "Docs: phase 4 build notes and the owner's checks".
