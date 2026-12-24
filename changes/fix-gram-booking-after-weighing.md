### Added
- Store migration 27: `spool_counts` (when a spool was last weighed or its weight set, filled from the weighings so far) and `print_counted` (the grams of a running print that were on the scale already).

### Changed
- `update_print` changes a spool's remaining grams only if it was not weighed, nor its weight set by hand, after the print ended. The print's own grams and cost change as before.

### Fixed
- A correction of an old print, a late spool answer or «Допечаталась» no longer moves grams the scale has counted: a spool weighed at 950 g stays at 950 g.
- A spool weighed while a print runs keeps the rest of that print deducted (by the percent last seen), so its end does not leave plastic uncounted, and a cancelled print takes only what it printed since. The weighing's drift compares the scale with what the spool should hold at that moment, and the note says how much the print still takes.
- «Допечаталась» books the spools the print was booked to at its start, not the ones in the slots by now, and keeps a correction made before the answer.
- A multi-colour print asks for its spool when any of its filaments has none, not only the first.
- `update_print` refuses `grams` that are not a finite number.
