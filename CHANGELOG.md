# Changelog

All notable changes to bambu-mcp. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Every PR into `dev` adds a fragment in [`changes/`](changes/) instead of editing this file. The release PR `dev` → `main` folds the fragments (and anything still under "Unreleased") into a dated section.

## [Unreleased]

## 2026-12-10

### Added
- After a failed or cancelled print Telegram asks why, with buttons (adhesion, spaghetti, layer shift, extrusion, warping, supports, filament, owner, other); the answer is stored in the print journal (store migration 26: `prints.failure`, `prints.failure_note`).
- `update_print(failure=..., failure_note=...)` records the reason in words; `print_history` returns `failure` and `failure_note`.
- Auto resume (owner's decision 2026-12-10): a pause that is neither the owner's nor an emergency is resumed at once, without a question, and the owner is told ("⏸ Пауза: <reason>", "Продолжаю автоматически.", then "▶️ Печать продолжена автоматически: <reason>"). At most 3 times per print, never within 10 minutes of the previous one, the count kept in `meta` across restarts. A print found paused right after a start of the service is handled the same way. Settings `auto_resume` (default true) and `auto_resume_stages` (the resumable `stg_cur` codes, empty by default: the P2S power-loss pause is not known yet).
- Every report that brings PAUSE logs the printer's `stg_cur`, `mc_print_sub_stage`, `print_error` and HMS at INFO. The state keeps `mc_print_sub_stage` as `sub_stage`.
- Parts with copies (cad-workshop `COPIES`): the manifest's optional `copies` (1..50, a part only, equal to its plate's object count). Such a part is sliced with `--arrange 0` (the new optional `/slice` job field `"arrange": false`), so Studio keeps cad-workshop's layout and labels every copy (`M624`/`M625`, `slice_info.config`): the owner can skip a failed copy on the printer. The role map describes one copy: intake measures the first and checks the others, and the compiled copy gets an object per copy, each with the seam paint and its own modifiers, on plate 1. The proposal says «Копий на столе: N, любую можно пропустить на принтере». An older slice-agent fails such a job with «обнови slice-agent на ПК: он не умеет нарезать копии детали на своих местах».
- CI job `slice-agent-windows` on `windows-latest`: `uv run pytest -q tests/slice_agent` (runner tests included), since slice-agent runs on the owner's Windows PC.
- `tests/slice_agent/test_windows.py`: slice-agent's Windows branches without Studio. A toolpath file held open during a re-slice, the toolpath answer leaving no handle open, a re-slice over a sliced file held open (see Fixed), `runner.kill_tree` falling back to the direct child when `taskkill` fails, redaction ignoring case by default on Windows only, and a preset export in another letter case replacing its own file. The real-handle and real-case tests run on Windows only.
- Service tests for link drops over a print with booked grams: IDLE (grams back once, the unseen-end question, «Допечаталась» books them once), FINISH (one booking, no spool question), and another print after the drop (same file with another task id, another file with the same task id): the old row closes, only the new print books, one finish message.
- Service tests for spools: a spool swapped in the slot after slicing is the one the pre-flight shows and the start books, the spool question of a multi-colour print books only the filament without a spool (see Fixed for a second answer), and a reprint of a screen file (task id "0") gets its own row and its own grams.
- Manifest contract tests: every fixture in `tests/fixtures/manifest` loads through the real parser with `profile.layer_mm` and `profile.layer_locked`, and an opt-in check (`CAD_WORKSHOP_DIR`) that `part` and `kit` still match cad-workshop's copies.

### Changed
- Roadmap and backlog after the owner checks pass of 2026-12-07 (order readiness A8): statuses brought up to date (everything through #87 is merged and deployed), the lists used every day accepted, the calibration ones moved to the calibration work, prices and the part compiler deferred until after the first orders, the plate check not accepted (light off at the frame, scratched plate) and deferred to the end, the fit question to come back for parts with fits only.
- `ask_fit` takes `"fits"`, the new default: «Как села деталь» comes back, but only after a part whose role map has mating or thread faces or whose goal is fit. `true` and `false` keep their old meaning.
- The service supplies a print's start time when the printer reports none (the P2S never sends `gcode_start_time`), as the third part of the print's identity (dedupe keys, `prints.gcode_start`, control key, stop confirmation). A print the service started takes it from its own task id, the start's epoch second, echoed in every report (`task:` plus that UTC second, the sent ids kept in meta `issued_task_ids`). Any other print gets `svc:` plus the UTC time the service first saw it start, and keeps it across link drops and restarts (from its open journal row). Rows and dedupe keys from before keep their empty start. A printer's own value is kept.
- A pause message names the reason when the printer gives one ("⏸ Пауза: закончился филамент"), and an unrecognised pause shows the raw fields. The owner's pauses (the service's Pause button, `pause_print`, `stg_cur` 16, G-code pauses 5 and 30), the emergencies and any pause with an HMS or a print error still wait for the owner's Resume press.
- The rule "a print resumes only on the owner's press" is replaced in the README, `deploy/README.md`, `multiclaude/addon/rules.md` and the add-in README.
- A part with copies takes no small-part choice: no «2 копии» / «4 копии» / «Башня» offer, and `slice_job` refuses `copies` or `tower` for it. The compile directive's own `copies` must be 1 and `tower` null for a multi-object part.
- Tool hints: `remember_empty_plate`, `upload_to_printer`, `export_presets`, `reset_settings` and `calibration_run_cancel` are destructive (they replace or end what cannot be got back), `studio_presets_scan` is no longer read-only (it wakes the PC).
- `add_spool` and `update_spool` check the nozzle range against the printer profile (150..300 °C on the A1) instead of a fixed 150..320 °C.
- The README lists every MCP tool with one line each, and `multiclaude/addon/rules.md` names every tool. A test fails when a registered tool is missing from either.
- `config.example.toml` shows every key the service reads (`drift_warn_*`, `models_root`, `halfway_*`, `dry_remind_*`, `low_stock_g` were missing) and says the TLS modes `pin` and `ca-no-hostname` are for monitoring only. A test fails when a key is missing.
- A print found idle, or replaced by another print, after a service restart or an MQTT link drop is still closed as interrupted with its grams given back, but its message is now the question «Печать «<name>»: не видел, чем закончилась. Допечаталась или прервана?» with two buttons (owner's decision of 2026-12-10). «Допечаталась» books it as finished: the plate's grams on the spool a print of its job books at the start (a print started elsewhere: its file's grams), the plastic's cost, then the fit and spool questions a finish asks. The end time stays unknown, so no duration and no power cost. «Прервана» keeps it as it is and asks why (the failure-reason buttons). No answer keeps it interrupted. Only the first press counts. FINISH or FAILED found after a restart or a drop work as before.
- `multiclaude/addon/setup` has no default printer model: an empty answer asks again, and input that ends without a model stops the setup (it used to pick `a1`).
- `tests/fixtures/manifest`: `part` and `kit` are cad-workshop's current fixtures again (with `profile.layer_mm` and `profile.layer_locked`), and the calibration fixtures (`coupon_press`, `retraction`, `temp_tower`) carry the two fields too.

### Removed
- `spike/start_print.py` (it started a print without the owner's press) and the spent phase 0 scripts `upload.py`, `tls_check.py`, `camera.py`, `probe.py`, `flatten.py`. `k_probe.py` and `make_fixtures.py` stay.
- Dead code: `cost.filament_cost`, `link.AMS_UNITS`, `AMS_SLOTS` and `NOZZLE_TEMP_RANGE`, `printgate.START_STATES`, `Service.sync_models_soon`, the second `MAX_BUTTONS` in `service.py`. The `Link` protocol gains `resume()`.

### Fixed
- Temperature towers print at their section temperatures: the slice-agent passes the per-layer
  `M104` to Studio CLI as a `--load-custom-gcodes` JSON file. The CLI ignored the
  `custom_gcode_per_layer.xml` the agent wrote into the 3MF, so print 62 ran at one temperature.
- A print that ended during an MQTT link drop is closed like one that ended while the service was down: FINISH or FAILED found after the drop is recorded with its end unknown (no duration inflated by the drop), IDLE or another print found after the drop closes the old row as interrupted unseen (no live «Печать прервана ошибкой» with the failure question, no grams cut by the stale percent), and a print started from the screen during the drop no longer leaves the old row open until it ends.
- A sliced job's print books its grams to the spool mapped to the job's slot at the start (the one the pre-flight checked), not to the spool it was sliced for. The sliced spool is used only when the slot has none. Per filament for multi-colour prints.
- On a multi-colour print the spool question («С какой катушки печаталась…») books only the grams of the filaments whose spool is unknown, not the whole print's sum on top of the filaments already booked. «Не списывать» leaves the booked filaments alone.
- A stop confirmation is bound to the print's start time and control key too, so «Да, остановить» for a print from the printer screen (task id "0") never stops a reprint of the same file. A confirmation stored before this change for such a print is refused («Не могу проверить, что это та же печать»).
- A print from the printer screen (task id "0") restarted with the same file is a new print: it is announced, gets its own journal row and its own control buttons. Before, it was merged into the finished one's identity and went unannounced.
- After a service restart mid-print the print's control message follows the printer again: a pause from the screen shows Resume, and the end removes Pause, Stop and Snapshot.
- `set_bed_temp` is sent only in the profile's idle states (`IDLE`, `FINISH`, `FAILED`) with a fresh state: an `UNKNOWN` state after a reconnect, `SLICING`, `INIT` or a state the service does not know are refused, as `dry_ams` does.
- A multi-colour print whose filament has no known cost records its plastic cost as unknown instead of the sum of the other filaments, and a print from more than one spool shows its plastic cost without the "g × per kg" formula of the first spool.
- `create_job` refuses a manifest marked `checks.failed` (the model, or one plate of a kit, failed its checks in cad-workshop).
- slice-agent: flattened filament files are named by slug plus a short hash of the exact preset name, so Studio names with one slug (`Bambu PLA Tough` and `Tough+`, `Silk` and `Silk+`) no longer overwrite each other's file. A configured preset in an older slug-only file keeps working until the next `slice-agent flatten`.
- slice-agent: `POST /studio-presets/export` runs under the slice lock (409 `busy` while a slice runs), as it flattens a base into the profiles folder.
- slice-agent: Studio's `"Success."` result text is no longer reported as the reason of a failed slice.
- `create_job_from_3mf` reads and cleans the 3MF in a worker thread: a large file no longer holds button presses and the start watch.
- A ready 3MF with a malformed number (a transform, a vertex, a triangle index, a plate or extruder number) is refused with a clear reason instead of a bare Python error.
- The MCP spool tools check what the tab checks: finite numbers only, `set_spool_weight` at most the spool's net weight, no negative or infinite price, net weight 1..10000 g, and text fields (`brand`, `material`, `color_name`, `seller`, `batch`) 1..40 characters on one line. The tab's text fields refuse newlines and control characters too.
- `listen = ["[::1]:8765"]` is read as `::1` (it made the Host allowlist `[[::1]]:8765`), and a wildcard `listen` address (`0.0.0.0`, `::`) fails the start with a message to list the real LAN address.
- The service reads slice-agent's model list, preset export, build and build status answers streamed up to their cap instead of whole.
- slice-agent: a build past its timeout is killed through the runner's `kill_tree` (taskkill by absolute path).
- slice-agent and the Print tab: previews of a piece (`<name>-<piece>`), an assembly (`.assembly`), a name list (`-names`) or a probe (`-probe`) are listed with `derived`: the tab says what they are instead of offering «Собрать на ПК», and slice-agent refuses their build (409 `not_buildable`), since `cad.py build` never makes them printable.
- slice-agent and the service read a model's print manifest up to 1 MiB, the job intake's cap (was 64 KB).
- `deploy/README.md` "Never exposed" lists the printer writes the code sends (start, pause, resume, stop, the bed target `M140`, AMS drying, the AMS slot setting), the print cache size (20 files) and no longer calls `load_spool` the only printer write. Same for the `load_spool` docstring and the assistant rules.
- `deploy/slice-agent/README.md`: the agent takes any filament preset with the printer's suffix, not only `filaments`, and looks names up in the user presets too.
- Wrong comments in `service.py` (the external spool's `tray_now`, a build's wait), the `rolemap` docstring's memory limit (200 MB) and the link's module docstring.
- deploy/README.md (step 3) and `camera.py` state that the camera's RTSPS stream is not TLS-verified (`tls_verify=0`), so a device on the LAN could inject frames: a risk the owner accepted on 2026-12-10, no code change.
- README: the `p2s` default is the one of `printer` in config.toml, not of the add-in's setup.
- Multi-colour print, the spool question answered twice: «Не списывать» after a spool answer gives back the grams that answer booked (the filaments that had no spool), as on a single-colour print, and the plastic cost becomes unknown again. Another spool answer moves those grams to the new spool instead of leaving them on the first one. Filaments booked at the start keep their spool either way, and the message names what is booked. The answered filaments are kept in `meta` (`spool_answer:<print id>`).
- slice-agent on Windows: a re-slice while bambu-service still downloads the earlier sliced file of the same name no longer ends in a generic 500. The agent tries the replace again for up to 10 s (`REPLACE_WAIT_S`), then answers 409 `busy` ("the previous sliced file is being downloaded"), which the service retries once after 30 s. The earlier file stays whole and the work dir is removed.
- A re-slice refused because the job's earlier sliced file is still being downloaded from the PC now says so («прошлый нарезанный файл этого задания ещё забирается с ПК, попробуй через минуту») instead of «слайсер на ПК занят другой нарезкой». slice-agent marks that 409 with `"what": "sliced_file"`; an older agent's 409 reads as before.
- A print from the printer screen (task id "0") that ended while the service was down or the MQTT link was lost, and whose file was then printed again, no longer merges with the reprint. The service keeps the open print's last percent, layer and remaining minutes (`meta` `print_progress`). On the first report after the gap the print is another print when its percent or layer is lower, or when, running, its start worked out from its percent and remaining minutes is over 30 minutes past the row's expected end (`REPRINT_MARGIN_MIN`). It gets its own `svc:` start and is announced, and the old row is closed with «Допечаталась или прервана?». A paused print is judged by percent and layer only. A pause during the gap longer than the whole print reads as a reprint.

## 2026-12-07

### Added
- `set_bed_temp(target)` MCP tool: sets the bed target (`M140 S<n>`, whole °C 0–110, 0 turns the heater off) while no print runs, sent once. The printer link allows exactly this one `gcode_line`, rebuilt and compared like every other write; any other G-code stays refused. Refused while `PREPARE`, `RUNNING` or `PAUSE` (the print's G-code owns the bed). For keeping a finished print warm on the bed until the owner switches it off. Assistant rules mention it.
- Calibration runs (filament KB stage 5B): a temperature tower, a retraction series (length or speed) or a cad-workshop fit coupon for the spool in a slot. The service plans the values, has the PC build each model, checks the manifest's `calibration` block against the plan, creates and slices the jobs in the background and writes in Telegram when the run is ready or why it failed. Run jobs are sliced with the default process for the nozzle (`0.20mm Standard @BBL P2S` for 0.4), no goal, variant, role plan or owner settings, and the tested value over the line's preset.
- MCP tools `calibration_run_create`, `calibration_runs`, `calibration_run_pick` (the winner becomes an active calibration of the line, or a fit result, and the run closes), `calibration_run_cancel` and `fit_results`, each with all four hints.
- Manifest `calibration` block (`temp_tower` sections, `retraction` value, `fit` samples), values checked against the filament key registry.
- slice-agent per-layer temperatures: the `/slice` job's optional `layer_temps` becomes `Metadata/custom_gcode_per_layer.xml` (`M104` at each section's first layer) in a work copy, after the part compiler's copy. An older agent's `unknown job field: layer_temps` becomes a Russian line asking to update it.
- slice-agent `POST /calibration-builds`: builds a whitelisted cad-workshop calibration model (`temp-tower`, `retraction`) or fit coupon (hole, press, slide, magnet, thread) with checked parameters, in the one build slot. A coupon build's status names the `printer.toml` material key it matched, and the fit run and its result take that spelling.
- Store migration 25: `calibration_runs`, `calibration_run_jobs`, `fit_results`.
- Part compiler, role map intake: a cad-workshop part's role map (`<name>.roles.json`, named by the manifest's `roles` key, with the geometry `rules` it applied) is kept with the job from every intake path when it checks out against the 3MF (`file_sha256` and triangle count), and one streaming pass derives its facts (height, cosmetic share, seam cover, cosmetic area on the bed and on top). A stale sidecar leaves the job plain. Store migration 24 keeps a job's compiler choice (`roles`, `copies`, `tower`).
- Part compiler plan (`bambu_mcp.compiler.plan_roles`): roles, facts and the print goal become global role overrides, a slice-agent directive (seam paint, `wall_loops = 4` modifier zones around fits and threads, copies, a cooling tower) and Russian summary fragments, by the goal tier table in `docs/part-compiler.md`. A key the owner, the locked layer, the variant or the goal's base point sets is never replaced.
- slice-agent compiles a work copy: the `/slice` job gains an optional `compile` field, the agent writes a compiled copy of the 3MF in its work dir and slices that, the original is never touched. An older agent's `unknown job field: compile` becomes a Russian line asking to update it.
- slice-agent `GET /models/{id}/roles`: the role map sidecar a model's manifest names, so a Print tab build keeps its roles.
- Override keys `outer_wall_acceleration` and `seam_slope_type` (the slice-agent adds `override_filament_scarf_seam_setting = 1` with a scarf, Studio 02.08 ignores it otherwise).
- Linter `cooling_layers` and `layer_time_s` per plate: layers slowed for cooling, the filament's minimum speed included, and the median layer time.
- Small-parts offer: when at least 30 % of a part's layers are slowed for cooling, the slice summary offers «2 копии», «4 копии» or «Башня».
- Plate tip: a cosmetic face on the bed suggests a smooth plate the owner owns instead of Textured PEI.
- Slice summary line saying what the part compiler did (seam, walls, skipped zones, scarf, acceleration, ironing, copies, tower), and the job result's `compiler` record.
- `roles_default` setting (false): part roles for a cad-workshop part with no choice made. It stays off until the time gate (`scripts/roles_time_gate.py`) and a print confirm it.
- MCP `slice_job` gains `roles`, `copies` and `tower`, `evaluate_job` gains `roles`, and every variant of an evaluation slices with its own role plan.
- Empty-plate check before a print start: the service compares a fresh bed frame with a stored reference of the empty plate (one per plate type, in `data_dir/plate_refs/`, never in git) and says the result in the Telegram start question, the tab's confirm sheet and the `prepare_print` result (`plate`). Advisory only: it never starts or blocks anything, the owner's press still starts the print. Pillow only, about 30 ms a frame.
- MCP tools `remember_empty_plate` (a fresh frame of the empty bed as the plate type's reference, only while the printer is idle) and `check_plate` (the check now, with the frame marked up, for tuning).
- `/v1/plate-reference` (POST) and `/v1/plate-frame/{message_id}.jpg` (GET), the router's `plateref` action and the tab's «Стол пуст, запомнить».
- `[plate_check]` settings: thresholds, ROI, camera timeout. The printer state reads the chamber light from `lights_report`.
- Filament prices: shop and hotline.ua product links per KB line and colour, a daily check on workshop reading schema.org `Offer` / `AggregateOffer`, `product:price:*` meta or microdata, price history (400 days), the best current price per kilogram next to the price paid. Pages behind bot protection are never bypassed: they take a manual price.
- MCP tools `price_links`, `add_price_link`, `remove_price_link`, `check_prices`, `record_price`, `price_history`. Endpoints `/v1/prices`, `/v1/price-links*`, the router view `prices` and actions `pricelink`, `pricelinkdel`, `pricecheck`, `priceset`.
- The tab: a «Цены» sub-tab in the spool card and a «−N %» badge in the «Склад» list when a shop sells the same line cheaper than you paid.
- `[prices]` settings: run hour, spacing, caps, User-Agent, optional Telegram note on a price drop (`drop_alert_pct`, off by default).
- A hotline.ua product link also keeps the page's per-shop list (shop, price, delivery, a link through hotline) from its newest good check of 30 days: `offers` in `/v1/prices` and `price_links`, a fold-out list under the link in «Цены», cheapest first.
- Price drop notes stay off unless `drop_alert_pct` is set above 0. When on, one note per drop: a further note needs another `drop_alert_pct` % fall, a rise back, or 30 days.
- Guards on what a page can do: pages are parsed one at a time, an ld+json block over 256 KB is skipped, a price under 1 or over 1 000 000 is not read, a UAH price under 50 per kg is stored with a «подозрительная цена» mark and never used for the best price, the badge or a note, and a page that fails to parse is stored as an `error` check. One log line per check with the shop's host name and the status.
- Print quality program, stage 0 and 1 docs: the owner's physical setup check list (`docs/print-quality-stage0-check.md`), the baseline table (`docs/print-quality-baseline.md`), and the spec and plan for the program.
- Scan intake: the `attach_scan` tool stores a scan of a printed reference coupon (JPEG, PNG or TIFF, from `scans_root`) against a print and runs the banding analysis on wall coupons, and the `scans` tool lists them (store migration 23, new `scans_root` setting).
- Print passport data: a sliced job records each filament's generated preset (name and values hash) in its result, and a started print records the `print_flags` sent and the printer firmware (from the `get_version` reply) on its journal row (store migration 23).
- slice-agent G-code linter v1 (`slice_agent.lint`): the `/slice` answer gains `lint`, per requested plate (`{"<plate>": {layers, outer_wall_mm_s, slowed_layers, slowed_ranges_mm, flow_limit_mm3_s, max_flow_mm3_s, over_flow_moves}}`, or `null`). Finds layers whose outer wall is slowed under 90 % of the plate median and moves over 105 % of the filament's volumetric speed limit. A linter failure never fails the slice.
- Lint and passport: the slice summary warns about layers slowed for cooling and flow over the filament limit (from the slice-agent's `lint`, also kept in the job result), and the new `print_passport` tool answers what a print was made from: model, slicer settings, filament presets, start flags, firmware, lint and scans.
- Print passport describes the printed slice: a started print stores a snapshot of its slice (slicer, presets, settings, its plate's lint) in `prints.slice_json` (migration 23), `print_passport` reads it (`slice_source` says whether it came from the print or, for older rows, from the job), and `job_status` shows `lint`. Slice-agent lint stops after 60 s, and image analysis (scans, plate check) runs one at a time.
- Banding analysis works on phone photos where the wall face does not fill the frame: the face's extent across the layers is found from its layer texture (the blurred scene beside it has none), and the tick strips and the central band are taken from the face, not the whole image. Scans of the face alone analyse as before.
- Filament effects: a catalogue line has an `effect` and each colour slug can have `colour_effects` (table in `bambu_mcp/effects.py`: strength factor estimate, abrasive flag, Russian label). `catalogue_line` shows them, and the 16 built-in lines got an effect from their name.
- Printer state: `printer_status` shows `nozzle_kind` (material and flow, from the nozzle type `HS01` = hardened steel), `ams_status` shows each tray's `cali_idx` (the printer's own K record) and the AMS unit humidity as `humidity_pct`. Printer profiles gain `hardened_nozzles` (p2s: 0.4).
- Material checks (`bambu_mcp/material_checks.py`) with new settings `effect_warn_factor` (0.85) and `ams_humidity_warn_pct` (40).
- Proposal lines: a weak effect for the goal «Прочно» or a part with the new manifest hint `loads: true` (with a stronger owned spool of the same material when there is one), drying (never dried or overdue) with the AMS humidity, and the printer's own K record selected for the slot.
- `spool_links` (read only): active spools without a catalogue line, each with up to 3 candidate lines (same brand and material) and why they matched. Linking stays with `update_spool` after the owner confirms.
- `record_wizard`: stores what the owner read off Bambu Studio's wizards for a spool (flow ratio, max volumetric speed, flow dynamics K) as a calibration of the spool's line, colour, batch or spool, and answers the spool's new preset name.
- Guide `docs/studio-wizards-guide.md` for running the Studio flow ratio and max volumetric speed wizards.
- K on the printer spike report `docs/k-on-printer-spike.md` (part A) and the read-only probe `spike/k_probe.py` for the owner's live run (part B).
- Print tab, spool card «Печать»: «История калибровок» of the spool's line, read-only, newest first. Each entry shows the date, test, what it covers (line, colour, batch, spool), the nozzle, the values and its state for this spool: «действует», «другой цвет / партия / катушка», «заменена <date>» or «выключена». Service route `GET /v1/catalogue/lines/{id}/calibrations`, router view `calibrations` (print tab v2 step 7).
- Read-only printer telemetry in the tab snapshot (`status.telemetry`): nozzle and bed temperature with their targets, chamber temperature, part, aux and chamber fan percent, speed level and percent. Read from the P2S report (`nozzle_temper`, `bed_temper`, their `*_target_temper`, `device.ctc`, `cooling_fan_speed`, `big_fan1_speed`, `big_fan2_speed`, `spd_lvl`, `spd_mag`), with the packed `device.*` values and the airduct percents as fallbacks. Nothing in the tab shows them yet (the visual step's PR 2 does).
- The running print's job and plate in the snapshot (`status.job_id`, `status.job_plate`), the toolpath file's size per job (`toolpath_kb`) and a slot spool's net grams (`net_g`), for the visual step's stage and spool circles.
- The tab's private logo: the router puts `~/.config/bambu/tab-logo.png` (beside `miniapp.json`, never in the repo) for the page like a camera frame, as `state.logo`. How to install it: `multiclaude/addon/README.md`.
- A print started from Bambu Studio or the printer's screen gets the 3D stage too: the service builds the toolpaths of the `.gcode.3mf` it already reads from the USB stick for the grams (no second fetch), once per print, in a background thread, while the print runs. The file is kept under the print's journal id, and only the current one stays on disk.
- Snapshot: `status.toolpath_print`, `status.toolpath`, `status.toolpath_kb` and `status.toolpath_plate` for such a print, absent otherwise. Route `GET /v1/prints/{print_id}/toolpath.bin`. The router's `toolpath` action takes `print_id`.
- `slice_agent.toolpath.build_toolpaths` takes `max_segments` (default `MAX_SEGMENTS`).
- The printer's current step (`stg_cur` from push_status) is kept in `PrinterState.stage` across deltas and sent in the snapshot as `status.stage = {code, text}` with a short Russian name (unknown codes: «Подготовка», idle -1 and 255: absent). Codes from the community list in ha-bambulab `pybambu/const.py`.
- The stage shows a chip with the step while the printer prepares or stops mid-print (filament change, pause), and the task row reads «Подготовка: <шаг>» during preparation.
- The status card's stage shows the running job in 3D: its toolpaths up to the current layer (walls, surfaces and supports, no infill), the layers above as a faint ghost, and a nozzle marker running along the layer's outer wall (illustrative: the printer reports no XY). The marker stops on pause, with reduced motion, when the stage is scrolled away, the page hidden or Telegram inactive.
- A job without toolpaths shows its model growing: cut at the print's height (layer / total layers of the model's height), the rest above as a faint ghost. The viewer gains `setClip(z | null, rgb)`.
- Toolpaths over 2 MB are not loaded by themselves: the growing model shows with a chip «Траектории N МБ» that loads them on tap.
- `viewer.js`: `setMarker`, `setClip`, `markerVertices`, the `maxDpr` and `pose` options. The detail is unchanged.
- One parsed toolpath file is shared by the stage and the job's detail (`src/detail/pathsFile.js`): opening the running job's detail neither fetches nor parses again.
- «Одна деталь» on the slice summary of a part sliced with copies or a tower: clears that choice and slices one part again, and the small-part offer comes back.
- `bambu-mcp upload` sends the role map the manifest names (`roles`) as the `roles` part. A missing or oversized sidecar is a warning and the job goes without it, and the service's `role_map_note` is printed on stderr.

### Changed
- Print quality program spec: stage 2 adds the filament effect (`silk`, `matte`, `glow` and others) as KB data with layer-strength factors and an abrasive flag, the colour hex used for appearance only; stage 5 adds a layer-adhesion coupon whose reading becomes a per-colour or per-spool calibration.
- Pre-flight (`prepare_print` and the start press) refuses a calibration run job when the run is not ready or the spool in the run's slot is not the run's spool.
- `evaluate_job`, `choose_variant`, slot changes and explicit settings are refused for a calibration run job.
- Evaluation drops the ironing variants of a part whose role map shows no cosmetic flat top.
- The start question ends with the check's verdict («Стол пуст ✓ (по снимку)», «⚠️ На столе что-то есть» or «Проверить стол не удалось: …») instead of «Проверь, что стол чистый и пустой». The bed frame goes with it to Telegram only when the plate is not judged empty.
- The tab's confirm sheet shows the verdict instead of «Стол пуст?», and the frame the verdict was made on (a fresh camera frame when the service has none). After an empty verdict the frame is one tap away.
- Print tab v2, step 4: «Принтер» is the Preact shell's own. A status card stays on top (camera frame, state, progress, Пауза / Продолжить / Печатать / Снимок / Стоп), then quiet sub-tabs «Задания · Слоты · История» (the choice kept in localStorage `bambu-tab.printer-tab`, «!» on «Слоты» for a low or dry-due spool or a slot that asks). The AMS drying cards sit under the slots, «Что умеет система» at the end of «История».
- The job and model detail (3D viewer, toolpaths, plates, slice / evaluate flow, print bar, build and job actions) is the shell's, opened from «Принтер» and from a «Модели» cell. `viewer.js` and `toolpath.js` load beside `print.js` at runtime, only when a detail opens.
- The start or stop confirmation floats at the bottom on every segment, with room under the content that follows its height and the viewport.
- The capabilities list opens in the shell's modal sheet.
- Send errors read «Не отправилось: …» in Russian everywhere: the shell's request wrapper never rejects.
- Inputs and selects sit on Telegram's `bg_color` (`--bt-field`), white inside white cards in the light theme.
- Start, resume and stop are still presses on the service's own Telegram buttons (`confirm`), unchanged.
- Slot pick passes over an abrasive spool that the nozzle cannot take (not hardened, or 0.2 mm). Forcing such a spool keeps the slot and adds a ⛔ reason to the proposal.
- Print tab v2, step 5: «Модели» is the Preact shell's own, in the v3 look: a two-column grid of cards (the model's picture on the stage background, an empty plate with a cube without one, the name, the source with its icon), search by name or folder and the «Все / Сервер / ПК» chips kept for the page's life. A card opens the shell's detail as before.
- The catalog is read on request (`view models`) on every visit and no longer travels in the pushed state: about 24 KB less in every push after a visit to «Модели», and the snapshot's jobs and history are no longer cut to make room for it. The detail and the reread after a finished build use the same page-life catalog.
- `GET /v1/models` answers `{models, total}`: the newest 300 models, at most 192 KB of JSON. Over the cap the grid says «Показаны N самых новых из M.».
- A filtered grid with no match reads «Ничего не нашлось.» (an empty catalog still «Моделей нет.»). The outage banner shows once, the shell's.
- Model thumbnails load and are released through the shell's one picture store.
- «Склад» in the v3 look: one list of spool cards with the spool circle, an accent border and «Слот N» / «Внешняя» pills for spools in the AMS, a sort chip with four orders («Сначала в AMS», «По номеру», «По остатку», «По материалу») kept between visits, the material chips in one row, «+ Новая катушка» pinned at the bottom.
- The spool card has a header with tiles («Осталось, г», «Цена, ₴», «Куплена») and the sub-tabs «Обзор · Печать · Взвешивания · Данные». Weighing, editing and a new spool open in bottom sheets. Saving an edit keeps the card open. Search and the material chip survive a segment switch.
- Accent buttons take their text colour from contrast (at least 4.5:1): dark text in the dark theme, the fill nudged a few percent where Telegram's own pair falls short.
- Telegram's back button closes a sheet first, then the card under it.

Deploy: `install.sh` and `assistant relay deploy` (tab files only, `relay-public/print.js` 47.6 KB gzip). No service restart.
- A bed temperature outside -20..500 °C in a report is ignored instead of kept.

Deploy: `bambu-service` restart only while the printer is idle (the parser and the snapshot changed), then `install.sh` and `assistant relay deploy` for the router. No tab files change.
- Guards for the service's 200 MB memory limit: at most 1.5M segments read (about +13 MB peak measured on the PC), no file over 40 MB, 180 s at most. Over a cap the stage stays on the camera frame and the journal gets one line.

Deploy: `uv sync --frozen --no-dev`, restart `bambu-service` while the printer is idle, then `install.sh` and `assistant relay deploy` (router and `print.js`, 43.3 KB gzip).
- The tab takes the v3 look: colours from Telegram's theme with tints mixed in JS (tiles, tracks, the stage, chips, warn orange), big radii, raised cards, 48 px buttons, bottom sheets with a handle, a centred title and a close button (Telegram's back button closes them too).
- Header: the private logo (`state.logo`) left of the segments, the chosen segment a raised card on a track. Without a logo the segments take the row.
- The outage line is one banner under the header on every segment and over the detail.
- «Принтер» → «Задания»: the status card with a stage (the last camera frame, an empty plate when idle and the frame is older than 10 minutes, the camera button turns between them, «Снимок» asks a new frame and shows it), nozzle and bed chips, the running job's thumbnail, percent, time left, «Слой a/b · до ЧЧ:ММ», the buttons in one row with Стоп as an icon. Six read-only telemetry tiles under it («нет данных» without a value). The first ready job is a large card with its plate picture, the rest are rows.
- «Слоты» and «История» show a compact status strip instead of the card (no buttons there).
- «Слоты»: a card per AMS unit with spool circles (fill from remaining and net grams, «!», «ПЕЧАТЬ», «❓»), the external holder as a row. A tap opens the slot's sheet: the spool, grams, badges, a remaining bar, nozzle temperature and last drying from the spool's card, then step 4's question, actions and picker.
- The start confirmation: a sheet with the plate thumbnail, the bed frame with «Стол пуст? Снимок N с назад» over it, the slot and plate rows, the service's buttons two per row (its first on the right), and «Кнопки те же, что в Telegram. Старт только по нажатию.».
- The stage waits for the printer: while it prepares (PREPARE, or RUNNING with a step other than 0 before layer 1) the whole model is a ghost and nothing grows, the head is parked over the first point of the first layer. Growth and motion start at step 0 and layer 1. Mid-print stops keep the head still. Without `stg_cur` (an older service) the stage behaves as before.
- `viewer.js`: a simple print head (a box over a cone nozzle, accent colour with a darker outline, always on top) replaces the thin nozzle marker. `setHead(point | null, rgb, scale)` replaces `setMarker`, the mesh is uploaded once and only moved by a `place` uniform. Its size follows the part's footprint (0.5 to 1.5 times 20 mm).

Deploy: `uv sync --frozen --no-dev`, restart `bambu-service` while the printer is idle, then `install.sh` and `assistant relay deploy` (`print.js` 43.7 KB gzip, `viewer.js`).
- The tab's bundle is minified (`vite.config.js`): `relay-public/print.js` 43.1 KB gzip, was 45.7 KB.
- The stage falls back to the camera frame or the empty plate when WebGL is refused, the context is lost or a file fails to load. One WebGL context at most: the stage unmounts on «Слоты», «История», another segment and the detail.

Deploy: `install.sh` and `assistant relay deploy` (tab files only: `print.js`, `viewer.js`). No service restart.
- The «Как села деталь» question after a finished print is off by default (owner's call). `ask_fit = true` in `config.toml` brings it back. Presses on fit buttons in earlier messages still land in the journal.
- Job intake runs in a worker thread for `create_job`, `POST /jobs` and a server model's job from the Mini App, so the role facts pass no longer blocks the event loop. Intakes still never interleave (one lock in `jobs`).
- Print tab stage: the print head is a generic enclosed toolhead (front cover with a fan grille and a status strip in the accent colour, a finned heatsink section, side vents, a duct) over a silicone sock and a hexagonal brass nozzle whose tip is on the toolpath. Under 600 triangles, no maker's shapes or marks.

### Removed
- `legacy-print.js` keeps only the «Модели» grid (search, source filter, thumbnails). `relay-public/spools.js` is gone, its slot, picker and drying parts live in the shell (`tab/src/printer/`).

Deploy: `install.sh`, then `assistant relay deploy` for the tab (`print.js`, `legacy-print.js`). No service or router restart for code.
- `relay-public/legacy-print.js` and its runtime load from `print.js`, with `tests/tab/print.test.mjs` (its cases live in `tests/tab/models.test.mjs`).
- The router's `models` action, its pushed catalog (`MODELS_KEPT`, `MODELS_MIN`) and the client's `models()` read.
- The «Принтер: <state>» line in the header (`status.js`).

Deploy: `install.sh` and `assistant relay deploy` (tab files only, `relay-public/print.js` 45.7 KB gzip). No service restart.

### Fixed
- A ready 3MF with big meshes no longer pushes the service to its memory limit: mesh members are parsed as a stream into compact arrays instead of whole XML trees and tuple lists (traced peak ~61 MB down to ~5 MB on a test file with 11 MB of mesh XML), and `ready_job_parts` reads the file once instead of twice.
- Cleaning a ready 3MF streams its members into the new zip instead of holding each one whole.
- A print started from Telegram right after a finished one was announced twice ("Печать началась") when the printer's status push already named the new job while still in FINISH: the event detector held the start one report as if it were the old job, so the press fallback and the event both sent it. The detector now compares a start with the job that ended, not with the previous report.
- The Telegram print button asks which plate only when a kit has more than one: a one-plate kit goes straight to the print confirmation, as a part does.
- Print tab: orange text (the «мало» and suspicious-price pills, warnings, paused job words) and green text (the cheaper price) are derived from the theme to read at 4.5:1 on their tint, the card and the page. The «мало» pill in the light theme was about 2.6:1.
- The empty-plate check's default ROI lay over the back wall and the right side frame and missed most of the bed, so a part in the middle or front of the plate went unseen. It now covers the bed as the P2S camera sees it (checked on a live frame). Stored references stay valid: the ROI is applied at compare time.
- Print tab: red text on danger buttons, the stop button and error boxes is derived from the theme to read at 4.5:1 (Telegram's dark red was about 3.7:1).
- Print tab: the «!» badge on a slot is dark on the orange (was white at about 2.9:1), and the «!» on the «Слоты» tab reads at 4.5:1.
- Print tab: Telegram's back button in «Склад» → «Убранные» returns to the list.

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
