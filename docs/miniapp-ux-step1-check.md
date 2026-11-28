# Print tab UX, step 1 (quick wins): the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.3, acceptance AC5.1 to AC5.3.

## Deploy (each step with the owner's OK)

1. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`. Only the tab's files changed: no `bambu-service` restart.
2. `assistant relay deploy`, so the relay serves the new `print.js` and `viewer.js`. It restarts the router.

## Checks (dark Telegram theme first)

| # | Do | See |
| --- | --- | --- |
| 1 | Open the tab | Cards stand out from the page, buttons are larger, slots name their colour ("PETG синий") |
| 2 | A sliced job | "Готово к печати", time like "1 ч 25 мин", money like "30,99 грн", no "(j7)" in the title |
| 3 | **🖼 Превью слайсера** on a job | A small 72 px thumbnail captioned "Превью слайсера", not a full-width picture |
| 4 | A job without a 3D preview (created before them, or from a downloaded 3MF) | "3D-превью для этого задания нет" |
| 5 | **🧊 Модели**, open a model | The page scrolls to the viewer at once with "Загружаю модель…", then the model fits the frame and turns with a finger |
| 6 | Open a kit | It opens on "Стол 1", "Все столы" is still there |
| 7 | Anywhere | No word "null" on the page |

Anything that differs: a screenshot and the step number to Claude.
