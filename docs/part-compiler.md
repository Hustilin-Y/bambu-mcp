# Part compiler (back end)

Print quality program, stage 3, second half. Spec:
`docs/superpowers/specs/2026-12-04-print-quality-program-design.md` (Stage 3, items 8-13). Plan:
`docs/superpowers/plans/2026-12-06-part-compiler-backend.md`. Evidence for every Bambu encoding:
`docs/print-quality-spike.md`.

## What it does

cad-workshop (the front end) writes a role map next to a part's 3MF: `<name>.roles.json`, named by
the manifest's `roles` key. Every face of the mesh has one role (`bed`, `cosmetic`, `seam`, `hidden`,
`mating`, `thread`, ...), stored as triangle runs, plus reinforce zones (boxes around fits and threads)
and the area per role.

The back end turns that map into Bambu features for one slice:

1. **Intake** (bambu-service, workshop). Every intake path (MCP `create_job`, `POST /jobs`, the Print
   tab's build through the slice-agent's `GET /models/{id}/roles`) keeps the sidecar with the job when
   it checks out against the 3MF (`file_sha256` and triangle count). One streaming pass over the 3MF
   derives the facts the plan needs: height, cosmetic share of the surface, how much of the height the
   `seam` faces cover, and the cosmetic area on the bed, on top and on the topmost plane. A stale or
   unreadable sidecar leaves the job plain, and `job_status` says so.
2. **Plan** (`bambu_mcp.compiler.plan_roles`, pure). Roles, facts, the goal and the settings layers
   become (a) extra global overrides, (b) a JSON directive for the slice-agent and (c) Russian fragments
   for the slice summary ("шов в канале", "4 стенки у отверстий и резьбы (3)", ...).
3. **Compile** (slice-agent, PC). The `/slice` job gains an optional `compile` field (the directive).
   The agent validates it, writes a compiled copy of the 3MF in its work dir (seam paint attributes,
   modifier boxes, copies, a cooling tower, `Metadata/model_settings.config`) and slices that copy. The
   original file is never touched. The copy keeps the input's `Application` (`cad-workshop`), so the CLI
   slices it like today's 3MFs.
4. **Report.** The job result's `compiler` records what was applied and why roles were not. The slice
   summary gets one line with the plan's fragments. The linter counts cooling-slowed layers
   (`cooling_layers`, `layer_time_s`), and when at least 30 % of a part's layers are slowed the summary
   offers «2 копии», «4 копии» or «Башня». Once one is chosen, «Одна деталь» clears the choice and
   slices one part again. A cosmetic face on the bed adds a plate tip.

Roles apply to cad-workshop parts only (a manifest with a `roles` key and a sidecar that checks out).
Kits and ready-made 3MFs never get them: `readymade.clean_3mf` still strips foreign paint.

## Parts with copies

A cad-workshop part with `COPIES = N` comes as a part manifest with `copies: N` and N objects on its
plate. Its 3MF holds an object per copy: the same mesh, triangles in the same order, each object's
mesh centred on X and Y with its bottom at 0 and its build item moved (never turned) to where
cad-workshop laid it. Each copy being its own object is what lets Studio label it (`M624`/`M625` and
`slice_info.config`), so the owner can skip one copy on the printer. The role map describes one copy,
zones in the object's own coordinates.

- Intake: `role_facts(..., copies=N)` measures the first copy and checks every other has the role
  map's triangle count and an item that only moves it.
- Slice: the job sends `"arrange": false` (`--arrange 0`): Studio keeps cad-workshop's layout. An
  older slice-agent answers `unknown job field: arrange`, which becomes a Russian line asking to update it.
- Compile: the directive is one copy's. The work copy gets an object per copy, each with the paint and
  its own modifier boxes, at the input item's place, all on plate 1 of `model_settings.config` (without
  the plate Studio labels the objects in the G-code but leaves them out of `slice_info.config`).
  The directive's own `copies` must be 1 and `tower` null for such a part.
- The small-part offer (copies, tower) is never made for it and `slice_job` refuses a choice: N copies
  are already on the plate. The proposal says «Копий на столе: N, любую можно пропустить на принтере».
- Checked end to end with the pinned Studio CLI 02.08.02.61 (2026-12-10): 4 copies of a thread ring
  with a seam channel, roles on and off, a reinforce modifier forced: 4 objects in `slice_info.config`,
  `M624`/`M625` around each copy on every layer, Studio's items at cad-workshop's places, the seam paint
  and the modifier on every copy.

## The directive

The `compile` field of a `/slice` job. Omitted when the plan adds nothing, so a slice with roles off is
byte for byte today's request.

```json
{
  "file_sha256": "<64 hex, the input 3MF>",
  "triangles": 1234,
  "paint": {"enforce": [[0, 6]], "block": [[6, 900]]},
  "modifiers": [{"min": [23.0, 23.0, 15.0], "max": [33.0, 33.0, 25.0], "wall_loops": 4}],
  "copies": 1,
  "tower": {"size_mm": 15.0, "height_mm": 41.0}
}
```

- `file_sha256` must match the input file, `triangles` its triangle count (null only with no paint and
  no modifiers). A directive that does not fit the part fails the slice with its text as the error.
- `paint`: `[start, end)` triangle runs, no overlaps. Whole-triangle seam paint only: `paint_seam="4"`
  enforces, `paint_seam="8"` blocks, no attribute is neutral.
- `modifiers`: boxes in part coordinates, each a `<part subtype="modifier_part">` with its
  `wall_loops` in `model_settings.config` (the spike's layout, the one proven to slice). At most 64.
- `copies`: 1..4 instances of the part on the plate (1 for a part with copies of its own). `tower`: a box `size_mm` square, as tall as the
  part, printed beside it so each layer takes longer to cool.

An older slice-agent answers `unknown job field: compile`. The service turns that into a Russian line
telling the owner to update the slice-agent.

## Decisions

- **D1. Role settings go as global overrides.** A part manifest has one object (kits get no role map),
  so per-object and global are the same thing for it. Globals keep `project_settings.config` and the
  passport truthful and cannot silently beat the owner (the spike: an object-level value wins over a
  global one, unseen). `model_settings.config` carries modifier parts only.
- **D2. A reinforce zone whose box touches a `cosmetic` face is skipped.** The modifier would split the
  visible wall and leave seam-like lines. The summary counts the skipped zones.
- **D3. "Cosmetic-heavy" counts all `cosmetic` area, automatic included:** cosmetic share of the
  surface at least 0.5. The question is "is this part mostly seen", not "where to put it" (orient counts
  explicit marks only).
- **D4. A `cosmetic` face on the bed suggests a smooth plate** the owner owns (Smooth PEI, Cool, High
  Temp, Engineering) when the plan would print on Textured PEI. A tip only, never a silent change.
- **D5. The seam zone is the `seam` role.** `seam` and `hidden` triangles are both enforced, but
  blocking `cosmetic` and skipping the scarf need `seam` triangles that cover at least 90 % of the
  part's height. A `hidden` pocket inside the part does not reach the outer wall's seam. A part with no
  `seam` faces blocks nothing (blocking every cosmetic triangle would leave the seam placer no candidate).
- **D6. Small parts:** offered when at least 30 % of layers are cooling-slowed. Buttons «2 копии»,
  «4 копии», «Башня» on the slice summary, «Одна деталь» to go back. Tower: a 15 x 15 mm box as tall
  as the part.
- **D7. Zones:** `wall_loops = 4` inside a zone around every `mating` (any fit) and `thread` group, only
  when the resolved `wall_loops` is below 4. Never fewer walls. At most 64 zones, more are skipped and
  counted.

Wall order needs no key: the P2S process already prints `inner wall/outer wall`.

## Goal tiers

| Goal (primary) | Seam paint | Zones | `outer_wall_acceleration` 2000 on cosmetic-heavy | Scarf (`seam_slope_type = all` + switch) on cosmetic-heavy without a seam zone | Ironing on a cosmetic flat top |
|---|---|---|---|---|---|
| `speed` | yes | yes | no | no | no |
| `balanced`, and no goal (fallback) | yes | yes | yes | yes | no |
| `quality` | yes | yes | yes | yes | yes (`topmost` when all of the cosmetic flat top is at the top, else `top`) |
| `strength`, `fit`, `watertight`, `cheap`, `light` | yes | yes | no | no | no |

Precedence: a setting the owner gives explicitly > the part's locked layer > the chosen variant > the
goal's base point > role defaults. A role key is added only when no layer above role defaults has it,
so `outer_wall_acceleration=5000` or `ironing_type="no ironing"` given by the owner is sliced as given
and the summary does not claim the role. `quality`'s own `outer_wall_speed = 100` is its "lower outer
wall speed", so roles add no speed key.

Two override keys are new: `outer_wall_acceleration` (global only) and `seam_slope_type`. Studio 02.08
ignores the scarf unless `override_filament_scarf_seam_setting = 1`, so the slice-agent adds that switch
whenever `seam_slope_type` is not `none`.

`outer_wall_acceleration` lands in the sliced file's `Metadata/project_settings.config` as a one-element
list, `["2000"]`, where Studio's own value is per variant, three elements. The CLI takes it all the
same: the G-code of such a slice applies `M204 S2000` on the outer wall (checked with the CLI).

Evaluation (`evaluate_job`) slices every variant with its own role plan. It drops the ironing variants
of a part whose role map shows no cosmetic flat top.

## Switching roles on

Off by default: `roles_default = false` in the service config (`config.example.toml`). Roles turn on:

- for one job: the owner asks, and the assistant passes `roles=true` to `slice_job` or `evaluate_job`
  (stored with the job, `roles=false` turns them off again);
- for every cad-workshop part with no choice made: `roles_default = true` in `/srv/bambu/config.toml`,
  then restart bambu-service.

`copies` (1..4) and `tower` on `slice_job` are the small-part choice and work with roles off too.

`roles_default` stays false until the time gate below holds and a printed part confirms it. Switching
it on is the owner's word.

## Time gate

`balanced` with roles must stay within +10 % print time of `balanced` without them on the same part.
On the PC (the slice-agent's machine):

```
uv run python scripts/roles_time_gate.py <part folder>... [--out DIR]
```

Each folder is a cad-workshop part built with `--print-ready`. The script slices it with the
`balanced` base point twice (plain, then with the compiler's plan), one slice at a time and only while
no `bambu-studio.exe` runs, into `--out` (a temporary folder by default, never the slice-agent's sliced
folder). It prints the table and exits 1 when a ratio is above 1.10.

### Result, 2026-12-06

Studio CLI 02.08.02.61 on the PC, P2S 0.4, `0.20mm Standard @BBL P2S`, Generic PLA, Textured PEI.
Coupons from cad-workshop `origin/dev` 62c74bb, built with `--print-ready`. Both slices of a part take
the `balanced` base point (`wall_loops = 3`, 15 % gyroid).

| Part | Minutes plain | Minutes roles | Ratio |
|---|---|---|---|
| quality-seam | 59.5 | 61.6 | 1.035 |
| quality-wall | 70.2 | 73.8 | 1.051 |
| quality-small | 26.9 | 26.9 | 1.001 |

Exit 0: every ratio is within 1.10. What the roles applied, per part:

- **quality-seam**: roles `bed`, `cosmetic` (cosmetic share 0.79), no `seam`, no `hidden`, no zones. No
  paint, so no directive: only the overrides `seam_slope_type = all` (with its switch) and
  `outer_wall_acceleration = 2000`.
- **quality-wall**: roles `bed`, `cosmetic` (0.84), `hidden` (578 mm²), no `seam`, no zones. The
  overrides above, plus a compiled copy enforcing the seam on the `hidden` triangles.
- **quality-small**: roles `bed`, `cosmetic` (0.83), `hidden` (0.5 mm²), no `seam`, no zones. As
  quality-wall. Its time is held by the cooling slowdown, so the slower outer wall costs nothing.

None of the coupons has a `seam` face or a reinforce zone, so the gate does not cover blocking
`cosmetic` (D5) or modifier walls (D7). `roles_default` stays false: switching it on is the owner's word
after a printed part.
