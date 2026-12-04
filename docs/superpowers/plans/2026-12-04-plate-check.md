# Empty-Plate Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before a print start, the service compares a fresh bed frame with a stored reference of the empty plate and states the result in the start question (Telegram, the tab's confirm sheet, the MCP `prepare_print` result), so the owner no longer has to inspect the frame by eye.

**Architecture:** A new pure module `plate_check.py` turns two JPEGs into a verdict (`empty`, `occupied`, `unsure`) with Pillow only (grayscale 160×90, ROI polygon, gain/offset light match, small shift search, per-block intensity and edge difference against a robust floor). `plate_refs.py` keeps one reference JPEG per plate type in the service data dir. `Service.prepare_print` runs the check after the pre-flight and before queueing the confirmation. The check is advisory: it never blocks, never starts anything, and any failure degrades to `unsure`. The press on the service's Telegram button stays the only way a print starts.

**Tech Stack:** Python 3.12, uv, Pillow (already a dependency, `pillow>=13`), pytest + pytest-asyncio, Preact tab with `node --test`, multiclaude router (Python).

**Spec:** the brief of 2026-12-04 from the lead session (owner's choice: option 1, reference frame compare on workshop). No separate spec file. This plan copies the brief's requirements into Global Constraints.

## Research findings (state of `dev` at 605a193)

- **Camera.** `camera.snapshot(secrets, settings, timeout_s=15, wait=True)` returns one JPEG (P2S: PyAV RTSPS, 1920×1080, 2 to 3 s, about +20 MB RSS while decoding) or None. `Service._snapshot()` wraps the injected `self._camera` and never raises. One grab at a time (`camera._busy`).
- **The Telegram start question today has no frame.** `prepare_print` (`service.py:3175`) queues `print_confirm` without `snapshot=True` and without attachments. The question ends with «Проверь, что стол чистый и пустой. Кнопка действует 10 минут.» (`messages.py:960`). The brief's "the confirmation shows a bed frame" is true only for the tab.
- **The tab's frame.** The router (`multiclaude/router/bambu/__init__.py`, `_frames_due`, `person.framed`) fetches `/v1/camera.jpg` once per pending start confirmation (again at most once a minute if lost) and keeps it as file `confirm:<message_id>`. `confirm.js:checklistOf` reads it, `frameChip` prints «Стол пуст? Снимок N с назад», `ConfirmSheet.jsx:58-60` always shows the frame.
- **Checklist facts.** `Service._start_facts` (`service.py:3414`) builds the dict the tab's checklist reads, stored in the confirmation's `payload_json` as `facts`.
- **Plate type.** `target.plate_type` (from the job's settings `curr_bed_type`, else `default_plate_type(store, profile)`) is the plate the file is sliced for and what the question names («На столе должна лежать …»). Valid names: `profile.plate_types` (P2S: Textured PEI, Cool, Engineering, High Temp, Smooth PEI). The owner has one registered plate: id 1 «Textured PEI», `Textured PEI Plate`, default.
- **Attachments.** Outbox messages of kind `job_sliced` carry files from `data_dir/attachments/<sha256(dedupe)>/` (`_attachments_dir`, `_attachments`, `_sweep_attachments`). `_drop` removes that folder only for `SLICED_KIND`.
- **Chamber light.** The report has `lights_report: [{"node": "chamber_light", "mode": "on"}]` (`tests/fixtures/p2s/pushall_idle.json:380`). `PrinterState` does not parse it yet.
- **Dependencies.** Pillow is present, numpy is not (not even in `uv.lock`). The plan uses Pillow's C-level ops only (`ImageChops`, `ImageStat`, `ImageFilter`, `Image.point`), so no new dependency and no per-pixel Python loops.
- **No camera frame fixtures** exist in `tests/fixtures` (only MQTT JSON). Tests use synthetic frames drawn with Pillow.
- **A live frame (2026-12-04, idle, light on).** The camera looks from the front, low. The bed is a trapezoid: back edge at about y 0.27 to 0.30, front edge slanting from (0.0, 0.42) on the left to (1.0, 0.83) on the right, the toolhead parked top left (x 0.22 to 0.38, y 0 to 0.22), a light bar at the back (y about 0.19), a strong specular glare with bokeh in the front right (x 0.70 to 1.0, y 0.55 to 0.82), the QR label and the front rim below the bed. The default ROI below is drawn from this frame.
- **Bed height.** The P2S moves the bed in Z, and an idle bed stays where the last end G-code left it. The same plate then appears shifted (and slightly scaled) in the frame. The algorithm searches a vertical shift and falls back to `unsure` when it is out of range.

## Global Constraints

- A start happens only by the owner's own press on the service's Telegram button. The check never starts, blocks, refuses or delays-by-design a start. Its failures (camera, decode, bug) end as `unsure`, never as an exception out of `prepare_print`.
- Owner-facing texts are Russian, with no em dash (U+2014) and no semicolon. Code, comments, docs in English.
- Verdict texts, exactly: «Стол пуст ✓ (по снимку)», «⚠️ На столе что-то есть», «Проверить стол не удалось».
- References live in the service data dir (`settings.data_dir / "plate_refs"`), never in git. Fixture frames in git are synthetic only.
- No new dependency: Pillow only. Workshop limit `MemoryMax=200M`, service RSS about 84 MB: the check decodes with `Image.draft` (JPEG DCT scaling) and works on 160×90.
- Thresholds are settings with defaults (`[plate_check]` table in `config.toml`).
- Workflow: branch `feat/plate-check` from `dev`, PR into `dev`, changelog fragment `changes/feat-plate-check.md`. Commit and push only on the owner's word (the lead commits).
- Every new MCP tool declares all four hints explicitly (use the module's `READ` / `WRITE` constants).
- Deploy: restart `bambu-service` only while the printer is idle. `install.sh` and `assistant relay deploy` because this plan changes the router and the tab (Task 6).

## Review Focus

1. **Telegram caption limit.** With a frame attached the question may be sent as a photo caption (1024 chars, not 4096). A multi-colour start with cost lines can be long. Expected: the question still arrives whole. Test in Task 5: the longest realistic question plus the verdict line stays under 1024 chars, or the frame goes as a separate file, whichever service-notify does. Check it in the owner doc.
2. **Bed at another height.** After a tall print the idle bed sits lower. Expected: `unsure` with «стол стоит не так, как на эталоне», never `occupied`. Test in Task 1 (`test_shift_beyond_search_is_unsure`).
3. **Black part on a black plate.** Intensity barely changes, edges and texture do. Expected: `occupied`. Test in Task 1 (`test_dark_part_on_dark_plate_is_occupied`, edge channel).
4. **Edits after the press.** The service edits the confirmation after a press or on expiry. With a photo attached the edit is a caption edit. Expected: «▶️ Печать началась» and the spent texts still replace the question. Owner check doc step, plus a Task 5 test that the edit path is unchanged for a row with attachments.
5. **Camera busy or slow at prepare time** (the tab's router also asks `/v1/camera.jpg` for the same confirmation). Expected: `prepare_print` waits at most `plate_check.timeout_s` (default 8 s) for the frame, then sends the question with «Проверить стол не удалось: камера не ответила». Test in Task 4.

---

## File Structure

- Create `src/bambu_mcp/plate_check.py`: pure verdict logic. `PlateCheckSettings`, `PlateVerdict`, `prepare`, `roi_mask`, `compare`, `judge`, `annotate`. No I/O, no service imports.
- Create `src/bambu_mcp/plate_refs.py`: reference storage per plate type (atomic write, one previous copy kept).
- Modify `src/bambu_mcp/config.py`: `Settings.plate_check: PlateCheckSettings`, parsed from `[plate_check]`.
- Modify `src/bambu_mcp/printer/state.py`: `PrinterState.chamber_light: bool | None`.
- Modify `src/bambu_mcp/messages.py`: `render_plate_verdict`, `render_start_confirmation(..., plate=...)` keyword `plate_verdict`.
- Modify `src/bambu_mcp/service.py`: `check_plate`, `remember_empty_plate`, `prepare_print` wiring, attachments for `print_confirm`, `PrepareResult.plate`.
- Modify `src/bambu_mcp/mcp_server.py`: tools `remember_empty_plate`, `check_plate`, `prepare_print` result key `plate`.
- Modify `src/bambu_mcp/app_api.py`: `POST /v1/plate-reference`.
- Modify `multiclaude/router/bambu/__init__.py`: POST action `plateref`.
- Modify `multiclaude/addon/tab/src/confirm.js`, `ConfirmSheet.jsx`: verdict chip, frame on tap, «Стол пуст, запомнить».
- Modify `config.example.toml`: commented `[plate_check]` block.
- Tests: `tests/test_plate_check.py`, `tests/test_plate_refs.py`, `tests/test_config.py`, `tests/printer/` state test, `tests/test_messages.py`, `tests/test_service.py`, `tests/test_mcp_server.py`, `tests/test_app_api.py`, `tests/router/test_hooks.py`, `tests/tab/confirm.test.mjs`, helper `tests/plate_frames.py`.
- Docs: `changes/feat-plate-check.md`, `docs/plate-check-check.md`, `docs/roadmap.md` row.

---

### Task 1: The verdict (`plate_check.py`)

**Files:**
- Create: `src/bambu_mcp/plate_check.py`
- Create: `tests/plate_frames.py` (synthetic frame factory, test helper)
- Test: `tests/test_plate_check.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class PlateCheckSettings`: `enabled: bool = True`, `empty_max: float = 12.0`, `occupied_min: float = 25.0`, `floor_max: float = 20.0`, `dark_mean: float = 25.0`, `gain_min: float = 0.5`, `gain_max: float = 2.0`, `timeout_s: float = 8.0`, `roi: tuple[tuple[float, float], ...] = DEFAULT_ROI`.
  - `DEFAULT_ROI = ((0.03, 0.44), (0.15, 0.33), (0.30, 0.29), (0.70, 0.28), (0.88, 0.31), (0.97, 0.42), (0.97, 0.78), (0.50, 0.64), (0.10, 0.50))`, normalised (x, y) of the frame, clockwise.
  - `Status = Literal["empty", "occupied", "unsure"]`, `Reason = Literal["no_reference", "camera", "dark", "light_off", "light", "mismatch", "shifted", "doubt", "error"]`.
  - `@dataclass(frozen=True) class PlateVerdict`: `status: Status`, `reason: Reason | None`, `score: float | None` (max block excess), `floor: float | None`, `shift: tuple[int, int] | None`, `blocks: tuple[tuple[int, int], ...] = ()` (column, row of hit blocks), `reference_at: float | None = None`. Method `to_dict() -> dict[str, Any]` (scores rounded to 0.1, blocks as lists).
  - `prepare(jpeg: bytes) -> Image.Image`: mode `L`, size 160×90. Raises `PlateCheckError` on bytes Pillow cannot read.
  - `roi_mask(roi: Sequence[tuple[float, float]], size: tuple[int, int] = WORK_SIZE) -> Image.Image`: mode `L`, 255 inside.
  - `compare(reference: Image.Image, current: Image.Image, cfg: PlateCheckSettings) -> PlateVerdict`.
  - `judge(current: bytes | None, reference: bytes | None, cfg: PlateCheckSettings, *, reference_at: float | None = None, light_on: bool | None = None) -> PlateVerdict`. Never raises.
  - `annotate(jpeg: bytes, verdict: PlateVerdict, cfg: PlateCheckSettings) -> bytes`: the frame with the ROI outlined and hit blocks boxed, JPEG, at most 960 px wide.
  - `class PlateCheckError(Exception)`.

**The algorithm (exact):**

Constants in the module (not settings): `WORK_SIZE = (160, 90)`, `BLOCK = 10` (16×9 blocks), `BLOCK_COVER = 0.6`, `MIN_BLOCKS = 40`, `SHIFT_X = 4`, `SHIFT_Y = 8`, `GLARE = 235`.

1. `judge` order of early exits: `reference is None` → `unsure/no_reference`. `current is None` → `unsure/camera`. `light_on is False` → `unsure/light_off`. Decode errors of either → `unsure/error`. Any other exception inside → log at `exception` and `unsure/error`.
2. `prepare`: `im = Image.open(BytesIO(jpeg))`, `im.draft("L", (320, 180))`, `im = im.convert("L").resize(WORK_SIZE, Image.Resampling.BOX)`. Keep this unblurred copy for the dark test, then `im.filter(ImageFilter.BoxBlur(1))` for everything else (tames the PEI texture and JPEG noise).
3. **Dark:** mean of the unblurred current frame inside the ROI `< dark_mean` (25 of 255) → `unsure/dark`. The same test on the reference → `unsure/error` (a bad reference, `remember_empty_plate` refuses one anyway).
4. **Mask:** `mask = roi_mask(cfg.roi)` minus glare: pixels `>= GLARE` in either blurred image, grown by `ImageFilter.MaxFilter(3)`, are excluded (the front-right specular highlight moves with the light).
5. **Light match:** with `ImageStat.Stat(img, mask)`, `μr, σr` of the reference and `μc, σc` of the current. `gain = σr / max(σc, 1)`. Outside `[gain_min, gain_max]` → `unsure/light`. Else map the current frame through a 256-entry LUT `v → clamp(round((v - μc) * gain + μr), 0, 255)` with `Image.point`.
6. **Shift search:** for `dy` in `-8..8` and `dx` in `-4..4` (153 pairs), crop the overlapping windows of reference and shifted current (and the mask), residual = masked mean of `ImageChops.difference`. Keep the smallest. If the best `|dy| == SHIFT_Y` or `|dx| == SHIFT_X` (the optimum is at the edge of the search) → `unsure/shifted`. All later steps use the aligned crops.
7. **Difference image:** `Di = |R - C|`, `De = |FIND_EDGES(R) - FIND_EDGES(C)|`, `D = ImageChops.add(Di, De, scale=2.0)` (mean of both: intensity catches a light part on a dark plate, edges catch a dark part on a dark plate).
8. **Blocks:** for each 10×10 block of the aligned window, its mask coverage = mean of the mask crop / 255. Blocks with coverage `< 0.6` are skipped. Fewer than `MIN_BLOCKS` (40) valid blocks → `unsure/error` (ROI misconfigured). `score_b` = masked mean of `D` in the block.
9. **Floor:** `floor` = median of `score_b`. `floor > floor_max` (20) → `unsure/mismatch` (another plate, the camera moved, the bed tilted or scaled beyond the shift search, heavy light change). `excess_b = score_b - floor`.
10. **Verdict:** `hits` = blocks with `excess_b >= occupied_min` (25). `hits` not empty → `occupied` with those blocks. Else `max(excess_b) < empty_max` (12) → `empty`. Else `unsure/doubt` (the band 12 to 25).

Expected cost on workshop: decode with draft about 30 ms, the shift search about 153 × 3 C calls on 150×74 images, under 150 ms in total. Memory: a few 160×90 images.

- [ ] **Step 1: Write `tests/plate_frames.py`**

`plate(seed=0, light=1.0, offset=0, dy=0, part=None, glare=True, size=(640, 360)) -> bytes`: a dark grey trapezoid bed matching `DEFAULT_ROI` (fill 70, per-pixel texture noise ±12 from `random.Random(seed)`), a lighter back wall (150) above it, a black rim (15) below, an optional glare ellipse (250) in the front right, the whole image multiplied by `light` and shifted by `offset` and moved down by `dy` pixels, `part=(x, y, w, h, gray)` a rectangle in normalised coordinates drawn on the bed. Returned as JPEG quality 85. Deterministic.

- [ ] **Step 2: Write the failing tests** in `tests/test_plate_check.py`

```python
CFG = PlateCheckSettings()

def test_same_empty_plate_is_empty():
    v = judge(plate(seed=1), plate(seed=2), CFG)
    assert v.status == "empty" and v.reason is None and v.score < CFG.empty_max

def test_part_on_plate_is_occupied():
    v = judge(plate(seed=1, part=(0.45, 0.40, 0.08, 0.10, 200)), plate(seed=2), CFG)
    assert v.status == "occupied" and v.blocks

def test_dark_part_on_dark_plate_is_occupied():
    v = judge(plate(seed=1, part=(0.45, 0.40, 0.08, 0.10, 40)), plate(seed=2), CFG)
    assert v.status == "occupied"

def test_dimmer_light_still_empty():
    v = judge(plate(seed=1, light=0.7), plate(seed=2), CFG)
    assert v.status == "empty"

def test_glare_change_alone_is_not_occupied():
    v = judge(plate(seed=1, glare=False), plate(seed=2, glare=True), CFG)
    assert v.status != "occupied"

def test_small_bed_shift_is_absorbed():
    v = judge(plate(seed=1, dy=8), plate(seed=2), CFG)   # 8 px of 360 = 2 px at 160x90
    assert v.status == "empty" and v.shift is not None

def test_shift_beyond_search_is_unsure():
    v = judge(plate(seed=1, dy=60), plate(seed=2), CFG)
    assert (v.status, v.reason) in {("unsure", "shifted"), ("unsure", "mismatch")}

def test_no_reference_is_unsure():
    assert judge(plate(), None, CFG).reason == "no_reference"

def test_no_frame_is_unsure():
    assert judge(None, plate(), CFG).reason == "camera"

def test_too_dark_is_unsure():
    assert judge(plate(light=0.2), plate(), CFG).reason == "dark"

def test_light_off_is_unsure():
    assert judge(plate(), plate(), CFG, light_on=False).reason == "light_off"

def test_garbage_bytes_are_unsure_not_raised():
    assert judge(b"not a jpeg", plate(), CFG) == PlateVerdict("unsure", "error", None, None, None)

def test_extreme_light_is_unsure():
    assert judge(plate(light=0.35, offset=60), plate(), CFG).reason in {"light", "mismatch"}

def test_doubt_band_is_unsure():
    cfg = replace(CFG, empty_max=0.1, occupied_min=500)
    assert judge(plate(seed=1), plate(seed=2), cfg).reason == "doubt"

def test_thresholds_move_the_verdict():
    strict = replace(CFG, occupied_min=1.0)
    assert judge(plate(seed=1), plate(seed=2), strict).status == "occupied"

def test_to_dict_is_json_safe():
    json.dumps(judge(plate(seed=1), plate(seed=2), CFG).to_dict())

def test_annotate_returns_jpeg():
    v = judge(plate(part=(0.45, 0.40, 0.08, 0.10, 200)), plate(), CFG)
    assert annotate(plate(), v, CFG)[:2] == b"\xff\xd8"
```

- [ ] **Step 3: Run** `uv run pytest tests/test_plate_check.py -q`. Expected: FAIL, `ModuleNotFoundError: bambu_mcp.plate_check`.
- [ ] **Step 4: Implement `plate_check.py`** as specified above. If a synthetic case needs a different default, change the default here and in Global Constraints, not the test, and note why in the module docstring.
- [ ] **Step 5: Run** `uv run pytest tests/test_plate_check.py -q`. Expected: all pass.
- [ ] **Step 6: Commit** (lead, on the owner's word): `feat(plate-check): verdict from a reference frame`.

### Task 2: References, settings, chamber light

**Files:**
- Create: `src/bambu_mcp/plate_refs.py`
- Modify: `src/bambu_mcp/config.py`, `config.example.toml`, `src/bambu_mcp/printer/state.py`
- Test: `tests/test_plate_refs.py`, `tests/test_config.py`, the `PrinterState` test in `tests/printer/`

**Interfaces:**
- Consumes: `PlateCheckSettings`, `prepare`, `DEFAULT_ROI` (Task 1).
- Produces:
  - `REFS_DIR = "plate_refs"`.
  - `class PlateRefs(root: Path)`: `save(plate_type: str, jpeg: bytes, now: float) -> bool` (True when it replaced one), `load(plate_type: str) -> tuple[bytes, float] | None` (bytes and `taken_at`), `entries() -> list[dict[str, Any]]` (`plate_type`, `taken_at`), `slug(plate_type: str) -> str` (static).
  - Files: `<root>/<slug>.jpg` and `<root>/<slug>.json` (`{"plate_type", "taken_at"}`). `save` writes both through a temp file and `os.replace`, first renaming the old pair to `<slug>.prev.jpg` / `.prev.json` (one previous copy for manual rollback).
  - `slug`: lower case, runs of non-alphanumerics to `-`: `"Textured PEI Plate"` → `"textured-pei-plate"`.
  - `Settings.plate_check: PlateCheckSettings` parsed from `[plate_check]` with the same keys as the dataclass. `roi` is a list of `[x, y]` pairs, 3 to 16 points, each in `0..1`. Numbers must be positive, `empty_max < occupied_min`, `gain_min < 1 < gain_max`, else `ValueError` naming the key.
  - `PrinterState.chamber_light: bool | None`: `True` when `lights_report` has `node == "chamber_light"` with `mode == "on"`, `False` for `"off"`, `None` when absent. Kept across partial reports like the other fields.

- [ ] **Step 1: Failing tests:** `test_save_load_roundtrip`, `test_save_twice_keeps_one_previous` (`.prev.jpg` equals the first bytes, `save` returns True), `test_load_missing_is_none`, `test_slug_of_textured_pei`, `test_entries_lists_types`, `test_refs_dir_is_under_data_dir` (`settings.data_dir / REFS_DIR`). Config: `test_plate_check_defaults`, `test_plate_check_overrides`, `test_plate_check_rejects_inverted_band`, `test_plate_check_rejects_roi_out_of_range`. State: `test_chamber_light_on_from_pushall` (the existing `pushall_idle.json` gives True), `test_chamber_light_off`, `test_chamber_light_missing_keeps_previous`.
- [ ] **Step 2: Run** `uv run pytest tests/test_plate_refs.py tests/test_config.py tests/printer -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `plate_refs.py`, the config table, the state field. Add a commented `[plate_check]` block with every default to `config.example.toml`.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(plate-check): references per plate type and settings`.

### Task 3: The question's verdict line (`messages.py`)

**Files:**
- Modify: `src/bambu_mcp/messages.py`
- Test: `tests/test_messages.py`

**Interfaces:**
- Consumes: `PlateVerdict` (Task 1).
- Produces: `render_plate_verdict(verdict: PlateVerdict | None, plate_type: str) -> str` and a new keyword `plate_verdict: PlateVerdict | None = None` on `render_start_confirmation`. The last line of the question becomes `render_plate_verdict(...)`. With `None` (check off) the line stays «Проверь, что стол чистый и пустой. Кнопка действует 10 минут.».

Exact texts (fixed copy):

| status / reason | line |
|---|---|
| empty | `Стол пуст ✓ (по снимку). Кнопка действует 10 минут.` |
| occupied | `⚠️ На столе что-то есть, глянь на снимок. Если стол пуст, просто нажми «Печатать». Кнопка действует 10 минут.` |
| unsure | `Проверить стол не удалось: {why}. Глянь на снимок. Кнопка действует 10 минут.` |
| unsure, camera | `Проверить стол не удалось: камера не ответила. Посмотри на стол сам. Кнопка действует 10 минут.` |

`{why}` by reason: `no_reference` «нет снимка пустого стола для {plate_type без « Plate»}», `dark` «слишком темно», `light_off` «свет в камере выключен», `light` «свет сильно другой, чем на эталоне», `mismatch` «снимок не похож на эталон», `shifted` «стол стоит не так, как на эталоне», `doubt` «результат неуверенный», `error` «ошибка проверки». The plate name goes through `md_literal`.

- [ ] **Step 1: Failing tests:** one per row of the table and per reason (parametrised), `test_no_verdict_keeps_old_line`, `test_verdict_texts_have_no_em_dash_or_semicolon` (all rendered lines), `test_question_with_verdict_fits_a_caption` (a 4-colour question with cost and three warnings plus the longest verdict line is `<= 1024` chars).
- [ ] **Step 2: Run** `uv run pytest tests/test_messages.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** If the caption test fails, report it to the lead before changing anything (Review Focus 1): the fix is a send-side choice, not a shorter text.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(plate-check): the verdict in the start question`.

### Task 4: The service (`check_plate`, `remember_empty_plate`, `prepare_print`)

**Files:**
- Modify: `src/bambu_mcp/service.py`
- Test: `tests/test_service.py`

**Interfaces:**
- Consumes: Tasks 1 to 3.
- Produces:
  - `PLATE_FRAME_NAME = "plate.jpg"`.
  - `async def check_plate(self, plate_type: str) -> tuple[PlateVerdict | None, bytes | None]`: `(None, None)` when `settings.plate_check.enabled` is False. Else the frame via `asyncio.wait_for(self._snapshot(), cfg.timeout_s)` (timeout → frame None), the reference via `PlateRefs.load`, `judge` in `asyncio.to_thread` with `light_on=self._state.chamber_light`. Never raises. Logs one info line: status, reason, score, floor, shift.
  - `class PlateRefRefused(Exception)` with Russian `lines` (like `PrintRefused`).
  - `async def remember_empty_plate(self, plate_type: str | None = None) -> dict[str, Any]`: `plate_type` default `self._default_plate_type()`, must be in `profile.plate_types`. Refuses (`PlateRefRefused`) when the state is not fresh, `gcode_state` is not in `profile.idle_states`, a start press is running (`self._start_lock.locked()`), the camera gives no frame, or the frame is dark (`judge(frame, frame, cfg).reason == "dark"`). Saves and returns `{"plate_type", "taken_at", "replaced"}`.
  - `PrepareResult.plate: dict[str, Any] | None = None` (`verdict.to_dict()`).
  - `prepare_print`: after `_fetch_and_check`, `verdict, frame = await self.check_plate(target.plate_type)`. Passes `plate_verdict=verdict` to `render_start_confirmation`, puts `facts["plate_check"] = verdict.to_dict() | {"plate_type": target.plate_type}` when `facts` exists. When `verdict.status != "empty"` and `frame` is not None, writes `frame` to `self._attachments_dir(notify_dedupe(dedupe)) / PLATE_FRAME_NAME` before the transaction (an orphan is swept by `_sweep_attachments`).
  - `send_next`: attachments are read for `print_confirm` as for `job_sliced`. `_drop`: removes the attachments folder for any row whose folder exists (not only `SLICED_KIND`).
- The check runs after the pre-flight: a refused start never touches the camera.

- [ ] **Step 1: Failing tests** (the existing fake camera and fake notifier of `tests/test_service.py`, frames from `tests/plate_frames.py`, references written with `PlateRefs` into `tmp_path`):
  - `test_prepare_empty_plate_says_empty_without_frame`: question contains «Стол пуст ✓ (по снимку)», the sent message has no files, `result.plate["status"] == "empty"`.
  - `test_prepare_part_on_plate_warns_with_frame`: «⚠️ На столе что-то есть», files `[("plate.jpg", frame)]`, start buttons present.
  - `test_prepare_without_reference_is_unsure_with_frame`: «нет снимка пустого стола», frame attached.
  - `test_prepare_camera_none_is_unsure_without_frame`: «камера не ответила».
  - `test_prepare_camera_slow_times_out` (camera sleeps past `timeout_s=0.1`): the question is sent, `unsure/camera`.
  - `test_prepare_check_exception_never_blocks` (monkeypatch `judge` to raise): the question is sent, `unsure/error`.
  - `test_prepare_check_disabled_keeps_old_line`.
  - `test_warning_does_not_change_the_press`: a press on the start button of an `occupied` question starts the print exactly as today (same gate hash path, same MQTT command).
  - `test_refused_prepare_takes_no_frame`: a blocking pre-flight leaves the camera uncalled.
  - `test_plate_frame_removed_with_the_row`: after the row is dropped the attachment folder is gone.
  - `test_facts_carry_the_verdict`.
  - `test_remember_refuses_while_printing`, `test_remember_refuses_dark_frame`, `test_remember_refuses_unknown_plate_type`, `test_remember_saves_and_replaces`.
- [ ] **Step 2: Run** `uv run pytest tests/test_service.py -q -k "plate or prepare or remember"`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: the whole suite passes.
- [ ] **Step 5: Commit:** `feat(plate-check): check the bed before a start question`.

### Task 5: MCP tools and the app API

**Files:**
- Modify: `src/bambu_mcp/mcp_server.py`, `src/bambu_mcp/app_api.py`
- Test: `tests/test_mcp_server.py`, `tests/test_app_api.py`

**Interfaces:**
- Consumes: `Service.check_plate`, `Service.remember_empty_plate`, `PlateRefRefused`, `PrepareResult.plate`, `annotate`.
- Produces:
  - Service protocol in `mcp_server.py` gains `check_plate` and `remember_empty_plate`.
  - Tool `remember_empty_plate(plate_type: str | None = None) -> dict`, annotations `WRITE` (all four hints explicit there). Docstring: take a fresh camera frame of the empty bed as the reference for `plate_type` (default plate when omitted), replacing the previous one, only while the printer is idle. `PlateRefRefused` → `ToolError` with the lines joined.
  - Tool `check_plate(plate_type: str | None = None) -> list` returning `[verdict dict, Image(annotate(...))]` (the image only when there is a frame), annotations `READ`. For tuning: it shows the ROI and the blocks that differ. Starts nothing.
  - `prepare_print` tool result gains `"plate": result.plate`.
  - `POST /v1/plate-reference` body `{"plate_type": str | null}` → 200 `{"plate_type", "taken_at", "replaced"}`, 409 `{"error": lines joined}` on `PlateRefRefused`, 400 on a non-string `plate_type`.
  - The capabilities list (tool classes) puts `remember_empty_plate` in `change`, `check_plate` in `read`.

- [ ] **Step 1: Failing tests:** `test_prepare_print_returns_plate_verdict`, `test_remember_empty_plate_tool_refused_maps_to_tool_error`, `test_check_plate_tool_returns_verdict_and_image`, `test_new_tools_declare_all_hints`, `test_plate_reference_endpoint_ok`, `test_plate_reference_endpoint_refused_409`, `test_plate_reference_endpoint_bad_body_400`, `test_plate_reference_needs_app_token` (an MCP token gets 403).
- [ ] **Step 2: Run** `uv run pytest tests/test_mcp_server.py tests/test_app_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(plate-check): MCP tools and the reference endpoint`.

### Task 6: Router and tab

**Files:**
- Modify: `multiclaude/router/bambu/__init__.py`, `multiclaude/addon/tab/src/confirm.js`, `multiclaude/addon/tab/src/ConfirmSheet.jsx`
- Test: `tests/router/test_hooks.py`, `tests/tab/confirm.test.mjs`

**Interfaces:**
- Consumes: `facts.plate_check` (`status`, `reason`, `plate_type`) from Task 4, `POST /v1/plate-reference` from Task 5.
- Produces:
  - Router: `POSTS["plateref"] = ("/v1/plate-reference", "Пустой стол запомнен. Следующая проверка сравнит с ним.")`. `_post` builds the body `{"plate_type": str}` from `values["plate_type"]` (a string of 1 to 64 chars, else «Не понял, какая пластина.»). The frame fetch per confirmation (`_frames_due`) stays as it is: the tab shows the router's own fresh frame.
  - `confirm.js`: `checklistOf` adds `verdict: {status, text, plateType} | null` from `f.plate_check` (`text`: «Стол пуст ✓ (по снимку)», «⚠️ На столе что-то есть», «Проверить стол не удалось»), and `frameOpen: verdict?.status !== "empty"`. `frameChip(verdict, age)` replaces `frameChip(age)`: the verdict text, then « · снимок N с назад» when the age is known. Without a verdict (old service) it keeps «Стол пуст? …».
  - `ConfirmSheet.jsx`: the chip is always shown. The frame is shown when `frameOpen` or after a tap on the chip (local state). When `verdict.status !== "empty"` and `verdict.plateType`, a secondary button «Стол пуст, запомнить» sends action `plateref` with `plate_type`. It never presses a confirmation button.

- [ ] **Step 1: Failing tests:** router `test_plateref_posts_plate_type`, `test_plateref_rejects_missing_plate_type`. Tab: `the verdict chip says empty and the frame starts closed`, `an occupied verdict opens the frame`, `an unsure verdict opens the frame`, `no plate_check keeps the old chip`, `the chip appends the frame age`. Update the old `frameChip` test to the new signature.
- [ ] **Step 2: Run** `uv run pytest tests/router -q` and `node --test "tests/tab/*.test.mjs"`. Expected: FAIL.
- [ ] **Step 3: Implement**, then rebuild the tab bundle the way `multiclaude/addon/README.md` says (`relay-public/print.js`).
- [ ] **Step 4: Run** both commands and `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(plate-check): verdict chip and remember button in the tab`.

### Task 7: Docs and changelog

**Files:**
- Create: `changes/feat-plate-check.md`, `docs/plate-check-check.md`
- Modify: `docs/roadmap.md`, `README.md` (tools list, if it lists tools)

- [ ] **Step 1: `changes/feat-plate-check.md`**

```markdown
### Added
- Empty-plate check before a print start: the service compares a fresh bed frame with a stored reference of the empty plate (one per plate type, in the data dir) and says the result in the Telegram start question, the tab's confirm sheet and the `prepare_print` result. Advisory only: the owner's press still starts the print.
- MCP tools `remember_empty_plate` and `check_plate`, endpoint `POST /v1/plate-reference`, tab button «Стол пуст, запомнить».
- `[plate_check]` settings: thresholds, ROI, camera timeout.

### Changed
- The start question ends with the check's verdict instead of «Проверь, что стол чистый и пустой». It carries the bed frame when the plate is not judged empty.
```

- [ ] **Step 2: `docs/plate-check-check.md`** (Russian, no em dashes or semicolons), sections:
  1. Выкатка: ветка в `dev`, `dev` в `/srv/bambu/app` (сначала бэкап). Перезапуск `bambu-service` только когда принтер свободен. Потом `/srv/bambu/app/multiclaude/install.sh` и `assistant relay deploy` один раз (роутер и вкладка изменились), ассистент должен спать.
  2. Эталоны: для каждой пластины положить её, убрать всё со стола, включить свет в камере, вызвать `remember_empty_plate` (или кнопку «Стол пуст, запомнить» во вкладке). Повторить для каждой пластины, которая есть.
  3. Пустой стол днём: «Печатать» на любом задании, в вопросе «Стол пуст ✓ (по снимку)», снимка нет. Нажать «Отмена».
  4. Деталь на столе: положить готовую деталь или крышку, вопрос показывает «⚠️ На столе что-то есть» и снимок. Нажать «Отмена».
  5. Мелочь: остаток линии очистки или кусок филамента. Записать, что сказала проверка.
  6. Вечерний свет и выключенный свет в камере: оба раза записать вердикт.
  7. Стол на другой высоте: после высокой печати, не трогая стол.
  8. После нажатия «Печатать» на вопросе со снимком сообщение меняется на «▶️ Печать началась» (подпись под снимком тоже).
  9. Ложная тревога: просто нажать «Печатать», предупреждение ничего не блокирует. Если тревога повторяется на этой пластине, записать эталон заново. Если повторяется при другом свете, вызвать `check_plate` и прислать картинку с рамками в чат, порог подстроим в `[plate_check]`.
- [ ] **Step 3: Roadmap row** under a new heading `## Print safety` (or the nearest fitting table): `| P | Empty-plate check before a start: reference frame per plate type, verdict in the question, tab and prepare_print | bambu-mcp | planned, plans/2026-12-04-plate-check.md, check docs/plate-check-check.md |`. Status moves to done in the PR that deploys it.
- [ ] **Step 4: Run** `uv run pytest -q` and `node --test "tests/tab/*.test.mjs"`. Expected: PASS. Grep the new Russian docs and texts for `—` and `;`: no hits.
- [ ] **Step 5: Commit:** `docs(plate-check): changelog, owner check, roadmap`.

## False alarms and tuning (design notes for the implementer and the owner doc)

- **Lighting:** the gain/offset match (step 5) absorbs overall brightness, the glare mask (step 4) absorbs the specular highlight, the floor (step 9) absorbs a uniform residual. A light change beyond `gain_min..gain_max` is `unsure`, never `occupied`. The chamber light off is `unsure/light_off` from the report, before any pixel.
- **Another plate of the same type:** one reference per type. A worn or differently scratched plate raises the floor: when it crosses `floor_max` the verdict is `unsure/mismatch`, not `occupied`. The owner records the reference again with the plate in use. Per-plate references (by `plates` id) are left for later (open question 3).
- **Purge line or tiny leftover:** a part of 10 mm on a 256 mm bed covers about one block. A thin purge line may land in the `doubt` band and give «Проверить стол не удалось», which is the honest answer. The owner lowers `occupied_min` to catch more or raises `empty_max` to complain less.
- **Tuning:** `check_plate` shows the boxed blocks and returns `score` and `floor`. The owner doc collects a few verdicts in real conditions, then the defaults move in `config.toml` (`[plate_check]`), followed by an idle restart.
- **Clearing a false alarm:** press «Печатать». The warning never blocks and is not asked again. A systematic false alarm is cleared by recording the reference again.

## Open questions (for the owner, through the lead)

1. Send the frame in Telegram also on «Стол пуст ✓», or only on a warning and on «не удалось» (the plan: only then)?
2. The tab shows the router's own fresh frame, not the one the verdict was made on. Switch to the judged frame (one more endpoint, a router change), or keep it?
3. One reference per plate type (as asked) or per physical plate from `plates` (two Textured PEI plates of different wear)?
4. Real frames for tests: keep them only on workshop (the plan), or commit a few downscaled ones to `tests/fixtures/plate/`?
5. A «Стол пуст, запомнить» button under the Telegram question as well, or only the tab and the MCP tool (the plan)?

## Owner's answers (2026-12-04) and deviations found while implementing

Answers: 1. no photo with «Стол пуст ✓». 2. The tab shows the frame the verdict was made on, a fresh router frame
only when that one is missing. 3. One reference per plate type. 4. Synthetic frames only in git. 5. No remember
button under the Telegram question.

Deviations from the tasks above:

- **Blocks are 8×8** (a 20×11 grid), `MIN_BLOCKS = 30`: at 10×10 the default ROI held only 40 valid blocks, too few
  once glare is masked.
- **Light match is a factor**, `gain = median(reference) / median(current)` inside the mask, not mean/spread
  matching: a bright part inflated the current frame's spread and turned an occupied plate into «light».
- **D is the larger of** the intensity and the edge difference, not their mean: the mean halved a dark part on
  the dark plate below `occupied_min`.
- **The verdict's frame for the tab:** the service keeps it in `data_dir/plate_frames/<confirmation id>.jpg`
  (swept after an hour) and serves it at `GET /v1/plate-frame/{message_id}.jpg` (no "start" in a `/v1/` path, a
  test forbids it). `facts.plate_check` carries `checked_at` and `frame`. The router asks that path first for a
  question whose facts say `frame: true`, marks the file `checked`, and falls back to `/v1/camera.jpg`.
- `PlateRefRefused` lives in `plate_refs.py` (the MCP server and the API do not import the service module).
- `check_plate(plate_type=None)` resolves the default plate in the service.
- **After the press** the photo question is edited to «⏳ Загружаю на принтер…» (service-notify keeps its
  picture on an edit), and «▶️ Печать началась» is a separate new message, as for a text question. The test pins
  that.
- **Caption limit:** service-notify sends a message with files through `sendRichMessage` (media blocks), not as a
  photo caption, so 1024 characters is not a hard limit today. The test keeps the question under 1024 anyway.
