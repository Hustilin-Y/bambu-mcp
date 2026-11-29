# Print tab UX, step 2 (the printer screen) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The first screen answers "what is the printer doing and what can I print next" at a glance: a hero card per printer state, slim job rows in groups, a slots strip.

**Architecture:** bambu-service adds the slot in use, the plate and HMS texts to the snapshot's `status`. The router gains a `thumbs` action that puts small pictures (job plate PNGs now, model PNGs in step 5) into a separate `thumbs` map of the tab state. `print.js` gets a hero card, grouped slim rows and a slots strip. The slicing controls move behind «Открыть» on a row, inline, until step 3 brings the detail view.

**Tech Stack:** Python (service, router), plain ES module, pytest, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.4 (AC5.4, AC5.5, AC5.10 for thumbs).

## Global Constraints

- Worktree `E:\Projects\wt-bambu-ux`, branch `feat/print-tab-ux-2` off main 418cafd. One PR.
- No new printer action. Starts stay presses on the service's buttons.
- The tab state stays under 64 KB: when over, the catalog list goes first, the snapshot's lists next, the thumbnails last.
- Thumbnails: at most 12 names per `thumbs` request, at most 60 kept, names only `plate:<job>:<plate>` in this step.
- No serial, IP, token or path in `/v1/` answers or state (PN3).
- `print.js` at most 60 KB gzip.
- Commit, push, merge and deploy only on the owner's word in this session.
- Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. Each printer state (IDLE, PREPARE, RUNNING, PAUSE, FINISH, FAILED, UNKNOWN, service down) renders a hero that makes sense, with no stale "100% · слой 31/31" on FINISH.
2. The tray report: 0..15 is slot n+1, 254 the external spool, 255 nothing. An A1 profile without AMS.
3. A disabled «Печать» always says why (printer busy with its end time, service down, a confirmation already waiting).
4. Thumbnails of jobs scrolled into view arrive once, survive a state cut, and a failed one does not loop.
5. «Открыть» on a row shows the full phase 4 flow for that job (slot, goal, slice, evaluate, variants), so nothing from phase 4 is lost before step 3.

---

### Task 1 (service): slot in use, plate and HMS texts in the snapshot

**Files:** Modify `src/bambu_mcp/printer/state.py` (`tray_now: int | None` parsed from `print.ams.tray_now`), `src/bambu_mcp/app_api.py` (status extras), `src/bambu_mcp/service.py` (`hms_text(code) -> str | None` over `_hms_texts`). Test `tests/printer/test_state.py`, `tests/test_app_api.py`.

**Interfaces:** snapshot `status` gains `slot_in_use` (an int slot number for 0..15 as n+1, `"external"` for 254, None otherwise), `plate` (`state.plate`), and each `hms` entry a `text` (the service's table text or None). The MCP `printer_status` answer stays as it is.

- [ ] Tests first: `tray_now` "3" gives slot 4, 254 gives "external", 255 and junk give None, a report without `ams` keeps the last value. The snapshot carries `slot_in_use`, `plate`, HMS `text` (a stub service with `hms_text`), and a stub without `hms_text` gives `text: None`.
- [ ] Fail, implement, `uv run pytest -q`.

### Task 2 (router): `thumbs` for job plate pictures

**Files:** Modify `multiclaude/router/bambu/__init__.py`. Test `tests/router/test_hooks.py`.

**Interfaces:** action `thumbs {names}`: `names` a comma-separated string (values come as strings) of at most 12 names matching `plate:<job>:<plate>`. For each one not kept (or kept more than a day ago) the router fetches `/v1/jobs/<job>/plates/<plate>.png`, puts it with `put_file` and stores `{name: {key, at}}` in `person.thumbs` (at most 60, oldest dropped). A refused or failed one is remembered as `{"failed": at}` for an hour so it is not asked again. State gains `thumbs`. The state cut order: catalog list, then snapshot lists, then thumbs.

- [ ] Tests first: a request with 3 names puts 3 files and the state names them, a repeat puts nothing, a 13-name request is refused, a bad name is refused before any fetch, a 404 is remembered as failed, 61 thumbs keep the newest 60, a state over 64 KB still has its thumbs after the cut.
- [ ] Fail, implement, `uv run pytest tests/router -q`.

### Task 3 (tab): the hero card

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test `tests/tab/print.test.mjs`.

**Interfaces:** `view(state).hero = {tone, word, progress, line, detail, primary, secondary, stop}`: `tone` one of `run`, `pause`, `done`, `error`, `idle`, `down`, `progress` a number 0..100 or null, `line` the time line ("ещё 52 мин, до 14:35" from `remaining_min` and the phone clock), `detail` the job and plate ("drawer-base · стол 1"), `primary`/`secondary` action ids, `stop` true when Stop is allowed.

- RUNNING: "Печатает", progress, line, layer, Pause primary, Stop as a red text button set apart.
- PREPARE: "Готовится", Stop.
- PAUSE: "На паузе" with the first HMS text or "на паузе", Продолжить primary (the control press), Stop.
- FINISH: "Готово · сними деталь со стола", no percent or layer.
- FAILED or an HMS of severity fatal/serious: "Ошибка принтера", the HMS text and the code small.
- IDLE: "Свободен", the first ready job's «🖨 Печатать <name>» as primary.
- Service down: the banner, the last state with its age.
- The camera frame (when there is one) as the card's picture, «Снимок» stays. The printer model name leaves the card (it is on the capabilities screen).

- [ ] Tests first: one test per state for word, tone, progress and the buttons, FINISH has no percent, the time line from a fixed clock, Stop is a separate red text button.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 4 (tab): job groups, slim rows, thumbnails

**Files:** Modify `print.js`. Test `tests/tab/print.test.mjs`.

- Groups: "Готово к печати" (sliced), "В работе" (new, slicing, slice_failed), "История" (the last 3 with «Вся история ▸» that shows all 12 kept).
- A row: thumbnail (the job's plate 1 picture from `state.thumbs`, a neutral placeholder otherwise), name, status chip with the job number small, "1 ч 25 мин · 28 г · 30,99 грн" (plate 1, or the sum for a kit with "N столов"), one primary button: «🖨 Печать» on a sliced job (a kit: one per plate stays inside «Открыть»), «Открыть» otherwise.
- A disabled «Печать» says why under the row: "Принтер занят до 14:35", "Сервис не отвечает", "Подтверждение уже ждёт".
- «Открыть» expands the row inline with everything phase 4 had: plates with «Превью слайсера», «🧊 3D», slot and goal, slice, evaluate, variants. Step 3 replaces this with the detail view.
- Thumbnails: rows on screen ask `thumbs` with their names (an `IntersectionObserver` when the WebView has one, else the first 12 rows), at most 12 at a time, each name asked once per page life.

- [ ] Tests first: groups and their order, the row's single primary button per status, the disabled reason texts, «Открыть» shows the flow controls and hides them again, `thumbs` asked once with the right names and never more than 12, a row shows its thumbnail when the state has it.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 5 (tab): slots strip

**Files:** Modify `print.js`. Test `tests/tab/print.test.mjs`.

- Chips in a wrapping row: swatch, material, grams ("PETG 994 г"), the colour name as the chip's title. The slot in use (`status.slot_in_use`) gets a ring and "▶" while printing or paused. Tap toggles a detail line under the strip with the full slot text.
- An A1 without AMS: one chip "Внешняя".

- [ ] Tests first: chip text, the in-use mark only while RUNNING or PAUSE, the external chip.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 6: docs, render check, final review

**Files:** spec 15.4 "Built" note, `docs/miniapp-ux-step2-check.md` (deploy: code, `install.sh`, `bambu-service` restart for Task 1, `relay deploy`; checks per printer state).

- [ ] Render the states RUNNING, FINISH, IDLE and an error in a browser with the shell's CSS, dark theme, phone size. Then the final review and its fixes. Both suites green.
