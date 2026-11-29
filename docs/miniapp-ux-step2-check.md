# Print tab UX, step 2 (the printer screen): the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 15.4, acceptance AC5.4 and AC5.5.

## Deploy (each step with the owner's OK)

1. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`, then `sudo systemctl restart bambu-service` (the snapshot gains the slot in use, the plate and HMS texts). Restart only while nothing prints.
2. `assistant relay deploy`, so the relay serves the new `print.js`. It restarts the router (the `thumbs` action).

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | The tab while printing | "Печатает" with a progress bar and "ещё … , до HH:MM", Pause as the main button, "Стоп…" in red apart, the slot in use ringed with ▶ in the strip |
| 2 | After a print | "Готово, сними деталь со стола", no "100% · слой 31/31" |
| 3 | Idle with a sliced part | "Свободен" and «🖨 Печатать <name>» |
| 4 | A ready job while printing | Its «Печать» greyed with "Принтер занят до HH:MM" |
| 5 | Job rows | "Готово к печати" and "В работе" groups, a small plate picture on ready rows, one main button each |
| 6 | «Открыть» or a job's name | The slot, goal, slice, variants and plate controls open under it, «Свернуть» closes them |
| 7 | A slot chip | Its full line ("Слот 2: PETG синий · 974 г") under the strip |
| 8 | History | The last 3, «Вся история ▸» shows the rest |

Anything that differs: a screenshot and the step number to Claude.
