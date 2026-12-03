### Changed
- Print tab v2, step 5: «Модели» is the Preact shell's own, in the v3 look: a two-column grid of cards (the model's picture on the stage background, an empty plate with a cube without one, the name, the source with its icon), search by name or folder and the «Все / Сервер / ПК» chips kept for the page's life. A card opens the shell's detail as before.
- The catalog is read on request (`view models`) on every visit and no longer travels in the pushed state: about 24 KB less in every push after a visit to «Модели», and the snapshot's jobs and history are no longer cut to make room for it. The detail and the reread after a finished build use the same page-life catalog.
- `GET /v1/models` answers `{models, total}`: the newest 300 models, at most 192 KB of JSON. Over the cap the grid says «Показаны N самых новых из M.».
- A filtered grid with no match reads «Ничего не нашлось.» (an empty catalog still «Моделей нет.»). The outage banner shows once, the shell's.
- Model thumbnails load and are released through the shell's one picture store.

### Removed
- `relay-public/legacy-print.js` and its runtime load from `print.js`, with `tests/tab/print.test.mjs` (its cases live in `tests/tab/models.test.mjs`).
- The router's `models` action, its pushed catalog (`MODELS_KEPT`, `MODELS_MIN`) and the client's `models()` read.
