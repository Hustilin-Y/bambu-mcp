### Added
- A print started from Bambu Studio or the printer's screen gets the 3D stage too: the service builds the toolpaths of the `.gcode.3mf` it already reads from the USB stick for the grams (no second fetch), once per print, in a background thread, while the print runs. The file is kept under the print's journal id, and only the current one stays on disk.
- Snapshot: `status.toolpath_print`, `status.toolpath`, `status.toolpath_kb` and `status.toolpath_plate` for such a print, absent otherwise. Route `GET /v1/prints/{print_id}/toolpath.bin`. The router's `toolpath` action takes `print_id`.
- `slice_agent.toolpath.build_toolpaths` takes `max_segments` (default `MAX_SEGMENTS`).

### Changed
- Guards for the service's 200 MB memory limit: at most 1.5M segments read (about +13 MB peak measured on the PC), no file over 40 MB, 180 s at most. Over a cap the stage stays on the camera frame and the journal gets one line.

Deploy: `uv sync --frozen --no-dev`, restart `bambu-service` while the printer is idle, then `install.sh` and `assistant relay deploy` (router and `print.js`, 43.3 KB gzip).
