# Multi-colour prints Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Print a job from several AMS slots (one per filament) and create jobs from a ready 3MF, through the existing proposal → slice → pre-flight → confirmation path.

**Architecture:** A ready 3MF is cleaned and turned into an ordinary schema-1 manifest with an optional `filaments` list (root and per plate). A job stores `{filament_index: slot}` in a new `slots_json`; the plan resolves one `SlotChoice` per used filament. The slice request carries one preset and colour per declared filament; the start sends one `ams_mapping` entry per declared filament (-1 for unused). The journal keeps per-spool grams in a new `print_spools` table. A job with one used filament takes exactly today's code paths and data.

**Tech Stack:** Python 3.12, uv, pytest, ruff, SQLite (store/db.py migrations), Starlette, FastMCP, Bambu Studio CLI 02.08.02.61 (slice-agent on Windows).

**Spec:** `docs/superpowers/specs/2026-11-30-multicolor-prints-design.md`

## Global Constraints

- Single-colour jobs: same stored rows, same `project_file` payload, same `gate_hash`, same messages and buttons as before. Every task that touches a shared path adds a regression test proving it.
- No path starts a print without the owner's press; the gate hash covers the whole mapping for multi-filament jobs.
- Owner-facing text in Russian (Markdown escaped with `messages.md_literal`); code, docs, commits in English.
- DB changes only as new numbered migrations in `src/bambu_mcp/store/db.py`, forward only.
- slice-agent code must run on Windows: `pathlib` only, no POSIX-only calls.
- Each PR: tests + `uv run ruff check` + full `uv run pytest -q` green, docs updated in the same PR (README, CHANGELOG, `docs/` as touched). Branch → push → PR → checks → merge; never push to main, never force-push, never delete branches.
- `multi_filament` stays in the P2S profile's `unverified` until the owner's supervised paw print succeeds.

## Review Focus

1. The paw file declares 4 filaments and uses 1 and 3: `ams_mapping` must have 4 entries with `-1` at indexes 2 and 4, and the slice must load 4 presets (Task 6, Task 8 tests).
2. Two used filaments of the same material but only one loaded slot of it: auto-pick must not silently put both in one slot; the plan reports "нет слота" for the second (Task 4 test).
3. A 3MF that changes colour by layer (`custom_gcode_per_layer.xml` with a tool change) or by height range must be refused at intake, not printed with a missing slot (Task 2 test).
4. One spool feeding two filaments (same material and colour chosen by the owner): pre-flight must sum both filaments' grams against its remainder (Task 8 test).
5. An older slice-agent that rejects `filaments` must give the owner "обнови slice-agent на ПК", not a generic slice failure (Task 6 test).

---

## PR 1: manifest filaments and jobs from a ready 3MF

### Task 1: Manifest `filaments`

**Files:**
- Modify: `src/bambu_mcp/manifest.py` (dataclasses `PlateInfo`, `Manifest`; `_plate`, `parse_manifest`)
- Test: `tests/test_manifest.py`

**Interfaces:**
- Produces: `FilamentInfo(index: int, material: str, color: str, name: str | None = None)` (frozen dataclass, `color` normalised to `#RRGGBB` upper-case); `Manifest.filaments: tuple[FilamentInfo, ...] = ()`; `PlateInfo.filaments: tuple[int, ...] = ()` (indexes used on that plate; defaults to all root indexes when the plate omits it); `def used_filaments(m: Manifest, plate: int | None = None) -> tuple[FilamentInfo, ...]` (all root filaments, or those of one plate); `def is_multi(m: Manifest, plate: int | None = None) -> bool` (more than one used filament).

- [ ] **Step 1: Write failing tests**
  - `test_filaments_absent_is_single`: today's manifest fixture parses with `filaments == ()` and `is_multi(m) is False`.
  - `test_filaments_parsed`: root `filaments=[{"index":1,"material":"PLA","color":"#ffffff"},{"index":3,"material":"PLA","color":"#792b36"}]` → `m.filaments[1] == FilamentInfo(3, "PLA", "#792B36", None)`, `is_multi(m)`.
  - `test_plate_filaments`: kit with plate 1 `filaments:[1]`, plate 2 `filaments:[1,3]` → `is_multi(m, 1) is False`, `is_multi(m, 2) is True`.
  - `test_filaments_rejected` (parametrised): duplicate index; index 0 or 17; 17 entries; colour `"red"`; empty material; plate listing an index not in root → each raises `ManifestError`.
- [ ] **Step 2:** `uv run pytest tests/test_manifest.py -q` → the new tests FAIL.
- [ ] **Step 3:** Implement in `manifest.py`; `SCHEMA` stays 1.
- [ ] **Step 4:** Tests pass; full `uv run pytest -q` passes.
- [ ] **Step 5:** Commit `feat(manifest): optional filament list per manifest and plate`.

### Task 2: Reading and cleaning a ready 3MF

**Files:**
- Create: `src/bambu_mcp/readymade.py`
- Create: `tests/test_readymade.py`, fixtures `tests/fixtures/ready/` (small hand-built 3MFs made by a helper in the test module, not downloaded models)

**Interfaces:**
- Produces:
  - `class ReadyError(Exception)`: `.text` Russian for the owner, `str()` English.
  - `def paint_filaments(code: str) -> set[int]`: filament indexes (1-based) in one `paint_color` attribute.
  - `@dataclass(frozen=True) class ReadyInfo`: `plates: tuple[ReadyPlate, ...]`, `filaments: tuple[FilamentInfo, ...]` (used only), `declared: int` (filament count in project settings).
  - `@dataclass(frozen=True) class ReadyPlate`: `index: int`, `objects: tuple[dict, ...]` (`{"name", "bbox_mm": [x, y, z], "volume_mm3"}`), `filaments: tuple[int, ...]`.
  - `def read_3mf(data: bytes) -> ReadyInfo`
  - `def clean_3mf(data: bytes) -> bytes`
  - `def manifest_for(info: ReadyInfo, name: str, file: str, clean_sha256: str, original_sha256: str, original_name: str, density: Mapping[str, float]) -> dict` (a schema-1 manifest dict that `parse_manifest` accepts: `checks` `{}`-equivalent per Task 1 rules, `print_ready: true`, `profile.material` = first used filament's, `profile.nozzle_mm` 0.4, `estimate.grams` = volume × density, `source.kind = "3mf"`, `source.declared_filaments = info.declared`, `source.original_sha256`, `source.original_name`).
- Consumes: `FilamentInfo` (Task 1).

`paint_color` encoding (Bambu/Orca `TriangleSelector` serialisation): the string is hex nibbles read **from the end**; each nibble's low 2 bits are the split count, a leaf stores its state in the upper 2 bits, and state 3 means the state continues in the next nibble as `next + 3`. Only the set of leaf states is needed; state 0 means "the object's own filament" (map it to that part's `extruder`), state n ≥ 1 is filament n. Pin it with tests built from known strings, e.g. `"4"` → {1}, `"8"` → {2}, `"0C"` → {3} and a split triangle mixing two states.

- [ ] **Step 1: Write failing tests**
  - `test_paint_filaments_known_codes`: the strings above and two strings copied from the paw file in the spec's test fixture (`"004006003003"` → a set ⊆ {1,2,3} that the test asserts exactly once decoded by hand in the test docstring).
  - `test_read_paw_like`: a fixture 3MF with 4 declared filaments, object extruder 3, one part extruder 1 and paint states {1,3} → `[f.index for f in info.filaments] == [1, 3]`, `info.declared == 4`, colours/materials from `project_settings.config`.
  - `test_unused_declared_left_out`.
  - `test_refuses_layer_tool_change`: fixture with `Metadata/custom_gcode_per_layer.xml` containing a `type="2"` (tool change) entry → `ReadyError`, `.text` contains "смена цвета по высоте".
  - `test_refuses_height_range_extruder`: `layer_config_ranges` with an `extruder` key → `ReadyError`.
  - `test_refuses_not_3mf`, `test_refuses_no_plates`, `test_refuses_too_big` (zip member over cap) → `ReadyError`.
  - `test_xml_entities_not_expanded`: a billion-laughs entity in `model_settings.config` → `ReadyError`, no hang (parse with `defusedxml` if already a dependency, else `xml.etree` with a DOCTYPE refusal).
  - `test_clean_strips_author_settings`: after `clean_3mf`, `model_settings.config` keeps only `name`, `extruder`, `matrix`, `source_*` metadata and part subtypes; `layer_config_ranges`, `paint_supports`, `paint_seam`, `flush_volumes_matrix` are gone; `paint_color` and geometry bytes unchanged; `read_3mf(clean)` gives the same `filaments`.
  - `test_manifest_for_parses`: `parse_manifest(manifest_for(...))` succeeds, `is_multi` true, plate filaments match.
- [ ] **Step 2:** Run, FAIL.
- [ ] **Step 3:** Implement `readymade.py`. Size caps reuse `jobs.MAX_FILE_BYTES`; per-member cap 64 MiB uncompressed.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: read and clean a ready 3MF into a manifest`.

### Task 3: `create_job_from_3mf` (tool, config, upload)

**Files:**
- Modify: `src/bambu_mcp/config.py` (`ready_3mf_root: Path | None`, validated like `jobs_root_allowed`), `config.example.toml`
- Modify: `src/bambu_mcp/jobs.py` (new `create_job_from_3mf`), `src/bambu_mcp/service.py` (wrapper), `src/bambu_mcp/mcp_server.py` (tool + `POST /jobs/3mf`), `src/bambu_mcp/upload.py` (`--3mf FILE`)
- Modify: `README.md`, `CHANGELOG.md`, `docs/` tool list if present
- Test: `tests/test_jobs.py`, `tests/test_mcp_server.py`, `tests/test_upload.py`

**Interfaces:**
- Consumes: `read_3mf`, `clean_3mf`, `manifest_for`, `ReadyError` (Task 2).
- Produces: `jobs.create_job_from_3mf(store: Store, settings: Settings, path: Path, root: Path, name: str | None = None) -> Job` (stores the cleaned file as the job file; `name` defaults to the file stem through `names.slug`-compatible cleanup); MCP tool `create_job_from_3mf(path: str, name: str | None = None) -> dict` returning the same shape as `create_job`; HTTP `POST /jobs/3mf` multipart `file` (+ optional `name`) → 201 `{"job_id", ...}`.

- [ ] **Step 1: Failing tests**: unset root → tool error "ready_3mf_root is not set"; path outside root (and a symlink escaping it) → refused; paw-like fixture → job with `kind "part"`, manifest `is_multi`, `file_sha256` = sha of the cleaned bytes, `source.original_sha256` = sha of the input; `ReadyError` → tool error carrying `.text`; upload CLI `--3mf` posts to `/jobs/3mf`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement (reuse `jobs._inside`, `_read_capped`, `_create`). **Step 4:** PASS, full suite + ruff.
- [ ] **Step 5:** Commit; open PR 1 ("Jobs from a ready 3MF, manifest filament list"), wait for checks, merge.
- [ ] **Step 6:** Owner's machine: add `ready_3mf_root = "/home/shiba-srv/workspaces/shiba/prints"` to `/srv/bambu/config.toml`, deploy as `deploy/README.md` says, restart `bambu-service`; tell the owner.

## PR 2: slot mapping and proposal

### Task 4: Store mapping and pick slots per filament

**Files:**
- Modify: `src/bambu_mcp/store/db.py` (migration: `ALTER TABLE jobs ADD COLUMN slots_json TEXT;`; `update_job` allows `slots_json`), `src/bambu_mcp/store/models.py` (`Job.slots_json: str | None = None`)
- Modify: `src/bambu_mcp/proposal.py`
- Test: `tests/test_proposal.py`, `tests/test_store.py`

**Interfaces:**
- Produces:
  - `def pick_slots(trays: Sequence[Tray], spools_by_slot: Mapping[tuple[int, int], Spool], filaments: Sequence[FilamentInfo], forced: Mapping[int, tuple[int, int]]) -> dict[int, SlotChoice]` — keys are filament indexes of `filaments` (one plate's used filaments). Forced entries go through `_forced_slot`. Others: usable slots not yet taken, same material first, then smallest RGB distance between `FilamentInfo.color` and the spool's `color_hex` (tray colour as fallback), ties by slot number. Two filaments share a slot only when the owner forced it. No candidate left: `SlotChoice(None, None, None, warning)` with warning `"⚠️ Нет свободного слота с {material} для цвета {index}"`.
  - `def slots_from_json(text: str | None) -> dict[int, int]` / `def slots_to_json(m: Mapping[int, int]) -> str` (keys as strings in JSON, validated 1..16 both sides).
- Consumes: `FilamentInfo`, `used_filaments` (Task 1).

- [ ] **Step 1: Failing tests**: two filaments, AMS with PLA white (slot 1), PLA ruby red (slot 4), PLA wood (slot 3) → white→1, `#792B36`→4; owner forced {3: slot 4, 1: slot 3} → exactly that; only one PLA slot loaded and two PLA filaments → first gets it, second's choice has `ams is None` and the "Нет свободного слота" warning (Review Focus 2); forced unusable slot → `SlotUnusable`; migration leaves existing jobs with `slots_json is None`; JSON round-trip and rejection of slot 0 or 17.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Commit `feat: per-filament slot choice for multi-filament jobs`.

### Task 5: Plan, proposal and tools take `slots`

**Files:**
- Modify: `src/bambu_mcp/service.py` (`SlicePlan`, `_plan`, `propose`, `slice_job`, `start_slice`, `_proposal`, callback handler for `job:<id>:fslot:<filament>:<n>` and `job:<id>:fpick:<filament>`), `src/bambu_mcp/messages.py` (`filament_lines`, `filament_slot_buttons`), `src/bambu_mcp/mcp_server.py` (`propose_job`, `slice_job` gain `slots: dict[str, int] | None`), `src/bambu_mcp/app_api.py` (Print tab job JSON gains read-only `"filaments": [{"index","color","slot","spool"}]`)
- Modify: README/CHANGELOG, MCP server instructions text for the two tools
- Test: `tests/test_service_proposal.py` (or the existing proposal/service test module), `tests/test_messages.py`, `tests/test_app_api.py`

**Interfaces:**
- Consumes: `pick_slots`, `slots_from_json`, `slots_to_json` (Task 4); `is_multi`, `used_filaments` (Task 1).
- Produces: `SlicePlan.choices: Mapping[int, SlotChoice]` (empty for a single-filament job; then `choice` is used as today), `SlicePlan.presets: tuple[str, ...]` (one filament preset per **declared** filament, index order; unused ones get the first used filament's preset; empty for single), `SlicePlan.colors: tuple[str, ...]` (same order, spool `color_hex` or the file colour for unused); `Service.propose(job_id, slot=None, goal=None, slots: Mapping[int, int] | None = None)`, same `slots` on `slice_job`/`start_slice`. Passing `slot` for a multi job raises `ValueError("this job uses several filaments: pass slots={filament: slot}")`; passing `slots` for a single job raises the mirror error. `declared` count comes from the manifest: add `declared_filaments: int` to `Manifest` source handling as `source.get("declared_filaments")`, set by `manifest_for` (Task 2) — if absent, `max(index)`.
- Proposal (multi): one line per used filament `"{n}. ⬤ {file colour hex} → {slot words} {spool material} {spool colour name} ({remaining} г)"` plus each `SlotChoice.warning`; under it one "🎨 Цвет {n}: сменить слот" button per filament (`job:<id>:fpick:<n>`), which answers with that filament's usable-slot rows (`job:<id>:fslot:<n>:<slot>`, ids ≤ 64 bytes). The single-filament proposal text and buttons are byte-identical to today (snapshot test against the current output).

- [ ] **Step 1: Failing tests**: multi job proposal lists both filaments with chosen slots; pressing `fslot` stores `slots_json` and re-sends the proposal; `slot=` on a multi job → the error above; single-job proposal snapshot unchanged; app API exposes `filaments` for multi, omits it for single.
- [ ] **Step 2–4:** FAIL → implement → PASS (full suite, ruff).
- [ ] **Step 5:** Commit; open PR 2, checks, merge, deploy service, restart.

## PR 3: slicing with several filaments

### Task 6: slice-agent and `SliceRequest`

**Files:**
- Modify: `src/bambu_mcp/slicer.py` (`SliceRequest.filaments: tuple[str, ...]`, `colors: tuple[str, ...]`; `to_json` sends `filaments`/`colors` when more than one, else today's `filament`; a 4xx body naming `filaments` → `SliceError` text `"обнови slice-agent на ПК: он не знает многоцветную нарезку"`)
- Modify: `src/slice_agent/app.py` (`parse_job`: accept `filaments` list 1..16 and `colors` of equal length, or legacy `filament`), `src/slice_agent/runner.py` (`build_command(..., filaments: Sequence[str], colors: Sequence[str] | None, ...)`)
- Modify: `src/bambu_mcp/service.py` `_slice_once`, `_preset_problem` (every preset in `plan.presets` must be non-empty)
- Modify: `deploy/slice-agent/README.md` (update steps + golden test), CHANGELOG
- Test: `tests/test_slicer.py`, `tests/test_slice_agent_app.py`, `tests/test_runner.py`

**Interfaces:**
- Consumes: `SlicePlan.presets`, `SlicePlan.colors` (Task 5).
- Produces: for more than one filament, `build_command` writes into the job's work dir one filament JSON per declared filament (a copy of `filament-<slug>.json` with `filament_colour` set to that colour) and a process copy with `enable_prime_tower = "1"`, `support_filament = "0"`, `support_interface_filament = "0"`, and passes `--load-filaments` as the `;`-joined paths in index order. Single filament: argv identical to today (test compares against a stored expected argv).

- [ ] **Step 1: Failing tests**: four filaments → `--load-filaments` has 4 paths in order and each copy's `filament_colour` matches; process copy keys as above; unknown preset in the list → `ValueError`; legacy `filament` request still parses; single-filament argv unchanged; service maps an agent 400 mentioning `filaments` to the update text (Review Focus 5).
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Commit; open PR 3, checks, merge.

### Task 7: Update the PC agent and golden test (owner + agent)

- [ ] **Step 1:** Send the owner the update steps from `deploy/slice-agent/README.md` (git pull in the agent clone, `slice-agent flatten` not needed unless presets change, restart the scheduled task).
- [ ] **Step 2:** After the owner confirms, create the paw job: `create_job_from_3mf` on `/home/shiba-srv/workspaces/shiba/prints/paw-names/single/Чукі.3mf`, `propose_job(slots={"3": 4, "1": 3})`, `slice_job`.
- [ ] **Step 3:** Check the sliced file: two filaments with grams > 0 for indexes 1 and 3, prime tower present, the plate PNG shows the name in the top colour. If paint was dropped (one filament only), stop and report to the owner before PR 4.
- [ ] **Step 4:** Record the result in `docs/multicolor-golden-test.md` in PR 4.

## PR 4: start and pre-flight

### Task 8: `project_file` mapping, gate hash, pre-flight per filament

**Files:**
- Modify: `src/bambu_mcp/printer/link.py` (`project_file(..., feeds: Sequence[tuple[int, int] | None] | None = None)`; `start_project(..., feeds=None)`; `_is_project_file` accepts the rebuilt multi payload), `src/bambu_profiles/p2s.toml` (`unverified += "multi_filament"`) and other profiles the same
- Modify: `src/bambu_mcp/printgate.py` (`gate_hash(..., slots: Mapping[int, int] | None = None)` — key `"slots"` added to the canonical JSON only when given; `PrintFileInfo.filaments: tuple[FilamentUse, ...]`; `preflight(..., choices: Mapping[int, SlotChoice] | None = None, spools_by_filament: Mapping[int, Spool | None] | None = None)`)
- Modify: `src/slice_agent/output.py` if needed so each plate exposes filament ids with their types and grams aligned
- Modify: `src/bambu_mcp/service.py` (`prepare_print`, `_prepare_pressed`, `_prepare_for_app`, gate computation), `messages.py` (confirmation lists each colour → slot; warning `"⚠️ Многоцветная печать ещё не проверена на этом принтере: смотри за первыми слоями"` while `multi_filament` is unverified)
- Test: `tests/test_link.py`, `tests/test_printgate.py`, `tests/test_service_prepare.py`

**Interfaces:**
- Produces: `FilamentUse(index: int, material: str, grams: float)`; `feeds[i]` is the `(ams, slot)` of declared filament `i + 1` or `None` when unused → `ams_mapping[i] = ams * ams_slots + slot` or `-1`, `ams_mapping2[i] = {"ams_id", "slot_id"}` or `{"ams_id": 255, "slot_id": 255}`, `use_ams: true`. `feeds=None` → today's payload byte-for-byte.
- Pre-flight multi: `_slot_lines` per used filament prefixed `"Цвет {index}: "`; remainder check sums grams per spool id × `SPOOL_MARGIN`; the external spool in a multi mapping is a blocking line `"Многоцветная печать идёт только из слотов AMS"`; the "несколько филаментов, а печать из одного слота" line only when `choices` is None.

- [ ] **Step 1: Failing tests**: paw mapping (declared 4, used {1: slot 3, 3: slot 4}) → `ams_mapping == [2, -1, 3, -1]` and matching `ams_mapping2` (Review Focus 1); single payload equals a stored fixture of today's payload; `gate_hash` without `slots` equals today's value for fixed inputs, with `slots` differs and changes when one slot changes; pre-flight: wrong material in one slot blocks with "Цвет 3:"; one spool for two filaments with 40 g + 30 g and 70 g left blocks (Review Focus 4); external spool in mapping blocks; unverified warning present.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Commit; open PR 4 (with `docs/multicolor-golden-test.md`), checks, merge, deploy, restart.

## PR 5: journal per spool

### Task 9: `print_spools`, deduction and cost

**Files:**
- Modify: `src/bambu_mcp/store/db.py` (migration `CREATE TABLE print_spools (print_id INTEGER NOT NULL REFERENCES prints(id), filament_index INTEGER NOT NULL, spool_id INTEGER REFERENCES spools(id), grams REAL, deducted_g REAL, PRIMARY KEY (print_id, filament_index))`; methods `set_print_spools(print_id: int, rows: Sequence[PrintSpool]) -> None`, `print_spools(print_id: int) -> list[PrintSpool]`, `rebook_print_spool(print_id: int, filament_index: int, grams: float) -> None` which moves that row's deduction like `rebook_grams`), `src/bambu_mcp/store/models.py` (`PrintSpool`)
- Modify: `src/bambu_mcp/journal.py` (`_settle_job` and `_close`: for a print with `print_spools` rows, scale and deduct each row; `prints.grams` = sum, `prints.spool_id` = first filament's spool), `src/bambu_mcp/cost.py` (`full_cost` takes `spools: Sequence[tuple[Spool | None, float]] | None`; filament cost = sum of grams × each spool's price), `src/bambu_mcp/service.py` (write `print_spools` when a multi job starts), `src/bambu_mcp/mcp_server.py` (`print_history` rows gain `spools`; `update_print(print_id, grams, spool_id=None, filament_index=None)`)
- Modify: README, CHANGELOG; remove `multi_filament` from `unverified` only after the owner's test (separate one-line PR after Task 10)
- Test: `tests/test_journal.py`, `tests/test_cost.py`, `tests/test_store.py`, `tests/test_mcp_server.py`

- [ ] **Step 1: Failing tests**: finished multi print deducts 7 g from spool A and 5 g from spool B; failed at 50 % deducts half of each; cost = 7 × price A + 5 × price B per kg; `evaluate_job` variants of a multi job price filament the same per-spool way; `print_history` shows both; `update_print(filament_index=3, grams=6)` moves only that spool's deduction; a single print writes no `print_spools` rows and behaves as today.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Commit; open PR 5, checks, merge, deploy, restart.

### Task 10: Supervised first print (owner)

- [ ] **Step 1:** `prepare_print` the paw job; show the owner the confirmation and warnings; the owner presses and watches the first layers.
- [ ] **Step 2:** On success, a one-line PR removing `multi_filament` from `unverified` in the profiles, with the result appended to `docs/multicolor-golden-test.md`; on failure, report what the printer did and stop.
