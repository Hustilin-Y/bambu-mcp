# Print tab UX, step 4 (start confirmation and feedback) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before a start the owner sees a checklist with a fresh frame of the bed, the camera refreshes itself while printing, and every button shows its own pending state instead of the whole tab freezing.

**Architecture:** bambu-service adds the checklist's facts to each pending start confirmation in the snapshot. The router takes a camera frame for each new start confirmation and, while printing or paused, once a minute while the page is open. The tab draws the confirmation as a checklist and replaces its global `busy` with per-action pending states.

**Tech Stack:** Python (service, router), plain ES module, pytest, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.6 (AC5.8, AC5.9).

## Global Constraints

- Worktree `E:\Projects\wt-bambu-ux`, branch `feat/print-tab-ux-4` off main 3e6d7b1. One PR.
- A start stays the owner's press on the service's own button. The checklist only shows facts. The press still goes through `confirm` and `press_from_app`.
- The Telegram message stays as it is (owner, 2026-11-29: the frame is in the tab only).
- Camera: one frame per start confirmation, and once a minute only while the page is open and the printer prints or pauses. A busy or failed camera is skipped quietly.
- The tab state stays under 64 KB.
- Commit, push, merge and deploy only on the owner's word in this session.
- Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. A start confirmation sent from Telegram or by the assistant before the tab was opened: it gets its frame when the tab opens, and the checklist shows its facts too.
2. Two start-like presses at once (Печать twice, Печать then the sheet's button): the second is refused in the tab, never sent.
3. The camera refused or slow (another snapshot running): no error toast loop, the old frame stays with its age.
4. The tab closed while printing: no camera traffic at all.
5. A confirmation whose job was re-sliced or deleted since: the checklist falls back to the service's text without breaking.

---

### Task 1 (service): the checklist's facts

**Files:** Modify `src/bambu_mcp/app_api.py` (`_pending`). Test `tests/test_app_api.py`.

**Interfaces:** a pending entry of kind `start` gains `facts`: `{job_id, name, plate, slot, material, color, grams, spool_grams, minutes, cost, on_server}`. They come from the confirmation's job and plate: the job's `result_json` (the plate's minutes and grams, its cost, the slot and material sliced for), the slot's spool (`remaining_g`, `color_name`), and `sliced_on_server`. A missing job or plate gives `facts: null`. No path, serial or token.

- [ ] Tests first: a confirmation of a sliced part lists every fact, a kit's plate 2 has plate 2's numbers, a deleted job gives `facts: null`, a stop confirmation has no `facts`.
- [ ] Fail, implement, `uv run pytest -q`.

### Task 2 (router): camera frames

**Files:** Modify `multiclaude/router/bambu/__init__.py`, `multiclaude/router/bambu/client.py` (nothing new expected). Test `tests/router/test_hooks.py`.

**Interfaces:**
- On a read while the page is open: for each pending `start` without a frame, fetch `/v1/camera.jpg` once and put it as the file `confirm:<message_id>`. Remembered per message id, so a refused camera is not asked again for that confirmation.
- While the snapshot's printer state is RUNNING or PAUSE and the page is open: the `camera` file refreshed when it is older than 60 s. Fetched on the read thread, never blocking the tick.
- A `FileRefused` (camera busy) or a failure: nothing put, logged once per kind, tried again at the next minute (the start frame not again).

- [ ] Tests first: a new start confirmation gets one `confirm:<id>` file, a second read does not fetch again, printing with the page open refreshes `camera` after 60 s and not before, idle does not, a closed page does not, a busy camera puts nothing and does not raise.
- [ ] Fail, implement, `uv run pytest tests/router -q`.

### Task 3 (tab): the confirmation checklist

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test `tests/tab/print.test.mjs`.

- The sheet for a start: "Печать <name>, стол N", the bed frame (`confirm:<message_id>`) with its age ("снимок 12 с назад", "Снимаю стол…" until it comes), "Слот 2 · PETG синий · нужно 28 г из 994 г", "1 ч 25 мин · 30,99 грн · без ПК", then the service's buttons: the first one primary ("Стол чистый, печатать"), the others secondary. The service's own text below, small, so nothing it says is lost.
- `facts: null` (or a stop): the service's text and buttons as before.
- Not enough filament (`grams > spool_grams`): the line in the warning colour.

- [ ] Tests first: the checklist lines from facts, the frame and its age, the fallback without facts, the low-filament warning.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 4 (tab): per-button pending state, camera tap

**Files:** Modify `print.js`. Test `tests/tab/print.test.mjs`.

- `busy` becomes a set of running action keys (`action` plus its job and plate, or the confirmation's message id). A button is disabled only while its own key runs. "Start-like" (`prepare`, `confirm`): while one runs, every other start-like button is disabled too. The pressed button shows "⏳ Готовлю…" (prepare), "⏳ …" (others) instead of its label.
- `prepare` (up to 120 s when the PC wakes): the job row shows "Готовлю печать… (будит ПК)" or "Готовлю печать…" inline until the confirmation appears or an error comes.
- A tap on the camera frame asks a new frame ("camera"), disabled while that request runs.

- [ ] Tests first: two buttons of different jobs both usable while one runs, a second prepare refused while one runs, a confirm refused while a prepare runs, the pressed button's label, the inline prepare line, a tap on the frame sends `camera`.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 5: docs, render, review

**Files:** spec 15.6 "Built" note, `docs/miniapp-ux-step4-check.md` (deploy: code, `install.sh`, `bambu-service` restart for Task 1 while nothing prints, `relay deploy`; checks AC5.8 and AC5.9).

- [ ] Render the confirmation sheet and a running print in a browser at phone size, then the final review and its fixes. Both suites green.
