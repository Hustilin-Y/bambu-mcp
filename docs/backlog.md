# Backlog

Open checks and deferred work, newest first. Each item names where its details live. Remove an item when it is done, in the same PR as the change that closes it.

## Owner checks, not done yet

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

### AMS drying (PR #21, the command not yet sent to the P2S)

Details: `docs/miniapp-spool-inventory-check.md`, section "AMS drying", D1 to D6. Spec 17.6, AC7.7.

- [ ] D1: start PLA 45 °C for 1 h from the tab with the printer idle. Within 30 s «Сушит», the printer screen shows drying.
- [ ] D2: if "Принтер не принял команду сушки", stop and note the time: the LAN authorization lock may refuse this command.
- [ ] D3: stop from the tab, no Telegram text.
- [ ] D4: a drying that ends by itself sends one text «Сушка AMS 1 закончилась».
- [ ] D5: during a print the card says drying is not available.
- [ ] D6: "посуши AMS 1" to the assistant uses `dry_ams`.
- [ ] After D1 to D4 pass: take `ams_drying` out of `unverified` in `src/bambu_profiles/p2s.toml` (and the three tests that pin it).

Seen live on 2026-11-29 (read only): a drying started from the printer's screen (PLA, 45 °C, 12 h) is read correctly by `ams_status`: status, minutes left, target and the "already drying" reason.

## Deferred from the PR #28 review

- After thinning, "слой N из M" counts only the kept layers (the z is right).
- A kit plate skipped for a G-code over the cap silently shows the first plate, and a file that is never written keeps "Траектории появятся после новой нарезки".
- The last thinning step may keep only layer 0 of a plate and usually drops the top layer.
- In Траектории, a lost WebGL context still says "открой модель снова".
- `/v1/jobs/<id>/toolpath.bin` does not check `sliced_file` (the snapshot flag already hides it).
- `G91` does not make E relative in the toolpath reader (Bambu Studio always emits `M83`).
- If the slider is still slow on a phone: build the line buffers once per plate and filters, cut the layer range in the draw call.

## Deferred from the PR #21 reviews

Minor findings the final reviews raised and the fix pass left alone.

Spool inventory:
- [ ] `net_g` accepts 0.5 g while the error text says "от 1 до 10000 г" (`app_spools.py`).
- [ ] A new spool of a material with no `defaults` leaves the price empty, and the refusal does not name the missing field.
- [ ] A spool mapped to two places shows only the lowest slot number (slot 3 and external show «Внешняя»).
- [ ] A put into a slot of an AMS unit that is not installed keeps the mapping after «Принтер не видит этот AMS».
- [ ] Wording: «катушка сейчас в печати», «Убрать? Уйдёт с внешней катушки» (spec form: «Убрать №12? Она уйдёт из слота 2»).
- [ ] `tray_exist_bits` layout for AMS HT ids (128 and up) is unverified: a loaded HT slot would show empty.
- [ ] Focus on redraw: the search field and the card's inputs are re-attached on each poll. Check on the phone whether the keyboard stays open while typing.

AMS drying:
- [ ] The end text can repeat when the status flaps drying → off → drying → off across minutes.
- [ ] The allowlist takes any `cooling_temp` of 45 or more, no upper bound.
- [ ] AMS HT ids (128 and up) would get a drying card whose start answers 422: list only units `0..ams_units-1`.
- [ ] Offline or UNKNOWN state shows «Во время печати сушка недоступна».
- [ ] Stop is accepted during "stopping", and the stop buttons are not disabled while the service is down.
- [ ] «Останавливает» should read «Останавливается».
- [ ] Missing tests: no end text after a restart, the 30 s watch with reports that carry no dryer data, a stop during "starting". `test_a1_refuses` ends with an assertion that checks nothing.
- [ ] Not settled until the live check: whether a stop from the printer's screen ends through "stopping" or "cooling", and whether cooling after our own stop can last longer than 5 minutes (it would then send the end text).
