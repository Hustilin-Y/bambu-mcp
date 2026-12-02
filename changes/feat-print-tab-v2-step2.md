### Added
- Print tab v2, step 2 (spec `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`): the tab is now a Preact shell built with Vite from `multiclaude/addon/tab/` into `multiclaude/addon/relay-public/print.js` (committed build output, CI checks it matches a fresh `npm ci && npm run build`, under 60 KB gzip). A header with the printer's state, the segments «Принтер / Модели / Склад», a toast, theme colours from Telegram's `themeParams` (light and dark), every style scoped under `.bambu-tab`.
- Router action `view`: a read for the tab, answered as `{text, data}` with the service's JSON. Only the declared views and value types pass (`spools` with `all`, `spool` with a numeric `id`, `lines`, `line` with a slug `id`), anything else is refused before any HTTP call.
- «Склад» in Preact at parity with the old page: list with search (number, brand, colour), material chips, the retired toggle, «+ Новая катушка» prefilled from the newest spool of the material, the 16-colour palette and an own colour, edit, «Полная катушка», weighing with the drift note, retire with one confirm, restore, the big «№N» after adding. It reads `view spools` when it opens and after the toggle, takes the fresh list a write answers with, and on a failed read shows the router's Russian error and keeps the last list. Telegram's back button closes a spool's card.
- Owner check list: `docs/print-tab-v2-step2-check.md`.

### Changed
- The pushed tab state no longer carries the inventory. The `spool` and `weigh` actions answer with `data: {spool, spools}` (the fresh list, retired spools included).
- The slot picker in «Принтер» asks `view spools` itself when it opens: «Загружаю катушки…» until the answer, the router's error with «Повторить» on a failure, never an empty list while loading.
- «Принтер» and «Модели» are the previous views (`legacy-print.js`) mounted in the shell. `spools.js` keeps only the slot controls, the picker and the AMS drying cards. Start, resume and stop paths are unchanged.

### Fixed
- The tab keeps the chat page's font for the legacy views, the sheet backdrop has a fallback colour for WebViews without `color-mix()`, a segment switch that fails to send is no unhandled rejection, and a state replayed at mount no longer draws the printer page (and asks its thumbnails) before the chosen segment.

### Deploy
- First deploy the multiclaude data answers (print tab v2 step 1, `{text, data}` for tab requests): without it the tab gets no `data` and «Склад» stays empty.
- Then run `multiclaude/install.sh` and restart the router (the router changed), and `assistant relay deploy` for the tab (`relay-public/print.js`, `legacy-print.js`, `spools.js`). No `bambu-service` restart: the service code did not change.
