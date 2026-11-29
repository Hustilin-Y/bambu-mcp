# Print tab UX, step 5 (models grid, states, icons) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Модели page becomes a two-column grid with each model's picture, a source filter and an always-visible search. Loading, empty and failed states are drawn as such, and a small set of SVG icons replaces decorative emoji.

**Architecture:** The router's `thumbs` action learns model pictures (`model:<id>`) next to plate pictures, through the same background fetch and the same `thumbs` map. The tab draws the grid, asks pictures only for cells on screen (IntersectionObserver), and adds skeletons, empty and error states. Icons are CSS masks over inline SVG data URIs, so no markup is injected.

**Tech Stack:** Python (router), plain ES module, pytest, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.7 (AC5.10, AC5.11).

## Global Constraints

- Worktree `E:\Projects\wt-bambu-ux`, branch `feat/print-tab-ux-5` off main 92154ac. One PR.
- No bambu-service change, so no service restart. The deploy is the add-in (`install.sh`) and `relay deploy`.
- The tab state stays under 64 KB, and the thumbnails give way last (as in step 2).
- `print.js` under 60 KB gzip, `viewer.js` under 20 KB (AC5.11).
- No `innerHTML` and no markup from data: icons are CSS only.
- The spool inventory runs in another session and also edits `print.js`. Keep changes local to the models page, states and icons, so a rebase stays small.
- Commit, push, merge and deploy only on the owner's word. Prose English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. A model rebuilt since its picture was fetched: the old picture goes and a new one is asked.
2. Scrolling a long grid: each cell is asked once, at most 12 names a request, nothing for cells never seen.
3. A browser without IntersectionObserver (an old Telegram WebView): the first 12 cells are asked, the page never breaks.
4. A `models` request that fails: an error line with «Повторить», not an endless "Загружаю модели…".
5. Search and filter while pictures arrive: the field keeps focus and text (as in step 3).

---

### Task 1 (router): model pictures through `thumbs`

**Files:** Modify `multiclaude/router/bambu/__init__.py`. Test `tests/router/test_hooks.py`.

**Interfaces:** `thumbs {names}` accepts `plate:<job>:<plate>` and `model:<id>` with `<id>` matching `CATALOG_ID_RE` (`s-…` or `p-…`). A model name is fetched from `/v1/models/<id>/png`. A model's kept picture is dropped when the catalog the router last listed has a `built_at` newer than the picture's `at`.

- [ ] Tests first: a `model:` name is fetched from its PNG path and lands in `thumbs`, an odd model id is refused, a mixed request of plates and models works, a rebuilt model loses its picture.
- [ ] Fail, implement, `uv run pytest tests/router -q`.

### Task 2 (tab): the models grid

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test `tests/tab/print.test.mjs`.

- Search on top (the same kept field), then filter chips "Все · Сервер · ПК" (jobs' models count as their own source and are shown under Все only).
- A two-column grid of cells: the picture (`v.thumbs["model:<id>"]`) or a placeholder with the source icon, the name (two lines at most), a small source icon. A tap opens the model's view as today.
- Pictures are asked only for cells with `has_png` that come on screen: an IntersectionObserver per grid, names queued and sent at most 12 a request, each once per page life (asked again only after it left the state, as plate thumbnails do). Without IntersectionObserver, the first 12 cells in order.

- [ ] Tests first: cells and their order, the filter, search plus filter, a visible cell asks its picture once, 30 visible cells go in three requests, cells off screen ask nothing, the no-observer fallback, a picture shows in its cell.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 3 (tab): loading, empty and error states

**Files:** Modify `print.js`. Test `tests/tab/print.test.mjs`.

- Before the first state: three skeleton cards instead of "Загружаю…". The Модели page before its catalog: six skeleton cells.
- No jobs: "Нет заданий. Открой модель и нажми «Создать задание»" with a button that switches to Модели.
- A `models` request that answers an error: the error line and «Повторить», which asks again.
- The viewer's error keeps its existing «Повторить».

- [ ] Tests first: skeletons for each loading state, the empty jobs text and its button, the models error with a retry that sends `models`.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 4 (tab): icons

**Files:** Modify `print.js`. Test `tests/tab/print.test.mjs`.

- A small set: server, pc, job, camera, print, cube (3D), as `<span class="pt-icon pt-i-<name>" aria-hidden="true">` with a CSS mask of an inline SVG data URI and `background: currentColor`.
- They replace the decorative emoji on 📷 Снимок, 🖨 Печать and Печатать <name>, and are added to the grid's source marks. Emoji stay where they carry meaning (⏳, ⚠️, ▶ on the slot in use).

- [ ] Tests first: each icon class has a mask rule in the style, icons are `aria-hidden`, the buttons keep their Russian words.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 5: docs, render, review

**Files:** spec 15.7 "Built" note, `docs/miniapp-ux-step5-check.md` (deploy: code, `install.sh`, `relay deploy`, no service restart; checks AC5.10).

- [ ] Render the grid, the filter, skeletons, an empty jobs page and a models error in a browser at phone size in the dark theme, then the final review and its fixes. Both suites green.
