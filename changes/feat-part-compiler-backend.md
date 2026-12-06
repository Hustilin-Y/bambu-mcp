### Added
- Part compiler, role map intake: a cad-workshop part's role map (`<name>.roles.json`, named by the manifest's `roles` key, with the geometry `rules` it applied) is kept with the job from every intake path when it checks out against the 3MF (`file_sha256` and triangle count), and one streaming pass derives its facts (height, cosmetic share, seam cover, cosmetic area on the bed and on top). A stale sidecar leaves the job plain. Store migration 24 keeps a job's compiler choice (`roles`, `copies`, `tower`).
- Part compiler plan (`bambu_mcp.compiler.plan_roles`): roles, facts and the print goal become global role overrides, a slice-agent directive (seam paint, `wall_loops = 4` modifier zones around fits and threads, copies, a cooling tower) and Russian summary fragments, by the goal tier table in `docs/part-compiler.md`. A key the owner, the locked layer, the variant or the goal's base point sets is never replaced.
- slice-agent compiles a work copy: the `/slice` job gains an optional `compile` field, the agent writes a compiled copy of the 3MF in its work dir and slices that, the original is never touched. An older agent's `unknown job field: compile` becomes a Russian line asking to update it.
- slice-agent `GET /models/{id}/roles`: the role map sidecar a model's manifest names, so a Print tab build keeps its roles.
- Override keys `outer_wall_acceleration` and `seam_slope_type` (the slice-agent adds `override_filament_scarf_seam_setting = 1` with a scarf, Studio 02.08 ignores it otherwise).
- Linter `cooling_layers` and `layer_time_s` per plate: layers slowed for cooling, the filament's minimum speed included, and the median layer time.
- Small-parts offer: when at least 30 % of a part's layers are slowed for cooling, the slice summary offers «2 копии», «4 копии» or «Башня».
- Plate tip: a cosmetic face on the bed suggests a smooth plate the owner owns instead of Textured PEI.
- Slice summary line saying what the part compiler did (seam, walls, skipped zones, scarf, acceleration, ironing, copies, tower), and the job result's `compiler` record.
- `roles_default` setting (false): part roles for a cad-workshop part with no choice made. It stays off until the time gate (`scripts/roles_time_gate.py`) and a print confirm it.
- MCP `slice_job` gains `roles`, `copies` and `tower`, `evaluate_job` gains `roles`, and every variant of an evaluation slices with its own role plan.

### Changed
- Evaluation drops the ironing variants of a part whose role map shows no cosmetic flat top.
