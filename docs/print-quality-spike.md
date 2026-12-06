# Print quality: roles in a Bambu 3MF (spike before stage 3)

Throwaway spike for `docs/superpowers/specs/2026-12-04-print-quality-program-design.md`, "Order and
spikes" item 3: does the pinned Studio CLI (02.08.02.61), called the way the slice-agent calls it,
honour seam paint, a modifier part and per-object settings in a 3MF, which setting wins when a
global override meets a per-object one, and does it take `seam_slope_type` and
`outer_wall_acceleration` as overrides.

Script: `spikes/roles-3mf/make_3mf.py` (`build`, `slice`, `analyze`). Outputs in
`spikes/roles-3mf/out/` (not committed). Date: 2026-12-05.

## Method

1. **Coupon**: cad-workshop's `quality-seam` (`calibration/quality-seam/out/quality-seam.3mf`, git
   15793e0): a 30 x 30 x 40 mm box with R6 vertical fillets and a 1.2 mm square seam channel on its
   -Y face, a d30 x 40 mm cylinder (126 facets), one 1 mm base. The mesh is read at run time, not
   copied.
2. **Build** (`make_3mf.py build`): each variant is a Bambu-layout 3MF: root `3D/3dmodel.model`
   with one object made of `<components>` (production extension `p:path`), the meshes in
   `3D/Objects/object_1.model`, `3D/_rels/3dmodel.model.rels`, and `Metadata/model_settings.config`.
   `Application` is `cad-workshop-spike`, deliberately not `BambuStudio-...` (see "Encoding").
   - (a) `qs-a-paint`: seam paint, enforce on the 6 vertical channel triangles, block on 230 of the
     252 cylinder side triangles (all but a strip of +-15 deg around +Y, the back of the bed).
   - (b) `qs-b-paint-mod`: (a) plus a modifier part, a 10 mm cube x 23..33, y 23..33, z 15..25
     around the box's +X+Y fillet, with `wall_loops = 5`.
   - (c) `qs-c-objset`: object-level `outer_wall_speed = 60`, `seam_slope_type = all` (as briefed).
   - (c2) `qs-c2-objset-scarf`: (c) plus `override_filament_scarf_seam_setting = 1` and
     `outer_wall_acceleration = 2000` (added after (c) showed no scarf, see results).
   - (d) `qs-d-plain`: the same container, no paint, no settings (control for the container).
3. **Slice** (`make_3mf.py slice`): `slice_agent.config.load_config()` (the live agent's own
   config, read only) and `runner.build_command(...)` with nozzle 0.4, process set `standard`
   (`0.20mm Standard @BBL P2S`), `Generic PLA @BBL P2S`, `Textured PEI Plate`, `kit=False`, `out_dir`
   in `out/`; `runner.run_slice`. Global overrides are passed as `Overrides(dict)` built directly,
   because `Overrides.parse` refuses `seam_slope_type`, `outer_wall_acceleration` and
   `override_filament_scarf_seam_setting` today. The core coupon 3MF from cad-workshop is sliced as
   is for the override runs (`s-core*`). Before each slice the script waits while any
   `bambu-studio.exe` runs, so it never slices beside a live one (the agent's `busy` lock is
   in-process only; the pc-agent lease is a sleep lease, not a lock). Each slice took 2-3 s.
4. **Read** (`make_3mf.py analyze`, own reader, ruling R4): `Metadata/plate_1.gcode` of each
   `.gcode.3mf`, layers z 2.0..40.8 (above base and label). An outer wall loop start (the seam) is
   the first extruding move after a non-extruding one inside `; FEATURE: Outer wall`. Model
   coordinates come from the bed position by the outer wall extents at z 20 (box x=0 to cylinder
   x=70). Box seams are tested against the channel (+-0.6 mm), cylinder seams as an angle around
   its axis. Walls are counted where a probe from (29, 29) to (24.5, 24.5) (into the +X+Y fillet)
   crosses `Outer wall`/`Inner wall` moves at z 10, 20, 30. Outer wall `F` and the last `M204 S`
   before each outer wall move are tallied. A scarf seam is an outer wall loop whose first move
   carries `Z`. Final settings are read from `Metadata/project_settings.config`.

## Encoding found (source: bambulab/BambuStudio tag `v02.08.02.61`, raw GitHub)

Files read: `src/libslic3r/Format/bbs_3mf.cpp`, `src/libslic3r/Model.cpp`
(`FacetsAnnotation::get_triangle_as_string` / `set_triangle_from_string`),
`src/libslic3r/TriangleSelector.cpp` (`serialize` / `deserialize`), `src/libslic3r/Model.hpp`
(`EnforcerBlockerType`), `src/libslic3r/GCode/SeamPlacer.cpp` (`gather_enforcers_blockers`),
`src/libslic3r/GCode.cpp` (`extrude_loop`), `src/libslic3r/PrintConfig.hpp/.cpp`,
`src/BambuStudio.cpp` (CLI). No code copied. Not confirmed with a GUI-painted file (not needed:
the slice result proves the encoding).

- **Seam paint**: attribute `paint_seam` on `<triangle>` (siblings: `paint_supports`, `paint_color`
  for MMU, `paint_fuzzy_skin`, `face_property`). The value is the `TriangleSelector` bit stream of
  that triangle as hex, nibbles written in reverse order. An unsplit triangle is one nibble
  `(state << 2) | split_sides` with `split_sides = 0`; `EnforcerBlockerType` NONE 0, ENFORCER 1,
  BLOCKER 2. So whole-triangle paint is **`paint_seam="4"` = enforce, `paint_seam="8"` = block**;
  no attribute = neutral. The seam placer merges every painted volume's enforcer and blocker
  triangles into AABB trees and tests seam candidates within one line width of them.
- **Objects and parts**: the root model's `<object>` has `<components>`, each
  `<component p:path="/3D/Objects/object_1.model" objectid="N" transform="..."/>`; the importer
  needs `3D/_rels/3dmodel.model.rels` to find the sub-model. One component = one `ModelVolume`.
  A component may also omit `p:path` and point at an object in the root file.
- **`Metadata/model_settings.config`**: `<config><object id="ROOT_ID">` with
  `<metadata key="name|extruder|<any print key>" value="..."/>` (object config, any key goes
  through `set_deserialize`), then `<part id="N" subtype="normal_part|modifier_part|...">` per
  component (`id` = the component's `objectid`) with `<metadata key="name" .../>` and any per-part
  print key. `matrix`, `source_*` and `mesh_stat` are optional. No `<plate>` is needed for a
  non-Studio file.
- **Studio project or not**: the importer sets `is_bbl_3mf` only when `Application` starts with
  `BambuStudio-`. The CLI then treats the file as a Studio project (project config, plate data,
  machine-switch logic). With any other `Application`, `model_settings.config` is still read
  (paint, parts, object and part settings), and the CLI slices it like today's core 3MFs.
- **Where keys live** (`PrintConfig.hpp`): `outer_wall_speed`, `wall_loops`, `seam_slope_type`,
  `override_filament_scarf_seam_setting` are `PrintRegionConfig` (per object and per modifier);
  `seam_position` is `PrintObjectConfig` (per object); `outer_wall_acceleration` is `PrintConfig`
  (global only).
- **Scarf seam in 02.08** (`GCode.cpp`, `extrude_loop`): the scarf type is the filament's
  `filament_scarf_seam_type` unless `override_filament_scarf_seam_setting = 1`, only then
  `seam_slope_type` counts. With `seam_slope_conditional = 1` (the P2S default) the scarf applies
  only where the seam corner is smooth (`scarf_angle_threshold`), and always on circles
  (`apply_scarf_seam_on_circles`).

## Results

All slices returned 0 (`Success.`). Default process: outer wall 200 mm/s (capped by the PLA
volumetric limit to about F7730-7771 on this coupon), outer wall acceleration 6000, seam `aligned`.
In the plain coupon the box seam is already in the channel on every layer (a concave corner) and
the cylinder seam sits at 175 deg (the side facing the box).

| Run | Input / overrides | Box seam (195 layers) | Cylinder seam | Walls at probe z10/20/30 | Outer wall F | Outer wall M204 | Scarf loops | Print time |
|---|---|---|---|---|---|---|---|---|
| s-core | core coupon, none | channel 195 (x 16) | 175 deg, 195 | 2/2/2 | 7730-7771 | 6000 | 0 | 48:04 |
| s-d | (d) container, none | channel 195 (x 16) | 175 deg, 195 | 2/2/2 | 7730-7771 | 6000 | 0 | 48:04 |
| s-a | (a) paint | channel 195 (x 14) | **105 deg, 195 in strip** | 2/2/2 | same | 6000 | 0 | 48:03 |
| s-b | (b) paint + modifier | channel 195, plus 50 inner loop starts at (23, 23) | 105 deg, 195 in strip | 2/**5**/2 | 7723-8596 | 6000 | 0 | 48:49 |
| s-c | (c) obj speed 60 + slope all | channel 195 | 175 deg | 2/2/2 | **3600** | 6000 | **0** | n/a |
| s-c-global100 | (c) + `--outer-wall-speed=100` | channel 195 | 175 deg | 2/2/2 | **3600** | 6000 | 0 | n/a |
| s-c2 | (c2) + obj override switch + obj accel 2000 | channel 195 | 175 deg | 2/2/2 | 3600 | **6000** | **cyl 195** | 53:28 |
| s-core-speed100 | core, `--outer-wall-speed=100` | channel 195 | 175 deg | 2/2/2 | 6000 | 6000 | 0 | n/a |
| s-core-scarf-acc | core, `--seam-slope-type=all --outer-wall-acceleration=2000` | channel 195 | 175 deg | 2/2/2 | 7730-7771 | **2000** | **0** | 48:34 |
| s-core-scarf2 | core, `--seam-slope-type=all --override-filament-scarf-seam-setting=1` | channel 195 | 175 deg | 2/2/2 | 7962-7975 | 6000 | **cyl 195** | n/a |
| s-core-back | core, `seam_position=back` | (6, 30), back-left fillet | 90 deg, 195 | 2/2/2 | 7741-7761 | 6000 | 0 | 48:03 |

Per question:

| Question | Honoured | Wins / keys accepted |
|---|---|---|
| Seam paint in a non-Studio 3MF through our CLI command | **yes** | `paint_seam="4"` enforce, `"8"` block. The cylinder seam moved from 175 deg to 105 deg, the edge of the unblocked strip nearest the old spot, on every layer. The box seam stayed in the channel (moved from its x 15.6 corner to x 14.4) |
| Modifier part with `wall_loops` | **yes** | `<part subtype="modifier_part">` + `<metadata key="wall_loops" value="5"/>`: 5 walls at z 20, 2 outside the cube. See concern 2 |
| Object-level `outer_wall_speed` | **yes** | `<metadata key="outer_wall_speed" value="60"/>` (a single value, the process has 3 variants): F3600 on every outer wall move |
| Global override vs object-level `outer_wall_speed` | object wins | `--outer-wall-speed=100` alone gives F6000; with the object's 60 it stays F3600. `project_settings.config` then shows the global 100, the G-code 60 |
| Object-level `seam_slope_type = all` alone | **no** | Ignored in 02.08 without `override_filament_scarf_seam_setting = 1` |
| Object-level scarf with the switch | **yes** | `seam_slope_type=all` + `override_filament_scarf_seam_setting=1` per object: scarf on all 195 cylinder loops, none in the channel (sharp corner, conditional scarf) |
| Object-level `outer_wall_acceleration` | **no** | Global-only key (`PrintConfig`), silently ignored per object |
| Override `outer_wall_acceleration` | **yes** | `--outer-wall-acceleration=2000`: `M204 S2000` before every outer wall move, inner walls keep 10000 |
| Override `seam_slope_type` | only with the switch | `--seam-slope-type=all` alone: no scarf. Plus `--override-filament-scarf-seam-setting=1`: scarf on the cylinder |
| The container itself changes nothing | yes | (d) and the core coupon give identical seams, F and M204 |

## What stage 3 can rely on so far (G-code evidence only, before the prints)

- The back end can paint seams in its work copy of a cad-workshop 3MF: whole-triangle
  `paint_seam` "4"/"8" with no subdivision is enough, and the role map's triangle ranges map 1:1
  onto it. Keep `Application` non-Studio so the CLI path stays today's.
- Blocking alone puts the seam at the **edge** of the allowed zone nearest the slicer's own choice.
  To land it in the middle of a `hidden`/`seam` zone, enforce that zone (as the spec says).
- Per-object and per-modifier settings work through `model_settings.config` for region and
  object keys. Global-only keys (`outer_wall_acceleration`, other `PrintConfig` keys) must go as
  global overrides: the registry needs to know each key's level.
- Scarf seam needs two keys: `seam_slope_type` and `override_filament_scarf_seam_setting = 1`
  (or the filament key `filament_scarf_seam_type`). The registry entry for `seam_slope_type`
  must add the switch, or it silently does nothing.
- Precedence is the reverse of "global replaces": an object-level value beats a global CLI
  override, silently. For the spec's "a setting the owner gives explicitly > the goal > role
  defaults", the back end must not write an object-level key the owner overrides globally (or must
  write the owner's value at object level too). The final value is only visible in the G-code, not
  in `project_settings.config`.
- Cost on this coupon: paint and the modifier are free (+46 s for the modifier), outer wall
  60 mm/s plus scarf adds 11 % (48:04 to 53:28), acceleration 2000 adds 1 % (48:34).

Concerns:

1. `Overrides.parse` refuses `seam_slope_type`, `outer_wall_acceleration` and
   `override_filament_scarf_seam_setting` today; the spike bypassed it. The global override of a
   variant key collapses it to one value (`outer_wall_speed ["100"]`), as today's overrides do.
2. A modifier that cuts a cosmetic outer face splits the outer wall there: at z 20 the main
   region's outer wall turns inward along the cube's faces (x 22.8 and y 22.8) and the modifier
   region gets its own outer wall loop (inner loop starts at (23, 23)). That leaves two
   discontinuities per layer on the visible face, i.e. new seam-like lines. Zone volumes should
   end inside `hidden`/`seam` faces or stay off cosmetic faces. The print would show it, but (b)
   is not on the print list.
3. Seam position on the box is the same in (a) and (d) (the channel wins anyway as a concave
   corner), so the box shows the paint only by the small move inside the channel. The cylinder is
   the real test.

## Files the owner should print (in `spikes/roles-3mf/out/`)

All sliced for `Generic PLA @BBL P2S` on `Textured PEI Plate`, 24.3 g each. Re-slice
(`make_3mf.py slice --only ...` after changing `SLICE_DEFAULTS`) if spool 10 or the plate differ.

| Print | File | What to look at |
|---|---|---|
| (a) seam paint | `s-a.gcode.3mf` | cylinder seam at the back strip edge, box seam in the channel |
| (c) object-level 60 mm/s + scarf | `s-c2.gcode.3mf` | scarf seam on the cylinder, slower outer wall |
| (d) plain | `s-d.gcode.3mf` | control: cylinder seam at 175 deg (towards the box) |
| plain, `seam_position = back` | `s-core-back.gcode.3mf` | cylinder seam at the back, box seam on its back-left fillet |

## Step 5: owner prints and verdict

(to be filled after the prints and scans)
