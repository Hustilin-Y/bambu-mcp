# Roadmap

What is planned next and in which order, with where each piece is specified. Update the status in
the same PR that changes it. Open checks and deferred minors stay in `docs/backlog.md`.

Status: **done** (merged and deployed), **planned** (spec and plan in git), **spec** (spec only),
**idea** (agreed direction, no spec yet).

## Filament knowledge base

Spec: `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md`.

| Stage | What | Status | Plan |
|---|---|---|---|
| 1 | Catalogue, tare, weighing, drift | done | `plans/2026-12-01-filament-kb-stage1.md` |
| 2 | Calibrations, overrides, presets, Studio import/export | done (PR #51) | `plans/2026-12-02-filament-kb-stage2.md` |
| 3 | K on the printer (spike first: MQTT calibration table on P2S) | spike part A done, part B is the owner's live probe (`spike/k_probe.py`) | `docs/k-on-printer-spike.md` |
| 4 | Drying, tips, low stock | done (PR #52) | `plans/2026-12-02-filament-kb-stage4.md` |
| 5A | Calibration models in cad-workshop (temp tower, retraction, manifest block) | done, cad-workshop PR #62, released to main 2026-12-06 (#65) | `plans/2026-12-01-filament-kb-stage5a-cad-models.md` |
| 5B | Calibration runs in bambu-mcp (builds, per-layer M104, runs, spool guard, tools) | done (PR #84, deployed), never run yet: the check goes with the first temperature tower (owner check: `docs/filament-kb-stage5-check.md`) | `plans/2026-12-01-filament-kb-stage5b-calibration-runs.md` |

## Print tab v2 (Mini App)

Spec: `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md`.

| Step | What | Repo | Status |
|---|---|---|---|
| 1 | Data answers for tab requests (`{text, data}`, up to 4 concurrent) | multiclaude | done (deployed), `plans/2026-12-01-print-tab-v2-step1-data-answers.md` |
| 2 | Thin router (`view`), Preact shell, «Склад» ported at parity | bambu-mcp | done (PR #56, deployed), `plans/2026-12-01-print-tab-v2-step2-shell-and-stock.md` |
| 3 | KB in «Склад»: link to line, «Печатать будет так», badges, line summary and weighings | bambu-mcp | done (PR #58, deployed), `plans/2026-12-01-print-tab-v2-step3-kb-in-stock.md` |
| 4 | Port «Принтер» (status, slots, picker, drying cards, jobs, history, job/model detail with 3D) to the shell | bambu-mcp | done (PR #62, deployed), `plans/2026-12-02-print-tab-v2-step4-printer.md`, check `docs/print-tab-v2-step4-check.md` |
| V | Visual: the approved v3 look (tokens from Telegram's theme, header with the private logo, status card with a 3D stage of the running job, read-only telemetry tiles, spool circles with a slot sheet, large job card), PRs: data, look, stage, prints started elsewhere, preparation and print head | bambu-mcp | done (#63 to #67, deployed 2026-12-03), accepted by daily use 2026-12-07, `plans/2026-12-03-print-tab-visual.md` |
| 5 | Port the «Модели» grid to the shell, models leave the pushed state | bambu-mcp | done (PR #68, deployed), accepted by daily use 2026-12-07, `plans/2026-12-03-print-tab-v2-step5-models.md`, check `docs/print-tab-v2-step5-check.md` |
| S | «Склад» in the v3 look: one list with sort, spool card with sub-tabs, bottom sheets, dark text on accent buttons | bambu-mcp | done (PR #70, deployed), accepted by daily use 2026-12-07, `plans/2026-12-04-print-tab-stock-v3.md`, check `docs/print-tab-stock-v3-check.md` |
| Скан ярлыка | A photo of the spool's label goes to Claude vision: brand, material, colour, weight, batch, date and EAN. The EAN becomes a key to the KB line. Telegram's built-in scanner reads QR only | bambu-mcp | idea |
| Цены | Shop and hotline.ua product links per KB line and colour, a daily fetch on workshop reading schema.org `Offer` / `AggregateOffer`, `product:price:*` meta or microdata (hotline's per-shop list), price history, «Цены» in the spool card and a «−N %» badge in the list, optional Telegram drop notes (off). Bot protection is never bypassed: a manual price. The purchase price stays the basis of print cost | bambu-mcp | done (PR #74, deployed), check deferred until after the first orders (no links yet), `plans/2026-12-05-prices.md`, check `docs/prices-check.md` |
| 6 | Stage 5 runs in the tab: run list, pick the winner by button | bambu-mcp | idea, after KB 5B and tab step 3 |
| 7 | Calibration history per line in the tab (read-only) | bambu-mcp | done (PR #79, deployed), empty until the first calibration is stored (spool card «Печать», view `calibrations`) |

## Print safety

| Step | What | Repo | Status |
|---|---|---|---|
| P | Empty-plate check before a start: a reference frame per plate type, the verdict in the Telegram question, the tab's sheet and `prepare_print` (advisory, the press still starts) | bambu-mcp | done (PR #71, ROI fix #72, deployed), not accepted: 7 of 11 checks in five days were `unsure (light_off)`, `plans/2026-12-04-plate-check.md`, check `docs/plate-check-check.md` |
| P1 | Plate check fixes: turn the chamber light on before the frame, and stop a scratched plate from reading as occupied | bambu-mcp | deferred to the end of the order readiness plan (owner, 2026-12-07) |
| P2 | A local vision model for the plate check, only if the frame compare gives too many false alarms | bambu-mcp | idea (owner, 2026-12-04) |

## Print quality

Spec: `docs/superpowers/specs/2026-12-04-print-quality-program-design.md`.

| Stage | What | Status | Plan |
|---|---|---|---|
| 0 | Physical setup (slab, table, vibration calibration, dry PETG, plate wash) and the "before" baseline print | planned, calibration step B3 | `plans/2026-12-04-print-quality-stage0-1-spike.md`, check `docs/print-quality-stage0-check.md` |
| 1 | Measure: reference coupons, scan intake, banding analysis, print passport, linter v1, baseline | done (PR #73, deployed), no scan yet: the check goes with calibration step B3 | `plans/2026-12-04-print-quality-stage0-1-spike.md`, check `docs/print-quality-stage1-check.md` |
| Spike | Hand-made 3MF of the seam coupon sliced through our CLI: does it honour seam paint, modifiers and per-object settings | planned | `plans/2026-12-04-print-quality-stage0-1-spike.md` |
| 2 | Material: link every active spool to a KB line, K on the printer, flow and max volumetric speed, fits, drying warning | done (PRs #86 and #85, deployed), check with calibration step B2 (three spools still unlinked) | `plans/2026-12-06-print-quality-stage2-material.md`, check `docs/print-quality-stage2-check.md` |
| 3 | Part compiler (cad-workshop front end, then bambu-mcp back end) | done (cad-workshop #64, bambu-mcp #81 and #82, deployed), used by 1 job of 62: acceptance deferred to the order pilot | none |
| 4 | Linter v2, start flags, plate care | spec | none yet |
| 5 | Feedback | spec | none yet |

## Orders

| Step | What | Repo | Status |
|---|---|---|---|
| F | Ask the fit question again, but only after a print whose part has fits (a press, slide, thread, snap, bayonet or magnet fit in its manifest or role map). PR #75 turned it off for every print, and since then 4 of 65 prints have a fit answer | bambu-mcp | planned (owner, 2026-12-07), block C of the order readiness plan |

## Order

1. KB stage 5A, then 5B (from 2026-12-05).
2. Print tab v2 steps 1, 2, 3 (can run beside stage 5: different files, except `service.py`
   and `mcp_server.py`, so not two writers at once).
3. Tab step V (visual) before step 5, then steps 5 to 7 and KB stage 3 as the owner picks.
4. Print quality: stage 0 (owner) and stage 1 beside KB 5A/5B, then the spike, then stages 2 to 5 as their plans appear. `slice_agent/runner.py`, `evaluation.py`, `proposal.py`, `service.py` and `mcp_server.py` are shared with work in flight, one writer at a time.
5. From 2026-12-07 until the first paid orders: the "Order readiness" plan in cad-workshop
   (`docs/superpowers/plans/2026-11-28-feature-roadmap.md`) sets the order, new features wait.
