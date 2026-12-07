# Print quality stage 2 (material) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every spool prints from a KB line with its own measured values, and the proposal warns about
material problems (weak effect for a strong part, abrasive filament on the wrong nozzle, a wet
spool) instead of staying silent.

**Architecture:** No store migration: the filament effect is catalogue data (TOML plus the existing
local layer), the printer facts (nozzle type, per-tray `cali_idx`, AMS humidity) are parsed into
the printer state, and the checks are pure functions in one new module that the proposal and the
slot pick call. Wizard results and spool links reuse the existing calibration and spool paths
behind two thin MCP tools. Writing K to the printer's table waits for the live probe
(`docs/k-on-printer-spike.md`, part B).

**Tech Stack:** Python 3.12, FastMCP, SQLite store, pytest, ruff. Unchanged.

**Spec:** `docs/superpowers/specs/2026-12-04-print-quality-program-design.md`, section "Stage 2.
Material" (with the 2026-12-06 colour and effect amendment). K background:
`docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` section 5.
Spike result: `docs/k-on-printer-spike.md`.

## Global Constraints

- Branch from `dev`, PR into `dev`, merge with `--merge`. Each PR adds `changes/<branch-with-dashes>.md`.
- Owner-facing text Russian, code, docs and commits English. No em dash and no semicolon in Russian owner text.
- Every new MCP tool declares all four hints (`READ` / `WRITE` constants in `mcp_server.py`).
- Nothing here starts, resumes or stops a print. No new MQTT command is sent by the service in this stage: `printer/link.py::_is_allowed` is not widened.
- The colour hex never drives effect, strength or abrasiveness. Only an explicit `effect` does.
- A refusal is never silent and never final: the owner can still force the slot (`forced` path), the proposal then carries the reason.
- `printer.toml` in cad-workshop changes only on the owner's word. Fit values: KB stage 5B owns the fit table (see "Item 4" below).
- Store schema stays at 24 in this stage (KB 5B, in flight in `E:\Projects\wt-bambu-5b`, takes the next migration). The `calibrations` table schema is not changed.
- Files shared with KB 5B: `service.py` (here: `_proposal`, slot pick, not the pre-flight guard or `_slice_once`), `mcp_server.py` (new tools only), `manifest.py` (one hint validator). Small hunks, rebase on `dev` after each of the two merges.
- Effect factors are estimates and every owner-facing mention says so («оценка»).

## Review Focus

1. A spool linked to no line, or a line with no `effect`: treated as `plain` for checks, and no text claims an effect the KB does not state.
2. The printer reports a nozzle type the parser does not know (`"N/A"`, empty, an old `"hardened_steel"` string, no `device.nozzle`): the abrasive check falls back to the profile's mark, never crashes, never treats unknown as hardened unless the profile says so.
3. A multi-colour job: every filament's spool gets the effect, abrasive and drying checks, each line names its colour index. One abrasive filament does not refuse the other slots.
4. `last_dried_on` in the future or malformed (hand-edited): no crash, treated as unknown.
5. A forced abrasive slot on a 0.2 nozzle: proposal keeps the slot, the ⛔ line stays, slicing is not blocked.

---

## Items and where they land

| Spec item | Where | PR |
|---|---|---|
| 1. Link every spool to a line | Task 7 tool + owner confirms, `update_spool` exists | B |
| 2. K on the printer | Spike done (part A). Part B probe is the owner's step. Read-only `cali_idx` in Task 2, note in Task 5. Writes to the table: KB stage 3 plan after part B | A (read-only) |
| 3. Flow ratio, max volumetric speed | Task 8 tool + Russian guide | B |
| 4. Fit table | KB stage 5B (`fit_results`, `fit_results` MCP tool, in progress). This stage adds nothing to avoid two writers | none |
| 5. Drying warning | Tasks 2, 3, 5 | A |
| 6. Effect, strength factor, abrasive | Tasks 1 to 5 | A |

PR A: `feat/quality-stage2-material-checks` (Tasks 1 to 6). PR B: `feat/quality-stage2-tooling` (Tasks 7 to 9). Independent, B can go first. Spike doc, `spike/k_probe.py` and this plan ride in PR B (or their own docs PR if B is not ready).

---

### Task 1: Filament effect in the catalogue

**Files:**
- Create: `src/bambu_mcp/effects.py`
- Modify: `src/bambu_mcp/catalogue/__init__.py` (`_LINE_KEYS`, `Line`, `_line`), `src/bambu_mcp/catalogue/local.py` (accepts the two keys), `src/bambu_mcp/catalogue/data/sunlu.toml`, `elegoo.toml`, `src/bambu_mcp/mcp_server.py` (`_line_full` shows them), `add_catalogue_line` docstring
- Test: `tests/test_effects.py`, `tests/test_catalogue.py`, `tests/test_catalogue_data.py`

**Interfaces:**
- Produces: `EFFECTS: Mapping[str, Effect]`, `@dataclass(frozen=True) class Effect: name: str, factor: float, abrasive: bool, label_ru: str`; `effect_of(line: Line | None, colour_slug: str | None) -> tuple[Effect, str]` where the str is the source: `"colour"`, `"line"` or `"default"`. `Line.effect: str | None`, `Line.colour_effects: Mapping[str, str]` (colour slug -> effect).

Values (estimates, the builder's call per spec):

| effect | factor | abrasive | label_ru |
|---|---|---|---|
| plain | 1.0 | no | обычный |
| natural | 1.0 | no | натуральный |
| matte | 0.8 | no | матовый |
| silk | 0.7 | no | шёлк |
| metallic | 0.85 | yes | металлик |
| glitter | 0.8 | yes | с блёстками |
| wood | 0.6 | yes | с древесным наполнителем |
| marble | 0.85 | no | мрамор |
| glow | 0.8 | yes | светящийся |
| cf | 0.7 | yes | с углеволокном |

- [ ] **Step 1: Write the failing tests**

```python
def test_effect_table_matches_spec():
    assert set(EFFECTS) == {"plain", "natural", "silk", "matte", "metallic", "glitter", "wood", "marble", "glow", "cf"}
    assert EFFECTS["plain"].factor == EFFECTS["natural"].factor == 1.0
    assert {n for n, e in EFFECTS.items() if e.abrasive} == {"glow", "cf", "metallic", "glitter", "wood"}

def test_effect_of_colour_beats_line():
    line = _line_with(effect="matte", colour_effects={"glow-green": "glow"})
    assert effect_of(line, "glow-green") == (EFFECTS["glow"], "colour")
    assert effect_of(line, "black") == (EFFECTS["matte"], "line")
    assert effect_of(None, None) == (EFFECTS["plain"], "default")

def test_unknown_effect_refused():  # test_catalogue.py
    with pytest.raises(CatalogueError, match="effect"):
        parse_lines('[[line]]\nid="x"\nbrand="B"\nname="N"\nmaterial="PLA"\neffect="sparkly"\n', "t")
    # colour_effects keys must be colour slugs, values effects

def test_builtin_effects():  # test_catalogue_data.py
    cat = load_builtin()
    assert cat.get("sunlu-silk-pla-plus").effect == "silk"
    assert cat.get("elegoo-paht-cf").effect == "cf"
    for line in cat.lines.values():  # an effect is stated only where name or tags say it
        assert line.effect is None or line.effect in EFFECTS
```

- [ ] **Step 2: Run** `uv run pytest tests/test_effects.py tests/test_catalogue.py tests/test_catalogue_data.py -q`. Expected: FAIL (no module `bambu_mcp.effects`).
- [ ] **Step 3: Implement.** `effect` validated against `EFFECTS`, `colour_effects` an inline table slug -> effect (slug regex as `colour_slug`). Set `effect` in the TOML only on lines whose name or tags say it (`silk`, `matte`, `cf`, `marble`, `wood`, `glow`, `metallic`, `glitter`), each with a comment `# effect from the line name`. Do not touch other lines. `catalogue_line` output gains `effect`, `colour_effects`, `effect_factor`, `abrasive`.
- [ ] **Step 4: Run** the same tests. Expected: PASS.
- [ ] **Step 5: Commit** `Catalogue: filament effect per line and colour, strength factor and abrasive flag`

### Task 2: Printer facts: nozzle type, tray calibration index, AMS humidity

**Files:**
- Modify: `src/bambu_mcp/printer/state.py`, `src/bambu_profiles/p2s.toml` and `a1.toml`, the profile loader (wherever `PrinterProfile` is built), `src/bambu_mcp/mcp_server.py` (`printer_status` and `ams_status` show the new fields)
- Test: `tests/printer/test_state.py` (or the existing state test file), `tests/test_printer_profiles.py`

**Interfaces:**
- Produces: `parse_nozzle_type(text: str | None) -> NozzleKind | None`, `@dataclass(frozen=True) class NozzleKind: material: Literal["stainless", "hardened", "tungsten"], flow: Literal["standard", "high-flow", "tpu-high-flow"]`. `PrinterState.nozzle_kind: NozzleKind | None`. `Tray.cali_idx: int | None` (`-1` kept as is). `AmsDryer` (or the unit record that carries the dryer) gains `humidity_pct: float | None` from `humidity_raw`. `PrinterProfile.hardened_nozzles: tuple[str, ...]` (diameters marked hardened, `"0.4"` for p2s from the 2026-11-22 capture `HS01`, empty for a1). `nozzle_hardened(state, profile, diameter: str) -> bool`: the live kind when parsed (hardened or tungsten), else the profile mark.

Parsing rule (Studio's format, `docs/k-on-printer-spike.md`): `H` + flow letter + two material digits, optional `-<diameter>`. Flow `S`/`A`/`X` standard, `H`/`E` high-flow, `U` tpu-high-flow. Material `00` stainless, `01` hardened, `05` tungsten. Also accept the old strings `hardened_steel`, `stainless_steel`. Anything else: None.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("text,expected", [
    ("HS01", NozzleKind("hardened", "standard")),
    ("HS01-0.4", NozzleKind("hardened", "standard")),
    ("HH00-0.6", NozzleKind("stainless", "high-flow")),
    ("HS05", NozzleKind("tungsten", "standard")),
    ("hardened_steel", NozzleKind("hardened", "standard")),
    ("N/A", None), ("", None), (None, None), ("HZ99", None), ("HS", None),
])
def test_parse_nozzle_type(text, expected): ...

def test_fixture_report_has_kind_cali_and_humidity():
    state = apply_report(PrinterState(), load_fixture("pushall_idle"))
    assert state.nozzle_kind == NozzleKind("hardened", "standard")
    assert [t.cali_idx for t in state.trays if t.ams == 0][:3] == [7, -1, -1]
    assert state.dryers[0].humidity_pct == 13.0

def test_nozzle_hardened_falls_back_to_profile():
    assert nozzle_hardened(state_with(kind=None), p2s_profile, "0.4") is True
    assert nozzle_hardened(state_with(kind=None), p2s_profile, "0.2") is False
    assert nozzle_hardened(state_with(kind=NozzleKind("stainless", "standard")), p2s_profile, "0.4") is False
```

- [ ] **Step 2: Run** the state and profile tests. Expected: FAIL.
- [ ] **Step 3: Implement.** Read `print.nozzle_type`, else `device.nozzle.info[id 0].type`. Partial reports keep the previous values, as the other fields do.
- [ ] **Step 4: Run** tests. Expected: PASS. Also `uv run pytest tests/printer -q` stays green.
- [ ] **Step 5: Commit** `Printer state: nozzle type, the tray's calibration index, AMS humidity`

### Task 3: Material checks

**Files:**
- Create: `src/bambu_mcp/material_checks.py`
- Modify: `src/bambu_mcp/config.py` (`ams_humidity_warn_pct: float = 40.0`, `effect_warn_factor: float = 0.85`, both in `config.example.toml`)
- Test: `tests/test_material_checks.py`

**Interfaces:**
- Consumes: `effect_of` (Task 1), `nozzle_hardened`, `Tray.cali_idx`, `humidity_pct` (Task 2), `service.dry_due_days` (move it into this module and re-export from `service` so existing imports keep working).
- Produces:
  - `abrasive_problem(effect: Effect, diameter: str, hardened: bool) -> str | None`: Russian reason or None.
  - `strength_note(spool: Spool, effect: Effect, source: str, *, goal: str, loads: bool, stronger: Spool | None, warn_factor: float) -> str | None`.
  - `stronger_spool(spool: Spool, candidates: Sequence[tuple[Spool, Effect]], grams: float, warn_factor: float) -> Spool | None`: an active spool of the same material (case-insensitive), factor >= `warn_factor` and higher than the chosen one's, `remaining_g` >= grams (unknown remaining counts as enough), the highest factor first, then the most remaining.
  - `drying_note(spool: Spool, line: Line | None, settings: Settings, today: date, humidity_pct: float | None) -> str | None`.
  - `printer_k_note(cali_idx: int | None, preset_k: float | None) -> str | None`.

Texts (exact, Russian):
- abrasive on 0.2: `⛔ Катушка №{id} ({label}) абразивная: сопло 0.2 мм забьётся и сотрётся. Нужно закалённое сопло 0.4 или больше.`
- abrasive on a non-hardened nozzle: `⛔ Катушка №{id} ({label}) абразивная, а сопло {d} мм не закалённое: сотрёт его.`
- strength: `⚠️ Катушка №{id}: {label}, прочность между слоями около {pct} % от обычного {material} (оценка).` plus, when `stronger`: ` Прочнее: катушка №{s.id} {s.color_name}.` Shown only when `goal == "strength"` or `loads`, and factor < `warn_factor`.
- drying, never dried: `⚠️ Катушка №{id} {material} ни разу не сушилась, а она впитывает влагу. Сушка {dry_c} °C {dry_h} ч.` (temperature and hours from `materials.dry_settings` for the line, omitted when unknown).
- drying, overdue: `⚠️ Катушка №{id} {material} сушилась {days} дн. назад, норма {limit} дн.`
- humidity (appended to either drying line, or alone for a hygroscopic spool that is not overdue): ` В AMS влажность {pct} %.` / `⚠️ В AMS влажность {pct} %, катушка №{id} {material} впитывает влагу.` when `humidity_pct > ams_humidity_warn_pct`.
- printer K: `Принтер держит для слота свою калибровку K #{idx}` + (`, пресет тоже задаёт K {k}: в печати будет K из пресета.` when `preset_k` is set, else `.`). Shown only when `cali_idx >= 0`. Mark the precedence claim in a code comment as "to be confirmed by spike part B" and drop it if part B says otherwise.

- [ ] **Step 1: Write the failing tests** (one per text above, plus):

```python
def test_strength_note_silent_for_plain_or_other_goals():
    assert strength_note(spool, EFFECTS["silk"], "line", goal="balanced", loads=False, stronger=None, warn_factor=0.85) is None
    assert strength_note(spool, EFFECTS["plain"], "default", goal="strength", loads=True, stronger=None, warn_factor=0.85) is None

def test_stronger_spool_same_material_enough_left():
    # silk PLA chosen, candidates: plain PLA with 40 g left, plain PLA with 500 g, plain PETG
    assert stronger_spool(silk_pla, cands, grams=60, warn_factor=0.85).id == plain_pla_500.id

def test_drying_bad_date_is_unknown():
    assert "ни разу" in drying_note(spool_with(last_dried_on="2027-13-01"), petg_line, settings, today, None)
    assert drying_note(spool_with(last_dried_on="2099-01-01"), petg_line, settings, today, None) is not None

def test_abrasive_texts():
    assert abrasive_problem(EFFECTS["cf"], "0.2", hardened=True).startswith("⛔")
    assert "не закалённое" in abrasive_problem(EFFECTS["glow"], "0.4", hardened=False)
    assert abrasive_problem(EFFECTS["cf"], "0.4", hardened=True) is None
    assert abrasive_problem(EFFECTS["silk"], "0.2", hardened=False) is None
```

- [ ] **Step 2: Run** `uv run pytest tests/test_material_checks.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions. Bad or future `last_dried_on`: treated as unknown (the future case: a typo, warn as never dried). Percent rounds to whole numbers.
- [ ] **Step 4: Run** the new tests and `tests/test_service.py -k dry`. Expected: PASS.
- [ ] **Step 5: Commit** `Material checks: weak effect for strong parts, abrasive nozzle, drying and AMS humidity`

### Task 4: Slot pick skips an abrasive spool the nozzle cannot take

**Files:**
- Modify: `src/bambu_mcp/proposal.py` (`pick_slot`, `pick_slots`, `usable_slots` gain `refused: Mapping[tuple[int, int], str] = {}`), `src/bambu_mcp/service.py` (builds `refused` from the spools, `effect_of`, `nozzle_hardened`)
- Test: `tests/test_proposal.py`, `tests/test_service.py`

**Interfaces:**
- Consumes: `abrasive_problem` (Task 3).
- Produces: `refused` {(ams, slot): reason}. An automatic pick never takes a refused slot when another slot fits. When only refused slots fit, the pick takes none of them and the warning is the reason. A `forced` refused slot is kept, `SlotChoice.warning` carries the reason. `usable_slots` keeps refused slots (the owner may choose them) with `UsableSlot.refused: str | None` so the tab and buttons can mark them.

- [ ] **Step 1: Write the failing tests**

```python
def test_pick_slot_skips_refused_for_plain_one():
    choice = pick_slot(trays, spools, "PLA", None, refused={(0, 0): "⛔ ..."})
    assert (choice.ams, choice.slot) == (0, 1)

def test_pick_slot_only_refused_left():
    choice = pick_slot(one_cf_tray, spools, "PLA", None, refused={(0, 0): "⛔ причина"})
    assert choice.ams is None and choice.warning == "⛔ причина"

def test_forced_refused_slot_kept_with_reason():
    choice = pick_slot(trays, spools, "PLA", None, forced=(0, 0), refused={(0, 0): "⛔ причина"})
    assert (choice.ams, choice.slot) == (0, 0) and "⛔ причина" in choice.warning

def test_multi_colour_one_refused_does_not_refuse_others(): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_proposal.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Default `refused={}` keeps every existing caller unchanged.
- [ ] **Step 4: Run** `uv run pytest tests/test_proposal.py tests/test_service.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `Slot pick passes over an abrasive spool the nozzle can't take, the owner can still force it`

### Task 5: Proposal lines and the `loads` hint

**Files:**
- Modify: `src/bambu_mcp/manifest.py` (`HINT_VALIDATORS["loads"]`: bool), `src/bambu_mcp/service.py` (`_proposal` appends `_material_lines(plan)` after `_preset_warning`), `src/bambu_mcp/messages.py` only if a helper is needed there
- Test: `tests/test_manifest.py`, `tests/test_service.py`

**Interfaces:**
- Consumes: Task 3 functions, `plan.spool`, `plan.spools_by_filament`, `plan.resolutions` (preset K: `values["pressure_advance"]` of the resolution), `plan.goal[0]`, `job_hints(plan.manifest).get("loads")`, printer state trays and dryers.
- Produces: `_material_lines(plan: SlicePlan, state, catalogue, settings, today: date) -> list[str]` in `service.py`. Order per spool: abrasive (only for a forced slot, Task 4 already put it in the warning: do not repeat), strength, drying, printer K. Multi-colour: each line prefixed `Цвет {index}: `.

- [ ] **Step 1: Write the failing tests**

```python
def test_manifest_accepts_loads_hint():
    assert parse_manifest(part_with(hints={"loads": True})).plates[0].hints["loads"] is True
    with pytest.raises(ManifestError, match="loads"):
        parse_manifest(part_with(hints={"loads": "yes"}))

async def test_proposal_warns_silk_for_strength_goal(service_with_silk_and_plain_pla):
    text = await propose(goal="strength")
    assert "шёлк, прочность между слоями около 70 %" in text and "Прочнее: катушка №" in text

async def test_proposal_warns_undried_petg(service_with_petg_never_dried):
    assert "ни разу не сушилась" in await propose()

async def test_proposal_names_printer_k_slot(service_with_cali_idx_7):
    assert "свою калибровку K #7" in await propose()

async def test_plain_dried_spool_adds_no_lines(service_plain_dried):
    assert "⚠️" not in await propose() and "⛔" not in await propose()
```

- [ ] **Step 2: Run** `uv run pytest tests/test_manifest.py tests/test_service.py -k "loads or silk or dried or cali" -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Keep the proposal under Telegram's caption limit: the lines go through the existing `_caption_len` trimming path, material lines are kept before tips.
- [ ] **Step 4: Run** the full suite `uv run pytest -q` and `uv run ruff check`. Expected: PASS, no new ruff findings.
- [ ] **Step 5: Commit** `Proposal: material lines for strength, abrasive, drying and the printer's own K`

### Task 6: PR A docs and changelog

**Files:**
- Create: `changes/feat-quality-stage2-material-checks.md`, `docs/print-quality-stage2-check.md` (owner's live checks in Russian: a silk spool with «Прочно» shows the line, forcing a CF slot on 0.4 hardened is fine, the drying line for spool 1 or 2)
- Modify: `docs/roadmap.md` (stage 2 row: plan path, status), `docs/part-compiler.md` only if it lists proposal lines

- [ ] **Step 1:** Write the fragment (`### Added`: effect, material lines, nozzle type and K slot in status, `loads` hint) and the check list.
- [ ] **Step 2: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 3: Commit** `Stage 2 material checks: changelog fragment, owner checks, roadmap`

### Task 7: Unlinked spools report

**Files:**
- Create: `src/bambu_mcp/spool_links.py`
- Modify: `src/bambu_mcp/mcp_server.py` (tool `spool_links`, READ)
- Test: `tests/test_spool_links.py`, `tests/test_mcp_server.py`

**Interfaces:**
- Produces: `link_candidates(spool: Spool, catalogue: Catalogue, limit: int = 3) -> list[tuple[Line, list[str]]]` (line and the reasons it matched, English words: `brand`, `material`, `tray_info_idx`, `name word '<w>'`). Ranking: brand match (case-insensitive) and material match are required, then `tray_info_idx` equal, then words of `color_name` matching tags (`шёлк`/`silk` -> silk, `мат` -> matte), then `researched` lines first, then id. Tool `spool_links() -> {"unlinked": [{"spool": {...}, "candidates": [{"line_id", "name", "why"}]}], "linked": <count>}` over active spools with `line_id` None.
- The tool never links. Its description says: show the owner, link with `update_spool(spool_id, line_id=...)` only after the owner confirms. A brand with no catalogue line (e.g. "555") returns no candidates and a hint to create a local line with `add_catalogue_line`.

- [ ] **Step 1: Write the failing tests**

```python
def test_candidates_need_brand_and_material():
    assert all(l.brand.lower() == "elegoo" and l.material == "PLA" for l, _ in link_candidates(elegoo_grey_pla, cat))

def test_unknown_brand_has_no_candidates():
    assert link_candidates(spool(brand="555", material="PETG"), cat) == []

async def test_spool_links_tool_lists_only_unlinked_active(): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_spool_links.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** tests. Expected: PASS.
- [ ] **Step 5: Commit** `spool_links: unlinked spools with candidate catalogue lines, the owner confirms`

### Task 8: Recording a Studio wizard result

**Files:**
- Modify: `src/bambu_mcp/mcp_server.py` (tool `record_wizard`, WRITE, reuses `checked_calibration`)
- Create: `docs/studio-wizards-guide.md` (Russian: flow ratio passes 1 and 2, max volumetric speed, flow dynamics on the printer, what to type back in Telegram, which plate and process, one spool at a time)
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- Produces: `record_wizard(spool_id: int, flow_ratio: float | None = None, max_volumetric_speed: float | None = None, pressure_advance: float | None = None, scope: str = "line", nozzle_diameter: str | None = None, measured_on: str | None = None, notes: str | None = None) -> dict`. Line from the spool (unlinked spool: refused, the error says to link first and names `spool_links`). Scope key from the spool (`colour` -> `colour_slug`, refused when the spool has none, `batch` -> `batch`, `spool` -> id). Nozzle from the argument, else the printer's reported diameter. Values map to `filament_flow_ratio`, `filament_max_volumetric_speed`, `pressure_advance`. `test` text: `"Studio wizard: " + ", ".join(names)` with names `flow ratio`, `max volumetric speed`, `flow dynamics`. At least one value. Returns the stored record and the spool's new `calibration_resolve` preset name.

- [ ] **Step 1: Write the failing tests**

```python
async def test_record_wizard_flow_ratio_line_scope(): # stored with line_id of the spool, test text, values
async def test_record_wizard_refuses_unlinked_spool(): # ToolError mentions spool_links
async def test_record_wizard_colour_scope_needs_slug(): ...
async def test_record_wizard_out_of_range_refused(): # flow_ratio 1.5 -> registry error names filament_flow_ratio
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** and write the guide.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `record_wizard: Studio flow ratio, max volumetric speed and flow dynamics as calibrations, with a guide`

### Task 9: PR B docs

**Files:**
- Create: `changes/feat-quality-stage2-tooling.md`
- Include: `docs/k-on-printer-spike.md`, `spike/k_probe.py`, this plan
- Modify: `docs/roadmap.md` (KB stage 3 row: spike part A done, part B owner step)

- [ ] **Step 1:** Fragment (`### Added`: `spool_links`, `record_wizard`, the wizard guide, K spike report).
- [ ] **Step 2: Run** `uv run pytest -q && uv run ruff check`. Expected: PASS.
- [ ] **Step 3: Commit** `Stage 2 tooling: changelog fragment, K spike report, roadmap`

---

## Owner's manual steps (after merge and deploy)

1. **Spool links**: read the `spool_links` report, confirm or correct each line (spools 3, 9, 10 today). For "555" PETG: create a local line or retire the spool (10 g left).
2. **K probe** (part B): with the printer idle, approve one run of `spike/k_probe.py`, and during it select another K record for one AMS slot in Studio's Device tab and back.
3. **Wizards**: per line in use, run Studio's flow ratio (passes 1 and 2) and max volumetric speed, then say the numbers in Telegram (`record_wizard`).
4. **Effects**: confirm the effect set on the lines in the TOML, tell which owned spools are glow, CF, wood or glitter if their line does not say it.
5. **Fits**: KB 5B runs (owner prints the fit coupons there).

## Follow-ups (not this plan)

- KB stage 3 proper: table read and K import by command, then select and write, after part B and the owner's approval of widening the link's allow list.
- Stage 5: measured layer-strength factor per colour or spool replaces the estimate.
