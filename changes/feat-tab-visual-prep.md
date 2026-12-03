### Added
- The printer's current step (`stg_cur` from push_status) is kept in `PrinterState.stage` across deltas and sent in the snapshot as `status.stage = {code, text}` with a short Russian name (unknown codes: «Подготовка», idle -1 and 255: absent). Codes from the community list in ha-bambulab `pybambu/const.py`.
- The stage shows a chip with the step while the printer prepares or stops mid-print (filament change, pause), and the task row reads «Подготовка: <шаг>» during preparation.

### Changed
- The stage waits for the printer: while it prepares (PREPARE, or RUNNING with a step other than 0 before layer 1) the whole model is a ghost and nothing grows, the head is parked over the first point of the first layer. Growth and motion start at step 0 and layer 1. Mid-print stops keep the head still. Without `stg_cur` (an older service) the stage behaves as before.
- `viewer.js`: a simple print head (a box over a cone nozzle, accent colour with a darker outline, always on top) replaces the thin nozzle marker. `setHead(point | null, rgb, scale)` replaces `setMarker`, the mesh is uploaded once and only moved by a `place` uniform. Its size follows the part's footprint (0.5 to 1.5 times 20 mm).

Deploy: `uv sync --frozen --no-dev`, restart `bambu-service` while the printer is idle, then `install.sh` and `assistant relay deploy` (`print.js` 43.7 KB gzip, `viewer.js`).
