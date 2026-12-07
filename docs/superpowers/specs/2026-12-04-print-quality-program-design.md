# Print quality program: measure, material, part compiler, G-code lint, feedback

Date 2026-12-04. Intent decided by the owner in Claude Code (brainstorm 2026-12-04). Spans two repos:
cad-workshop (the part side) and bambu-mcp (the printer side). Safety rules of
`2026-11-22-bambu-mcp-design.md` sections 9 and 16 hold unchanged: nothing here starts, resumes or
stops a print, every print still starts on the owner's Telegram press.

This is a program document: it fixes what we want, the order and the boundaries. Each stage gets its
own plan (and, where marked, a spike first) in `docs/superpowers/plans/`.

Amended 2026-12-06 (owner): colour and filament effect added to stage 2 and stage 5.

## Why

The owner wants better parts, both in look and in dimensional accuracy, printing without wasted time
or plastic, and seams that cannot be seen. Not by tuning someone else's settings harder, but by
building something existing slicers cannot do (owner: "создать что-то новое, лучше существующего").

The idea that makes that possible: the owner's parts are code. cad-workshop knows what each face is
for (visible, mating, threaded, hidden, on the bed). A slicer only ever sees triangles. If the part
carries its intent to the printer side, the printer side can place the seam where nobody looks, put
extra walls only where screws go, slow down only on visible faces, and pick the plate for the face
that touches it.

A symptom the owner reported: layer lines clearly visible on side walls ("съезды на боковых стенках,
видно слои"). The owner suspects the furniture table vibrating with the printer. We cannot say which
cause it is until we can measure it, so measuring comes first.

## Where we are (facts found 2026-12-04)

- **Slicing** (`slice_agent/runner.py`): Bambu Studio CLI 02.08.02.61, `--orient 0`, global overrides
  only (layer height, walls, shells, infill, outer wall speed, `seam_position` of 4 values, ironing,
  supports, brim). Nothing per region.
- **Filament presets**: a spool linked to a KB line already slices with the BMCP preset from
  `filament_resolve.py` (base < catalogue < line < colour < batch < spool). Calibrations are mostly
  empty, so in practice that is the Generic base plus catalogue values. Spools 3, 9 and 10 are not
  linked to a line (spool 10, grey ELEGOO PLA, printed every recent job): they slice on Generic.
- **Drying**: PETG spools 1 (Elegoo white) and 2 (SUNLU blue) have never been dried.
- **Evaluation** (`evaluation.py`): goals are grids of global settings. Its own comment says ironing
  pays only on flat tops, "which the manifest does not describe".
- **Start flags** (`bambu_profiles/p2s.toml`): the same on every print: `bed_leveling = true`,
  `auto_bed_leveling = 2`, `flow_cali = false`, `vibration_cali = false`, `layer_inspect = true`.
- **Toolpaths**: `slice_agent/toolpath.py` already parses G-code into segments for the 3D view.
- **cad-workshop export** (`cadlib/export.py`): `shape_to_mesh` tessellates through a temporary STL,
  which loses which triangle came from which B-rep face. `write_3mf` writes core 3MF only, on
  purpose (Studio rejects a foreign production-extension config).
- **cad-workshop knowledge**: the owner has fed it FDM books and papers.
  `.claude/skills/cad/references/design-knowledge.md` already holds the rules (hole compensation,
  material shrink, elephant's foot, inserts). `printer.toml` holds clearances per material, the fit
  coupons measure them. What is missing is not knowledge but **automatic application**: today the
  rules reach a part only when the agent writing `model.py` remembers them.
- **cadlib/orient.py** ranks bed faces by supports only. **cadlib/checks.py** checks printability,
  not surface quality.
- **Studio settings that exist** in the installed profiles: `seam_slope_type` (scarf seam),
  `outer_wall_acceleration`, `xy_hole_compensation`, `xy_contour_compensation`,
  `elefant_foot_compensation`, `slow_down_for_layer_cooling`, `only_one_wall_top`,
  `adaptive_layer_height`, `fuzzy_skin`, `ironing_type`. Whether the CLI accepts each as an override
  is unverified.
- **Prior decisions this document respects** (filament KB spec, stage 5): the CAD repo stays
  slicer-agnostic; per-object/part settings carry process keys only (temperature, flow, K and
  retraction are per filament); Studio's flow wizard is not reimplemented; the printer calibrates K
  itself (KB stage 3); fit values are kept per material, and `printer.toml` changes only on the
  owner's word.

## Goals

1. **Measure quality objectively** before and after every change, so an improvement is a number,
   not an impression.
2. **Material right first**: every spool prints with its own calibrated preset, K and flow limit.
3. **Part compiler**: the part's intent (face roles) travels from CAD to the slicer and turns into
   per-region settings, seam placement and geometry rules applied automatically.
4. **Hidden seams** on visible faces: seam painted into hidden zones or a designed seam channel,
   scarf seam where it must be on a visible face.
5. **Less waste**: heavy settings only where a role needs them, small parts not ruined by cooling
   slowdowns, no needless calibration minutes at print start.
6. **Reproducibility**: every print can be explained later from its passport.
7. **Feedback**: what the owner measures and rates after a print flows back into presets and choices.

## Non-goals

- Our own slicing engine, a Studio fork, or patching Studio.
- Printer firmware (closed, signed; no custom firmware exists for the P2S).
- Non-planar printing.
- Rewriting G-code after the slicer (see the G-code section below for the narrow exception).
- Reimplementing Studio's calibration wizards (flow, max volumetric speed): the owner runs them in
  Studio, the values land in the KB as calibrations.
- Scheduling prints around power outages: the owner has a battery.

## Anti-goals (a failure even if it works)

- A compiled 3MF that no longer opens cleanly in the Studio GUI (the owner must always be able to
  look at what will print).
- Silent changes: a role, a rule or a setting applied without the slice summary saying so.
- Breaking what the service reads from the sliced file: grams, time, layers, toolpaths, cost.
- Making plain parts worse: a part with no roles and no hints must print at least as well as today.
- Slower prints with no measured gain.

## Approaches considered

**Program direction.** (A) calibration only, (B) smart 3MF / part compiler, (C) seam hiding alone,
(D) feedback loop alone. Owner chose **B as the core**, with the minimum of A it depends on, C as
B's first visible result, D later. Rejected: own slicer engine, firmware, non-planar, G-code
post-processing (fragile across Studio versions, blind to geometry, breaks the markers the service
reads).

**Face roles.** (1) manual in `model.py`: precise, but work on every part and nothing for old parts
or STL remixes. (2) automatic from geometry: works on everything, sometimes wrong. (3) **automatic
with manual override** (owner's choice): rules guess, `model.py` corrects where it matters.

**Where Bambu specifics live** (builder's call, follows the KB decision "CAD repo stays
slicer-agnostic"). cad-workshop is the compiler's front end: it emits geometry plus a neutral role
map. bambu-mcp's slice-agent is the back end: it turns roles into Bambu 3MF features (seam paint,
modifier parts, per-object settings) in its own work copy before calling the CLI, the way KB
stage 5 passes per-layer G-code (a `--load-custom-gcodes` file). Geometry rules (chamfers, teardrop holes, fit
sizes) are geometry, so they stay in cad-workshop.

**G-code.** Read, never rewrite. Reading gives a linter (stage 1 and 4). Inserts the slicer
understands (per-layer pauses, filament changes) go through the 3MF. Targeted post-processing is
reconsidered only if the linter shows a defect no Studio setting can fix.

## Design

### Stage 0. Physical setup (owner, no code)

A check list in Russian (`docs/print-quality-stage0-check.md`): heavy slab (paving or concrete tile)
under the printer, soft feet under the slab and not under the printer if used at all, table against
the wall or fixed to it, the glass-of-water test, printer vibration calibration rerun on the final
surface, dry PETG spools 1 and 2, wash the plate. Stage 1's baseline is printed after stage 0, so
the numbers do not mix setup and software.

### Stage 1. Measure

1. **Reference coupons** (cad-workshop, `calibration/quality/`): a wall coupon (box and cylinder,
   tall enough for banding to show, embossed scale ticks every 5 mm for photos), a seam coupon
   (cylinder and rounded box), a small-part coupon (small cross-section, prone to cooling
   slowdown). Holes and fits reuse the existing coupons. Each is a normal part with a manifest.
2. **Scan intake**: the owner sends a flatbed scan (preferred) or a phone photo with side light to
   the assistant in Telegram, or a file path in Claude Code. The service stores it against the
   print's journal entry.
3. **Banding analysis**: brightness profile along Z over the wall, scaled by scanner DPI or the
   coupon's ticks, spectrum (FFT). Report: peak at the layer height (normal), peaks every N layers
   (mechanics: Z axis or table), broadband noise (extrusion: moisture, flow, K). One number, the
   banding index, for before/after comparison. Where it runs (workshop or PC) is the builder's call
   within workshop's memory budget.
4. **Print passport**: per print, stored with the journal row: model commit (manifest has it),
   Studio version, process and filament preset names with a hash of the resolved values, spool,
   K used, start flags, firmware version when the printer reports it, scans attached later.
5. **Linter v1** (read-only, on the PC after slicing, from `toolpath.py`'s parse): outer wall speed
   changing between layers, layers slowed for cooling (share and heights), extrusion above the
   filament's max volumetric speed, travel over top surfaces. Warnings go into the slice summary.
6. **Baseline**: the wall coupon printed and scanned twice, before and after stage 0 (builder
   check Q3, builder's call), so the physical setup's effect is a number of its own. The full
   coupon set after stage 0 is the baseline every later stage is compared with. Numbers in
   `docs/print-quality-baseline.md`.

**Planning depth** (builder check Q4, builder's call): the first plan covers stages 0 and 1 and the
stage 3 spike in detail. Stages 2 to 5 get their plans after the spike, since what the CLI accepts
decides their shape.

### Stage 2. Material

- **Link every active spool** to a KB line (3, 9, 10 today) so none slices on bare Generic.
- **K on the printer**: KB stage 3 as specified there (spike first).
- **Flow ratio and max volumetric speed**: owner runs Studio's wizards per line, values recorded as
  KB calibrations (the store path exists). A small Russian guide in the repo.
- **Fits**: KB stage 5's fit table per material (owner's decision: material level is enough). The
  compiler reads fit values from `printer.toml` as today. Once stage 3 ships, fit coupons are
  compiled with roles like any part (builder check, builder's call): extra walls around `mating`
  faces change the hole, so fits must be measured under the same settings real parts get. KB
  stage 5's pinned process still holds, roles apply on top of it.
- **Drying warning**: the proposal warns when a hygroscopic spool's `last_dried_on` is empty or older
  than its line's interval.
- **Colour and effect** (owner, 2026-12-06). The colour hex says nothing reliable about additives:
  the same colour is made with different pigments and loadings by different vendors, so the
  service never infers additives or strength from it. What changes a part's strength is the
  filament's **effect**, which is stated by the vendor and goes into the KB as data:
  - A KB field `effect` on a line, overridable per colour: one of `plain`, `natural`
    (unpigmented or translucent), `silk`, `matte`, `metallic`, `glitter`, `wood`, `marble`, `glow`,
    `cf`. Source: the line's name and TDS, entered explicitly, never guessed from the hex.
  - Each effect carries a default layer-strength factor (share of the line's `plain` strength
    across layers, `natural` and `plain` = 1.0, lower for `silk`, `matte`, filled and particle
    effects; values are the builder's call, marked as estimates) and an `abrasive` flag
    (`glow`, `cf`, `metallic`, `glitter`, `wood`: hardened nozzle, never 0.2).
  - The proposal uses them: the «Прочно» goal and a part with `LOADS` warn when the chosen spool's
    factor is low and name a stronger owned spool; an abrasive spool on a nozzle the printer profile does not mark hardened, or a
    0.2 nozzle is refused with a reason. Never silent, the owner can still choose it.
  - The hex itself is used only for appearance: seam visibility (glossy and silk show a seam more,
    which feeds role-aware settings in stage 3), plate suggestion, and a heat note for dark PLA on
    a part meant for outdoors.
  - Temperature, flow and K per colour stay measured, not derived: the existing `colour` scope of
    KB calibrations (`filament_resolve`: line < colour < batch < spool) already holds them.

KB stages 5A and 5B (from 2026-12-05) are part of this stage as already planned; this program adds
no tests to them.

### Stage 3. Part compiler

cad-workshop (front end):

1. **Per-face tessellation**: each B-rep face tessellated on its own, triangles ordered by face, the
   face index kept. Same precision as today. STL-sourced meshes (remixes) get regions instead of
   faces, by normal and connectivity.
2. **Roles**: `bed`, `mating` (with fit class: press, slide, free), `thread`, `cosmetic`, `hidden`,
   `seam` (a designed seam channel). Auto rules: the face on the bed after orientation is `bed`;
   holes and bosses made by `cadlib` fastener, insert, bearing and thread helpers are `mating` or
   `thread`; faces not visible from outside (pockets, inner faces) are `hidden`; every other outer
   face is `cosmetic`. Overrides in `model.py`: an API to set a role on selected faces (exact API is
   the builder's call). The build report lists roles by area.
3. **Role map output**: a neutral sidecar next to the 3MF (triangle ranges per role, plus optional
   zone volumes such as "reinforce around this hole"), referenced from the print manifest. The 3MF
   itself stays core 3MF.
4. **Geometry rules, applied automatically** (each can be switched off per part, the report names
   what was applied): bottom-edge chamfer on `bed` edges against elephant's foot (not on `mating`
   faces without the owner's say), teardrop shape for horizontal holes, a sacrificial bridging layer
   for upside-down counterbores, chamfer instead of fillet on overhanging edges.
   **Fits stay where they are** (builder check Q2, builder's call): the `cadlib` helpers keep adding
   clearance from `printer.toml` as today and only tag the faces they make with `mating` and the
   fit class. The compiler never offsets a `mating` face itself, so nothing is compensated twice
   and existing parts need no rework.
5. **Seam channel**: a `cadlib` feature that cuts a small vertical inner corner or groove and marks
   it `seam`.
6. **Orientation** (`orient.py`): the score adds cosmetic faces kept off the bed, a hidden or `seam`
   zone reachable on every layer, and a load direction hint when the part gives one.
7. **Quality checks** (`checks.py`): small layer area (cooling slowdown risk), tall thin walls.

bambu-mcp (back end, slice-agent work copy):

8. **Roles to Bambu**: `seam` and `hidden` triangles get seam paint (enforce), `cosmetic` gets seam
   block where a seam zone exists; zone volumes become modifier parts with process overrides (more
   walls around `mating` and `thread`); per-object settings for `cosmetic`-heavy parts: lower outer
   wall speed and acceleration, inner-then-outer wall order, scarf seam when no hidden zone exists,
   ironing only when a flat top is `cosmetic`.
9. **No clobbering**: a global override never silently replaces a per-object one. The readymade
   path (`readymade.clean_3mf`) keeps stripping foreign paint as today: roles apply to cad-workshop
   parts only.
10. **Small parts**: when the linter finds cooling slowdown on a large share of layers, the proposal
    offers copies on the plate or a sacrificial tower placed by the slice-agent. Owner's choice per
    job, never silent.
11. **Plate by role**: a `cosmetic` bed face suggests the matching plate from the owned plates.
12. **Goal and roles** (owner's decision 2026-12-04, builder check Q1): roles decide **where**
    settings apply, the print goal decides **how strongly**. Precedence: a setting the owner gives
    explicitly > the goal > role defaults.
    - «Быстро» (`speed`): only what costs no time: seam into a `hidden` or `seam` zone, extra walls
      around `mating` and `thread`. No slowdown on `cosmetic` faces.
    - «Обычно» (`balanced`): the above plus lower outer wall acceleration on `cosmetic` faces and
      scarf seam where no hidden zone exists.
    - «Красиво» (`quality`): everything, including lower outer wall speed and ironing on a
      `cosmetic` flat top.
    - «Прочно», «Подгонка» and the other goals keep their own wall and fit logic, seam placement
      by roles applies to all of them (it is free).
    Evaluation becomes role-aware on these terms. The registry gains `outer_wall_acceleration` and
    `seam_slope_type` (after the spike confirms the CLI takes them).
13. **Summary**: the Telegram and Claude Code slice summary says what the compiler did ("шов в
    канале, 4 стенки у отверстий, фаска по низу").

### Stage 4. Linter v2, start flags, plate care

- Linter checks the seam landed where painted (seam points against the role map).
- Start flags per print: bed leveling skipped when the same plate printed recently (thresholds are
  the builder's call after a spike on what `auto_bed_leveling = 2` does on the P2S).
- Plate wash reminder every N prints per plate.

### Stage 5. Feedback

- Two one-tap ratings after a print (builder check Q5, builder's call): the journal's existing `fit`
  (buttons «Села отлично / Туго / Люфт / Не подошла», about fit only) and a new appearance rating
  (seam, layer lines, surface), with an optional scan or photo attached.
- Coupon measurements in Telegram go to the fit table (KB stage 5) or a calibration.
- **Layer strength per spool** (owner, 2026-12-06): a small layer-adhesion coupon (a hook or a bar
  pulled across its layers, from cad-workshop's calibration set) broken by hand or with a luggage
  scale; the owner types the reading in Telegram and it lands as a `colour`- or `spool`-scope
  calibration of the layer-strength factor, replacing the effect's estimate from stage 2 for that
  colour. The proposal says which value it used and where it came from (estimate or measured).
- Evaluation reads the history (settings and roles against rating and banding index) to rank
  variants.

### Later (agreed, not scheduled)

- Auto pauses for inserts (nuts, magnets, bearings): the compiler knows the layer where a pocket
  closes, the slice-agent passes the pause in its `--load-custom-gcodes` file. Owner: second stage.
- Variable layer height on curved tops (`layer_height_profile` in the work copy).
- Nozzles 0.2 and 0.6: the owner will buy them, the KB is already keyed by nozzle.
- AMS flush volumes per colour pair: open, depends on how often the owner prints multicolour.
- Targeted G-code post-processing, only on linter evidence.

## Success criteria

Only the time limit is a gate: role rules are not on by default until `balanced` stays within it.
The rest are targets that tell us whether a stage worked, not blockers.

- Banding index on the wall coupon at least 30 % lower than the stage 1 baseline (after stage 0),
  same spool.
- Seam on the seam coupon not visible at arm's length on any `cosmetic` face (owner's eye on the
  scan, before/after side by side).
- Fit coupons: press, slide and free fits right on the first print for each calibrated material.
- Print time for the `balanced` goal no more than 10 % above today on the same part (the gate).

## Order and spikes

1. Stage 0 (owner) and stage 1 (measure, baseline).
2. Stage 2 alongside KB 5A/5B and KB stage 3.
3. **Spike before stage 3**: one hand-made Bambu 3MF of the seam coupon with seam paint, a modifier
   part and per-object settings, sliced through our CLI command with `--load-settings`. Confirms the
   CLI honours them and which global keys override per-object ones. Also checks `seam_slope_type`
   and `outer_wall_acceleration` as overrides. Printed beside `back`, `aligned` and scarf.
4. Stage 3 in two halves: cad-workshop front end, then bambu-mcp back end (the back end tests
   against fixture sidecars, so it does not wait for a cad-workshop deploy).
5. Stage 4, then stage 5.

Files shared with work in flight: `slice_agent/runner.py`, `evaluation.py`, `proposal.py`,
`service.py`, `mcp_server.py` (KB 5B, «Склад» v3). One writer at a time.

## Constraints

- workshop: about 3 GB RAM, bambu-service MemoryMax 150M, cad builds in a 1400M scope. Heavy work
  (image analysis if large, slicing, toolpath parsing) runs on the PC.
- Studio pinned at 02.08.02.61. Formats read from Studio's source as before, no AGPL code copied,
  no Studio profiles committed.
- English for code, docs and commits, Russian for owner-facing text.
- Every MCP tool declares all four hints. Each PR adds a `changes/` fragment.

## Left to the builder

- The role override API in `model.py`, the sidecar format, how "visible from outside" is computed.
- Where banding analysis runs, image formats accepted, the exact banding index formula.
- Linter thresholds, small-part thresholds, plate wash interval.
- Effect strength factors (estimates until measured), the layer-adhesion coupon's shape and how a
  reading turns into a factor.
- How zone volumes are sized around `mating` and `thread` faces.
