### Added
- Filament knowledge base, stage 4: spool care. Migration 21 (schema v21) adds `spools.last_dried_on`, `spools.low_stock_g` and `spools.low_notified_at`. Existing rows are untouched, the migration runs on the service restart (restart only while the printer is idle).
- Catalogue: lines carry owner `tips` (short Russian hints) and a `hygroscopic` level (`low`, `medium`, `high`). A line without a stated level takes its material's default. The 16 researched ELEGOO and SUNLU lines all use the material default (no maker states a level), and their tips hold no plate or glue advice because the sources have none.
- Drying dates: `dry_ams` without `temp` and `hours` takes them from the loaded spools' catalogue lines (lowest `dry_c`, longest `dry_h`, clamped to the printer's range), a spool without a line or values uses its material preset. A run that ends by itself sets `last_dried_on` to today on every active spool mapped to the unit, a run you stop does not count. New MCP tool `mark_dried(spool_id, dried_on?)` records a drying outside the AMS (oven, dryer box). `spools` shows `last_dried_on` and `low_stock_g`.
- Daily drying reminder: one Telegram message per day, at or after `dry_remind_hour` (owner's time), listing the spools in AMS slots whose hygroscopic level (the spool's line, or its material when it has no line) is `high` or `medium` and whose last drying is older than `dry_remind_days_high` / `dry_remind_days_medium` days or unknown. Nothing is sent when nothing is due.
- Low-stock notice: one Telegram message when a spool's remaining grams fall to its threshold (`low_stock_g` in `config.toml`, per-spool override via `add_spool` / `update_spool`, 0 turns it off). The message names the remaining grams and the last purchase. It fires once per fall: the mark clears when the spool is above the threshold again. Checked after weighings, grams edits, print bookings and every 10 minutes.
- Tips: `load_spool` returns the spool line's `tips`, the Mini App shows the first tip under the slot after a spool is put there, and a print proposal adds one «Совет:» line per filament line. A tips failure never blocks a proposal or a slot put.
- Config keys in `config.toml`: `dry_remind_days_high` (7), `dry_remind_days_medium` (21), `dry_remind_hour` (10), `low_stock_g` (150).
- Assistant rules for `mark_dried`, drying defaults, tips and the reminder context. Owner check list: `docs/filament-kb-stage4-check.md`.

### Changed
- First run after deploy: spools already at or below the low-stock threshold are stamped silently (meta `low_stock_baseline`), so there is no burst of notices for them. Only a later fall under the threshold notifies.
- The AMS drying preset in the Mini App and `dry_ams` use the same line-based defaults.

### Deploy
- Restart `bambu-service` while the printer is idle (migration 21), run `multiclaude/install.sh` (router and rules changed) and `assistant relay deploy` (`multiclaude/addon/relay-public/spools.js` changed).
