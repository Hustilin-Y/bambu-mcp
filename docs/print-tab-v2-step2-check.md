# Print tab v2, step 2 (shell and «Склад»): the owner's check

Design: `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`, sections 2 and 4. Plan:
`docs/superpowers/plans/2026-12-01-print-tab-v2-step2-shell-and-stock.md`. The automatic criteria are covered by the
tests (`node --test "tests/tab/*.test.mjs"`, `uv run pytest tests/router`).

## Deploy (each step with the owner's OK)

1. multiclaude: print tab v2 step 1 (data answers for tab requests) deployed first (done). Without it the tab gets no
   `data` and «Склад» stays on «Загружаю склад…».
2. bambu-mcp: this branch merged, `dev` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`,
   then a router restart. No `bambu-service` restart: the service code did not change.
3. `assistant relay deploy` once, for the tab (`print.js`, `legacy-print.js`, `spools.js`). It restarts the router, so
   the assistant should be asleep.

## Checks

Run every check twice: once with Telegram in the light theme, once in the dark one (Telegram settings, «Оформление»).
In the dark theme every text must be readable: nothing black on dark, nothing white on light.

### The shell

| # | Do | See |
| --- | --- | --- |
| 1 | Open the tab | A header "Принтер: <state>", the segments «Принтер / Модели / Склад», then the printer page as before. The text has the same size and font as the chat |
| 2 | «Модели», then close and open the tab again | It opens on «Модели»: the last segment is remembered |
| 3 | Switch the Telegram theme while the tab is open | The tab follows without a reload. Header, segments and «Склад» sit on the same background as «Принтер», no band |
| 4 | «Модели», open a model, then Telegram's back button (top left) | Back in the models grid, the header and the segments are still there |
| 5 | Stop `bambu-service` for a minute (printer idle), look at «Принтер» | The header says the outage next to the printer's state, and the banner at the top of the page says it too. Start the service again: both go |

### «Склад» (parity with the old page)

| # | Do | See |
| --- | --- | --- |
| S1 | «Склад» | «Загружаю склад…» for a moment, then your spools: slotted ones first, "640 из 1000 г" lines with a bar, "Слот N" or "на складе" |
| S2 | Search "4", then a brand ("sunlu"), then a colour ("бел") | Only the matching spools. Clear the search |
| S3 | Tap a material chip, then «Все» | Only that material, then all |
| S4 | «Убранные ▸» | A list of the retired spools only, faded, with "убрана", under «Убранные». «‹ Склад» goes back to the active list |
| S5 | «+ Новая катушка» | The form starts on the newest spool's material with its brand, price and weight. Pick another material: brand, price and weight change to that material's |
| S6 | Tap a palette colour, then the own-colour square | The name fills in from the palette, the chosen colour has a ring. The own colour picker opens |
| S7 | «Добавить» | A large "№N" and "Напиши №N на катушке.". «Готово» goes back to the list, the new spool is in it |
| S8 | Open a spool, change «Осталось», «Сохранить» | Back to the list, the row shows the new grams |
| S9 | Open a spool, «Полная катушка», «Сохранить» | Its grams equal the net weight |
| S10 | Open a spool with a tare, enter the scale reading in «Вес с катушкой, г», «Взвесить» | "Осталось N г" under the field, «Осталось, г» follows. A reading far from the book adds the drift note in red |
| S10a | Right after S10, «Сохранить» without touching any field | Back to the list, the spool keeps the grams from the weighing (not the ones from before it) |
| S11 | Open a spool without a tare | The weighing field is off: "Нет тары: укажи линейку или взвесь пустую катушку" |
| S12 | «Убрать со склада» on a slotted spool | The button asks once more ("Убрать №N? Она уйдёт из слота N"). Wait 4 s: it goes back. Press twice: back to the list, the spool is gone |
| S13 | «Убранные ▸», open that spool, «Вернуть на склад» | It is back in the active list |
| S14 | In a spool's card, Telegram's back button (top left) | Back to the list. On a client without it, «‹ Назад» above the card does the same |
| S15 | Stop `bambu-service` for a minute (printer idle), open «Склад» or toggle «Показать убранные» | The router's Russian error in red above the list, the last list stays. Start the service again |
| S16 | Scroll a long «Склад» list to the top, then ask the assistant to start a print (or «Остановить…» for a running one) | The confirmation sheet shows at once at the bottom edge of the screen over the list, its buttons work as on «Принтер» |

### «Принтер»

| # | Do | See |
| --- | --- | --- |
| P1 | Close and open the tab, go straight to «Принтер», tap a slot chip, «Поставить катушку» | «Загружаю катушки…» for a moment (never an empty list), then the free spools |
| P2 | Pick a spool whose catalogue line has tips | "Слот N: №M …", and «Совет: …» with the line's first tip under the slot while that spool stays there (this did not show before this branch) |
| P3 | The drying cards under the slots | Unchanged: «Сушка», − / +, «Начать сушку», «Остановить» asks once |
| P4 | A start from a job, a pause or a stop | Unchanged: the confirmation sheet and the Telegram buttons as before |

Anything that differs: a screenshot, the theme and the step number to Claude.
