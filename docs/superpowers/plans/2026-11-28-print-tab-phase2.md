# Print tab, phase 2 (files to the phone) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Print tab shows a camera snapshot and a job's plate picture, delivered as files through an R2 bucket on the relay that only the owner can read.

**Architecture:** The router PUTs a file to the relay with the relay token (`PUT /chat/files/<addon>/<key>?reader=<telegram id>`), the relay keeps it in R2 (`addon-files`, objects gone after a day) with the one reader in its metadata, and the page GETs it with its signed init data (`GET /app/chat/files/<addon>/<key>`) and shows it through a blob URL. bambu-service serves the bytes on `/v1/`, the router module streams them on, and the tab draws them.

**Tech Stack:** Cloudflare Worker + R2 (relay, `node --test`), stdlib Python (router, chat add-in), Starlette (bambu-service), plain ES module (tab).

**Spec:** `docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md`, section 7 and section 11 phase 2.

## Global Constraints

- Two repositories. multiclaude: worktree `E:\Projects\wt-mc-chat-files`, branch `own/chat-files` off `own/chat-addin` (structure A: a topic that later merges into `live`). bambu-mcp: worktree `E:\Projects\wt-bambu-phase2`, branch `feat/print-tab-phase2` off `origin/main` 564ec6b.
- No commit, push, merge, deploy, bucket creation or `relay deploy` without the owner's explicit OK in this session. Work stays uncommitted until then.
- PUT at most 8 MB (`PUT_MAX`, existing). Keys: 32 random URL-safe characters. Add-in names `^[a-z0-9][a-z0-9-]{0,39}$`. Reader: digits only.
- GET needs init data Telegram signed at most 24 h ago and the reader in the object's metadata equal to the signed user, else 403. Missing or older than a day: 404. `Cache-Control: private, max-age=300`. Content type as put, only `image/jpeg`, `image/png`, `application/octet-stream`.
- Nothing about the printer in multiclaude: the chat add-in's file channel is generic.
- The router never holds a whole file: files go from bambu-service to the relay through a temp file under `state/`, deleted right after.
- No secrets in the page, the state or logs: keys are not secrets (the GET still needs the reader's signature), tokens never leave the router.
- Prose: English, no em dash, no semicolon. UI strings Russian.

## Review Focus

1. The owner opens a picture after a day or after the bucket's lifecycle took it: the tab shows "картинка устарела, обнови", not a broken image.
2. A non-owner member who learns a key (it is in the owner's feed only, but say it leaks) gets 403.
3. The camera is busy or the printer is off: the tab says why within the action's time, nothing is put.
4. A job sliced before this change has no stored plate PNG: the tab says "нарежь заново, чтобы увидеть стол".
5. The bucket is missing at deploy: `relay deploy` creates it before uploading, a second deploy does nothing new.

---

### Task 1 (multiclaude): file routes on the relay

**Files:** Modify `relay/src/chat.js`, `relay/wrangler.toml`. Test: `relay/test/chat.test.js` (a fake R2 bucket in `relay/test/fakes.js`).

**Interfaces:**
- `PUT /chat/files/<addon>/<key>?reader=<id>`: relay token (`fromTheVm`), body ≤ `PUT_MAX`, `content-type` from the allowed list, else 400/401/413. Stores `ADDON_FILES.put("<addon>/<key>", body, {httpMetadata: {contentType}, customMetadata: {reader, at}})`. 201.
- `GET /app/chat/files/<addon>/<key>`: `signedPerson` (24 h), object found and `at` newer than a day, `reader === user`: 200 with the bytes, else 404 or 403. No R2 binding: 503 `{"error": "no file store"}`.
- `wrangler.toml`: `[[r2_buckets]] binding = "ADDON_FILES"`, `bucket_name = "addon-files"`.

- [ ] Tests: put then get by the reader (bytes and type equal), get by another member 403, unsigned 401, put without the relay token 401, oversized 413, bad add-in name or key 400, unknown key 404, an object a day old 404, no binding 503.
- [ ] Watch them fail, implement, run `node --test relay/test/` (all pass).

### Task 2 (multiclaude): the bucket exists before a deploy

**Files:** Modify `bin/assistant` (`relay_deploy` runs `run_addon_hooks relay-predeploy` before `wrangler deploy`, in the subshell that has the Cloudflare token and account). Create `addons/chat/relay-predeploy` (executable): `npx --yes "$WRANGLER" r2 bucket create addon-files` unless `r2 bucket list` shows it, then `r2 bucket lifecycle add addon-files expire-1d --expire-days 1 --force` (idempotent). Modify `addons/chat/README.md` (R2 needed, what the hook does).

- [ ] Test (`tests/test_assistant_cli.py` style, stubbed `npx` logging argv): a deploy with the chat add-in on runs `relay-predeploy` before `deploy`, creates the bucket once, adds the rule, a second deploy creates nothing.
- [ ] Watch it fail, implement, run the test file and `shellcheck`.

### Task 3 (multiclaude): the chat add-in's file helper

**Files:** Modify `lib/multiclaude/addons/chat/__init__.py` (exported for other add-ins), `lib/multiclaude/router/relay_entrance.py` (`put_file(url, token, path, content_type)` streaming a file body with its length). Test: `tests/addons/test_chat.py`.

**Interfaces:** `chat.put_file(user, addon, path, content_type) -> str | None`: the key when the relay took it, None when there is no relay, the file is over 8 MB, the type isn't allowed or the PUT failed (logged without the token). Streams the file (urllib with a file object and `Content-Length`), never reads it whole.

- [ ] Tests (stub relay HTTP server): the PUT carries the bearer, the reader, the type and the exact bytes, the key is 32 URL-safe characters, oversized and bad types are refused without a request, a 5xx gives None.
- [ ] Watch them fail, implement, run `tests/addons/test_chat.py`.

### Task 4 (multiclaude): the tab API gets files

**Files:** Modify `relay/public/app/chat.js` (`api.file(key) -> Promise<string>`: GET `/app/chat/files/<the tab's add-in>/<key>` with `authorization: tma …`, a blob URL, kept per key, revoked when the tab asks for 20 more; rejects with `"expired"` on 404 and `"forbidden"` on 403). Test: the page's logic test if it reaches `mountTab`, else a unit test of a pure `fileRequest(addon, key, initData)` helper.

- [ ] Test, fail, implement, `node --test relay/test/`.

### Task 5 (bambu-mcp): bytes on /v1/

**Files:** Modify `src/bambu_mcp/service.py` (keep the plate PNG the slice already fetches as `data_dir/jobs/<id>/plate-<n>.png`), `src/bambu_mcp/app_api.py` (routes). Test: `tests/test_app_api.py`, `tests/test_service.py`.

**Interfaces:** `GET /v1/camera.jpg`: one frame (`camera()`), `image/jpeg`, 409 `{"error": "камера занята"}` when busy, 503 when it fails. `GET /v1/jobs/<id>/plates/<n>.png`: the kept PNG, 404 `{"error": "нет картинки стола, нарежь заново"}`. Both app-token only (the existing middleware). No path in any answer.

- [ ] Tests: camera ok, busy, failed. Plate kept at slice time and served, missing 404, a bad id or plate 404 without touching the disk outside `jobs/`.
- [ ] Fail, implement, `uv run pytest -q`.

### Task 6 (bambu-mcp): the router module sends files

**Files:** Modify `multiclaude/router/bambu/client.py` (`get_file(path, dest) -> str`: streams to dest, returns the content type, `ServiceDown` on errors, at most 8 MB), `multiclaude/router/bambu/__init__.py` (actions `camera` and `plate {job_id, plate}`, a temp file under the module's state dir, `chat.put_file`, then the state's `files`: `{"camera": {"key", "at"}, "plate:<job>:<n>": {"key", "at"}}`, kept 10 entries, newest first). Test: `tests/router/`.

- [ ] Tests: camera puts the file and the state gets its key, the temp file is gone after, service busy maps to its error, no relay maps to "Файлы недоступны", plate bad values refused.
- [ ] Fail, implement, `uv run pytest -q tests/router`.

### Task 7 (bambu-mcp): the tab shows them

**Files:** Modify `multiclaude/addon/relay-public/print.js`. Test: `tests/tab/print.test.mjs`.

- **📷 Снимок** now asks `camera` and shows the newest `files.camera` picture under the status card with its time. A plate row gets **🖼 Стол**, which asks `plate` and shows `files["plate:<job>:<n>"]`. `api.file` rejecting with `expired` shows "Картинка устарела, обнови".
- [ ] Tests: `view` lists the pictures from `files`, the mount smoke test draws an `img` with the blob URL from a fake `api.file`, expired shows the text.
- [ ] Fail, implement, `node --test tests/tab/`.

### Task 8: docs and the owner's checks

**Files:** spec section 7 notes, `docs/miniapp-phase2-check.md` (deploy order: the multiclaude topic into `live` and the server, bucket and `relay deploy` with the owner's OK, bambu-mcp to `/srv/bambu/app` and restart, router restart; checks AC2.1 and AC2.2 on the phone), `README.md` line.

- [ ] Write, check prose for `—` and `;`, run all suites.
