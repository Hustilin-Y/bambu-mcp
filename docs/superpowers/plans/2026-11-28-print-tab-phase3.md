# Print tab, phase 3 (3D view) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every cad-workshop model, built on the server or on the PC, can be opened in the Print tab and turned with a finger, from a light preview written at build time.

**Architecture:** `cad.py build` and `kit` write `out/<name>.preview.bin` (our own compact mesh format) next to the 3MF, and `cad.py mesh-preview` writes it for models already built. bambu-service keeps a catalog: the server's cad-workshop folder scanned directly, the PC's pulled from slice-agent while the PC is awake and cached, jobs' previews copied at `create_job`. The router module sends a preview through the phase 2 file channel, and the tab draws it with a small WebGL viewer.

**Tech Stack:** trimesh + fast-simplification (cad-workshop), Starlette and httpx (bambu-service, slice-agent), stdlib Python (router), WebGL 1 in a plain ES module (`viewer.js`), `node --test`, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 8 and section 11 phase 3.

## Global Constraints

- Repositories and worktrees: cad-workshop `E:\Projects\wt-cad-preview` (branch `feat/web-preview` off origin/main 7983537), bambu-mcp `E:\Projects\wt-bambu-phase3` (branch `feat/print-tab-phase3` off main 5e32ac4). multiclaude needs no change (the file channel already takes `application/octet-stream`).
- cad-workshop: no model, part, calibration sample, remix or `out/` file is ever committed, and the owner's WIP in `E:\Projects\cad-workshop` and its other worktrees is not touched. Only `cad.py`, `cadlib/`, `tests/`, docs.
- Never converted on the server: bambu-service and the router only copy preview files. No mesh library in bambu-mcp.
- Preview: at most 60,000 triangles, target at most 1 MB, bounding box kept within 0.1 mm (AC3.1). A file over 8 MB is not offered (the file channel's cap), the PNG instead.
- Format v1, little endian: `b"CWPV"`, `u16 version = 1`, `u16 flags = 0`, `f32 bbox[6]` (min xyz, max xyz, mm), `u32 groups`, then per group `u8 rgba[4]`, `u16 plate` (0: not a kit plate), `u16 reserved = 0`, `u32 vertices`, `u32 indices`, `u16 positions[3 * vertices]` quantized over the file's bbox, padding to 4 bytes, indices as `u16` when `vertices <= 65535` else `u32`, padding to 4 bytes. Z up, as the 3MF lies.
- Commit, push, merge, deploy, restart and Cloudflare only on the owner's word in this session.
- Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. A huge downloaded model (a million triangles, caulk-gun's 12.6 MB 3MF): the build's memory stays under its cap and the preview still lands under 60,000 triangles and 1 MB.
2. A kit: every object of every plate shows, tagged with its plate, and the viewer can switch plates.
3. The PC asleep: the tab lists PC models from the cache with "с ПК, синхронизировано HH:MM", opening one works, nothing wakes the PC.
4. A model deleted on the PC or the server disappears from the list at the next sync or scan, and its cache goes.
5. A preview file from an older or newer format version, or cut short: the viewer says "не удалось прочитать модель", never hangs or draws garbage.

---

### Task 1 (cad-workshop): the preview writer and reader

**Files:** Create `cadlib/webpreview.py`. Test `tests/test_webpreview.py`.

**Interfaces:** `write_preview(groups, path, max_triangles=60_000) -> PreviewInfo` where `groups` is a list of `(mesh: trimesh.Trimesh, rgba: tuple[int,int,int,int] | None, plate: int)`. Decimates with `fast_simplification` (each group gets its share of `max_triangles` by its face count, at least 12 faces), quantizes, writes the format. `PreviewInfo(triangles: int, bytes: int)`. `read_preview(path) -> list[dict]` with `bbox`, `groups` (`rgba`, `plate`, `vertices` float array in mm, `faces`), raising `ValueError` on a bad magic, version or length. Default colour `(200, 200, 200, 255)`.

- [ ] Tests: a box round-trips with bbox within 0.1 mm, a 200k-triangle sphere comes out at most 60,000 triangles and under 1 MB, two groups keep their colours and plates, u16 and u32 index paths, a truncated file and a wrong version raise.
- [ ] Fail, implement, `uv run pytest tests/test_webpreview.py -q`.

### Task 2 (cad-workshop): written at build, and for models already built

**Files:** Modify `cad.py` (`_build`, the kit writer, a new `mesh-preview` command), `CLAUDE.md` or README lines on the new file. Test `tests/test_cad_cli.py` (or the file that tests `build`).

- `build`: after the PNG, `write_preview([(plate_mesh, colour, 0)], out/<name>.preview.bin)`, printed as `PREV out/<name>.preview.bin  N KB, T triangles`. `--no-png` does not skip it.
- `kit`: groups = each placed object with its plate number.
- `mesh-preview <folder | --all>`: from each `out/*.3mf` (a scene's geometries become groups, plate 0), skipping a 3MF whose preview is newer. No rebuild.

- [ ] Tests: a build of the example part writes the preview, a kit writes groups with plates 1..n, mesh-preview of a folder with only a 3MF writes one and a second run skips it.
- [ ] Fail, implement, run the suite (`uv run pytest -q`).

### Task 3 (bambu-mcp): slice-agent lists and serves PC models

**Files:** Modify `src/slice_agent/config.py` (`models_dir: Path | None`, from `models_dir` in the TOML), `src/slice_agent/app.py` (routes). Test `tests/slice_agent/`.

**Interfaces:** `GET /models` (bearer): `{"models": [{"id", "name", "folder", "built_at", "preview_bytes", "has_png"}]}` for every `*/out/*.preview.bin` and `*/*/out/*.preview.bin` under `models_dir` (id = first 16 hex of sha256 of the relative path, folder relative with `/`). `GET /models/{id}/preview.bin` and `/models/{id}/png`: the file, 404 for an unknown id. No `models_dir`: an empty list.

- [ ] Tests: listing, serving, unknown id 404, no token 401, a path outside `models_dir` never served (a symlink out is skipped).
- [ ] Fail, implement, `uv run pytest tests/slice_agent -q`.

### Task 4 (bambu-mcp): the catalog

**Files:** Create `src/bambu_mcp/models.py`. Modify `src/bambu_mcp/config.py` (`models_root: Path | None`, default `jobs_root_allowed`), `src/bambu_mcp/slicer.py` (client calls for the three routes), `src/bambu_mcp/service.py` (a sync loop), `src/bambu_mcp/jobs.py` (`create_job` copies `<name>.preview.bin` from the manifest's folder when there is one), `src/bambu_mcp/app_api.py` (routes). Tests `tests/test_models.py`, `tests/test_app_api.py`, `tests/test_jobs.py`.

**Interfaces:**
- `Catalog(settings)`: `server_models()` scans `models_root` the same way as slice-agent (at most once a minute), ids `s-<16 hex>`. `pc_models()` reads `data_dir/models/pc/index.json`, ids `p-<16 hex>`. `job_models(store)`: jobs with `jobs/<id>/<name>.preview.bin`, ids `j-<job id>`. `entries() -> list[dict]` `{id, name, folder, source: server|pc|job, built_at, has_png, synced_at}` newest first. `file(id, kind: "preview"|"png") -> Path | None`.
- `async sync_pc(slicer) -> bool`: only when `slicer.health()` says up (never wakes), lists, downloads changed previews and PNGs (by `built_at` and size) into `data_dir/models/pc/<id>/`, deletes gone ones, writes `index.json` with `synced_at`. Service runs it every 10 minutes and once at start.
- `/v1/models` (list), `/v1/models/{id}/preview.bin`, `/v1/models/{id}/png`. Snapshot `jobs[].plates[]` unchanged, jobs gain `model_id` when a job preview exists.

- [ ] Tests: server scan finds parts, calibration and remix previews and ignores others, PC sync downloads, skips unchanged, deletes gone, does nothing when the agent is down, job preview copied at create_job, ids never resolve outside their folders, endpoints serve and 404.
- [ ] Fail, implement, `uv run pytest -q`.

### Task 5 (bambu-mcp): the viewer

**Files:** Create `multiclaude/addon/relay-public/viewer.js`. Test `tests/tab/viewer.test.mjs`.

**Interfaces:** `export function parse(arrayBuffer) -> {bbox, groups: [{rgba, plate, positions: Float32Array (mm), indices: Uint16Array|Uint32Array}]}` (throws on a bad file, same checks as `read_preview`). `export function mount(canvas, model, {bed: [x, y]}) -> {setPlate(n), destroy()}`: WebGL 1, flat normals computed per face, one light from the camera, orbit (one finger), pinch zoom, two-finger pan, double tap resets, the bed outline. At most 20 KB gzip. `OES_element_index_uint` for u32 indices, else split.

- [ ] Tests: parse a file written by the Python writer's fixture (a checked-in tiny `tests/tab/fixtures/box.preview.bin`, made by Task 1's writer), bad magic, wrong version, truncated. Size under 20,480 bytes gzip.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 6 (bambu-mcp): the tab and the router

**Files:** Modify `multiclaude/router/bambu/__init__.py` (actions `models` and `model {id}`), `multiclaude/addon/relay-public/print.js` (a "Модели" section). Tests `tests/router/`, `tests/tab/print.test.mjs`.

- `models`: `GET /v1/models` into the state's `models` (cut to 80 entries, newest first).
- `model {id}`: `get_file /v1/models/<id>/preview.bin` and `chat.put_file` as `application/octet-stream`, the file entry `model:<id>`. A refusal or a file over 8 MB says so, and the tab offers the PNG (`/v1/models/<id>/png`, file entry `modelpng:<id>`).
- Tab: **🧊 Модели** opens the list (search by name, source badge "сервер", "с ПК, синхронизировано HH:MM", "задание"), a model opens the viewer in the sheet (the module imported lazily from `viewer.js` next to `print.js`), a plate switcher for kits, "не удалось прочитать модель" on a parse error. A job with `model_id` gets **🧊 3D**.

- [ ] Tests: router actions and refusals, view lists models with badges, the mount smoke test opens a model with a fake viewer module.
- [ ] Fail, implement, `uv run pytest -q` and `node --test tests/tab/`.

### Task 7: docs and the owner's checks

**Files:** `docs/miniapp-phase3-check.md` (deploy: cad-workshop on the server pulled, `mesh-preview --all` on the server and the PC, slice-agent on the PC updated with `models_dir`, bambu-mcp to `/srv/bambu/app` and restart, `install.sh`, `relay deploy`, checks AC3.1 to AC3.3), `deploy/slice-agent/README.md` (`models_dir`), spec section 8 notes, cad-workshop docs.

- [ ] Write, check prose, run all suites.
