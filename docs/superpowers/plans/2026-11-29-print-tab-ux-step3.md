# Print tab UX, step 3 (detail view with 3D on top) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A job or a model opens its own view with the 3D model on top, turning with a finger, closed by Telegram's Back button. The main screen has two views, Принтер and Модели.

**Architecture:** The chat shell (multiclaude, the owner's fork) gains `api.back(handler)` for tabs, its logic in a small tested `backRouter` in `chatfeed.js`. The tab gets a view state (`printer`, `models`, `detail`), the detail view hosting the viewer and the phase 4 flow. The viewer gains a key light, a bed grid, a short spin, a gesture hint, a reset, a scroll-friendly inline mode and a full-screen mode.

**Tech Stack:** plain ES modules, WebGL 1, `node --test` in both repos.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.5 (AC5.6, AC5.7, AC5.11).

## Global Constraints

- bambu-mcp: worktree `E:\Projects\wt-bambu-ux`, branch `feat/print-tab-ux-3` off main 0ca66a6, one PR.
- multiclaude: a worktree off `origin/own/chat-addin` (ad71334), branch `own/chat-back`, a PR into `own/chat-addin`, then `own/chat-addin` merged into `live` (structure A). Nothing upstream.
- The shell change ships first. With an older shell (no `api.back`) the tab shows its own «‹ Назад».
- No new printer action. Starts stay presses on the service's buttons.
- `print.js` at most 60 KB and `viewer.js` at most 20 KB gzip.
- Commit, push, merge and deploy only on the owner's word in this session.
- Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. The Back button with the shell's own sheet open: the sheet closes first, the detail view stays.
2. Leaving the tab with a detail open, then coming back: the Back button is set again, never left pointing at a hidden tab.
3. The inline canvas on a phone: a vertical swipe on it scrolls the page, a horizontal one turns the model, a pinch zooms.
4. Full screen and back: the canvas keeps its context, the model its plate, the gestures work in both.
5. A detail of a job whose model has no preview, or a model whose preview fails: the view still offers the job's controls, and the viewer area says why with a retry.

---

### Task 1 (multiclaude): `api.back` for tabs

**Files:** Modify `relay/public/app/chatfeed.js` (export `backRouter`), `relay/public/app/chat.js` (wire it). Test `relay/test/chatfeed.test.js`.

**Interfaces:** `backRouter({show, hide}) -> {set(tab, handler), tab(current), sheet(open), press() -> boolean}`.
- `set(tab, handler)`: a handler for that tab, `null` drops it. Shown only while `tab` is the current one and no sheet is open.
- `tab(current)`: the shell switched tabs: hide unless the new tab has a handler.
- `sheet(open)`: the shell's own sheet opened or closed. While open the button belongs to the sheet.
- `press()`: the button was pressed: false while a sheet is open (the shell closes it), else calls the current tab's handler and returns true.
- `chat.js`: `api.back = (handler) => back.set(addon, handler)`, `showTab` calls `back.tab(tab)`, `openSheet`/`closeSheet` call `back.sheet(...)` instead of showing and hiding the button themselves, `backButtonClicked` closes the sheet when `press()` is false.

- [ ] Tests first: show and hide calls for each case of Review Focus 1 and 2, a handler of a hidden tab never runs, `set(tab, null)` hides.
- [ ] Fail, implement, `node --test relay/test/`, commit on `own/chat-back`.

### Task 2 (bambu-mcp): the viewer

**Files:** Modify `multiclaude/addon/relay-public/viewer.js`. Test `tests/tab/viewer.test.mjs`.

**Interfaces:** `mount(canvas, model, {bed, onLost, plate, inline = true, spin = true, onTouch})` returns `{setPlate, reset(), size() -> [x, y, z] mm of the plate shown, destroy()}`. `export function sizeOf(groups, plate) -> [x, y, z]`.
- Light: a key light from the upper left of the view plus ambient (`0.35 + 0.65 * max(dot, 0)` with a fixed direction in view space), so faces of one colour read apart.
- Bed: a faint grid every 10 mm under the plate shown, inside the bed outline.
- Spin: on mount, the yaw turns about 60 degrees over 2.5 s, ease out. None under `matchMedia("(prefers-reduced-motion: reduce)")` or after a touch.
- Inline (`inline: true`): `touch-action: pan-y`. One finger moving mostly sideways turns the yaw, mostly up or down is left to the page scroll. Two fingers pitch (vertical move), pinch zoom and pan. Not inline: `touch-action: none` and the gestures of phase 3.
- `onTouch()` is called on the first touch (the tab fades its hint).
- `reset()` goes back to the fitted home view.

- [ ] Tests first: `sizeOf` of the box fixture is [40, 20, 10], the kit's plate 2 its own size, the gesture classifier (`export function gestureOf(dx, dy, inline)`) returns `yaw` for a sideways move inline, `scroll` for a vertical one inline, `orbit` when not inline, the spin is off under reduced motion (a stub `matchMedia`).
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 3 (bambu-mcp): views and the detail view

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test `tests/tab/print.test.mjs`.

- A segmented control under the tab's top: **Принтер** (the step 2 screen) and **Модели** (search, the list with sources, what step 1 had under "Модели").
- Detail view, replacing both: a job (from its row's name or «Открыть») or a model (from the list, or «🧊 3D» on a job).
  - Top: the viewer, a square canvas at most 50vh (inline mode), the hint "Крути пальцем · щипок: зум · двойной тап: сброс" fading after the first touch, a ⟲ reset button, a ⤢ full-screen button (a fixed overlay with the canvas in non-inline mode, its own «Свернуть»).
  - Plate chips ("Стол 1", "Стол 2", "Все") and the size "120 × 80 × 15 мм".
  - A job: title with its status, the plates with «Печатать стол N», «Превью слайсера», the slot and goal, «Нарезать заново», «Подобрать варианты», the variants. A job without a model preview: "3D-превью для этого задания нет" in the viewer's place.
  - A model: its way to a print (build, create job) as in phase 4.
  - A viewer error: the reason and «Повторить».
- Back: `api.back(close)` while a detail is open, `api.back(null)` when it closes. Without `api.back`, a «‹ Назад» button at the top of the detail view.
- The step 2 rows no longer open inline: «Открыть» and the name open the detail view.

- [ ] Tests first: switching views, a row opens the job's detail with its controls, a model opens its detail, `api.back` set on open and cleared on close (and pressing it closes), the fallback button without `api.back`, the size line, the hint fades on the viewer's `onTouch`, full screen opens and closes keeping the viewer handle, the no-preview note.
- [ ] Fail, implement, `node --test tests/tab/`, and the size budgets.

### Task 4: docs, render, review

**Files:** spec 15.5 "Built" note, `docs/miniapp-ux-step3-check.md` (deploy order: the multiclaude PR merged into `own/chat-addin`, `own/chat-addin` into `live`, the server's `~/assistant` updated with `git fetch fork && git reset --keep fork/live`, then bambu-mcp with `install.sh` and `assistant relay deploy` once for both; checks AC5.6).

- [ ] Render the detail view in a browser at phone size in a dark theme (a job and a kit model), then the final review of both branches and its fixes. Both suites green.
