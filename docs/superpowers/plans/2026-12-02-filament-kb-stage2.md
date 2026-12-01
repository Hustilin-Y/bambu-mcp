# Filament knowledge base, stage 2 (calibrations, presets, Studio import/export) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every slice of a spool linked to a catalogue line uses a generated `BMCP …` filament preset built from base preset → verified catalogue values → active calibrations (line, colour, batch, spool) for the current nozzle, K included; the proposal says where each value came from; the owner can record calibrations, import chosen Studio presets as calibrations and export generated presets to Studio.

**Architecture:** The service (workshop) owns the data and the resolution: it sends slice-agent (PC) a base preset name plus an override map per filament. slice-agent flattens the base on demand, applies the overrides, writes the `BMCP …` copy in the slice's work dir and slices with it. A shared key registry (`bambu_profiles.filament_keys`) validates override keys and ranges on both sides. Studio user presets are read and written only by slice-agent (they live on the PC).

**Tech Stack:** Python 3.12, SQLite migrations in `store/db.py`, FastMCP tools, Starlette (service and slice-agent), Bambu Studio CLI 02.08.02.61 on the PC.

**Spec:** `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` sections 3, 4 (and 5's "K before stage 3" ruling).

## Global Constraints

- No Bambu/Orca preset JSON in the repo (AGPL). Generated presets and flattened bases live only on the PC (`profiles_dir`, slice work dirs, Studio user folder).
- Calibration data only in the service DB. Migration 20, forward only, existing rows untouched. Current schema 19.
- Owner-facing Russian: no em dash (—), no semicolon (;). Code, docs, commits English.
- Every new MCP tool declares all four hints; update tool sets in `tests/test_mcp_server.py`.
- CHANGELOG entry under Unreleased. Every PR adds one.
- slice-agent stays backward compatible with the service of the previous release, and the service names an old slice-agent in the failure text («обнови slice-agent на ПК»), as multi-colour did.
- Single-filament and multi-filament jobs of unlinked spools behave exactly as today (same request, same preset).
- Baseline: `tests/test_jobs.py::test_ready_3mf_outside_root_refused` fails on Windows before this work, ignore it.

## Planner's calls (record in the spec's section 3/4 in Task 1)

1. **Colour key:** a spool gets `colour_slug` (`^[a-z0-9]+(-[a-z0-9]+)*$`, set by `update_spool`/`add_spool`). No per-line colour list is seeded (YAGNI). A colour calibration matches `line_id` + slug exactly. A spool without a slug gets no colour layer, and the resolution says so.
2. **Base preset:** the base is `<line.base_preset><suffix>` (suffix from `materials.preset_suffix`, e.g. ` @BBL P2S`). slice-agent reports which bases it can resolve (`GET /filament-bases`). If the vendor base is missing (SUNLU has no P2S variant in Studio 02.08), the base falls back to the Generic preset of the line's `tray_info_idx` family from `materials.BUILT_IN` (same `tray_type`, Silk/HF/HS tag aware: `silk` → Generic PLA Silk, `hs` + PETG → Generic PETG HF, `hs` + PLA → Generic PLA High Speed, else plain Generic). The proposal says «базовый пресет SUNLU для P2S нет, беру Generic PETG».
3. **Values layering:** base preset < verified catalogue values (`nozzle_temperature_range_low/high` from `nozzle_c`, `filament_density`) < line calibration < colour < batch < spool calibration. Unverified catalogue values never apply.
4. **Calibration scope keys:** `line` (no key), `colour` (slug), `batch` (spool.batch text, exact match), `spool` (spool id as text). One active record per (line, scope, key, printer profile, nozzle diameter, nozzle type); adding one deactivates the previous (history kept).
5. **K:** a calibration value `pressure_advance` makes the generated preset carry `enable_pressure_advance = ["1"]` and `pressure_advance = [K]`.
6. **Preset name:** `BMCP <Brand> <Line name>[ <slug>][ b:<batch>][ #<spool id>] @<printer model short> <nozzle>` e.g. `BMCP SUNLU PETG black @P2S 0.4`. Spool-scope presets include `#<id>`. The name is set in the copy (`name`, `filament_settings_id`), `inherits` stays the base.
7. **Export to Studio** writes `BMCP *.json` into `<studio_data>/user/<account>/filament/` where `<account>` is `studio_user_dir` from the slice-agent config, else the only numeric folder there (two or more → refuse with the list). The file is a Studio user preset: `inherits` = base, `from` = `User`, `name`, `filament_settings_id`, `version` copied from the base, plus the override keys only. It never writes or deletes a file not named `BMCP *`. No `.info` file (Studio creates it on first load; to verify by the owner in the check doc).
8. **Studio import scan** lists user presets (any account folder) whose `inherits` is a filament preset: name, inherits, the registry keys it sets (values as numbers), keys outside the registry by name only. Import never copies non-registry keys.

## Review Focus

1. A linked spool whose line has no calibration for the current nozzle: slice uses base + verified catalogue values, proposal says «калибровки для сопла 0.4 нет». Test in Task 6.
2. Override values outside registry ranges or unknown keys reaching slice-agent (old DB rows, hand-made requests): slice-agent refuses with 400 naming the key, never slices with them. Test in Task 4.
3. Two spools of the same line with different colour slugs in one multi-colour job: each filament gets its own preset copy with its own values. Test in Task 5.
4. Export when Studio holds a non-BMCP preset of the same name, or the account folder is ambiguous: refuse, write nothing. Test in Task 7.
5. Old slice-agent (no `/filament-bases`, rejects `filament_overrides`): slice of a linked spool fails with «обнови slice-agent на ПК», unlinked spools still slice. Test in Task 5.

---

### Task 1: Shared key registry and spec notes

**Files:**
- Create: `src/bambu_profiles/filament_keys.py`
- Modify: `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` (sections 3, 4: append "Stage 2 decisions" with the planner's calls 1-8 above, one line each)
- Test: `tests/test_filament_keys.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Key: name: str; kind: Literal["float", "int"]; low: float; high: float`
  - `KEYS: Mapping[str, Key]` with exactly: `filament_flow_ratio` float 0.7..1.3, `pressure_advance` float 0.0..0.3, `filament_max_volumetric_speed` float 1..60, `nozzle_temperature` int 150..320, `nozzle_temperature_initial_layer` int 150..320, `nozzle_temperature_range_low` int 150..320, `nozzle_temperature_range_high` int 150..320, `hot_plate_temp`, `hot_plate_temp_initial_layer`, `textured_plate_temp`, `textured_plate_temp_initial_layer`, `cool_plate_temp`, `cool_plate_temp_initial_layer`, `eng_plate_temp`, `eng_plate_temp_initial_layer` int 0..120, `filament_retraction_length` float 0..10, `filament_retraction_speed` int 1..120, `fan_min_speed` int 0..100, `fan_max_speed` int 0..100, `overhang_fan_speed` int 0..100, `filament_density` float 0.5..3.0, `slow_down_layer_time` int 0..60.
  - `class FilamentKeyError(ValueError)`.
  - `check_values(values: Mapping[str, object]) -> dict[str, float | int]` (unknown key or out of range or bool or NaN → `FilamentKeyError` naming the key; ints accept integral floats).
  - `preset_values(values: Mapping[str, float | int]) -> dict[str, list[str]]` (Studio form: one-element string lists, `"0.98"` not `"0.9800000"`; adds `enable_pressure_advance: ["1"]` when `pressure_advance` is present).
- [ ] **Step 1: Failing tests:** each key accepted at its bounds; 13 rejection cases (unknown key, below, above, bool, NaN, string, int key with 1.5); `preset_values({"filament_flow_ratio": 0.98, "pressure_advance": 0.025})` == `{"filament_flow_ratio": ["0.98"], "pressure_advance": ["0.025"], "enable_pressure_advance": ["1"]}`; `preset_values({"nozzle_temperature": 250})` == `{"nozzle_temperature": ["250"]}`.
- [ ] **Step 2:** Run `uv run pytest tests/test_filament_keys.py -v`: FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat(profiles): filament preset key registry` (include the spec edit).

### Task 2: Store: migration 20, calibrations, spool colour slug

**Files:**
- Modify: `src/bambu_mcp/store/db.py`, `src/bambu_mcp/store/models.py`
- Test: `tests/store/test_calibrations.py`

**Interfaces:**
- Consumes: nothing new.
- Produces:
  - Migration 20: `ALTER TABLE spools ADD COLUMN colour_slug TEXT`; `CREATE TABLE calibrations (id INTEGER PRIMARY KEY AUTOINCREMENT, line_id TEXT NOT NULL, scope TEXT NOT NULL CHECK (scope IN ('line','colour','batch','spool')), scope_key TEXT NOT NULL DEFAULT '', printer_profile TEXT NOT NULL, nozzle_diameter TEXT NOT NULL, nozzle_type TEXT NOT NULL DEFAULT 'standard' CHECK (nozzle_type IN ('standard','high-flow')), values_json TEXT NOT NULL, test TEXT NOT NULL, measured_on TEXT NOT NULL, notes TEXT, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL)`; index on `(line_id, active)`.
  - `Spool.colour_slug: str | None = None` (in `_SPOOL_FIELDS`, `add_spool` keyword).
  - `@dataclass(frozen=True) class Calibration: id, line_id, scope, scope_key, printer_profile, nozzle_diameter, nozzle_type, values: dict[str, float | int], test, measured_on: date, notes: str | None, active: bool, created_at: datetime`
  - `Store.add_calibration(line_id, scope, scope_key, printer_profile, nozzle_diameter, nozzle_type, values, test, measured_on, notes, now) -> Calibration`: one transaction, deactivates the active record with the same (line_id, scope, scope_key, printer_profile, nozzle_diameter, nozzle_type).
  - `Store.calibrations(line_id: str | None = None, active_only: bool = True) -> list[Calibration]` newest first.
  - `Store.set_calibration_active(id: int, active: bool) -> None` (reactivating deactivates the current active one of the same key; KeyError for unknown id).
- [ ] **Step 1: Failing tests:** v19 DB migrates, spools keep data; add twice same key → first inactive, second active, `calibrations(active_only=False)` has both; different nozzle_diameter coexist; reactivate old → new one inactive; scope CHECK rejects 'foo'.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** `uv run pytest tests/store -q` PASS, full suite once.
- [ ] **Step 5:** Commit `feat(store): calibrations and spool colour slug (v20)`.

### Task 3: Resolver

**Files:**
- Create: `src/bambu_mcp/filament_resolve.py`
- Test: `tests/test_filament_resolve.py`

**Interfaces:**
- Consumes: `Catalogue`, `Line` (stage 1), `Store.calibrations`, `Spool`, `materials.BUILT_IN`, `materials.preset_suffix`, `bambu_profiles.filament_keys.check_values`.
- Produces:
  - `@dataclass(frozen=True) class Value: value: float | int; layer: str` (`catalogue` | `line` | `colour` | `batch` | `spool`) and `source: str` (e.g. "калибровка 2026-12-03, flow-тест").
  - `@dataclass(frozen=True) class Resolution: preset_name: str; base: str; base_fallback: str | None; values: dict[str, Value]; notes_ru: tuple[str, ...]`; `overrides() -> dict[str, float | int]`.
  - `resolve(spool: Spool, catalogue: Catalogue, calibrations: Sequence[Calibration], profile: PrinterProfile, nozzle: str, available_bases: frozenset[str] | None) -> Resolution | None` (None for a spool without `line_id` or a line missing from the catalogue). `available_bases=None` means unknown (old agent): the vendor base is used as is.
  - `fallback_base(line: Line, suffix: str) -> str` per planner's call 2.
  - Name per planner's call 6; `notes_ru` cover: no calibration for this nozzle, no colour slug while colour calibrations exist for the line, base fallback.
- [ ] **Step 1: Failing tests:** layering order (spool beats batch beats colour beats line beats verified catalogue); unverified catalogue values ignored; nozzle 0.6 ignores 0.4 records; inactive ignored; SUNLU PETG with `available_bases={"Generic PETG @BBL P2S"}` → base Generic PETG, note «базового пресета SUNLU для P2S нет, беру Generic PETG»; silk line → Generic PLA Silk; ELEGOO RAPID PETG (base Generic PETG HF) kept when available; name examples from call 6; values that fail `check_values` (an old row) → raise ValueError naming the calibration id; notes have no em dash/semicolon.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: filament preset resolution from catalogue and calibrations`.

### Task 4: slice-agent: bases on demand, overrides, `/filament-bases`

**Files:**
- Modify: `src/slice_agent/profiles.py` (`flatten_filament(cfg, name) -> Path` cached in `profiles_dir`, reusing `_resolve`/`_finish`), `src/slice_agent/runner.py` (`write_filament_copies`), `src/slice_agent/app.py` (request fields, `GET /filament-bases`)
- Test: `tests/slice_agent/test_overrides.py`, extend `tests/slice_agent/test_app*.py` per existing layout

**Interfaces:**
- Consumes: `filament_keys.check_values`, `preset_values`.
- Produces:
  - Request (backward compatible): optional `filament_overrides`: for single-filament a dict, for multi a list aligned with `filaments` (null entries allowed); optional `filament_names` likewise (the `BMCP …` names). Base names in `filament`/`filaments` may now be any resolvable filament preset whose name ends with the printer suffix, not only `cfg.filaments`.
  - `GET /filament-bases` (same auth as other routes) → `{"bases": [sorted names ending with the profile suffix that resolve]}`.
  - `write_filament_copies(cfg, bases, overrides, names, colors, out_dir) -> list[Path]`: one copy per filament: flattened base + `preset_values(check_values(o))` + `name`/`filament_settings_id` = given name (+ `filament_colour` when colours given, as `write_multi_profiles` does). Single-filament jobs with overrides use the same function with one entry.
  - Invalid override → 400 `{"error": "bad filament override: <key>…"}` before any slicing.
- [ ] **Step 1: Failing tests:** flatten on demand writes `filament-<slug>.json` once and reuses it; unknown base → 400 naming it; override copy has the values in Studio form and the BMCP name, base `inherits` kept; multi list with a null entry leaves that filament as the plain flattened base; bad key / out-of-range → 400 and no Studio call (assert the runner fake was not invoked); request without the new fields builds today's exact argv (compare to a recorded argv in the existing tests); `/filament-bases` lists only suffix-matching names from a fake preset index.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** `uv run pytest tests/slice_agent -q` PASS.
- [ ] **Step 5:** Commit `feat(slice-agent): filament bases on demand and per-filament overrides`.

### Task 5: Service: slicing with resolutions

**Files:**
- Modify: `src/bambu_mcp/slicer.py` (`SliceRequest.filament_overrides`, `filament_names`; `bases()` client call cached per agent start, None on 404), `src/bambu_mcp/service.py` (`SlicePlan` gains `resolutions: tuple[Resolution | None, ...]`; single and `_multi_plan` fill them; the request sends base names and overrides for linked spools, today's preset for unlinked ones)
- Test: `tests/test_slicer.py`, `tests/test_service.py` (or the module holding plan tests)

**Interfaces:**
- Consumes: `resolve`, `Resolution.overrides()`, `Store.calibrations`, `catalogue_for`.
- Produces: `SlicePlan.resolutions`; request JSON fields per Task 4; failure text «обнови slice-agent на ПК: он не знает пресеты из базы» when the agent returns 400 for the new fields or `/filament-bases` is 404 and a linked spool needs a fallback.
- [ ] **Step 1: Failing tests:** linked single spool → request has base, overrides, BMCP name; unlinked spool → request identical to today (snapshot); multi-colour with two linked spools of different slugs → two different override entries; linked spool with SUNLU base not in bases → Generic base sent; old agent (404 on bases, 400 on overrides) → linked spool fails with the Russian text, unlinked job slices.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** full suite PASS.
- [ ] **Step 5:** Commit `feat: slice linked spools with generated presets`.

### Task 6: Proposal and job texts

**Files:**
- Modify: `src/bambu_mcp/proposal.py` (and `messages.py` if texts live there)
- Test: `tests/test_proposal.py`

**Interfaces:**
- Consumes: `SlicePlan.resolutions`.
- Produces: per filament one compact Russian line, e.g. «Пресет BMCP SUNLU PETG @P2S 0.4: поток 0.98 и K 0.025 из калибровки 03.12, температуры из Generic PETG» plus `notes_ru`. Unlinked spool: «ручной пресет Generic PETG @BBL P2S, без калибровки из базы».
- [ ] **Step 1: Failing tests:** linked with calibration, linked without calibration («калибровки для сопла 0.4 нет»), unlinked, fallback base; texts have no em dash/semicolon; single-colour unlinked proposal text otherwise unchanged (snapshot).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat(proposal): say where filament settings come from`.

### Task 7: slice-agent: Studio user presets scan and export

**Files:**
- Create: `src/slice_agent/studio_presets.py`
- Modify: `src/slice_agent/app.py` (`GET /studio-presets`, `POST /studio-presets/export`), `src/slice_agent/config.py` (`studio_user_dir: str | None`)
- Test: `tests/slice_agent/test_studio_presets.py`

**Interfaces:**
- Produces:
  - `scan(cfg) -> list[dict]`: `{name, inherits, account, values: {registry key: number}, other_keys: [names]}` for every `user/*/filament/*.json` with a string `inherits`; list values unwrapped (`["0.98","nil","nil"]` → 0.98, `nil` ignored), unparsable registry values go to `other_keys`.
  - `export(cfg, name, base, values) -> Path`: planner's call 7. Refuse (ValueError → 409) when name does not start with `BMCP `, the target exists and is not `BMCP *`, account folder ambiguous or missing, base not resolvable. Overwrite an existing `BMCP *` file of the same name.
- [ ] **Step 1: Failing tests** with a fake `studio_data` tree: scan unwraps values and splits keys; two accounts listed with account names; export writes only registry keys + identity keys, `from` = `User`, `inherits` = base; refusals (non-BMCP name, ambiguous account, existing non-BMCP target) write nothing; overwrite of own BMCP file works.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat(slice-agent): scan and export Studio user presets`.

### Task 8: MCP tools

**Files:**
- Modify: `src/bambu_mcp/mcp_server.py`, `src/bambu_mcp/slicer.py` (client calls for scan/export), `tests/test_mcp_server.py`

**Interfaces:**
- Produces tools:
  - `calibration_add(line_id, nozzle_diameter, values: dict, test: str, scope="line", scope_key=None, nozzle_type="standard", measured_on=None (today), notes=None)` [WRITE]: validates line, scope/key (colour → slug regex, spool → existing spool of that line), values via `check_values`.
  - `calibrations(line_id=None, include_inactive=False)` [READ].
  - `calibration_set_active(calibration_id, active)` [WRITE_IDEMPOTENT].
  - `calibration_resolve(spool_id=None, line_id=None, colour_slug=None, batch=None, nozzle_diameter=None)` [READ]: the Resolution as JSON (each value with layer and source, notes); nozzle defaults to the printer's current nozzle.
  - `studio_presets_scan()` [READ, open_world false]: from slice-agent.
  - `studio_preset_import(name, line_id, nozzle_diameter, scope="line", scope_key=None)` [WRITE]: picks the scanned preset by exact name, stores its registry values as a calibration with `test="imported from Studio: <name>"`; refuses when it has no registry values.
  - `export_presets(spool_id=None, line_id=None)` [WRITE_IDEMPOTENT]: resolves and exports via slice-agent; returns written names.
  - `add_spool`/`update_spool` take `colour_slug` (regex-checked).
- [ ] **Step 1: Failing tests:** hints and tool sets; calibration_add supersedes; bad key/range → ToolError naming key; spool scope with a spool of another line → ToolError; resolve output layers; import with a fake agent (scan returns `Elegoo PLA Black P2S` with flow 1.0189, max vol 16.25) → calibration values match; export calls the agent with the BMCP name and overrides.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** full suite PASS. **Step 5:** Commit `feat(mcp): calibration, import and export tools`.

### Task 9: Docs, rules, changelog, PC update steps

**Files:**
- Modify: `CHANGELOG.md`, `multiclaude/addon/rules.md` (when the owner reports a test result → `calibration_add` with the right scope; «перенеси пресет X из Studio» → `studio_presets_scan` then `studio_preset_import` after confirming line, scope, nozzle; export only on request), `deploy/README.md` or slice-agent README (PC update: git pull in the editable checkout, kill the python on :11436 then `schtasks /run`, as the memory gotcha says; check `GET /filament-bases` answers 200)
- Create: `docs/filament-kb-stage2-check.md` (Russian, owner steps: update slice-agent on the PC, import `Elegoo PLA Black P2S` into elegoo-pla colour black, set colour slugs, see the proposal line, slice once, export and open in Studio to confirm it loads, add a flow calibration from a Studio flow test)
- [ ] **Step 1:** Write. **Step 2:** `uv run pytest -q`, `node --test tests/tab/` PASS. **Step 3:** Commit `docs: filament KB stage 2 changelog, rules, PC steps, acceptance`.
