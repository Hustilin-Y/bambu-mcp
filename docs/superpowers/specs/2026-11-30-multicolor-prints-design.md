# Multi-colour prints: several AMS slots per job, jobs from a ready 3MF

Date 2026-11-30. Intent decided by the owner on Telegram. Safety rules of
`2026-11-22-bambu-mcp-design.md` sections 9 and 16 hold unchanged: no client token can start, resume
or stop a print; a print starts only on the owner's press of "Стол чистый, печатать" on a confirmation
the service sent.

## Why

The owner prints two-colour pieces (first case: the dog-paw Christmas ornaments with a name, a
MakerWorld 3MF painted by brush in two colours: a dark red base, a white top with the name). Today
the agent cannot start them: a job prints from exactly one slot, so the owner has to go to the PC and
use Bambu Studio. The owner wants multi-colour prints to run through the agent the same way
single-colour ones do: proposal with buttons, slicing on the PC, pre-flight, "Стол чистый, печатать",
journal and costs.

Models come from two sources (owner's choice "И то, и другое"):

1. **Ready 3MF files** (MakerWorld, Printables), with colours as per-part filament assignments and/or
   brush paint. Needed first.
2. **CAD Workshop parts** with colours. A later, separate project in the cad-workshop repo; this
   design only fixes the manifest contract it will write.

## Goals

- A job carries a list of the filaments its file uses and an AMS slot for each.
- The owner names slots in plain words ("4 слот нижний, 3 верхний"); the agent passes them. Unnamed
  filaments get a slot chosen by material and colour, shown in the proposal for the owner to change.
- Slicing on the PC loads one filament preset per filament, from the spool mapped to its slot, and
  keeps the file's part assignments and paint.
- The start command maps each filament to its slot.
- Pre-flight checks every slot used: loaded, spool mapped and active, material matches, enough plastic.
- Journal, spool deduction and costs per spool. Purge waste counts toward its spool.
- A ready 3MF becomes an ordinary job (owner's choice, approach A below), printed with **our** process
  sets and goals (owner's choice "Наши наборы и цели"), not the author's settings.
- Single-colour jobs behave exactly as today (same messages, same buttons, same stored data).

## Non-goals

- Colours in CAD Workshop (separate project, later).
- Printing a ready 3MF with its author's process settings.
- Multi-colour from the external spool: the external holder is one filament; a multi-filament job uses
  AMS slots only.
- Splitting grams per spool for prints started elsewhere (`foreign.py` keeps `multi_filament`): a
  follow-up once the per-spool journal exists, if the owner asks.
- Choosing colours or repainting in the agent. The file's colours are what prints.

## Anti-goals (a failure even if it works)

- Any path that starts a print without the owner's press, or a confirmation whose slot mapping can
  differ from what was pre-flighted (the gate hash must cover the whole mapping).
- A single-colour regression: existing jobs, stored rows, messages or Mini App screens changing.
- A filament silently printing from the wrong slot because the filament order in the sliced file and
  the mapping disagree.

## Approaches considered

- **A. A ready 3MF becomes an ordinary job (chosen by the owner).** A new tool reads the 3MF itself
  (plates, bounding box, which filaments are actually used, their colours and materials), builds the
  same `Manifest` CAD Workshop writes, with no CAD checks and a filament list, and creates a job
  through the existing intake. Everything downstream (proposal, slicing, pre-flight, print, journal)
  stays one path. CAD Workshop will later write the same filament list.
- B. A separate job kind "foreign 3MF" with its own branches in slicing and printing: most of the
  pipeline duplicated, colour support built twice. Rejected.
- C. Through a CAD Workshop remix that keeps paint: the workshop's mesh pipeline (manifold3d) drops
  brush paint, so its export would need rewriting; slow and no help for the paw. Rejected.

## Design

### 1. Manifest: filament list (schema 1, optional field)

- New optional root field `filaments`: a list of 1..16 objects
  `{"index": int 1..16, "material": str, "color": "#RRGGBB", "name": str?}`. `index` is the
  filament's number in the 3MF (1-based, as Bambu Studio counts). Only filaments the model actually
  uses are listed.
- Absent or one entry: a single-colour job, exactly as today. `profile.material` stays required; for
  a multi-filament manifest it is the material of the first listed filament (old readers keep working).
- The schema number stays 1 (the field is optional and old manifests are untouched). The manifest
  parser rejects duplicate indexes, more than 16 entries, and a material or colour that does not parse.
- `source.kind = "3mf"` marks a manifest built by the service from a ready 3MF; `source.original_name`
  keeps the file's original name, `source.url`/`author`/`license` when the owner gives them.

### 2. Jobs from a ready 3MF

- New MCP tool `create_job_from_3mf(path, name?)`: `path` absolute on the service machine, inside a new
  config root `ready_3mf_root` (absolute path; off when unset, as `jobs_root_allowed`). The owner's
  machine sets it to `/home/shiba-srv/workspaces/shiba/prints`.
- The service copies the file into the job folder, then reads it (with the same size caps as intake;
  zip members capped; XML parsed without entity expansion):
  - plates from `Metadata/model_settings.config` (`<plate>` entries); a file with one plate gives
    `kind: part`, several give `kind: kit`;
  - objects per plate with their bounding box and volume from the mesh (applying the build item
    transform), for the proposal and the `bbox_mm` the proposal already shows;
  - filaments used: from object/part `extruder` metadata plus every distinct state in the
    `paint_color` attributes (Bambu's paint encoding gives the filament index per painted triangle;
    the builder decodes it, see "Left to the builder"). Declared but unused filaments are left out.
  - each used filament's material and colour from `Metadata/project_settings.config`
    (`filament_type`, `filament_colour`).
- **The author's settings are stripped at intake** (owner's choice "Наши наборы и цели"): the service
  writes a cleaned copy of the 3MF into the job folder. Kept: geometry, build items, plates,
  object/part names, part `extruder` assignments, modifier parts with their `extruder`, and
  `paint_color` (colour paint). Removed: per-object and per-part process overrides in
  `model_settings.config` (any metadata key besides name, extruder, matrix, source_* and the
  part subtype), height-range overrides (`layer_config_ranges`), support/seam paint
  (`paint_supports`, `paint_seam`), and the author's `project_settings.config` process keys (the
  slice loads ours). The job's `file_sha256` is the cleaned file's; `source.original_sha256` keeps the
  original's. *(Builder's call recorded by the designer.)*
- **Colour sources** *(designer's call)*: supported are object/part/modifier `extruder` metadata and
  colour paint. A file that changes colour any other way is refused at intake with a clear Russian
  message naming the reason: per-layer filament changes (`Metadata/custom_gcode_per_layer.xml` with a
  tool change), height-range extruders. Support and support-interface filament are forced to 0
  ("current filament") in the slice so supports never pull a filament that has no slot.
- Every plate's used filaments are listed per plate too (`plates[].filaments`: indexes), so pre-flight
  and the mapping only consider the plate being printed. The mapping itself stays per job
  *(designer's call)*: a kit whose plates together use more distinct filaments than there are usable
  slots is still accepted, since auto-pick and the "no shared slot" rule apply per plate; the stored
  mapping may then give two filaments the same slot only if they are never on the same plate.
- Estimate grams from mesh volume and the material's density (the profile already has densities for
  cost); the slice replaces it. `checks` are empty (`{}`) with a note "без проверок CAD" that the
  proposal shows instead of the CAD check lines. `print_ready` is taken as true: the file is printed as
  it lies.
- `hints` are empty unless the owner names a goal; process settings come from our sets and goals.
- The CLI `bambu-mcp upload` gains a `--3mf FILE` form for a service on another machine (same
  reading, server side).
- Errors in Russian for the owner: not a 3MF, no plates, no objects, too big, outside the root.

### 3. Slot mapping on the job

- Jobs store a mapping `{filament_index: slot_number}` (new column `slots_json`, NULL for a
  single-filament job, which keeps using the existing `slot` column unchanged).
- `propose_job`, `slice_job` take an optional `slots` argument `{filament_index: slot}` besides the
  existing `slot` (which stays for single-filament jobs; passing `slot` to a multi-filament job is an
  error that names `slots`). Only slots the owner named are passed; the rest are auto-picked.
- Auto-pick per filament: among usable slots (`proposal.usable_slots`), same material first, then the
  nearest colour (simple RGB distance) to the filament's colour; two filaments never share a slot
  unless they are the same material and colour. A filament with no usable slot leaves the job
  un-sliceable with a clear line ("нет слота с PLA для цвета 2").
- The proposal shows one line per filament: colour swatch emoji/name, file colour, slot, spool
  (brand, colour name, remaining g), and a "Сменить слот" button per filament that lists usable slots,
  as the single slot button does now. Telegram callback ids stay within 64 bytes.
- The Mini App's Print tab shows the mapping read-only in this version, with each slot's spool;
  changing it goes through Telegram or the agent. (Builder: if adding per-filament pickers there is
  cheap, it may, but it is not required.)

### 4. Slicing on the PC (slice-agent)

- `SliceRequest.filament` (one preset name) becomes `filaments`: a list of preset names in filament
  index order, one per filament the file **declares** (Studio needs a preset for every declared
  filament, used or not). Used filaments get the preset of the spool mapped to their slot; unused ones
  get the first used filament's preset (they print nothing). The agent keeps accepting the old
  `filament` field (one-element list) so an older service still works, and an older agent refusing
  `filaments` gives the service a clear "обнови slice-agent на ПК" error.
- `build_command` passes them to `--load-filaments` joined by `;` in that order. The agent validates
  each name against its config, as today for one.
- The file's part assignments and paint must survive the slice. This is checked once by a golden test
  on the PC (paw file, two filaments) and recorded in docs; if the CLI drops paint, the builder stops
  and reports before going further.
- Slice output already returns grams per filament; the service keeps them per filament index.
- Purge (prime tower, flush) is in the slice's per-filament grams; nothing extra to compute.
  *(Designer's call)* The flush volumes come from Studio's own calculation for the loaded presets'
  colours: the slice request carries each filament's colour (the spool's `color_hex`), the agent sets
  `filament_colour` from it, and the author's `flush_volumes_matrix` is dropped at intake so Studio
  recomputes it. The prime tower is on for any multi-filament slice whatever the process set says.
  The golden test on the PC checks visually that the dark base does not bleed into the white.

### 5. Starting the print

- `project_file` takes a list of `(ams, slot)` per filament index instead of one. `ams_mapping` gets
  one entry per filament declared in the sliced file, in index order: the global tray number
  (`ams * ams_slots + slot`) for used filaments and `-1` for unused ones; `ams_mapping2` gets the
  matching `{ams_id, slot_id}` (`255/255` for unused, as Bambu Studio sends). `use_ams` is true. A
  single-filament job sends exactly today's payload.
- The P2S has not been seen to accept more than one slot. The profile gets
  `multi_filament` in `unverified` until one supervised test print (the paw) succeeds; until then the
  confirmation message carries a warning line "многоцветная печать ещё не проверена на этом принтере".
  The builder records the result in `docs/` and removes the flag after the owner's test.
- A slot change after slicing behaves as a single slot change does today *(designer's call)*: it does
  not re-slice by itself; pre-flight refuses when the new slot's material differs from what that
  filament was sliced for ("нарежь заново"), and a same-material change prints with the existing slice.
- The confirmation's gate hash covers the whole mapping, so a slot change after pre-flight voids the
  confirmation, as a single slot change does today.

### 6. Pre-flight

- `_slot_lines` runs per used filament against its slot: loaded, spool mapped, spool active, tray
  material equals the sliced file's material for that filament. The "несколько филаментов, а печать из
  одного слота" refusal stays only for a single-slot job whose file has several used filaments.
- Spool remainder is checked per spool against that filament's grams (two filaments from one spool
  add up).
- Each refusal line names the filament (its colour) and the slot.
- `upload_to_printer` (cloud mode) works unchanged for multi-colour files: it uploads and starts
  nothing; Handy maps slots there.

### 7. Journal, deduction, costs

- New table `print_spools(print_id, filament_index, spool_id, grams)`; the existing `prints.spool_id`
  and `prints.grams` keep meaning "the first filament's spool" and "total grams", so old readers and
  the Mini App history keep working.
- At the end of a print each spool's `remaining_g` drops by its filament's grams (scaled by progress
  for a failed print, as today).
- `cost_filament` is the sum over spools of grams × that spool's price; electricity and wear as today.
- `print_history` adds a `spools` list per row (`[{spool_id, color_name, grams}]`); `update_print`
  can correct one spool's grams.
- `evaluate_job` / variants keep working; their filament cost uses the same per-spool sum.

## Constraints

- Python, existing stack; the slice-agent also runs on Windows (pathlib, no POSIX-only calls).
- The slice-agent on the owner's PC must be updated by hand after merge (git pull, restart the
  scheduled task, run the golden test); the builder writes the steps for the owner.
- `./check`-equivalent: the repo's test suite and linters pass; new tests cover each section.
- DB changes are migrations in `store/db.py`, forward only, existing rows untouched.
- All owner-facing text in Russian; code, docs and commits in English.

## Left to the builder

- Decoding `paint_color` (Bambu's per-triangle subdivision encoding) to the set of filament indexes
  used. Only the set is needed, not the geometry.
- How auto-pick breaks colour ties, and the colour names shown.
- Exact Telegram layout of the per-filament lines and buttons, within the existing message style.
- Whether the job folder keeps the original file name.
- Splitting the work into PRs (suggested: manifest + 3MF intake; slot mapping + proposal; slice-agent;
  start + pre-flight; journal and costs), each merged on its own per the repo's workflow.
