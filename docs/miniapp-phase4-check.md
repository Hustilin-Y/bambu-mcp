# Print tab, phase 4: from a model to a print, the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 14, acceptance AC4.1 to AC4.8.

## Deploy (each step with the owner's OK)

1. The PC's slice-agent: the new bambu-mcp version, then restart it. If `uv` is not on the scheduled task's PATH, set `uv_path` in `%LOCALAPPDATA%\bambu-mcp\slice-agent.toml` to the full path of `uv.exe`.
2. Before the server deploy, on the PC: one build through slice-agent the way the tab asks for it (a model without `out/<name>.print.json`), to see that `uv run cad.py build` runs under the scheduled task. Smart App Control may block an unsigned venv `python.exe`: the build then fails with that in its output, and the known workaround applies.
3. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`, `sudo systemctl restart bambu-service`. No new setting on the server.
4. `assistant relay deploy`, so the relay serves the new `print.js`. It restarts the router.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | **🧊 Модели**, open a PC model without a print file | "Нет файла для печати" and **🛠 Собрать на ПК** |
| 2 | Press **🛠 Собрать на ПК** | "Сборка… m:ss" counting, then the button turns into **➕ Создать задание** (AC4.4) |
| 3 | Open a server model without a print file | "Собрать для печати можно через ассистента", no button |
| 4 | **➕ Создать задание** on a printable model | "Задание jN создано", the job shows in "Задания" |
| 5 | Press it again | The same job, the PC not woken again |
| 6 | In the job: pick a slot and a goal, **🔬 Подобрать варианты** | "Варианты k/N" counting, each finished one with time, grams and cost |
| 7 | **Выбрать** on another variant | It is sliced, the job ends "sliced" with "печать без ПК" |
| 8 | **🖨 Печать**, then "Стол чистый, печатать" in the tab | The print starts (AC4.7) |
| 9 | Slice a job, put the PC to sleep, **🖨 Печать** | The confirmation comes without waking the PC, the print starts (AC4.2) |
| 10 | A build of a model whose checks fail | The reason and **Подробнее** with the build's last lines |

Anything that differs: a screenshot and the step number to Claude.
