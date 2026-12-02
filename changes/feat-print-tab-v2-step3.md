### Added
- Print tab v2, step 3 (the filament knowledge base in «Склад»): `update_spool` gains `clear`, a list of `line_id`, `spool_kind`, `batch`, `colour_slug`, `seller`, `bought_on`, `low_stock_g` to empty. Clearing `line_id` also clears `spool_kind` and a catalogue tare (a measured tare and `colour_slug` stay). A field cannot be given and cleared in one call.
- The tab's spool edit route (`POST /v1/spools/{id}`) takes the knowledge-base fields (`line_id`, `spool_kind`, `batch`, `seller`, `bought_on`, `colour_slug`, `low_stock_g`) and `clear`, with the same checks as `update_spool` (one shared function, `spool_edit.check_kb_fields`). A refusal is a 422 with a Russian `error`.

### Changed
- `bought_on` in the future is refused (`add_spool` and `update_spool` too), an empty `batch` or `seller` is refused (use `clear`).

### Removed
- `update_spool(low_stock_default=true)`: use `clear=["low_stock_g"]`. `multiclaude/addon/rules.md` says so.
