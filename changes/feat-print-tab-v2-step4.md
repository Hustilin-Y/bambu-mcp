### Changed
- Print tab v2, step 4: «Принтер» is the Preact shell's own. A status card stays on top (camera frame, state, progress, Пауза / Продолжить / Печатать / Снимок / Стоп), then quiet sub-tabs «Задания · Слоты · История» (the choice kept in localStorage `bambu-tab.printer-tab`, «!» on «Слоты» for a low or dry-due spool or a slot that asks). The AMS drying cards sit under the slots, «Что умеет система» at the end of «История».
- The job and model detail (3D viewer, toolpaths, plates, slice / evaluate flow, print bar, build and job actions) is the shell's, opened from «Принтер» and from a «Модели» cell. `viewer.js` and `toolpath.js` load beside `print.js` at runtime, only when a detail opens.
- The start or stop confirmation floats at the bottom on every segment, with room under the content that follows its height and the viewport.
- The capabilities list opens in the shell's modal sheet.
- Send errors read «Не отправилось: …» in Russian everywhere: the shell's request wrapper never rejects.
- Inputs and selects sit on Telegram's `bg_color` (`--bt-field`), white inside white cards in the light theme.
- Start, resume and stop are still presses on the service's own Telegram buttons (`confirm`), unchanged.

### Removed
- `legacy-print.js` keeps only the «Модели» grid (search, source filter, thumbnails). `relay-public/spools.js` is gone, its slot, picker and drying parts live in the shell (`tab/src/printer/`).

Deploy: `install.sh`, then `assistant relay deploy` for the tab (`print.js`, `legacy-print.js`). No service or router restart for code.
