### Added
- Calibration runs (filament KB stage 5B): a temperature tower, a retraction series (length or speed) or a cad-workshop fit coupon for the spool in a slot. The service plans the values, has the PC build each model, checks the manifest's `calibration` block against the plan, creates and slices the jobs in the background and writes in Telegram when the run is ready or why it failed. Run jobs are sliced with the default process for the nozzle (`0.20mm Standard @BBL P2S` for 0.4), no goal, variant, role plan or owner settings, and the tested value over the line's preset.
- MCP tools `calibration_run_create`, `calibration_runs`, `calibration_run_pick` (the winner becomes an active calibration of the line, or a fit result, and the run closes), `calibration_run_cancel` and `fit_results`, each with all four hints.
- Manifest `calibration` block (`temp_tower` sections, `retraction` value, `fit` samples), values checked against the filament key registry.
- slice-agent per-layer temperatures: the `/slice` job's optional `layer_temps` becomes `Metadata/custom_gcode_per_layer.xml` (`M104` at each section's first layer) in a work copy, after the part compiler's copy. An older agent's `unknown job field: layer_temps` becomes a Russian line asking to update it.
- slice-agent `POST /calibration-builds`: builds a whitelisted cad-workshop calibration model (`temp-tower`, `retraction`) or fit coupon (hole, press, slide, magnet, thread) with checked parameters, in the one build slot. A coupon build's status names the `printer.toml` material key it matched, and the fit run and its result take that spelling.
- Store migration 25: `calibration_runs`, `calibration_run_jobs`, `fit_results`.

### Changed
- Pre-flight (`prepare_print` and the start press) refuses a calibration run job when the run is not ready or the spool in the run's slot is not the run's spool.
- `evaluate_job`, `choose_variant`, slot changes and explicit settings are refused for a calibration run job.
