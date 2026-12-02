### Changed
- The tab takes the v3 look: colours from Telegram's theme with tints mixed in JS (tiles, tracks, the stage, chips, warn orange), big radii, raised cards, 48 px buttons, bottom sheets with a handle, a centred title and a close button (Telegram's back button closes them too).
- Header: the private logo (`state.logo`) left of the segments, the chosen segment a raised card on a track. Without a logo the segments take the row.
- The outage line is one banner under the header on every segment and over the detail.
- «Принтер» → «Задания»: the status card with a stage (the last camera frame, an empty plate when idle and the frame is older than 10 minutes, the camera button turns between them, «Снимок» asks a new frame and shows it), nozzle and bed chips, the running job's thumbnail, percent, time left, «Слой a/b · до ЧЧ:ММ», the buttons in one row with Стоп as an icon. Six read-only telemetry tiles under it («нет данных» without a value). The first ready job is a large card with its plate picture, the rest are rows.
- «Слоты» and «История» show a compact status strip instead of the card (no buttons there).
- «Слоты»: a card per AMS unit with spool circles (fill from remaining and net grams, «!», «ПЕЧАТЬ», «❓»), the external holder as a row. A tap opens the slot's sheet: the spool, grams, badges, a remaining bar, nozzle temperature and last drying from the spool's card, then step 4's question, actions and picker.
- The start confirmation: a sheet with the plate thumbnail, the bed frame with «Стол пуст? Снимок N с назад» over it, the slot and plate rows, the service's buttons two per row (its first on the right), and «Кнопки те же, что в Telegram. Старт только по нажатию.».

### Removed
- The «Принтер: <state>» line in the header (`status.js`).

Deploy: `install.sh` and `assistant relay deploy` (tab files only, `relay-public/print.js` 45.7 KB gzip). No service restart.
