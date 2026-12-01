### Added
- Filament knowledge base, stage 2: calibrations and generated filament presets. A spool linked to a catalogue line is now sliced with its own `BMCP ...` preset: a Studio base (the vendor preset, or the matching Generic one when the base is missing, e.g. SUNLU on P2S) plus values layered from verified catalogue data and the line, colour, batch and spool calibrations. Single and multi-colour jobs are covered, jobs of unlinked spools send the same request as before.
- Migration 20 (schema v20): table `calibrations` (flow, pressure advance, temperatures and other registry keys per line, colour, batch or spool, per printer, nozzle diameter and type, history kept) and `spools.colour_slug`. Existing rows are untouched.
- `bambu_profiles.filament_keys`: the registry of Studio filament preset keys with value ranges, shared by the service and the slice-agent. `bambu_mcp.filament_resolve` resolves a spool or a line to its preset name, base, layered values with their sources and Russian notes.
- MCP tools: `calibration_add`, `calibrations`, `calibration_set_active`, `calibration_resolve`, `studio_presets_scan`, `studio_preset_import` (stores a Studio preset's registry values as a calibration and names the keys it did not carry over) and `export_presets` (writes BMCP presets into Studio, opt-in: needs `spool_id` or `line_id`). `add_spool` and `update_spool` take `colour_slug`.
- The print proposal says per filament which preset it slices with and where the values come from, e.g. «Пресет BMCP SUNLU PETG black @P2S 0.4: поток 0.98 и K 0.025 из калибровки 03.12, остальное из Generic PETG», plus the resolver notes. An unlinked spool reads «ручной пресет …, без калибровки из базы».
- slice-agent: resolves any filament preset with the printer's suffix as a base on demand (cached in `profiles_dir`, dropped by `slice-agent flatten`), accepts per-filament override values and preset names (`filament_overrides`, `filament_names`, 400 `bad filament override: <key>` before slicing), and serves `GET /filament-bases`, `GET /studio-presets` and `POST /studio-presets/export`. Export writes only `BMCP *.json` into the Studio account folder (`studio_user_dir` in the config, else the only numeric folder) and refuses with 409, writing nothing, on any ambiguity. It never deletes and writes no `.info` file. A request without the new fields slices exactly as before.
- Assistant rules for calibrations, Studio import and export. Owner check list: `docs/filament-kb-stage2-check.md`. PC update steps in `deploy/slice-agent/README.md`.

### Changed
- A slice-agent older than this release fails a linked spool with «обнови slice-agent на ПК: он не знает пресеты из базы», unlinked spools still slice. Update the agent on the PC (a restart must also kill the old python child on port 11436, see `deploy/slice-agent/README.md`).
- Calibrations for high-flow nozzles are stored but not applied yet: slicing uses the standard nozzle ones.
- A spool linked to a catalogue line in stage 1 now slices on its line's base with the generated preset, its hand `filament_preset` no longer applies to slicing.
- `calibration_resolve` lists an unverified line's catalogue values as `catalogue_reference` (shown, never applied).
- The proposal reads «всё из <base>» when a filament has no value over its base.

### Fixed
- Preset copies sent to the Studio CLI over a multi-variant base (Studio 02.x P2S Generic presets) keep a full-length list per variant key: the override at the `Direct Drive Standard` position, the base's own values elsewhere. Before, a one-element list replaced the three variants. Export to Studio puts the override at the Standard index too.
- Before the PC has reported its bases, a proposal on a vendor base notes that the base may change to Generic.
- Verified catalogue values (nozzle range, density) are checked against the registry, a bad one names the line.
- slice-agent: `GET /filament-bases` skips a damaged preset instead of failing with 500, and every preset JSON is read with a BOM allowed.
