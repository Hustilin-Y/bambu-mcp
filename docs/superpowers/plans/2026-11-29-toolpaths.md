# Phase 5 Part A: toolpaths in 3D Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A sliced job's view in the Print tab shows its toolpaths: plate layers in feature colours, a layer slider, and switches for supports and infill. The PC prepares them at slicing.

**Architecture:**
- slice-agent writes a compact `CWTP` file per sliced file, streaming each plate's G-code with the parser `output.py` already uses for feature volumes.
- bambu-service fetches it with the sliced file and serves it under `/v1/`.
- The router passes it to the page as a file.
- A new lazy module `toolpath.js` reads it and builds line geometry, which `viewer.js` draws with its existing camera and gestures.

**Tech Stack:** Python (slice-agent, service, router), plain ES modules, WebGL1, pytest, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 18.4 (AC8.1 to AC8.3).

## Global Constraints

- Worktree `E:\Projects\wt-bambu-p5`, branch `feat/print-tab-phase5` off main a79e4e7. Rebase on the newest main before the PR: the foreign-prints session edits `service.py`, `app_api.py` and `print.js`.
- Keep edits to `service.py`, `app_api.py` and `print.js` small and local.
- The server never parses G-code.
- A toolpath file is at most 4 MB. `viewer.js` stays under 20 KB gzip, `print.js` under 60 KB, and `toolpath.js` under 15 KB.
- The PR adds a `CHANGELOG.md` entry under "## [Unreleased]" (if the file is on main by then, else it notes that in the PR), and updates `docs/backlog.md` with the owner check.
- Deploy needs a slice-agent restart on the PC, the code, `install.sh` and a `bambu-service` restart on workshop (while it is not printing), and `relay deploy`.
- Commit, push, merge and deploy only on the owner's word. Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. A huge plate (a dense infill over many layers): the file stays under 4 MB, `simplified` is set, and slice-agent's memory stays bounded.
2. Arcs (`G2`/`G3`, arc fitting on), relative and absolute E, retracts and wipes: a travel or wipe is never drawn as extrusion.
3. A kit with several plates: each plate's layers start at its own first layer, and the tab shows the plate it opened.
4. A job sliced before this change, or by an older agent: no error anywhere, and the tab says "Траектории появятся после новой нарезки".
5. A re-slice: the old toolpath file is never shown with the new slice.

---

### Task 1 (slice-agent): the CWTP writer

**Files:** Create `src/slice_agent/toolpath.py`. Test `tests/slice_agent/test_toolpath.py`.

**Interfaces:**
- `build_toolpaths(sliced: Path, dest: Path, max_bytes: int = 4 * 1024 * 1024) -> dict | None`. It returns `{"plates", "layers", "segments", "simplified"}`, or None when the file has no plate G-code.
- The format, little-endian:
  - header: `"CWTP"`, u16 version = 1, u16 flags (bit 0 = simplified), u16 plate count;
  - per plate: u16 plate index, u32 layer count, then per layer f32 z and u32 segment counts for each of the 8 features in `output.FEATURES` order;
  - then all segments in that order (plate, then layer, then feature), each as 4 × u16 (x0, y0, x1, y1) in 0.01 mm.
- Only extruding moves in X or Y are drawn: positive E, as `_extruded_lengths` decides. Travels, retracts and wipes are not.
- `G2`/`G3` with `I J` are cut into chords of at most 10°.
- A layer starts at `; CHANGE_LAYER` or `;LAYER_CHANGE`, with z from `; Z_HEIGHT:` or else the last Z.
- The reader is bounded by `MAX_GCODE_BYTES` and `MAX_GCODE_LINE`, like `output.py`.
- Thinning when the size is over `max_bytes`:
  - first, merge collinear neighbours (within 0.05 mm) of the same feature and layer, and drop segments shorter than 0.4 mm;
  - then, keep `sparse_infill` on every other layer;
  - then, every other layer for all features;
  - each step sets `simplified`.
- Writes go through a temp file and a rename.

- [ ] Tests first:
  - a two-layer synthetic plate, read back by a test-side reader: z values, counts per feature, coordinates within 0.01 mm;
  - a travel, a retract and a wipe are not drawn, in both relative and absolute E;
  - an arc becomes several chords;
  - a kit with 2 plates;
  - a plate that would be about 10 MB comes out under a 1 MB `max_bytes` with `simplified`;
  - a file without G-code gives None.
- [ ] Fail, implement, `uv run pytest tests/slice_agent -q`.

### Task 2 (slice-agent): written at slicing, served

**Files:** Modify `src/slice_agent/app.py` (the slice route and a new route), and the pruning of `sliced_dir` if any. Test `tests/slice_agent/test_app.py`.

**Interfaces:**
- After a successful slice, `build_toolpaths(final, final.with_suffix("").with_suffix(".toolpath.bin"))` runs in a worker thread. The name becomes `<out>.toolpath.bin`.
- A failure there is logged and the slice still succeeds.
- The slice answer gains `toolpath: <name>` or null.
- `GET /toolpaths/{name}` serves it, with the same bearer and a name check `TOOLPATH_RE` (`<out>.toolpath.bin`).
- Whatever removes a `.gcode.3mf` from `sliced_dir` removes its toolpath file too.

- [ ] Tests first: a slice writes and names the file, a failing writer still answers ok, the route serves it and refuses odd names and paths, and removing a sliced file removes its toolpath.
- [ ] Fail, implement, `uv run pytest tests/slice_agent -q`.

### Task 3 (service): fetched with the sliced file, served under /v1/

**Files:** Modify `src/bambu_mcp/slicer.py` (`fetch_toolpath`, `SliceOutcome.toolpath`), `src/bambu_mcp/service.py` (`_keep_sliced`, a few lines), `src/bambu_mcp/app_api.py` (a route and `toolpath` in `_job`). Test `tests/test_model_jobs.py` or `tests/test_service.py`, and `tests/test_app_api.py`.

**Interfaces:**
- On a new slice, `jobs/<id>/toolpath.bin` is removed first, then fetched when the outcome names one. The cap is 5 MB.
- A failure there is logged, never raised.
- `GET /v1/jobs/<id>/toolpath.bin` answers 404 "траекторий нет, нарежь заново" when the file is missing.
- `_job()` gains `"toolpath": bool`.

- [ ] Tests first: the file is fetched with a slice, a re-slice without one removes the old file, a fetch failure keeps the slice, the route and its 404, the snapshot flag.
- [ ] Fail, implement, `uv run pytest -q`.

### Task 4 (router): the toolpath file action

**Files:** Modify `multiclaude/router/bambu/__init__.py`. Test `tests/router/test_hooks.py`.

**Interfaces:** `FILES["toolpath"] = "Траектории готовы."`. The action `toolpath {job_id}` puts `/v1/jobs/<id>/toolpath.bin` as file `toolpath:<id>`.

- [ ] Tests first: it puts the file under its name, an odd job id is refused, a 404 shows the service's text.
- [ ] Fail, implement, `uv run pytest tests/router -q`.

### Task 5 (tab): reading and drawing

**Files:**
- Create `multiclaude/addon/relay-public/toolpath.js`.
- Modify `viewer.js`: an extra line layer `handle.setLines({pos, col, count, bounds} | null)`. When it is set, it is drawn unlit after the mesh, and `fit` uses its bounds when the model has no triangles.
- Tests: `tests/tab/toolpath.test.mjs` and `tests/tab/viewer.test.mjs`.

**Interfaces:**
- `parse(buffer) -> {simplified, plates: [{index, layers: [{z, counts[8]}], segments: Uint16Array}]}`. It throws on a bad magic or version, or on counts that do not add up.
- `lines(plate, {upTo, hidden: Set<feature>}) -> {pos: Float32Array, col: Float32Array, count, bounds}`:
  - feature colours are fixed per feature;
  - layers below `upTo` are drawn at 0.6 brightness, and the layer `upTo` at full;
  - x and y are in mm, z is the layer's z.
- `FEATURE_LABELS`: Russian names for the chips.

- [ ] Tests first:
  - a CWTP built in the test reads back;
  - `lines` respects `upTo` and `hidden`;
  - bad files are refused;
  - the size budgets for `toolpath.js` (15 KB) and `viewer.js` (20 KB);
  - `setLines` draws and fits (the viewer test's WebGL stub).
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 6 (tab): the switch in a job's view

**Files:** Modify `print.js`, kept small. Test `tests/tab/print.test.mjs`.

- A sliced job's detail gets a segmented "Модель · Траектории" above the viewer, when `j.toolpath` is true.
- Траектории asks `toolpath {job_id}` once per opening and lazy-loads `toolpath.js` (through `viewerHooks`, like the viewer module). It mounts the viewer with an empty model and `setLines`.
- Under the canvas:
  - a slider over layers ("слой 13 из 31 · 2,6 мм");
  - a toggle "до этого слоя / все";
  - chips "Поддержки" and "Заполнение";
  - "упрощено" when the file says so.
- A sliced job without a toolpath shows "Траектории появятся после новой нарезки" in place of the switch.
- A kit shows the plate chosen in the detail.

- [ ] Tests first: the switch only with `toolpath`, the request and the lazy load, the slider changes the drawn lines, the chips, the old-job text, and that Back leaves cleanly (viewer destroyed).
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 7: docs, render, review

**Files:**
- spec 18.4 "Built" note;
- `docs/miniapp-toolpaths-check.md`, for the deploy (slice-agent restart on the PC, service, `install.sh`, `relay deploy`) and AC8.3;
- the `CHANGELOG.md` entry;
- `docs/backlog.md`.

- [ ] Slice a real cad-workshop part on the PC with the new agent, check the file size, and render the toolpaths in a browser at phone size. Then the final review and its fixes, with both suites green.
