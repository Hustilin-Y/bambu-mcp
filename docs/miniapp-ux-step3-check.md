# Print tab UX, step 3 (detail view with 3D on top): the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.5, acceptance AC5.6 and AC5.7.

## Deploy (each step with the owner's OK)

1. multiclaude (the owner's fork): `own/chat-back` merged into `own/chat-addin`, `own/chat-addin` merged into `live`, then on the server `cd ~/assistant && git fetch fork && git reset --keep fork/live`.
2. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`. No `bambu-service` restart.
3. `assistant relay deploy` once, for the shell and the tab. It restarts the router.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | The tab's top | "Принтер | Модели" |
| 2 | Модели, open a model | Its view: the model on top turning slowly into place, a grid under it, the hint "Крути пальцем…", ⟲ and ⤢ |
| 3 | Swipe up or down on the model | The page scrolls. A sideways swipe turns the model, a pinch zooms |
| 4 | Telegram's Back button | Back to the list |
| 5 | ⤢ | The model full screen, every gesture turns it, «Свернуть» returns |
| 6 | A kit | "Стол 1" first, the size line ("120 × 80 × 15 мм") follows the plate |
| 7 | A job row's name or «Открыть» | The job's view: its 3D on top (or "3D-превью для этого задания нет"), then print, slot, goal, slice, variants |
| 8 | A detail view, then the Chat tab and back | The Back button works again on the Print tab, and is gone on Chat |

Anything that differs: a screenshot and the step number to Claude.
