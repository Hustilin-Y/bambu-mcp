### Changed
- Tool hints: `remember_empty_plate`, `upload_to_printer`, `export_presets`, `reset_settings` and `calibration_run_cancel` are destructive (they replace or end what cannot be got back), `studio_presets_scan` is no longer read-only (it wakes the PC).
- `add_spool` and `update_spool` check the nozzle range against the printer profile (150..300 °C on the A1) instead of a fixed 150..320 °C.
- The README lists every MCP tool with one line each, and `multiclaude/addon/rules.md` names every tool. A test fails when a registered tool is missing from either.
- `config.example.toml` shows every key the service reads (`drift_warn_*`, `models_root`, `halfway_*`, `dry_remind_*`, `low_stock_g` were missing) and says the TLS modes `pin` and `ca-no-hostname` are for monitoring only. A test fails when a key is missing.

### Fixed
- `deploy/README.md` "Never exposed" lists the printer writes the code sends (start, pause, resume, stop, the bed target `M140`, AMS drying, the AMS slot setting), the print cache size (20 files) and no longer calls `load_spool` the only printer write. Same for the `load_spool` docstring and the assistant rules.
- `deploy/slice-agent/README.md`: the agent takes any filament preset with the printer's suffix, not only `filaments`, and looks names up in the user presets too.
- Wrong comments in `service.py` (the external spool's `tray_now`, a build's wait), the `rolemap` docstring's memory limit (200 MB) and the link's module docstring.

### Removed
- `spike/start_print.py` (it started a print without the owner's press) and the spent phase 0 scripts `upload.py`, `tls_check.py`, `camera.py`, `probe.py`, `flatten.py`. `k_probe.py` and `make_fixtures.py` stay.
- Dead code: `cost.filament_cost`, `link.AMS_UNITS`, `AMS_SLOTS` and `NOZZLE_TEMP_RANGE`, `printgate.START_STATES`, `Service.sync_models_soon`, the second `MAX_BUTTONS` in `service.py`. The `Link` protocol gains `resume()`.
