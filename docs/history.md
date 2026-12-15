# Project history and decisions

How the connector got where it is: the owner's decisions, deploy milestones and lessons, by date. Kept here
instead of in a session's memory so every session and every clone sees the same story. Current rules live in
`CLAUDE.md`, the design in `docs/superpowers/specs/`, open work in `docs/roadmap.md` and `docs/backlog.md`.

## Founding decisions (2026-11-22)

- Goal: Claude takes a CAD Workshop part to a print on the Bambu Lab P2S (AMS, spools without RFID).
- LAN-only mode with Developer Mode on the P2S: the full cycle without the Bambu Studio GUI. Bambu Handy and the
  cloud are lost, Telegram replaces them.
- Slicing runs on the owner's PC (woken over the LAN when needed), never on the home server (too little RAM).
- Owner only, not a shared MCP for other multiclaude assistants. Every print start, from Claude Code too, is
  confirmed by a Telegram button the owner presses. There is no `start_print` tool.
- Telegram notifications and buttons come from a generic multiclaude add-in (service-notify), built separately and
  later offered upstream.
- Phases: 0 spike, 1 monitor, 2 slicing, 3 print start.
- Spool inventory, owned build plates and price per kg are features of the connector. Cost includes electricity
  at the current tariff, kept with its history.
- Licence: MIT, like cad-workshop. Never commit Bambu Studio profiles or HMS tables (AGPL-3.0): generate them
  locally from the installed Studio. ha-bambulab (MIT) is the protocol reference, bambu-printer-mcp (GPL-2.0)
  documentation only.
- CAD Workshop's own rules (no network, no slicing) stay: the connector is a separate project fed by its
  `out/<name>.print.json` manifests.

## 2026-11

- **11-23** Phase 0 done (`docs/phase0-report.md`): P2S firmware 01.03.00.00, LAN-only + Developer Mode, a USB
  stick in the printer (FTPS needs it), TLS verified to Bambu's root, camera through PyAV, CLI slicing recipe.
  Phase 1 (monitor) built, rulings in `docs/phase1-notes.md`.
- **11-24** Phase 2 (slicing): slice-agent installed on the PC as a scheduled task (firewall rule for the server
  only, pinned Studio 02.08.02.61, Generic PLA/PETG/ABS/ASA @BBL P2S). bambu-service deployed to workshop
  (systemd unit, MemoryMax 150M). Slot choice (schema v7) deployed the same evening.
- **11-27** Phase 3 (print start behind a Telegram button) and the evaluation mode with full cost (goals,
  amortization, currency and country) built and deployed. PRs #1 to #4 merged into `main`.
  Lesson: rapid parallel or aborted ssh connections trip OpenSSH 10 PerSourcePenalties, keep server work in one
  connection.
- **11-28** Portable release (#5): printer profiles (`src/bambu_profiles`, P2S verified, A1 unverified), external
  spool slot, A1 camera, `bambu-printer-check`, the multiclaude add-in for other printers. service-notify offered
  upstream (korsicheg/multiclaude#6). Duplicate "print started" after a finished print fixed (#6). External
  contributor PRs #10 to #12 merged (A1 fixes, cloud-mode upload, plate-cooled message). The external spool was
  checked live and turned on (#14). P2S firmware 01.03 reports the external holder as `vir_slot` (id 255, PLA even
  when empty).
- **11-29** Print tab in the multiclaude Mini App (#15) and UX rework (#16 to #20). Spool inventory, AMS slot
  control and AMS drying (#21). Prints started elsewhere (#25): control key `l<12hex>` for task id "0", grams from
  the file on the USB stick. Toolpaths in 3D (#28). The owner dropped the live camera and the timelapse (Studio
  already saves the P2S timelapse on the PC).
  Lesson: `assistant relay deploy` is needed whenever `relay-public/*.js` changes, `install.sh` alone leaves the
  relay on the old tab.
  Lesson: `schtasks /end` on the slice-agent leaves the python child serving the old code on :11436. Find it with
  `Get-NetTCPConnection -LocalPort 11436`, stop it, then `schtasks /run`. Check: an unauthenticated GET of a new
  route answers 401, not 404.

## 2026-12

- **12-01** Filament knowledge base, stage 1 (#47): catalogue TOML, local SQLite layer (schema v19), spool tare,
  `weigh_spool` with drift. Design `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md` (whole
  SUNLU and ELEGOO catalogue, 0.4 nozzle first, the service owns the printer's K table, the owner's Studio presets
  are not imported wholesale).
- **12-02** The repo moves to a `dev` branch with changelog fragments in `changes/`. Workshop now runs `dev`.
  Stage 2 (calibrations, BMCP presets, Studio import and export, #51), stage 4 (drying defaults, daily reminder,
  low-stock notice, #52 and #55). Print tab v2 steps 1 to 4 (#56, #58, #62: Preact shell, «Склад», «Принтер»).
  First release `dev` -> `main` (#60 folded the fragments, #61 merge commit).
  Lesson: a `git archive` deploy leaves deleted files on the server, remove them by hand.
  Owner decisions for the tab: the feel of Bambu Handy in an own style, a layer-by-layer 3D growth synced to the
  live layer instead of video, read-only temperatures and fans, printer controls in the backlog.
- **12-03** Visual step (#63 to #65), toolpaths for foreign prints (#66, capped at 1.5M segments), preparation
  stages (#67). The tab logo is a private file on the server, served through the authenticated Telegram path,
  never in git or `relay-public`.
- **12-04** «Модели» in Preact (#68), «Склад» v3 (#70: one list, AMS spools first, spool card with sub-tabs),
  empty-plate check (#71, ROI fixed in #72).
  Lesson: a `print.js` rebuilt on Windows after a rebase can differ from CI's Linux build. Rebuild on Linux
  (Node 22) and copy back.
- **12-05** «Цены» (#74): shop and hotline links per catalogue line, a daily check, SSRF-guarded fetch, never
  bypass bot protection. The fit question is off by default (#75). Ready-3MF intake parsed mesh XML as a full
  tree twice and pushed the service into MemoryMax: streamed in #76 (147 -> 45 MB peak on the owner's file).
- **12-06** Print quality stages 0 and 1 (#73: scans, print passport, G-code linter, schema v23). Part compiler
  back end (#81, schema v24, `roles_default = false` until the owner turns roles on).
- **12-07** bambu-service runs with `MemorySwapMax=0` in a drop-in (MemoryMax 200M counts page cache, PyAV libs
  take about 100 MB). A 24 h sample showed anonymous memory flat at 83 to 88 MB across a 12.5 h print: no leak.
- **12-10** Owner decisions:
  - The service resumes a print by itself, at once, with a Telegram note afterwards, when a pause is neither the
    owner's (stage 16, own Pause button, G-code pauses 5 and 30) nor an emergency (runout, temperature, clog,
    first layer, spaghetti, cover, AMS lost). Unknown pause codes are not resumed. Start and stop still need the
    owner's press. Trigger: a power cut left a print paused for three and a half hours.
  - Copies of one part go through `COPIES = N` in cad-workshop (separate objects, so the printer can skip one),
    never laid out inside one model.
  - The P2S never reports `gcode_start_time`: print identity uses `task:` (our task id is the unix start second)
    or a `svc:` stamp (#93).
  - A print found IDLE after a service restart is asked about in Telegram (finished or interrupted), not refunded
    silently. The camera without a TLS check is an accepted, documented risk. The add-in setup has no default
    printer model. PLA values in cad-workshop's `printer.toml` are checked against Bambu's TDS V3.0 and change
    only after the owner's yes.
