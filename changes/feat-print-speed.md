### Added
- `set_print_speed` MCP tool: set the running or paused print's speed level (silent, standard, sport, ludicrous). The link sends `print_speed` with param `"1"`..`"4"`, checked like every other write.
- `printer_status` reports `speed_level` (by name) and `speed_percent`.
