### Added
- Filament effects: a catalogue line has an `effect` and each colour slug can have `colour_effects` (table in `bambu_mcp/effects.py`: strength factor estimate, abrasive flag, Russian label). `catalogue_line` shows them, and the 16 built-in lines got an effect from their name.
- Printer state: `printer_status` shows `nozzle_kind` (material and flow, from the nozzle type `HS01` = hardened steel), `ams_status` shows each tray's `cali_idx` (the printer's own K record) and the AMS unit humidity as `humidity_pct`. Printer profiles gain `hardened_nozzles` (p2s: 0.4).
- Material checks (`bambu_mcp/material_checks.py`) with new settings `effect_warn_factor` (0.85) and `ams_humidity_warn_pct` (40).
- Proposal lines: a weak effect for the goal «Прочно» or a part with the new manifest hint `loads: true` (with a stronger owned spool of the same material when there is one), drying (never dried or overdue) with the AMS humidity, and the printer's own K record selected for the slot.

### Changed
- Slot pick passes over an abrasive spool that the nozzle cannot take (not hardened, or 0.2 mm). Forcing such a spool keeps the slot and adds a ⛔ reason to the proposal.
