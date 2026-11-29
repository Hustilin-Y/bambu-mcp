# Spool Inventory and AMS Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A «Склад» page in the Print tab to keep the owner's spools, and slot control that tells an idle printer what is loaded, with a question when filament is inserted into an empty slot.

**Architecture:** bambu-service gains a material table, one shared printer-write path (`spools.load_tray`, used by MCP `load_spool` and the tab), slot presence tracking from `tray_exist_bits`, and five `/v1/` endpoints. The router module passes four new tab actions through and carries the inventory or the catalog in the state. The tab gets a third segment rendered by a new module `spools.js`.

**Tech Stack:** Python 3.12, Starlette, SQLite (bambu-service), stdlib Python (router module), vanilla ES modules with `node --test` (tab).

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 16 (16.5a for the insertion question).

## Global Constraints

- A printer write (`ams_filament_setting`) happens only on the owner's press in the tab or the MCP `load_spool`, only in the profile's `idle_states`, sent once, never retried.
- No free-form material string reaches `set_tray`: materials come from `materials.py` or a preset already on the owner's spools.
- No P2S name in code: the preset suffix comes from `profile.filaments`.
- No serial, IP, access code, token or server path in any `/v1/` answer, state or tab module (PN3).
- Router state under `client.STATE_MAX` (60 KB), snapshot under `SNAPSHOT_MAX` (48 KB).
- `print.js` and `spools.js` each under 60 KB gzip (PN4), each under 100 KB raw (relay module limit).
- Tab values arrive as strings, at most 20 per action.
- Tab and service-to-tab text in Russian, MCP errors in English. Code, comments, docs, commits in English.
- Prices in the store's currency (UAH for the owner), shown with `money()`.
- Tests: `uv run pytest -q` and `node --test tests/tab/` green after every task.

## Review Focus

- A spool put into a slot while the printer is RUNNING: mapping saved, `sent: false`, nothing on the link (Task 6 `test_put_while_printing_maps_only`).
- The first report after a fresh install marks every loaded slot: no flood of questions (Task 5 `test_first_report_only_records`).
- An insertion while the service was down is asked at the next report (Task 5 `test_insertion_across_restart_is_asked`).
- Retiring the spool that sits in the slot feeding the print: refused like a put, the print's grams still land on it (Task 6 `test_retire_spool_in_use_refused`).
- 300 spools with the catalog asked before: the state keeps only the inventory and stays under 60 KB (Task 7 `test_state_carries_inventory_or_catalog`).

---

### Task 1: Material table

**Files:**
- Create: `src/bambu_mcp/materials.py`
- Test: `tests/test_materials.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Material: key: str; label: str; tray_type: str; tray_info_idx: str; nozzle_min: int; nozzle_max: int`
  - `BUILT_IN: tuple[Material, ...]`, the 13 entries of spec 16.2 in this order: Generic PLA (PLA, GFL99), Generic PLA Silk (PLA Silk, tray PLA, GFL96), Generic PLA High Speed (PLA HS, tray PLA, GFL95), Generic PLA-CF (PLA-CF, GFL98), all 190..240, Generic PETG (GFG99), Generic PETG HF (PETG HF, tray PETG, GFG96) 220..270, Generic PETG-CF (GFG98) 240..270, Generic ABS (GFB99), Generic ASA (GFB98), Generic PA (GFN99) 240..280, Generic PC (GFC99) 260..290, Generic TPU (GFU99) 200..250, Generic PVA (GFS99) 190..240.
  - `preset_suffix(profile: PrinterProfile) -> str`: the text from `" @"` on of `profile.filaments[0]` (`" @BBL P2S"`), `""` when it has none.
  - `preset_name(material: Material, profile) -> str`: `key + suffix`, except owner entries whose key already is a full preset (kept as is).
  - `materials(profile, spools: Iterable[Spool]) -> list[Material]`: `BUILT_IN` plus one entry per distinct `filament_preset` on the spools whose name is not `preset_name` of a built-in and that has material in `TRAY_TYPES`, idx and both temps; key and label are the preset name.
  - `material_of(key: str, profile, spools) -> Material` (KeyError when unknown), `material_key(spool, profile) -> str | None` (the built-in whose `preset_name` equals the spool's preset, else the preset itself, None without one).

- [ ] **Step 1: Write the failing tests**

```python
def test_built_in_within_tray_types():
    assert {m.tray_type for m in BUILT_IN} <= set(TRAY_TYPES)
    assert len({m.key for m in BUILT_IN}) == len(BUILT_IN) == 13

def test_preset_name_uses_profile_suffix():
    petg = next(m for m in BUILT_IN if m.key == "Generic PETG")
    assert preset_name(petg, load_profile("p2s")) == "Generic PETG @BBL P2S"
    assert preset_name(petg, load_profile("a1")) == "Generic PETG @BBL A1"

def test_owner_presets_join_the_list():  # a spool with "Bambu PLA Basic @BBL P2S", GFA00, 190..230
    keys = [m.key for m in materials(p2s, [owner_spool])]
    assert keys[-1] == "Bambu PLA Basic @BBL P2S" and "Generic PETG" in keys
    assert len(materials(p2s, [generic_petg_spool])) == 13  # a built-in preset is not repeated

def test_material_of_unknown_key():
    with pytest.raises(KeyError):
        material_of("Generic Unobtainium", p2s, [])

def test_material_key_of_spool():
    assert material_key(generic_petg_spool, p2s) == "Generic PETG"
```

- [ ] **Step 2: Run** `uv run pytest tests/test_materials.py -q`. Expected: FAIL, module missing.
- [ ] **Step 3: Implement `materials.py`** with the interfaces above (`load_profile` is whatever `bambu_profiles` exports to load a profile by name: use it in the tests).
- [ ] **Step 4: Run** the same. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Material table of Bambu generic presets for the spool inventory"`

### Task 2: Tray presence from `tray_exist_bits`

**Files:**
- Modify: `src/bambu_mcp/printer/state.py` (`Tray`, `_tray`, `_parse_trays`, `_parse_external`)
- Test: `tests/printer/test_state.py`

**Interfaces:**
- Produces: `Tray.present: bool | None = None` (last field, default keeps every existing constructor working). AMS trays: bit `ams * 4 + slot` of `int(tray_exist_bits, 16)` when the AMS block has a parseable `tray_exist_bits`, else None. External tray: `tray_type is not None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_tray_exist_bits_set_presence():
    state = apply(PrinterState.empty(), load_fixture("p2s/pushall_idle.json"))
    assert [t.present for t in state.trays if t.ams == 0] == [True, True, True, False]

def test_no_exist_bits_means_unknown():
    report = {"print": {"ams": {"ams": [{"id": "0", "tray": [{"id": "0", "tray_type": "PLA"}]}]}}}
    assert apply(PrinterState.empty(), report).trays[0].present is None

def test_bad_exist_bits_means_unknown():  # "zz" -> None, never an exception
```

- [ ] **Step 2: Run** `uv run pytest tests/printer/test_state.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement**: `_parse_trays` reads the mask once from the AMS block and passes `present` into `_tray`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS (all, `Tray` equality in other tests unaffected by the default).
- [ ] **Step 5: Commit** `git commit -m "Read AMS slot presence from tray_exist_bits"`

### Task 3: Store: presence, questions, one place per spool, defaults

**Files:**
- Modify: `src/bambu_mcp/store/db.py` (migration 15, `_SCHEMA_VERSION = 15`, new methods)
- Test: `tests/store/test_spool_inventory.py`

**Interfaces:**
- Produces (all on `Store`):
  - migration 15: `CREATE TABLE slot_presence (ams INTEGER NOT NULL, slot INTEGER NOT NULL, present INTEGER NOT NULL, ask_since REAL, PRIMARY KEY (ams, slot));`
  - `record_presence(ams: int, slot: int, present: bool, now: float) -> bool`: stores presence. Returns True only when a row existed with `present = 0` and now `present` is True (sets `ask_since = now`). Loaded to empty clears `ask_since`. A first row only records.
  - `slot_questions() -> dict[tuple[int, int], float]`: open questions, `(ams, slot) -> ask_since`.
  - `answer_slot(ams: int, slot: int) -> None`: clears `ask_since`.
  - `map_slot(...)` unchanged. New `place_spool(ams: int, slot: int, spool_id: int | None) -> None`: in one transaction removes `spool_id` from every other slot, then maps (None empties), then `answer_slot`.
  - `spool_slots(spool_id: int) -> list[tuple[int, int]]`, `all_slot_mappings() -> dict[int, list[tuple[int, int]]]` (spool id -> its slots, one query for the inventory).
  - `retire_spool(spool_id: int) -> None`: `active = 0` and its slot mappings deleted, one transaction.
  - `add_spool(...)` unchanged and reused.

- [ ] **Step 1: Write the failing tests**: `test_first_presence_only_records`, `test_empty_to_loaded_asks` (record False then True returns True, `slot_questions()` has it), `test_loaded_to_empty_drops_question_keeps_mapping`, `test_place_spool_moves_it` (spool 3 in (0,2) and (255,254), place into (0,0): only (0,0) left, question on (0,0) answered), `test_retire_clears_slots`, `test_migration_15_on_existing_db` (a v14 db migrates, spools untouched).
- [ ] **Step 2: Run** `uv run pytest tests/store/test_spool_inventory.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the migration and methods.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Store slot presence, insertion questions and one slot per spool"`

### Task 4: One printer-write path

**Files:**
- Create: `src/bambu_mcp/spools.py`
- Modify: `src/bambu_mcp/mcp_server.py` (`load_spool`, `map_slot` call into it; `_tray_fields`, `_check_printer_ready` move to `spools.py` and are imported back where tests import them)
- Test: `tests/test_spools.py`, existing `tests/test_mcp_server.py` stays green

**Interfaces:**
- Produces:
  - `class SpoolRefused(Exception)` with `reason: str` (English) and `code: str`, one of `"busy"`, `"offline"`, `"stale"`, `"no_unit"`, `"no_external"`, `"bad_slot"`, `"spool"` (spool incomplete or retired), `"refused"` (link ValueError).
  - `tray_fields(spool: Spool) -> dict` (was `_tray_fields`, raises `SpoolRefused(code="spool")`).
  - `check_ready(service, ams: int, slot: int, profile) -> None` (was `_check_printer_ready`, raises `SpoolRefused`).
  - `load_tray(service, store, profile, spool: Spool, ams: int, slot: int, *, place: bool) -> dict`: tray fields, ready check, `service.set_tray(...)` once, then `store.place_spool` when `place` else `store.map_slot` + `store.answer_slot`, then `request_full_report` (its `PrinterNotConnected` only logged). Returns the sent payload without `sequence_id`. No `await` between the check and the send.
  - `RU: dict[str, str]`: the tab's Russian line per code (`"busy"`: "Принтер занят, на принтер отправлю, когда он освободится.", `"offline"`: "Принтер не на связи.", `"stale"`: "Жду первый отчёт принтера, попробуй через пару секунд.", `"no_unit"`: "Принтер не видит этот AMS.", `"no_external"`: "Принтер не прислал внешнюю катушку.", `"bad_slot"`: "Такого слота у принтера нет.", `"spool"`: "У катушки нет данных для принтера, выбери материал заново.", `"refused"`: "Принтер не принял настройку.").
  - MCP: `load_spool` maps `SpoolRefused` to `ToolError(reason)` with today's English texts unchanged, and now answers the slot's question (`place=False`). `map_slot` also calls `store.answer_slot`.

- [ ] **Step 1: Write the failing tests**: `test_load_tray_sends_once_and_places` (fake service records `set_tray` kwargs: type PETG, colour `1E4FC8FF`, idx GFG99, 220..270, one call), `test_load_tray_refuses_while_running_and_sends_nothing` (code `"busy"`, no call, mapping unchanged), `test_load_tray_link_error_is_not_retried` (set_tray raises ValueError once: `"refused"`, one call), `test_mcp_load_spool_answers_question`.
- [ ] **Step 2: Run** `uv run pytest tests/test_spools.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `spools.py` and move the MCP code over.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS, every existing `load_spool` test unchanged.
- [ ] **Step 5: Commit** `git commit -m "One printer-write path for load_spool and the tab"`

### Task 5: Insertion question in the service

**Files:**
- Modify: `src/bambu_mcp/service.py` (`_handle_report`)
- Test: `tests/test_service.py`

**Interfaces:**
- Consumes: `Tray.present` (Task 2), `Store.record_presence` (Task 3), `self._enqueue`, `slot_number`.
- Produces: in `_handle_report`, inside the report's transaction, for each tray with `present is not None` whose presence changed against `prev` (or all of them on the first report of the run): `record_presence`. When it returns True: `self._enqueue("slot", f"🧵 В {slot_words(n)['acc']} вставили филамент. Какая это катушка? Вкладка Печать, слоты.", f"slot-inserted|{ams}|{slot}|{int(now)}")`. Use the existing `slot_words` helper for the slot name. Read only `tray_exist_bits`-based presence, never `tray_type`.

- [ ] **Step 1: Write the failing tests**: `test_insertion_asks_and_sends_one_text`, `test_first_report_only_records` (fresh db, report with three loaded: no question, no outbox row), `test_insertion_across_restart_is_asked` (store has (0,1) present False, new service's first report has it loaded: question and text), `test_removal_keeps_mapping`, `test_repeated_reports_send_once`.
- [ ] **Step 2: Run** `uv run pytest tests/test_service.py -q -k "insert or presence or removal or first_report"`. Expected: FAIL.
- [ ] **Step 3: Implement** in `_handle_report`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Ask which spool when filament goes into an empty slot"`

### Task 6: `/v1/` spools and slots

**Files:**
- Modify: `src/bambu_mcp/app_api.py` (`_slots`, `_slot`, new handlers, routes), `src/bambu_mcp/mcp_server.py` scope table if routes are listed there
- Test: `tests/test_app_api.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 4.
- Produces:
  - Snapshot slot entry gains `present`, `ask: bool`, `differs: bool`, and `spool.id`. `differs = present is True and spool is not None and (tray_type != spool.material.upper() or color_rgba[:6] != color_hex[1:].upper())`. Slots the printer did not report but that hold a mapping or a question are not added (the strip shows what the printer reports).
  - `GET /v1/spools` (`?all=1`): `{"spools": [...], "materials": [{"key","label","type"}], "defaults": {key: {"brand","price","net_g"}}}`. Spool entry: `{id, brand, material, key, label, color_name, color_hex, net_g, remaining_g (1 decimal), price, currency, active, slot}`, `slot` the lowest owner slot number it sits in or null.
  - `POST /v1/spools` and `POST /v1/spools/{id:int}`: JSON body. Checks: brand 1..40 chars, colour name 1..40, hex `#RRGGBB`, price >= 0, net_g in (0, 10000], remaining in [0, net_g] (on create remaining = net). Material through `material_of`, 422 «такого материала нет». `active: false` uses `retire_spool`, refused 409 «катушка печатает сейчас» when it sits in `slot_in_use` during a stoppable state. Answers the spool entry.
  - `POST /v1/slots/{n:int}` `{"spool_id": int | null}`: n through `slot_position(n, profile.max_slot_number)` (external allowed only with `profile.external_spool`), 422 otherwise. 409 «слот печатает сейчас» when n is `slot_in_use` in a stoppable state. Null: `place_spool(ams, slot, None)`, `{"sent": false, "why": null}`. A spool: retired 422, then when `gcode_state in profile.idle_states` `load_tray(..., place=True)` and `{"sent": true}`. On `SpoolRefused` or when not idle: `place_spool` only and `{"sent": false, "why": RU[code]}` (not idle: `RU["busy"]`). Never a second `set_tray`.
  - `POST /v1/slots/{n:int}/send`: the mapped spool through `load_tray(..., place=False)`, 409 with `RU[code]` on refusal, 404 «в слоте нет катушки» without one.
  - All five routes in the app token's scopes: GET read, POSTs control, as the existing routes.

- [ ] **Step 1: Write the failing tests**: `test_spools_list_with_materials_and_defaults` (defaults from the newest spool, retired included: AC6.5), `test_create_spool_from_material_key` (preset `Generic PETG @BBL P2S`, idx, range copied, remaining = net), `test_unknown_material_422`, `test_put_while_idle_sends_once` (stub `set_tray` called once with GFG99: AC6.2), `test_put_while_printing_maps_only`, `test_put_into_slot_in_use_refused` (AC6.3), `test_retire_spool_in_use_refused`, `test_put_moves_spool_from_other_slot`, `test_snapshot_slot_differs_and_ask` (present + mismatched colour -> differs, absent -> never differs, open question -> ask), `test_send_refused_when_busy`, `test_spools_no_secrets` (PN3 values absent from GET /v1/spools).
- [ ] **Step 2: Run** `uv run pytest tests/test_app_api.py -q`. Expected: new tests FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS, snapshot size test still under 48 KB.
- [ ] **Step 5: Commit** `git commit -m "Spool and slot endpoints for the Print tab"`

### Task 7: Router actions

**Files:**
- Modify: `multiclaude/router/bambu/__init__.py`, `multiclaude/router/bambu/client.py` (`spools(all)` GET)
- Test: `tests/router/test_hooks.py`, `tests/router/test_client.py`

**Interfaces:**
- Produces:
  - `AppClient.spools(all=False) -> dict` (GET `/v1/spools` or `/v1/spools?all=1`).
  - `_Person.spools: dict | None` (the last `/v1/spools` answer plus `"all": bool`), `_Person.page_list: "models" | "spools" | None`.
  - Actions: `spools {all: "1"|""}` reads into `person.spools`, sets `page_list = "spools"`. `models` now sets `page_list = "models"`. `spool {id?, brand, material, color_name, color_hex, price, net_g, remaining_g, active}`: strings converted (`_number`, a float parser for price and grams, `active` "0"/"1"), only given fields sent, POST `/v1/spools` or `/v1/spools/{id}`, answer `{"text": "Катушка №N сохранена."}` (create: «Катушка №N добавлена. Напиши №N на катушке.») and a re-read of the inventory. `slot {slot, spool_id}`: POST `/v1/slots/{slot}` with int or null, text «Слот N: №M на принтере.» when sent, else «Слот N: №M сохранена. » + `why`, or «Слот N пуст.». `slotsend {slot}`: «Отправил на принтер.» Errors pass the service's Russian `error`. All in `chat_tab_action`, each followed by `_read_soon`.
  - `_state`: carries `spools` only when `page_list == "spools"`, `models` only when `"models"`. Over budget: retired spools dropped first, then the highest ids, keeping `materials` and `defaults`.

- [ ] **Step 1: Write the failing tests**: `test_spools_action_puts_inventory`, `test_spool_create_converts_strings` (FakeClient sees `{"brand": "SUNLU", "price": 700.0, "net_g": 1000.0, ...}`), `test_slot_action_empty_sends_null`, `test_slot_answer_texts`, `test_state_carries_inventory_or_catalog` (300 spools after `models`: no `models` key, size under `client.STATE_MAX`: AC6.6), `test_non_owner_refused_spool_actions`.
- [ ] **Step 2: Run** `uv run pytest tests/router -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Router actions for spools and slots"`

### Task 8: The tab: Склад page and slot control

**Files:**
- Create: `multiclaude/addon/relay-public/spools.js`
- Modify: `multiclaude/addon/relay-public/print.js` (third segment, slot node, imports `spools.js`)
- Test: `tests/tab/spools.test.mjs`, `tests/tab/print.test.mjs`

**Interfaces:**
- Consumes: state `spools` `{spools, materials, defaults, all}`, snapshot slot fields `present`, `ask`, `differs`, `spool.id`.
- Produces in `spools.js`:
  - `PALETTE`: 16 `{hex, name}` (белый #FFFFFF, чёрный #161616, серый #8E8E8E, серебристый #C0C0C0, красный #D32F2F, оранжевый #F57C00, жёлтый #FBC02D, зелёный #388E3C, салатовый #8BC34A, синий #1E4FC8, голубой #4FC3F7, фиолетовый #7B1FA2, розовый #F330F9, коричневый #6D4C41, бежевый #E8D5B0, прозрачный #F2F2F2).
  - `inventoryView(state, {search, material}) -> {rows, materials, defaults, chips, loading}`: rows `{id, number: "№12", title, sub, left: "640 из 1000 г", pct, slot: "Слот 2" | "на складе", color}`, slotted first by slot, then by id descending, search over number, brand, colour name, material label (case-insensitive, "12" and "№12" both match), chips = materials present.
  - `pickerView(state, slotKey, snapSlot) -> rows`: spools in no slot first, among them those whose material equals `snapSlot.tray_type` first, then spools in other slots with `from: "из слота 3"`.
  - `slotView(snapSlot, gcode, idleStates) -> {question, actions}`: actions from `"put"`, `"empty"`, `"same"` (question with a mapping), `"send"` (only `differs && idle`), `"busy"` (slot in use while printing, no actions).
  - `mountSpools(box, api, ctx)`: draws list, card (detail kind `"spool"`), new-spool form, picker. Sends `spools`, `spool`, `slot`, `slotsend` through the same `act`/`ask` the host gives in `ctx`.
- `print.js`: segment `seg("spools", "Склад")` asking `spools {}` on each visit, slot node from `slotView`, «❓» on chips with `ask`, «пусто · №N вынута» for an absent slot with a mapping.

- [ ] **Step 1: Write the failing tests** (`node:test`, pure functions plus the existing fake `el` for one render): `inventory rows sort slotted first`, `search matches number brand colour`, `left text and percent` ("640 из 1000 г", 64), `picker puts free matching material first`, `slot offers send only when differs and idle`, `slot in use while printing offers nothing`, `question with mapping offers same`, `new spool prefills from defaults of the material`, `full spool sets remaining to net`, `no null text nodes in the Склад page` (AC5.1 style), `buttons and rows at least 44 px` (CSS check as print's), `spools.js under 60 KB gzip and 100 KB raw` (AC6.9).
- [ ] **Step 2: Run** `node --test tests/tab/`. Expected: new tests FAIL.
- [ ] **Step 3: Implement** `spools.js` and the `print.js` changes. «Убрать со склада» and «Слот пуст» ask once (`confirm()` of the WebApp when present, else a second press within 4 s).
- [ ] **Step 4: Run** `node --test tests/tab/` and `uv run pytest -q`. Expected: PASS, `print.js` gzip still under 60 KB.
- [ ] **Step 5: Commit** `git commit -m "Склад page and slot control in the Print tab"`

### Task 9: Render check, review, owner check doc

**Files:**
- Create: `docs/miniapp-spool-inventory-check.md`
- Modify: spec section 16, a "Built (date)" paragraph.

- [ ] **Step 1:** Render `print.js` with a fixture state (slots with `ask` and `differs`, 30 spools) in the browser pane at 375×812 in light and dark, screenshot the Склад list, a card, the new-spool form, the picker and a slot with a question. Fix what looks broken.
- [ ] **Step 2:** Final review of the whole branch on the most capable model, fix findings, re-run both suites.
- [ ] **Step 3:** Write the check doc: deploy note (service restart only while not printing, `assistant relay deploy` while asleep), AC6.8, AC6.11, adding a preset to slice-agent (`filaments` in `%LOCALAPPDATA%\bambu-mcp\slice-agent.toml`, then `slice-agent flatten`), and what to look for on the printer screen. Add the spec's "Built" paragraph.
- [ ] **Step 4: Commit** `git commit -m "Spool inventory: owner check doc and spec notes"`

---

## Part 2: AMS drying (spec section 17)

Added 2026-11-29 on the owner's request. Tasks 1 to 9 are built and in final review. These start after a rebase onto `origin/main` (UX step 5, PR #20, touches `print.js` and the router's thumbs).

Extra constraints for these tasks: the drying payload is not checked on the P2S. Nothing is sent to the real printer before AC7.7, done with the owner present and on their word. `cooling_temp` is never below 45.

### Task 10: Drying command and report

**Files:** `src/bambu_profiles/__init__.py`, `p2s.toml`, `a1.toml` (`ams_drying`), `src/bambu_mcp/printer/link.py`, `src/bambu_mcp/printer/state.py`. Tests: `tests/printer/test_link.py`, `tests/printer/test_state.py`, `tests/test_printer_profiles.py`.

**Interfaces:**
- `PrinterProfile.ams_drying: DryingRange | None`, `DryingRange(temp_min: int, temp_max: int, hours_max: int)`. P2S `[ams_drying] temp_min = 45, temp_max = 65, hours_max = 24`, `"ams_drying"` in `unverified`. A1: none.
- `drying_setting(*, ams: int, filament: str, temp: int, hours: int, cooling_temp: int, profile) -> dict` and `drying_stop(*, ams: int) -> dict`, payloads exactly as spec 17.2 (`sequence_id` added by the link as for the others). ValueError on a bad value, `cooling_temp = max(45, cooling_temp)`.
- `_is_allowed` admits a payload equal to one rebuilt by these two. `Link.dry(**kw) -> dict`, `Link.dry_stop(ams) -> dict`: sent once.
- `AmsDryer(ams: int, status: str, minutes_left: int | None, temp: int | None, hours: int | None, filament: str | None, reasons: tuple[int, ...])`, `status` one of `off, checking, drying, cooling, stopping, error, runaway, unknown` from `info` bits 4..7. `PrinterState.dryers: tuple[AmsDryer, ...] = ()`.

- [ ] Tests first: `test_drying_payload_matches_studio`, `test_drying_refuses_out_of_range` (44, 66 °C, 0 h, 25 h, "WOOD"), `test_cooling_temp_raised_to_45`, `test_stop_payload`, `test_allowlist_admits_drying_only`, `test_dryer_status_from_info` (`"10001003"` -> off, a value with bits 4..7 = 2 -> drying), `test_dry_setting_minus_one_is_none`, `test_a1_has_no_drying`. Run, see them fail, implement, run `uv run pytest -q`.

### Task 11: Drying in the service and MCP

**Files:** `src/bambu_mcp/materials.py` (`DRY_PRESETS`), `src/bambu_mcp/service.py`, `src/bambu_mcp/mcp_server.py`. Tests: `tests/test_drying.py`.

**Interfaces:**
- `DryPreset(type: str, temp: int, hours: int, cooling: int)`, `DRY_PRESETS: dict[str, DryPreset]` (spec 17.2 values, cooling at least 45, PVA, PLA-CF, PETG-CF and PLA-S use their base type's), `dry_preset(spools: Iterable[Spool]) -> DryPreset` (lowest temperature, PLA without spools).
- `Service.start_drying(ams: int, temp: int | None = None, hours: int | None = None) -> None` raises `DryRefused(code, reason)` (codes `busy`, `reason`, `already`, `no_unit`, `unsupported`, `range`), runs the 30 s watch as a task, `Service.drying_watch: dict[int, dict]` (`{"state": "starting" | "started" | "ignored", "why"}`) for the snapshot. `Service.stop_drying(ams: int) -> None`.
- End text: in `_handle_report`, a unit going from `drying`/`cooling` to `off` with no stop of ours in the last 5 minutes queues «🌬 Сушка AMS N закончилась.» (dedupe per unit and minute).
- MCP `dry_ams(ams: int, temp: int | None = None, hours: int | None = None)` (the guard test forbids "start" in a tool name) and `stop_drying(ams: int)`, annotations DESTRUCTIVE like `pause_print`, English refusals.

- [ ] Tests first: `test_start_refused_while_printing`, `test_start_refused_with_printer_reason`, `test_start_refused_while_drying`, `test_preset_is_lowest_among_unit_spools` (PLA + PETG -> 45), `test_start_sends_once`, `test_no_status_in_30s_reports_ignored` (fake clock, nothing resent), `test_end_text_once_and_not_after_our_stop`, `test_mcp_tools_refuse_on_a1`. Run red, implement, `uv run pytest -q`.

### Task 12: `/v1/` and router

**Files:** `src/bambu_mcp/app_spools.py` (or `app_ams.py`), `src/bambu_mcp/app_api.py` (snapshot `ams`), `multiclaude/router/bambu/__init__.py`. Tests: `tests/test_app_drying.py`, `tests/router/test_spools_actions.py`.

**Interfaces:**
- Snapshot `ams: [{unit, status, minutes_left, temp, hours, filament, reasons, preset: {type, temp, hours}, starting}]`, `[]` without `ams_drying`.
- `POST /v1/ams/{unit:int}/dry` `{temp?, hours?}` -> 202 or 409/422 with Russian `error` per `DryRefused.code`. `POST /v1/ams/{unit:int}/dry-stop` -> 200 or 409.
- Router actions `dry {unit, temp?, hours?}` («Сушка AMS N запускается…»), `drystop {unit}` («Сушка AMS N остановлена.»), then quick reads (`_read_soon`). `poll_every` reads fast while a unit is `starting`.

- [ ] Tests first: `test_dry_endpoint_202_and_refusals`, `test_snapshot_ams_shape_and_a1_empty`, `test_router_dry_actions_convert_strings`. Red, implement, both suites.

### Task 13: The tab's drying card

**Files:** `multiclaude/addon/relay-public/spools.js` (`dryView`, `dryUi`) and `print.js` (the card under the slots). Tests: `tests/tab/spools.test.mjs`.

**Interfaces:** `dryView(amsEntry, gcode, range) -> {word, line, actions, reason}`, the reasons of spec 17.2 in Russian, `minutes()` for the time left. − / + step 5 °C and 1 h within the range.

- [ ] Tests first: `drying card shows time left and target`, `start offered only when idle`, `printer reason in Russian`, `stop asks once`, `steppers stay in range`, `no card without ams_drying`. Red, implement, `node --test tests/tab/`, render check at 375×812.

### Task 14: Live check, review, docs

- [ ] With the owner present and on their word only: start PLA 45 °C 1 h from the tab on the real printer, watch the screen and `dry_time`, stop from the tab (AC7.7). If the printer ignores it: stop there, write down `dry_sf_reason` and `info`, and tell the owner.
- [ ] Whole-branch review on the most capable model, fixes, both suites green.
- [ ] The check doc gains a drying section, the spec a "Built" paragraph.
