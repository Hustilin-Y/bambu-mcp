# Backlog

Open checks and deferred work, newest first. Each item names where its details live. Remove an item when it is done, in the same PR as the change that closes it. Planned stages and their order: `docs/roadmap.md`.

## Owner checks pass (order readiness A8, 2026-12-07)

One pass over the `docs/*-check.md` lists against what `bambu.db` shows was used from 2026-11-24 to
2026-12-06: 62 jobs, 65 prints (58 through jobs, 7 external), 10 spools (7 linked to a KB line, 5 dried).
A list not named below stays as it was.

- Accepted by daily use: `miniapp-phase1` to `phase4`, `miniapp-ux-step1` to `step5`,
  `miniapp-spool-inventory`, `print-tab-v2-step2` to `step5`, `print-tab-stock-v3`, `print-tab-visual`,
  `filament-kb-stage1`, `filament-kb-stage4`, `foreign-prints`, `miniapp-toolpaths`.
- Run with calibration (order readiness block B), not deferred: `filament-kb-stage2` and
  `filament-kb-stage5` (no calibration and no run stored yet, the temperature tower is first),
  `print-quality-stage0` and `stage1` (no scan yet), `print-quality-stage2` (three spools unlinked).
- Deferred until after the first orders: `prices-check` (no links yet), the part compiler (1 job of 62).
- Not accepted, deferred to the end of the plan: `plate-check-check`. 7 of 11 checks were
  `unsure (light_off)`. The fix turns the chamber light on before the frame, and a scratched plate must not
  read as occupied (roadmap, Print safety P1).
- The fit question comes back for parts with fits only (roadmap, Orders F): `fit_results` is empty.

## Print tab: 3D stage for prints started elsewhere (visual step PR 4, built 2026-12-03, not deployed)

Plan: `docs/superpowers/plans/2026-12-03-print-tab-visual.md`, Task 13. Live check: F1 to F6 in
`docs/print-tab-visual-check.md`. Open:

- [ ] A print started from Bambu Studio shows its toolpaths on the stage.
- [ ] The service's memory during the build stays under `MemoryMax=200M` (1.5M segments peaked at +13 MB on the
  PC, the old laptop may differ).
- [ ] How long the build takes on workshop, and that the bot answers meanwhile.

## Printer controls in the Print tab (deferred from the visual step, 2026-12-02)

The owner wants light, fan, temperature and speed controls in the tab, but not in the visual step
(`docs/superpowers/plans/2026-12-03-print-tab-visual.md`, which only reads them). Needs its own spec first:

- What to control: chamber and work light (`lights_report` is already in every P2S report), part / aux /
  chamber fans, nozzle and bed targets, speed level (`spd_lvl` 1 to 4).
- Each is a new service POST under `/v1/` with the profile's allowed ranges, refused while the service
  is down, logged in the journal. Not a start, resume or stop: those stay presses on the service's own
  Telegram buttons.
- Which MQTT commands the P2S takes for each (ledctrl, print speed, G-code M106 / M104 / M140 through
  `gcode_line`) and what it echoes: a spike on the printer first, like stage 3's.
- Whether a temperature change during a print needs a confirmation in Telegram.
- The tiles of the visual step become the entry points (a tap opens the control sheet).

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

### Print tab visual step, PR 1: telemetry fields (not deployed yet)

Details: `docs/print-tab-visual-check.md`, L1 to L6 and G1 to G3. The field names come from the recorded
reports in `tests/fixtures/p2s/`, their meaning is not yet checked against the printer's screen.

- [ ] L1: `device.ctc.info.temp` is the chamber temperature.
- [ ] L2, L3: `big_fan1_speed` is the aux (side) fan, `big_fan2_speed` the chamber fan, airduct part 32 the aux fan, and the 0..15 to percent rounding matches the screen.
- [ ] L4: the packed `device.extruder` / `device.bed` temperatures (low 16 bits current, high 16 target) hold while heating, and whether deltas ever carry them without the plain keys.
- [ ] L5: `spd_mag` and the screen's names for speed levels 1, 3, 4.
- [ ] L6: `layer_num` against the toolpath layer numbers (for the stage, PR 3).
- [ ] G1 to G3: the logo file on workshop, replaced, and a bad file.

### Print tab v2, steps 2 and 3 (PR #56, #58, deployed 2026-12-02)

Checked on the phone 2026-12-02 in the dark theme: the step 2 list (weigh then save, retire and restore, slot picker) and the step 3 list (badges, line link and unlink, «Печатать будет так», line summary, clearing a field, a future purchase date refused, weighings) all pass. The owner's three remarks are done in PR feat/tab-stock-polish: the slot «!» only for «мало» and «пора сушить», the line sources folded, the retired spools as a list of their own.

- [ ] The same checks once in Telegram's light theme (`docs/print-tab-v2-step2-check.md`, `docs/print-tab-v2-step3-check.md`).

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
