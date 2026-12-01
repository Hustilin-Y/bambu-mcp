# Filament knowledge base, stage 1 (catalogue, tare, weighing, drift) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A catalogue of SUNLU and ELEGOO product lines ships with the service; spools link to a line and carry a tare; the owner weighs a spool (MCP or the Склад tab) and gets the remaining grams plus a drift warning against the booked remaining.

**Architecture:** Catalogue = TOML files packaged in `bambu_mcp.catalogue` (public layer) merged with a local layer in SQLite (owner-created lines and owner-measured tare defaults). Spools gain line/tare/purchase columns; weighings are a table. `weighing.py` holds the pure math, MCP and the tab call it.

**Tech Stack:** Python 3.12, stdlib `tomllib`, SQLite migrations in `store/db.py`, FastMCP tools in `mcp_server.py`, Starlette routes in `app_spools.py`, vanilla JS in `multiclaude/addon/relay-public/spools.js` with `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` (sections 1, 2; stage 1 only).

## Global Constraints

- Catalogue format: TOML, not YAML (planner's call: stdlib `tomllib`, no new dependency, same as `bambu_profiles`). Record this in the spec's section 1 in Task 1.
- The service never writes the catalogue files. Owner data (local lines, measured tare, weighings, prices) only in SQLite.
- No Bambu Studio / Orca preset JSON in the repo (AGPL). Catalogue values are facts with `sources` URLs.
- `tests/test_no_owner_values.py` must stay green: no owner IPs, user names, paths in tracked files.
- Baseline: `tests/test_jobs.py::test_ready_3mf_outside_root_refused` fails on Windows before this work (OSError), ignore it.
- DB: forward-only migration 19 in `_MIGRATIONS`, `_SCHEMA_VERSION = 19`, existing rows untouched (new columns nullable or with defaults).
- Every new MCP tool declares all four hints; update `TOOL_NAMES` / `WRITE_TOOLS` / `IDEMPOTENT_WRITES` in `tests/test_mcp_server.py`.
- Owner-facing text Russian, code/docs/commits English. No em dash or semicolon in Russian UI text the owner reads.
- CHANGELOG.md entry under Unreleased in the same PR.
- Commit only when the owner says so in the session running the plan (repo owner's rule); commit steps below mean "stage and commit once approved".

## Review Focus

1. Gross weight below the tare (wrong spool weighed, tare wrong): refuse with a clear Russian/English reason, store nothing. Test in Task 5.
2. Weighing a legacy spool with no tare (no `line_id`, no measured tare): refuse and say how to fix (`set_spool_tare` or link a line), never assume 0. Test in Task 5.
3. A broken catalogue file (bad TOML, duplicate id, unknown material, tare out of range): service start fails naming file and line id, never a half-loaded catalogue. Test in Task 1.
4. Local line with a repo id overrides only the fields it sets; a local spool-kind tare replaces that kind's tare only. Test in Task 3.
5. Brand case and spelling: existing spools say "Elegoo"/"SUNLU"; `catalogue_lines(brand=...)` matches case-insensitively. Test in Task 6.

---

### Task 1: Catalogue model and loader

**Files:**
- Create: `src/bambu_mcp/catalogue/__init__.py`
- Create: `src/bambu_mcp/catalogue/data/` (empty dir with `.gitkeep` for now; files come in Task 2)
- Modify: `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` (section 1: "YAML" → "TOML (planner's call: stdlib tomllib)")
- Test: `tests/test_catalogue.py`

**Interfaces:**
- Produces:
  - `SPOOL_KINDS = ("plastic", "cardboard", "refill")`
  - `@dataclass(frozen=True) class SpoolKind: kind: str; net_g: float; tare_g: float; tare_source: str`
  - `@dataclass(frozen=True) class Line: id: str; brand: str; name: str; material: str; tags: tuple[str, ...]; diameter_mm: float; density: float | None; nozzle_c: tuple[int, int] | None; bed_c: tuple[int, int] | None; base_preset: str | None; tray_info_idx: str | None; dry_c: int | None; dry_h: float | None; hygroscopic: str | None; notes: tuple[str, ...]; sources: tuple[str, ...]; spools: tuple[SpoolKind, ...]; verified: bool; researched: bool; local: bool = False`
    - `Line.spool(kind: str) -> SpoolKind | None`
  - `class CatalogueError(ValueError)`
  - `parse_lines(text: str, origin: str) -> list[Line]` (one TOML document, `[[line]]` tables with nested `[[line.spool]]`)
  - `@dataclass(frozen=True) class Catalogue: lines: dict[str, Line]` with `get(id) -> Line` (KeyError), `find(brand: str | None = None, material: str | None = None, text: str | None = None) -> list[Line]` (case-insensitive brand/material, `text` substring of `name` or tags)
  - `load_builtin() -> Catalogue` (all `data/*.toml` via `importlib.resources`)

- [ ] **Step 1: Write failing tests** in `tests/test_catalogue.py`:
  - `test_parse_minimal_line`: a TOML string with one `[[line]]` (`id="sunlu-petg"`, brand, name, `material="PETG"`, one `[[line.spool]]` kind plastic net 1000 tare 189 source "spoolmandb") parses; `line.spool("plastic").tare_g == 189`, `line.spool("cardboard") is None`, `verified is False`, `researched is False`, `diameter_mm == 1.75` (default).
  - `test_rejects_bad_lines` parametrized: duplicate id in one doc, material not in `bambu_mcp.printer.link.TRAY_TYPES`, unknown spool kind, `tare_g` outside 0..600, `net_g` outside 1..10000, id not matching `^[a-z0-9]+(-[a-z0-9]+)*$`, `nozzle_c` low > high, unknown key (typo guard) → `CatalogueError` whose message contains the origin and the line id (or index when id missing).
  - `test_duplicate_id_across_files_fails`: two docs merged by a helper `merge(*lists) -> Catalogue` → `CatalogueError`.
  - `test_find_is_case_insensitive`: brand "Elegoo" finds "ELEGOO" lines, material "petg" finds PETG.
  - `test_builtin_loads`: `load_builtin()` returns a `Catalogue` (may be empty until Task 2).
- [ ] **Step 2:** Run `uv run pytest tests/test_catalogue.py -v`, expect import failure.
- [ ] **Step 3:** Implement in `src/bambu_mcp/catalogue/__init__.py`. Allowed top-level keys per line exactly the `Line` fields minus `local` (with `spool` as the nested list); `hygroscopic` one of `low|medium|high` or absent. Ensure hatch includes the TOML files (they are inside the `src/bambu_mcp` package, so the existing `packages` setting covers them; verify with `uv build` + listing the wheel in Step 4).
- [ ] **Step 4:** Run the tests: PASS. Run `uv build --wheel` and `python -c "import zipfile,glob;print([n for n in zipfile.ZipFile(glob.glob('dist/*.whl')[-1]).namelist() if 'catalogue' in n])"`: shows `bambu_mcp/catalogue/data/.gitkeep`.
- [ ] **Step 5:** Commit `feat(catalogue): line model and TOML loader`.

### Task 2: SpoolmanDB import and the catalogue data

**Files:**
- Create: `scripts/import_spoolmandb.py` (dev tool, not packaged)
- Create: `src/bambu_mcp/catalogue/data/sunlu.toml`, `src/bambu_mcp/catalogue/data/elegoo.toml`
- Create: `src/bambu_mcp/catalogue/data/SOURCES.md` (SpoolmanDB MIT notice + commit hash imported)
- Test: `tests/test_catalogue_data.py`, `tests/test_import_spoolmandb.py`

**Interfaces:**
- Consumes: `parse_lines`, `load_builtin` (Task 1).
- Produces: `convert(spoolman: dict, brand: str) -> str` (TOML text) in the script; data files every later task reads.

- [ ] **Step 1: Failing tests.**
  - `tests/test_import_spoolmandb.py::test_convert_maps_fields`: fixture `tests/fixtures/spoolmandb_sample.json` (hand-made, 2 filaments: `"{color_name} PETG"` material PETG density 1.27 extruder_temp 255 bed_temp 70 weights `[{"weight":1000,"spool_weight":189,"spool_type":"plastic"}]`, and `"Silk {color_name} PLA+"`) → output parses with `parse_lines`; ids `sunlu-petg`, `sunlu-silk-pla-plus`; name strips `{color_name}`; `nozzle_c == (255, 255)` from a single temp; `tare_source == "spoolmandb"`; `verified is False`, `researched is False`; `sources` contains the SpoolmanDB file URL. Materials outside `TRAY_TYPES` (e.g. `PEEK`, `PP`, `PC+ABS`) are kept as a TOML comment block listing them, not as lines.
  - `tests/test_catalogue_data.py::test_builtin_has_both_brands`: `len(find(brand="SUNLU")) >= 30`, `len(find(brand="ELEGOO")) >= 9`.
  - `tests/test_catalogue_data.py::test_researched_lines` parametrized over the researched ids list (below): `researched is True`, `len(sources) >= 1`, every spool kind's `tare_source != "spoolmandb"`, `dry_c` and `dry_h` set, `base_preset` set, `tray_info_idx` set, `notes` non-empty.
- [ ] **Step 2:** Run both test files, expect FAIL.
- [ ] **Step 3:** Implement `scripts/import_spoolmandb.py --brand sunlu|elegoo --ref <commit> > file.toml` (downloads `https://raw.githubusercontent.com/Donkie/SpoolmanDB/<ref>/filaments/<brand>.json`; `convert` is pure and unit-tested). Run it for both brands, pin the commit in `SOURCES.md`.
- [ ] **Step 4: Research the researched set** and edit the TOML by hand. Researched ids (owner's answer: what the owner uses or will soon): SUNLU `petg`, `pla`, `pla-plus`, `pla-plus-2-0`, `silk-pla-plus`, `matte-pla`, `high-speed-pla`, `petg-2-0`, `high-speed-matte-petg`; ELEGOO `pla`, `pla-plus`, `silk-pla`, `matte-pla`, `rapid-pla-plus`, `pro-petg`, `rapid-petg`. Ids are whatever Step 3 produced for these lines; adjust the list in the test to match. For each: maker product page (temps, density, drying), empty-spool weight per spool kind from maker pages and community weighings (cite each URL; mark `tare_source = "maker"` or `"community"`), drying temp/hours, AMS notes (cardboard spool dust, Silk brittleness, spool width/AMS fit), `base_preset` (Studio vendor preset name if Studio ships one, e.g. `SUNLU PETG`, else `Generic <type>` variant), `tray_info_idx` (read from the installed Studio preset's `filament_id`: facts only, no JSON copied). Set `researched = true`, leave `verified = false`.
- [ ] **Step 5:** Run `uv run pytest tests/test_catalogue_data.py tests/test_import_spoolmandb.py tests/test_no_owner_values.py -v`: PASS.
- [ ] **Step 6:** Commit `feat(catalogue): SUNLU and ELEGOO lines from SpoolmanDB plus researched core lines`.

### Task 3: Store: migration 19, spool line/tare fields, local layer, weighings

**Files:**
- Modify: `src/bambu_mcp/store/db.py` (`_MIGRATIONS[19]`, `_SCHEMA_VERSION`, `_SPOOL_FIELDS`, `_spool`, `add_spool`, new methods)
- Modify: `src/bambu_mcp/store/models.py` (`Spool` new fields, `Weighing`)
- Create: `src/bambu_mcp/catalogue/local.py`
- Test: `tests/store/test_weighings.py`, `tests/test_catalogue_local.py`

**Interfaces:**
- Consumes: `Line`, `SpoolKind`, `Catalogue`, `parse_lines` (Task 1).
- Produces:
  - Migration 19: `spools` + `line_id TEXT`, `spool_kind TEXT`, `tare_g REAL`, `tare_source TEXT`, `batch TEXT`, `seller TEXT`, `bought_on TEXT`; tables `weighings (id INTEGER PK, spool_id INTEGER NOT NULL REFERENCES spools(id), at TEXT NOT NULL, gross_g REAL NOT NULL, tare_g REAL NOT NULL, remaining_g REAL NOT NULL, book_g REAL NOT NULL, drift_g REAL NOT NULL)` and `catalogue_local (line_id TEXT PRIMARY KEY, data_json TEXT NOT NULL, updated_at TEXT NOT NULL)`.
  - `Spool` gains `line_id: str | None = None`, `spool_kind: str | None = None`, `tare_g: float | None = None`, `tare_source: str | None = None`, `batch: str | None = None`, `seller: str | None = None`, `bought_on: str | None = None`; these join `_SPOOL_FIELDS`.
  - `@dataclass(frozen=True) class Weighing: id: int; spool_id: int; at: datetime; gross_g: float; tare_g: float; remaining_g: float; book_g: float; drift_g: float`
  - `Store.add_weighing(spool_id: int, at: datetime, gross_g: float, tare_g: float, remaining_g: float, book_g: float) -> Weighing` (one transaction: insert row with `drift_g = remaining_g - book_g`, set spool `remaining_g`)
  - `Store.weighings(spool_id: int, limit: int = 20) -> list[Weighing]` newest first
  - `Store.local_lines() -> dict[str, dict]`, `Store.put_local_line(line_id: str, data: dict) -> None`
  - `catalogue/local.py`: `merged(builtin: Catalogue, local: dict[str, dict]) -> Catalogue`: a local entry whose id is in builtin overrides only the keys it has; its `spool` list replaces kinds by `kind` one by one; a new id must be a complete line; result lines from local data have `local=True`. Invalid local data raises `CatalogueError`.
  - `catalogue_for(store: Store) -> Catalogue` = `merged(load_builtin(), store.local_lines())`.
- [ ] **Step 1: Failing tests.**
  - `test_migration_19_keeps_spools`: a v18 DB with one spool migrates; spool keeps fields, new ones `None`.
  - `test_add_weighing_sets_remaining_and_drift`: spool net 1000 remaining 640; `add_weighing(..., gross_g=830, tare_g=189, remaining_g=641, book_g=640)` → `drift_g == 1`, spool remaining 641, `weighings(id)[0].gross_g == 830`.
  - `test_update_spool_accepts_line_fields`.
  - `test_local_overrides_one_field` (builtin `sunlu-petg` tare plastic 189, local `{"spool":[{"kind":"plastic","net_g":1000,"tare_g":176,"tare_source":"measured"}]}` → plastic tare 176, name and nozzle unchanged, `local` True).
  - `test_local_new_line_must_be_complete` → `CatalogueError` for `{"brand":"555"}` only.
- [ ] **Step 2:** Run, expect FAIL.
- [ ] **Step 3:** Implement. `at` stored as ISO UTC string like other timestamps in `db.py`.
- [ ] **Step 4:** Run `uv run pytest tests/store tests/test_catalogue_local.py -v` and the full suite `uv run pytest -q`: PASS.
- [ ] **Step 5:** Commit `feat(store): spool line and tare, weighings, local catalogue layer (v19)`.

### Task 4: Spool creation from a line

**Files:**
- Modify: `src/bambu_mcp/store/db.py` (`add_spool` keyword-only `line_id`, `spool_kind`, `tare_g`, `tare_source`, `batch`, `seller`, `bought_on`)
- Create: `src/bambu_mcp/spool_lines.py`
- Test: `tests/test_spool_lines.py`

**Interfaces:**
- Consumes: `catalogue_for`, `Line.spool`, `Store.add_spool`.
- Produces:
  - `spool_defaults(line: Line, kind: str | None) -> dict` → `brand`, `material`, `net_g`, `tare_g`, `tare_source="catalogue"` (or the local layer's source), `spool_kind`; when `kind` is None and the line has exactly one kind, that kind; several kinds and None → `ValueError("line X sells several spool kinds: plastic, cardboard; name one")`.
  - `effective_tare(spool: Spool, catalogue: Catalogue) -> tuple[float, str] | None`: spool's own `tare_g` first, else the line's kind tare, else None.
- [ ] **Step 1: Failing tests:** defaults from a single-kind line, refusal with several kinds and no kind, explicit kind not sold → `ValueError` naming the kinds sold, `effective_tare` order (own measured beats catalogue), legacy spool → None.
- [ ] **Step 2:** Run, FAIL. **Step 3:** Implement. **Step 4:** Run, PASS.
- [ ] **Step 5:** Commit `feat(spools): defaults and tare from catalogue lines`.

### Task 5: Weighing and drift

**Files:**
- Create: `src/bambu_mcp/weighing.py`
- Modify: `src/bambu_mcp/config.py` (`drift_warn_g: float = 15.0`, `drift_warn_pct: float = 5.0`, read from TOML like `plate_cool_c`)
- Test: `tests/test_weighing.py`

**Interfaces:**
- Consumes: `effective_tare` (Task 4), `Store.add_weighing` (Task 3), `Settings`.
- Produces:
  - `class WeighRefused(Exception)` with `code` (`no_tare`, `below_tare`, `inactive`, `range`) and English `reason`; `RU` dict for the tab.
  - `@dataclass(frozen=True) class WeighResult: weighing: Weighing; tare_source: str; warn: bool; note_ru: str`
  - `weigh(store: Store, catalogue: Catalogue, settings: Settings, spool_id: int, gross_g: float, now: datetime) -> WeighResult`
  - Drift rule (planner's call, spec says "15 g or 5 %"): `book_g` = spool `remaining_g` before the weighing (it already is the previous anchor minus every booked print); `warn = abs(drift_g) > max(drift_warn_g, drift_warn_pct / 100 * book_g)`.
- [ ] **Step 1: Failing tests:**
  - `test_weigh_sets_remaining`: tare 189, gross 829 → remaining 640.
  - `test_below_tare_refused_and_stores_nothing`: gross 150 with tare 189 → `WeighRefused(code="below_tare")`, no weighing row, remaining unchanged. Gross equal to tare → remaining 0, allowed.
  - `test_no_tare_refused`: legacy spool → `code="no_tare"`, reason mentions `set_spool_tare` and `line_id`.
  - `test_gross_range`: gross ≤ 0 or > 12000 → `code="range"`.
  - `test_inactive_refused`.
  - `test_drift_threshold` parametrized: book 100, measured 110 → no warn (10 ≤ 15); book 100, measured 80 → warn; book 800, measured 770 → no warn (30 ≤ 40); book 800, measured 755 → warn.
  - `test_note_ru`: warn note in Russian names the gap in grams and the likely causes («поток или плотность в пресете, неучтённая печать, неверная тара»), and says «тара из каталога, взвесь пустую катушку» when `tare_source` is `catalogue`; no em dash, no semicolon in the text.
- [ ] **Step 2:** Run, FAIL. **Step 3:** Implement. **Step 4:** Run, PASS.
- [ ] **Step 5:** Commit `feat(weighing): remaining from gross weight, drift warning`.

### Task 6: MCP tools

**Files:**
- Modify: `src/bambu_mcp/mcp_server.py`
- Modify: `tests/test_mcp_server.py` (`TOOL_NAMES`, `WRITE_TOOLS`, `IDEMPOTENT_WRITES`, new tests)

**Interfaces:**
- Consumes: Tasks 1-5.
- Produces tools (hints in brackets: read-only / write / idempotent):
  - `catalogue_lines(brand: str | None = None, material: str | None = None, text: str | None = None) -> {"lines": [summary]}` [READ]; summary = id, brand, name, material, tags, verified, researched, local, spool kinds with tare.
  - `catalogue_line(line_id: str) -> full line dict` [READ]
  - `add_catalogue_line(line_id: str, data: dict) -> full line` [WRITE_IDEMPOTENT]: stores into the local layer after validating via `merged`; overrides of a repo line allowed.
  - `add_spool` gains optional `line_id`, `spool_kind`, `batch`, `seller`, `bought_on`; with `line_id`, `brand`/`material`/`net_g` may be omitted and come from `spool_defaults` (make them optional; without `line_id` they stay required, error text says so).
  - `update_spool` gains the same optional fields plus `line_id`.
  - `weigh_spool(spool_id: int, gross_g: float) -> {"spool": ..., "weighing": ..., "warn": bool, "note": str}` [WRITE, not idempotent: each call adds a row].
  - `set_spool_tare(spool_id: int, empty_g: float, update_line_default: bool = False) -> spool` [WRITE_IDEMPOTENT]: sets `tare_g`, `tare_source="measured"`; with `update_line_default`, writes the spool's kind tare into the local layer for its line (refuse when the spool has no line or kind).
  - `spool_weighings(spool_id: int, limit: int = 20)` [READ].
  - `spools` output gains the new spool fields.
- [ ] **Step 1: Failing tests:** tool names/hints updated; `catalogue_lines(brand="elegoo")` non-empty and all ELEGOO; `add_spool(line_id="sunlu-petg", spool_kind="plastic", color_name=..., color_hex=..., price_uah=700)` fills brand/material/net/tare; `weigh_spool` happy path and `below_tare` as `ToolError`; `set_spool_tare(..., update_line_default=True)` then `catalogue_line` shows tare source `measured` and `local` True; `add_catalogue_line` with bad material → `ToolError`.
- [ ] **Step 2:** Run, FAIL. **Step 3:** Implement. **Step 4:** `uv run pytest -q`: PASS.
- [ ] **Step 5:** Commit `feat(mcp): catalogue, weighing and tare tools`.

### Task 7: Склад tab: weigh a spool

**Files:**
- Modify: `src/bambu_mcp/app_spools.py` (route `POST /v1/spools/{spool_id:int}/weigh`, `spool_entry` adds `line_id`, `tare_g`, `tare_source`)
- Modify: `multiclaude/addon/relay-public/spools.js` (spool card: field «Вес с катушкой, г» and button «Взвесить», result line)
- Test: `tests/test_app_spools.py`, `tests/tab/spools.test.mjs`

**Interfaces:**
- Consumes: `weigh`, `WeighRefused`, `RU` (Task 5).
- Produces: `POST /v1/spools/{id}/weigh` body `{"gross_g": number}` → 200 `{"spool": entry, "warn": bool, "note": str}`; refusals 409 `{"error": RU[code]}`; bad body 400.
  - JS: `weighView(spool, result) -> {line: string, warn: boolean}` exported for tests.
- [ ] **Step 1: Failing tests:** Python route happy path, below-tare 409 Russian text, non-number 400; JS `weighView` shows «Осталось 640 г» and the warn note; a spool without tare shows the field disabled with «Нет тары: укажи линейку или взвесь пустую катушку».
- [ ] **Step 2:** Run `uv run pytest tests/test_app_spools.py -v` and `node --test tests/tab/`: FAIL. **Step 3:** Implement within the existing card style. **Step 4:** Both PASS.
- [ ] **Step 5:** Commit `feat(tab): weigh a spool from the Склад card`.

### Task 8: Docs, changelog, deploy notes

**Files:**
- Modify: `CHANGELOG.md` (Unreleased: Added catalogue, weighing, tare tools, tab field; note migration 19 and that `relay deploy` is needed for the tab)
- Modify: `multiclaude/addon/rules.md` (when the owner says «взвесил катушку N: X» → `weigh_spool`; a new spool from a catalogue line → `add_spool(line_id=...)`, ask the spool kind when the line sells several)
- Create: `docs/filament-kb-stage1-check.md` (owner's acceptance steps: weigh an empty SUNLU spool and set tare with line default, add a spool from a line, weigh a used spool, see the drift line, the tab field on the phone)

- [ ] **Step 1:** Write the three files. **Step 2:** `uv run pytest -q` and `node --test tests/tab/`: PASS. **Step 3:** Commit `docs: filament KB stage 1 changelog, rules, acceptance check`.
