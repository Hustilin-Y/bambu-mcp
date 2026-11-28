# Print tab, phase 2: pictures in the tab, the owner's check

Design: `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 7, acceptance AC2.1 and AC2.2.

## Deploy (each step with the owner's OK)

1. multiclaude: topic `own/chat-files` (off `own/chat-addin`: R2 file routes, `relay-predeploy`, `chat.put_file`, `api.file`) merged into `live`, pushed, and the server moved to the new `fork/live` (`git fetch fork && git reset --keep fork/live`). The assistants asleep first.
2. R2 is already on in the Cloudflare account. `assistant relay deploy` now runs the chat add-in's `relay-predeploy` first: it makes the bucket `addon-files` and its one-day rule, then uploads the Worker with the `ADDON_FILES` binding and the new `print.js`. It restarts the router.
3. bambu-mcp: this branch merged into `main`, `git archive main` into `/srv/bambu/app` (backup first), `/srv/bambu/app/multiclaude/install.sh` again (router module and `print.js`), then `sudo systemctl restart bambu-service`. No schema change.
4. `assistant relay deploy` once more if step 3 came after step 2, so the relay serves the new `print.js`.

## Checks

| # | Do | See |
| --- | --- | --- |
| 1 | **📷 Снимок** in the tab | "Снимок готов." and, within about 15 s, the picture under the status card with its time (AC2.1) |
| 2 | **🖼 Стол** on a plate of a job sliced after this deploy | The plate's picture under that plate |
| 3 | **🖼 Стол** on a job sliced before it | "нет картинки стола, нарежь заново" |
| 4 | Open the tab the next day | "Картинка устарела, обнови." where a picture was, a new **📷 Снимок** works |
| 5 | Copy a picture's address from the browser's tools and open it in another person's Mini App (if there is one) | 403, nothing shown (AC2.2) |

Anything that differs: a screenshot and the step number to Claude.
