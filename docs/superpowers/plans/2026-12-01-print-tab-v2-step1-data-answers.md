# Print tab v2, step 1: data answers for tab requests (multiclaude) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Mini App tab module can get JSON back from its add-in as the answer to `api.request`,
and several tab requests of one person can run at once.

**Architecture:** `chat_tab_action` may return `{"text", "data"}`. The chat add-in in the router
carries `data` in the `assist_result` event, which may be up to `REPLY_MAX` 256 KB in the router and
in the relay worker. The page's `api.request` resolves to `{text, data}`. The one-at-a-time lock stays
for `assist` and becomes a cap of 4 for `tab_action`.

**Tech Stack:** Python (router, stdlib), Cloudflare Worker + Durable Object (relay, JS), browser ES
modules (relay page), pytest, `node --test` / the relay's own test runner.

**Spec:** bambu-mcp repo, `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`, Design 1.
This plan runs in the **multiclaude** repo (`E:\Projects\multiclaude`, branch from its default
branch, check `git remote show origin`).

## Global Constraints

- Existing add-ins that return only `{text}` or `{error}` behave exactly as before.
- `REPLY_MAX = 256 * 1024` bytes of the whole `assist_result` event JSON, the same constant value
  in `lib/multiclaude/addons/chat/` and `relay/src/chat.js`.
- An over-cap answer never arrives cut: the add-in's answer becomes `{"error": "answer too large"}`
  and the router logs it (add-in and action names only, never the data).
- `TAB_ACTIONS_MAX = 4` concurrent `tab_action` per person. `assist` keeps one at a time.
- Backfill (a page opening later) never hands old `data` to a tab: the router's backfill and the
  relay's stored events drop `data` from `assist_result` older than the current page session, or
  simply never store `data` (implementer picks the one the code makes simple, test pins it).
- No change to `addon_state` (64 KB) or to any other event kind.

## Review Focus

1. An add-in returns `data` that is not JSON-serialisable (a set): `{"error"}` and a log line, the
   router does not crash.
2. Five quick requests from one tab: four run, the fifth gets "too many requests" and the counter
   is released when each finishes, also when the add-in raises.
3. An old relay page (cached) receiving an event with `data`: it ignores the field.
4. `data` of exactly `REPLY_MAX` minus a byte passes in the router and in the relay (same counting:
   UTF-8 bytes of the JSON as each side serialises it).
5. `text` missing but `data` present: the answer is still a success (`text` defaults to "ok").

---

### Task 1.1: router side — data in the answer, concurrency cap

**Files:**
- Modify: `lib/multiclaude/addons/chat/__init__.py` (`to_assist.answer`, `_assisting` handling, docstring of `chat_tab_action`)
- Modify: `lib/multiclaude/addons/chat/events.py` (`fit`: `assist_result` with `data` measured against `REPLY_MAX`, never cut)
- Test: `tests/addons/test_chat.py`

**Interfaces:**
- Produces: `assist_result` event `{"kind", "client_id", "action", "field", "text", "data"?}` or with `"error"`.
- Produces: `REPLY_MAX`, `TAB_ACTIONS_MAX` constants in `chat/__init__.py`.

- [ ] **Step 1: Failing tests** (extend the fake add-in at test_chat.py:727): an answer
  `{"text": "ok", "data": {"a": [1, 2]}}` arrives as an `assist_result` with that `data`; an answer
  `{"data": {...}}` gets `text` "ok"; a 300 KB `data` gives `{"error": "answer too large"}`; a `set`
  in data gives an error; four slow `tab_action`s run at once, a fifth is refused with "too many
  requests"; an `assist` during a running `assist` is still refused "one at a time"; the counter
  drops after an add-in exception.
- [ ] **Step 2: Run** `uv run pytest tests/addons/test_chat.py -q`, expect FAIL.
- [ ] **Step 3: Implement.** `_assisting` becomes a per-person count for `tab_action` and the old set
  for `assist`.
- [ ] **Step 4: Run**, expect PASS, full `uv run pytest -q` green.
- [ ] **Step 5: Commit** `feat(chat): data answers and concurrent tab requests`

### Task 1.2: relay worker and page

**Files:**
- Modify: `relay/src/chat.js` (`fitted`/`cut`: an `assist_result` uses `REPLY_MAX`, never cut, null when over)
- Modify: `relay/public/app/chat.js` (`api.request` resolves `{text, data}`, the comment says so; `assisted` passes `data` through)
- Test: `relay/test/chat.test.js`, `relay/test/chatfeed.test.js` (or wherever `conversation.assists` is filled)

**Interfaces:**
- Consumes: the event shape of Task 1.1.
- Produces: `api.request(id, values) -> Promise<{text?: string, error?: string, data?: unknown}>`.

- [ ] **Step 1: Failing tests**: `fitted` keeps a 200 KB `assist_result` whole and drops a 300 KB one
  with a warning; an `addon_state` and a 20 KB `model_message` behave as before; the page's assist
  map keeps `data` from the event.
- [ ] **Step 2: Run** the relay tests as the repo runs them (see `relay/package.json`), expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run**, expect PASS.
- [ ] **Step 5: Commit** `feat(relay): carry data answers to tab modules`, plus a changelog entry the way
  multiclaude records changes, and the add-in docs (chat README / hook docstring) naming `data`,
  `REPLY_MAX` and the concurrency cap.

Deploy (owner's word): restart the router, `assistant relay deploy`. Nothing changes for the bambu tab
until step 2 uses `data`.
