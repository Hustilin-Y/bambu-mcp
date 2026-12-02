# Print tab v2, step 2: thin router, Preact shell, «Склад» at parity — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Print tab runs as a Preact app; «Склад» is rebuilt in it and reads its data on request;
«Принтер» and «Модели» keep working unchanged inside the new shell; the spool list leaves the pushed
state.

**Architecture:** The bambu router gains a whitelisted `view` action that GETs a service path and
returns its JSON as `data` (step 1's channel). Writes answer with fresh `data`. The tab source lives
in `multiclaude/addon/tab/` (Preact + Vite), built into `multiclaude/addon/relay-public/print.js`,
which keeps `mount(root, api)`. Today's `print.js` becomes `legacy-print.js`, mounted by the shell for
«Принтер» and «Модели». `spools.js` keeps only `slotPanel`, `picker` and `dryCards` for «Принтер».

**Tech Stack:** Python stdlib (router), Preact, Vite, `node --test`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`, Design 2 and 4, Order step 2.
Needs step 1 (multiclaude data answers) deployed before this is deployed (not before it is built).

## Global Constraints

- The tab module is public: no secrets, no service address, nothing from `~/.config/bambu`.
- Router stays stdlib only, never imports `bambu_mcp`.
- Owner-facing text Russian, no em dash, no semicolon. Code and docs English.
- Bundle budget: `print.js` under 60 KB gzip (checked in a test).
- `relay-public/print.js` is a build output committed to git; a test fails when it differs from a
  fresh `npm run build` (CI gets Node for that).
- Node only for development and CI. `install.sh` copies `relay-public/` as today and needs no Node.
- Parity with today's «Склад» (anti-goal of the spec): list, search, material chips, retired toggle,
  «+ Новая катушка» prefilled from `defaults`, palette and colour picker, edit, «Полная катушка»,
  weigh with the drift note, retire with one confirm, restore, the big «№N» after adding.
- Start, resume and stop paths are untouched.

## Review Focus

1. The legacy picker in «Принтер» opens while the stock view has never been loaded: it asks
   `view spools` itself and shows a loading line, never an empty list.
2. A `view` request with `id=../../v1/pause` or `id=1;2`: refused before any HTTP call.
3. The service is down during `view`: the page shows the router's Russian error and keeps the last
   data it had.
4. Telegram dark theme: every text in «Склад» readable (colours from `themeParams`, no hard-coded
   black or white text).
5. The chat page's CSS (`app.css`, `chat.css`) does not restyle the tab's buttons and inputs, and the
   tab's CSS does not leak into the chat (all selectors under the tab root class).

---

### Task 2.1: router `view` action and data answers on writes

**Files:**
- Modify: `multiclaude/router/bambu/__init__.py`, `multiclaude/router/bambu/client.py`
- Test: `tests/router/test_views.py` (new), `tests/router/test_spools_actions.py`

**Interfaces:**
- Produces: action `view`, values `{"name": str, ...}`; `VIEWS = {"spools": ("/v1/spools", {"all": "bool"}),
  "spool": ("/v1/spools/{id}", {"id": "int"}), "lines": ("/v1/catalogue/lines", {}),
  "line": ("/v1/catalogue/lines/{id}", {"id": "slug"})}`. Answer `{"text": "ok", "data": <json>}` or
  `{"error": <Russian>}`. `slug` = `^[a-z0-9]+(-[a-z0-9]+)*$`, `int` = 1..10^9, `bool` = "1"/"0"/"true"/"false".
- Produces: `AppClient.get_json(path) -> dict` (the `_get` made public, same caps).
- Produces: actions `spool` and `weigh` answer `{"text", "data": {"spool": <entry from /v1/spools/{id}
  or the list entry>, "spools": <GET /v1/spools>}}`; `spools` (the old read action) answers with
  `data` too and no longer puts the inventory into the pushed state (`_fit_spools`,
  `person.spools`, `page_list == "spools"` removed).
- Until step 3 adds `GET /v1/spools/{id}`, the `spool` card data is the matching entry of the list.

- [ ] **Step 1: Failing tests**: each view maps to its path with the parameter put in; unknown name,
  bad id, extra values are refused without a call (fake client records calls); the pushed state no
  longer carries `spools`; a `weigh` answer carries both `spool` and `spools`; service down gives
  `DOWN_ERROR`.
- [ ] **Step 2: Run** `uv run pytest tests/router -q`, expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run**, expect PASS.
- [ ] **Step 5: Commit** `feat(tab): view requests and data answers in the router`

### Task 2.2: tab project, build and the shell

**Files:**
- Create: `multiclaude/addon/tab/package.json`, `vite.config.js` (library mode, one ES module, entry
  `src/main.jsx`, output `../relay-public/print.js`, Preact via `@preact/preset-vite`),
  `src/main.jsx` (`export function mount(root, api)`), `src/shell.jsx`, `src/theme.js`,
  `src/api.js`, `src/styles.css` (scoped under `.bambu-tab`)
- Move: `multiclaude/addon/relay-public/print.js` → `multiclaude/addon/relay-public/legacy-print.js`
  (its `mount` becomes `mountLegacy(container, api, segment)` where `segment` is "printer" | "models",
  and it no longer draws its own segment control); `tests/tab/print.test.mjs` imports from it
- Modify: `.github/workflows/tests.yml` (setup-node, `npm ci && npm run build` in `multiclaude/addon/tab`,
  `node --test tests/tab/`, then `git diff --exit-code multiclaude/addon/relay-public/print.js`)
- Test: `tests/tab/shell.test.mjs`, `tests/tab/bundle.test.mjs` (size under 60 KB gzip via `zlib`)

**Interfaces:**
- Produces: `api.js`: `request(action, values) -> Promise<{text?, error?, data?}>` (wraps the host api),
  `view(name, params) -> Promise<data>` (rejects with the Russian error), `onState(cb)`.
- Produces: `theme.js`: CSS variables `--bt-bg`, `--bt-text`, `--bt-hint`, `--bt-accent`,
  `--bt-card`, `--bt-danger` from `Telegram.WebApp.themeParams`, updated on `themeChanged`.
- Produces: shell components `Segments`, `Toast`, `Sheet`, `Card`, `Chip`, `Button`, `Field` in
  `src/ui/` for step 3 to reuse.
- Shell: header (printer state line from the pushed snapshot), segments «Принтер / Модели / Склад»,
  the active legacy segment mounted into a container once and kept (not remounted on every switch).

- [ ] **Step 1: Failing tests**: the shell picks the segment from a stored choice and defaults to
  «Принтер»; `view()` rejects on `{error}`; theme maps a dark `themeParams` to the variables; the
  bundle exists and is under the budget; legacy view tests pass against `legacy-print.js`.
- [ ] **Step 2: Run** `node --test tests/tab/`, expect FAIL.
- [ ] **Step 3: Implement**, `npm run build`.
- [ ] **Step 4: Run**, expect PASS; open the tab locally with a fake api (a small `dev.html` under
  `tab/`, not shipped) and check both themes.
- [ ] **Step 5: Commit** `feat(tab): Preact shell around the legacy views`

### Task 2.3: «Склад» in Preact at parity, trimmed `spools.js`

**Files:**
- Create: `multiclaude/addon/tab/src/stock/List.jsx`, `Card.jsx`, `NewSpool.jsx`, `stock.js` (pure
  helpers: search, material filter, defaults for a new spool, weigh text)
- Modify: `multiclaude/addon/relay-public/spools.js` (keep `slotPanel`, `picker`, `dryCards` and the
  tip line; `picker` loads `view spools` through the api instead of `state.spools`; remove list and card code)
- Test: `tests/tab/stock.test.mjs`, `tests/tab/spools.test.mjs` (trimmed)

**Interfaces:**
- Consumes: `api.view("spools", {all})`, actions `spool` (body fields as today) and `weigh`
  (`{id, gross_g}`), the `data.spools` / `data.spool` they return.
- Produces: `stock.js` exports `filterSpools(spools, query, material)`, `newSpoolDefaults(inv, materialKey)`,
  `weighNote(answer)` — pure, tested.

- [ ] **Step 1: Failing tests** for the helpers (search by number, brand, colour; material chip;
  defaults from the newest spool of the material) and for the picker asking `view spools` when it
  has no list (Review Focus 1).
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** the screens with the parity list in Global Constraints.
- [ ] **Step 4: Run**, expect PASS, `npm run build`, bundle under budget; check on a phone through the
  relay against the real service (owner, after deploy).
- [ ] **Step 5: Commit** `feat(tab): stock screen in Preact`, plus `changes/<branch>.md` and an owner
  checklist `docs/print-tab-v2-step2-check.md` (the parity list as steps, both themes, picker in
  «Принтер», drying cards unchanged), and the roadmap status.
