# Print quality: stage 0, stage 1 (measure) and the stage 3 spike, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the owner can measure print quality as numbers (banding index from a scan, a passport per print, linter warnings per slice), has a physical set-up check list, a recorded baseline, and we know whether the Studio CLI honours seam paint, modifier parts and per-object settings from our own 3MF.

**Architecture:** cad-workshop gets three reference coupons (plain parts with manifests). bambu-mcp gets a pure-Python banding analysis on the service (Pillow only, no numpy, as `plate_check.py`), a scan intake tool with its own config root (the `ready_3mf_root` pattern), passport data captured at slice and start time plus a read tool, and a G-code linter in the slice-agent whose result travels in the `/slice` answer into the job and the slice summary. The spike is throwaway code plus a report.

**Tech Stack:** Python ≥ 3.12, uv, pytest, Pillow, SQLite (store migrations in `store/db.py`), Starlette slice-agent, FastMCP tools; cad-workshop: build123d, trimesh.

**Spec:** `docs/superpowers/specs/2026-12-04-print-quality-program-design.md` (approved 2026-12-04). Read its stage 0, stage 1, "Order and spikes" and "Success criteria" sections.

## Global Constraints

- Safety rules of `2026-11-22-bambu-mcp-design.md` sections 9 and 16 unchanged: nothing here starts, resumes or stops a print.
- bambu-service runs under MemoryMax 150M on workshop with no numpy: service code uses Pillow and the standard library only.
- English for code, comments, docs, commits; Russian for owner-facing text (tool answers meant for the owner, Telegram lines, check lists).
- Every new MCP tool declares all four hints through the existing `READ` / `WRITE` constants in `mcp_server.py`.
- Each PR adds a `changes/<branch-with-dashes>.md` fragment (bambu-mcp) and a `CHANGELOG.md` entry per the repo's rule (cad-workshop).
- bambu-mcp work: worktree `E:\Projects\wt-bambu-quality`, its branch `docs/print-quality-program` (from `origin/dev`, holds the spec and this plan, uncommitted) renamed to `feat/quality-stage1`, PR into `dev`. Spec and this plan ride in that PR.
- cad-workshop work: a new worktree from `origin/main` (the main checkout holds the owner's uncommitted WIP and is 95 commits behind: never touch it), branch `feat/quality-coupons`.
- Store migration number: the next free `_SCHEMA_VERSION` on `dev` when the task starts (21 today; KB 5B plans 22). Renumber on rebase if another PR took it.
- Commits only on the owner's word (owner's CLAUDE.md); a subagent never commits on its own.
- Studio pinned at 02.08.02.61; no Studio code or profiles copied into either repo.

## Review Focus

1. A scan with the layers running vertically (coupon rotated 90°): the analysis picks the axis itself and reports the same index as the upright scan (test in Task 3).
2. A huge scan (A4 page, 1200 dpi PNG or TIFF): the service must not blow its 150M limit; over the pixel cap it refuses in Russian and asks to scan only the coupon (test in Task 3).
3. A phone photo with no DPI and no readable ticks, or under 4 px per layer: a clear Russian refusal, never a made-up index (test in Task 3).
4. A print with no layer height on record (printed from Studio, an older job): `attach_scan` asks for `layer_height_mm` instead of failing (test in Task 4).
5. G-code with no outer wall (vase mode, a tiny part) or settings with no `filament_max_volumetric_speed`: the linter skips that check and says nothing, no false warning (test in Task 6).

---

### Task 1: Reference coupons (cad-workshop)

**Files:**
- Create: `calibration/quality-wall/model.py`, `calibration/quality-seam/model.py`, `calibration/quality-small/model.py`, `calibration/quality-wall/README.md` (covers all three: what each is for, how to print and scan)
- Modify: `CHANGELOG.md`
- Test: `tests/test_quality_coupons.py`

**Interfaces:**
- Produces: three buildable folders; `uv run cad.py build calibration/quality-<name> --print-ready` writes `out/<name>.3mf` and `out/<name>.print.json`. NAME values: `quality-wall`, `quality-seam`, `quality-small`. Task 8 and the baseline use them.

Geometry (values pinned here, the builder may round to the profile's layer):
- `quality-wall`: a hollow box 40 × 20 × 60 mm (X × Y × Z), 2 mm walls, open top, plus a cylinder Ø30 × 60 mm beside it on a shared 1 mm base. The +Y face of the box carries a tick strip on its left 4 mm: 0.4 mm deep, 0.6 mm tall horizontal grooves every 5.0 mm from Z = 5 to Z = 55. Label `QW` embossed on the base (`cadlib.text.label`). `PRINT_HINTS = {"goal": "balanced"}`.
- `quality-seam`: a cylinder Ø30 × 40 mm and a box 30 × 30 × 40 mm with 6 mm vertical edge fillets, side by side on a 1 mm base, label `QS`. The box's -Y face has a vertical seam channel: a 1.2 × 1.2 mm square groove, full height. `PRINT_HINTS = {"goal": "quality"}`.
- `quality-small`: a square column 8 × 8 × 40 mm with the same tick strip on +Y (on 2 mm of width), on a 20 × 20 × 1 mm base, label `QSm`. `PRINT_HINTS = {"goal": "balanced"}`.

All three have `EXPECTED_BODIES = 1` (every shape sits on its base).

- [ ] **Step 1: Write the failing tests**: `test_quality_wall_builds` (one body, bbox height 61 ± 0.05, 11 tick grooves found as Z-intervals where a section at Y = 10.2 inside the strip is empty), `test_quality_seam_has_channel` (a section at mid-height shows the 1.2 mm notch on -Y), `test_quality_small_builds` (bbox 20 × 20 × 41 ± 0.05), `test_coupon_manifests_have_goals` (`--print-ready` manifests carry the goals above).
- [ ] **Step 2: Run** `uv run pytest tests/test_quality_coupons.py -v`. Expected: FAIL (folders missing).
- [ ] **Step 3: Implement** the three `model.py` from `templates/part_model.py`, `_validate` included. README in English.
- [ ] **Step 4: Run** `uv run pytest tests/test_quality_coupons.py -v` and `uv run cad.py build calibration/quality-wall --print-ready` (same for the other two). Expected: PASS, and every build report shows no ERROR line.
- [ ] **Step 5: Commit** (owner's word) and open the PR into `main`.

### Task 2: Stage 0 check list and baseline record (bambu-mcp docs)

**Files:**
- Create: `docs/print-quality-stage0-check.md` (Russian), `docs/print-quality-baseline.md` (English table, empty rows)
- Modify: `docs/roadmap.md` (new section "Print quality" with stages 0 to 5 and the spike; stage 1 "planned", this plan's path), `changes/feat-quality-stage1.md`

Content of the check list, in this order, each a checkbox with the "why" in one line: glass-of-water test before anything (note the result), paving or concrete slab under the printer, soft feet only under the slab, table against the wall or fixed to it, glass test again, printer vibration calibration rerun from the printer's screen, dry spools 1 (Elegoo PETG white) and 2 (SUNLU PETG blue) and record it with `mark_dried`, wash the plate with dish soap. Then "baseline": print `quality-wall` before stage 0 on spool 10 (grey ELEGOO PLA) and once after, scan each (flatbed, 600 dpi or more, wall face down, layers horizontal), send to the assistant with "это скан стенки печати #N".

Baseline table columns: date, print id, coupon, spool, before/after stage 0, banding index, class, layer peak px, notes.

- [ ] **Step 1:** Write both files and the roadmap rows. No tests.
- [ ] **Step 2:** `uv run pytest tests/test_no_owner_values.py -v` (docs must not leak owner values the test guards). Expected: PASS.
- [ ] **Step 3: Commit.**

### Task 3: Banding analysis (service, pure Python)

**Files:**
- Create: `src/bambu_mcp/banding.py`
- Test: `tests/test_banding.py` (synthetic images made with Pillow in the test)

**Interfaces:**
- Produces:
  - `class BandingError(Exception)` with `.text: str` (Russian, for the owner).
  - `@dataclass(frozen=True) class BandingReport: index: float; kind: Literal["clean", "periodic", "noise"]; period_layers: float | None; px_per_mm: float; scale_source: Literal["dpi", "ticks", "given"]; axis: Literal["rows", "columns"]; layer_peak_px: float`
  - `def analyze_wall(data: bytes, *, layer_height_mm: float, px_per_mm: float | None = None) -> BandingReport` (raises `BandingError`)
  - `MAX_PIXELS = 40_000_000`, `MIN_PX_PER_LAYER = 4.0`

Method (decides what the tests pin):
1. Open with Pillow, refuse over `MAX_PIXELS` before decoding (JPEG: `draft` may bring it under the cap first). Grayscale.
2. Scale: `px_per_mm` argument, else the image's DPI (`info["dpi"]` / 25.4), else ticks: the strongest spectral peak with a period between 2 and 400 px in the profile of the left 10 % of the image is the 5 mm tick spacing. None found: `BandingError`.
3. For each axis, profile = mean of the central 60 % band (BOX resize to one pixel wide or high). Detrend by subtracting a linear fit. FFT with an own iterative radix-2 implementation, zero-padded to a power of two.
4. Layer frequency f_L = 1 / (layer_height_mm × px_per_mm) cycles per px. The axis whose spectrum has the larger peak within ±10 % of f_L wins. Under `MIN_PX_PER_LAYER` px per layer: `BandingError`.
5. `index` = 100 × RMS of the profile low-passed below 0.8 × f_L, divided by the profile mean (brightness variation at scales longer than a layer, in percent).
6. `kind`: `clean` if index < 0.5; `periodic` if the strongest low-band peak is over 6 × the median low-band power, with `period_layers` = its period in layers; else `noise`. (Thresholds are first guesses, kept as module constants.)

- [ ] **Step 1: Write the failing tests:**
  - `test_fft_matches_direct_dft` (random 64 samples, max abs difference < 1e-9).
  - `test_clean_stripes_only_layer_period` (image 600 × 1200 px, 25 px/mm via `px_per_mm`, sinusoidal stripes every 5 px for 0.2 mm layers): `kind == "clean"`, `layer_peak_px` within 5 ± 0.25.
  - `test_periodic_banding_every_10_layers` (same plus a brightness wave every 50 px): `kind == "periodic"`, `period_layers` within 10 ± 0.5, `index > 0.5`.
  - `test_noise_banding` (same plus seeded random row offsets): `kind == "noise"`.
  - `test_rotated_scan_same_index` (the periodic image rotated 90°): `axis == "columns"`, index within 5 % of the upright one.
  - `test_dpi_scale` (DPI 635 saved in a PNG, no `px_per_mm`): `scale_source == "dpi"`, `px_per_mm` 25.0 ± 0.01.
  - `test_ticks_scale` (no DPI, dark tick lines every 125 px in the left strip): `scale_source == "ticks"`, `px_per_mm` 25 ± 0.5.
  - `test_refuses_huge_image` (a PNG header claiming 9000 × 9000): `BandingError`, text mentions scanning only the coupon.
  - `test_refuses_low_resolution` (3 px per layer): `BandingError`.
  - `test_refuses_no_scale` (no DPI, no ticks, no `px_per_mm`): `BandingError`.
- [ ] **Step 2: Run** `uv run pytest tests/test_banding.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `banding.py` as above.
- [ ] **Step 4: Run** the tests. Expected: PASS. Also time one 4000 × 6000 JPEG in a test marked `slow`: under 10 s and peak RSS growth under 60 MB (`tracemalloc` for Python objects, the check is advisory).
- [ ] **Step 5: Commit.**

### Task 4: Scan intake and store

**Files:**
- Modify: `src/bambu_mcp/config.py` (`scans_root: Path | None`, validated like `ready_3mf_root`), `config.example.toml`, `src/bambu_mcp/store/db.py` (migration), `src/bambu_mcp/store/schema.sql` (fresh-install DDL kept in step with migrations as the repo does), `src/bambu_mcp/store/models.py`, `src/bambu_mcp/mcp_server.py`
- Create: `src/bambu_mcp/scans.py`
- Test: `tests/test_scans.py`, `tests/store/` (migration test in the existing style), `tests/test_mcp_server.py` (hints)

**Interfaces:**
- Consumes: `analyze_wall`, `BandingReport`, `BandingError` (Task 3); `jobs._inside(path, root, what)` for the root check.
- Produces:
  - Table `scans(id INTEGER PRIMARY KEY, print_id INTEGER NOT NULL REFERENCES prints(id), coupon TEXT NOT NULL, file TEXT NOT NULL, sha256 TEXT NOT NULL, layer_height_mm REAL, report_json TEXT, created_at TEXT NOT NULL)`.
  - `Store.add_scan(...) -> Scan`, `Store.scans_for_print(print_id: int) -> list[Scan]`.
  - `def attach_scan(store, settings, print_id: int, path: Path, coupon: str, layer_height_mm: float | None, px_per_mm: float | None) -> tuple[Scan, BandingReport | None]` in `scans.py`, raising `ScanError(text)`.
  - MCP tools `attach_scan(print_id: int, path: str, coupon: str = "wall", layer_height_mm: float | None = None, px_per_mm: float | None = None)` (`WRITE`) and `scans(print_id: int)` (`READ`).
  - Stored copy: `<data dir>/scans/<scan id>.<ext>` (same parent as `jobs.job_dir`), so the assistant's file may be deleted afterwards.

Rules: `coupon` in `("wall", "seam", "small", "other")`; only `wall` and `small` are analysed, the others are stored for the eye. Layer height: argument, else the print's job `result_json["plates"][plate-1]["layer_height"]`, else `ScanError` asking for `layer_height_mm`. Accepted types: JPEG, PNG, TIFF by content (Pillow `format`), max 60 MB file. The answer is Russian: index, kind in words (`чисто`, `полосы каждые N слоёв: механика`, `неровные полосы: экструзия`), the scale source.

- [ ] **Step 1: Write the failing tests:** `test_root_unset_refuses`, `test_path_outside_root_refused`, `test_symlink_escape_refused`, `test_unknown_print_refused`, `test_wall_scan_stored_and_analysed` (fixture image from Task 3's helper, file copied, row present, report stored), `test_layer_height_from_job`, `test_no_layer_height_asks_for_it` (foreign print row without job: text names `layer_height_mm`), `test_seam_scan_stored_not_analysed`, `test_not_an_image_refused`, migration test from the previous version, `test_new_tools_have_all_hints`.
- [ ] **Step 2: Run** `uv run pytest tests/test_scans.py tests/store -v`. Expected: FAIL.
- [ ] **Step 3: Implement** config, migration, store methods, `scans.py`, tools.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all PASS.
- [ ] **Step 5: Commit.**

### Task 5: Passport data captured at slice and start

**Files:**
- Modify: `src/bambu_mcp/service.py` (slice result record near the `result = {...}` block, print start), `src/bambu_mcp/printer/state.py` or `link.py` (firmware from the `get_version` reply), `src/bambu_mcp/store/db.py` + `schema.sql` (same migration as Task 4 if unreleased, else the next), `src/bambu_mcp/store/models.py`
- Test: `tests/test_service.py`, `tests/printer/` (version reply fixture)

**Interfaces:**
- Produces:
  - In a sliced job's `result_json`: `"filament_presets": [{"index": int, "name": str | None, "values_sha256": str | None}]` (name and hash of the `filament_resolve.Resolution` values per filament, `None` for an unlinked spool, which slices on the Generic base).
  - `prints.start_flags TEXT` (JSON of the `print_flags` actually sent) and `prints.firmware TEXT` (the `ota` module `sw_ver`, NULL when not yet reported).
  - `PrinterState.firmware: str | None`.

- [ ] **Step 1: Write the failing tests:** `test_get_version_sets_firmware` (fixture `{"info": {"command": "get_version", "module": [{"name": "ota", "sw_ver": "01.03.00.00"}, ...]}}`), `test_sliced_result_records_presets` (linked spool: name `BMCP ...` and a 64-hex hash; unlinked: both null), `test_start_records_flags_and_firmware`, `test_start_without_firmware_records_null`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** `name` is `Resolution.preset_name`; the hash is sha256 of `{"base": Resolution.base, "values": Resolution.overrides()}` as canonical JSON (`sort_keys=True`, `separators=(",", ":")`).
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 6: G-code linter v1 (slice-agent)

**Files:**
- Create: `src/slice_agent/lint.py`
- Modify: `src/slice_agent/app.py` (`/slice` answer gains `lint`, docstring at the top too), `src/slice_agent/output.py` only if a shared reader helper is needed
- Test: `tests/slice_agent/test_lint.py` with small hand-written G-code inside a zip fixture

**Interfaces:**
- Consumes: `output.FEATURES`, `_ROLE_RE`, `_number`, `MAX_GCODE_BYTES`, `MAX_GCODE_LINE`; layer markers as `toolpath._LAYER_MARKERS`.
- Produces: `def lint_plate(sliced: Path, plate: int) -> dict | None`, returning
  `{"layers": int, "outer_wall_mm_s": float | None, "slowed_layers": int, "slowed_ranges_mm": [[z_from, z_to], ...], "flow_limit_mm3_s": float | None, "max_flow_mm3_s": float | None, "over_flow_moves": int}`; `None` when the plate's G-code cannot be read. The `/slice` answer gets `"lint": {"<plate>": {...}}` for the plates it sliced, or `null`.

Rules: outer wall speed of a layer = the median `F` (mm/min ÷ 60) over its outer-wall extruding moves; a layer is slowed when that is under 0.9 × the plate median; ranges merge consecutive slowed layers (max 10 ranges). Flow of a move = E × filament cross-section ÷ move time (length ÷ F); filament diameter and `filament_max_volumetric_speed` from `Metadata/project_settings.config` (first filament of the plate when several); a move counts as over when flow > 1.05 × limit. No outer wall moves: `outer_wall_mm_s` null and `slowed_layers` 0. No limit in settings: `flow_limit_mm3_s` null, `over_flow_moves` 0. Travel over top surfaces is left to linter v2 (stage 4).

- [ ] **Step 1: Write the failing tests:** `test_steady_walls_no_slowdown`, `test_slowed_layers_found_and_ranged` (layers 5–7 at 60 % speed: `slowed_layers == 3`, one range with their Z), `test_over_flow_counted`, `test_no_outer_wall_silent`, `test_no_flow_limit_silent`, `test_unreadable_plate_none`, `test_slice_answer_carries_lint` (app test with a stubbed runner, as the existing `/slice` tests do).
- [ ] **Step 2: Run** `uv run pytest tests/slice_agent/test_lint.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** A lint failure must never fail the slice: catch, log the type, answer `lint: null`.
- [ ] **Step 4: Run** `uv run pytest tests/slice_agent -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 7: Lint in the job, the summary and the passport tool

**Files:**
- Modify: `src/bambu_mcp/slicer.py` (`SliceOutcome.lint: dict | None`, validated in `_ok`: unknown shape → None and a log line, never a failed slice), `src/bambu_mcp/service.py` (`result_json["lint"]`), `src/bambu_mcp/messages.py` (summary lines), `src/bambu_mcp/mcp_server.py` (`print_passport` tool)
- Create: `src/bambu_mcp/passport.py`
- Test: `tests/test_slicer.py`, `tests/test_messages.py`, `tests/test_passport.py`, `tests/test_mcp_server.py`

**Interfaces:**
- Consumes: Task 4 `Store.scans_for_print`, Task 5 columns and `filament_presets`, Task 6 `lint` shape.
- Produces: `def passport(store, print_id: int) -> dict` with keys `print` (name, started/ended, outcome, spool), `model` (job name, manifest `source` commit and file sha when present), `slicer` (version, process_set, named_set, nozzle, plate_type), `filaments` (`filament_presets`), `start_flags`, `firmware`, `k` (`"не отслеживается до KB stage 3"`), `lint`, `scans` (id, coupon, index, kind). MCP tool `print_passport(print_id: int)` (`READ`).

Summary lines (Russian, exact): slowed layers → `⚠️ {n} из {layers} слоёв печатаются медленнее ради охлаждения ({ranges} мм): на стенке может проступить полоса`; over flow → `⚠️ {m} движений быстрее предела расхода {limit} мм³/с: подача может не успевать`. Nothing when `lint` is missing (older agent) or clean.

- [ ] **Step 1: Write the failing tests:** `test_outcome_keeps_lint`, `test_outcome_bad_lint_ignored`, `test_summary_slowed_line` (exact text with ranges `8–15`), `test_summary_flow_line`, `test_summary_silent_without_lint`, `test_passport_full` (print with job, scans, flags, firmware), `test_passport_foreign_print` (no job: model and slicer null, still answers), `test_passport_unknown_print_error`, hints test.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit**, write `changes/feat-quality-stage1.md`, open the PR into `dev`, then deploy per `deploy/README.md` on the owner's OK (service: `scans_root` in `/srv/bambu/config.toml`, the assistant's scans folder under `/home/shiba-srv/workspaces/shiba/`; PC slice-agent restarted with the gotcha in mind: stop the python child on :11436, then `schtasks /run`). Add an owner check `docs/print-quality-stage1-check.md` (Russian: slice a coupon and read the lint lines, attach a scan, open the passport).

### Task 8: Spike: roles in a Bambu 3MF (throwaway)

**Files:**
- Create: `spikes/roles-3mf/make_3mf.py` (not imported by the package, no tests), `docs/print-quality-spike.md` (report)

Steps:
- [ ] **Step 1:** Take `quality-seam`'s mesh from Task 1. Find the seam paint encoding (`paint_seam` per triangle) from Studio 02.08's source (`TriangleSelector` serialisation) or, faster, have the owner paint one triangle in the Studio GUI and save: read the attribute from the saved file. Write which in the report.
- [ ] **Step 2:** `make_3mf.py` writes four Bambu 3MFs of the coupon: (a) seam paint enforcing the channel triangles, blocking the cylinder except a back strip; (b) as (a) plus a modifier part (a 10 mm cube around one box corner) with `wall_loops = 5`; (c) object-level `outer_wall_speed = 60` and `seam_slope_type = "all"` in `model_settings.config`; (d) plain (control).
- [ ] **Step 3:** Slice each through the slice-agent's own command (`runner.build_command` with the default process set), plus (c) again with a global `outer_wall_speed` override to see who wins. Also slice the plain coupon with overrides `seam_slope_type` and `outer_wall_acceleration` through `Overrides`.
- [ ] **Step 4:** Read the G-code (the Task 6 reader): seam start points per layer against the painted region, wall count inside the modifier cube, outer wall `F` and `M204` acceleration values. Record each answer in the report: honoured yes/no, which setting wins, exact keys accepted.
- [ ] **Step 5:** The owner prints (a), (c), (d) and `seam_position = back` on spool 10 (each start on the owner's Telegram press), scans them, `attach_scan` with `coupon="seam"`. The report ends with the owner's verdict on the scans and "what stage 3 can rely on".
- [ ] **Step 6: Commit** the script and the report on a `spike/roles-3mf` branch (owner's word), no PR into `dev` unless the owner wants the report there.

## Order

Task 1 first (Task 8 and the baseline need the coupons). Tasks 2 to 7 in order (each consumes the previous). Task 8 after Task 6 (it uses the lint reader) and after Task 1.

Baseline timing: the "before stage 0" `quality-wall` is printed as soon as Task 1 is on workshop, before the owner touches the table; the piece is kept and scanned later (a scan attaches to its print id at any time). Stage 0 then, the "after" print, and both scans go in once Task 7 is deployed.

Deviation from the spec, noted for the owner: linter v1 leaves out "travel over top surfaces" (moved to linter v2 in stage 4), it needs the top-surface geometry per layer that the v1 reader does not build.
