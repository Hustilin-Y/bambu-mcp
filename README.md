# bambu-mcp

A Python service that monitors and drives a Bambu Lab 3D printer over its local (LAN-only) MQTT, FTPS and camera interfaces, and exposes it to MCP clients and Telegram notifications.

## Phases

1. Monitor: read-only status, print tracking, energy and cost estimates, notifications, including one when a finished print's bed has cooled to `plate_cool_c` (35 °C by default) and the print can come off. That one needs the printer to still report the finished job: if it goes to IDLE first (someone touches the screen), it doesn't come.
2. Jobs: print jobs from CAD Workshop, sliced on the owner's PC, spool inventory, `load_spool`.
3. Printing: start a sliced job, pause, resume and stop. A print starts or stops only on the owner's press on the service's button, in Telegram or the Mini App. It resumes on the owner's press too, or by the service itself, at once, after a pause that is neither the owner's nor an emergency (owner's decision 2026-12-10: `auto_resume`, see [deploy/README.md](deploy/README.md), "Pause and stop").
4. The Print tab in the multiclaude chat Mini App (owner only): status, slots, jobs, history, what the system can do, Pause, Resume, Stop and Print. Since phase 2 the tab also shows the camera picture and a job's plate picture. Design: [docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md](docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md).

## MCP tools

| Kind | Tools |
| --- | --- |
| Read | `printer_status`, `ams_status`, `camera_snapshot`, `check_plate` (the empty-plate check now, with the frame marked up for tuning), `print_history`, `spools`, `plates`, `jobs`, `job_status`, `calibration_runs` (calibration runs with their plan, jobs and winner), `fit_results` (fit coupon winners per material) |
| Write (service data) | `add_spool`, `update_spool`, `set_spool_weight`, `map_slot`, `add_plate`, `set_default_plate`, `set_tariff`, `set_currency`, `set_country`, `set_amortization`, `update_print`, `create_job`, `create_job_from_3mf`, `propose_job`, `slice_job`, `evaluate_job`, `choose_variant`, `reset_settings`, `remember_empty_plate` (a fresh frame of the empty bed as the plate type's reference), `calibration_run_create` (a temperature tower, retraction series or fit coupon for the spool in a slot: built and sliced on the PC, printed only through `prepare_print`), `calibration_run_pick` (records the winner as a calibration or a fit result), `calibration_run_cancel` |
| Printer writes | `load_spool` (AMS slot or external spool setting), `prepare_print` (sends the start confirmation, starts nothing), `upload_to_printer` (copies a checked, sliced job to the printer's storage, starts nothing: for cloud mode), `pause_print` (only while `RUNNING`), `set_bed_temp` (the bed target as `M140`, 0–110 °C, 0 = off, only while the printer is idle: `IDLE`, `FINISH` or `FAILED` with a fresh state; the one `gcode_line` the link sends), `request_stop` (sends the stop confirmation, stops nothing) |

There is no `start_print` tool and no resume tool: resume is the owner's Resume button, or the service's own auto resume of a pause that is neither the owner's nor an emergency. The Mini App's `/v1/` API (an `APP_TOKEN_*` token, never valid on `/mcp`) reads a snapshot and capabilities and can pause, ask to stop, prepare, send a snapshot and record the empty-plate reference. See [deploy/README.md](deploy/README.md), step 8, for what phase 3 needs and what is never exposed.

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
