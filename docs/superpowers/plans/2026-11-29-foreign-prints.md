# Plan: prints started elsewhere (design `specs/2026-11-29-foreign-prints-design.md`)

TDD, one task at a time, full suite after each.

1. **Store**: migration 16, `prints.plan_g`, `prints.plan_note`, `prints.end_percent`, `outbox.keep_buttons`.
   `set_print_fields` accepts the new fields, `PrintRow`/`OutboxRow` carry them, `outbox_add(keep_buttons=)`.
2. **Notify**: `send(..., once=True)` sends `once` to the add-in. `send_next` passes `once=not row.keep_buttons`.
3. **Control key** (service): `print_key(state)`, local key in `meta`, button regexes take
   `[0-9]{1,19}|l[0-9a-f]{12}`, `_control_refusal`, `_put_control`, `_sync_control`, `_on_stop_ask`,
   STARTED buttons for every print with a job. `app_api._pending` by key. Remove `_own_tasks`, `stop_ask_buttons`.
4. **FTPS read**: `ftps.list_names` and `ftps.download` (size cap), sharing connect/login with `upload`.
5. **Foreign grams**: `foreign.py` picks the file and reads the plate's grams per filament.
   Service runs it on STARTED of an external row, `Journal.set_plan` and `Journal.book_plan` book it
   when plan and end are both known. `_close` records `end_percent`.
6. **History**: note in the finished message, `print_history`, the tab's history entry.
7. **Halfway**: `EventKind.HALFWAY` in the detector, text in `render_event`, settings
   `halfway_message` and `halfway_min_left`, the service's send rule.
8. **Snapshot button**: `snap:<key>` on first-layer and halfway (`keep_buttons`, 24 h) and on the
   STARTED control message, press handler, caption with name and percent.
9. Docs: owner's live-check list `docs/foreign-prints-check.md`, rules for the assistant if tools change.
