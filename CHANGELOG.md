# Changelog

All notable changes to bambu-mcp. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Every PR into `dev` adds a fragment in [`changes/`](changes/) instead of editing this file. The release PR `dev` → `main` folds the fragments (and anything still under "Unreleased") into a dated section.

## [Unreleased]

### Added
- Filament knowledge base, stage 1: a catalogue, weighing against a tare, and a weigh field in the Склад tab.
  - Catalogue (`bambu_mcp.catalogue`): validated brand/product lines with spool kinds and tares, loaded from TOML. Ships 33 SUNLU and 9 ELEGOO lines imported from SpoolmanDB (`scripts/import_spoolmandb.py`, commit pinned in `catalogue/data/SOURCES.md`). The 16 core lines (PLA, PLA+, PETG, Silk, Matte, High Speed of both brands) are researched: maker temperatures and drying, tare per spool kind from the maker (ELEGOO) or community weighings (SUNLU, to be replaced by measured values), Studio base preset and `tray_info_idx`, AMS notes, sources.
  - Store schema v19: spools gain `line_id`, `spool_kind`, `tare_g`, `tare_source`, `batch`, `seller`, `bought_on`. New tables `weighings` and `catalogue_local` (the owner's layer: overrides built-in lines key by key and spool kinds one by one, or adds a whole line). An invalid local entry is skipped and logged, never failing the tab or the spool tools, and `catalogue_lines` names it under `broken`. An invalid built-in catalogue fails the service start, naming the file and line.
  - Weighing (`bambu_mcp.weighing.weigh`): remaining grams = scale reading minus the spool's tare, stored as a weighing. Warns when the gap from the book exceeds `drift_warn_g` (15 g) or `drift_warn_pct` (5 %) of the booked grams, with a Russian note on likely causes. Also warns when the remaining exceeds the spool's net by more than that threshold (likely a wrong tare or spool kind). Refuses no tare, a reading below the tare, a retired spool and a reading outside 0..12000 g, the Russian text naming the grams («Вес 150 г меньше тары катушки 189 г»).
  - MCP tools: `catalogue_lines`, `catalogue_line`, `add_catalogue_line` (local layer, validated), `weigh_spool`, `spool_weighings`, `set_spool_tare` (`update_line_default` writes the measured tare into the local catalogue). `add_spool` and `update_spool` take `line_id`, `spool_kind`, `batch`, `seller`, `bought_on`. With `line_id`, `add_spool` fills brand, material, net, tare, `tray_info_idx` and the nozzle range from the line, so the spool can go to `load_spool` (without it brand, material and net_g stay required, given values win). `update_spool` to a new line or kind drops a catalogue tare so the spool follows the new kind's, a measured tare stays. `set_spool_tare(update_line_default=true)` also gives the measured tare to the line's other spools of that kind holding a catalogue tare (`updated_spools`). `spools` lists the new fields plus `effective_tare_g` and `effective_tare_source` (the spool's own tare, else its line's), and a spool's `tare_source` is only `catalogue` or `measured`. `remove_catalogue_line` deletes a local entry (destructive, idempotent).
  - Склад tab: a spool card has «Вес с катушкой, г» and «Взвесить», with a result line and the drift note. The button is off while its weighing runs. `POST /v1/spools/{id}/weigh` takes `{gross_g}` and answers `{spool, warn, note}` (409 with the Russian refusal, 400 for a bad number, 404 unknown spool). The router add-in has a `weigh` action. Assistant rules (`multiclaude/addon/rules.md`) cover weighing and adding spools from a line. Acceptance steps: `docs/filament-kb-stage1-check.md`.
  - Deploy: restart `bambu-service` (migrates the store to v19, only while the printer does not print). Run `multiclaude/install.sh` to copy the router module, the rules and `relay-public/`, then `assistant relay deploy` for the tab (`spools.js`), which restarts the router.

### Changed
- Multi-colour printing is checked live on the P2S (the Чукі paw, print 27): `multi_filament` is out of `unverified` in `p2s.toml`, and the start confirmation no longer warns «Многоцветная печать ещё не проверена». The A1 profile keeps it unverified.

### Fixed
- Ready 3MF: a text member that is not UTF-8 (UTF-16 with or without a BOM, NUL bytes) is refused, so the DOCTYPE check cannot be dodged by an encoding. A file with more than 2000 members or over 256 MB unpacked in total is refused.
- Multi-colour proposal: a refused «Цвет N: сменить слот» press, or one for a colour the job does not print, answers with a message instead of only a log line. With many colours the «Цвет N» buttons stay within the 24-button limit, the goal rows give way first.
- Multi-colour start confirmation: the second line gives only the time and grams («Всего …»), the slot of each colour is in the «🎨 Цвет N» lines.
- A spool colour that is not `#RRGGBB` refuses a multi-colour proposal or slice with the spool number and the `update_spool` call that fixes it, instead of a generic slice failure.
- A multi-colour kit print whose plate was unknown at the start takes the grams of the plate learnt at the end, per filament (the single-colour path already did).
- `test_ready_3mf_outside_root_refused` no longer fails where symlinks need a privilege: the symlink case is its own test and is skipped there.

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
