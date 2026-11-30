# Print tab in the multiclaude Mini App: design

Status: approved by the owner, 2026-11-28 (draft 2, after a builder check). Section 14 (phase 4) approved 2026-11-28 after its own builder check. Section 15 (UX rework) approved 2026-11-29 after its own builder check. Section 18 (phase 5) approved 2026-11-29. Builds on the bambu-mcp design (`2026-11-22-bambu-mcp-design.md`), the portable add-in design (`2026-11-27-portable-addon-design.md`), the chat Mini App (`multiclaude/docs/chat-miniapp/SPEC.md`) and its add-in extension points (`multiclaude-local-gpu/docs/ORCHESTRA-MINIAPP.md` sections 3, 12, 13.7). Input: the PM review `.superpowers/miniapp/pm-review-2026-11-28.md` and the owner's answers there.

## 1. Intent

The owner wants everything about the printer in one place on the phone: see the printer, its slots and jobs, pause, resume, stop and start a print, see what the system can do, and later look at any cad-workshop model in 3D and turn it with a finger. Today this is spread over Telegram messages and the assistant, and some of it (resume, stopping a print started elsewhere, a picture now) has no button at all.

## 2. Goals, non-goals, anti-goals

Goals:
- A "Print" tab in the chat Mini App, owner only, delivered in steps: printer first (phase 1), then a file channel (phase 2), then 3D (phase 3).
- Start and stop confirmed inside the tab with the same strength as the Telegram button.
- Pause and Resume buttons in the tab and in Telegram.
- A Capabilities screen built from the code, so it can't drift from what the system really does.
- 3D view of every cad-workshop model, built on the server or on the PC, and of every job's model.

Non-goals (now):
- ~~Slicing, variant choice or job creation from the tab~~: phase 4 brings them (section 14).
- Toolpaths from the sliced file, timelapse, live camera.
- Other people than the owner, and the friend's A1 setup. The tab works for the friend only once the `chat` add-in and add-in module loading are upstream.

Anti-goals (failure even if it works):
- Any path where a client token, a model or a script can start a print without the owner's press on a button the service sent.
- A secret (access code, serial, printer IP, tokens, camera URL) on the phone, in the public relay files or in a feed event.
- Anything that assumes a P2S or an AMS.
- The router or bambu-service holding a whole file in memory.

## 3. Constraints

- workshop: about 3 GB RAM, cad builds already take up to 1.2 GB. No decimation or mesh work on the server outside `cad.py build`.
- Cloudflare free plan. R2 is already enabled on the account (done for the chat relay on 2026-11-14).
- Relay limits (`relay/src/chat.js`): `addon_state` at most 64 KB and kept one per add-in, an event at most 16 KB, 20 sends a minute per person, a PUT from the VM at most 8 MB. Tab modules at most 100 KB each, page and modules under 300 KB gzip (ON4).
- `chat_tab_action` and `chat_assist` share one queue per person, one request at a time (`chat/__init__.py`, `_assisting`): a tab action must answer fast, and progress goes through `addon_state`.
- Owner only, the local-gpu way (router module installed beside multiclaude, `bambu` added to `ALL` in `lib/multiclaude/addons/__init__.py`, see 12). Upstream add-in loading comes later.
- bambu-service today exposes only `/mcp` and `POST /jobs`, and all client tokens are equal (`BearerTokenMiddleware`).

## 4. Approaches considered

How a start pressed in the tab reaches the printer:

| | Approach | Trade-off |
| --- | --- | --- |
| **A (chosen)** | The tab presses the same service-notify button the service sent to Telegram. The press enters the same queue with `via: "miniapp"`. | bambu-service gets no new start path, design section 16's "no client token can start a print" holds. Needs a generic change in service-notify (list and press waiting buttons from the Mini App). |
| B | A "confirm" endpoint in bambu-service for the tab. | Less code, but a client token could start a print, and Telegram and the tab would have two confirmation logics. |
| C | The router module calls the MCP tools. | Start is deliberately not a tool, and an MCP client in the router adds weight. |

How the phone shows 3D:

| | Approach | Trade-off |
| --- | --- | --- |
| **Own viewer (chosen)** | `cad.py build` writes a light preview in our own simple binary mesh format. The tab draws it with a small WebGL viewer (about 15 KB). | No 3MF parsing on the phone, fits the 100 KB module limit, more code to own. |
| three.js + 3MFLoader | Lazy-loaded, about 200 KB gzip. | Breaks ON4 and the module limit, needs an exception, parses zip and XML on the phone. |

How PC models reach the server: the server pulls from slice-agent on the PC while the PC is awake and caches them (chosen), versus the PC pushing after each build (needs a new server token on the PC and ties cad-workshop to the printer side, which its rules forbid).

## 5. Architecture

```
phone (tab module print.js) ──feed/tab_action──> relay (Worker + DO) ──> router (multiclaude)
                                                                         ├─ add-in module `bambu` (core.patch)
                                                                         │    └─ HTTP, scoped token ──> bambu-service /v1/*
                                                                         └─ service-notify (press from the app)
phone <── GET blob (tma auth) ── relay R2 bucket <── PUT (relay token) ── router `bambu` (phase 2+)
bambu-service ──> slice-agent on the PC (models, phase 3)
```

- **bambu-service** owns all printer data and all actions, as today. New: a small REST API under `/v1/` for the router module, behind a separate token with scopes (section 6.1).
- **Router module `bambu`** (in this repo, `multiclaude/addon/lib/bambu/`, installed like local-gpu's): the chat hooks, polling bambu-service while the page is open, streaming files to the relay. It holds no printer secret, only its scoped token.
- **service-notify** (multiclaude, generic, upstreamable): lists a service's waiting buttons for the Mini App and accepts a press from it.
- **Relay** (multiclaude, generic): an R2 bucket for add-in files and two generic routes (phase 2).
- **cad-workshop**: writes the preview at build. **slice-agent**: lists PC models and serves their previews.

## 6. Phase 1: the printer tab

### 6.1 bambu-service: `/v1/` API and scoped tokens

Token config gains scopes. Existing MCP client tokens keep full MCP access and get no `/v1/` scope. A new token `miniapp` (in `.env`, never in `config.toml`) has only the `/v1/` scopes:

| Endpoint | Scope | What |
| --- | --- | --- |
| `GET /v1/snapshot` | read | One JSON: status (as `_status`), link state, printer profile (model name, bed, slot layout, camera kind, storage kind, unverified list), slots with mapped spools, spools summary, the 20 newest jobs (id, name, state, plates, best variant's grams, time and cost), the 12 newest journal rows, pending confirmations (6.3), currency code and symbol. No serial, IP, access code or file paths. At most 48 KB (lists cut, `truncated: true`). |
| `GET /v1/capabilities` | read | Built from code (6.5). |
| `POST /v1/pause` | control | `service.pause_print()`. |
| `POST /v1/snapshot-to-telegram` | control | One camera frame sent to the owner through service-notify. Refused while another snapshot runs. |
| `POST /v1/prepare` `{job_id, plate}` | control | Same as the `prepare_print` tool: sends the Telegram confirmation. Answers `{pending: true}` at once and runs in the background (the PC may need up to 120 s to wake, and the message goes through the outbox). The confirmation shows in the snapshot's `pending` once service-notify has given its `message_id`, which the outbox keeps from now on (today it drops it, `service.py` near line 665). An error shows in the snapshot too. |
| `POST /v1/request-stop` | control | Same as `request_stop`: sends the Telegram stop confirmation. Works for prints started anywhere. |

None of these can start, resume or stop a print. The `/mcp` app and `POST /jobs` stay as they are.

### 6.2 Pause and Resume in Telegram

- service-notify's `once` is per message, not per button (`service_notify/taps.py`). So the buttons are kept as a whole: the STARTED message (own prints) and the first status message of an external print carry **Pause** and **Stop** (`once: true`). After a Pause press the service edits that message back to **Resume** and **Stop** (`PATCH /v1/messages/<id>` puts buttons back and makes them pressable again), and after Resume back to Pause and Stop. No service-notify change for this. [call]
- **Resume is a press, never a token.** It works only as a press on the Resume button the service sent, in Telegram or in the tab through `press_from_app` (6.3). There is no `/v1/resume` and no MCP tool for it. `printer/link.py` gains `resume` in its allowed commands, called only from the press handler, as stop is. Reason: resuming moves the head and heats again, the same class as a start, and the `miniapp` token sits on a machine every assistant can read. [call]
- Design section 9 changes: resume is exposed through the owner's press only. A model can pause, only the owner resumes.

### 6.3 Start and stop confirmed in the tab (approach A)

- bambu-service records each confirmation it sends (start or stop) with its service-notify `message_id`, kind, summary text, warnings and expiry, and lists the unexpired, unanswered ones in the snapshot's `pending`.
- service-notify, generic: a Python function for other router add-ins, `press_from_app(user, service, message_id, button_index)`. It runs the same checks a Telegram tap runs (the message is that service's, in that person's chat, not answered when `once`, not expired), queues the press with `via: "miniapp"`, and edits the Telegram message to "⏳ <label>… (Mini App)" as for a tap. Button ids never leave the router: the phone sees labels and indexes only. A press in Telegram after one in the app (or the reverse) gets the existing "already answered" outcome.
- The tab shows a pending confirmation as a sheet: the summary, warnings, and the same buttons with the same labels ("Стол чистый, печатать", "Отмена", stop's own). Pressing one sends `tab_action` `confirm {message_id, index}`. Pause, Resume and Stop messages appear in `pending` the same way, so the tab's **Продолжить** and **Стоп** are presses on the service's own buttons. The router module checks the person is the owner and calls `press_from_app`.
- Freshness: the relay already refuses a tab action whose init data is older than 1 h. The confirmation's own 10-minute expiry and the service's re-check of printer and AMS state on the press stay as they are (section 9).
- Design section 16 changes to: "Every print start is confirmed by the owner's press on a button the service sent, in Telegram or the same button shown in the Mini App to the owner only. No client token can start a print." The threat model paragraph is unchanged.

### 6.4 Router module `bambu`

- `chat_tabs(user)`: `[{"id": "print", "title": "Печать", "module": "print.js"}]` for the owner only, nothing for anyone else.
- `on_tick`: while the owner's page is open (the chat add-in's page-open signal, as local-gpu's `_look`), read `GET /v1/snapshot` every 5 s while the printer is printing, preparing or paused, every 30 s otherwise, and `feed_add` an `addon_state` only when it changed. Reads run in a background thread, the tick never waits. bambu-service down: the state says so with the time of the last good snapshot.
- `chat_tab_action(user, action, values)`: `pause`, `snapshot`, `prepare {job_id, plate}`, `stop`, `confirm {message_id, index}`, `capabilities`. Each answers within 5 s (`/v1/prepare` returns `pending` at once). Owner only. Unknown actions: an error.
- `chat_backfill(user)`: the last state, so the tab draws at once.
- Memory: the state is at most 60 KB, nothing else kept.

### 6.5 Capabilities screen

`GET /v1/capabilities` returns:
- MCP tools from the server's own registry (`mcp.list_tools()`): name, first line of the docstring, class from the annotations (read, change, destructive). Grouped in the tab as "смотреть", "менять", "опасное (нужно подтверждение)".
- Buttons: the Telegram buttons and tab actions the service offers, from one table in code that the senders also use.
- Printer: model name, AMS (units and slots, or "no AMS, external spool"), camera kind, storage kind, bed size, and the profile's unverified items marked "not checked on a real printer".

Text in English from the code. The tab's own chrome is Russian. [call]

### 6.6 The tab (phase 1)

```
[ Чат | Панель | Печать ]
┌ P2S · Печатает 42% · слой 118/280 · ещё 1 ч 12 мин
│ bracket-v3 (j17) · сопло 220° · стол 65°
│ ⚠ HMS: …
│ [Снимок] [Пауза] [Стоп]        (Продолжить instead of Пауза while paused)
├ Слоты: ■ PLA белый 640 г  ■ PETG чёрный 210 г  ▢ пусто
├ Задания: j17 печатается · j16 готово к печати ▸ · …
├ История: 12 последних, граммы и стоимость
└ Что умеет система ▸
```

- A job opens with its plates and best variant. **Печать** on a plate calls `prepare` and then shows the confirmation sheet (6.3) once it appears in the state.
- **Снимок** sends a frame to Telegram in phase 1 and shows it in the tab from phase 2.
- Buttons show only when allowed by the state and the profile (Pause only while running, Stop only in the profile's `stoppable_states`).
- Slots come from the profile: an A1 without AMS shows one external spool.

## 7. Phase 2: files to the phone

- Relay (generic, chat add-in): an R2 bucket `addon-files` bound as `ADDON_FILES` (owner confirmed on 2026-11-28), a lifecycle rule deleting objects after 1 day (created by `relay-deploy` with `wrangler r2 bucket create` and `lifecycle add`, as SPEC 9 planned for uploads). Routes: `PUT /app/chat/files/<addon>/<key>` from the VM with the relay token (at most 8 MB, the existing `PUT_MAX`), `GET /app/chat/files/<addon>/<key>` from the page with `Authorization: tma <init data>`, signature at most 24 h old. The relay knows members, not roles, so the PUT names the one Telegram id allowed to read the object (stored as R2 custom metadata) and a GET from anyone else gets 403. Keys are random, never a path. [call]
- Router `bambu` streams files to the relay in 1 MB chunks, never holding a whole file. An `addon_state` carries only the key and the size.
- The tab gains: the snapshot picture (the router fetches it from a new `GET /v1/snapshot.jpg`, control scope), and plate PNGs of jobs (`GET /v1/jobs/<id>/plates/<n>.png`, read scope).
- Fallback if R2 is refused: Durable Object storage in chunks of at most 1 MB, capped at 8 MB per file (SPEC 6.8).
- Built (2026-11-28): the routes are `PUT /chat/files/<addon>/<key>?reader=<id>` and `GET /app/chat/files/<addon>/<key>`, in the chat add-in's part of the relay (multiclaude topic `own/chat-files`). The reader is checked against the object's metadata, so the relay needs no roles. The bucket is made by the chat add-in's `relay-predeploy` hook, which `assistant relay deploy` runs before the upload. The camera frame is `GET /v1/camera.jpg`. The plate PNG is kept in the job's folder when it is sliced (jobs sliced before have none). Tabs read files with `api.file(key)`, which gives a blob URL.

## 8. Phase 3: 3D

### 8.1 The preview file

- `cad.py build` (and `kit`) writes `out/<name>.preview.bin` next to the 3MF, from the mesh it already holds: decimated to at most 60,000 triangles, positions quantized to uint16 over the bounding box, uint32 or uint16 indices, one group per body with a color when the model gives one. The mesh lies as printed when `--print-ready` was used. Target at most 1 MB. [call: format]
- Format v1: magic `CWPV`, version, bbox min/max (float32 x 6), group count, then per group color (RGBA8), vertex count, index count, positions, indices. Little endian. Normals are computed on the phone.
- `cad.py preview` already exists (it renders PNGs and rebuilds the model), so the new command is `cad.py mesh-preview <folder | --all>`: writes `preview.bin` for models already built, from their 3MF, without rebuilding. [call]
- A kit (`cad.py kit`) gets one preview for the whole 3MF: one group per object, each group tagged with its plate number. The viewer shows plate 1 with a plate switcher when there are more. [call]
- `cad.py` stays printer-agnostic: it writes a file and connects to nothing.

### 8.2 The catalog

- bambu-service keeps the catalog: `GET /v1/models` (read scope), entries `{id, name, folder, source: "server" | "pc", built_at, has_preview, has_png, synced_at}`, `GET /v1/models/<id>/preview.bin` and `/png`.
- Server models: `CAD_HOME/**/out/*.preview.bin`, at most 3 levels deep, rescanned at most once a minute.
- PC models: slice-agent gains `GET /models` and `GET /models/<id>/preview.bin|png` over its cad-workshop folder. bambu-service syncs every 10 minutes while slice-agent's `/health` answers, into `data_dir/models/pc/`, and never wakes the PC for it. A PC model deleted there disappears from the cache at the next sync. When the PC sleeps, the tab shows "с ПК, синхронизировано <time>".
- Jobs: `create_job` copies the preview next to the job's 3MF when the manifest's folder has one. A job without one shows its PNG.

### 8.3 The viewer

- `relay-public/viewer.js`, a lazily imported ES module, WebGL 1, at most 20 KB gzip.
- One finger turns around the model, pinch zooms, two fingers pan, double tap resets. The bed outline from the profile's `bed_mm`, Z up, the model as it lies on the bed.
- The tab's list "Модели": search by name, newest first, with source badges. Opening one asks `tab_action` `model {id}`. The router streams the preview to the relay (7) and puts its key in the state.
- Over 8 MB or no preview: the PNG.
- Built (2026-11-28): the writer is `cadlib/webpreview.py` in cad-workshop (`build` and `kit` call it, `mesh-preview` for models already built). The catalog is `bambu_mcp/models.py` with `models_root` (default `jobs_root_allowed`) and slice-agent's `models_dir`. The viewer flattens triangles to their own vertices, so it needs no 32-bit index extension. The tab's 3D section asks `models`, then `model {id}`, and offers the PNG (`modelpng`) when a preview won't come.

## 9. Changes by repository

| Repo | Phase | Change |
| --- | --- | --- |
| bambu-mcp | 1 | `/v1/` API, scoped tokens, resume on press, Pause and Resume buttons, outbox keeps message ids, pending confirmations, capabilities, router module `bambu`, `print.js`, installer insert of `bambu` in `ALL`, design sections 9 and 16 updated |
| multiclaude | 1 | service-notify `press_from_app` and `via` on presses (generic) |
| multiclaude | 2 | relay R2 binding and file routes, the chat add-in's file helper (generic) |
| bambu-mcp | 2 | snapshot and plate PNG endpoints, streaming to the relay |
| cad-workshop | 3 | preview at build, `cad.py mesh-preview` |
| bambu-mcp | 3 | catalog, slice-agent model endpoints, sync, `viewer.js` |
| bambu-mcp | 4 | sliced file kept on the server, `prepare_print` without the PC, build and job endpoints in slice-agent and `/v1/`, the tab's model-to-print flow |

## 10. Non-functional

| ID | Requirement |
| --- | --- |
| PN1 | The router grows under 5 MB with the tab open. Files pass through in chunks of at most 1 MB |
| PN2 | bambu-service: the snapshot is built from state in memory, no extra MQTT traffic. At most one request every 5 s from the router |
| PN3 | No serial, IP, access code, token, camera URL or server path in any `/v1/` answer, `addon_state`, relay file or tab module |
| PN4 | `print.js` at most 60 KB and `viewer.js` at most 20 KB gzip. Page and modules under 300 KB |
| PN5 | Everything from the profile: no P2S or AMS assumption in the module, the tab or the viewer |
| PN6 | Tests: bambu-mcp `tests/` for the API, scopes, router module and preview reader. multiclaude `tests/` for `press_from_app` and the file routes. cad-workshop `tests/` for the preview writer |

## 11. Acceptance criteria

Phase 1:
- **AC1.1** [auto] A `miniapp` token reaches `/v1/*` and gets 403 on `/mcp` and `POST /jobs`. An MCP token gets 403 on `/v1/*`.
- **AC1.2** [auto] No `/v1/` answer and no `addon_state` contains the serial, IP, access code, a token or a path (checked against the test config's values).
- **AC1.3** During a print the tab's progress follows the printer within 10 s.
- **AC1.4** Pause in the tab pauses the print, Продолжить continues it. The same from the Telegram buttons, which switch between Pause and Resume.
- **AC1.4a** [auto] No token, `miniapp` or MCP, can resume: there is no endpoint, and `link.py` sends resume only from the press handler.
- **AC1.5** Print on a plate: the Telegram confirmation appears and the tab shows the same sheet. Pressing "Стол чистый, печатать" in the tab starts the print, and the Telegram message turns to the outcome. A second press in Telegram says it's already answered.
- **AC1.6** [auto] `press_from_app` refuses a message of another service, another chat, an expired or answered one, and a person who isn't the owner. No button id reaches the page.
- **AC1.7** Stop for a print started from the printer's screen works from the tab with the same confirmation.
- **AC1.8** [auto] The Capabilities answer lists every registered MCP tool with its class, and a tool added in code appears without other changes.
- **AC1.9** [auto] With an A1 profile (no AMS) the snapshot has one external slot and the tab draws it.
- **AC1.10** [auto] A person who isn't the owner gets no tab and no `bambu` state.

Phase 2:
- **AC2.1** Snapshot in the tab shows a picture within 15 s.
- **AC2.2** [auto] A file GET without valid init data, or from a non-owner, gets 401 or 403. Objects are gone after a day.

Phase 3:
- **AC3.1** [auto] A preview written by `cad.py build` reads back to the same bounding box within 0.1 mm and at most 60,000 triangles.
- **AC3.2** The caulk-gun model (12.6 MB 3MF) opens in the tab and turns smoothly on the owner's Android phone.
- **AC3.3** A model built on the PC appears in the list within 10 minutes while the PC is awake, and stays visible while it sleeps.

## 12. Calls I made (the owner may override)

- Resume is not an MCP tool and has no token endpoint, only the service's button.
- Pause and Snapshot act at once from the tab. Resume and Stop are presses on the service's buttons.
- The `/v1/` snapshot is one endpoint, not one per section, to keep the router simple and the requests few.
- The Capabilities text stays in English from the code.
- The preview format is our own, not glTF: smaller to write and read, no library on either end.
- Model sync every 10 minutes, never waking the PC.

- `bambu` joins `ALL` by an idempotent text insert in its installer (add the name if missing, remove it on teardown), not by a second `core.patch`: local-gpu's patch already edits the same line, and a patch would not apply on top of it. Order: local-gpu's patch first when both are installed. [call]
- **[owner]** The R2 bucket `addon-files` with a 1-day lifecycle on the existing Cloudflare account (phase 2), confirmed 2026-11-28.

## 13. Left to the builder

- Decimation method for the preview (trimesh's quadric decimation or another), as long as AC3.1 holds and the build's memory cap is kept.
- The exact JSON shapes of `/v1/` answers and the tab's layout details.
- How the chat add-in's page-open signal is read (reuse local-gpu's pattern).
- slice-agent's config for the cad-workshop folder on the PC.

## 14. Phase 4: from a model to a print

Owner's words (2026-11-28): "Фаза 4 вместе со стартом без ПК." Models without a print manifest: "Сборка по кнопке на ПК".

### 14.1 Intent

From the phone, without the assistant: open a cad-workshop model, make it printable if it isn't, create a job, choose the slot and goal, slice, compare variants with time, grams and cost, and start with the in-tab confirmation (6.3). And once a plate is sliced, start it while the PC sleeps: slicing needs the PC, printing must not.

Goals: the whole path in the tab, every step answering at once with its progress in the state. Starting a sliced plate never wakes the PC.
Non-goals: building server models from the tab (a server build takes up to 1.2 GB on a 3 GB box), editing a model's parameters, slicing without the PC, toolpaths.
Anti-goals: a tab press or a token that starts a print (6.3 is unchanged), a build that runs anything but `cad.py build` or `cad.py kit` on a folder from the catalog, the PC woken by the tab's reads.

### 14.2 What exists and what is missing

- `create_job` takes a manifest `out/<name>.print.json`, which only `cad.py build --print-ready` and `cad.py kit` write. On 2026-11-28: 3 of 38 PC models and 1 of 4 server models had one.
- Jobs are created only from a path on the server (`create_job_from_path`) or an upload. PC models have no way in.
- `start_slice` and `start_evaluate` run in the background already. An evaluation keeps no progress anyone can read until it ends, and it drops the job's sliced result (ruling R5): after an evaluation the chosen variant is sliced again.
- The start press already reads the sliced file from the server's print cache (`data_dir/print-cache`, on /srv). Only `prepare_print` and `upload_to_printer` wake the PC, to fetch it again (`_fetch_and_check`). The cache keeps 3 files.

### 14.3 Start without the PC

- At the end of every successful slice (not each variant of an evaluation run, whose file the next variant overwrites), the service fetches the sliced file from slice-agent into the print cache while the PC is still awake, as it already fetches the plate PNG there, and checks its sha256 against the slice result. A failed fetch is logged and does not fail the slice: the old path (wake and fetch) covers it.
- `_fetch_and_check` uses the cached copy when its sha256 matches the job's `file_sha256`, and wakes the PC and fetches only when it is missing or differs. The pre-flight, the gate hash and the start press stay as they are.
- The cache keeps the 20 newest sliced files instead of 3 (files are 0.5 to 5 MB, /srv has room), and never removes the file of a pending start confirmation. [call]
- The snapshot's job entries say whether the sliced file is on the server (`on_server: true`), so the tab can show "печать без ПК" or "разбудит ПК".

### 14.4 Build on the PC

- slice-agent gains `POST /models/{id}/build` and `GET /builds/{build_id}` (its own bearer token, as `/slice`).
  - The id is looked up in the same scan as `/models`, never taken as a path. The folder is the model's own folder (`parts/<name>`, `remix/<name>`, the kit's folder).
  - It runs `uv run cad.py kit <folder>` when the folder has `kit.py`, else `uv run cad.py build <folder> --print-ready`, in `models_dir`, with no other argument from the request. One build at a time (409 while one runs), a 10-minute timeout, the PC kept awake by the same lease as a slice.
  - The answer is a build id at once. The status gives `running | done | failed`, elapsed seconds and, on failure, the last 20 lines of output redacted like the slice log.
  - `done` means exit code 0 and a manifest written by this build (`out/<name>.print.json` newer than the build's start). Exit 0 without one (a model whose `FORMATS` has no 3MF) is `failed` with "no print manifest". A model whose checks fail stays unprintable and the tab shows the output tail. [call]
  - The button is offered only for models without a manifest. A printable model is never rebuilt from the tab: `cad.py` removes the old manifest before building, and a failed rebuild would leave it unprintable. [call]
- bambu-service `POST /v1/models/{id}/build` (control scope): PC models only. It wakes the PC (the owner pressed for it), calls slice-agent and polls it in the background. The snapshot shows the build. When it is done the service syncs the catalog at once, so the model shows as printable.
- Server models without a manifest show "Собрать для печати можно через ассистента" and no button. [call]
- The catalog entry gains `printable: true` when `out/<name>.print.json` lies beside the preview (both sources), and the manifest's `file_sha256`. slice-agent's `/models` reports both, so the server knows them for PC models without waking the PC.

### 14.5 Job from a model

- `POST /v1/models/{id}/job` (control scope) creates a job from a printable model and answers `{job_id}`, or `{pending: true}` for a PC model.
  - Server model: `create_job_from_path` on the manifest beside the preview.
  - PC model: slice-agent gains `GET /models/{id}/manifest` and `GET /models/{id}/file` (the 3MF the manifest names, same caps as the job intake: 20 MB). The service wakes the PC, streams both into the intake's staging folder (never the whole file in memory) and creates the job as an upload does. The preview comes along from the catalog's cache.
- When an unfinished job (not printed, not failed) with the same name and the same 3MF sha256 as the catalog entry exists, the service returns it instead of a new one, without waking the PC. No migration: jobs already store both. [call]

### 14.6 Slice, evaluate, choose

New `/v1/` endpoints, control scope, each answering at once:

| Endpoint | Does |
| --- | --- |
| `POST /v1/jobs/{id}/slice {slot?, goal?}` | `start_slice` with the owner's slot and goal |
| `POST /v1/jobs/{id}/evaluate {slot?, goal?}` | stores the slot with the job first (as `propose` does), then `start_evaluate`, parts only. The variants and the later slice of the chosen one use that slot |
| `POST /v1/jobs/{id}/variant {n}` | `choose_variant`, then `start_slice` of that variant |

- The evaluation keeps its progress in memory (variants done of the total, the current one) and the snapshot shows it with each finished variant's time, grams and cost. Lost on a restart, as the run itself is. [call]
- Errors (`JobBusy`, a bad slot or goal, a kit sent to evaluate) answer 409 or 422 with the reason, and the tab shows it in Russian.
- Telegram keeps getting the same proposal and result messages as today, so both stay in step. [call]

### 14.7 The tab

```
Модели ▸ bracket-v3 (ПК)
  [3D]  ⚠ нет файла для печати  [Собрать на ПК]    → «Сборка… 0:42»
  [Создать задание]                                → job j18
Задание j18 · bracket-v3
  Слот: [■ PLA белый ▾]  Цель: [обычная ▾]
  [Нарезать]  [Подобрать варианты]
  Варианты 3/6: 1 ч 10 мин · 18 г · 9 ₴ ✓ | 52 мин · 15 г · 7 ₴ | …   [Выбрать]
  Нарезано · печать без ПК   [Печать]  → confirmation sheet (6.3)
```

- The slot list comes from the snapshot's slots (the profile's layout, an A1 shows its external spool). Goals from the service's goal list.
- Router actions: `build {id}`, `job {id}`, `slice {job_id, slot?, goal?}`, `evaluate {job_id, goal?}`, `variant {job_id, n}`. While a build, a slice or an evaluation runs, the router reads the snapshot every 5 s (as while printing).
- `print.js` stays under PN4's 60 KB.

### 14.8 Acceptance criteria

- **AC4.1** [auto] After a successful slice the sliced file is in the print cache with the result's sha256, and `prepare_print` with the PC unreachable sends the confirmation without a wake attempt. A missing or changed cache copy still wakes the PC.
- **AC4.2** A plate sliced earlier starts from the tab while the PC sleeps (owner check).
- **AC4.3** [auto] slice-agent's build refuses an unknown id, runs only `cad.py build <folder> --print-ready` or `cad.py kit <folder>` with the folder from the scan, refuses a second build while one runs, and kills one past its timeout.
- **AC4.4** A PC model without a manifest becomes printable from the tab with one press, and a job is created from it (owner check).
- **AC4.5** [auto] A job from a PC model streams its 3MF to disk, the same model twice gives the same job while it is unfinished.
- **AC4.6** [auto] Slice, evaluate and variant answer within 5 s, the snapshot shows an evaluation's progress per variant, errors come back with their reason.
- **AC4.7** From the phone: model, job, evaluate, choose, slice, Печать, start confirmed in the tab (owner check).
- **AC4.8** [auto] No new endpoint or tab action can start a print: a start still needs the press on the service's button (AC1.5, AC1.6 unchanged).

### 14.9 Calls (the owner may override)

- Build only on the PC, server models without a manifest point to the assistant.
- The sliced file is fetched at slice end into the print cache, now 20 files, not into the job's folder: the start press already reads the cache.
- An existing unfinished job of the same model and 3MF is reused.
- Evaluation progress lives in memory only.
- The tab's slot choice is stored with the job before an evaluation, so variants are costed for the spool that will print.
- A build is `done` only when it wrote a manifest. Printable models are not rebuilt from the tab.
- Job reuse matches name and the manifest's 3MF sha256 from the catalog, no database change.
- Telegram keeps its messages for actions taken in the tab.

### 14.10 Risks and left to the builder

- Smart App Control on the PC can block an unsigned venv `python.exe` (seen with uv venvs). The build reports such a failure from its output, and the owner's workaround applies. Check on the PC before calling AC4.4 done.
- slice-agent runs as a scheduled task: `uv` must be on its PATH. The builder checks that and documents the setting.
- A long build (caulk-gun class, a minute or more) holds the PC awake only through the lease.
- Left to the builder: the exact JSON shapes, how the router polls, the build's output parsing, the order of the tab's sections.

### 14.11 Built (2026-11-28)

- The sliced file is fetched at the end of `_slice` (after `_finish`), so evaluation variants, which use `_slice_once` only, are never fetched. `sliced_on_server` in `service.py` feeds the snapshot's `on_server`.
- slice-agent: `slice_agent/build.py` (`BuildRunner`, `run_process` in a worker thread, the process tree killed past its timeout, `taskkill /T` on Windows). It also refuses a model that has a manifest (409 `printable`). `uv_path` in its TOML.
- The service: `start_build`, `start_model_job`, `model_tasks`, `eval_progress`, `start_evaluate(..., slot=)` (the tab's slot is stored in the run's own claim, so a refused run changes nothing), `sync_models_soon()` (an event the models loop waits on). A build is `done` only after the catalog was synced, and three failed status reads in a row end it. A kit folder is built only while none of its kits has a manifest (`cad.py kit` rebuilds them all). The tab sends a slot or goal only when the owner changed it, so slicing after an evaluation keeps its winner. An old start confirmation never starts a newer kept slice: the gate hash holds the file's sha256 (pinned by a test). An unfinished job is matched on its 3MF sha256 alone (status `new`, `slicing` or `sliced` and no print row with its `job_id`, `Store.job_printed`). The PC's 3MF is streamed to `jobs/.incoming`, then the intake reads it once as every intake does.
- `/v1/` errors for the tab are Russian (`_job_refusal` in `app_api.py`), the service's own messages stay English for MCP clients.
- The tab: the build and job buttons are under the opened model, the slot and goal selects, slice, evaluate, progress and variants on the job card. A finished build asks for the catalog again once.

## 15. The tab's look and flow (UX rework)

Owner's words (2026-11-29), after opening the tab on the phone: it looks bad, and the part seemed not to rotate. Input: the UX review `.superpowers/miniapp/ux-review-2026-11-29.md` (findings F1 to F17, mockups A and B). The owner chose all five steps of its order: "Все 5 шагов".

### 15.1 Intent

The owner glances at the tab for seconds, on a phone. It should show first what matters in the printer's present state, make 3D obvious, keep the print path to a few large buttons, and look finished in both Telegram themes. Nothing about what the tab can do changes, except the camera frames of 15.6.

Goals: each printer state has its own first screen. A job or a model opens a detail view with the 3D viewer on top. Numbers, statuses and errors in plain Russian. 44 px touch targets. No "null", no float noise.
Non-goals: new printer actions, toolpaths, a live video stream, other people than the owner.
Anti-goals: a start or resume path other than the service's own buttons (6.3 unchanged). A page that only works in one theme. Gestures on the 3D view that trap the page's scroll.

### 15.2 Checked against the code (2026-11-29)

- The viewer rotates (`viewer.js` pointer handlers). The owner saw the slicer's plate PNG from «🖼 Стол», drawn full width in the job card, and j7 has no `model_id`, so no 3D button. The viewer opens below the whole page with no scroll (`print.js` appends `viewerBox` after `body`).
- `drawViewer` passes `null` children to `replaceChildren`, which a real DOM turns into the text "null". The tests' fake `el` hid it.
- `minutes()` does not round, plate minutes are floats: "1 ч 25.129999999999995 мин". Money uses a dot.
- The tab's page is painted `--chat-bg` (`bg_color`), cards `--card` (`section_bg_color`), equal in many dark themes: no card edges.
- The shell's `backButtonClicked` only closes its own sheet, and the tab API (`onState`, `fill`, `request`, `toast`, `el`, `markdown`, `file`) has no back button.

### 15.3 Step 1: quick wins (one PR, ships first)

- F2: no `null` child ever reaches `replaceChildren` (a helper filters), with a test that fails on a text node "null".
- F10: `minutes()` rounds, money through `Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2})` ("30,99 грн"), grams rounded, a no-break space between number and unit.
- F3: opening a model scrolls the viewer into view and shows "Загружаю модель…" in place at once.
- F4: the tab's root gets `background: var(--bg)` from the tab's own style (no shell change), cards keep `--card`, the canvas gets a 1 px `--separator` border and its own tone.
- F7 part: the viewer opens on plate 1 when there are plates (spec 8.1), and fits the camera by both the vertical and the horizontal field of view.
- F11 part: status chips in Russian (Новое, Нарезается…, Готово к печати, Не нарезалось), no "j7" in titles (kept in the detail view), the "3D" section named "Модели".
- F13 part: buttons and list rows at least 44 px, slot swatches 20 px with a ring and the spool's colour name.
- F1 stopgap: the plate PNG shows as a 72 px thumbnail with the caption "Превью слайсера", and every job whose model has a preview gets **🧊 3D** next to it. A job created before phase 3 has no preview: its row says so instead of showing nothing.

- Built (2026-11-29): every `replaceChildren` goes through `put()`, which drops null. `minutes`, `money` and `grams` are exported from `print.js`. The page background comes from `.addon-tab:has(> .pt-root)` and `.pt-root` in the tab's own CSS. `viewer.js` exports `fitDistance(radius, aspect, fov)` and `mount` takes `plate`: the home distance is fitted to the canvas at each draw until the owner zooms. The test fake now behaves like a browser for `null` children.

### 15.4 Step 2: the printer screen (mockup A, F5, F6, F14)

- A hero status card per printer state:
  - printing: state word with a coloured dot, a progress bar with %, "ещё 52 мин, до 14:35", layer, job and plate;
  - paused: why (HMS line or "на паузе"), Продолжить first;
  - finished: "Готово · сними деталь со стола";
  - error: plain text, the code small;
  - idle: "Свободен" and the first ready job as the primary button.
- Stop is a red text button set apart from Pause. The printer's model name moves to the capabilities screen.
- Job rows are slim: thumbnail, name, status chip, time · grams · cost, one primary button («Печать» on a sliced job, else «Открыть»). A disabled «Печать» says why ("Принтер занят до 14:35"). The slot, goal, slice, evaluate and variant controls leave the main screen for the detail view (15.5).
- Groups: "Готово к печати" (sliced), "В работе" (new, slicing, failed), "История" (the last 3, "Вся история ▸").
- Slots as a compact strip of chips (swatch, material, grams), the slot in use highlighted while printing.
- bambu-service gains what the hero needs in the snapshot's `status`: the slot in use (from the report's `tray_now`, as a slot number), the plate of our own print, and per HMS line the table's text when the service has one (the HMS table is English: the hero says «Ошибка принтера» in Russian and shows that text and the code under it). [call]
- Job row thumbnails: the plate 1 PNG only for a sliced job whose plate has a picture, fetched lazily for rows on screen like the model thumbnails of 15.7. Other rows show a neutral placeholder. [call]

- Built (2026-11-29): `PrinterState.tray_now` and `service.hms_text(code)` feed the snapshot's `status.slot_in_use`, `status.plate` and `hms[].text`. The router's `thumbs {names}` fetches plate pictures in a background thread into a `thumbs` map (60 kept, a failed one not asked again for an hour, cut last). `view(state, now).hero` drives the card. Rows ask thumbnails for all ready jobs in chunks of 12 (the snapshot has at most 20 jobs), not through an IntersectionObserver. Until step 3 the row's name or «Открыть» opens its phase 4 controls under it.

### 15.5 Step 3: detail view with 3D on top (mockup B, F1, F7, F8)

- Inside the tab, two views under a segmented control, **Принтер** and **Модели**, and a detail view for a job or a model that replaces them. The Telegram BackButton closes the detail view.
- The detail view: the 3D viewer first (square canvas, at most 50vh), plate chips, size from the bbox ("120 × 80 × 15 мм"), then for a job the flow of phase 4 (slot, goal, Нарезать заново, Подобрать варианты, variants, Печатать стол N) and for a model its way to a print (build, create job).
- Viewer: a key light from the upper left plus ambient (faces of one colour read apart), a faint bed grid under the part, a slow turntable spin of 2 to 3 s on open (none under `prefers-reduced-motion`), a hint "Крути пальцем · щипок: зум · двойной тап: сброс" that fades after the first touch, and a visible ⟲ reset button. Inline, `touch-action: pan-y` with one-finger horizontal drag turning the model and two fingers for pitch, zoom and pan. A ⤢ full-screen mode has all gestures with `touch-action: none`.
- Shell API (multiclaude, the owner's fork `Hustilin-Y/multi-claude-eco`, local clone `E:\Projects\multiclaude`, topic `own/chat-addin` merged into `live`, not upstream for now): `api.back(handler)` shows the Telegram BackButton and routes its press to `handler`, `api.back(null)` hides it. The shell's own sheet keeps priority: while it is open the button closes the sheet. Switching to another tab (the shell's `showTab`) hides the button and keeps the handler, so coming back shows it again (the tab is never told it was shown again). Handlers are keyed by the tab's id (`<addon>:<tab>`). The shell change is deployed before step 3. `print.js` checks for `api.back` and, with an older shell, shows its own «‹ Назад» button at the top of the detail view. [call]

- Built (2026-11-29): the shell's `backRouter` in `chatfeed.js` (multiclaude `own/chat-back`) decides who owns the Back button: the shell's sheet, else the current tab's `api.back` handler. The tab keeps `page` (`printer`, `models`) and `detail` (`{kind, id}`), the viewer above the detail's body. `viewer.js` exports `sizeOf`, `gestureOf` and `spinWanted`, and its handle has `reset`, `size` and `setInline` (full screen switches the canvas to every-gesture mode). The Модели page asks for a fresh catalog on each visit. The plate chips keep "Все столы". Reads (`model`, `models`) go straight to `api.request`, never dropped by the busy gate. Back in full screen leaves full screen first. Only a move the model takes counts as the first touch, and a double tap is two taps without a drag.

### 15.6 Step 4: start confirmation and feedback (F9, F12)

- bambu-service lists in each pending start confirmation of the snapshot what the sheet shows: job id and name, plate, slot number, material and colour name, grams needed and the spool's grams, minutes, cost, and whether the file is on the server. These come from the stored confirmation and its job, so a confirmation sent from Telegram or by the assistant shows the same checklist. [call]
- The confirmation sheet is a checklist: plate thumbnail, "Слот 2 · PETG синий · нужно 28 г из 994 г", time, cost, "без ПК" or "разбудит ПК", and a **fresh camera frame of the bed** (owner, 2026-11-29: in the tab only, the Telegram message stays text). The router takes the frame when a start confirmation without a frame is in the snapshot while the tab is open, once per confirmation (a confirmation from Telegram gets its frame when the tab opens), and the sheet shows the frame's age. Stop confirmations get no frame. [call] Buttons: "Стол чистый, печатать" primary, "Отмена" secondary. The service's own text stays below, so nothing it says is lost.
- Camera while printing (owner, 2026-11-29): the router refreshes the frame once a minute while the tab is open and the printer is printing or paused, and on a tap on the frame. That is about 60 relay files an hour of open tab, kept a day by the bucket rule. Idle and finished: the last frame, refreshed only by a tap.
- Per-button pending state instead of one global `busy`: the pressed button shows a spinner and its own label ("Готовлю…"), other buttons stay usable where that is safe. "Start-like" means `prepare` and a `confirm` press: while one of them runs the tab refuses another. Build, job, slice, evaluate and variant only disable their own button, the service refuses a busy job itself. [call] A long action (prepare up to 120 s, a build) shows its status inline in its card, not only a toast.

- Built (2026-11-29): `prepare_print` keeps the checklist's facts in the confirmation's `payload_json` (`facts`: job, name, plate, slot, material, colour and its hex, grams, the spool's grams, minutes, cost, plate type), as the pre-flight saw them. The snapshot adds `on_server` per read and gives `facts: null` for a confirmation sent before. The router fetches one frame per pass on its own thread after a read, and puts it once under every wanted name (`confirm:<message_id>`, `camera`). A start frame is asked again at most once a minute while the confirmation has none (the camera was busy, or newer pictures pushed it out). The snapshot's `preparing` names the tab's prepare while the service runs it, so its wait lasts until the confirmation is out, not only the 202, and the router reads every 5 s meanwhile. A per-person lock keeps the router's files and the state it puts on the page in step across the read, action and frame threads. The camera while printing is asked at most once a minute, a busy camera is skipped without a log. The tab keys each action by its name and values: a button waits only for its own key, a start-like one (`prepare`, a `confirm` press other than a sheet's Отмена, a resume included) also for any other start-like key and for the service's prepare in flight. The hero's Печать and the row's are the same key. The sheet adds the plate type and the plate's thumbnail when the router has it.

### 15.7 Step 5: models grid, states, icons (F15, F16, F17)

- Models: always-visible search, a source filter (все, сервер, ПК), a two-column grid with the model's PNG thumbnail, name and a small source icon. Thumbnails are fetched only for the cells on screen, at most 12 per request, through the file channel. A new tab action `thumbs {ids}` asks for them. The router keeps their keys in a `thumbs` map apart from the catalog list (at most 60, about 5 KB): when the state is over 64 KB the catalog list is cut first, the snapshot's lists next, the thumbnails last. A key older than a day is fetched again. [call]
- States: skeleton cards while loading. Empty jobs: "Нет заданий. Открой модель и нажми «Создать задание»" with a button to Модели. Viewer errors with a retry button.
- Icons: a small set of inline SVG icons with `aria-hidden`, emoji only where they carry meaning.

- Built (2026-11-29): model pictures reuse the router's `thumbs` action with names `model:<id>` (catalog ids only), fetched from `/v1/models/<id>/png` into the same `thumbs` map. Each model picture (or its miss) keeps the catalog's `built_at` it was asked for. When a fresh catalog shows another value, the entry goes and the page asks again, so the PC's clock never matters. The grid observes its cells with an IntersectionObserver and asks each picture once, at most 12 names a request. Without an observer it asks the first 12. Skeletons are CSS only and stop under reduced motion. A failed or thrown `models` request shows its error and «Повторить», and only the newest request's answer counts. A redraw gives the search field its focus back while the owner types. A failed thumbs request lets its names be asked again. Icons are CSS masks of inline SVG data URIs (`.pt-i-server`, `pc`, `job`, `camera`, `print`, `cube`). They replace 🖨 and 📷, other emoji stay. A cell names its source in one word, and the PC sync time moved to the model's view.

### 15.8 Acceptance criteria

- **AC5.1** [auto] No text node "null" in any state's DOM. Minutes are whole, money uses a comma.
- **AC5.2** [auto] Every button and list row is at least 44 px high (CSS checked in the tests).
- **AC5.3** On the owner's phone in the dark theme, cards and the viewer frame are visible. A model opens in view with its loading note (owner check).
- **AC5.4** [auto] Each printer state renders its own hero: printing shows the progress bar and Pause, idle shows the first ready job's Печать, error shows the plain error.
- **AC5.5** [auto] A disabled Печать carries its reason.
- **AC5.6** The detail view opens with 3D on top, the BackButton closes it, the page still scrolls with the canvas inline (owner check).
- **AC5.7** [auto] `api.back`: shown with a handler, hidden with null, the sheet wins while open, leaving the tab hides it (multiclaude tests).
- **AC5.8** [auto] A start confirmation gets one camera frame. Frames refresh once a minute only while the tab is open and the printer prints or pauses.
- **AC5.9** [auto] The pressed button shows its pending state, and another start-like action is refused while one runs.
- **AC5.10** [auto] Thumbnails are asked only for visible cells, at most 12 at a time, and the state stays under 64 KB with 60 kept.
- **AC5.11** [auto] `print.js` and `viewer.js` stay within PN4 (60 KB and 20 KB gzip).

### 15.9 Calls (the owner may override)

- Step 1 ships as its own PR. Steps 2 to 5 follow one PR each, each deployed with the owner's OK.
- The page background is changed from the tab's own CSS, not the shell's.
- `api.back` lives in the owner's fork topic `own/chat-addin`, like the file channel.
- The fresh frame on a start confirmation is taken by the router, not the service, so the Telegram message and the service stay as they are.
- Thumbnails reuse the file channel, no new relay route.
- Icons are inline SVG, no icon font or library.

### 15.10 Left to the builder

The exact colours per state (from the Telegram theme variables), the SVG drawings, the spin's easing, the skeleton's shape, and how the router batches thumbnail requests.

## 16. Spool inventory and AMS control

Owner's design, approved 2026-11-29. The owner has many spools and wants to keep track of them comfortably from the phone, and to tell the printer what sits in each slot without the assistant.

### 16.1 Intent

Goals: a page «Склад» with every spool, its number, colour, material and what is left. A card to edit a spool and a quick way to add a new one. From the slots strip, put a spool into a slot (or mark it empty), and when the printer is idle the printer learns the material and colour at once, so its screen and Bambu Studio show them.
Non-goals: RFID or the printer's own remaining estimate, weighing hardware, editing presets or nozzle ranges by hand in the tab, slicing with presets slice-agent has not flattened.
Anti-goals: a printer write while it prints, a write the owner did not press for, a write retried behind the owner's back, a free-form material string reaching `ams_filament_setting`.

### 16.2 Checked against the code (2026-11-29)

- `Spool` already holds brand, material, colour name and hex, preset, price, net and remaining grams, `active`, `tray_info_idx` and the nozzle range. No new column is needed.
- `load_spool` (MCP) is `_tray_fields` + `_check_printer_ready` + `service.set_tray` (sent once) + `store.map_slot` + a full report request. `map_slot` alone writes only our store.
- Slots 2 and 3 report `tray_type: null` on 2026-11-29 while our store maps spools to them: those spools are out drying, the slots are physically empty. Spool 3 is mapped to slot 3 and to the external spool at once.
- The AMS reports which slots hold filament: `print.ams.tray_exist_bits`, a hex mask with bit `ams * 4 + slot` per slot (`"7"` in the P2S fixture `pushall_idle.json`, three slots loaded, the empty one reported as `{"id": "3", "state": 0}`). `printer/state.py` does not read it yet. What a freshly inserted spool without RFID reports before the owner sets it is not checked on the P2S.
- `filament_preset` is what slice-agent slices with, and slice-agent accepts only the names in its own TOML (`filaments`, flattened by `slice-agent flatten`). On 2026-11-29 the PC lists Generic PLA, PETG, ABS and ASA `@BBL P2S`.
- The Studio presets `Generic <X> @BBL P2S` carry these ids and ranges (Studio 02.08.02.61): PLA GFL99, PLA Silk GFL96, PLA High Speed GFL95, PLA-CF GFL98 (190 to 240 °C), PETG GFG99, PETG HF GFG96 (220 to 270), PETG-CF GFG98 (240 to 270), ABS GFB99, ASA GFB98 (240 to 280), PA GFN99 (240 to 280), PC GFC99 (260 to 290), TPU GFU99 (200 to 250), PVA GFS99 (190 to 240). The AMS type of a silk or high speed PLA is `PLA`.
- Tab values travel as strings, at most 20 per action (`relay/src/chat.js`).

### 16.3 Materials

- A built-in table in `bambu_mcp/materials.py`: per entry a key (the Studio base name, "Generic PETG"), a label for the tab ("PETG", "PLA Silk"), the AMS type (within `TRAY_TYPES`), `tray_info_idx` and the nozzle range, the values of 16.2.
- The stored preset is the base name plus the printer profile's own suffix, taken from the profile's `filaments` ("Generic PETG @BBL P2S" for the P2S, "@BBL A1" for the A1). No P2S name in code. [call]
- The tab's list is the table plus every preset already on the owner's spools that the table lacks (with that spool's type, idx and range). Nothing else: the tab sends a key, the service looks it up, an unknown key is refused.
- A spool whose preset slice-agent does not list can be stored and loaded into a slot, but slicing for it fails with slice-agent's "unknown filament". The service can't see the PC's list without waking it, so the tab doesn't guess: the check doc tells the owner how to add a preset to slice-agent. [call]

### 16.4 bambu-service

New `/v1/` endpoints:

| Endpoint | Scope | Does |
| --- | --- | --- |
| `GET /v1/spools?all=1` | read | Active spools (all with `all=1`), each `{id, brand, material, key, label, color_name, color_hex, net_g, remaining_g, price, currency, active, slot}`, `slot` being the owner's slot number it sits in or null. Plus `materials` (16.3) and `defaults` per material key: brand, price and net grams of the newest spool of that material, retired ones included. |
| `POST /v1/spools` | control | A new full spool `{brand, material (key), color_name, color_hex, price, net_g}`: remaining = net, the preset, idx and range from the material. Answers the spool. |
| `POST /v1/spools/{id}` | control | Changes the given fields: brand, material (key), colour name and hex, price, net grams, remaining grams, `active`. A material change copies the new preset, idx and range. `active: false` also empties the spool's slots. |
| `POST /v1/slots/{n}` | control | `{spool_id}` puts a spool into slot n (0 is the external spool), `{spool_id: null}` empties it. Then, when the printer is idle (16.5), sends the material and colour to it. Answers `{slot, spool_id, sent, why}`: `sent: false` with `why` when only our mapping changed. |
| `POST /v1/slots/{n}/send` | control | Sends the mapped spool's material and colour to the printer (idle only). |

- Putting a spool into a slot takes it out of any other slot: a physical spool sits in one place. The MCP `map_slot` keeps its current behaviour. [call]
- While the printer prints, prepares or is paused, the slot it feeds from (`status.slot_in_use`) can't be changed: the print's grams are taken from the spool mapped there. Other slots can, mapping only. [call]
- The printer write is `load_spool`'s path moved into one function both use (`spools.load_tray`): the spool's tray fields, the ready check, `set_tray` sent once, the mapping, a full report request. Refusals stay English for MCP and are Russian for the tab. Emptying a slot never writes to the printer. [call]
- The snapshot's slot entries gain the spool's `id`, `present` (filament in the slot, from `tray_exist_bits`, null when not reported), `ask` (16.5a) and `differs: true` when filament is present and the printer's report for that slot does not match the mapped spool (type or colour differ, or no type). An empty slot never differs. Derived each time. [call]
- Grams and price live only in our store. The printer gets type, colour, idx and range only.

### 16.5 When the printer is written to

Only on the owner's press in the tab, only when the printer is idle (the profile's `idle_states`, connected, report fresh, the AMS unit reported), and never retried. A put while printing saves the mapping, and the slot shows «Отправить на принтер» once the printer is idle and `differs` is true. A refused send answers why, and the mapping stays. The tab never sends on its own after a state change.

### 16.5a Filament inserted: which spool is it

Owner's request (2026-11-29): when a slot was empty and then gets filament, ask which spool is in it.

- `Tray` gains `present`, read from `tray_exist_bits` (the external spool: its tray type, the holder has no sensor).
- bambu-service keeps the last presence per slot in the store (new table `slot_presence`: ams, slot, present, ask_since), so an insertion while the service was down is caught at its next report. The first report ever only records. [call]
- Empty to loaded: the slot gets a question (`ask_since` set). Loaded to empty: the question goes, and the mapping stays, so a spool out drying keeps its slot. [call]
- The question is answered by any put or «Слот пуст» on that slot from the tab, or by `map_slot` / `load_spool` over MCP. It is not answered by time.
- On a new question the service sends one Telegram text through the outbox, no buttons: «В слот 2 вставили филамент. Какая это катушка? Вкладка Печать, слоты.» A printer write stays a tab press (16.5). [call]
- The tab: the chip shows «❓» and the slot opens with the question. When a spool is mapped there: «Это №2 PETG синий?» [Да, она] [Другая катушка]. «Да, она» is a put of the same spool (so it sends to the printer when idle and `differs`), «Другая катушка» opens the picker. Without a mapping, the picker opens with the material the printer now reports first.
- An empty slot with a mapping shows «пусто · №2 вынута» so the owner sees where a drying spool belongs.

### 16.6 Router `bambu`

- Tab actions: `spools {all?}` reads the inventory into the state, `spool {id?, brand, material, color_name, color_hex, price, net_g, remaining_g, active}` creates (no id) or edits, `slot {slot, spool_id}` puts or empties (`spool_id` empty), `slotsend {slot}`. Each answers within 5 s, then the snapshot and the inventory are read again.
- The state carries the inventory or the model catalog, whichever page asked last, not both, so the 64 KB budget holds with hundreds of spools. When it is still too big, retired spools go first, then the oldest. [call]

### 16.7 The tab

```
[ Принтер | Модели | Склад ]
Склад                                   [+ Новая катушка]
  [поиск: №, бренд, цвет]   [Все] [PLA] [PETG] [ABS] …
  ● №12 PETG синий · SUNLU        640 из 1000 г  ▓▓▓▓▓▓░░░  Слот 2
  ● №7  PLA розовый шёлк · SUNLU  1000 из 1000 г ▓▓▓▓▓▓▓▓▓  на складе
  Показать убранные ▸
Катушка №12 (detail view, BackButton)
  Цвет: [палитра 16 цветов] [свой ▢]  Название: [синий]
  Материал: [PETG ▾]   Бренд: [SUNLU]
  Осталось: [640] г  [Полная катушка]
  Цена: [700] грн за [1000] г
  [Сохранить]   [Убрать со склада]
Слот 2 (tap a chip in the strip)
  ● №12 PETG синий · 640 г      ⚠ принтер не знает, что здесь
  [Поставить катушку]  [Слот пуст]  [Отправить на принтер]
```

- «Склад» is the third segment. The number «№12» is the spool's id, the one the owner writes on the spool. [call]
- List: spools in slots first by slot, then the rest by number, newest first. Search over number, brand, colour name and material. Filter chips per material present.
- Card: a palette of 16 common filament colours with Russian names (a tap sets the hex and the name, the name stays editable), plus a custom colour input. Material from the list only. Remaining: «Полная катушка» (remaining = net) and a number input. Price and net grams. «Убрать со склада» asks once («Убрать №12? Она уйдёт из слота 2»).
- «Новая катушка»: material first, then brand, price and net prefilled from `defaults` of that material, then colour. After saving, the card shows the new number large: «Напиши №13 на катушке».
- Retired spools: «Показать убранные» lists them with «Вернуть на склад».
- Slot (15.4's strip): «Поставить катушку» opens a picker: spools in no slot first, among them the material the printer reports for that slot first, then spools from other slots marked «из слота 3». While printing the answer says the mapping is saved and «Отправить на принтер» appears once the printer is free. The slot in use while printing shows «Слот печатает сейчас» and no put.
- The Склад page lives in its own module `spools.js` beside `print.js`, imported by it, so `print.js` stays well under PN4. [call]

### 16.8 Acceptance criteria

- **AC6.1** [auto] A spool is created only with a material key from the list. Its preset, idx and range come from the table or the owner's own spools, an unknown key gets 422.
- **AC6.2** [auto] Putting a spool into a slot while the printer is idle sends one `ams_filament_setting` with the spool's type, colour, idx and range, and maps it. While printing it sends nothing and answers `sent: false` with the reason. No retry in either case.
- **AC6.3** [auto] The slot in use during a print refuses a put. A spool put into a slot leaves its other slot. Retiring a spool empties its slots.
- **AC6.4** [auto] The snapshot marks a slot `differs` when the printer's report for it does not match the mapped spool, and the tab offers «Отправить на принтер» only then and only while idle.
- **AC6.5** [auto] `defaults` gives the newest spool's brand, price and net grams per material, retired spools included.
- **AC6.6** [auto] The state stays under 64 KB with 300 spools and carries the inventory or the catalog, not both.
- **AC6.7** [auto] `load_spool` (MCP) and the tab's put share one path, and its existing tests still pass.
- **AC6.8** On the owner's phone: add a spool, write its number on it, put it into a slot while idle, and the printer's screen and Studio show the material and colour (owner check).
- **AC6.9** [auto] `print.js` and `spools.js` stay within PN4.
- **AC6.10** [auto] `tray_exist_bits` sets each tray's `present`. A slot going from empty to loaded (in one run or across a restart) gets a question and one Telegram text. Loaded to empty drops the question and keeps the mapping. A put, «Слот пуст», `map_slot` or `load_spool` on the slot answers it.
- **AC6.11** The owner takes a drying spool out and puts it back: the tab asks «Это №N?», «Да, она» makes the printer show it again (owner check).

### 16.9 Calls (the owner may override)

- The spool's number is its id, no separate label field.
- The preset suffix comes from the printer profile, so the A1 gets its own names.
- A spool sits in one slot only (tab path), retiring it empties its slots.
- The slot feeding the current print can't be changed until the print ends.
- `differs` is derived from the printer's report each time, nothing stored.
- The state carries the inventory or the catalog, whichever page was opened last.
- The Склад page is its own module.
- Presets outside slice-agent's list are allowed, slicing with them needs the owner's step on the PC.
- Slot presence is kept in the store, so insertions while the service was down are asked too. Taking a spool out keeps its mapping.
- A new question sends one Telegram text without buttons, the answer is given in the tab.

### 16.10 Left to the builder

The palette's colours, the exact JSON shapes, the sort inside groups, how the material filter chips wrap.

### 16.11 Built (2026-11-29)

- `materials.py` (table, `preset_suffix` from the profile), `spools.py` (`load_tray`, `SpoolRefused`, `RU`), `app_spools.py` (the five endpoints), store migration 15 (`slot_presence`, `place_spool`, `retire_spool`), `Service._track_presence`. MCP `load_spool` and `map_slot` answer the slot's question too.
- The external holder never asks (no sensor) and counts as `differs` when a spool is mapped and the printer's type or colour differs. The snapshot's `printer` gains `idle_states` for the tab.
- A put refuses a spool that sits in the slot feeding the print, not only a put into that slot. A busy printer saves the mapping and says «Отправить на принтер» will appear after the print: nothing is sent later on its own.
- The router keeps the inventory compact (no per-spool currency) and, over budget, drops retired spools first, then the oldest numbers, never a spool in a slot. `total` tells the tab how many there are, and the page says how many old ones did not fit.
- `spools.js` holds the page, the card and the slot panel. Confirm-once is a second press within 4 s. The new-spool form starts on the newest spool's material.

## 17. AMS drying

Owner's words (2026-11-29): "Надо бы еще добавить возможность запускать сушку, функционал+multiapp", and to put it with the spool inventory. Start and stop drying of an AMS unit, as a service feature (MCP tools) and in the Print tab.

### 17.1 Intent

Goals: start drying an AMS unit with a temperature and time fitting the spools in it, see the time left and the target, stop it, and get a Telegram text when it ends.
Non-goals: drying by humidity (`mode` 2), the AMS HT, rotating trays, schedules.
Anti-goals: a heater started without the owner's press or word, a command the printer drops silently and the tab reports as started, a drying start while a print runs.

### 17.2 What exists and what is known (2026-11-29)

- Detection only: `printer/state.py` `_parse_drying` reads `dry_time > 0` per unit, and the pre-flight refuses a print while a unit dries (the P2S ignores `project_file` then, a power limit). There is no drying command in `printer/link.py`, whose write allowlist (`_is_allowed`) lists reads, the tray setting, `project_file`, pause, resume and stop.
- The command, from Bambu Studio (`DevDryer.cpp`) and ha-bambulab, not checked on this printer: `{"print": {"command": "ams_filament_drying", "sequence_id", "ams_id", "zone_id": 0, "mode": 1, "filament": "<type>", "temp", "duration" (whole hours 1..24), "humidity": 0, "rotate_tray": false, "cooling_temp", "close_power_conflict": false}}`. Stop: `mode` 0, `filament` "", `temp`, `duration` and `cooling_temp` 0, no `zone_id`.
- Quirks: `cooling_temp` below 45 makes the printer ignore the command. `duration` 0 while drying garbles `dry_time`.
- Report, per `print.ams.ams[i]`: `dry_time` (minutes left), `dry_setting {dry_filament, dry_temperature, dry_duration}` (-1 unset), `dry_sf_reason[]` (why it can't dry: 0 task occupied, 1 insufficient power, 2 AMS busy, 3 filament at the outlet, 4 initiating, 5 not in 2D mode, 6 already drying, 7 upgrading, 8 needs plugin power, 9 closing, 10 unload filament at the outlet), `info` hex with the dry status in bits 4..7 (0 off, 1 checking, 2 drying, 3 cooling, 4 stopping, 5 error, 6 heat out of control). Live on 2026-11-28: `dry_setting` all -1, `dry_sf_reason` [], `info` "10001003".
- AMS 2 Pro range 45 to 65 °C. Studio's per-material presets for it (idle): PLA 45 °C, PETG 65, ABS 65, ASA 65, TPU 65, PA 65, PC 65, all 12 h. Its `cooling_temp`: PLA 45, PETG 55, ABS 75, ASA 85, TPU 40, PA 150, PC 90.
- Whether the printer's LAN authorization lock (which refuses `project_file` from us) also refuses this command is unknown.

### 17.3 Printer side

- The profile gains `ams_drying = {temp_min, temp_max, hours_max}` (`[45, 65, 24]` for the P2S, listed in `unverified` until the live check of 17.7), absent for a printer that can't dry (the A1). [call]
- `printer/link.py`: `drying_setting(ams, filament, temp, hours, cooling_temp, profile)` and `drying_stop(ams)` build the two payloads, checked: a reported unit id, `filament` in `TRAY_TYPES`, `temp` within the profile's range, `hours` 1..`hours_max`, `cooling_temp` raised to at least 45. `_is_allowed` admits exactly these shapes. `Link.dry(...)` and `Link.dry_stop(ams)` send once, never retried.
- `printer/state.py`: per unit `AmsDryer(ams, status, minutes_left, temp, hours, filament, reasons)` from the fields of 17.2, `drying` kept as it is for the pre-flight.

### 17.4 Service

- Presets per AMS type in `materials.py` (`DRY_PRESETS`, the Studio values of 17.2, `cooling_temp` at least 45), for types without one (PVA, PLA-CF, PETG-CF) the base type's. [call]
- `start_drying(ams, temp=None, hours=None)`: refused while the printer is not idle (the power limit of 17.2), while that unit reports a `dry_sf_reason`, or while it dries already (then «уже сушит, сначала останови»). Without a temperature: the lowest preset temperature among the active spools mapped to that unit's loaded slots (safe for all of them), PLA when none is known, 12 h. The `filament` sent is that preset's type. [call]
- After the send, the service watches the reports for 30 s: a dry status of checking or drying, or `dry_time > 0`, means it started. Otherwise the answer is «Принтер не принял команду сушки» with the reason when one came, and nothing is sent again. [call]
- `stop_drying(ams)`: sends the stop when the unit dries, cools or checks.
- When a unit goes from drying or cooling to off on its own (not after our stop), one Telegram text «Сушка AMS N закончилась». A stop from us or from the printer's screen says nothing more. [call]
- MCP tools `dry_ams(ams, temp?, hours?)` (no tool name holds "start", a guard test keeps print starts out of MCP) and `stop_drying(ams)`, class destructive like `pause_print` (a printer write), and the snapshot's `ams` list `{unit, status, minutes_left, temp, hours, filament, reasons, preset}` where `preset` is what a start would use now.

### 17.5 `/v1/`, router, tab

- `POST /v1/ams/{unit}/dry {temp?, hours?}` and `POST /v1/ams/{unit}/dry-stop` (control), Russian refusals. The start answers at once (202) and the 30 s watch shows in the snapshot (`ams[].starting`). Router actions `dry {unit, temp?, hours?}` and `drystop {unit}`.
- The tab, Принтер page, under the slots: a card per AMS unit. Off: «Сушка» opens a small panel with the preset («PETG · 65 °C · 12 ч», from the spools in it), − / + for temperature (by 5 °C within the range) and hours, «Начать сушку». Drying: «Сушит · 65 °C · ещё 7 ч 40 мин» with «Остановить» (asks once). Cooling: «Остывает». A reason from the printer in plain Russian («Принтер печатает», «Не хватает мощности», «Филамент в выходе AMS: выгрузи его»). While printing the button is off with «Во время печати сушка недоступна».
- The A1 profile (no `ams_drying`): no card.

### 17.6 Acceptance criteria

- **AC7.1** [auto] `drying_setting` builds the Studio payload, refuses a temperature out of the profile's range, hours out of 1..24, a type outside `TRAY_TYPES`, and raises `cooling_temp` to 45. `_is_allowed` admits it and the stop, and nothing else new.
- **AC7.2** [auto] A start while printing, while the unit reports a reason, or while it dries sends nothing and says why. A start sends once.
- **AC7.3** [auto] The preset is the lowest temperature among the unit's loaded spools. PLA and PETG together give 45 °C.
- **AC7.4** [auto] No dry status within 30 s after a start: the answer says the printer did not take it, and nothing is resent.
- **AC7.5** [auto] Drying to off on its own sends one Telegram text, a stop from us sends none.
- **AC7.6** [auto] The A1 profile shows no drying card and the tools refuse.
- **AC7.7** Live check, the owner present and only on the owner's word: start PLA 45 °C for 1 h from the tab, the printer's screen shows drying, `dry_time` counts down, stop from the tab, the printer stops. Until then the profile lists `ams_drying` as unverified (owner check).

### 17.7 Calls (the owner may override)

- No drying while a print runs: the printer already ignores a print start while drying (power), and drying during a print is left out.
- The default temperature is the lowest among the spools in the unit, so no spool in it softens.
- A start is confirmed by the printer's next reports within 30 s, never resent.
- The end text only for drying that ends by itself.
- The MCP tools are destructive like `pause_print`: the assistant may start drying when the owner asks it to.
- `ams_drying` stays unverified in the profile until AC7.7 passes.

### 17.8 Built (2026-11-29)

- `printer/link.py` `drying_setting`, `drying_stop`, `_is_drying` (the allowlist rebuilds the payload and compares it), `Link.dry`, `Link.dry_stop`. `printer/state.py` `AmsDryer` and `PrinterState.dryers`. The profile's `ams_drying` is optional, the P2S has `[45, 65, 24]` and lists it unverified.
- `drying.py` (refusals, the printer's reasons in Russian), `materials.py` `DRY_PRESETS` and `dry_preset`, `Service.start_drying`, `stop_drying`, `drying_watch`, `_track_drying`, `app_drying.py` (endpoints and the snapshot's `ams`), router `dry` and `drystop`, the tab's drying card in `spools.js`.
- The MCP tool is `dry_ams`, since a guard test forbids "start" in any tool name. It and `stop_drying` are destructive like `pause_print`. `ams_status` gains `dryers` with the last start's state, so the assistant can tell a dropped command.
- The preset counts every loaded slot of the unit: the mapped spool, else the type the printer reports. Owner values are checked against the range first. A second start waits until the first is confirmed or 30 s pass. A start confirmed after the 30 s (or drying started from the printer's screen) clears the "not taken" note.

## 18. Phase 5: toolpaths, live camera, timelapse

Status: approved by the owner, 2026-11-29 ("Утверждаю"). This is the PM review's phase 5 (`.superpowers/miniapp/pm-review-2026-11-28.md`, "MVP and phases"). The owner chose to do all three. The live camera is a frame every 2 s (owner, 2026-11-29: "Кадра раз в 2 секунды хватит").

### 18.1 Intent

- **Toolpaths.** The owner sees on the phone what the printer will lay down, layer by layer, before pressing Печать: walls, infill, supports, not only the shape.
- **Live camera.** While a print runs, the owner can watch it in the tab instead of asking for single frames.
- **Timelapse.** After a print, a short video of it arrives without a trip to the printer for the USB stick.

### 18.2 Constraints

- The server has about 3 GB RAM, and `bambu-service` has `MemoryMax` 200M. The server never parses G-code, since a plate's G-code can be tens of MB.
- The relay takes a file up to 8 MB (`client.FILE_MAX`) and keeps it a day. R2 writes count. The tab state stays under 64 KB.
- `print.js` stays under 60 KB gzip and `viewer.js` under 20 KB gzip (AC5.11). A new module may be lazy-loaded.
- The RTSPS URL holds the access code. It stays inside `camera.py`, as today.
- Other sessions edit `service.py`, `app_api.py` and `print.js` at the same time. Each part lands as its own PR, rebased on the newest main.
- Every PR adds a `CHANGELOG.md` entry under "## [Unreleased]" and keeps `docs/backlog.md` current (owner rule, 2026-11-29).

### 18.3 Approaches considered

- **Toolpaths.**
  - (a) Chosen: the PC writes a compact toolpath file at slicing, as cad-workshop writes `preview.bin` at build.
  - (b) Rejected: the server parses the G-code from the kept sliced file. It costs RAM and CPU and breaks the 200M cap.
  - (c) Rejected: the phone parses the G-code. That means tens of MB over the relay, above its 8 MB cap.
- **Live camera.**
  - (a) Chosen: frames every 2 s from one open stream, as small JPEGs through the existing file channel.
  - (b) Rejected: HLS or MJPEG video through the relay. It means continuous traffic through a free Cloudflare worker and a 1080p decode on the server's old CPU.
- **Timelapse.**
  - (a) Chosen: the printer records to its USB stick, and the service fetches the video over FTPS and sends it to Telegram.
  - (b) Rejected: showing it in the tab. Videos exceed the relay's 8 MB, so the tab only says where the video went.

### 18.4 Part A: toolpaths in 3D

- **The file.** slice-agent writes `<out>.toolpath.bin` next to each `.gcode.3mf` right after a successful slice, from every `Metadata/plate_<n>.gcode` in it.
  - It reads line by line and never holds a whole plate.
  - The format is `CWTP`, version 2, little-endian. It has a header (the plates, then per plate its layer count and the z and number of each layer), then per layer the segments grouped by feature. Version 2 added the layer number, so a thinned file still says "слой 13 из 31" with the G-code's numbers. The tab reads version 1 files too.
  - The features are outer wall, inner wall, infill, solid infill, top and bottom, support, bridge and other.
  - Points are uint16 in 0.01 mm over the bed. Segments are end pairs, which the viewer draws as `gl.LINES`.
  - Travel moves are left out. [call]
- **The budget.** A file is at most 4 MB, so it passes the relay with room to spare. [call]
  - Over the budget, short segments merge into longer ones first (collinear within 0.05 mm, shorter than 0.4 mm). If that is not enough, infill is drawn on every other layer only, then every other layer goes, again and again. The first and the top layer of a plate always stay. A file that does not fit then is not written.
  - The header says when a file was thinned, and the tab shows "упрощено".
- **The service.** It fetches the toolpath file with the sliced file in `_keep_sliced` and keeps it as `jobs/<id>/toolpath.bin`.
  - A missing file is not an error: it means an older slice or an older agent.
  - `GET /v1/jobs/<id>/toolpath.bin` serves it, and the snapshot's job says `toolpath: true`.
- **The router.** It gets a file action `toolpath {job_id}`, like `model`.
- **The tab.**
  - A sliced job's view gets a switch "Модель · Траектории" above the viewer.
  - Траектории draws the plate's layers in feature colours, with a layer slider ("слой 13 из 31, 2,6 мм") and "все слои / до этого слоя". The current layer is drawn brighter.
  - Chips turn supports and infill on and off.
  - The CWTP reader and the line drawing live in a new lazy module `toolpath.js` (budget 15 KB gzip). It uses the viewer's camera and gestures. [call]
  - A job sliced before this feature says "Траектории появятся после новой нарезки". A slice whose toolpaths did not come (the service keeps `jobs/<id>/toolpath.failed`, the snapshot says `toolpath_failed`) says "Для этой нарезки траекторий нет".
  - A kit plate the file left out (its G-code over the cap) says "Траектории стола N не построены: его G-code слишком большой." and never shows another plate.

**Built (part A, 2026-11-29).** Plan `docs/superpowers/plans/2026-11-29-toolpaths.md`, owner check `docs/miniapp-toolpaths-check.md`.
- The writer is `src/slice_agent/toolpath.py`. The format's per-layer counts follow `output.FEATURES` (8 features: outer and inner wall, top and bottom surface, sparse and solid infill, support, other), so bridges count as "other". Moves before the first layer marker (start G-code, the purge line) are not drawn. Points off the bed are clamped to 0..655.35 mm.
- Thinning loops until the file fits: merge collinear neighbours and drop short segments, then sparse infill on every other layer, then every other layer, again as needed. Over 8 million segments or a plate over the G-code cap, no file is written.
- The agent names `toolpath: <name>` in every slice answer but builds the file only on `GET /toolpaths/{name}` (again when the sliced file is newer, 409 while a slice runs, given up after 150 s). So a slice and an evaluation's variants never wait for it. The stale file is removed before each slice. The service removes `jobs/<id>/toolpath.bin` at the start of each slice and fetches the new one before the job turns sliced (read timeout 200 s). The snapshot's job carries `toolpath` as a version (the file's mtime in ms, null without a sliced file), and the tab drops paths it loaded under another version.
- The tab: «Заполнение» hides sparse and solid infill together. A re-slice while Траектории is open goes back to the model. In Траектории the plate buttons have no "Все столы", layers are per plate.
- Measured on the PC's real slices: a kit of 6 plates (11.5 MB of G-code) gives 3.8 MB in 7.5 s, peak memory 4 MB. The slider rebuilds the lines at most once a frame.

### 18.5 Part B: live camera

**Dropped for now (owner, 2026-11-29):** "не вижу смысла в лайв просмотре пока". A server measurement for a later return: the P2S sends a keyframe every 1 s, and a keyframe-only 640 px JPEG is about 18 KB at about 18% of one core and 81 MB RSS for the whole process.

- **The service.** `camera.py` gains a live reader: one RTSPS session in a worker thread.
  - It decodes keyframes only (`skip_frame = "NONKEY"`) and keeps the newest frame as a JPEG scaled to 640 px wide.
  - It starts on the first `GET /v1/camera.jpg?live=1` and stops 20 s after the last such request. [call] At most one live reader exists.
  - A single snapshot (without `live`) still works as today. It is served from the live frame when that frame is under 3 s old.
  - While live, memory grows by about 40 MB.
- **The router.** It gets a tab action `live {on}`.
  - While live is on and the page is open, it puts a frame every 2 s as the file `live` (one key, overwritten).
  - Live goes off on `live {on: false}`, when the page closes, and 5 min after the last `live {on: true}`. The tab sends `live {on: true}` again on any touch. [call]
  - A refused or failed frame is skipped quietly, as in step 4.
- **The tab.**
  - The hero's frame gets a «Смотреть» button and a red dot "в эфире" with the frame's age.
  - While live, the frame swaps in place without a flicker: the old image stays until the new one loads.
  - Leaving the tab or the page turns live off.
- **The cost.** About 30 relay files a minute while live, each about 40 KB, which is about 70 MB an hour. Unattended, live runs at most 5 minutes.

### 18.6 Part C: timelapse

**Dropped for now (owner, 2026-11-29).** Bambu Studio already keeps the timelapse of a print it started. What remains is that prints the service starts record one too: the P2S profile's `print_flags.timelapse` is on (PR #29). The video stays on the printer, and Studio lists it. Fetching it to Telegram, below, is not built.

- **C0, a live check first**, with the owner: one print with `timelapse = true` in `project_file`. It notes:
  - where the P2S writes the video on the USB stick (a folder like `/timelapse/`);
  - its format (mp4 or avi) and its size per hour of print;
  - when it appears after FINISH.
- **The switch.** The job's view gets a switch «Таймлапс». It is off by default and is stored with the job. [call] For jobs without a choice, the profile's `print_flags.timelapse` stays the default.
- **After FINISH** of a print the service started with timelapse on:
  - The service waits up to 3 min for a new video file on the stick and fetches it over FTPS into `data_dir/timelapse/`.
  - It sends the video to Telegram as a video message through service-notify. If the file is above Telegram's bot limit (50 MB), it sends a text with the size instead.
  - The local copy is deleted after sending. The stick keeps its own copy.
- **The tab.** That print's history row shows "таймлапс в Telegram" or the reason it was not sent.
- Prints started elsewhere are out of scope: their timelapse setting is the printer's.

### 18.7 Order and PRs

1. Part A, toolpaths: slice-agent, the service fetch, `toolpath.js`, the router file action.
2. Part B, the live camera.
3. Part C, the timelapse, after C0 passes.

Each part gets its own plan and PR and ships alone.

### 18.8 Acceptance

- **AC8.1** [auto] slice-agent writes a CWTP file for every plate of a sliced file. The reader in `toolpath.js` reads it back with the same layers, z values and segment counts per feature.
- **AC8.2** [auto] A toolpath file of a large plate stays under 4 MB, and the thinned flag is set when the file was thinned. slice-agent's peak memory stays bounded because it streams.
- **AC8.3** (owner check) On the phone, a sliced job shows its toolpaths with the layer slider and the supports and infill toggles. Gestures work as in the model view.
- **AC8.4** [auto] Live camera:
  - at most one reader runs;
  - frames come every 2 s, only while live is on and the page is open;
  - live goes off 5 min after the last touch and when the page closes;
  - no frame is put when the camera refuses.
- **AC8.5** (owner check plus `systemctl status`) On the phone, the live frame renews about every 2 s without a flicker, and `bambu-service` stays under its memory cap during 5 minutes of live.
- **AC8.6** [auto] Timelapse: after a FINISH with the switch on, exactly one video message arrives (or the size text above 50 MB), and the local copy is gone after sending.
- **AC8.7** (owner check) C0 passed, and the timelapse arrives in Telegram after a real print.

### 18.9 Calls (the owner may override)

- Travel moves are not drawn.
- A toolpath file is at most 4 MB and is thinned beyond that.
- The toolpaths live in a separate lazy module, `toolpath.js`.
- The live reader stops 20 s after the last request. Live in the tab goes off 5 min after the last touch.
- The timelapse switch is per job and off by default. The video goes to Telegram, not to the tab.
