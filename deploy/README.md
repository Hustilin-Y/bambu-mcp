# Deploying bambu-service to workshop

Target: a small home Ubuntu server ("workshop" in these examples, about 3 GB RAM), run as a
normal user, `bambu` here: put your own user name in `bambu-service.service` and the commands below.
Addresses are examples: `192.0.2.10` is the server, `192.0.2.20` the PC.

**Upgrading to the portable release:** the default `listen` is now loopback only. If your
config.toml has no `listen`, add your LAN entry (`listen = ["<server IP>:8765", "127.0.0.1:8765"]`)
before updating, or the PC loses the MCP server.

| What | Where |
| --- | --- |
| Code and venv | `/srv/bambu/app` |
| Data (SQLite, HMS table, CA bundle) | `/srv/bambu/data` |
| Secrets | `/srv/bambu/.env` (mode 600, never overwritten from the PC) |
| Settings | `/srv/bambu/config.toml` |
| Unit | `/etc/systemd/system/bambu-service.service` |

Run the commands from the repo root on the PC unless stated otherwise.

## 1. Code

```
ssh workshop 'sudo mkdir -p /srv/bambu/app /srv/bambu/data && sudo chown -R bambu: /srv/bambu'
tar --exclude=.venv --exclude=__pycache__ --exclude=.git --exclude=.superpowers \
    --exclude=spike --exclude=data --exclude=.env --exclude=.pytest_cache \
    -czf - . | ssh workshop 'tar -xzf - -C /srv/bambu/app'
ssh workshop 'cd /srv/bambu/app && uv sync --frozen --no-dev'
```

Repeat the `tar` and `uv sync` lines for an update, then restart the unit.

**The owner's workshop** deploys differently, by the one rule for that server (the private
`workshop-ops` repo, `python workshop_deploy.py plan|deploy|rollback bambu` on the PC): since
2026-12-15 `/srv/bambu/app` is a git checkout of this repo. Only a commit on a GitHub branch is
deployed (the server fetches it itself, normally the tip of `dev`), the server records it in
`/srv/deploy/state/bambu.json`, backs up `bambu.db` when `src/bambu_mcp/store/` changes, runs
`uv sync --frozen --no-dev` when the lock changes, restarts the unit, re-installs the add-in when
`multiclaude/` changes (only while the assistant is asleep), and ends with a smoke check. A PR branch
may go out before its merge with `--urgent`; deploy `dev` again once it is merged. Never copy a working
tree there with `tar` or `git archive` again.

## 2. Secrets: `/srv/bambu/.env`

Create it on the server, typing the values yourself (do not pass them on a command line):

```
ssh workshop
install -m 600 /dev/null /srv/bambu/.env
nano /srv/bambu/.env
```

```
BAMBU_ACCESS_CODE=<printer LAN access code>
BAMBU_SERIAL=<printer serial>
BAMBU_HOST=<printer IP>
CLIENT_TOKEN_PC=<random token for Claude Code on the PC>
CLIENT_TOKEN_ASSISTANT=<random token for the multiclaude assistant>
# NOTIFY_TOKEN=<from `assistant service key bambu`, step 5>
# GATEWAY_KEY=<orchestra-gateway key of bambu-service, step 7>
# SLICE_AGENT_TOKEN=<the PC's SLICE_AGENT_TOKEN, step 7>
```

`BAMBU_ACCESS_CODE`, `BAMBU_SERIAL` and `BAMBU_HOST` are required: without any of them the service refuses to start, and the error names the missing variable (never a value). Each `CLIENT_TOKEN_<NAME>` defines one MCP client (the name is only used in logs). Without any, the MCP server does not start. The same tokens authorise `POST /jobs` (`bambu-mcp upload`, step 7). Generate a token with `openssl rand -hex 32`. `GATEWAY_KEY` and `SLICE_AGENT_TOKEN` are optional: without them the service runs and only slicing is off (step 7).

## 3. Settings: `/srv/bambu/config.toml`

Start from `config.example.toml`. The deployed file needs at least:

```toml
data_dir = "/srv/bambu/data"
tls_mode = "ca"
ca_file = "/srv/bambu/data/bambu.cert"
notify_url = "http://127.0.0.1:8790"   # only once step 5 is done
```

`data_dir` must be absolute: the default is relative to the app dir. Every other key (`listen`, `camera_backend`, `heatup_kwh`, `timezone`, `[power_w]`, and the phase 2 keys `jobs_root_allowed`, `gateway_url`, `slice_agent_url`, `service_url` described in step 7 and the filament knowledge base stage 4 keys `dry_remind_days_high` (7), `dry_remind_days_medium` (21), `dry_remind_hour` (10, owner's local time) and `low_stock_g` (150, 0 turns the notice off)) has a default, see `config.example.toml`. Unknown keys fail the start. A `[power_w]` table must keep a `PLA` entry: it is the fallback for materials without their own.

### CA bundle

The Bambu root certificates come from ha-bambulab (MIT), `custom_components/bambu_lab/pybambu/certs/bambu.cert`. Fetch it on the server, never commit it:

```
curl -fL -o /srv/bambu/data/bambu.cert \
  https://raw.githubusercontent.com/greghesp/ha-bambulab/main/custom_components/bambu_lab/pybambu/certs/bambu.cert
```

`tls_mode = "ca"` checks the chain against this file, then checks that the peer CN equals `BAMBU_SERIAL`.

The camera is the exception, an accepted risk (owner's decision of 2026-12-10): the `pyav` backend opens the RTSPS stream on port 322 with `tls_verify=0`, whatever `tls_mode` says, so a device on the LAN that takes the printer's address could inject frames into the snapshots. The access code in the stream URL goes to whoever answers on that address too. MQTT and FTPS keep their checks.

### HMS texts

The service reads `/srv/bambu/data/hms_en_22E.json` (fixed name). Without it HMS messages show codes only. Build it from a local Bambu Studio install, then copy (PowerShell, output outside the repo so the next `tar` cannot ship it):

```
uv run python scripts/extract_hms.py "$env:APPDATA\BambuStudio" -o "$env:TEMP\hms_en_22E.json"
scp "$env:TEMP\hms_en_22E.json" workshop:/srv/bambu/data/hms_en_22E.json
```

Options: `-o/--out` (required), `--prefix` (default `22E`, the P2S). Never commit the output.

## 4. Unit

Set `User=` in the unit to your service user first (the repo has the example `bambu`). The
installed unit is yours: an update of the app does not need it copied again.

```
scp deploy/bambu-service.service workshop:/tmp/
ssh workshop 'sudo install -m 644 /tmp/bambu-service.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now bambu-service'
```

The unit orders itself after `network-online.target` because the MCP listener binds `192.0.2.10` and does not retry a failed bind. `MemoryMax=200M` (150M until 2026-11-28: a 3-hour print peaked at 150.1M with swap), `Restart=on-failure`, `RestartSec=10`.

## 5. Notifications (optional)

Needs the multiclaude `service-notify` add-in deployed and enabled on the server. Then:

```
assistant service key bambu
```

Put the printed key into `.env` as `NOTIFY_TOKEN`, set `notify_url` in `config.toml` (the add-in listens on `127.0.0.1:8790` by default) and restart the unit. Without both, the service runs with the logging notifier and the log says so.

Messages wait in an outbox table in `bambu.db` and are sent in order by one task: a router restart, a Telegram or ISP outage or a service restart only delays them. Retries back off from 30 s to 30 min, and every message carries a dedupe key the add-in honours for 7 days, so a retry never shows twice. A message still not delivered after 24 h is dropped with a warning in the log, as is one the add-in refuses for good (400, 403, 413, 500 `not_kept`, 502 `telegram_refused`). A 401 is retried, so pending messages go out once the token is fixed. Repeated identical warnings (presses poll failures, printer reconnects, outbox retries) are logged once, then at most once an hour with a count.

A print is told apart from the others by its file name, task id and start time: the print messages' dedupe keys, its journal row (`prints.name`, `task_id`, `gcode_start`), its control buttons and its stop confirmation all carry them. The P2S reports no start time, so the service supplies one. A print it started itself has a task id that is the epoch second of its start (the printer repeats it in every report), so its start comes from the report alone: `task:` and that second, e.g. `task:2026-12-09T20:54:58Z`. The service keeps the task ids it sent in `meta` (`issued_task_ids`, the last 200), so this holds after a restart. Any other print (Bambu Studio, the printer screen, a cloud task id) gets `svc:` and the UTC time the service first saw it start, e.g. `svc:2026-12-10T08:15:03Z`. Without it a print from the printer screen (task id "0") restarted with the same file would be the same print. A `svc:` print the service already knows keeps its time across a link drop and across a restart (it comes back from the open journal row with the same name and task id), unless the print seen after the gap is a reprint of that file: its percent or layer is below the last ones the service kept for the row (`meta` `print_progress`), or, running, its start worked out from its percent and remaining minutes is over 30 minutes past the row's expected end. A reprint gets its own `svc:` time, and the row is closed with «Допечаталась или прервана?». A pause during the gap longer than the whole print reads as a reprint too. Rows written before this have an empty `gcode_start` and their print keeps it. A printer that does report `gcode_start_time` keeps its own value. After a restart mid-print the print's control message follows the printer again (Resume on a pause from the screen, no buttons once it ends).

## 6. Register the MCP

Clients connect by IP: the Host allowlist accepts only the `listen` addresses, so a hostname is rejected. A wildcard `listen` entry (`0.0.0.0`, `::`) fails the start: list the real LAN address. An IPv6 entry goes in brackets (`[fd00::10]:8765`). The owner types the token.

Claude Code on the PC:

```
claude mcp add --transport http bambu http://192.0.2.10:8765/mcp --header "Authorization: Bearer <CLIENT_TOKEN_PC>"
```

The multiclaude assistant (owner only), through loopback, on the server:

```
claude mcp add --transport http bambu http://127.0.0.1:8765/mcp --header "Authorization: Bearer <CLIENT_TOKEN_ASSISTANT>"
```

Register it for the owner's assistant only, no other assistant or project.

Token hygiene, the owner types these commands:

- The token ends up in the shell history and in `ps` argv while the command runs. In bash start the line with a space (needs `HISTCONTROL=ignorespace`) or run `set +o history` first. In PowerShell run `Clear-History` afterwards and remove the line from the PSReadLine history file (`(Get-PSReadLineOption).HistorySavePath`).
- `claude mcp add` stores the token in plaintext in `~/.claude.json`. Keep that file private.

## 7. Phase 2: jobs, slicing and spools

Phase 2 takes print jobs from CAD Workshop, slices them on the PC through slice-agent (deploy/slice-agent/README.md) and books the predicted grams. Every part is optional: without the slicing keys the service runs and jobs can still be created, but `slice_job` fails with "slice-agent is not configured".

### Jobs in

Two ways, both owner only (the `CLIENT_TOKEN_<NAME>` tokens of step 2). The service copies the manifest and its 3MF into `data_dir/jobs/<job id>/`.

- MCP `create_job_from_3mf(path)` takes a ready 3MF (MakerWorld and the like) on workshop itself, inside `ready_3mf_root` (absolute; off when unset). The file is cleaned of its author's print settings and gets a manifest built from its contents. From another machine: `bambu-mcp upload --3mf FILE`.
- MCP `create_job(manifest_path)` reads a manifest on workshop itself. Off by default. Turn it on with `jobs_root_allowed`, an absolute path (a relative one fails the start). On workshop set it to the cad-workshop folder that holds the print-ready output, so multiclaude's `create_job` works. The manifest and its 3MF must both resolve inside it, links included, and the service user must be able to read them.

  ```toml
  jobs_root_allowed = "/<cad-workshop checkout on workshop>"
  ```

- `bambu-mcp upload` sends a manifest and the 3MF next to it from the PC (`POST /jobs`, 3MF up to 20 MB) and prints the new job id. The token comes only from the environment variable named by `--token-env` (default `BAMBU_MCP_TOKEN`), never from argv. Use the value of `CLIENT_TOKEN_PC`. In PowerShell, typed at a hidden prompt:

  ```
  [Environment]::SetEnvironmentVariable("BAMBU_MCP_TOKEN", [Net.NetworkCredential]::new("", (Read-Host -AsSecureString "token")).Password, "User")
  ```

  Then, in a new shell, from the repo root:

  ```
  uv run bambu-mcp upload <path>\<name>.print.json --url http://192.0.2.10:8765 --token-env BAMBU_MCP_TOKEN
  ```

  `--url` can come from `service_url` instead: put `service_url = "http://192.0.2.10:8765"` in a small TOML file on the PC and point the `BAMBU_CONFIG` environment variable at it. The file is read with the service's own loader, so only service keys are allowed in it.

### Slicing: workshop side

`config.toml`:

```toml
gateway_url = "http://192.0.2.10:<gateway port>"   # [server] host and port of gateway.toml
slice_agent_url = "http://<PC address>:11436"
```

`.env`: `SLICE_AGENT_TOKEN` (the same value as the PC's user variable, deploy/slice-agent/README.md, "Tokens") and `GATEWAY_KEY`. Without `slice_agent_url` and `SLICE_AGENT_TOKEN` nothing is sliced. Without `gateway_url` and `GATEWAY_KEY` the PC is not woken: slicing works only while it is awake. The log says which at start.

The gateway key. orchestra-gateway keeps people's and programs' keys as SHA-256 hashes in `/srv/orchestra/keys.toml` (not in `gateway.toml`), made with its `new-key` command (check the gateway's README if this changed):

```
G="/srv/orchestra/app/gateway/.venv/bin/orchestra-gateway --config /srv/orchestra/gateway.toml"
$G new-key bambu-service --aliases none --out /srv/orchestra/keys/bambu-service.key
sudo systemctl restart orchestra-gateway
printf 'GATEWAY_KEY=%s\n' "$(cat /srv/orchestra/keys/bambu-service.key)" >> /srv/bambu/.env
rm /srv/orchestra/keys/bambu-service.key
sudo systemctl restart bambu-service
```

`--aliases none` names no real alias: the key can call `/wake` and `/status` but routes no model requests. `printf` is a shell builtin, so the key never shows in `ps`.

How a slice runs: the service sends `POST /wake` to the gateway with `GATEWAY_KEY`, polls slice-agent's `/health` for up to 120 s, then posts the job. One slice at a time: on 409 `busy` it waits 30 s and tries once more. The agent also answers 409 `busy` when the earlier sliced file of the same name stays open for 10 s (on Windows a file being downloaded cannot be replaced): the earlier file is kept and the retry slices again. The agent's CLI timeout is 300 s.

- The PC needs only the `standard` process set: the service always asks for it, and a named set from the conversation travels as overrides of the whitelisted settings.
- The filament preset sent is the `filament_preset` of the spool in the chosen AMS slot. It must be one of the agent's `filaments`, or the slice is refused.
- The sliced summary goes to Telegram with the first plate's picture (fetched from the agent). A summary longer than a photo caption (1024 characters) is sent as a separate message right after the picture. The picture waits in `data_dir/outbox-files/` until its message is sent or dropped.
- The owner prints the sliced file from Bambu Studio on the PC, under the agent's name for it, or from Telegram (step 8).

### Booking a sliced print

A print whose file name matches a sliced job (`<name>-<job id>-p1` or `-kit`, as Studio reports it) books that job's predicted grams to the spool mapped to the job's slot when the print starts (the one the pre-flight checked, so a `map_slot` after slicing counts), or to the spool chosen at slicing when that slot has none, **without asking** the spool question. A multi-colour print does this per filament, and the spool question then books only the grams of the filaments whose spool is unknown. A failed or cancelled one keeps the printed share of the grams when the printer reported a percentage, and otherwise refunds the booking and asks the usual phase 1 question. A print under any other name is handled as in phase 1.

### Filament knowledge base, stage 2

Calibrations and generated BMCP presets. Server: restart `bambu-service` (only while the printer is idle), the start migrates `bambu.db` to schema v20 (table `calibrations`, column `spools.colour_slug`, existing rows untouched), then run `multiclaude/install.sh` for the new assistant rules. The router and the Mini App tab are unchanged. PC: `git pull` in the slice-agent checkout and restart it as in deploy/slice-agent/README.md section 6, then check that an unauthenticated `GET /filament-bases` answers 401 (404 means the old process still serves). Until then a spool linked to a catalogue line fails to slice with «обнови slice-agent на ПК». Owner acceptance: docs/filament-kb-stage2-check.md.

### Filament knowledge base, stage 4

Catalogue tips, the daily drying reminder and low-stock notices. Server: restart `bambu-service` (only while the printer is idle), the start migrates `bambu.db` to schema v21 (spool columns for the last drying and the low-stock threshold, existing rows untouched). Then run `multiclaude/install.sh` for the new assistant rules and `assistant relay deploy` for the Mini App tab (the tip under a slot). New `config.toml` keys, all optional: `dry_remind_days_high = 7`, `dry_remind_days_medium = 21`, `dry_remind_hour = 10` (owner's local time) and `low_stock_g = 150` (0 turns the notice off). Owner acceptance: docs/filament-kb-stage4-check.md.

### Spools and `load_spool`

Spool records have three new fields for `load_spool`: `tray_info_idx`, `nozzle_temp_min` and `nozzle_temp_max`. Copy them from the `slice-agent flatten` output on the PC (one line per filament preset) with `add_spool` or `update_spool`. `update_spool` can set or change them but **cannot clear** them.

`load_spool(spool_id, ams, slot)` sets the AMS slot's material, colour and nozzle range on the printer and maps the spool to the slot: it sends `ams_filament_setting`. The link's other writes are listed in step 8, "Never exposed". It refuses, sending nothing, unless all of these hold:

- the printer is connected and has sent a fresh report since it (re)connected,
- the printer is idle (`IDLE`, `FINISH` or `FAILED`),
- `ams` and `slot` are 0..3 and that AMS unit is in the last report,
- the spool is active and has `material` (an AMS type), `color_hex` (`#RRGGBB`), `tray_info_idx`, `nozzle_temp_min` and `nozzle_temp_max`.

It sends once and does not retry: check the slot on the printer screen. Nothing checks that the spool's material belongs to the `tray_info_idx` filament family, so a wrong id sets the wrong filament profile on the printer.

Checked live on 2026-11-24 (plan Task 10, Step 6): `ams_id` is the AMS unit and `tray_id` the slot within it (slot 2 of AMS 0 is `tray_id` 1), the printer takes the type, colour and nozzle range, and the next report shows them while the other slots stay as they were. `PLA-S` is not checked yet.

## 8. Phase 3: printing, pause and stop

Phase 3 starts prints on the printer, pauses them and stops them. There is no `start_print` tool, and no client token starts or stops a print: only the owner's press on a button the service sent to Telegram does. MCP clients can only ask for that button.

### Requirements

- **A USB stick in the printer.** The sliced file is uploaded to the root of the stick over implicit FTPS (port 990). The pre-flight refuses while the printer reports no USB storage (`sdcard` false), or has not reported it since it last reconnected.
- `tls_mode = "ca"` and `ca_file` (step 3). The FTPS upload checks the printer's certificate against the CA bundle and the peer CN against `BAMBU_SERIAL`, as MQTT does. With another TLS mode `prepare_print` refuses.
- Slicing set up (step 7): the sliced file is fetched from the PC, which is woken first.
- The printer in LAN-only mode with Developer Mode on, as for the earlier phases.

### Updating from phase 2

1. Back up the database before the first restart on phase 3 code: that start migrates `bambu.db` to schema v8 (one new table, nothing else changes). For example `cp /srv/bambu/data/bambu.db /srv/bambu/data/bambu.db.v7` with the service stopped.
2. Update the slice-agent on the PC to the same version and restart it (deploy/slice-agent/README.md, or run `install.ps1` again). Its `/slice` answer now carries the sliced file's `sha256`. With the old agent every new slice lacks it and every print is refused with "нарежь заново".
3. Jobs sliced before the update have no recorded `sha256`: slice it again before printing such a job.

### Starting a print

1. `prepare_print(job_id, plate)` or the "Печатать…" button under the sliced summary (a kit asks for the plate first) wakes the PC, fetches the sliced file into the print cache, asks the printer for a full report and runs the pre-flight. Hard stops: printer not connected or no fresh report, printer not `IDLE`/`FINISH`/`FAILED`, a fatal or serious HMS, no USB stick, another nozzle diameter, a slot (each filament's, for a multi-colour plate) empty or unmapped or holding another material, a retired spool, a spool remainder below the plate's grams x 1.15, the sliced file missing or changed since slicing. Warnings (shown, not blocking): another colour in the slot than at slicing, the part's material intent, the plate's hints. Every blocking reason is listed, and nothing is stored or sent.
2. Otherwise the service sends a confirmation that names the plate type, with "Стол чистый, печатать" and "Отмена". The owner confirms the bed and the plate in the press itself. The button works for 10 minutes and once. It is bound to the file's sha256, the plate, the AMS slot and the spool mapped there, the printer serial, the nozzle and the plate type. A warning the question did not show refuses the press too.
3. The press runs the pre-flight again, uploads the file (5 minute deadline), checks once more and sends `project_file` once. Then it watches for **30 s** for a report with the new task id in `PREPARE` or `RUNNING`. Seen: "Печать началась" with a "Остановить…" button. Not seen: the owner is told what the printer last reported, and the start counts as `unconfirmed`.

`project_file` is never sent twice for one confirmation: not on a double press, not on a press replayed after a service restart, not after an `unconfirmed` start or a failed upload. Prepare the print again instead.

### The print cache

Sliced files are streamed from the PC to `data_dir/print-cache/` (`/srv/bambu/data/print-cache/`) and from there to the printer, never held whole in memory. The cache keeps the last 20 `*.gcode.3mf` files. Names starting with a dot (`.part` from a fetch, `.upload` from a press) are temporary. A crash can leave one behind: delete it while the service is stopped.

### The USB stick

The service never deletes anything from the stick. Every printed file stays at its root under its sliced name (a reprint of the same job overwrites it). Clean the stick from the printer screen or on a PC now and then.

### Pause and stop

- `pause_print()` sends `pause` once, only while the printer is `RUNNING`. There is no resume tool. The owner resumes with "▶️ Продолжить" under the print's message or in the Mini App (`resume` once, only while the same print is `PAUSE`), on the printer screen or in Bambu Studio.
- Auto resume (owner's decision 2026-12-10, `auto_resume = true` by default): on every report that brings `PAUSE` (the first report after a start of the service or a link drop included) the service logs the printer's reason at INFO (`printer paused: stg_cur …, mc_print_sub_stage …, print_error …, HMS …`) and classifies it (`src/bambu_mcp/pause_reason.py`). It sends `resume` itself, without a question and after a second look 5 seconds later (an error may come a report after the pause), only for a `stg_cur` listed in `auto_resume_stages`, with `print_error` 0 and no HMS (an info-level one outside the AI camera aside), only while the link is connected and the state fresh, for a print with a control key. At most 3 times per print and never within 10 minutes of the previous one, counted in `meta` (`auto_resume`) so a restart keeps them. The pause message then says "⏸ Пауза: <reason>" and "Продолжаю автоматически.", and the printer's resume comes as "▶️ Печать продолжена автоматически: <reason>". Never resumed: the owner's own pauses (the service's Pause button or `pause_print`, `stg_cur` 16 from the screen or an app, G-code pauses 5 and 30), the emergencies (6 filament runout, 17 front cover, 20/21 nozzle or bed temperature, 23 skipped steps, 26 AMS lost, 27 heat break fan, 28 chamber temperature, 32 filament on the nozzle, 33 cutter, 34 first layer, 35 clog), any pause with an HMS or a non-zero `print_error`. Their message keeps the Resume button and names the reason ("⏸ Пауза: закончился филамент"). A pause whose `stg_cur` is in neither list is not resumed: its message carries the raw `stg_cur`, `mc_print_sub_stage`, `print_error` and HMS. `auto_resume = false` behaves as before.
- The P2S power-loss pause (the printer comes back paused after a power cut) has not been seen yet: no recorded report and no public source says which `stg_cur` it sends, so `auto_resume_stages` is empty by default and nothing is resumed until the owner lists it. After the next power cut take the `stg_cur` from the pause message or the `printer paused:` log line and add it to `auto_resume_stages` in `config.toml` (the owner's and the emergency codes above are refused there).
- `request_stop()` and the "Остановить…" button stop nothing themselves. They send "Остановить печать …?" with "Да, остановить" and "Отмена" (10 minutes, once). The press sends `stop` once, and only while the same print (task id, name and start time, see step 5: a print from the printer screen, task id "0", is never confused with a reprint of its file) is still `PREPARE` (heating, levelling), `RUNNING` or `PAUSE`. Otherwise it says why and sends nothing.
- A restart in the middle of a start (during the upload or the 30 s watch) is reported at the next start of the service: the owner is asked to look at the printer, and the command is never sent again.

### Never exposed

- `resume` is sent only on the owner's Resume press and by the auto resume above, never by a tool or a client token.
- The printer writes, all over MQTT, each checked field by field before it leaves:
  - the start (`project_file`), only on the owner's press on "Стол чистый, печатать" (`prepare_print` and the Print button only ask),
  - `pause`: `pause_print` and the Pause button, only while `RUNNING`,
  - `resume`: the owner's Resume button and the auto resume above,
  - `stop`, only on the owner's press on "Да, остановить" (`request_stop` and the stop button only ask),
  - the bed target `M140 S<n>` as a `gcode_line`, the only one the link sends: `set_bed_temp`, only while the printer is idle and its state fresh. A bed left heating with no print is told every hour, with a button that turns it off,
  - the speed level `print_speed` with param `"1"`..`"4"`: `set_print_speed`, only while a print is `RUNNING` or `PAUSE` and the state fresh,
  - AMS drying start and stop (`ams_filament_drying`): `dry_ams` (idle printer only), `stop_drying` and the Mini App's drying buttons,
  - the AMS slot setting `ams_filament_setting`: `load_spool` and the Mini App's slot send, idle printer only.

  Beside them the link sends only the reads `get_version` and `pushall`. Files reach the printer's storage over FTPS: the start press and `upload_to_printer`, which starts nothing.
- Printer commands not reachable from any tool or button: any other G-code, axis moves, nozzle or chamber heating, AMS load or unload, HMS clearing, file deletion, LAN and Developer Mode settings.
- Tool results and Telegram texts carry file and job names only: no server paths, printer address, serial, access code or tokens. Confirmation ids stay out of the log, and the outbox dedupe keys carry a hash of them. `prepare_print` and `request_stop` return the id to the client, but it confirms nothing: presses come only from the service-notify add-in.

### Not yet checked on the printer

The live check with the owner present confirms:

- that the P2S reports the task id the service sent (otherwise every start ends as `unconfirmed`),
- that it answers `project_file` with a `SUCCESS` ack carrying `sequence_id "0"`, and accepts the plate md5 in lower case,
- the `pause` and `stop` payload shapes, and `stop` during `PREPARE`,
- TLS session reuse on the FTPS data socket, and the FTPS upload path form.

## Checks after deploy

```
systemctl status bambu-service
journalctl -u bambu-service -n 50 --no-pager
cat /sys/fs/cgroup/system.slice/bambu-service.service/memory.current
```

- Status is `active (running)`, the journal shows the MCP server listening on both addresses and no tracebacks.
- `memory.current` is under 120 MB (125829120 bytes). The hard limit is 200M.
- MCP call with the token. Keep it out of argv and history: the owner creates a mode-600 header file once, typing the token (`install -m 600 /dev/null /srv/bambu/.curl-auth`, then `nano` it to one line `Authorization: Bearer <CLIENT_TOKEN_ASSISTANT>`), and deletes it afterwards:

```
curl -s http://127.0.0.1:8765/mcp \
  -H @/srv/bambu/.curl-auth \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

It must list the bambu tools. Without the header the answer is 401.
