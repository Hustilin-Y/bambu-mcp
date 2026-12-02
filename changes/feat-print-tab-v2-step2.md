### Added
- Print tab v2, step 2 (spec `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`): the tab is now a Preact shell built with Vite from `multiclaude/addon/tab/` into `multiclaude/addon/relay-public/print.js` (committed build output, CI checks it matches a fresh `npm ci && npm run build`, under 60 KB gzip). A header with the printer's state, the segments «Принтер / Модели / Склад», a toast, theme colours from Telegram's `themeParams` as the chat page maps them (page on `secondary_bg_color`, cards on `section_bg_color` or `bg_color`, light and dark), every style scoped under `.bambu-tab`. The chat host's English errors for a tab request (too many requests, answer too large and the like) show in Russian.
- Router action `view`: a read for the tab, answered as `{text, data}` with the service's JSON. Like the old `spools` read it does not speed up the printer polling. Only the declared views and value types pass (`spools` with `all`, `spool` with a numeric `id`, `lines`, `line` with a slug `id`), anything else is refused before any HTTP call.
- «Склад» in Preact at parity with the old page: list with search (number, brand, colour), material chips, the retired toggle, «+ Новая катушка» prefilled from the newest spool of the material, the 16-colour palette and an own colour, edit, «Полная катушка», weighing with the drift note, retire with one confirm, restore, the big «№N» after adding. It reads `view spools` when it opens and after the toggle, takes the fresh list a write answers with, and on a failed read shows the router's Russian error and keeps the last list. Telegram's back button closes a spool's card.
- Owner check list: `docs/print-tab-v2-step2-check.md`.

### Changed
- The pushed tab state no longer carries the inventory. The `spool` and `weigh` actions answer with `data: {spool, spools}` (the fresh list, retired spools included), `weigh` also with `data.weigh` (`{spool, warn, note}`), and a slot put with its tips in `data.tips`: the chat host passes only `text`, `error` and `data` of an answer to the page.
- On «Склад» a start or stop confirmation floats at the bottom edge of the screen over the list, with room under the list so its last rows stay reachable.
- The slot picker in «Принтер» asks `view spools` itself when it opens: «Загружаю катушки…» until the answer, the router's error with «Повторить» on a failure, never an empty list while loading.
- «Принтер» and «Модели» are the previous views (`legacy-print.js`) mounted in the shell. `spools.js` keeps only the slot controls, the picker and the AMS drying cards. Start, resume and stop paths are unchanged.

### Fixed
- The first tip under a slot after a put («Совет: …», filament KB stage 4) never reached the page: the router sent it as a top-level `tips` key, which the chat host drops. It is in `data.tips` now.
- The tab keeps the chat page's font for the legacy views, the sheet backdrop has a fallback colour for WebViews without `color-mix()`, a segment switch that fails to send is no unhandled rejection, and a state replayed at mount no longer draws the printer page (and asks its thumbnails) before the chosen segment.

### Deploy
- The multiclaude data answers (print tab v2 step 1, `{text, data}` for tab requests) go first (already deployed): without them the tab gets no `data` and «Склад» stays empty.
- Then run `multiclaude/install.sh` and restart the router (the router changed), and `assistant relay deploy` for the tab (`relay-public/print.js`, `legacy-print.js`, `spools.js`). No `bambu-service` restart: the service code did not change.
