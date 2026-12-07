# Print tab v2, step 4: «Принтер» in the Preact shell — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** «Принтер» runs in the Preact shell at parity with the legacy DOM code: the status card, the
slots with their panel, picker and drying cards, the job list, history, the start/stop confirmation, and
the job/model detail with the 3D viewer and toolpaths. Legacy keeps only the «Модели» grid (step 5).

**Architecture:** The pure view logic of `legacy-print.js` (`view()`, `heroOf`, `checklistOf`) and of
`spools.js` (`slotView`, `pickerView`, `dryView`, `stepDry`) moves into plain `.js` modules under
`multiclaude/addon/tab/src/printer/` and `src/detail/`, tested with `node --test` like `stock.js`. JSX
components stay thin. The detail view (one job or one model, viewer above) becomes a shell-level screen,
because both «Принтер» (job rows) and legacy «Модели» (grid cells) open it: legacy asks the shell through a
new `open(kind, id)` callback. The start/stop confirmation sheet becomes a shell-level component shown on
every segment. `viewer.js` and `toolpath.js` stay hand-written files in `relay-public`, loaded at runtime
by a relative dynamic import (as `legacy-print.js` is), so the bundle grows only by the UI code.

**Tech Stack:** Preact, Vite, `node --test`, pytest (router untouched, the suite must stay green).

**Spec:** `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`, Design 4 («Принтер» and «Модели»
ported later, one each) and the safety rules it repeats. Needs steps 2 and 3 (merged and deployed).

## Global Constraints

- Safety: the tab starts, resumes or stops a print only by pressing the service's own Telegram buttons
  (`confirm` with `message_id` and `index` of a `pending` entry), or by `prepare` / `stop` / `pause`
  POSTs that make the service send those buttons. No new action, no new path. Two start-like requests
  (`prepare`, a `confirm` that is not the sheet's cancel) are never in flight at once, and none starts
  while the service reports `preparing`.
- Router (`multiclaude/router/bambu/__init__.py`) unchanged. If a change turns out necessary it stays
  stdlib only and never imports `bambu_mcp`.
- Owner-facing text Russian, no em dash, no semicolon, every legacy string kept word for word unless
  this plan names the change. Code, docs, commits English.
- Bundle `print.js` under 60 KB gzip (today 19.2 KB). `viewer.js` and `toolpath.js` stay out of it.
- `relay-public/print.js` committed, equal to a fresh `npm ci && npm run build` (CI checks).
- Every colour from `--bt-*` (theme.js), every selector under `.bambu-tab`, touch targets 44 px.
- The host api is unchanged: `el`, `onState`, `request`, `toast`, `file(key)` (blob URL, rejects with
  `expired`), `file.release(key)`, `back(fn | null)`.

## Parity checklist (what «Принтер» does today)

Every row becomes a test (pure modules) or an owner check row (rendering), marked in Task 4.5.

### Page frame

- P1. No state yet: three skeleton cards, no sheet. Reduced motion: no shimmer.
- P2. `state.down`: a warning banner with the router's text above everything, the last data kept.
- P3. Service notes (`snapshot.notes[].text`) as note cards under the status card.
- P4. «Старые задания не поместились.» when `snapshot.truncated`.
- P5. «Что умеет система ▸» at the bottom: asks `capabilities`, shows a sheet: printer line (model, AMS
  `units × slots` or «без AMS, внешняя катушка», camera, storage), «Не проверено на живом принтере: …»,
  tools grouped «Смотреть», «Менять», «Опасное (нужно подтверждение)», the «Кнопки» list, «Закрыть».
  A non-JSON answer shows nothing more than its toast.
- P6. The page never shows the text `null` or `undefined` for a missing field.

### Status card (hero)

- H1. Tone and word per state: down «Нет связи с сервисом принтера» with «Данные на ЧЧ:ММ.»; a grave HMS
  (fatal or serious) outside PAUSE «Ошибка принтера» with its text and the codes small; RUNNING «Печатает»
  with percent, bar, «ещё N ч M мин, до ЧЧ:ММ»; PREPARE «Готовится»; PAUSE «На паузе» with the first HMS
  text or «принтер остановился сам» or «на паузе», plus «продолжить можно на принтере» when there is no
  control button; FAILED «Печать прервана», «сними деталь со стола, если она там»; FINISH «Готово»,
  «сними деталь со стола»; IDLE «Свободен», UNKNOWN «Нет данных».
- H2. Detail line: job name · «стол N» · «слой a/b» (only parts present).
- H3. The last camera frame on top (from `files` name `camera`), a tap asks `camera` (not twice at once,
  disabled while down). Caption «Снимок, ЧЧ:ММ».
- H4. Buttons in one equal-width row: «Пауза» (RUNNING, POST pause), «Продолжить» (PAUSE with a `control`
  pending: `confirm` index 0 of that message), «Печатать <name>» (idle or unknown, the first sliced
  non-kit job with plates, its first plate, disabled while a confirmation is open), «Снимок» (`camera`,
  hidden while down), «Стоп» apart in red (state in `printer.stoppable_states`, POST request-stop).
  Icons as CSS masks, `aria-hidden`.
- H5. A pressed button shows «⏳ …» («⏳ Готовлю…» for prepare, «⏳» alone for icon-only) until its answer,
  and the answer's text or error is a toast.

### Start and stop confirmation (sheet)

- C1. Shown when `pending` holds a `start` or `stop` entry, on every segment (Принтер, Модели, Склад, detail).
- C2. A start with `facts`: title «Печать <name>, стол N» with the plate thumbnail when the router has it,
  the bed frame (`files` `confirm:<message_id>`) or «Снимаю стол…», «снимок N с назад» / «N мин назад»,
  the slot line (slot or «Внешняя катушка» or «Слот не выбран», material colour, «нужно X г из Y г»)
  with the colour swatch and a warning look when the spool is short, «N ч M мин · cost · без ПК / разбудит
  ПК», «На столе: <plate>», then the service's text small under the buttons.
- C3. Without facts (or a stop): the service's text as is.
- C4. One button per label, the first primary, each a `confirm` press with `message_id` and `index`
  (strings). The sheet's cancel (index ≠ 0 of the open sheet) never waits for another start.
- C5. The sheet floats at the bottom of the screen with room under the content so the last rows scroll
  above it, and the room follows the sheet's height and the viewport (step 2 deferred minor).

### Slots

- S1. Section «Слоты», «Принтер не прислал слоты.» when empty.
- S2. A two-column grid of tiles: colour swatch (spool colour, else the tray's RGBA, never for an absent
  spool), «▶» on the slot in use while printing, the chip text (material and grams, «Внешняя» for an empty
  external holder, «пусто», «пусто · №N вынута» for a mapped spool the AMS no longer feels; the external
  holder is never «вынута»), «❓ » before it when the slot asks, «!» only for `low` or `dry_due`. Title
  attribute: label, material and the badge words.
- S3. A tap picks the tile (outline) or unpicks it, and closes the picker. Under the grid the picked slot's
  line: swatch, «Слот N: material colour» · grams, badge words.
- S4. Slot panel (`slotView`): in use while printing «Слот печатает сейчас» and nothing else. A question
  «❓ Вставили катушку. Это №N <title>?» with «Да, она» (puts that spool) or «Вставили катушку. Какая
  это?». «Поставить катушку» / «Другая катушка» toggles the picker. «Слот пуст» asks «Точно пуст?» on the
  first tap (4 s), sends `slot` with an empty `spool_id`. «Отправить на принтер» (`slotsend`) only when the
  slot differs, a spool is mapped and the printer is idle, else the note «Принтер не знает, что здесь» or
  ««Отправить на принтер» появится после печати». All disabled while down.
- S5. Picker: asks `view spools` on every open, «Загружаю катушки…» until it answers (never an empty
  list), the router's error with «Повторить», «На складе нет свободных катушек. Добавь на странице
  «Склад».». Rows: active spools without the one already there, free ones first with the printer's
  reported material first, then spools from other slots («из слота N», «с внешней катушки», «и» between
  places), newest first. A row: swatch, «№N title», brand · «R из N г» · where from. A tap closes the
  picker and puts the spool.
- S6. A put answering `data.tips` shows «Совет: <first tip>» under the slot while that spool stays there.
  A duplicate tap during the put keeps the tip. Emptying the slot (or another spool there) drops it.

### Drying cards

- D1. One card per AMS unit, only when the printer has `ams_drying` and the snapshot has `ams`:
  «Сушка AMS N», the word («Проверяет», «Сушит», «Остывает», «Останавливается», «Ошибка сушки», «Ошибка
  сушки: перегрев», «Не сушит», «Нет данных», «Запускаю сушку…» while starting), the line (filament ·
  temp °C · «ещё N ч M мин»), the note (printer offline, «Нет данных от принтера», «Во время печати сушка
  недоступна», the service's `why` or `ignored`).
- D2. «Сушка» opens a panel with the preset's type, temp and hours, «−5 °C», «+5 °C», «−1 ч», «+1 ч»
  within the printer's range, «Начать сушку» sends `dry` with `unit`, `temp`, `hours` as strings,
  «Отмена» closes. The panel's values survive state pushes.
- D3. «Остановить» asks «Точно остановить?» once, sends `drystop`. None while stopping. Disabled while down.

### Jobs

- J1. Sections «Готово к печати» (sliced) and «В работе» (the rest). No jobs: section «Задания», «Нет
  заданий. Открой модель и нажми «Создать задание»», «К моделям» switches the shell to «Модели».
- J2. A row: the first plate's thumbnail (or a placeholder of the same size while it loads), the name
  (a button opening the detail), «<status> · №id», numbers («N стола» for kits · time · grams · money,
  money left out when no plate has a cost), one primary button: «Печать» (sliced, not a kit, with plates:
  `prepare` first plate, disabled with the reason) or «Открыть» (opens the detail).
- J3. Status words: «Новое», «Нарезается…», «Готово к печати», «Не нарезалось», others as sent.
- J4. Reason line: while its prepare runs or the service reports it preparing «Готовлю печать…» or
  «Готовлю печать… (будит ПК)», else the print block: «Сервис не отвечает», «Подтверждение уже ждёт»,
  «Принтер на паузе», «Принтер занят до ЧЧ:ММ» / «Принтер занят». FAILED (a cancel) and FINISH let print.
- J5. Plate thumbnails: asked once per page life for sliced jobs whose first plate has a picture, at most
  12 names per `thumbs` request, a failed or refused request lets them be asked again, a name that left
  the state (old or re-sliced) is asked again.

### History

- R1. Section «История»: the last three, «Вся история ▸» shows all. Row: name, outcome («готово»,
  «ошибка», «остановлено», «идёт»), grams or «граммы неизвестны: <note>», money. Empty: «Печатей ещё не было.»

### Detail (a job from «Принтер» or a model from «Модели»)

- V1. Opens as a screen of its own scrolled to the top, Telegram's back button closes it (in full screen it
  leaves full screen first), «‹ Назад» when the host has no back button. Switching the segment closes it.
- V2. Job card: name, «status · №id», the print block reason when sliced, «печать без ПК» / «печать
  разбудит ПК», plate rows (number, «Стол N», time · grams · money, a picture icon button asking `plate`
  where the service kept a picture, a print icon button `prepare` when printable), the slicer picture
  under its row once asked. «Задания больше нет в списке.» when it left.
- V3. Flow for new / sliced / slice_failed jobs: slot select («Слот по материалу» + «Слот N: material» /
  «Внешняя: …»), goal select («Цель задания» + goals), «Нарезать» (`slice`) and «Подобрать» (`evaluate`,
  not for kits); only values the owner changed in the tab are sent (a stored goal never comes back),
  evaluation progress «Варианты a/b» with variant lines, «Выбрать» (`variant`) on unchosen good ones.
- V4. Print bar pinned at the bottom of the card: picture button and «Печатать» / «Печатать стол N» for
  the plate the viewer shows, else the first. Disabled with the block (paused, busy), enabled after a
  cancel (FAILED).
- V5. A model opened from «Модели»: its newest job's detail when it has one, else its name, source badge
  («сервер», «с ПК, синхронизировано ЧЧ:ММ», «задание»), and its way to a print: «Нет файла для печати.
  Собрать для печати можно через ассистента.», «🛠 Собрать на ПК» (`build`), «➕ Создать задание»
  (`job`), the running task «Сборка… m:ss» / «Создаю задание…», a failed one with its error and
  «Подробнее» log tail, «Задание jN создано, оно в списке заданий.». A finished build asks `models` once.
- V6. Viewer: «Загружаю модель…» while the file comes (a reopened model waits for its new file, not the
  previous one), the canvas (`viewer.mount` with bed size, plate, inline), the hint «Крути пальцем ·
  щипок: зум · двойной тап: сброс» gone on the first touch without a rebuild, «⟲» reset, «⤢» full screen
  and «Свернуть», the size «X × Y × Z мм», plate cards «Все» / «Стол N» with time for kits (a kit opens on
  its first plate), «3D-превью для этого задания нет» for a job without a model.
- V7. Viewer errors: «Модель устарела, открой её снова.», «Не удалось прочитать модель.», «Телефон
  выгрузил 3D, открой модель снова.», the router's refusal, each with «Повторить»; «Показать картинку»
  (`modelpng`) when the model has a PNG, the picture under it; a job model offers no picture.
- V8. Toolpaths: «Модель · Траектории» switch only for a sliced job with toolpaths, else «Траектории
  появятся после новой нарезки» or «Для этой нарезки траекторий нет». Траектории asks `toolpath` once
  and loads `toolpath.js` lazily. Layer slider (one rebuild per frame, the last value), «слой n из N ·
  z мм» with the G-code's own numbers, chips «Слои выше», «Поддержки», «Заполнение», «упрощено» for a
  thinned file, «Траектории стола N не построены: его G-code слишком большой.», a re-slice sends the view
  back to the model, the paths' own expired / unreadable / lost texts, Back destroys the viewer.
- V9. Pictures (camera, plates, thumbnails, PNG) load through `api.file` once per key, «Загружаю
  картинку…», «Картинка устарела, обнови.», «Картинка не загрузилась.», and are released when the state no
  longer names them.

### Not drawn today (kept that way)

- `buttons` includes `snapshot` (to Telegram) but no button draws it. The job detail's print buttons need
  `buttons.length` (the service answering), which this keeps.

## Layout (owner's choice, variant B)

The legacy page is one long scroll. The ported page splits it so the screen stays short: the status card
(H1-H5) and the page frame lines (P2 banner, P3 notes) always on top, then a quiet sub-tab row and one
group under it.

```
[ Принтер | Модели | Склад ]            shell segments (filled)
┌ status card: camera, word, %, bar ┐   always shown, Пауза / Продолжить / Печатать / Снимок / Стоп
└───────────────────────────────────┘
 Задания 3    Слоты !    История         sub-tabs (underline, not filled)
 ─────────
 group content
```

- «Задания» (default): J1-J5. The label carries the job count when there are jobs.
- «Слоты»: S1-S6, then the drying cards D1-D3 under the tiles. The label carries «!» when any slot's
  tile has it (`low` or `dry_due`) or a slot asks (`❓`), so it shows while another sub-tab is open.
- «История»: R1, P4 («Старые задания не поместились.») and P5 («Что умеет система ▸») at its end.
- The chosen sub-tab is kept in localStorage (`bambu-tab.printer-tab`, like the segment), an unknown
  value falls back to «Задания». A picked slot and an open picker reset when the sub-tab changes.
- P1 (loading): status skeleton and one skeleton card under the sub-tab row.
- No jobs (J1): «Задания» shows the empty text and «К моделям», as today.
- Texts and actions stay word for word, only their place changes.

## Deliberate changes

- «Принтер» is split into a fixed status card and three sub-tabs (Layout above) instead of one scroll.
- The confirmation sheet floats at the bottom on every segment (today it sticks on «Принтер» and floats only
  on «Склад»). One behaviour, the room under the content follows the sheet (C5).
- The capabilities sheet is the shell's modal `Sheet` (backdrop, tap outside closes) instead of replacing
  the confirmation sheet until the next redraw.
- Send errors are Russian everywhere: the shell's request wrapper turns a thrown host error into
  `{error: "Не отправилось: <hostError>"}` for the shell and for what stays in legacy (step 2 deferred minor).
- Inputs and selects (`.bt-input`, the flow selects) sit on a new `--bt-field` (Telegram `bg_color`,
  white in the light theme) instead of `--bt-bg` (`secondary_bg_color`, grey inside white cards)
  (step 2 deferred minor). The sheet keeps `--bt-bg`.

## Component split

```
src/format.js            minutes, money, grams, clock, elapsed (moved from legacy, shared with stock where equal)
src/actions.js           pure: keyOf, startLike, waits(running, action, values, {preparing, confirm})
src/useActions.js        hook: running set, ask(action, values) with toast and Russian send errors
src/pictures.js          pure: picturesOf(files), forget list; usePicture hook in Picture.jsx
src/ui/Picture.jsx       a router picture through api.file (states V9), row-thumb variant
src/ui/Icon.jsx          CSS-mask icons (moved ICONS)
src/ui/Twice.jsx         a button that asks once («Точно …?», 4 s)
src/ConfirmSheet.jsx     C1-C5, shell level, room via ResizeObserver + Telegram viewportChanged
src/Capabilities.jsx     P5 in the shared Sheet
src/printer/printer.js   pure: printerView(state, now) = legacy view() without models, heroOf, checklistOf
src/printer/slots.js     pure: slotView, pickerView, dryView, stepDry, badge labels (from spools.js)
src/printer/subtabs.js   pure: SUBTABS, pickSubtab(stored), load/save in localStorage, subtabLabels(view)
                         (job count, «!» on «Слоты»)
src/ui/SubTabs.jsx       the quiet underline tab row (role tablist, 44 px targets)
src/printer/Printer.jsx  P1-P4, status card on top, sub-tabs, «К моделям», history group
src/printer/Hero.jsx     H1-H5
src/printer/Slots.jsx    S1-S3, SlotPanel (S4, S6), Picker (S5)
src/printer/Dry.jsx      D1-D3
src/printer/JobRow.jsx   J2-J4, thumbs queue J5 in a small hook
src/detail/detail.js     pure: detailJob, plate meta, flow values, print bar plate, layer text
src/detail/opened.js     plain controller for the viewer (open model / paths, stale key, errors, plates,
                         slider, ghost, hidden), hooks injectable (bytes, viewer module, toolpath module)
src/detail/Detail.jsx    V1, V2, V5, back handling
src/detail/Viewer.jsx    V6, V7, the canvas kept in a ref across renders
src/detail/Paths.jsx     V8 tools
src/detail/Flow.jsx      V3, PrintBar V4
```

Shell: `segment === "printer"` renders `<Printer>`, «Склад» `<Stock>` as today, «Модели» shows the legacy
box (kept mounted, `hidden` otherwise). `detail` state in the shell: while set, the segment content is
hidden and `<Detail>` shows; a segment switch clears it. `<ConfirmSheet>` and the toast are always last.
The shell builds the legacy api with the Russian-error request wrapper and passes `{go, open}`.

## What stays legacy, what is deleted

- `legacy-print.js` keeps only «Модели»: `modelsOf`, the grid, search field (focus kept), source chips,
  cell thumbnails (IntersectionObserver queue, 12 per request), `askModels` with error and retry,
  skeleton cells, its `picture`/`load`/`forgetGone` for `model:*` thumbs, its CSS for those. A cell tap
  calls `open("model", id)`. `mountLegacy(root, api, segment, {go, open})`, `show("models" | other)`.
- Deleted from `legacy-print.js`: `view()`'s printer parts, `heroOf`, `checklistOf`, the printer page,
  status card, slot strip, jobs, history, capabilities, sheet, `ask`/`waits`/`act`, detail, viewer,
  toolpaths, `setViewerHooks` (moves to `src/detail/opened.js`), the `page === "spools"` branch, the
  printer CSS, `.pt-sheet*`. Roughly 1000 of 1316 lines.
- `spools.js` deleted (everything ported). `tests/tab/spools.test.mjs` deleted, its cases ported.
- `tests/tab/print.test.mjs` keeps the «Модели» grid cases, the rest is ported to new test files.
- `refreshAfterBuilds` moves to the detail (V5): the build starts there.

## Review Focus

1. Safety: list every place a `confirm`, `prepare`, `stop`, `pause` request is built, and check each
   against the legacy one (values, strings, which pending entry). Two starts never in flight, cancel never
   waits, `preparing` holds the wait after the answer.
2. Pictures: Preact and legacy both call `api.file`. They must never fetch or release the same key
   (legacy only `model:*` thumbnails, Preact everything else). A release by one side must not kill the
   other's blob URL.
3. The viewer controller survives a state push mid-load, Back before an answer, a re-slice while paths
   are open, and never mounts two viewers on one canvas (legacy tests 1127-1821 ported).
4. The confirmation sheet shows over a long «Склад» list and over the detail with its print bar, and
   neither hides the other's last row.
5. Bundle under 60 KB gzip, `viewer.js` and `toolpath.js` not inlined, no local paths in the output.

---

### Task 4.1: shared pieces and the step 2 minors

**Files:**
- Create: `src/format.js`, `src/actions.js`, `src/useActions.js`, `src/pictures.js`, `src/ui/Picture.jsx`,
  `src/ui/Icon.jsx`, `src/ui/Twice.jsx`, `src/ConfirmSheet.jsx`, `src/Capabilities.jsx`
- Modify: `src/shell.jsx` (ConfirmSheet on every segment, legacy api request wrapper), `src/api.js`
  (export `sendError`), `src/theme.js` (`--bt-field`), `src/styles.css`
- Modify: `legacy-print.js` (no sheet of its own, `spools` page branch gone)
- Test: `tests/tab/format.test.mjs`, `tests/tab/actions.test.mjs`, `tests/tab/confirm.test.mjs`
  (checklistOf, sheet model), `tests/tab/shell.test.mjs` (wrapper, `--bt-field`)

- [ ] **Step 1: Failing tests**: legacy `minutes`/`money`/`grams` cases; `waits` and `startLike` (legacy
  1283-1358); checklist from facts, without facts, short spool, frame age; a thrown host error becomes
  `{error: "Не отправилось: Релей ответил 502."}`; dark and light `--bt-field`.
- [ ] **Step 2-4: Run FAIL, implement, run PASS** (`node --test "tests/tab/*.test.mjs"`).
- [ ] **Step 5: Commit** `feat(tab): shared confirmation sheet, actions and pictures in the shell`

### Task 4.2: «Принтер» page

**Files:**
- Create: `src/printer/printer.js`, `subtabs.js`, `slots.js`, `Printer.jsx`, `Hero.jsx`, `Slots.jsx`,
  `Dry.jsx`, `JobRow.jsx`, `src/ui/SubTabs.jsx`
- Modify: `src/shell.jsx` (segment «Принтер» renders `<Printer>`, legacy hidden there), `src/styles.css`
- Test: `tests/tab/printer.test.mjs` (ported view, hero, jobs, history, thumbs queue cases, sub-tabs),
  `tests/tab/slots.test.mjs` (ported `spools.test.mjs` pure cases, picker loading as a pure state helper)

- [ ] **Step 1: Failing tests**: P, H, S, D, J, R rows that are logic (every legacy `view()` case, the
  `slotView`/`pickerView`/`dryView`/`stepDry` cases, the tip keeping rule, the thumbs queue rule); the
  sub-tab choice stored and restored, unknown or broken storage falls back to «Задания», «Слоты» label
  gets «!» for `low`, `dry_due` or an asking slot and not for `no_calibration` / `no_line`, «Задания»
  label counts jobs.
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, `npm run build`, check in `dev.html` both themes.
- [ ] **Step 5: Commit** `feat(tab): printer page in Preact`

### Task 4.3: detail and viewer

**Files:**
- Create: `src/detail/detail.js`, `opened.js`, `Detail.jsx`, `Viewer.jsx`, `Paths.jsx`, `Flow.jsx`
- Modify: `src/shell.jsx` (detail state, back), `vite.config.js` (`__VIEWER_URL__`, `__TOOLPATH_URL__`
  defines like `__LEGACY_URL__`), `legacy-print.js` (cell tap calls `open`)
- Test: `tests/tab/detail.test.mjs` (ported detail, flow, print bar cases), `tests/tab/opened.test.mjs`
  (ported viewer and toolpath cases with the fixtures in `tests/tab/fixtures`)

- [ ] **Step 1: Failing tests**: V2-V9 logic rows, legacy tests 238-327, 446-534, 608-680, 1087-1214,
  1628-1921 as controller or pure cases.
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, build, `dev.html` with a real fixture model.
- [ ] **Step 5: Commit** `feat(tab): job and model detail with the 3D viewer in Preact`

### Task 4.4: legacy trimmed to «Модели», `spools.js` gone

**Files:**
- Modify: `multiclaude/addon/relay-public/legacy-print.js` (models only), `tests/tab/print.test.mjs`
- Delete: `multiclaude/addon/relay-public/spools.js`, `tests/tab/spools.test.mjs`
- Check: `install.sh` and the relay copy list (no hard-coded `spools.js`), `bundle.test.mjs`
  (viewer and toolpath loaded beside print.js, not bundled)

- [ ] **Step 1: Failing tests**: legacy draws no printer page for any segment, `spools.js` absent, the
  grid's cell tap calls `open("model", id)`.
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, full `uv run pytest -q`.
- [ ] **Step 5: Commit** `refactor(tab): legacy keeps only the models grid`

### Task 4.5: build, docs

- [ ] `npm ci && npm run build`, bundle size in the commit message, `git diff` of `print.js` only from the build.
- [ ] `changes/feat-print-tab-v2-step4.md` (Changed: «Принтер» in Preact, the sheet on every segment,
  Russian send errors, field colour, sheet room follows the viewport. Removed: `spools.js`).
- [ ] `docs/print-tab-v2-step4-check.md` (Russian, the step 3 doc's format): rollout (relay deploy only,
  no service or router restart unless the router changed), then a table per section above (P, H, C, S,
  D, J, R, V) with the rendering rows the tests cannot see, each in light and dark theme, plus a real
  print start, pause, resume and stop through the tab's sheet. A layout section first: status card stays
  on top on every sub-tab, the sub-tab row reads quieter than the segments, «!» on «Слоты» from another
  sub-tab, the chosen sub-tab survives closing and reopening the tab, a short screen without scrolling on
  an ordinary day.
- [ ] `docs/roadmap.md`: step 4 done, PR pending.
- [ ] **Commit** `docs(tab): step 4 check list and changelog`
