### Added
- Print tab v2, step 3 (the filament knowledge base in «Склад»): `update_spool` gains `clear`, a list of `line_id`, `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g` to empty. Clearing `line_id` also clears `spool_kind` and a catalogue tare (a measured tare and `colour_slug` stay). A field cannot be given and cleared in one call.
- The tab's spool edit route (`POST /v1/spools/{id}`) takes the knowledge-base fields (`line_id`, `spool_kind`, `batch`, `seller`, `bought_on`, `colour_slug`, `low_stock_g`) and `clear`, with the same checks as `update_spool` (one shared function, `spool_edit.check_kb_fields`). A refusal is a 422 with a Russian `error`.
- `GET /v1/spools/{id}`: the spool card for the tab. Every spool field with the knowledge-base ones, `print_as` (the preset a slice would use for the printer's current nozzle, the six shown keys with their value and source: a calibration with its date, the catalogue, or "базовый пресет <base>" without a number), the line summary and the last 10 weighings. Opening a card never wakes the PC. A spool whose line is gone says «линейка <id> не найдена».
- `GET /v1/catalogue/lines` (compact list for the line picker: id, brand, name, material, tags, local) and `GET /v1/catalogue/lines/{id}` (one line in full, an unverified line's maker values under `reference`, "справка, не применяется"). An unknown id is a 404 with a Russian `error`.
- Spool badges: `low`, `dry_due` (the drying reminder's rule, for any active spool), `no_calibration` (linked, no calibrated value for the current nozzle), `no_line`. In `GET /v1/spools` entries (with `last_dried_on`), in the card and per slot spool in `/v1/snapshot`.

### Changed
- `bought_on` in the future is refused (`add_spool` and `update_spool` too), an empty `batch` or `seller` is refused (use `clear`).

### Removed
- `update_spool(low_stock_default=true)`: use `clear=["low_stock_g"]`. `multiclaude/addon/rules.md` says so.
