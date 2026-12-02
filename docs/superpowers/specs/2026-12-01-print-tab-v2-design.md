# Print tab v2: data on request, a React shell, filament knowledge base in the Mini App

Date 2026-12-01. Intent decided by the owner in Claude Code (brainstorm after filament KB stage 5
planning). Safety rules of `2026-11-22-bambu-mcp-design.md` sections 9 and 16 hold unchanged: the
tab starts, resumes or stops a print only by pressing the service's own Telegram buttons through
service-notify, as today.

## Why

The filament knowledge base (stages 1, 2, 4, spec `2026-12-01-filament-knowledge-base-design.md`)
lives almost entirely behind MCP tools. The Mini App's Print tab shows three pieces of it (weighing,
drying defaults, the first catalogue tip after a slot put). The owner wants the base visible and
usable in the Mini App, and wants the tab rebuilt so that new screens are cheap and the tab can
become a good-looking app (React, components, theme), not a pile of hand-written DOM code.

Today every byte the page sees travels in one add-in state of at most 64 KB that the router pushes
whole (`multiclaude/addons/chat` `ADDON_STATE_MAX`, `relay/src/chat.js`). The router already trims
history, jobs, models and spools to fit, and every new screen would add to that fight. An action's
answer carries only `{text}` or `{error}`.

## Goals

1. **Data on request.** A tab module asks its add-in for data and gets JSON back as the answer to
   that request (multiclaude chat contract change). The pushed add-in state carries only live data.
2. **Thin router.** The bambu router turns a whitelisted "view" request into a `GET /v1/...` of
   bambu-service and returns the JSON. New screens need a service route and one whitelist line, no
   budgets or trimming code.
3. **React shell.** The Print tab becomes a Preact app (React API) built with Vite into one ES
   module that keeps the `mount(root, api)` contract, with its own components, Telegram theme
   colours and isolated styles. Screens move to it one by one.
4. **Stock first.** The «Склад» screen is the first ported, and gains the knowledge base items the
   owner chose (1-4 below). «Принтер» and «Модели» keep working as they are, inside the new shell,
   until ported later.

KB items in this project (owner's choice "1-4"):

1. **Link a spool to the catalogue in its card**: pick the line (searchable list of catalogue and
   local lines), spool kind (tare follows the kind unless measured), batch, colour slug, seller,
   bought on, low-stock threshold. Edits go through the same checks as `update_spool`.
2. **"Печатать будет так" block** in the spool card: the generated preset name and the resolved
   values (flow, K, nozzle temperature, retraction, max volumetric speed, bed temperature) with the
   layer each came from ("калибровка 03.12 (цвет)", "каталог", "базовый пресет"). When nothing is
   calibrated it says so. Read-only. Unlinked spool: "ручной пресет, без калибровки из базы".
3. **Badges** on slots and stock rows: «мало» (below its threshold), «пора сушить» (hygroscopic,
   undried longer than the reminder's limit, with the last drying date), «нет калибровки» (linked,
   no calibration layer for the current nozzle), «без линейки» (unlinked).
4. **Line summary and weighings** in the spool card: the line's maker temperatures, bed, drying,
   hygroscopic level, all tips, sources (links), "не проверено" when `verified` is false; the last
   weighings with remaining and drift.

## Non-goals

- Porting «Принтер» and «Модели» to the new shell (later projects, one each).
- Entering calibration values in the tab (error-prone; stage 5 brings picking a winner by button).
- Studio preset import/export in the tab, catalogue editing in the tab.
- A tab for anyone but the owner. A server-side Node runtime.
- Changing how a print starts or stops.

## Anti-goals

- The token or the service's address reaches the page or the relay.
- A data answer opens a path to an arbitrary service URL: only whitelisted views, each with checked
  parameters.
- A port silently drops something the old «Склад» did (add spool, edit, weigh, retire, restore,
  put in slot, send to printer, drying panel, material defaults for a new spool).
- The new bundle slows the tab's first open noticeably on a phone (budget: the tab module under
  60 KB gzip).

## Approaches considered

- **A. Only the bambu router**: a core state plus one on-request panel inside the 64 KB, bulky
  lists as relay JSON files. No multiclaude change, but every screen still shares one budget and
  trimming logic grows. Rejected.
- **B. Request/response data in the chat contract, thin router (chosen by the owner).** One
  multiclaude change, then each screen is a view route. 
- C. The page talks to bambu-service through the relay directly: the token and address would have
  to leave the router, breaking the tab's trust model. Rejected.
- Framework: the owner asked for a React-style app. Preact with the React API (builder's call: about
  10 KB against about 140 KB for React DOM, and the tab opens inside Telegram on a phone). Porting
  is incremental (owner's choice): shell and «Склад» first.

## Design

### 1. multiclaude: data answers (its own PR in the multiclaude repo)

- `chat_tab_action` may return `{"text", "data"}` (or `{"error"}`); `data` is any JSON value.
- The router's chat add-in puts it into the `assist_result` event; such an event may be up to
  `REPLY_MAX` = 256 KB (builder's call) instead of `EVENT_MAX` 16 KB, in the router
  (`events.fit`) and in the relay (`relay/src/chat.js` cut). Over the cap: the add-in gets
  `{"error": "answer too large"}` instead, logged, never a cut JSON.
- One request at a time per person (`_assisting`) stays for `assist` only. `tab_action` requests
  run concurrently, at most 4 per person (builder's call, builder check Q3: a screen asks for a
  list, a card and pictures at once; a page-side queue would make every first open slow). A fifth
  gets `{"error": "too many requests"}`.
- The page's `api.request(action, values)` resolves to `{text, data}`; existing tab modules that
  read only `text` keep working.
- Reply events stay in the event log like any `assist_result` (bounded by `EVENTS_KEPT`); a page
  that opens later does not replay old data answers into a tab (backfill skips `data`).
- The add-in hook docstring and the chat README describe the new field.

### 2. bambu router: views

- New action `view` with values `{name, ...params}`. `VIEWS` maps a name to a service path template
  and parameter checks, e.g. `spools` → `/v1/spools` (`all` bool), `spool` → `/v1/spools/{id}`
  (`id` positive int), `lines` → `/v1/catalogue/lines`, `line` → `/v1/catalogue/lines/{id}` (`id`
  slug regex). Anything else is refused. The answer is `{"text": "ok", "data": <service JSON>}`.
- The pushed state keeps the snapshot (printer, slots, jobs, history, tasks), files and thumbs.
  `spools` leaves the pushed state (the page asks for it); `models` stays pushed until «Модели» is
  ported (then it moves too).
- Writes stay explicit actions (`spool`, `weigh`, `slot`, `slotsend`, `dry`, `drystop`) with their
  checks; `spool` accepts the new KB fields (below). After a write the router answers with
  `data: {"spool": <card>, "spools": <list>}` (builder's call, builder check Q5: two cheap GETs on the
  server, the page needs no second round trip; slots and badges in the snapshot follow by the push
  that a write already triggers).

### 3. bambu-service: view routes

- `GET /v1/spools` as today plus per spool `badges` (list of `low`, `dry_due`, `no_calibration`,
  `no_line`) and `last_dried_on`.
- `GET /v1/spools/{id}`: the spool with every KB field (line_id, spool_kind, tare and its source,
  batch, colour_slug, seller, bought_on, low_stock_g, last_dried_on), `print_as` (preset name and
  resolved values with their source layer and date, from `filament_resolve.resolve` for the current
  nozzle), the line summary (when linked) and the last 10 weighings. A key no layer overrides shows
  "базовый пресет <base name>" without a number (builder's call, builder check Q2: base values live
  only in Studio on the PC, and opening a card must not wake it). Unverified catalogue values appear
  in the line summary marked "справка, не применяется", never in `print_as`.
- `GET /v1/catalogue/lines`: id, brand, name, material, variant tags, local or repo (compact, for
  the picker). `GET /v1/catalogue/lines/{id}`: one line in full (maker values, spool kinds and tare,
  drying, hygroscopic, tips, sources, verified).
- `POST /v1/spools/{id}` accepts `line_id`, `spool_kind`, `batch`, `colour_slug`, `seller`,
  `bought_on`, `low_stock_g` with the same validation as the MCP `update_spool` (shared function,
  not a copy).
- Clearing (builder's call, builder check Q4: a wrong line must be fixable in the tab): the edit
  takes `clear: [field, ...]` for `line_id` (unlinks, the spool goes back to its hand-set preset),
  `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g` (back to the service
  default). The shared function and the MCP `update_spool` gain the same `clear` parameter.
- The slot snapshot (`/v1/snapshot` slots) gains the same `badges` per slot's spool.

### 4. The tab app

- Source in `multiclaude/addon/tab/` (Preact, Vite, TypeScript builder's call), output one module
  `multiclaude/addon/relay-public/print.js` (committed, with a CI check that it matches a fresh
  build), plus the existing `viewer.js`, `toolpath.js` loaded by it as today.
- The shell: a header with the printer's state, segment control «Принтер / Модели / Склад», a
  toast, a bottom sheet, theme from `Telegram.WebApp.themeParams` (light and dark), styles scoped
  under the tab's root class so the chat page's CSS does not leak in or out.
- «Принтер» and «Модели»: the current code moves into the shell as legacy views mounted into a
  container. «Принтер» uses `slotPanel`, `picker` and `dryCards` from `spools.js` (builder check
  Q1): those stay in a trimmed `spools.js` until «Принтер» is ported, and `picker` reads the
  spool list through `view spools` instead of the pushed state. The stock list and card code of
  `spools.js` is retired.
- «Склад» in Preact: list with search, material chips, badges, retired toggle, new spool; the spool
  card with the KB blocks above, editing, weigh, retire/restore. Slot actions and the drying cards
  stay in «Принтер» as today.
- Russian text in the UI, no em dash or semicolon.

### 5. Order and PRs

1. multiclaude: data answers (router add-in, relay worker, relay page, tests).
2. bambu-mcp: service view routes and KB fields on edit, router `view`, tab shell with legacy views,
   «Склад» in Preact without the KB blocks (parity), build and CI check.
3. bambu-mcp: KB items 1-4 in «Склад».

Deploy per PR on the owner's word: multiclaude router restart and `assistant relay deploy`, then
the bambu service and router (`install.sh`) and relay deploy again.

## Constraints

- The tab module is public: no secrets, no addresses (relay serves it to anyone with the URL).
- Router code is stdlib only and never imports `bambu_mcp` (`client.py`).
- Node is a dev dependency only (build on the PC or CI); workshop never needs it.
- Owner-facing text Russian, code and docs English, changelog fragments per PR, branches from `dev`.
- workshop RAM: nothing new runs there.

## Left to the builder

- Exact component set and styling within "native to Telegram".
- TypeScript or plain JS for the tab source.
- How the legacy «Принтер»/«Модели» code is wrapped (as long as behaviour is unchanged).
- The exact list of resolved keys shown in "Печатать будет так" beyond the six named.
