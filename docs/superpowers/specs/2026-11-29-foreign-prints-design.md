# Prints started elsewhere: stop, grams and cost, mid-print progress

Date 2026-11-29. Intent decided by the owner ("Делаем всё"). Safety rules of
`2026-11-22-bambu-mcp-design.md` sections 9 and 16 hold unchanged: no client token can start, resume
or stop a print, and a stop is sent only on the owner's press of "Да, остановить" on a confirmation
the service sent.

## What the live data says (read-only look at the journal, 2026-11-29)

- Prints from Bambu Studio in LAN mode report a short numeric `task_id` (`3`, `1878`, `5693`, `7080`).
  `_control_task` accepts them, so since `4c93a51` their STARTED message already carries Pause and
  "Остановить…" (`sent_refs` has `control:5693`, `control:7080`). The Print tab's "Стоп…" calls
  `/v1/request-stop`, which asks for the current print whatever started it.
- The gap is a print whose `task_id` is `"0"`, empty or not digits. The printer reports `"0"` for
  prints without a task of their own (the printer screen is the likely source). Such a print gets no
  buttons at all, and the tab cannot resume it.
- `_own_tasks` and `stop_ask_buttons` are left over from before `4c93a51` and are dead code.
- External rows get a spool from the slot in use but `grams: null`, so no plastic cost and no
  deduction.

## 1. Stop for any print

- A print's **control key** is its `task_id` when `_control_task` accepts it, else a local key
  `l` + 12 hex characters of SHA-256 over (name, gcode start, the time the service first saw the
  start). The local key is kept in `meta` (`control_local`) with the print's identity, so a restart
  keeps the buttons working. A second print of the same file gets a new key, so an old message's
  button never reaches a later print: a press whose key is not the current print's key is refused
  ("this print is over"), as today.
- Button ids use the key: `pause:<key>`, `resume:<key>`, `stop:ask:<key>`, `snap:<key>`. Ids
  are checked against `[0-9]{1,19}|l[0-9a-f]{12}`.
- `stop:ask:<key>` still only *asks*: it queues the same stop confirmation as `request_stop`, bound
  to the print's (task id, name). Nothing else changes in the stop path.
- `app_api` shows the control message of the current print by its key, so the tab can resume a
  print started on the printer screen too.
- Dead code removed: `_own_tasks`, `stop_ask_buttons`.

## 2. Grams and cost for prints started elsewhere

Bambu Studio uploads the sliced `.gcode.3mf` to the printer's USB stick over FTPS and starts it
from there, and a print from the printer screen runs a file on the stick too. The printer reports
no weight. So the grams come from that file's `Metadata/slice_info.config`, the same parser our own
prints use (`slice_agent.output.read_output`).

- On STARTED of a print not matched to a job, the service starts one background lookup: list the
  stick's root, pick the `.3mf` whose name without `.gcode.3mf`/`.3mf` equals the print's
  `subtask_name` (case-insensitive), or the basename of `gcode_file` when that is a `.3mf`. Over
  256 MB or not exactly one candidate: no guess. Download to `data/foreign/`, read the plate the
  printer reports (`plate`, default 1), delete the copy. One lookup at a time, shared FTPS lock with
  uploads, every error text free of the access code and serial.
- The result goes on the row: `plan_g` (the plate's grams) and `plan_note` (why there are none:
  `no_usb`, `no_file`, `ftps_failed`, `unreadable`, `no_plate`, `multi_filament`, `too_big`).
- Booking, when both the plan and the end are known (whichever comes last): finished takes
  `plan_g`, failed or cancelled takes `plan_g x percent / 100` (the share printed, the rule job
  prints already follow), no percent books nothing. The grams go to the row's spool (the spool
  mapped to the slot in use, as the journal records today) through `rebook_grams`, which deducts
  them and prices the plastic like our own prints. No spool: grams recorded, and the existing spool
  question deducts them on the owner's answer.
- A plate with more than one filament: the row keeps one spool, so the service does not split it.
  It records `multi_filament` and deducts nothing. Splitting by the report's `mapping` is a later
  change.
- History says it: the finished message, `print_history` and the tab's history carry the note
  ("граммы неизвестны: файла нет на флешке принтера") instead of an empty field.

## 3. Mid-print progress in Telegram

- New event `halfway`: the percent crosses 50 while RUNNING, once per print (dedupe key).
- **On by default**, one message per print, with a camera frame, skipped when less than 15 minutes
  are left at 50% (a short print's "finished" comes soon anyway). Why on: the owner leaves long
  prints alone, and a mid-print frame is the cheapest way to catch spaghetti or a detached part
  hours before the end. One message per print is little noise. `config.toml`: `halfway_message =
  false` turns it off, `halfway_min_left` changes the 15 minutes.
- "📷 Снимок сейчас" (`snap:<key>`): on the first-layer and halfway messages with `once = false`
  (the button stays, each tap is one press, buttons expire after 24 h), and as a second row of the
  STARTED control message (that message keeps `once = true`; after a snapshot press the service
  puts its buttons back, as it does after Pause). A press queues one frame with the print's name
  and percent, at most one a minute (the existing `send_snapshot` limit).
- The outbox gets a `keep_buttons` column so a message can go out with `once = false`.

## Known limits

- Two prints of the same file from the printer screen, both with task id `"0"` and no start time,
  have the same identity. The service already announces only the first of them (the STARTED dedupe
  key, older than this change), so the second shares its control key too. The stop still asks first
  and names the file.
- Bambu Studio names the file on the stick after the print, which the picker relies on. If a live
  print shows `no_file`, the picker needs the real name pattern (live check step 1.8).

## Not in scope

Splitting multi-filament prints across spools, prints started from the cloud (LAN-only mode has no
cloud), a progress message at other percentages.
