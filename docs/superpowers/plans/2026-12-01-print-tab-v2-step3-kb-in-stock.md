# Print tab v2, step 3: filament knowledge base in «Склад» — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the Mini App the owner links a spool to its catalogue line and edits its KB fields, sees
how it will print and where each value comes from, sees badges on slots and stock rows, and reads
the line summary and the spool's weighings.

**Architecture:** bambu-service gets read routes for one spool's card and for catalogue lines, KB
fields (with `clear`) on the spool edit route through a function shared with the MCP `update_spool`,
and `badges` in the list and the slot snapshot. The router's `view` whitelist already names these
routes (step 2). The Preact «Склад» card gains four blocks; legacy «Принтер» slots show badges.

**Tech Stack:** Python (Starlette routes, store), Preact, `node --test`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`, Goals KB items 1-4, Design 3
and 4. Needs step 2 merged. Filament KB spec sections 1-4 and 6 for the data meaning.

## Global Constraints

- Owner-facing text Russian, no em dash, no semicolon.
- Opening a card never wakes the PC: `resolve` gets `service.known_bases()` (cached, may be None).
- Not overridden keys show "базовый пресет <base name>" without a number. Unverified catalogue
  values appear only in the line summary, marked "справка, не применяется".
- Keys shown in «Печатать будет так», in order: `filament_flow_ratio` «поток», `pressure_advance` «K»,
  `nozzle_temperature` «сопло», `hot_plate_temp` / the default plate's key «стол»,
  `filament_retraction_length` «ретракт», `filament_max_volumetric_speed` «макс. расход».
- Edit fields and their checks are exactly those of MCP `update_spool` (one shared function).
  `clear` accepts `line_id`, `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g`.
- Badges: `low` (remaining under the spool's threshold, else the service default `low_stock_g`),
  `dry_due` (the same rule as the daily drying reminder, but for any active spool, not only loaded),
  `no_calibration` (linked, `resolve` has no value from a calibration layer for the current nozzle),
  `no_line` (unlinked). Labels «мало», «пора сушить», «нет калибровки», «без линейки».
- `GET /v1/catalogue/lines` stays under 32 KB for the current catalogue (compact fields only).

## Review Focus

1. A spool linked to a line that was later removed from the catalogue (local line deleted): the
   card shows «линейка <id> не найдена», `print_as` says so, no 500.
2. `clear: ["line_id"]` on a spool with a colour calibration: the card falls back to the hand-set
   preset line, and the colour slug stays (it is the spool's, not the line's).
3. Changing `spool_kind` on a spool with a measured tare: the measured tare stays (as MCP does).
4. `bought_on` "2026-13-01" or a future date: refused with the Russian reason, nothing saved.
5. A spool with no weighings: the block says «ещё не взвешивали», not an empty table.

---

### Task 3.1: shared spool edit with `clear`

**Files:**
- Create: `src/bambu_mcp/spool_edit.py`
- Modify: `src/bambu_mcp/mcp_server.py` (`update_spool` uses it, gains `clear: list[str] | None = None`)
- Modify: `src/bambu_mcp/app_spools.py` (`_fields` takes the KB fields and `clear` through it)
- Modify: `src/bambu_mcp/store/db.py` (`update_spool` accepts None for the cleared columns; `low_stock_g` None = service default)
- Test: `tests/test_spool_edit.py`, `tests/test_mcp_server.py`, `tests/test_app_spools.py`

**Interfaces:**
- Produces: `spool_edit.check_kb_fields(raw: Mapping[str, object], store: Store, catalogue: Catalogue,
  current: Spool) -> dict[str, object]` (raises `ValueError` with a Russian reason) and
  `CLEARABLE = ("line_id", "spool_kind", "batch", "colour_slug", "seller", "bought_on", "low_stock_g")`.
- The MCP tool keeps its English ToolError texts by wrapping the same checks.

- [ ] **Step 1: Failing tests**: every rule the MCP tool has today (unknown line, kind not sold by the
  line, slug regex, ISO date, low_stock_g range) through the shared function; `clear` of each field;
  Review Focus 2, 3, 4; the tab edit route accepts `line_id` and `clear`.
- [ ] **Step 2–4: Run FAIL, implement, run PASS** (full suite).
- [ ] **Step 5: Commit** `feat: shared spool edit with clearing`

### Task 3.2: read routes and badges

**Files:**
- Create: `src/bambu_mcp/app_catalogue.py` (lines routes), `src/bambu_mcp/spool_card.py` (card builder, badges)
- Modify: `src/bambu_mcp/app_spools.py` (`GET /v1/spools/{id}`, `badges` and `last_dried_on` in `spool_entry`)
- Modify: `src/bambu_mcp/app_api.py` (`_slot` adds `badges`), `src/bambu_mcp/service.py` (extract the
  per-spool rule of `_dry_due` into `dry_due_days(spool, line, settings, today) -> int | None`, used by both)
- Test: `tests/test_spool_card.py`, `tests/test_app_catalogue.py`, `tests/test_app_spools.py`, `tests/test_drying.py`

**Interfaces:**
- Produces: `spool_card.badges(spool, catalogue, calibrations, settings, nozzle, today) -> list[str]`.
- Produces: `spool_card.card(spool, store, settings, service) -> dict` with keys `spool` (all fields incl.
  KB), `print_as` (`{"preset", "base", "manual": bool, "rows": [{"key", "label", "value"?, "source"}],
  "notes": [...]}`), `line` (summary or None), `weighings` (last 10: date, gross, remaining, drift).
- Produces: `GET /v1/catalogue/lines` → `{"lines": [{"id", "brand", "name", "material", "tags", "local"}]}`,
  `GET /v1/catalogue/lines/{id}` → the line in full with `verified`, `tips`, `sources`, `reference`
  (unverified values).

- [ ] **Step 1: Failing tests**: badges for each case (and none for a healthy calibrated spool);
  `print_as` rows with a calibration source, a catalogue source and a base row without a value;
  unlinked spool `manual: true`; Review Focus 1 and 5; lines list compact and under 32 KB with the
  real catalogue; the slot snapshot carries badges.
- [ ] **Step 2–4: Run FAIL, implement, run PASS.**
- [ ] **Step 5: Commit** `feat: spool card, catalogue lines and badges for the tab`

### Task 3.3: the four blocks in «Склад» and badges on slots

**Files:**
- Create: `multiclaude/addon/tab/src/stock/LinePicker.jsx`, `PrintAs.jsx`, `LineSummary.jsx`, `Weighings.jsx`, `Badges.jsx`
- Modify: `multiclaude/addon/tab/src/stock/Card.jsx`, `List.jsx`
- Modify: `multiclaude/addon/relay-public/legacy-print.js` (slot strip shows the badge labels)
- Modify: `multiclaude/router/bambu/__init__.py` (the `spool` write action forwards `line_id`,
  `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g` and `clear` as a
  comma list; the card data comes from `view spool` now that the route exists)
- Test: `tests/tab/stock.test.mjs` (pure helpers), `tests/router/test_spools_actions.py`

**Interfaces:**
- Consumes: `view("spool", {id})`, `view("lines")`, `view("line", {id})`, the `spool` write action.
- Produces: `stock.js` helpers `printAsRows(card)`, `badgeLabels(badges)`, `lineSearch(lines, query)`.

Card layout (top to bottom): header with number, swatch and badges; «Линейка» picker (search over
`lines`, «отвязать»), kind, tare with its source, batch, colour slug, seller, bought on, threshold;
«Печатать будет так» (preset name, rows with value and source, notes); line summary (temperatures,
bed, drying, hygroscopic, tips, sources as links, "не проверено"); weighings; the existing edit,
weigh, retire controls.

- [ ] **Step 1: Failing tests** for the helpers and the router forwarding (`clear` list checked
  against `CLEARABLE`, unknown names refused).
- [ ] **Step 2–4: Run FAIL, implement, run PASS**, `npm run build`, bundle under budget.
- [ ] **Step 5: Commit** `feat(tab): knowledge base blocks in the stock card`, plus `changes/<branch>.md`,
  `docs/print-tab-v2-step3-check.md` (owner checklist: link a spool, unlink, each badge, a
  calibrated and an uncalibrated card, dark theme), roadmap status.
