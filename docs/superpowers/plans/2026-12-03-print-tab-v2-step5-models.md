# Print tab v2, step 5: «Модели» in the Preact shell, models leave the pushed state — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The «Модели» grid runs in the Preact shell at parity with `legacy-print.js`, in the v3 look, and
reads the catalog through `view models` on request. The pushed state stops carrying models. `legacy-print.js`
and its runtime loading path are deleted.

**Architecture:** The service's `GET /v1/models` gains a cap (count and bytes) and a `total`. The router
exposes it as a whitelisted view (`models`, no parameters) and keeps only the model build times it needs for
thumbnail freshness (`person.built`, never pushed). In the tab, a page-life catalog store (`createCatalog`,
pure, in `src/models/models.js`) holds the last list for both «Модели» and the detail, which today reads
`state.models`. Model thumbnails go through the shell's shared pictures store (one owner for every key). The
grid is a new `src/models/` folder like `src/printer/`: pure logic tested with `node --test`, thin JSX.

**Tech Stack:** Python 3.12 (Starlette service, stdlib router), pytest, Preact + Vite, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`, Goals 1 to 3, Design 2 («`models`
stays pushed until «Модели» is ported (then it moves too)») and 4. Look: `docs/superpowers/plans/2026-12-03-print-tab-visual.md`
(tokens, «Задания» job card and rows). Pattern: `docs/superpowers/plans/2026-12-02-print-tab-v2-step4-printer.md`.
Needs the visual step PRs 1 to 4 merged (origin/dev 42549b5 or later).

## Global Constraints

- Safety unchanged: nothing in «Модели» starts, resumes or stops a print. A cell opens the shell's detail
  (step 4), where a print goes only through `prepare` and the service's Telegram confirmation (`confirm` of a
  `pending` entry). `build` and `job` keep their existing router checks (`CATALOG_ID_RE`). No new write action.
- Router (`multiclaude/router/bambu/__init__.py`) stdlib only, never imports `bambu_mcp`. A view takes only
  declared parameters (`models` declares none).
- Owner-facing text Russian, no em dash, no semicolon, every legacy string kept word for word unless the
  parity table names the change. Code, docs, commits English.
- Bundle `relay-public/print.js` under 60 KB gzip (hard test). Today 43,184 bytes gzip (42.2 KiB).
  `viewer.js` and `toolpath.js` stay out of it.
- `relay-public/print.js` committed, equal to a fresh `npm ci && npm run build` (CI `git diff --exit-code`).
- Every colour from `--bt-*` (`theme.js`), every selector under `.bambu-tab` (one exception, named in Task 5.5),
  touch targets 44 px, reduced motion respected.
- One changelog fragment: `changes/feat-tab-step5-models.md`. Branch `feat/tab-step5-models` from `dev`, PR into `dev`.

## Parity table (what «Модели» does today)

Every row is a test (pure modules, router, service) or an owner check row (rendering, Task 5.6). Legacy
references are `multiclaude/addon/relay-public/legacy-print.js`.

| # | Legacy behaviour or string | New place | Change |
|---|---|---|---|
| M1 | Every visit to the segment asks a fresh catalog (`show("models")` → `askModels`), only the newest answer counts | `<Models>` mount calls `catalog.load()`, `createCatalog` drops older answers | the request is `view models`, not the `models` action |
| M2 | Never loaded: six skeleton cells (3:4), shimmer off under reduced motion | `<Models>` skeleton cards | v3 look (track colour, card radius) |
| M3 | A failed load: the error text and «Повторить» | `<Models>` error block, `catalog.load()` | none. Send failures read «Не отправилось: …» through `api.view` as today |
| M4 | While a fresh load runs, the last list stays on screen | `createCatalog.get().list` kept during `loading` | none |
| M5 | Search field «Поиск модели», matches name or folder, case-insensitive, trimmed | `filterModels` | none |
| M6 | Search text and source filter survive segment switches for the page's life | `usePageState("models.query")`, `usePageState("models.source")` | none |
| M7 | Typing keeps focus and caret through pushes and redraws | controlled `<input>` in Preact (never re-created) | the focus-restoring code is not needed |
| M8 | Source chips «Все», «Сервер», «ПК», `aria-pressed`, 44 px, «задание» models only under «Все» | `SOURCE_CHIPS`, `<Chip>` | none |
| M9 | Two-column grid in catalog order (newest first) | `<Models>` grid | v3 card (layout below) |
| M10 | Cell: picture (`thumbs["model:<id>"]`), else a placeholder with the cube icon | `<ModelCard>` | placeholder: empty plate with the cube icon on the stage background (owner, answer 2) |
| M11 | Cell name in two lines at most, long words wrap | `<ModelCard>` CSS | 15/600 |
| M12 | Cell source line: icon and «сервер» / «с ПК» / «задание», an unknown source as sent | `SOURCE_WORDS`, icons `server`, `pc`, `job` in `src/icons.js` | none |
| M13 | No models: «Моделей нет.» | `emptyText(query, source)` | with a search or a chip other than «Все»: «Ничего не нашлось.» (as «Склад»), «Моделей нет.» stays for an empty catalog |
| M14 | A cell's tap opens the shell's detail (`open("model", id)`) | `<ModelCard>` | none |
| M15 | Thumbnails only for `has_png` and an id `s-…` / `p-…` (never `j-…`) | `thumbName(m)` | none |
| M16 | Only cells on screen ask (IntersectionObserver), without one the first 12 | `<ModelCard>` observer, `createModelThumbs` | none |
| M17 | Names seen together go in as few `thumbs` requests as can be (after the draw), 12 at most each | `createModelThumbs.want` | none |
| M18 | A name is asked once, a name already in `state.thumbs` never, a failed or refused request lets it be asked again | `createModelThumbs` | none |
| M19 | The picture loads through `api.file` once per key, placeholder while loading, expired or failed (no text) | shared `pictures.get` | one store for every key (step 4 Review Focus 2 closes) |
| M20 | A thumbnail the state drops is released | shell `pictures.keep(namedKeys(state))` already covers `thumbs` | none |
| M21 | Leaving the segment stops the observer | `<ModelCard>` effect cleanup on unmount | none |
| M22 | `state.down`: a warning banner over the grid | shell banner (visual step) | the duplicate legacy banner goes |
| M23 | No state, or a field missing: never the text `null` | JSX renders nothing for null | none |
| M24 | Page background: `.addon-tab:has(> .bambu-tab) { background: var(--bg) }` lives in legacy's style | `src/styles.css` | moved, the one selector outside `.bambu-tab` |
| M25 | Detail of a model: badge «с ПК, синхронизировано ЧЧ:ММ», `next` (job, build, assistant), its task, `has_png` from `state.models` | `Detail.jsx` reads `catalog.get().list` through `modelsOf` | data source only, texts unchanged |
| M26 | A finished build asks the catalog again once per build (`buildsDone` → `models` action) | shell calls `catalog.load()` when the catalog was loaded before | `view models` |
| M27 | Router: a rebuilt model's thumbnail is dropped and asked again, the PC clock never compared to ours | `_remember_builds` after a `models` view | `person.built` replaces `person.models` |
| M28 | Router answer «Моделей: N.» (toast after the `models` action) | none | dropped: the list itself is the answer. Legacy never showed it (it awaited without a toast) |
| M29 | Catalog cut to 80 entries (`MODELS_KEPT`), then to 20 (`MODELS_MIN`) to fit the 64 KB state | service cap `MODELS_SHOWN` 300, `MODELS_BYTES` 192 KB | more models reachable. Over the cap a note «Показаны N самых новых из M.» (new string) |

Nothing else in `legacy-print.js` reaches the owner: `view()` and `ICON_CSS` are internal, `pt-*` classes go.

## Data path: models leave the pushed state

Today: the `models` action reads `/v1/models`, keeps 80 entries in `person.models` and pushes the whole state
(up to 60 KB) at once. From then on every push for the page's life carries the catalog, and `_state` cuts
the snapshot's `history` and `jobs` to make room for it (`_trimmed`, `MODELS_MIN`).

After:

- Service: `GET /v1/models` answers `{"models": [...], "total": N}`. `models` is the newest
  `MODELS_SHOWN = 300` entries, cut further from the oldest until the JSON is at most `MODELS_BYTES = 192 * 1024`
  bytes (under the chat's `REPLY_MAX` 256 KB, so «Ответ слишком большой для вкладки.» never shows).
  `total` is the count before any cut. The snapshot has no models today and gets none.
- Router: `VIEWS["models"] = ("/v1/models", {})`. After that read the router records each entry's `built_at`
  in `person.built` (id → built_at, not pushed) and drops rebuilt model thumbnails as `_models` does today,
  putting the state only when a thumbnail was dropped. The `models` action, `person.models`, `MODELS_KEPT`,
  `MODELS_MIN`, the models part of `_state` and `_trimmed` go. A tab still on the old `print.js` that asks
  `models` gets «Вкладка попросила 'models', такого действия нет.» until reopened (both files deploy together).
- Saving, from a typical entry of about 300 bytes JSON: 80 entries are about 24 KB in every push after a
  visit to «Модели», 40 % of the 60 KB state. While printing the router pushes up to every 5 s (state changes
  each read), so about 290 KB a minute, 17 MB an hour of print with the tab open, plus the same in the
  router's event log and the backfill. After: none of it. The catalog travels once per visit as one reply
  (about 24 KB for 80 models), and the snapshot keeps its full `jobs` and `history` instead of being cut
  for the catalog. A visit to «Модели» no longer forces a push of the whole state.

## Layout (no mockup, approved by the owner 2026-12-03)

```
[ Принтер | Модели | Склад ]           shell segments
[ Поиск модели                  ]       bt-input on --bt-field
( Все ) ( Сервер ) ( ПК )               Chip row
┌──────────┐ ┌──────────┐
│ picture  │ │ picture  │              square, stage background, thumbnail contained
│ name     │ │ name     │              15/600, two lines
│ ▣ сервер │ │ ▭ с ПК   │              13 hint, 14 px icon
└──────────┘ └──────────┘
Показаны 300 самых новых из 412.        only when cut, bt-note
```

- A grid of two columns, gap 10 (as tiles). Each model is a card button: `--bt-card`, `--bt-r-lg` (as job
  cards), `--bt-shadow`, no inner padding above the picture, `overflow: hidden`.
- The picture area is square on the stage background (the large job card's `radial-gradient`), the
  thumbnail centred with `object-fit: contain` (a rendered model on the stage, as «Задания» shows a plate).
  Without a picture: the CSS empty plate of `JobCard` (`bt-plate bt-plate-small`) with the cube icon in
  `--bt-hint` over it (owner, answer 2).
- Under it, padding 10 12: the name 15/600 (two lines), the source line 13 `--bt-hint` with its icon.
- Skeleton: the same card with the picture area and two text bars in `--bt-track`, opacity 0.6, no shimmer
  (as the v3 skeletons).
- Error: `bt-note bt-note-warn` with the text, then `<Button>` «Повторить».
- A grid, not rows: models are found by their picture, and the job rows already carry plate pictures at
  64 px (owner, answer 1).

## Component split

```
src/models/models.js    pure: SOURCE_CHIPS, SOURCE_WORDS, modelsOf (moved from detail/detail.js), filterModels,
                        emptyText, cutNote, thumbName, createModelThumbs, createCatalog
src/models/Models.jsx   the segment: load on mount, search, chips, grid, skeleton, error, empty, cut note
src/models/ModelCard.jsx one card: picture through the shared store, observer for its thumbnail
src/icons.js            + server, pc, job (legacy's paths)
src/tab.js              context gains catalog (the store)
src/shell.jsx           catalog in the context, «Модели» renders <Models>, no legacy box or loader
src/detail/Detail.jsx   models from catalog.get().list
src/detail/detail.js    modelsOf re-exported from ../models/models.js (one definition)
```

## Review Focus

1. A push while the catalog loads, a second visit before the first answer, an answer after leaving the
   segment: only the newest load's answer counts and nothing writes to an unmounted component.
2. The detail opened from a card, then a `catalog.load()` that no longer lists the model (deleted on the PC):
   the detail stays open with an empty name and no `ModelActions`, as legacy did when the pushed list changed.
3. A long list (300 cards) on a phone: one observer per card is cheap, but cards must not re-render on every
   push. `<Models>` derives from `catalog` and `state.thumbs` only, `filterModels` runs on input changes.
4. Thumbnails: a `model:*` key in `state.thumbs` loads and releases through the shared store only. No other
   code calls `api.file` for it.
5. The deploy: a stale `legacy-print.js` left on workshop is harmless (nothing imports it) but must be
   deleted by hand, and the router and `print.js` must go up in one `assistant relay deploy`.

---

### Task 5.1: service caps the catalog

**Files:**
- Modify: `src/bambu_mcp/app_api.py` (`models_list`, new `models_page`, `MODELS_SHOWN`, `MODELS_BYTES`)
- Test: `tests/test_app_api.py`

**Interfaces:**
- Produces: `models_page(entries: list[dict]) -> dict` with `{"models": list, "total": int}`;
  `GET /v1/models` answers it.

- [ ] **Step 1: Failing tests**
  - `test_models_list_has_total`: 3 entries → `models` all 3, `total == 3`.
  - `test_models_list_caps_count`: 350 entries → `len(models) == 300`, `total == 350`, the first is the newest.
  - `test_models_list_caps_bytes`: 300 entries of about 1 KB each → JSON of `models` ≤ `MODELS_BYTES`,
    `total == 300`, the dropped ones are the oldest.
- [ ] **Step 2: Run** `uv run pytest tests/test_app_api.py -q -k models_list`, expect FAIL.
- [ ] **Step 3: Implement** `models_page`, use it in `models_list`. Cut from the end (entries are newest first).
- [ ] **Step 4: Run** the same, expect PASS, then `uv run pytest -q`.
- [ ] **Step 5: Commit** `feat(service): cap the model catalog and report its total`

### Task 5.2: router serves `view models`, the state drops models

**Files:**
- Modify: `multiclaude/router/bambu/__init__.py`
- Modify: `tests/router/test_hooks.py`, `tests/router/test_views.py`, the fake client in `tests/router/conftest.py`
  or `test_hooks.py` (its `models()` answers `{"models": ..., "total": ...}` and `get_json("/v1/models")` too)

**Interfaces:**
- Consumes: Task 5.1's answer shape.
- Produces: `chat_tab_action(owner, "view", {"name": "models"}) -> {"text": "ok", "data": {"models", "total"}}`.
  `_view(user, values)` (user added). `person.built: dict[str, float | None]`. `_remember_builds(user, person, models)`.
  Removed: action `models`, `_models`, `person.models`, `MODELS_KEPT`, `MODELS_MIN`.

- [ ] **Step 1: Failing tests** (replace the model tests of `test_hooks.py` 360-403 and 694-735)
  - `test_models_view_answers_the_catalog_and_pushes_nothing`: `view models` → `data["models"][0]["id"]`, `data["total"]`,
    no new state event, no `models` key in any state.
  - `test_models_view_refuses_parameters`: `{"name": "models", "all": "1"}` and `{"name": "models", "id": "1"}` → `{"error": "Не понял, что показать."}`, no GET.
  - `test_models_action_is_gone`: `chat_tab_action(OWNER, "models", {})` → the «такого действия нет» error.
  - `test_state_has_no_models_and_keeps_jobs`: 120 long jobs, after a `models` view the pushed state has no
    `models` and as many jobs as without the view.
  - The three rebuilt-thumbnail tests ported to `view models` (same assertions: kept on the same build,
    dropped on a new `built_at`, PC clock not compared, a missing picture asked again after a rebuild).
  - `test_thumbs_survive_the_state_cut` without `model_list`.
  - `test_views.py`: `models` maps to `/v1/models` with no query.
- [ ] **Step 2: Run** `uv run pytest tests/router -q`, expect FAIL.
- [ ] **Step 3: Implement.** `VIEWS["models"]`. `_view(user, values)`: after a `models` read whose data has a
  list, `_remember_builds` sets `person.built` from it and runs the existing rebuilt-thumb drop on it, then
  `_put_state` only if `person.thumbs` changed. `_built_at` reads `person.built`. Delete the rest listed above.
  `_trimmed`'s `extra` counts `files` and `thumbs` only. Comments stop naming the pushed catalog.
- [ ] **Step 4: Run** `uv run pytest tests/router -q` then `uv run pytest -q`, expect PASS.
- [ ] **Step 5: Commit** `feat(router): the model catalog is a view, the pushed state drops it`

### Task 5.3: tab pure logic for «Модели»

**Files:**
- Create: `multiclaude/addon/tab/src/models/models.js`
- Modify: `multiclaude/addon/tab/src/detail/detail.js` (`modelsOf` moves, re-exported), `src/icons.js` (+ `server`, `pc`, `job`)
- Test: `tests/tab/models.test.mjs` (new), `tests/tab/detail.test.mjs` (imports still pass)

**Interfaces:**
- Produces, all in `src/models/models.js`:
  - `SOURCE_CHIPS = [["all", "Все"], ["server", "Сервер"], ["pc", "ПК"]]`, `SOURCE_WORDS = {server: "сервер", pc: "с ПК", job: "задание"}`
  - `modelsOf(models, tasks = {}) -> Model[] | null` (unchanged body)
  - `filterModels(models: Model[], query: string, source: "all" | "server" | "pc") -> Model[]`
  - `emptyText(query, source) -> "Моделей нет." | "Ничего не нашлось."`
  - `cutNote(shown: number, total: number | null) -> string | null` («Показаны N самых новых из M.» only when total > shown)
  - `thumbName(m) -> string | null` (`model:<id>` for `has_png` and `/^[sp]-/`)
  - `createModelThumbs(request: (names: string[]) => Promise<{error?}>) -> {want(names: string[], have: object): void}`
    (`have` is `state.thumbs`), batching on `setTimeout(0)`, chunks of 12
  - `createCatalog({view: (name) => Promise<data>, changed: () => void}) -> {get(): {list, total, error, loading}, load(): Promise<void>, loaded(): boolean}`
  - `catalogAfterPush(state, seenBuilds: Set<string>, catalog) -> boolean`: calls `catalog.load()` (and
    answers true) when `buildsDone(state.snapshot.tasks, seenBuilds)` has a new build and `catalog.loaded()`

- [ ] **Step 1: Failing tests** (port every `print.test.mjs` logic case, then the new ones)
  - `modelsOf` badge and `next` cases (moved from `detail.test.mjs`, still green through the re-export).
  - `filterModels`: name or folder, case, trimmed, a null folder, source filter, `job` only under `all`, catalog order kept.
  - `emptyText`: «Моделей нет.» with nothing typed and `all`, «Ничего не нашлось.» with a query or a chip.
  - `cutNote(300, 412)` is «Показаны 300 самых новых из 412.», `cutNote(80, 80)` and `cutNote(80, null)` are null.
  - `thumbName`: `s-`/`p-` with `has_png` only, never `j-`, never without a PNG.
  - `createModelThumbs`: 30 names wanted in one tick → 3 requests of 12, 12, 6. A name in `have` is not asked.
    A name asked once is not asked again. An answer with `error`, a rejected and a throwing request let the
    names be asked again. (Legacy tests 172-218, 310-331.)
  - `createCatalog`: `get()` starts `{list: null, error: null, loading: false}`, `load()` sets `loading`, a
    resolved view sets `list` and `total`, a rejected view sets `error` and keeps the old `list`, two loads
    with the first answering last keep the second's answer, `loaded()` true after the first success.
    (Legacy tests 225-283.)
  - `catalogAfterPush`: a finished build after the catalog loaded → one `load()`, the same build on the next
    push → none, a finished build before the segment was ever opened → no load but the build is marked seen
    (opening the segment later loads once, on mount).
- [ ] **Step 2: Run** `node --test "tests/tab/*.test.mjs"`, expect FAIL.
- [ ] **Step 3: Implement** the module. `createCatalog` keeps a counter like `Stock.load`.
- [ ] **Step 4: Run** the same, expect PASS.
- [ ] **Step 5: Commit** `feat(tab): models catalog store and grid logic`

### Task 5.4: «Модели» segment in Preact

**Files:**
- Create: `multiclaude/addon/tab/src/models/Models.jsx`, `src/models/ModelCard.jsx`
- Modify: `src/shell.jsx`, `src/tab.js` (comment: context gains `catalog`), `src/detail/Detail.jsx`, `src/styles.css`,
  `multiclaude/addon/tab/dev.html` (its fake answers `view models` with `{models: MODELS, total}`, drops the `models` action)
- Test: `tests/tab/shell.test.mjs`

**Interfaces:**
- Consumes: Task 5.3's exports, `Tab` context (`api`, `state`, `pictures`, `open`, `catalog`), `usePageState`,
  `Chip`, `Button`, `Icon`.
- Produces: `<Models />` (no props), `<ModelCard m={Model} file={{key, at} | null} onSeen={(name) => void} />`.

- [ ] **Step 1: Failing test** in `shell.test.mjs`: `main.jsx` source calls `render(<Shell host api />)` without
  a `loadLegacy` prop, and `shell.jsx` source has no `mountLegacy` (source checks, as `bundle.test.mjs` does).
- [ ] **Step 2: Run** `node --test "tests/tab/*.test.mjs"`, expect FAIL.
- [ ] **Step 3: Implement.**
  - Shell: `const catalog = useMemo(() => createCatalog({view: api.view, changed: redraw}), [])` in the context.
    `segment === "models"` renders `<Models />` (hidden under a detail like the others). The push handler
    replaces the `Array.isArray(next?.models)` check with `catalogAfterPush`.
  - `Models.jsx`: `useEffect(() => { catalog.load(); }, [])` on mount. Search and chips from `usePageState`.
    Layout per «Layout» above. Thumbnails: each card reports `thumbName(m)` when seen, `<Models>` passes them
    to one `createModelThumbs` (page-life, `usePageState`) with `state.thumbs`.
  - `ModelCard.jsx`: one `IntersectionObserver` per card created in an effect, disconnected on unmount.
    Without `IntersectionObserver` the first 12 cards report at once (from `<Models>`).
  - `Detail.jsx`: `modelsOf(catalog.get().list, v.tasks)` in place of `state?.models`.
  - CSS: `.bt-models` grid, `.bt-model`, `.bt-model-pic`, `.bt-model-name`, `.bt-model-src`, skeleton variant.
- [ ] **Step 4: Run** the tests, `npm run build` in `multiclaude/addon/tab`, open `dev.html` (`npm run dev`)
  in light and dark: grid, chips, search with focus, skeleton, error and «Повторить», a card opens the detail.
- [ ] **Step 5: Commit** `feat(tab): models grid in Preact`

### Task 5.5: delete `legacy-print.js` and its loading path

**Files:**
- Delete: `multiclaude/addon/relay-public/legacy-print.js`, `tests/tab/print.test.mjs` (its cases ported in 5.3)
- Modify: `multiclaude/addon/tab/src/main.jsx` (no `loadLegacy`, no `__LEGACY_URL__`), `vite.config.js` (drop the
  `__LEGACY_URL__` define and legacy from the comment), `src/shell.jsx` (no `box`, `legacy`, `chosen`,
  `legacyError`, `showLegacy`, «Вкладка не загрузилась: …», `.bt-legacy` div), `src/styles.css` (drop
  `.bt-legacy`, add `.addon-tab:has(> .bambu-tab) { background: var(--bt-bg); }`), comments naming legacy in
  `src/api.js`, `src/pictures.js`, `src/actions.js`, `src/confirm.js`, `src/format.js`, `src/detail/detail.js`,
  `src/detail/opened.js`, `src/printer/printer.js`
- Test: `tests/tab/bundle.test.mjs`

- [ ] **Step 1: Failing tests** in `bundle.test.mjs`: replace «loads legacy-print.js beside itself» with
  `print.js` contains no `legacy-print` and no `pt-root`, and `relay-public/legacy-print.js` does not exist.
  Keep the 60 KB test and the `viewer.js` / `toolpath.js` not-bundled test.
- [ ] **Step 2: Run** `node --test "tests/tab/*.test.mjs"`, expect FAIL.
- [ ] **Step 3: Implement** the deletions and edits above. `api.js` `onState` keeps its late-listener replay
  (the detail and stage still subscribe after the first push).
- [ ] **Step 4: Run** `npm ci && npm run build`, `node --test "tests/tab/*.test.mjs"`, `uv run pytest -q`, expect PASS.
  `git grep -n "legacy-print\|mountLegacy\|__LEGACY_URL__"` finds only docs and the changelog.
- [ ] **Step 5: Commit** `refactor(tab): drop legacy-print.js, the shell owns every segment`

### Task 5.6: build, docs

- [ ] `npm ci && npm run build`, gzip size of `print.js` in the commit message, `print.js` changed only by the build.
- [ ] `changes/feat-tab-step5-models.md`:
  - Changed: «Модели» in Preact in the v3 look (cards on the stage background, chips, search). The catalog is
    read on request (`view models`) and no longer pushed, the service caps it at 300 models or 192 KB with a
    total and a note. A filtered empty grid reads «Ничего не нашлось.».
  - Removed: `relay-public/legacy-print.js` and its runtime load, the router's `models` action.
- [ ] `docs/print-tab-v2-step5-check.md` (Russian, step 4 doc's format):
  - Выкатка (below), then a table per group with M rows the tests cannot see, each in light and dark theme:
    вид карточек и сетки, плейсхолдер, иконки источников, поиск с клавиатурой (фокус не теряется при печати),
    фильтры, скелет при первом открытии, ошибка с «Повторить» (выключенный сервис), открытие детали из
    карточки и назад, «Собрать на ПК» и обновление списка после сборки, картинки подгружаются при прокрутке,
    фон вкладки без полосы.
  - A check that the pushed state no longer carries models: in the browser's network or the router log, a
    state event after visiting «Модели» is as large as before the visit.
- [ ] `docs/roadmap.md`: step 5 «planned» with this plan's path (done in this planning change), then on merge
  «done (PR #N, deployed)» with the check doc.
- [ ] **Commit** `docs(tab): step 5 check list and changelog`

## Bundle estimate

| Piece | gzip |
|---|---|
| `models.js` (moved `modelsOf` is already in the bundle) | +0.7 KB |
| `Models.jsx`, `ModelCard.jsx` | +0.8 KB |
| CSS for cards, skeleton, the background rule | +0.4 KB |
| three icons | +0.3 KB |
| removed loader, legacy box, legacy error | −0.2 KB |
| **print.js** | **about +2 KB, about 44 KB of 60** |

Runtime load: `legacy-print.js` (5.3 KB gzip, 275 lines) is imported on every tab open today, whatever segment
shows. After this step it is never loaded: the first open fetches one module fewer, and the total on first
open drops by about 3.3 KB gzip (5.3 less, 2 more in `print.js`).

## Deploy notes (each step on the owner's word)

1. bambu-service (`app_api.py` changed): restart only while the printer is idle (no print, no preparing).
2. bambu-mcp `dev` to `/srv/bambu/app` on workshop (backup first). The copy by tar does not delete files, so
   delete by hand: `/srv/bambu/app/multiclaude/addon/relay-public/legacy-print.js` and
   `/srv/bambu/app/tests/tab/print.test.mjs`.
3. `/srv/bambu/app/multiclaude/install.sh` (it replaces the add-in's `relay-public/` copy whole, so the
   deleted file leaves there too, and it installs the router).
4. `assistant relay deploy` only while the assistant is asleep: it uploads `print.js` and restarts the router,
   so the new router and the new page go up together. If the relay's own folder keeps old files, delete
   `legacy-print.js` there as well (nothing imports it, it only must not linger).
5. Open the tab, check «Модели», then the check doc.

## PR split

One PR (`feat/tab-step5-models` into `dev`). The service cap is backward compatible, but the router's `view
models` and the tab's `<Models>` must ship together (the old page asks the removed `models` action), and the
legacy deletion depends on the new segment. Five commits as the tasks, the PR deploys as one unit.

## Owner answers (2026-12-03)

1. Grid of cards in two columns, as proposed in «Layout».
2. A model without a picture: the empty plate with a cube icon on the stage background, as proposed.
3. No readiness mark on the card: the detail says it (parity).
4. The cap of the 300 newest models with the note is enough: no server-side search.

## Self-review notes

- Spec Design 2 «models stays pushed until «Модели» is ported (then it moves too)»: Task 5.2. Design 4 legacy
  views retired: Task 5.5. Anti-goal «a port silently drops something»: parity table M1-M29, changes named.
- Router stdlib only: Task 5.2 touches only `__init__.py` with existing imports.
- Names used across tasks: `createCatalog`, `catalog.get/load/loaded`, `createModelThumbs.want`, `thumbName`,
  `modelsOf`, `catalogAfterPush`, `models_page`, `_remember_builds`, `person.built` (consistent).
