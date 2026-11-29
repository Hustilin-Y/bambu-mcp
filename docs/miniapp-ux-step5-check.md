# Print tab UX, step 5 (models grid, states, icons): the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.7, acceptance AC5.10 and AC5.11.

## Deploy (each step with the owner's OK)

1. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`. No `bambu-service` restart.
2. `assistant relay deploy` once, for the router and the tab. It restarts the router, so the assistant should be asleep.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | Open the tab | Grey shimmering cards for a moment, then the printer screen |
| 2 | Модели | Six grey cells, then a two-column grid: a picture, the name, a small source icon and "сервер" or "с ПК" |
| 3 | Scroll the grid down | Pictures appear for cells as they come on screen |
| 4 | "ПК", then "Сервер", then "Все" | Only that source's models, then all |
| 5 | Search while the grid is shown | The field keeps its text, the grid narrows |
| 6 | A PC model | Its view says "с ПК, синхронизировано HH:MM" |
| 7 | The printer screen | Снимок and Печать carry small line icons instead of 📷 and 🖨 |
| 8 | No jobs | "Нет заданий. Открой модель и нажми «Создать задание»" and «К моделям» |

Anything that differs: a screenshot and the step number to Claude.
