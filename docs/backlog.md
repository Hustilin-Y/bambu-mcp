# Backlog

Open checks and deferred work, newest first. Each item names where its details live. Remove an item when it is done, in the same PR as the change that closes it.

## Многоцветная печать (PR #37–#42, 2026-11-30)

Спека: `docs/superpowers/specs/2026-11-30-multicolor-prints-design.md`, план: `docs/superpowers/plans/2026-11-30-multicolor-prints.md`, проверка: `docs/multicolor-golden-test.md`. Пишу по-русски по просьбе владельца.

### Шаги владельца, ещё не сделаны

- [ ] Перезапустить `bambu-service` после #42: код уже лежит в `/srv/bambu/app`, а перезапуск в 22:17 подхватил только #37–#41. Сам ассистент перезапустить не может, sudo у него только для служб бота. Вариант: строка в sudoers только для `systemctl restart bambu-service`.
- [ ] Обновить slice-agent на ПК: `git pull`, `uv sync`, в `filaments` в `slice-agent.toml` есть PLA, PLA Silk и PETG (после изменения нужен `flatten`), перезапуск задачи. Инструкция для Claude на ПК: `~/workspaces/shiba/outbox/pc-slice-agent-update.md`.
- [ ] Тестовая нарезка лапки Чукі (план, задача 7): `create_job_from_3mf` на `~/workspaces/shiba/prints/paw-names/single/Чукі.3mf`, `propose_job(slots={"3": 4, "1": 3})`, `slice_job`. Граммы должны быть у филаментов 1 и 3, на картинке имя верхним цветом, есть башня очистки. Если граммы только у одного, CLI потерял покраску: остановиться. Записать результат в `docs/multicolor-golden-test.md`.
- [ ] Первая многоцветная печать под присмотром (задача 10): `prepare_print`, владелец жмёт «Стол чистый, печатать» и смотрит первые слои. Основа из слота 4, верх из слота 3, неиспользуемые филаменты не загружаются. Если всё хорошо, отдельный PR убирает `multi_filament` из `unverified` в `p2s.toml` и `a1.toml` (и тесты, которые это закрепляют).
- [ ] Учесть: в слоте 3 сейчас PLA «древесный», не белый. Верх лапки будет коричневым.

### Мелочи из ревью, отложены

- [ ] Ошибка при нажатии «Цвет N: сменить слот» (`fpick`/`fslot`) только пишется в лог, владелец ничего не видит. Одиночная кнопка слота отвечает сообщением.
- [ ] В многоцветном предложении не соблюдается лимит кнопок (`MAX_BUTTONS`): при ~8 цветах вместе с вариантами и сбросом можно его превысить.
- [ ] В подтверждении печати над строками «🎨 Цвет N» остаётся строка одного слота (первого цвета): читается так, будто печать из одного слота.
- [ ] Цвет катушки в старом формате (не `#RRGGBB`) уходит в slice-agent как есть и даёт общую ошибку нарезки. Проверять в `_multi_plan` и писать «исправь через update_spool».
- [ ] Защиту `readymade` от DOCTYPE/ENTITY можно обойти членом архива в UTF-16. `clean_3mf` делает `.decode("utf-8")` у `.model` без перехвата ошибки. Отказывать любому члену не в UTF-8.
- [ ] Нет лимита на число файлов в архиве 3MF и на общий распакованный размер (есть только 64 МБ на файл).
- [ ] Если у набора стол при старте неизвестен, многоцветный учёт берёт граммы стола 1 и потом стол не уточняет (одноцветный путь уточняет).
- [ ] Решение 12: из настроек проекта автора убраны только `flush_volumes_*`, остальные ключи остаются и перекрываются `--load-settings`. Подтвердить на тестовой нарезке.

### Решения исполнителя (проверить при случае)

Полный список с ценой ошибки в `.superpowers/sdd/2026-11-30-multicolor-prints/progress.md` (локально, не в git), коротко:

- Кириллица в имени задания из 3MF переводится в латиницу («Чукі» → «Chuki»), оригинал в `source.original_name`.
- Слоты подбираются на всё задание, а не по столам. Набор, которому нужно больше разных цветов, чем есть слотов, не нарежется.
- Многоцветная печать, оборванная без процента, возвращает пластик на все катушки и ничего не спрашивает. Граммы правятся через `update_print(filament_index=…)`.
- `bambu-mcp upload --3mf` собирает задание на клиенте и шлёт его в существующий `/jobs`, отдельного эндпоинта нет.
- `multi_filament` в `unverified` профиля: это «способность», а не поле профиля.
- Стоимость вариантов `evaluate_job` у многоцветного задания считается по цене первой катушки.
- Mini App показывает у цвета только слот, выбранный владельцем. Автоподбор там пустой.
- Пресеты на ПК: неиспользуемые объявленные филаменты получают пресет первого используемого.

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
