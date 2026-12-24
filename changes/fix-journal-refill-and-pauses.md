### Added
- AMS auto refill: a single-colour print that went on from another spool shares its grams and cost between the spools, by the percent at each change. Telegram says how, and asks to retire the first spool if it is empty. `print_history` lists the spools, `update_print` corrects one with `filament_index`.
- Before a migration the service keeps a copy of the database beside it (`bambu.db.before-v<N>`).

### Changed
- A print's duration, energy and amortization no longer include its pauses.
- A database migrated by newer code is refused at the start with a message naming both versions, instead of being opened as it is.

### Fixed
- The file of a print started elsewhere that could not be read at the start (`ftps_failed`) is read once more at the end.
- A write that met another thread's write failed at once with "database is locked". It waits its turn now.
