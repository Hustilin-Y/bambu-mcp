# Print tab, phase 3: 3D models, the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 8, acceptance AC3.1 to AC3.3.

## Deploy (each step with the owner's OK)

1. cad-workshop: branch `feat/web-preview` merged, then `git pull --ff-only` in `~/workspaces/shiba/cad-workshop` on the server and in `E:\Projects\cad-workshop` on the PC. Your own parts there stay as they are.
2. Previews for models already built: `multiclaude/cad mesh-preview --all` on the server (under the memory cap), `uv run cad.py mesh-preview --all` on the PC.
3. The PC's slice-agent: the new bambu-mcp version, and `models_dir = "E:\\Projects\\cad-workshop"` in `%LOCALAPPDATA%\bambu-mcp\slice-agent.toml`, then restart it.
4. bambu-mcp: this branch merged, `main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh`, `sudo systemctl restart bambu-service`. No new setting needed on the server: the catalog reads `jobs_root_allowed`.
5. `assistant relay deploy`, so the relay serves the new `print.js` and `viewer.js`. It restarts the router.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | **🧊 Модели** in the tab | The list of models, newest first, each with "сервер", "с ПК, синхронизировано HH:MM" or "задание" |
| 2 | Open a server model | It turns with one finger, a pinch zooms, two fingers pan, a double tap resets |
| 3 | Open caulk-gun (the 12.6 MB 3MF) | It opens and turns smoothly (AC3.2) |
| 4 | Build a model on the PC, wait up to 10 minutes with the PC on | It appears in the list (AC3.3) |
| 5 | Put the PC to sleep, open a PC model | It still opens, from the server's cache |
| 6 | Open a kit | "Все столы", "Стол 1", "Стол 2" switch what is shown |
| 7 | **🧊 3D** on a job created after this deploy | The job's model |

Anything that differs: a screenshot and the step number to Claude.
