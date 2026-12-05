### Added
- Print quality program, stage 0 and 1 docs: the owner's physical setup check list (`docs/print-quality-stage0-check.md`), the baseline table (`docs/print-quality-baseline.md`), and the spec and plan for the program.
- Scan intake: the `attach_scan` tool stores a scan of a printed reference coupon (JPEG, PNG or TIFF, from `scans_root`) against a print and runs the banding analysis on wall coupons, and the `scans` tool lists them (store migration 22, new `scans_root` setting).
- Print passport data: a sliced job records each filament's generated preset (name and values hash) in its result, and a started print records the `print_flags` sent and the printer firmware (from the `get_version` reply) on its journal row (store migration 22).
