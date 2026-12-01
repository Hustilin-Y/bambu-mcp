### Added
- Filament knowledge base, stage 2 started: `bambu_profiles.filament_keys`, the shared registry of Studio filament preset keys with value ranges (`check_values`, `preset_values`), used by the service and the slice-agent to validate calibration values. The spec records the stage 2 decisions.
- Calibrations: migration 20 adds the `calibrations` table (values per line, colour, batch or spool, per printer, nozzle diameter and type, history kept) and `spools.colour_slug`. Schema is now v20.
