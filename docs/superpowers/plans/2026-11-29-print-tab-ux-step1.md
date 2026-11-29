# Print tab UX, step 1 (quick wins) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The tab stops looking broken: no "null" text, clean numbers, visible cards in the dark theme, 44 px targets, Russian statuses, the 3D viewer opens in view on plate 1 and fits the screen, and the plate PNG no longer impersonates 3D.

**Architecture:** Front-end only: `print.js` and `viewer.js` in `multiclaude/addon/relay-public/`, with their node tests. No service, router or shell change in this step.

**Tech Stack:** plain ES modules, WebGL 1, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.3 (and 15.8 AC5.1 to AC5.3, AC5.11).

## Global Constraints

- Worktree `E:\Projects\wt-bambu-ux`, branch `feat/print-tab-ux` off main 6add4a4. One PR for this step.
- No change to what the tab can do: same actions, same requests, values still strings.
- `print.js` at most 60 KB and `viewer.js` at most 20 KB gzip (PN4).
- Commit, push, merge and deploy only on the owner's word in this session.
- Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. A real DOM: `replaceChildren` and `append` stringify `null`, the shell's `el()` drops it. Every call site passes no null.
2. Minutes as floats (85.13), money with many decimals (30.987), grams as floats, in plate rows, variants, history and the hero line.
3. A portrait canvas (323 × 487) and a landscape one: the whole plate 1 fits both ways.
4. A kit: opens on plate 1, "Все столы" still reachable. A single part (no plates): opens on everything.
5. The dark theme where `bg_color` equals `section_bg_color`: cards and the canvas frame stay visible.

---

### Task 1: no "null", clean numbers

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test `tests/tab/print.test.mjs`.

**Interfaces:** `export function minutes(m) -> string` (rounded, "1 ч 25 мин", "45 мин", "" for null), `export function money(value, symbol) -> string` ("30,99 грн", whole numbers without decimals, "" for null), `export function grams(value) -> string` ("28 г"). A no-break space (`\u00a0`) between number and unit. Every `replaceChildren` and `append` call goes through children with nulls dropped.

- [ ] Tests first: the fake `el` of the tests gains a real-DOM mode where `replaceChildren` and `append` keep `null` as the text "null" (as browsers do), and a test mounts every state (loading, idle, printing, paused, sliced job, opened model with and without an error) and asserts no node is the text "null". Format tests: `minutes(85.13)` is "1 ч 25 мин", `minutes(45.6)` "46 мин", `money(30.987, "грн")` "30,99 грн", `money(9, "грн")` "9 грн", `grams(18.04)` "18 г".
- [ ] Run, watch them fail, implement, `node --test tests/tab/`.

### Task 2: theme, frames and touch targets

**Files:** Modify `print.js` (its style block and slot rendering). Test `tests/tab/print.test.mjs`.

- The tab's root element gets class `pt-root` with `background: var(--bg)` and the page padding, so cards (`--card`) stand out from it in both themes.
- The canvas gets `border: 1px solid var(--separator)` and `background: var(--bg)`.
- `.pt-button`, `.pt-model`, `.pt-select` and list rows: `min-height: 44px`.
- Slot swatches 20 px with a 1 px ring (`box-shadow: 0 0 0 1px var(--separator)`), and the slot line names the spool's colour (`color_name`, already in the snapshot): "Слот 2: PETG синий · 994 г".

- [ ] Tests first: the style text contains `min-height: 44px` for each of those classes and the root and canvas rules, a slot with a spool shows its colour name.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 3: the viewer opens in view, on plate 1, fitted

**Files:** Modify `viewer.js` (`mount` options, the fit), `print.js` (`openModel`, `syncViewer`). Test `tests/tab/viewer.test.mjs`, `tests/tab/print.test.mjs`.

**Interfaces:** `export function fitDistance(radius, aspect, fov = 0.8) -> number`: the distance at which a sphere of `radius` fits both the vertical field `fov` and the horizontal one (`2 * atan(tan(fov / 2) * aspect)`), times a margin of 1.15. `mount(canvas, model, {bed, onLost, plate})`: starts on `plate` (default 0). The home distance follows the canvas's aspect at each draw until the owner zooms.
- `openModel` calls `viewerBox.scrollIntoView({behavior: "smooth", block: "start"})` (when the method exists) right after it shows "Загружаю модель…".
- `syncViewer` passes `plate: model.plates[0]` when the model has plates, and the plate chips mark it.

- [ ] Tests first: `fitDistance(10, 0.6)` is larger than `fitDistance(10, 1.6)`, and for both the sphere's projection stays within the frame (checked with `perspective`). A kit opens with `setPlate`-equivalent plate 1 (the viewer's mount receives `plate: 1`). `openModel` calls `scrollIntoView` once.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 4: Russian statuses and the plate picture as a thumbnail

**Files:** Modify `print.js`. Test `tests/tab/print.test.mjs`.

- Status chips: `new` Новое, `slicing` Нарезается…, `sliced` Готово к печати, `slice_failed` Не нарезалось, anything else as it comes.
- Job titles without "(j7)". The section "3D" is named "Модели".
- The plate PNG (after «🖼 Стол») renders as a 72 px thumbnail with the caption "Превью слайсера", never full width. The button reads «Превью слайсера».
- A job with `model_id` keeps «🧊 3D» next to the thumbnail. A job without one shows "3D нет: задание создано до 3D-превью".

- [ ] Tests first: each status maps, no "(j" in a job title, the section title, the picture node has class `pt-thumb` and the caption, the no-3D note for a job without `model_id`.
- [ ] Fail, implement, `node --test tests/tab/` and `uv run pytest -q` (nothing on the Python side should change), then the size budget test.

### Task 5: docs and the owner's check

**Files:** spec 15.3 "Built" note, `docs/miniapp-ux-step1-check.md` (deploy: `install.sh` then `assistant relay deploy`, no service restart; checks: the screenshot states again in the dark theme, a model opens in view and turns, a kit opens on plate 1).

- [ ] Write, run both test suites, ready for review.
