### Added
- After a failed or cancelled print Telegram asks why, with buttons (adhesion, spaghetti, layer shift, extrusion, warping, supports, filament, owner, other); the answer is stored in the print journal (store migration 26: `prints.failure`, `prints.failure_note`).
- `update_print(failure=..., failure_note=...)` records the reason in words; `print_history` returns `failure` and `failure_note`.

### Changed
- `ask_fit` takes `"fits"`, the new default: «Как села деталь» comes back, but only after a part whose role map has mating or thread faces or whose goal is fit. `true` and `false` keep their old meaning.
