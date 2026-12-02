# Changelog

All notable changes to bambu-mcp. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Every PR into `dev` adds a fragment in [`changes/`](changes/) instead of editing this file. The release PR `dev` → `main` folds the fragments (and anything still under "Unreleased") into a dated section.

## [Unreleased]

## 2026-12-02

### Added
- Filament knowledge base, stage 1: a catalogue, weighing against a tare, and a weigh field in the Склад tab.
  - Catalogue (`bambu_mcp.catalogue`): validated brand/product lines with spool kinds and tares, loaded from TOML. Ships 33 SUNLU and 9 ELEGOO lines imported from SpoolmanDB (`scripts/import_spoolmandb.py`, commit pinned in `catalogue/data/SOURCES.md`). The 16 core lines (PLA, PLA+, PETG, Silk, Matte, High Speed of both brands) are researched: maker temperatures and drying, tare per spool kind from the maker (ELEGOO) or community weighings (SUNLU, to be replaced by measured values), Studio base preset and `tray_info_idx`, AMS notes, sources.
  - Store schema v19: spools gain `line_id`, `spool_kind`, `tare_g`, `tare_source`, `batch`, `seller`, `bought_on`. New tables `weighings` and `catalogue_local` (the owner's layer: overrides built-in lines key by key and spool kinds one by one, or adds a whole line). An invalid local entry is skipped and logged, never failing the tab or the spool tools, and `catalogue_lines` names it under `broken`. An invalid built-in catalogue fails the service start, naming the file and line.
  - Weighing (`bambu_mcp.weighing.weigh`): remaining grams = scale reading minus the spool's tare, stored as a weighing. Warns when the gap from the book exceeds `drift_warn_g` (15 g) or `drift_warn_pct` (5 %) of the booked grams, with a Russian note on likely causes. Also warns when the remaining exceeds the spool's net by more than that threshold (likely a wrong tare or spool kind). Refuses no tare, a reading below the tare, a retired spool and a reading outside 0..12000 g, the Russian text naming the grams («Вес 150 г меньше тары катушки 189 г»).
  - MCP tools: `catalogue_lines`, `catalogue_line`, `add_catalogue_line` (local layer, validated), `weigh_spool`, `spool_weighings`, `set_spool_tare` (`update_line_default` writes the measured tare into the local catalogue). `add_spool` and `update_spool` take `line_id`, `spool_kind`, `batch`, `seller`, `bought_on`. With `line_id`, `add_spool` fills brand, material, net, tare, `tray_info_idx` and the nozzle range from the line, so the spool can go to `load_spool` (without it brand, material and net_g stay required, given values win). `update_spool` to a new line or kind drops a catalogue tare so the spool follows the new kind's, a measured tare stays. `set_spool_tare(update_line_default=true)` also gives the measured tare to the line's other spools of that kind holding a catalogue tare (`updated_spools`). `spools` lists the new fields plus `effective_tare_g` and `effective_tare_source` (the spool's own tare, else its line's), and a spool's `tare_source` is only `catalogue` or `measured`. `remove_catalogue_line` deletes a local entry (destructive, idempotent).
  - Склад tab: a spool card has «Вес с катушкой, г» and «Взвесить», with a result line and the drift note. The button is off while its weighing runs. `POST /v1/spools/{id}/weigh` takes `{gross_g}` and answers `{spool, warn, note}` (409 with the Russian refusal, 400 for a bad number, 404 unknown spool). The router add-in has a `weigh` action. Assistant rules (`multiclaude/addon/rules.md`) cover weighing and adding spools from a line. Acceptance steps: `docs/filament-kb-stage1-check.md`.
  - Deploy: restart `bambu-service` (migrates the store to v19, only while the printer does not print). Run `multiclaude/install.sh` to copy the router module, the rules and `relay-public/`, then `assistant relay deploy` for the tab (`spools.js`), which restarts the router.
- Filament knowledge base, stage 2: calibrations and generated filament presets. A spool linked to a catalogue line is now sliced with its own `BMCP ...` preset: a Studio base (the vendor preset, or the matching Generic one when the base is missing, e.g. SUNLU on P2S) plus values layered from verified catalogue data and the line, colour, batch and spool calibrations. Single and multi-colour jobs are covered, jobs of unlinked spools send the same request as before.
- Migration 20 (schema v20): table `calibrations` (flow, pressure advance, temperatures and other registry keys per line, colour, batch or spool, per printer, nozzle diameter and type, history kept) and `spools.colour_slug`. Existing rows are untouched.
- `bambu_profiles.filament_keys`: the registry of Studio filament preset keys with value ranges, shared by the service and the slice-agent. `bambu_mcp.filament_resolve` resolves a spool or a line to its preset name, base, layered values with their sources and Russian notes.
- MCP tools: `calibration_add`, `calibrations`, `calibration_set_active`, `calibration_resolve`, `studio_presets_scan`, `studio_preset_import` (stores a Studio preset's registry values as a calibration and names the keys it did not carry over) and `export_presets` (writes BMCP presets into Studio, opt-in: needs `spool_id` or `line_id`). `add_spool` and `update_spool` take `colour_slug`.
- The print proposal says per filament which preset it slices with and where the values come from, e.g. «Пресет BMCP SUNLU PETG black @P2S 0.4: поток 0.98 и K 0.025 из калибровки 03.12, остальное из Generic PETG», plus the resolver notes. An unlinked spool reads «ручной пресет …, без калибровки из базы».
- slice-agent: resolves any filament preset with the printer's suffix as a base on demand (cached in `profiles_dir`, dropped by `slice-agent flatten`), accepts per-filament override values and preset names (`filament_overrides`, `filament_names`, 400 `bad filament override: <key>` before slicing), and serves `GET /filament-bases`, `GET /studio-presets` and `POST /studio-presets/export`. Export writes only `BMCP *.json` into the Studio account folder (`studio_user_dir` in the config, else the only numeric folder) and refuses with 409, writing nothing, on any ambiguity. It never deletes and writes no `.info` file. A request without the new fields slices exactly as before.
- Assistant rules for calibrations, Studio import and export. Owner check list: `docs/filament-kb-stage2-check.md`. PC update steps in `deploy/slice-agent/README.md`.
- Filament knowledge base, stage 4: spool care. Migration 21 (schema v21) adds `spools.last_dried_on`, `spools.low_stock_g` and `spools.low_notified_at`. Existing rows are untouched, the migration runs on the service restart (restart only while the printer is idle).
- Catalogue: lines carry owner `tips` (short Russian hints) and a `hygroscopic` level (`low`, `medium`, `high`). A line without a stated level takes its material's default. The 16 researched ELEGOO and SUNLU lines all use the material default (no maker states a level), and their tips hold no plate or glue advice because the sources have none.
- Drying dates: `dry_ams` without `temp` and `hours` takes them from the loaded spools' catalogue lines (lowest `dry_c`, longest `dry_h`, clamped to the printer's range), a spool without a line or values uses its material preset. A run that ends by itself sets `last_dried_on` to today on every active spool mapped to the unit, a run you stop does not count. New MCP tool `mark_dried(spool_id, dried_on?)` records a drying outside the AMS (oven, dryer box). `spools` shows `last_dried_on` and `low_stock_g`.
- Daily drying reminder: one Telegram message per day, at or after `dry_remind_hour` (owner's time), listing the spools in AMS slots whose hygroscopic level (the spool's line, or its material when it has no line) is `high` or `medium` and whose last drying is older than `dry_remind_days_high` / `dry_remind_days_medium` days or unknown. Nothing is sent when nothing is due.
- Low-stock notice: one Telegram message when a spool's remaining grams fall to its threshold (`low_stock_g` in `config.toml`, per-spool override via `add_spool` / `update_spool`, 0 turns it off). The message names the remaining grams and the last purchase. It fires once per fall: the mark clears when the spool is above the threshold again. Checked after weighings, grams edits, print bookings and every 10 minutes.
- Tips: `load_spool` returns the spool line's `tips`, the Mini App shows the first tip under the slot after a spool is put there, and a print proposal adds one «Совет:» line per filament line. A tips failure never blocks a proposal or a slot put.
- Config keys in `config.toml`: `dry_remind_days_high` (7), `dry_remind_days_medium` (21), `dry_remind_hour` (10), `low_stock_g` (150).
- Assistant rules for `mark_dried`, drying defaults, tips and the reminder context. Owner check list: `docs/filament-kb-stage4-check.md`.
- A CAD manifest may carry `profile.layer_mm` (the layer height the part was built for) and `profile.layer_locked` (why its geometry needs exactly that layer: magnet pockets, bridges one layer thick). A locked layer is kept in every slice and in every evaluation variant, over the goal's base point, a chosen variant and the last job; only the owner's own `layer_height` wins. The proposal says "📐 слой 0.2 мм задан моделью: …", or warns when the owner chose another layer. Both fields are optional: older manifests read as before.
- Filament KB stage 5 decisions (calibration plates) in the knowledge base spec, with plans for cad-workshop (models) and bambu-mcp (calibration runs).
- Print tab v2 spec and plans: data answers for tab requests, a Preact shell, the filament knowledge base in «Склад».
- `docs/roadmap.md`: planned stages, their status and order.
- Print tab v2, step 2 (spec `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`): the tab is now a Preact shell built with Vite from `multiclaude/addon/tab/` into `multiclaude/addon/relay-public/print.js` (committed build output, CI checks it matches a fresh `npm ci && npm run build`, under 60 KB gzip). A header with the printer's state, the segments «Принтер / Модели / Склад», a toast, theme colours from Telegram's `themeParams` as the chat page maps them (page on `secondary_bg_color`, cards on `section_bg_color` or `bg_color`, light and dark), every style scoped under `.bambu-tab`. The chat host's English errors for a tab request (too many requests, answer too large and the like) show in Russian.
- Router action `view`: a read for the tab, answered as `{text, data}` with the service's JSON. Like the old `spools` read it does not speed up the printer polling. Only the declared views and value types pass (`spools` with `all`, `spool` with a numeric `id`, `lines`, `line` with a slug `id`), anything else is refused before any HTTP call.
- «Склад» in Preact at parity with the old page: list with search (number, brand, colour), material chips, the retired toggle, «+ Новая катушка» prefilled from the newest spool of the material, the 16-colour palette and an own colour, edit, «Полная катушка», weighing with the drift note, retire with one confirm, restore, the big «№N» after adding. It reads `view spools` when it opens and after the toggle, takes the fresh list a write answers with, and on a failed read shows the router's Russian error and keeps the last list. Telegram's back button closes a spool's card.
- Owner check list: `docs/print-tab-v2-step2-check.md`.
- Print tab v2, step 3 (the filament knowledge base in «Склад»): `update_spool` gains `clear`, a list of `line_id`, `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g` to empty. Clearing `line_id` also clears `spool_kind` and a catalogue tare (a measured tare and `colour_slug` stay). A field cannot be given and cleared in one call.
- The tab's spool edit route (`POST /v1/spools/{id}`) takes the knowledge-base fields (`line_id`, `spool_kind`, `batch`, `seller`, `bought_on`, `colour_slug`, `low_stock_g`) and `clear`, with the same checks as `update_spool` (one shared function, `spool_edit.check_kb_fields`). A refusal is a 422 with a Russian `error`.
- `GET /v1/spools/{id}`: the spool card for the tab. Every spool field with the knowledge-base ones, `print_as` (the preset a slice would use for the printer's current nozzle, the six shown keys with their value and source: a calibration with its date, the catalogue, or "базовый пресет <base>" without a number), the line summary and the last 10 weighings. Opening a card never wakes the PC. A spool whose line is gone says «линейка <id> не найдена».
- `GET /v1/catalogue/lines` (compact list for the line picker: id, brand, name, material, tags, local) and `GET /v1/catalogue/lines/{id}` (one line in full, an unverified line's maker values under `reference`, "справка, не применяется"). An unknown id is a 404 with a Russian `error`.
- Spool badges: `low`, `dry_due` (the drying reminder's rule, for any active spool), `no_calibration` (linked, no calibrated value for the current nozzle), `no_line`. In `GET /v1/spools` entries (with `last_dried_on`), in the card and per slot spool in `/v1/snapshot`.
- «Склад» in the tab shows the knowledge base: the spool card has «Линейка» (search over the catalogue's lines, «Отвязать», «Сменить»), the spool kind from the line's kinds, the tare with its source, batch, colour slug, seller, purchase date and the «мало» threshold, then «Печатать будет так» (preset, values with their source, the service's notes, "ручной пресет, без калибровки из базы" for an unlinked spool), the line summary (maker values, unverified ones marked «справка, не применяется» and «не проверено», drying, hygroscopic level, tips, sources as links) and the last weighings («ещё не взвешивали» when none). Stock rows and the card header show the badges «мало», «пора сушить» (with the last drying date), «нет калибровки», «без линейки». A save that changes the knowledge-base fields keeps the card open with the fresh blocks.
- The «Принтер» slot strip shows the slot spool's badges: a mark on the chip, the labels in the slot's line.

### Changed
- Multi-colour printing is checked live on the P2S (the Чукі paw, print 27): `multi_filament` is out of `unverified` in `p2s.toml`, and the start confirmation no longer warns «Многоцветная печать ещё не проверена». The A1 profile keeps it unverified.
- Development moves to the `dev` branch: work branches start from `dev` and PRs target it, only `dev` merges into `main` (with a merge commit). Changelog entries are fragments in `changes/`, folded into `CHANGELOG.md` by the release PR.
- AMS drying is checked live on the P2S (D1 to D4, 2026-12-01): `ams_drying` is out of `unverified` in `p2s.toml`, so the P2S profile has nothing unverified left. Results are in `docs/miniapp-spool-inventory-check.md`.
- A slice-agent older than this release fails a linked spool with «обнови slice-agent на ПК: он не знает пресеты из базы», unlinked spools still slice. Update the agent on the PC (a restart must also kill the old python child on port 11436, see `deploy/slice-agent/README.md`).
- Calibrations for high-flow nozzles are stored but not applied yet: slicing uses the standard nozzle ones.
- A spool linked to a catalogue line in stage 1 now slices on its line's base with the generated preset, its hand `filament_preset` no longer applies to slicing.
- `calibration_resolve` lists an unverified line's catalogue values as `catalogue_reference` (shown, never applied).
- The proposal reads «всё из <base>» when a filament has no value over its base.
- First run after deploy: spools already at or below the low-stock threshold are stamped silently (meta `low_stock_baseline`), so there is no burst of notices for them. Only a later fall under the threshold notifies.
- The AMS drying preset in the Mini App and `dry_ams` use the same line-based defaults.
- The pushed tab state no longer carries the inventory. The `spool` and `weigh` actions answer with `data: {spool, spools}` (the fresh list, retired spools included), `weigh` also with `data.weigh` (`{spool, warn, note}`), and a slot put with its tips in `data.tips`: the chat host passes only `text`, `error` and `data` of an answer to the page.
- On «Склад» a start or stop confirmation floats at the bottom edge of the screen over the list, with room under the list so its last rows stay reachable.
- The slot picker in «Принтер» asks `view spools` itself when it opens: «Загружаю катушки…» until the answer, the router's error with «Повторить» on a failure, never an empty list while loading.
- «Принтер» and «Модели» are the previous views (`legacy-print.js`) mounted in the shell. `spools.js` keeps only the slot controls, the picker and the AMS drying cards. Start, resume and stop paths are unchanged.
- The router's `spool` action forwards `line_id`, `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g` and `clear`. The chat host passes only strings to the add-in, so `clear` comes from the page comma-separated ("line_id,seller"): the router checks every name against its copy of `spool_edit.CLEARABLE` (a test keeps them equal), refuses an unknown one in Russian without calling the service, and posts a JSON list.
- After a `spool` or `weigh` write the router's `data.spool` is the spool's card (`GET /v1/spools/{id}`), not its list entry. `data.spools` stays the list. A card that can't be read gives `data.spool: null` (the write went through).
- An extra row of «Печатать будет так» (a key beyond the six) is labelled in Russian from the chat's own word table (`messages.value_word`, now public), with the plate and "первый слой", "от", "до" where keys share a word. A key without a word shows «другой параметр пресета», never the raw key.
- The tab's spool edit reads the catalogue only when `line_id` or `spool_kind` is given: a broken local knowledge base no longer stops an edit of price or grams, and a line change then gets a Russian 422.
- The tab sets CSS `color-scheme` from Telegram's theme, so native date and select controls draw for the dark theme. The card's fields are off while a save is in flight.
- `bought_on` in the future is refused (`add_spool` and `update_spool` too), an empty `batch` or `seller` is refused (use `clear`).
- Print tab, from the owner's phone check of steps 2 and 3: a slot tile's «!» shows only for «мало» and «пора сушить» (something to do), «нет калибровки» and «без линейки» stay as words in the slot's line.
- The line summary's sources are folded under «Источники (N) ▸» and open on a tap.
- «Убранные ▸» under the stock list opens the retired spools as a list of their own (header «Убранные», back with «‹ Склад»), no longer mixed into the active list.

### Removed
- `update_spool(low_stock_default=true)`: an old call with `low_stock_default` is now ignored (the MCP server drops unknown arguments), the spool keeps its own threshold. Use `clear=["low_stock_g"]` to go back to the service default. `multiclaude/addon/rules.md` says so.

### Fixed
- Ready 3MF: a text member that is not UTF-8 (UTF-16 with or without a BOM, NUL bytes) is refused, so the DOCTYPE check cannot be dodged by an encoding. A file with more than 2000 members or over 256 MB unpacked in total is refused.
- Multi-colour proposal: a refused «Цвет N: сменить слот» press, or one for a colour the job does not print, answers with a message instead of only a log line. With many colours the «Цвет N» buttons stay within the 24-button limit, the goal rows give way first.
- Multi-colour start confirmation: the second line gives only the time and grams («Всего …»), the slot of each colour is in the «🎨 Цвет N» lines.
- A spool colour that is not `#RRGGBB` refuses a multi-colour proposal or slice with the spool number and the `update_spool` call that fixes it, instead of a generic slice failure.
- A multi-colour kit print whose plate was unknown at the start takes the grams of the plate learnt at the end, per filament (the single-colour path already did).
- `test_ready_3mf_outside_root_refused` no longer fails where symlinks need a privilege: the symlink case is its own test and is skipped there.
- Preset copies sent to the Studio CLI over a multi-variant base (Studio 02.x P2S Generic presets) keep a full-length list per variant key: the override at the `Direct Drive Standard` position, the base's own values elsewhere. Before, a one-element list replaced the three variants. Export to Studio puts the override at the Standard index too.
- Before the PC has reported its bases, a proposal on a vendor base notes that the base may change to Generic.
- Verified catalogue values (nozzle range, density) are checked against the registry, a bad one names the line.
- slice-agent: `GET /filament-bases` skips a damaged preset instead of failing with 500, and every preset JSON is read with a BOM allowed.
- Drying reminder: a composite or variant material (PA-CF, PAHT-CF, PA12, PET-CF, PETG-HF) takes its base polymer's hygroscopic level instead of falling to `low` and never being reminded.
- `update_spool` takes `low_stock_default=true` to drop a spool's own low-stock threshold, so the service default applies again.
- A test string with an invalid escape sequence no longer raises a SyntaxWarning.
- The first tip under a slot after a put («Совет: …», filament KB stage 4) never reached the page: the router sent it as a top-level `tips` key, which the chat host drops. It is in `data.tips` now.
- The tab keeps the chat page's font for the legacy views, the sheet backdrop has a fallback colour for WebViews without `color-mix()`, a segment switch that fails to send is no unhandled rejection, and a state replayed at mount no longer draws the printer page (and asks its thumbnails) before the chosen segment.
- Print tab: «Принтер» and «Модели» inside the v2 shell no longer sit on a darker band than the header and segments. The legacy rule that puts the whole tab on the page colour now also matches the shell (`.addon-tab:has(> .bambu-tab)`).
- Owner checks still open for print tab step 2 are in `docs/backlog.md`. The step 2 check list names `dev`, the branch the server runs.

### Deploy
- Restart `bambu-service` while the printer is idle (migration 21), run `multiclaude/install.sh` (router and rules changed) and `assistant relay deploy` (`multiclaude/addon/relay-public/spools.js` changed).
- The multiclaude data answers (print tab v2 step 1, `{text, data}` for tab requests) go first (already deployed): without them the tab gets no `data` and «Склад» stays empty.
- Then run `multiclaude/install.sh` and restart the router (the router changed), and `assistant relay deploy` for the tab (`relay-public/print.js`, `legacy-print.js`, `spools.js`). No `bambu-service` restart: the service code did not change.

## 2026-12-01

### Added
- Jobs from a ready 3MF (MakerWorld, Printables): MCP `create_job_from_3mf(path, name?)` inside the new `ready_3mf_root`, and `bambu-mcp upload --3mf FILE`. The author's print settings are dropped, geometry, filament assignments and colour paint kept; a file that changes colour by layer or by height range is refused. Manifests gain an optional `filaments` list (root and per plate) for multi-colour jobs; schema stays 1 (#37).
- Multi-colour jobs get a slot per filament: picked by material, then nearest colour, never two filaments in one slot unless the owner says so. `propose_job` and `slice_job` take `slots` {"<filament>": slot}; the proposal lists each colour with its slot and a «Цвет N: сменить слот» button. The Print tab's job shows `filaments` read-only. Single-colour jobs are unchanged (#38).
- Multi-colour slicing: the service sends a preset and a colour per declared filament (`filaments`, `colors`); slice-agent loads copies of the presets with the slot colours, a prime tower on and supports in the current filament. An older slice-agent is named in the failure text («обнови slice-agent на ПК»). Update slice-agent on the PC before slicing a multi-colour job (#39).
- Multi-colour starts: `project_file` maps each declared filament (`ams_mapping` per filament, -1 and 255/255 for unused ones), and the publish guard rebuilds and checks such payloads too. The slice result records each filament's slot; pre-flight checks each slot («Цвет N: …»), sums grams per spool and refuses the external spool; the gate hash binds the whole mapping (single-slot hashes unchanged). The confirmation lists «🎨 Цвет N → слот» and warns while `multi_filament` is unverified in the profile (docs/multicolor-golden-test.md) (#40).
- Multi-colour prints in the journal: grams, plastic cost and deduction per filament and its spool (`print_spools`, migration 18); the print row keeps the totals and the first filament's spool. A failed print keeps each filament's share; without a percent every spool gets its plastic back. `print_history` rows list `spools`, and `update_print(filament_index=…)` corrects one filament (#41).

### Fixed
- A multi-colour print ending without a percent no longer deducts its total from the feeding slot's spool; `update_print` on a multi-colour print needs `filament_index` for grams or spool (#42).
- Pre-flight checks only the filaments the plate prints with (kits, unused filaments at 0 g), and keeps the «нить внешней катушки в голове» stop (#42).
- Ready 3MF: per-layer G-code other than a pause is refused; a file using one filament other than its first prints through the slot mapping (#42).

## 2026-11-30

### Changed
- Every MCP tool declares all four hints (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) as explicit booleans. `openWorldHint` is false for all tools, and `idempotentHint` is true only where a repeated call changes nothing more. Raised by the M8ven Trust Index scan, and required by OpenAI's MCP directory (#32).
- Toolpath file format CWTP v2: each layer carries its real G-code layer number, so "слой N из M" stays right after thinning. Thinning always keeps a plate's top layer and gives up rather than keep layer 0 only. The tab still reads v1 files. Deploy the tab before slice-agent (#34).
- Spool cards list every place a spool is in (`slots`), for example «Слот 3, Внешняя». Retire and busy texts follow the spec form: «Убрать №12? Она уйдёт из слота 2», «№12 сейчас печатает из слота 2» (#34).

### Fixed
- Print tab: after a cancelled or failed print (the printer in FAILED) the plate rows' print buttons and the print bar were disabled, though the service starts from FAILED. They now follow `printBlocked`, which uses the service's start states (#31).
- Toolpaths: a kit plate left out for a too-big G-code says so instead of showing another plate. A slice whose toolpaths could not be fetched says there are none (`toolpath_failed`) instead of "появятся после новой нарезки". A lost 3D context offers to open the toolpaths again. `/v1/jobs/<id>/toolpath.bin` needs a job with a sliced file. `G91` makes E relative in the toolpath reader (#34).
- Spools: `net_g` below 1 g is refused, as the error text says. A new-spool refusal names the missing fields. A put into an AMS unit the printer does not see keeps no mapping (#34).
- Print tab: a focused input (Склад search, spool card fields) keeps focus and caret through a poll redraw (#34).
- AMS drying: the end text goes once per run when the status flaps. `cooling_temp` has an upper bound (150). Only the profile's AMS units get a drying card. Offline and UNKNOWN show their own reason. Stop is refused while stopping and is off while the service is down. «Останавливается» instead of «Останавливает». More tests for restarts, reports without dryer data and a stop while starting (#34).

## 2026-11-29

### Added
- Toolpaths in 3D in the Print tab: a sliced job's view gets "Модель · Траектории", with a layer slider, all layers or up to the current one, and chips for supports and infill. slice-agent builds a compact toolpath file (CWTP, at most 4 MB, thinned beyond) when bambu-service fetches it after a slice, and the service serves it as `/v1/jobs/<id>/toolpath.bin` (#28).
- This changelog (#24).
- Prints started elsewhere: pause and stop buttons also for prints without a task id (the printer screen), and the Print tab can resume them (#25).
- Grams and cost for prints started from Bambu Studio or the printer screen, read from the print's file on the USB stick and deducted from the slot's spool. When they can't be known, the history says why (`grams_note`) (#25).
- A Telegram message with a camera frame at 50% of a print, on by default (`halfway_message`, `halfway_min_left`), and a "📷 Снимок сейчас" button on the print's messages (#25).
- A "✅ Вытащил" message when the head still holds a strand from the external spool and the job is on an AMS slot (the P2S cannot retract it). A switch from AMS to the external spool only warns (#26).
- `docs/backlog.md`: open owner checks and deferred review findings (#22).
- Spool inventory in the Print tab: numbered spools, search, colour palette, grams, retire and restore (#21).
- AMS slot control from the tab: material, colour, putting a spool into a slot, a question when a spool is inserted (#21).
- AMS 2 Pro drying: start and stop from the tab and as MCP tools, per-material presets, a text when it ends. Listed in `unverified` until checked live (#21).
- Print tab UX rework in five steps: quick wins, a state-driven printer screen, a detail view with 3D on top, a start checklist with a fresh frame of the bed and the camera refreshing while printing, a models grid with pictures (#16, #17, #18, #19, #20).

### Changed
- Prints the service starts on the P2S record a timelapse, as prints from Bambu Studio do: `print_flags.timelapse` is on in the P2S profile. The printer keeps the video, and Bambu Studio lists it (#29).
- Phase 5 parts B (live camera) and C (the service fetching timelapses) are dropped for now (#29).
- Print tab redesign: a row per plate with icon buttons and a print bar for the plate shown, plate cards and tile filters, the status card with Pause, Snapshot and Stop in one row and slots in two columns, a model from «Модели» opens its newest job. Toolpath layers above the slider are drawn see-through (#30).
- MCP cost fields are currency-neutral: `cost_filament`, `cost_power`, `cost_total` instead of `cost_*_uah` (#23).

### Fixed
- Print tab: the first draw no longer crashes with a cached state (`detailJob` before initialization), and the print bar follows the plate picked in the 3D viewer instead of plate 1 (#30).
- Four deferred review minors in the add-in teardown, `install.sh` and the printer check (#23).
- An AMS start right after printing from the external spool no longer prints with the strand still in the head (#26).

## 2026-11-28

### Added
- Print tab phase 4: from a cad-workshop model to a print in the tab, slicing and variants with progress, printing while the PC sleeps (#15).
- Print tab phase 3: 3D view of every cad-workshop model from a light preview written at build (#13).
- Print tab phase 2: camera snapshots and plate pictures over R2 (#9).
- Print tab phase 1 in the multiclaude Mini App: status, slots, jobs, pause, resume, stop and start with in-tab confirmation (#7).
- `upload_to_printer` for printers kept in cloud mode (#11, by korsicheg).
- A text when a finished print has cooled enough to come off the plate, bed temperature in `printer_status` (#12, by korsicheg).
- P2S external spool, verified live, slot 0 in jobs (#14).
- Printer profiles (P2S, A1), external spool support and the multiclaude add-in (#5).

### Changed
- The add-in sets up beside a system unit and needs no `ALL` line on a core that finds add-ins (#8).

### Fixed
- A print start after a finished print is announced once, command echoes no longer change the state (#6).
- A1: external spool jobs, FTPS uploads without a false failure, the 0.6 nozzle (#10, by korsicheg).
- No print start while an AMS dries (#14).

## 2026-11-27

### Added
- Evaluation mode, print goals and the full cost: filament, power and amortization (#4).
- Print start behind a Telegram confirmation button (#3).
- Slicing on the PC through slice-agent, jobs, proposals and `load_spool` (#2).
- Printer monitor, Telegram notifications, print journal and the MCP server (#1).
