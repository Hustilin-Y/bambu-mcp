# Print tab UX, step 4 (start confirmation and feedback): the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.6, acceptance AC5.8 and AC5.9.

## Deploy (each step with the owner's OK)

1. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `uv sync --frozen --no-dev`, `/srv/bambu/app/multiclaude/install.sh`.
2. `sudo systemctl restart bambu-service`, only while the printer does not print. The checklist's facts come from the service.
3. `assistant relay deploy` once, for the tab. It restarts the router, so the assistant should be asleep.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | A ready job's «Печать» | The button says "⏳ Готовлю…", the row "Готовлю печать…" (or "(будит ПК)"), other buttons stay usable |
| 2 | The confirmation comes | A sheet: "Печать <name>, стол N", a fresh frame of the bed with "снимок N с назад", "Слот N · PETG синий · нужно 28 г из 994 г", time, cost, "без ПК", "Стол чистый, печатать" as the main button, the service's text small below |
| 3 | «Печать» from Telegram or the assistant, then open the tab | The same checklist, its frame taken when the tab opened |
| 4 | A spool shorter than the plate needs | The slot line in the warning colour |
| 5 | Printing with the tab open | The frame on top renews itself about once a minute |
| 6 | A tap on that frame | A new frame |
| 7 | Close the tab while printing | No new frames until it opens again |
| 8 | Telegram's own confirmation message | Unchanged text, no frame |

Anything that differs: a screenshot and the step number to Claude.
