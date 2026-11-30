# Backlog

Open checks and deferred work, newest first. Each item names where its details live. Remove an item when it is done, in the same PR as the change that closes it.

## Multi-colour printing (PR #37–#42, 2026-11-30)

Spec: `docs/superpowers/specs/2026-11-30-multicolor-prints-design.md`, plan: `docs/superpowers/plans/2026-11-30-multicolor-prints.md`, live check: `docs/multicolor-golden-test.md`.

### Owner steps, not done yet

- [ ] Restart `bambu-service` after #42: the code is in `/srv/bambu/app`, but the 22:17 restart picked up only #37–#41. The assistant cannot restart it (its sudo covers only the bot's units); a sudoers line for `systemctl restart bambu-service` alone would let it.
- [ ] Update slice-agent on the PC: `git pull`, `uv sync`, `filaments` in `slice-agent.toml` lists PLA, PLA Silk and PETG (`flatten` after a change), restart the task. Instructions for Claude on the PC: `~/workspaces/shiba/outbox/pc-slice-agent-update.md`.
- [ ] Test slice of the Чукі paw (plan, task 7): `create_job_from_3mf` on `~/workspaces/shiba/prints/paw-names/single/Чукі.3mf`, `propose_job(slots={"3": 4, "1": 3})`, `slice_job`. Filaments 1 and 3 have grams, the plate picture shows the name in the top colour, there is a prime tower. If only one filament has grams, the CLI dropped the paint: stop. Record the result in `docs/multicolor-golden-test.md`.
- [ ] First multi-colour print, supervised (task 10): `prepare_print`, the owner presses «Стол чистый, печатать» and watches the first layers: base from slot 4, top from slot 3, unused filaments never loaded. If it works, a separate PR takes `multi_filament` out of `unverified` in `p2s.toml` and `a1.toml` (and the tests that pin it).
- [ ] Note: slot 3 holds wood-colour PLA, not white, so the paw's top would print brown.

### Deferred from the final review

- [ ] A failed «Цвет N: сменить слот» press (`fpick`/`fslot`) is only logged; the owner sees nothing. The single slot press answers with a message.
- [ ] The multi-colour proposal ignores `MAX_BUTTONS`: with ~8 colours plus variants and reset it can go over.
- [ ] The start confirmation keeps the single-slot line (the first colour's) above the «🎨 Цвет N» lines, so it reads as one slot.
- [ ] A legacy spool colour that is not `#RRGGBB` goes to slice-agent as is and gives a generic slice failure. Check it in `_multi_plan` and say «исправь через update_spool».
- [ ] `readymade`'s DOCTYPE/ENTITY check can be bypassed by a UTF-16 member; `clean_3mf` `.decode("utf-8")`s `.model` files without catching errors. Refuse any non-UTF-8 member.
- [ ] No cap on the number of zip members or the total uncompressed size of a 3MF (only 64 MB per member).
- [ ] A kit whose plate is unknown at the start books plate 1's grams for a multi-colour print and never re-picks the plate (the single path does).
- [ ] Ruling 12: only `flush_volumes_*` are removed from the author's project settings; the other keys stay and are overridden by `--load-settings`. Confirm on the test slice.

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

- If the slider is still slow on a phone: build the line buffers once per plate and filters, cut the layer range in the draw call.

## Deferred from the PR #21 reviews

Left after the minors batch: both need the printer.

- [ ] `tray_exist_bits` layout for AMS HT ids (128 and up) is unverified: a loaded HT slot would show empty.
- [ ] Not settled until the live check: whether a stop from the printer's screen ends through "stopping" or "cooling", and whether cooling after our own stop can last longer than 5 minutes (it would then send the end text).
- [ ] «Слот пуст» also goes through `twice()` and is not disabled while the service is down (one line with its `off` parameter).
