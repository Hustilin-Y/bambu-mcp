### Added
- The status card's stage shows the running job in 3D: its toolpaths up to the current layer (walls, surfaces and supports, no infill), the layers above as a faint ghost, and a nozzle marker running along the layer's outer wall (illustrative: the printer reports no XY). The marker stops on pause, with reduced motion, when the stage is scrolled away, the page hidden or Telegram inactive.
- A job without toolpaths shows its model growing: cut at the print's height (layer / total layers of the model's height), the rest above as a faint ghost. The viewer gains `setClip(z | null, rgb)`.
- Toolpaths over 2 MB are not loaded by themselves: the growing model shows with a chip «Траектории N МБ» that loads them on tap.
- `viewer.js`: `setMarker`, `setClip`, `markerVertices`, the `maxDpr` and `pose` options. The detail is unchanged.
- One parsed toolpath file is shared by the stage and the job's detail (`src/detail/pathsFile.js`): opening the running job's detail neither fetches nor parses again.

### Changed
- The tab's bundle is minified (`vite.config.js`): `relay-public/print.js` 43.1 KB gzip, was 45.7 KB.
- The stage falls back to the camera frame or the empty plate when WebGL is refused, the context is lost or a file fails to load. One WebGL context at most: the stage unmounts on «Слоты», «История», another segment and the detail.

Deploy: `install.sh` and `assistant relay deploy` (tab files only: `print.js`, `viewer.js`). No service restart.
