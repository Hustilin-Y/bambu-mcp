### Added
- A bed that `set_bed_temp` left heating with no print is told in Telegram every hour, with the button «Выключить стол».

### Changed
- An auto resume takes a second look 5 seconds after the pause, on a fresh report: an error the printer sends right after `PAUSE` stops it, and the owner is told ("Сам не продолжаю"). Before, the first report alone decided.
- A start confirmation is bound to the spools it named. Mapping another spool to the slot, or a warning the question did not show (another colour in the slot by now), refuses the press and says why. A confirmation waiting during the update is refused once.
- `map_slot` refuses a slot the printer does not have, and takes the spool out of its old slot, as the tab does.

### Fixed
- An AMS drying run stopped early on the printer's screen no longer marks the spools as dried: the message says how much time was left.
