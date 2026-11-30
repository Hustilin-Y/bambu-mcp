# Print tab, phase 5 part A (toolpaths in 3D): the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 18.4, acceptance AC8.1 to AC8.3. Plan: `docs/superpowers/plans/2026-11-29-toolpaths.md`.

## Deploy (each step with the owner's OK)

1. The PC: restart slice-agent from this branch's `main`, so it names and serves `<out>.toolpath.bin` for new slices (built when the server fetches it). Jobs sliced before the deploy have no toolpaths on the server.
2. The server: this branch merged, `main` into `/srv/bambu/app` (backup first), `uv sync --frozen --no-dev`, `/srv/bambu/app/multiclaude/install.sh`.
3. `sudo systemctl restart bambu-service`, only while the printer is not printing. The service then fetches the toolpaths with each new slice.
4. `assistant relay deploy` once, for the router and the tab (`toolpath.js` is new). It restarts the router, so the assistant should be asleep.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | Open a job sliced before the deploy | "Траектории появятся после новой нарезки" above the 3D |
| 2 | Slice a job again (Нарезать), open it | A switch "Модель · Траектории" above the 3D |
| 3 | Траектории | "Загружаю траектории…", then the top layer bright and the ones below dimmer, in feature colours: walls orange and yellow, infill dark red, supports green |
| 4 | Drag the slider | "слой N из M · Z мм" follows, the layers above N go, the camera stays |
| 5 | Все слои | The layers above N come back, dimmer, N stays bright |
| 6 | Поддержки, Заполнение | Each hides its lines, a second press brings them back |
| 7 | One finger, a pinch, a double tap | Turn, zoom, reset, as in the model view |
| 8 | A kit: Стол 2 in the model view, then Траектории | Plate 2's toolpaths, plate buttons switch plates (no "Все столы") |
| 9 | Модель | The model view again |
| 10 | Back | The list, nothing left on screen |
| 11 | A big plate (a dense infill, many layers) | Drawn, maybe with "упрощено" under the chips. Thinned, the slider skips layer numbers and ends on the top layer, "слой M из M" |

Anything that differs: a screenshot and the step number to Claude.

## Numbers from the builder check (2026-11-29)

The writer on the PC's real sliced files: a kit of 6 plates (11.5 MB of G-code) gave 492,308 segments in 3.8 MB, not thinned, in 7.5 s, peak memory 4 MB. Single parts gave 88 KB to 1 MB.
