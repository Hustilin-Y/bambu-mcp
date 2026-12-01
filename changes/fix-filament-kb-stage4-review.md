### Fixed

- Drying reminder: a composite or variant material (PA-CF, PAHT-CF, PA12, PET-CF, PETG-HF) takes its base polymer's hygroscopic level instead of falling to `low` and never being reminded.
- `update_spool` takes `low_stock_default=true` to drop a spool's own low-stock threshold, so the service default applies again.
- A test string with an invalid escape sequence no longer raises a SyntaxWarning.
