# Print tab: spool inventory and AMS slots, the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 16 (16.5a for the insertion question), acceptance AC6.8 and AC6.11. The automatic criteria are covered by the tests.

## Deploy (each step with the owner's OK)

1. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `uv sync --frozen --no-dev`, `/srv/bambu/app/multiclaude/install.sh`. `install.sh` copies `relay-public/`, so `spools.js` goes with `print.js`.
2. `sudo systemctl restart bambu-service`, only while the printer does not print. The store migrates to version 15 (a new table `slot_presence`, spools untouched). The first report after the restart only records which slots hold filament: no questions, no Telegram texts.
3. `assistant relay deploy` once, for the tab. It restarts the router, so the assistant should be asleep.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | Open the tab, «Склад» | Your four spools: №1 to №4, slotted ones first, "640 из 1000 г" style lines with a bar, "Слот N" or "на складе" |
| 2 | Search "4", then "sunlu", then the PLA chip | Only the matching spools |
| 3 | «+ Новая катушка» | The form starts on the newest spool's material with its brand, price and weight. Pick a colour from the palette: the name fills in. «Добавить» |
| 4 | After adding | A large "№5" and "Напиши №5 на катушке". Write it on the spool |
| 5 | Open №5, change «Осталось», «Полная катушка», «Сохранить» | The list shows the new grams |
| 6 | Printer idle, tap a slot chip, «Поставить катушку», pick №5 | "Слот N: №5, отправил на принтер." The printer screen and Bambu Studio show the material and colour within a few seconds (AC6.8) |
| 7 | The same while printing (another slot than the one printing) | "сохранена. Принтер занят…", the slot says "На принтер отправлю, когда он освободится". After the print: «Отправить на принтер» on that slot |
| 8 | Tap the slot that feeds the print | "Слот печатает сейчас", no buttons |
| 9 | Take a drying spool out of its slot | The chip says "пусто · №N вынута", the mapping stays |
| 10 | Put it back | One Telegram text "В слот N вставили филамент…". The chip shows ❓, the slot asks "Это №N …?". «Да, она»: with the printer idle it goes to the printer (AC6.11) |
| 11 | «Убрать со склада» on a spool | The button asks once more ("Убрать? Уйдёт из слота N"), a second press retires it. «Показать убранные» → «Вернуть на склад» brings it back |
| 12 | «Слот пуст» | Asks once more, then the slot has no spool |

Not checked on the P2S yet: what the printer reports in the seconds after a spool without RFID goes in (step 10). If no question comes, send Claude the time you inserted it.

## A preset slice-agent does not know

The tab lists Bambu's generic presets (PLA, PLA Silk, PLA HS, PLA-CF, PETG, PETG HF, PETG-CF, ABS, ASA, PA, PC, TPU, PVA). slice-agent on the PC slices only the presets in its own list: today Generic PLA, PETG, ABS and ASA `@BBL P2S`. A spool with another preset can be stored and loaded into a slot, but slicing for it fails with "unknown filament" until you add it:

1. Edit `%LOCALAPPDATA%\bambu-mcp\slice-agent.toml`, add the preset to `filaments`, e.g. `"Generic PETG-CF @BBL P2S"`.
2. Run `slice-agent flatten` on the PC (it writes `profiles\filament-*.json`).
3. Restart slice-agent's scheduled task.

Anything that differs: a screenshot and the step number to Claude.

## AMS drying (spec section 17)

The drying command comes from Bambu Studio's sources. It was checked live on the P2S on 2026-12-01 (D1 to D4), and `ams_drying` is no longer in the profile's `unverified` list. Claude sends nothing to the printer for this check: you press the buttons.

| # | Do | See |
| --- | --- | --- |
| D1 | Printer idle, no print planned for an hour. In the tab under the slots: «Сушка» on «Сушка AMS 1». Set 45 °C and 1 ч with − / +, «Начать сушку» | "Запускаю сушку…", then within 30 s «Сушит · PLA · 45 °C · ещё 1 ч 0 мин». The printer screen shows the AMS drying (AC7.7) |
| D2 | If instead "Принтер не принял команду сушки" | Stop here. Tell Claude the time: the LAN authorization lock may refuse this command too |
| D3 | «Остановить», then «Точно остановить?» | The printer stops drying, the card goes back to «Не сушит». No Telegram text |
| D4 | Start again for 1 h and let it finish | One Telegram text «🌬 Сушка AMS 1 закончилась.» |
| D5 | While a print runs | The card says «Во время печати сушка недоступна», no button |
| D6 | Ask the assistant "посуши AMS 1" | It uses `dry_ams`. The same card shows the drying |

### Results

- D1 passed 2026-12-01: the P2S took the command over LAN (`sent ams_filament_drying: AMS 0 PLA 45 C 1 h`), the card showed «Сушит» and `ams_status` reported drying, 45 °C, 1 h. While drying the printer reports `dry_sf_reason` 6, «Уже сушит».
- D2: not reached, the command was accepted.
- D3 passed: stop sent, the card went back to «Не сушит», no Telegram text.
- D4 passed: a 1 h drying ran to its end and the owner got one «🌬 Сушка AMS 1 закончилась.».
- D5, D6: not checked yet.
