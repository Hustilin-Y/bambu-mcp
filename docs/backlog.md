# Backlog

Open checks and deferred work, newest first. Each item names where its details live. Remove an item when it is done, in the same PR as the change that closes it. Planned stages and their order: `docs/roadmap.md`.

## Multi-colour printing (PR #37–#42, 2026-11-30)

Spec: `docs/superpowers/specs/2026-11-30-multicolor-prints-design.md`, plan: `docs/superpowers/plans/2026-11-30-multicolor-prints.md`, live check: `docs/multicolor-golden-test.md`.

Checked live 2026-12-01: the Чукі paw sliced and printed in two colours (print 27). `multi_filament` is out of `unverified` in `p2s.toml`; `a1.toml` keeps it.

### Executor rulings (check when convenient)

Full list with the cost if wrong in `.superpowers/sdd/2026-11-30-multicolor-prints/progress.md` (local, not in git). In short:

- A Cyrillic job name from a 3MF is transliterated («Чукі» → «Chuki»; the manifest name is ASCII only), the original stays in `source.original_name`. The text on the model itself is untouched.
- Slots are picked over the whole job, not per plate: a kit needing more distinct colours than slots will not slice.
- A multi-colour print ending without a percent gives every spool its plastic back and asks nothing; fix grams with `update_print(filament_index=…)`.
- `bambu-mcp upload --3mf` builds the job on the client and posts it to the existing `/jobs`; no new endpoint.
- `multi_filament` in a profile's `unverified` is a capability, not a profile field.
- `evaluate_job` variant costs of a multi-colour job are priced at the first filament's spool.
- The Print tab shows only the owner's chosen slot per colour; an auto-picked one shows empty.
- On the PC, unused declared filaments get the first used filament's preset.

## Owner checks, not done yet

### Print tab v2, step 2 (PR #56, deployed 2026-12-02)

Checked on the phone 2026-12-02 in the dark theme: the three segments open, «Склад» lists the spools with filters, search and the retired toggle, «Новая катушка» is prefilled, «Принтер» (camera, slots, drying card, ready jobs) and «Модели» work as before. The background band under the segments in «Принтер» and «Модели» is fixed in PR fix/print-tab-legacy-bg. Still to press, steps in `docs/print-tab-v2-step2-check.md`:

- [ ] Open a spool, weigh it, then «Сохранить»: the remaining grams stay as weighed (the final-review bug).
- [ ] Edit a spool, «Убрать со склада» with its confirm, then restore it from «Показать убранные».
- [ ] «Принтер»: tap a slot, the picker shows «Загружаю катушки…» and then the list, pick a spool.
- [ ] Everything above once more in Telegram's light theme.

### Timelapse for prints the service starts (PR #29)

- [ ] After the deploy, one print started from Telegram or the tab: its timelapse shows in Bambu Studio's device page like a Studio print's. If it does not, the P2S may want another flag in `project_file` (Studio's own payload is the reference).

### Toolpaths in 3D (PR #28, deployed 2026-11-29)

Details: `docs/miniapp-toolpaths-check.md`.

- [ ] AC8.3: the checks in `docs/miniapp-toolpaths-check.md` on the phone, including how smooth the slider is on a big plate.

### Prints started elsewhere (PR #25, deployed 2026-11-29)

Details: `docs/foreign-prints-check.md`.

- [ ] Prints started elsewhere: live check in `docs/foreign-prints-check.md`. Unverified: that Bambu Studio names the file on the stick after the print, and what the printer screen reports as task id.

### Spool inventory and AMS slots (PR #21, deployed 2026-11-29)

Details: `docs/miniapp-spool-inventory-check.md`, table "Checks", steps 1 to 12.

- [ ] Склад list, search, material chips (steps 1, 2).
- [ ] New spool prefilled from the newest spool, palette, the big «№N» to write on the spool (steps 3, 4).
- [ ] Edit remaining grams, «Полная катушка» (step 5).
- [ ] Put a spool into a slot while idle: the printer screen and Bambu Studio show the material and colour (step 6, AC6.8).
- [ ] Put while printing saves only the mapping, «Отправить на принтер» after the print (step 7). The slot feeding the print offers nothing (step 8).
- [ ] Take a drying spool out: «пусто · №N вынута». Put it back: one Telegram text, «Это №N?», «Да, она» (steps 9, 10, AC6.11). Not checked on the P2S: what the printer reports right after a spool without RFID goes in.
- [ ] «Убрать со склада» asks once, «Вернуть на склад» (step 11). «Слот пуст» asks once (step 12).

### AMS drying (PR #21, D1 to D4 passed 2026-12-01)

Details: `docs/miniapp-spool-inventory-check.md`, section "AMS drying", D1 to D6. Spec 17.6, AC7.7.

- [ ] D5: during a print the card says drying is not available.
- [ ] D6: "посуши AMS 1" to the assistant uses `dry_ams`.

Seen live on 2026-11-29 (read only): a drying started from the printer's screen (PLA, 45 °C, 12 h) is read correctly by `ams_status`: status, minutes left, target and the "already drying" reason.

## Deferred from the PR #28 review

- If the slider is still slow on a phone: build the line buffers once per plate and filters, cut the layer range in the draw call.

## Deferred from the PR #21 reviews

Left after the minors batch: both need the printer.

- [ ] `tray_exist_bits` layout for AMS HT ids (128 and up) is unverified: a loaded HT slot would show empty.
- [ ] Not settled until the live check: whether a stop from the printer's screen ends through "stopping" or "cooling", and whether cooling after our own stop can last longer than 5 minutes (it would then send the end text).
- [ ] «Слот пуст» also goes through `twice()` and is not disabled while the service is down (one line with its `off` parameter).
