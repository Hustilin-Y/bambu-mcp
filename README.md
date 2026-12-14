# bambu-mcp

A Python service that monitors and drives a Bambu Lab 3D printer over its local (LAN-only) MQTT, FTPS and camera interfaces, and exposes it to MCP clients and Telegram notifications.

## Phases

1. Monitor: read-only status, print tracking, energy and cost estimates, notifications, including one when a finished print's bed has cooled to `plate_cool_c` (35 °C by default) and the print can come off. That one needs the printer to still report the finished job: if it goes to IDLE first (someone touches the screen), it doesn't come.
2. Jobs: print jobs from CAD Workshop, sliced on the owner's PC, spool inventory, `load_spool`.
3. Printing: start a sliced job, pause, resume and stop. A print starts or stops only on the owner's press on the service's button, in Telegram or the Mini App. It resumes on the owner's press too, or by the service itself, at once, after a pause that is neither the owner's nor an emergency (owner's decision 2026-12-10: `auto_resume`, see [deploy/README.md](deploy/README.md), "Pause and stop").
4. The Print tab in the multiclaude chat Mini App (owner only): status, slots, jobs, history, what the system can do, Pause, Resume, Stop and Print. Since phase 2 the tab also shows the camera picture and a job's plate picture. Design: [docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md](docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md).

## MCP tools

Every tool declares all four MCP hints (read-only, destructive, idempotent, open world).

**Read**

| Tool | What it does |
| --- | --- |
| `printer_status` | the printer state as last reported, the link status and the printer profile |
| `ams_status` | AMS trays with the spool mapped to each slot, and each unit's dryer |
| `camera_snapshot` | one camera frame |
| `check_plate` | the empty-plate check now, with the frame marked up, for tuning `[plate_check]` |
| `print_history` | the print journal with grams and costs |
| `spools` | all spools, active and retired |
| `spool_links` | active spools without a catalogue line, with candidate lines |
| `spool_weighings` | a spool's weighings and their drift from the book |
| `plates` | build plates and the default one |
| `catalogue_lines` | filament catalogue lines, filtered |
| `catalogue_line` | one catalogue line in full |
| `jobs` | print jobs, newest first |
| `job_status` | one job: status, settings, slot, goal, evaluation |
| `scans` | scans attached to a print, with their analysis |
| `print_passport` | what a print was made from: model, slicer settings, presets, start flags |
| `calibrations` | stored calibrations, active or all |
| `calibration_resolve` | the generated preset a spool or a line would slice with, without waking the PC |
| `calibration_runs` | calibration runs with their plan, jobs and winner |
| `fit_results` | fit coupon winners per material |
| `price_links` | tracked shop links with their last check |
| `price_history` | a link's checks over the last days |

**Write (service data)**

| Tool | What it does |
| --- | --- |
| `add_spool` | adds a spool, from a catalogue line or by hand |
| `update_spool` | changes spool fields, retires a spool |
| `set_spool_weight` | sets a spool's remaining grams |
| `weigh_spool` | records a scale reading and sets the remaining grams from it |
| `set_spool_tare` | records a measured empty-spool weight, optionally as the line's default |
| `map_slot` | records which spool sits in an AMS slot, sends nothing |
| `mark_dried` | records that a spool was dried outside the AMS |
| `add_catalogue_line` | adds or overrides a line in the owner's local catalogue layer |
| `remove_catalogue_line` | deletes a local catalogue entry (destructive) |
| `add_plate` | adds a build plate |
| `set_default_plate` | makes one plate the default |
| `remember_empty_plate` | replaces the plate type's empty-bed reference frame with a fresh one (destructive) |
| `set_tariff` | the electricity tariff from a date |
| `set_currency` | the currency of new prices and rates |
| `set_country` | the owner's country: default timezone and tariff reminder |
| `set_amortization` | the printer's wear cost from a date |
| `update_print` | corrects a print's grams, spool, fit or failure reason |
| `attach_scan` | attaches a scan of a printed reference coupon to a print |
| `create_job` | a job from a CAD Workshop manifest |
| `create_job_from_3mf` | a job from a ready 3MF (MakerWorld, Printables) |
| `propose_job` | sends the job's proposal with buttons to Telegram |
| `slice_job` | slices a job on the PC (woken if needed), never prints |
| `evaluate_job` | slices up to 6 variants for a goal on the PC |
| `choose_variant` | keeps one variant of the last evaluation |
| `reset_settings` | clears the owner's explicit settings of a job (destructive) |
| `calibration_add` | stores calibrated preset values of a line |
| `record_wizard` | stores what Studio's calibration wizards gave for a spool |
| `calibration_set_active` | switches a calibration on or off |
| `calibration_run_create` | a temperature tower, retraction series or fit coupon for the spool in a slot: built and sliced on the PC, printed only through `prepare_print` |
| `calibration_run_pick` | records a run's winner as a calibration or a fit result |
| `calibration_run_cancel` | cancels a run for good (destructive) |
| `add_price_link` | tracks a shop page's price (fetches the page) |
| `remove_price_link` | deletes a link with its whole price history (destructive) |
| `check_prices` | checks prices now (fetches the pages) |
| `record_price` | records a price the owner read on the page |

**Bambu Studio on the PC (each wakes it)**

| Tool | What it does |
| --- | --- |
| `studio_presets_scan` | lists the owner's Studio user filament presets |
| `studio_preset_import` | stores a Studio user preset's values as a calibration |
| `export_presets` | writes the generated `BMCP *` presets into Studio, replacing same-named ones (destructive) |

**Printer writes** (all destructive)

| Tool | What it does |
| --- | --- |
| `load_spool` | sets an AMS slot's or the external spool's material, colour and nozzle range on the printer, and maps the spool |
| `prepare_print` | runs the pre-flight and sends the start confirmation, starts nothing |
| `upload_to_printer` | copies a checked, sliced job to the printer's storage, starts nothing: for cloud mode |
| `pause_print` | pauses, only while `RUNNING` |
| `set_bed_temp` | the bed target as `M140`, 0 to 110 °C, 0 = off, only while the printer is idle (`IDLE`, `FINISH` or `FAILED`) with a fresh state: the one `gcode_line` the link sends |
| `set_print_speed` | the running or paused print's speed level as `print_speed`: `silent` 50 %, `standard` 100 %, `sport` 124 %, `ludicrous` 166 %, for this print only |
| `dry_ams` | starts drying an AMS unit, idle printer only |
| `stop_drying` | stops drying an AMS unit |
| `request_stop` | sends the stop confirmation, stops nothing |

There is no `start_print` tool and no resume tool: resume is the owner's Resume button, or the service's own auto resume of a pause that is neither the owner's nor an emergency. The Mini App's `/v1/` API (an `APP_TOKEN_*` token, never valid on `/mcp`) reads a snapshot and capabilities and can pause, ask to stop, prepare, send a snapshot, record the empty-plate reference, start and stop AMS drying and send a slot's spool setting to the printer. See [deploy/README.md](deploy/README.md), step 8, for what phase 3 needs and what is never exposed.

## Printer models

A printer model is a profile in `src/bambu_profiles/<model>.toml`, picked by `printer = "<model>"` in config.toml (and in the slice-agent's `slice-agent.toml`). Without the key it is `p2s`. The multiclaude add-in's setup has no default: it asks for the model until it gets one.

| Profile | Status |
| --- | --- |
| `p2s` | Verified live: MQTT, FTPS to a USB stick, RTSPS camera, AMS, slicing with Studio 02.08.02.61, a print from the external spool holder (slot 0). |
| `a1` | Checked live on an A1 without an AMS, with a 0.6 nozzle: MQTT, FTPS to the microSD, the JPEG camera on port 6000, a print from the external spool holder (slot 0), slicing with Studio 02.08.02.61's 0.6 nozzle presets. The other fields are best guesses from public sources, listed as `unverified`. |

For a new model, copy a profile, run `scripts/printer_check.py` (read-only, never prints) against the printer and move what it confirms out of `unverified`. Pull requests welcome.

## Cloud mode: keeping Bambu Handy

The service is built for LAN Only mode with Developer Mode on. An owner who keeps the printer in cloud mode, so Bambu Handy and the cloud keep working, still gets everything that reads: MQTT reports, the journal and costs, the camera, slicing and FTPS. What Bambu's 2025 authorization blocks is control over the LAN: on an A1 in cloud mode a `gcode_line` sent over LAN MQTT was ignored without an answer, and Bambu says a print start over the LAN needs LAN Only plus Developer Mode.

So in cloud mode a print goes: `slice_job` → `upload_to_printer` (the same pre-flight as `prepare_print`, then the file onto the microSD or USB stick, nothing started) → the owner, or someone at the owner's word, starts it from Bambu Handy (printer settings → Files → Model → Start Print, then the filament) or on the printer's screen. The journal records it like any other print.

## Install

- With [multiclaude](https://github.com/korsicheg/multiclaude): the add-in in [multiclaude/](multiclaude/addon/README.md) (`multiclaude/install.sh`, then `assistant addon enable bambu`). It needs the service-notify add-in.
- By hand, as a system service: [deploy/README.md](deploy/README.md).
- Slicing (Bambu Studio CLI) on a Windows PC or a Linux server: [deploy/slicing-options.md](deploy/slicing-options.md).

## Design

See the spec in [docs/superpowers/specs/2026-11-22-bambu-mcp-design.md](docs/superpowers/specs/2026-11-22-bambu-mcp-design.md), and for profiles and the add-in [docs/superpowers/specs/2026-11-27-portable-addon-design.md](docs/superpowers/specs/2026-11-27-portable-addon-design.md).

## Development

```
uv run pytest -q
```

The add-in tests (`tests/test_addon.py`) need bash and jq and are skipped on Windows.

## Licence

MIT
