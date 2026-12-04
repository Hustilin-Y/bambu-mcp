### Added
- Empty-plate check before a print start: the service compares a fresh bed frame with a stored reference of the empty plate (one per plate type, in `data_dir/plate_refs/`, never in git) and says the result in the Telegram start question, the tab's confirm sheet and the `prepare_print` result (`plate`). Advisory only: it never starts or blocks anything, the owner's press still starts the print. Pillow only, about 30 ms a frame.
- MCP tools `remember_empty_plate` (a fresh frame of the empty bed as the plate type's reference, only while the printer is idle) and `check_plate` (the check now, with the frame marked up, for tuning).
- `/v1/plate-reference` (POST) and `/v1/plate-frame/{message_id}.jpg` (GET), the router's `plateref` action and the tab's «Стол пуст, запомнить».
- `[plate_check]` settings: thresholds, ROI, camera timeout. The printer state reads the chamber light from `lights_report`.

### Changed
- The start question ends with the check's verdict («Стол пуст ✓ (по снимку)», «⚠️ На столе что-то есть» or «Проверить стол не удалось: …») instead of «Проверь, что стол чистый и пустой». The bed frame goes with it to Telegram only when the plate is not judged empty.
- The tab's confirm sheet shows the verdict instead of «Стол пуст?», and the frame the verdict was made on (a fresh camera frame when the service has none). After an empty verdict the frame is one tap away.
