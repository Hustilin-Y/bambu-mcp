# Filament knowledge base, stage 4 (drying, tips, low stock) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** AMS drying defaults to the loaded lines' drying settings and records when each spool was dried; a daily Telegram reminder names hygroscopic spools in the AMS left undried too long; short Russian tips from the catalogue show when a spool is loaded and in the print proposal; one Telegram message when a spool's remaining crosses a low-stock threshold.

**Architecture:** Catalogue lines gain owner-facing `tips` (Russian) and an effective hygroscopic level (line value, else a per-material default). Migration 21 adds spool `last_dried_on`, `low_stock_g`, `low_notified_at`. Drying start and end in `service.py` use and record them; two checks (`drying_reminder`, `low_stock`) run from the service loop and right after the events that change them.

**Tech Stack:** Python 3.12, SQLite migrations in `store/db.py`, FastMCP tools, Starlette tab API, Telegram outbox (`Service._enqueue` with dedupe keys).

**Spec:** `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` section 6 (and goals 9-11).

## Global Constraints

- Owner-facing Russian (Telegram, tab, tips): no em dash (—), no semicolon (;). Code, docs, commits English.
- Migration 21, forward only, existing rows untouched (new columns nullable). Current schema 20.
- Every new MCP tool declares all four hints; update tool sets in `tests/test_mcp_server.py`.
- Changelog: fragment `changes/feat-filament-kb-stage4.md` (repo uses fragments), not CHANGELOG.md.
- Nothing here starts, stops or changes a print. Drying still starts only on the owner's request (`dry_ams`, tab).
- A message is sent once per event: dedupe keys on every new outbox message.
- Baseline: `tests/test_jobs.py::test_ready_3mf_outside_root_refused` may fail on Windows, ignore it.

## Planner's calls

1. **Tips:** new optional catalogue key `tips`: list of short Russian strings (each ≤ 140 chars, no em dash, no semicolon, validated by the loader) for the owner. `notes` stay English research notes and are never shown in Telegram. Tips are written for the 16 researched lines from their existing notes and sources (AMS fit, cardboard dust, silk brittleness, plate and glue), at most 3 per line.
2. **Hygroscopic:** `effective_hygroscopic(line)` = the line's `hygroscopic`, else by material: PA, PC, TPU, PVA → `high`, PETG, PETG-CF, ABS, ASA → `medium`, PLA family → `low`. The 16 researched lines get an explicit value with a source where the maker states one.
3. **Drying defaults:** `dry_ams` without temp/hours uses the loaded spools' lines: temp = the lowest `dry_c` among linked lines and the material presets of unlinked spools (safe for all), hours = the longest `dry_h` among linked lines, else the preset's; both clamped to the profile's range. The AMS `filament` type and cooling stay from the material preset.
4. **Dried on:** when a drying run ends by itself (the existing "Сушка AMS N закончилась" event), every active spool mapped to that unit's slots gets `last_dried_on` = today (owner's timezone). A stopped run does not count. MCP `mark_dried(spool_id, dried_on=None)` records drying done elsewhere (oven, dryer box).
5. **Reminder:** config `dry_remind_days_high = 7`, `dry_remind_days_medium = 21`, `dry_remind_hour = 10` (owner's local time). Once a day at or after that hour, one message lists spools in AMS slots with level high/medium whose `last_dried_on` is older than the limit or unknown («когда сушилась, неизвестно»), grouped by AMS unit, ending with «Сушить: попроси ассистента или нажми в Складе.» Dedupe `dry-remind|<date>`. No message when the list is empty. Low-level spools are never listed.
6. **Low stock:** config `low_stock_g = 150`, per spool `low_stock_g` overrides (0 turns it off). A spool notifies once when its remaining is at or below its threshold and `low_notified_at` is empty: «Катушка №7 SUNLU PETG белый клей: осталось 140 г. Последняя покупка 750 грн[, продавец X].» then sets `low_notified_at`. Remaining above the threshold (a weighing, a correction, `net_g` change) clears `low_notified_at`. Checked right after a print is booked, after `weigh_spool`, `set_spool_weight`, `update_spool`, `update_print`, the tab's weigh and edit, and every 10 minutes as a safety net. Inactive spools never notify.
7. **Where tips show:** the `load_spool` MCP answer (`tips`), the tab's slot put answer (Russian line under the card), and the print proposal: one line «Совет: <first tip>» per filament whose line has tips (max one tip per filament, keep the proposal short).

## Review Focus

1. A drying run stopped by the owner, or a run on a unit with an unmapped slot: no `last_dried_on` for anyone else, no crash. Test in Task 3.
2. Low stock across a multi-colour print booking several spools at once: one message per crossing spool, never twice on rebooks. Test in Task 5.
3. Reminder right after a service restart in the same day: no second message (dedupe). Test in Task 4.
4. A spool weighed back above the threshold, then printed below again: a second message. Test in Task 5.
5. Tips with an em dash or semicolon in a local catalogue line (owner-created): rejected by the loader with the line id. Test in Task 1.

---

### Task 1: Catalogue tips and hygroscopic level

**Files:** Modify `src/bambu_mcp/catalogue/__init__.py`, `src/bambu_mcp/catalogue/data/sunlu.toml`, `src/bambu_mcp/catalogue/data/elegoo.toml`. Test `tests/test_catalogue.py`, `tests/test_catalogue_data.py`.

**Interfaces:**
- Produces: `Line.tips: tuple[str, ...] = ()`, loader validation per call 1 (CatalogueError naming the line); `effective_hygroscopic(line: Line) -> str` per call 2 in `bambu_mcp.catalogue`.
- [ ] Step 1: failing tests: tips parse; a tip with "—", ";" or over 140 chars → CatalogueError naming line id; local layer validates tips the same (merged path); `effective_hygroscopic` for explicit value and each material default; data test: every researched line has `hygroscopic` set and 1..3 tips, tips are Russian (contain Cyrillic).
- [ ] Step 2: FAIL. Step 3: implement, write the tips and levels (from existing notes/sources, no invented facts; if a fact has no source, leave it out). Step 4: PASS. Step 5: commit `feat(catalogue): owner tips and hygroscopic level`.

### Task 2: Store migration 21

**Files:** Modify `src/bambu_mcp/store/db.py`, `src/bambu_mcp/store/models.py`. Test `tests/store/test_spool_care.py`.

**Interfaces:**
- Produces: migration 21 `ALTER TABLE spools ADD COLUMN last_dried_on TEXT`, `... low_stock_g REAL`, `... low_notified_at TEXT`; `Spool.last_dried_on: str | None = None`, `low_stock_g: float | None = None`, `low_notified_at: str | None = None` (all in `_SPOOL_FIELDS`); `Store.mark_dried(spool_ids: Iterable[int], on: date) -> None` (one transaction).
- [ ] Steps: failing tests (v20 DB migrates, rows keep data; mark_dried updates only given ids; update_spool takes the fields), FAIL, implement, PASS (update older downgrade scripts as earlier migrations did), commit `feat(store): spool drying date and low-stock fields (v21)`.

### Task 3: Drying defaults and dried-on

**Files:** Modify `src/bambu_mcp/materials.py` (`dry_preset` gains optional lines), `src/bambu_mcp/service.py` (`start_drying`, `_track_drying`, `unit_spools` callers), `src/bambu_mcp/mcp_server.py` (`mark_dried` tool, `dry_ams` docstring). Test `tests/test_drying.py`, `tests/test_service.py`, `tests/test_mcp_server.py`.

**Interfaces:**
- Consumes: `catalogue_for(store)`, `Line.dry_c/dry_h`, `Store.mark_dried`.
- Produces: `dry_settings(spools, catalogue, rng) -> tuple[DryPreset, int, int]` (preset for type/cooling, temp, hours per call 3); `mark_dried(spool_id: int, dried_on: str | None = None)` MCP [WRITE_IDEMPOTENT].
- [ ] Steps: failing tests: two linked lines dry_c 50 and 65 → 50; dry_h 8 and 12 → 12; unlinked spool keeps material preset; clamp to range; explicit temp/hours still win; natural end marks every active mapped spool of that unit with today in the owner's timezone; owner stop (`_dry_stopped` within OWN_STOP_S) marks nobody; mark_dried validates ISO date and spool. FAIL, implement, PASS, commit `feat: drying defaults from catalogue lines, dried-on dates`.

### Task 4: Daily drying reminder

**Files:** Modify `src/bambu_mcp/config.py` (call 5 keys), `src/bambu_mcp/service.py` (`check_drying_reminder(now)` and a loop like `_tariff_loop`), `src/bambu_mcp/messages.py` (text). Test `tests/test_service.py`, `tests/test_messages.py`.

**Interfaces:**
- Produces: `Service.check_drying_reminder(now: datetime) -> bool` (True when a message was queued).
- [ ] Steps: failing tests: before the hour → nothing; high spool dried 8 days ago → listed, 6 days → not; medium 22 vs 20 days; unknown date listed with «когда сушилась, неизвестно»; low never; spool not in a slot never; empty list → no message; second call same day → False (dedupe), restart same day → no duplicate; text has no em dash/semicolon. FAIL, implement, PASS, commit `feat: daily drying reminder for hygroscopic spools`.

### Task 5: Low-stock notice

**Files:** Modify `src/bambu_mcp/config.py` (`low_stock_g`), `src/bambu_mcp/service.py` (`check_low_stock()`; call after booking and from a 10-minute loop), `src/bambu_mcp/journal.py` or its caller (hook after a print is booked), `src/bambu_mcp/mcp_server.py` (call after weigh_spool, set_spool_weight, update_spool, update_print; `low_stock_g` param on add/update_spool), `src/bambu_mcp/app_spools.py` (after weigh and edit), `src/bambu_mcp/messages.py`. Test `tests/test_service.py`, `tests/test_mcp_server.py`, `tests/test_app_spools.py`.

**Interfaces:**
- Produces: `Service.check_low_stock() -> list[int]` (spool ids notified now), behaviour per call 6; MCP/tab get it through the service object they already hold (find how mcp_server reaches the service).
- [ ] Steps: failing tests per Review Focus 2 and 4, per-spool override and 0 = off, inactive never, price line with and without seller, currency from the spool, dedupe key `low|<spool id>|<low_notified_at>`. FAIL, implement, PASS, commit `feat: low-stock notice per spool`.

### Task 6: Tips on load and in the proposal

**Files:** Modify `src/bambu_mcp/spools.py` or `mcp_server.py` (`load_spool` answer gains `tips`), `src/bambu_mcp/app_spools.py` + `multiclaude/addon/relay-public/spools.js` (slot put answer and its Russian line), `src/bambu_mcp/service.py`/`messages.py` (proposal «Совет: …» line per call 7). Test `tests/test_mcp_server.py`, `tests/test_app_spools.py`, `tests/tab/spools.test.mjs`, `tests/test_service.py`.

- [ ] Steps: failing tests: load_spool of a linked spool lists tips, unlinked has none; tab put answer has `tips` and the JS shows the first one under the card; proposal adds one «Совет:» line per filament with tips, none otherwise, text escaped like the other proposal lines; no em dash/semicolon. FAIL, implement, PASS, commit `feat: catalogue tips on load and in proposals`.

### Task 7: Docs, rules, changelog

**Files:** `changes/feat-filament-kb-stage4.md`, `multiclaude/addon/rules.md` (mark_dried when the owner says he dried a spool elsewhere; relay low-stock and reminder context when asked; drying defaults), `docs/filament-kb-stage4-check.md` (Russian owner steps: dry one unit and see last_dried_on, mark_dried, reminder next morning, set low_stock_g on a nearly empty spool and print or weigh it, see tips on load and in a proposal), deploy notes (migration 21 on restart while idle, `relay deploy` needed because spools.js changed).
- [ ] Steps: write, run `uv run pytest -q` and `node --test tests/tab/`, commit `docs: filament KB stage 4 changelog, rules, acceptance`.
