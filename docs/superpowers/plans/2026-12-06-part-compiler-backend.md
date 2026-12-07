# Part compiler back end (print quality stage 3, second half) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn a cad-workshop part's role map (`<name>.roles.json`) into Bambu features in the slice-agent's work copy (seam paint, modifier parts around fits and threads), role defaults scaled by the print goal, a small-parts offer, a plate tip and one summary line that says what the compiler did.

**Architecture:** bambu-service (workshop) stores the sidecar with the job at intake and derives a few geometric facts from the 3MF in one streaming pass. At slice time a pure function (`compiler.plan_roles`) turns roles, facts, goal and settings layers into (a) extra global overrides and (b) a small JSON directive. The slice-agent (PC) validates the directive, writes a compiled copy of the 3MF in its work dir (paint attributes, modifier boxes, copies, tower, `model_settings.config`) and slices that. Role settings travel as global overrides, never as object-level keys, so nothing is clobbered silently and `project_settings.config` keeps telling the truth.

**Tech Stack:** Python 3.12, Starlette (slice-agent), httpx, SQLite store (migration 24), `xml.etree.ElementTree` streaming (`XMLPullParser`/`iterparse`), pytest, ruff. Bambu Studio CLI 02.08.02.61 (pinned).

**Spec:** `docs/superpowers/specs/2026-12-04-print-quality-program-design.md`, Stage 3 items 8-13, "Order and spikes", "Anti-goals", "Success criteria". Evidence for every Bambu encoding below: the spike write-up `docs/print-quality-spike.md` (brought into this repo by Task 1 from branch commit `f403da8`, worktree `E:/Projects/wt-roles-spike`). Front end format: cad-workshop `origin/dev` 62c74bb (PR Hustilin-Y/cad-workshop#64), `cadlib/rolemap.py`, `cadlib/manifest.py`, `cadlib/rules.py`.

## Global Constraints

- Studio pinned at 02.08.02.61. No AGPL code copied (formats read from Studio's source, as the spike did). No Studio profiles committed.
- The compiled 3MF keeps `Application` from the input (`cad-workshop`), never `BambuStudio-...`: the CLI then slices it like today's core 3MFs (spike, "Studio project or not").
- Whole-triangle seam paint only: attribute `paint_seam="4"` = enforce, `paint_seam="8"` = block, no attribute = neutral.
- Modifier part: `<part subtype="modifier_part">` with `<metadata key="wall_loops" value="N"/>` in `Metadata/model_settings.config`; meshes in `3D/Objects/object_1.model` reached through `<component p:path=...>` and `3D/_rels/3dmodel.model.rels` (spike layout, the one proven to slice).
- `outer_wall_acceleration` is global only. `seam_slope_type` does nothing without `override_filament_scarf_seam_setting = 1` (Studio 02.08).
- Precedence (owner, 2026-12-04): a setting the owner gives explicitly > the goal > role defaults.
- Role rules are not on by default until `balanced` stays within +10 % print time on the same part (the gate, Task 12). `roles_default = false` ships.
- `readymade.clean_3mf` keeps stripping foreign paint. Roles apply to cad-workshop parts only (a manifest with a `roles` key and a sidecar that checks out).
- Nothing here starts, resumes or stops a print.
- English for code, docs, commits. Russian for owner-facing text. No em dash and no semicolon in owner-facing Russian text.
- Every MCP tool declares all four hints. The PR adds `changes/feat-part-compiler-backend.md`.
- Branch `feat/part-compiler-backend` from `dev` (rename the worktree branch `claude/part-compiler-backend-727c87` before the first push), PR into `dev`. Commit and push only on the owner's word in the session.
- Memory: bambu-service MemoryMax 150M. The server's pass over a 3MF streams, holding at most the vertex coordinates (`array('d')`, 3 per vertex) and the per-role sums.

## Builder decisions (to confirm with the owner when the plan is reviewed)

- **D1. Role settings go as global overrides.** A part manifest has one object (kits get no role map from cad-workshop), so per-object and global are the same thing for it. Globals keep `project_settings.config` and the passport truthful and cannot silently beat the owner (the spike: an object-level value wins over a global one, unseen). `model_settings.config` carries modifier parts only.
- **D2. A reinforce zone whose box touches a `cosmetic` face is skipped** (spike concern 2: the modifier splits the visible wall and leaves seam-like lines). The summary counts the skipped zones.
- **D3. "Cosmetic-heavy" counts all `cosmetic` area, automatic included**: cosmetic share of the surface ≥ 0.5. Unlike orient (P27), where only explicit marks count, because here the question is "is this part mostly seen", not "where to put it".
- **D4. A `cosmetic` face on the bed suggests a smooth plate** the owner owns (Smooth PEI, Cool, High Temp, Engineering) when the plan would print on Textured PEI. A tip only, never a silent change.
- **D5. The seam zone is the `seam` role.** `seam` and `hidden` triangles are both enforced, but blocking `cosmetic` and skipping the scarf need `seam` triangles that cover ≥ 90 % of the part's height (vertical ones). A `hidden` pocket inside the part does not reach the outer wall's seam, so it does not count.
- **D6. Small parts:** offered when ≥ 30 % of layers are cooling-slowed. Buttons «2 копии», «4 копии», «Башня» on the slice summary. Tower: a 15 × 15 mm box as tall as the part.
- **D7. Zones:** `wall_loops = 4` inside a zone around every `mating` (any fit) and `thread` group, only when the resolved `wall_loops` is below 4. Never fewer walls. At most 64 zones, more are skipped and counted.
- Wall order: the P2S process already prints `inner wall/outer wall` (read from a spike slice's `project_settings.config`), so the spec's "inner-then-outer" needs no key.

## Goal tiers (spec item 12, exact values)

| Goal (primary) | Seam paint | Zones | `outer_wall_acceleration` 2000 on cosmetic-heavy | Scarf (`seam_slope_type = all` + switch) on cosmetic-heavy without a seam zone | Ironing on a cosmetic flat top |
|---|---|---|---|---|---|
| `speed` | yes | yes | no | no | no |
| `balanced`, and no goal (fallback) | yes | yes | yes | yes | no |
| `quality` | yes | yes | yes | yes | yes (`topmost` when all of the cosmetic flat top is at the top, else `top`) |
| `strength`, `fit`, `watertight`, `cheap`, `light` | yes | yes | no | no | no |

A role key is added only when no layer above role defaults has it: explicit, the locked layer, the chosen variant, the goal's base point (spec precedence). `quality`'s own `outer_wall_speed = 100` is its "lower outer wall speed", so roles add no speed key.

## Review Focus

1. **A stale sidecar** (the 3MF rebuilt, the sidecar from the old build, or the other way round): `file_sha256` or the triangle count differs. Expected: the job is created without roles, `job_status` and the summary say so, the slice is today's. Test in Task 3 and Task 4.
2. **The owner's own key meets a role key** (`outer_wall_acceleration=5000` or `ironing_type="no ironing"` given explicitly): the owner's value is sliced, the role adds nothing for that key and the summary does not claim it. Test in Task 6.
3. **An older slice-agent** without `compile`: it answers `unknown job field: compile`. Expected: a Russian line telling the owner to update slice-agent, not a raw error. Test in Task 8.
4. **Roles off** (the shipped default) and a manifest without roles: the `/slice` job JSON is byte for byte today's (no `compile` key, no new overrides). Test in Task 8.
5. **A part with no `seam` faces**: nothing is blocked (blocking every cosmetic triangle would leave the seam placer no candidate and the seam anywhere). Test in Task 6.

---

### Task 1: Spike write-up in the repo, manifest reads `roles` and `rules`

**Files:**
- Create: `docs/print-quality-spike.md` (from `git show f403da8:docs/print-quality-spike.md`, unchanged)
- Modify: `src/bambu_mcp/manifest.py` (`Manifest`, `parse_manifest`)
- Test: `tests/test_manifest.py`

**Interfaces:**
- Produces: `Manifest.roles: str | None` (the sidecar's file name), `Manifest.rules: dict[str, dict[str, int]]` (empty when absent). `ROLES_SUFFIX = ".roles.json"`.

- [ ] **Step 1: Bring the spike write-up in**

Run: `git -C E:/Projects/wt-roles-spike show f403da8:docs/print-quality-spike.md > docs/print-quality-spike.md`
Expected: the file starts with `# Print quality: roles in a Bambu 3MF (spike before stage 3)`.

- [ ] **Step 2: Write the failing tests**

```python
def test_manifest_reads_roles_and_rules(part_manifest):  # the existing part fixture as a dict
    m = parse_manifest({**part_manifest, "roles": "box.roles.json",
                        "rules": {"bed_chamfer": {"edges": 4}, "teardrop": {"holes": 2}}})
    assert m.roles == "box.roles.json"
    assert m.rules == {"bed_chamfer": {"edges": 4}, "teardrop": {"holes": 2}}

def test_manifest_without_roles_is_as_before(part_manifest):
    m = parse_manifest(part_manifest)
    assert m.roles is None and m.rules == {}

@pytest.mark.parametrize("bad", ["../x.roles.json", "box.json", "", 5])
def test_manifest_refuses_a_bad_roles_name(part_manifest, bad):
    with pytest.raises(ManifestError, match="roles"):
        parse_manifest({**part_manifest, "roles": bad})

def test_manifest_drops_rule_counts_that_are_not_positive_ints(part_manifest):
    m = parse_manifest({**part_manifest, "rules": {"bed_chamfer": {"edges": 0}, "x": {"n": "2"}, "teardrop": {"holes": 1}}})
    assert m.rules == {"teardrop": {"holes": 1}}
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_manifest.py -k "roles or rules" -v`
Expected: FAIL (`Manifest` has no `roles`).

- [ ] **Step 4: Implement**

`roles` must match `NAME_RE`, end with `ROLES_SUFFIX`, not start with a dot. `rules` is tolerant (schema 1 readers ignore what they do not know): keep a rule only when it is an object whose values are ints > 0, at most 20 rules.

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_manifest.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add docs/print-quality-spike.md src/bambu_mcp/manifest.py tests/test_manifest.py
git commit -m "Manifest reads the role map name and the geometry rules"
```

---

### Task 2: Registry gains `outer_wall_acceleration` and `seam_slope_type`

**Files:**
- Modify: `src/slice_agent/runner.py` (`_checks`, `Overrides.args`)
- Modify: `src/bambu_mcp/messages.py` (the two setting lists at lines ~477 and ~496, Russian labels)
- Test: `tests/slice_agent/test_overrides.py`, `tests/test_messages.py`

**Interfaces:**
- Produces: override keys `outer_wall_acceleration` (int 500..20000, mm/s²) and `seam_slope_type` (`"none"`, `"external"`, `"all"`). `SEAM_SLOPE_TYPES`, `OUTER_WALL_ACCEL_RANGE = (500, 20000)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_outer_wall_acceleration_is_an_override():
    o = Overrides.parse({"outer_wall_acceleration": 2000}, "0.4")
    assert o.args() == ["--outer-wall-acceleration=2000"]

@pytest.mark.parametrize("bad", [100, 50000, 2000.5, True, "2000"])
def test_outer_wall_acceleration_bounds(bad):
    with pytest.raises(ValueError):
        Overrides.parse({"outer_wall_acceleration": bad}, "0.4")

def test_scarf_brings_its_switch():
    assert Overrides.parse({"seam_slope_type": "all"}, "0.4").args() == [
        "--seam-slope-type=all", "--override-filament-scarf-seam-setting=1"]

def test_no_scarf_sends_no_switch():
    assert Overrides.parse({"seam_slope_type": "none"}, "0.4").args() == ["--seam-slope-type=none"]
```

And in `tests/test_messages.py`: a settings line with both keys shows «ускорение внешней стенки 2000» and «скошенный шов».

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/slice_agent/test_overrides.py tests/test_messages.py -k "acceleration or scarf" -v`
Expected: FAIL with `unknown override`.

- [ ] **Step 3: Implement** the two validators in `_checks` and, in `Overrides.args`, the extra `--override-filament-scarf-seam-setting=1` right after a `seam_slope_type` other than `none`. The switch is never a key of its own (the spike: without it the scarf silently does nothing).

- [ ] **Step 4: Run the slice-agent and messages tests**

Run: `uv run pytest tests/slice_agent tests/test_messages.py tests/test_proposal.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/slice_agent/runner.py src/bambu_mcp/messages.py tests/slice_agent/test_overrides.py tests/test_messages.py
git commit -m "Overrides: outer wall acceleration and scarf seam with its switch"
```

---

### Task 3: Server role map: sidecar check and facts from the 3MF

**Files:**
- Create: `src/bambu_mcp/rolemap.py`
- Create: `tests/roles_fixtures.py` (builds a small cad-workshop style part: core 3MF + sidecar)
- Test: `tests/test_rolemap.py`

**Interfaces:**
- Consumes: `Manifest.file`, `Manifest.file_sha256` (Task 1).
- Produces:
  - `ROLES = ("bed", "mating", "thread", "cosmetic", "hidden", "seam")`, `FITS = ("press", "slide", "free")`, `SIDECAR_MAX_BYTES = 2 * 1024 * 1024`, `MAX_ZONES_READ = 1000`.
  - `class RoleMapError(ValueError)` (message safe to show).
  - `@dataclass(frozen=True) class Zone: role: str, fit: str | None, lo: tuple[float, float, float], hi: tuple[float, float, float], touches_cosmetic: bool`
  - `@dataclass(frozen=True) class RoleMap: triangles: int, ranges: dict[str, tuple[int, int]], areas_mm2: dict[str, float], zones: tuple[Zone, ...]` (one `[start, end)` range per role present: cad-workshop orders triangles by role).
  - `def parse_sidecar(data: bytes, manifest: Manifest) -> RoleMap`
  - `@dataclass(frozen=True) class RoleFacts: height_mm: float, cosmetic_share: float, seam_cover: float, cosmetic_bed_mm2: float, cosmetic_top_mm2: float, cosmetic_topmost_mm2: float`
  - `def role_facts(model_3mf: Path, rm: RoleMap) -> RoleFacts`
  - `ROLES_FILE = "roles.json"`, `FACTS_FILE = "roles-facts.json"`, `def save(folder: Path, sidecar: bytes, facts: RoleFacts) -> None`, `def load(folder: Path) -> tuple[RoleMap, RoleFacts] | None` (None when absent or unreadable, never raises).

- [ ] **Step 1: Write the fixture builder**

`tests/roles_fixtures.py`: `def part(tmp: Path, *, seam_side: bool = True, cosmetic_bottom: bool = False) -> tuple[Path, bytes, dict]` returns (3MF path, sidecar bytes, manifest dict). The part: a 20 × 20 × 30 mm box (12 triangles, one mesh object id 1, `Application` `cad-workshop`, the same XML shape as cad-workshop's `export.write_3mf`) whose triangles are in role order (`ROLES` order: bed, mating, thread, cosmetic, hidden, seam): bottom 2 `bed` (or `cosmetic` with `cosmetic_bottom`), then the other sides and the top `cosmetic`, then the 2 side triangles of -Y `seam` when `seam_side` (else `cosmetic`). The file is `<dir>/box.3mf`, the manifest dict has `name` "box", `file` "box.3mf" and no `roles` key (tests add it). Sidecar exactly as `cadlib/rolemap.write_role_map` writes it: `schema 1`, `file`, `file_sha256`, `triangles`, `faces` (`face`, `start`, `end`, `role`, `fit`, `area_mm2`, `reason`), `areas_mm2`, `zones` (one `mating`/`press` zone `[[4,4,0],[10,10,30]]`, `touches_cosmetic` false), `notes`.

- [ ] **Step 2: Write the failing tests**

```python
def test_sidecar_ranges_and_zones(tmp_path):
    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest))
    assert rm.triangles == 12
    assert rm.ranges["bed"] == (0, 2) and rm.ranges["cosmetic"] == (2, 10) and rm.ranges["seam"] == (10, 12)
    assert rm.zones[0].role == "mating" and rm.zones[0].fit == "press" and not rm.zones[0].touches_cosmetic

def test_sidecar_of_another_build_is_refused(tmp_path):
    _, sidecar, manifest = part(tmp_path)
    with pytest.raises(RoleMapError, match="other build"):
        parse_sidecar(sidecar, parse_manifest({**manifest, "file_sha256": "0" * 64}))

@pytest.mark.parametrize("change", [
    lambda d: d["faces"].reverse(),                              # not in role order
    lambda d: d["faces"][0].update(end=99),                      # past the triangles
    lambda d: d["faces"][0].update(role="pretty"),
    lambda d: d["zones"][0].update(bbox_mm=[[0, 0, 0], [1, 1, float("nan")]]),
    lambda d: d.update(schema=2),
])
def test_bad_sidecars_are_refused(tmp_path, change):
    _, sidecar, manifest = part(tmp_path)
    data = json.loads(sidecar); change(data)
    with pytest.raises(RoleMapError):
        parse_sidecar(json.dumps(data).encode(), parse_manifest(manifest))

def test_facts(tmp_path):
    path, sidecar, manifest = part(tmp_path, cosmetic_bottom=True)
    facts = role_facts(path, parse_sidecar(sidecar, parse_manifest(manifest)))
    assert facts.height_mm == pytest.approx(30)
    assert facts.seam_cover == pytest.approx(1.0)
    assert facts.cosmetic_bed_mm2 == pytest.approx(400)
    assert facts.cosmetic_top_mm2 == pytest.approx(400) and facts.cosmetic_topmost_mm2 == pytest.approx(400)
    assert 0.5 < facts.cosmetic_share < 1

def test_facts_refuse_a_triangle_count_mismatch(tmp_path):
    path, sidecar, manifest = part(tmp_path)
    data = json.loads(sidecar); data["triangles"] = 14; data["faces"][-1]["end"] = 14
    with pytest.raises(RoleMapError, match="triangles"):
        role_facts(path, parse_sidecar(json.dumps(data).encode(), parse_manifest(manifest)))

def test_save_and_load_round_trip(tmp_path):
    path, sidecar, manifest = part(tmp_path)
    rm = parse_sidecar(sidecar, parse_manifest(manifest)); facts = role_facts(path, rm)
    save(tmp_path / "job", sidecar, facts)
    assert load(tmp_path / "job") == (rm, facts) and load(tmp_path / "none") is None
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_rolemap.py -v`
Expected: FAIL (no module).

- [ ] **Step 4: Implement `parse_sidecar`**

Checks, each a `RoleMapError` in English: size ≤ `SIDECAR_MAX_BYTES`, UTF-8 JSON object, `schema == 1`, `file == manifest.file` and `file_sha256 == manifest.file_sha256` ("the role map is from another build"), `triangles` int > 0, `faces` cover `[0, triangles)` with no gap or overlap, roles in `ROLES` and in `ROLES` order (so each role is one run), `fit` in `FITS` or null, `zones` ≤ `MAX_ZONES_READ` with finite `bbox_mm` lo ≤ hi, `role` in `("mating", "thread")`. `areas_mm2` is summed from `faces` (the sidecar's own totals are not trusted).

- [ ] **Step 5: Implement `role_facts`**

One streaming pass over `3D/3dmodel.model` (`XMLPullParser`, elements cleared as read, the bounds of `readymade._scan` for member size). Refuse (`RoleMapError`) a model with `<components>`, more than one mesh object or a triangle count ≠ `rm.triangles`. Vertices into three `array('d')`. For each triangle in a role range: area and unit normal by cross product. Definitions:
- `height_mm`: max vertex z (cad-workshop's part stands on z = 0).
- `cosmetic_share`: cosmetic area / total area.
- `seam_cover`: the union of the z intervals of `seam` triangles with |n_z| < 0.5, divided by `height_mm` (0 without such triangles).
- `cosmetic_bed_mm2`: cosmetic triangles with n_z < -0.99 and every vertex z ≤ 0.05.
- `cosmetic_top_mm2`: cosmetic triangles with n_z > 0.99. `cosmetic_topmost_mm2`: those with every vertex z ≥ `height_mm` - 0.05.

- [ ] **Step 6: Implement `save` and `load`** (sidecar bytes verbatim, facts as JSON, both atomically via a temp name and `os.replace`).

- [ ] **Step 7: Run the tests**

Run: `uv run pytest tests/test_rolemap.py -v`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add src/bambu_mcp/rolemap.py tests/roles_fixtures.py tests/test_rolemap.py
git commit -m "Role map on the server: sidecar check and facts from the 3MF"
```

---

### Task 4: Intake keeps the sidecar with the job

**Files:**
- Modify: `src/bambu_mcp/jobs.py` (`_create` takes an optional sidecar reader, `create_job_from_path`, `create_job_from_files`, `create_job_from_bytes`, `JobUpload` optional part `roles`)
- Modify: `src/slice_agent/app.py` (route `GET /models/{id}/roles`, before the generic `/models/{id}/{kind}` route)
- Modify: `src/bambu_mcp/slicer.py` (`SliceClient.fetch_model_roles`)
- Modify: `src/bambu_mcp/service.py` (`_pc_job` fetches the roles when the manifest names them)
- Test: `tests/test_jobs.py`, `tests/slice_agent/test_app.py`, `tests/test_slicer.py`, `tests/test_service.py`

**Interfaces:**
- Consumes: `rolemap.parse_sidecar`, `role_facts`, `save` (Task 3).
- Produces: a job folder holds `roles.json` + `roles-facts.json` when the role map checked out. `jobs.ROLES_NOTE_FILE = "roles-note.txt"`: one English line saying why a named role map was not kept (absent, refused). `async def fetch_model_roles(self, model: str) -> bytes | None` (None: the agent has none or is older, HTTP 404).

- [ ] **Step 1: Write the failing tests**

```python
def test_path_intake_keeps_the_role_map(tmp_path, store, settings):
    path, sidecar, manifest = part(tmp_path / "out")
    (tmp_path / "out" / "box.roles.json").write_bytes(sidecar)
    write_manifest(tmp_path / "out" / "box.print.json", {**manifest, "roles": "box.roles.json"})
    job = create_job_from_path(store, settings, tmp_path / "out" / "box.print.json", tmp_path)
    assert rolemap.load(job_dir(settings, job.id)) is not None

def test_stale_role_map_makes_a_plain_job(tmp_path, store, settings):
    ...  # sidecar from another build (file_sha256 changed)
    job = create_job_from_path(...)
    assert rolemap.load(job_dir(settings, job.id)) is None
    assert "another build" in (job_dir(settings, job.id) / ROLES_NOTE_FILE).read_text()

def test_missing_role_map_file_makes_a_plain_job(...): ...  # manifest names it, the file is not there

def test_role_map_outside_the_root_is_not_read(...): ...    # a link out of the allowed root: plain job, note

def test_upload_takes_an_optional_roles_part(...): ...       # JobUpload: manifest, file, roles -> kept
```

Agent: `GET /models/<id>/roles` answers the file the model's manifest names (capped at `SIDECAR_MAX_BYTES`, inside the model's `out`), 404 when the manifest names none. Client: 404 → None, 200 → bytes, over the cap → `FetchError`. Service: `_pc_job` with a manifest naming roles stores them, without → plain job as today.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_jobs.py tests/slice_agent/test_app.py tests/test_slicer.py -k roles -v`
Expected: FAIL.

- [ ] **Step 3: Implement.** A role map problem never refuses the job (anti-goal "plain parts no worse"): the job is created, the note written, a log line at INFO. The facts pass runs inside the intake thread (`asyncio.to_thread` already wraps `create_job_from_files`).

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_jobs.py tests/slice_agent/test_app.py tests/test_slicer.py tests/test_service.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/bambu_mcp/jobs.py src/slice_agent/app.py src/bambu_mcp/slicer.py src/bambu_mcp/service.py tests/
git commit -m "Jobs keep a part's role map from every intake path"
```

---

### Task 5: Store migration 24 and the `roles_default` setting

**Files:**
- Modify: `src/bambu_mcp/store/schema.sql`, `src/bambu_mcp/store/db.py` (`_SCHEMA_VERSION = 24`, migration, `update_job`/`transition_job` accept `compile_json`), `src/bambu_mcp/store/models.py` (`Job.compile_json: str | None = None`)
- Modify: `src/bambu_mcp/config.py` (`Settings.roles_default: bool = False`, read from `roles_default` in the TOML)
- Test: `tests/store/test_db.py`, `tests/test_config.py`

**Interfaces:**
- Produces: `Job.compile_json`: the owner's compiler choices for the job, `{"roles": bool | null, "copies": int | null, "tower": bool | null}`, null column = none made. `Settings.roles_default`.

- [ ] **Step 1: Write the failing tests**: a v23 database migrates to 24 with `compile_json` NULL on old rows. `update_job(id, compile_json='{"roles": true}')` round-trips. `roles_default` reads `true`/`false`, refuses a non-bool, defaults to False.
- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/store/test_db.py tests/test_config.py -k "compile or roles" -v` → FAIL.
- [ ] **Step 3: Implement** (the migration pattern of v23 in `db.py`).
- [ ] **Step 4: Run**: `uv run pytest tests/store tests/test_config.py -q` → PASS.
- [ ] **Step 5: Commit**: `git commit -m "Store migration 24: a job's compiler choices, roles_default setting"`

---

### Task 6: The compiler plan (server, pure)

**Files:**
- Create: `src/bambu_mcp/compiler.py`
- Test: `tests/test_compiler.py`

**Interfaces:**
- Consumes: `RoleMap`, `RoleFacts` (Task 3), the registry keys (Task 2).
- Produces:
  - Constants: `ZONE_WALLS = 4`, `MAX_ZONES = 64`, `COSMETIC_HEAVY = 0.5`, `SEAM_COVER_MIN = 0.9`, `OUTER_ACCEL_COSMETIC = 2000`, `SCARF = "all"`, `IRON_MIN_MM2 = 100.0`, `TOWER_MM = 15.0`, `MAX_COPIES = 4`.
  - `@dataclass(frozen=True) class Small: copies: int = 1, tower: bool = False`
  - `@dataclass(frozen=True) class RolePlan: overrides: dict[str, object], directive: dict | None, lines: tuple[str, ...]`
  - `def plan_roles(rm: RoleMap | None, facts: RoleFacts | None, *, goal: str, settings: Mapping[str, object], fixed: Collection[str], file_sha256: str, height_mm: float, small: Small = Small()) -> RolePlan`

  `goal` is the primary goal key (`"fallback"` counts as `balanced`). `settings` are the resolved settings (for `wall_loops`). `fixed` are the keys of the layers above role defaults. `rm`/`facts` None: no roles (only `small` can make a directive). `lines` are Russian fragments for the summary line (Task 8). `directive` is None when there is nothing to do in the 3MF.

  Directive (the slice-agent's contract, Task 7):
  ```json
  {"file_sha256": "<hex>", "triangles": 12,
   "paint": {"enforce": [[10, 12]], "block": [[2, 10]]},
   "modifiers": [{"min": [1.0, 1.0, -3.0], "max": [13.0, 13.0, 33.0], "wall_loops": 4}],
   "copies": 1, "tower": null}
  ```
  `triangles` is null when `rm` is None (no paint, no modifiers then). `tower`: `{"size_mm": 15.0, "height_mm": h}`.

- [ ] **Step 1: Write the failing tests**

```python
def plan(rm_facts, goal="balanced", settings=None, fixed=(), **kw):
    rm, facts = rm_facts
    return plan_roles(rm, facts, goal=goal, settings=settings or {"wall_loops": 2}, fixed=fixed,
                      file_sha256="a" * 64, height_mm=30.0, **kw)

def test_speed_paints_and_reinforces_only(seam_part):
    p = plan(seam_part, goal="speed")
    assert p.overrides == {}
    assert p.directive["paint"] == {"enforce": [[10, 12]], "block": [[2, 10]]}
    assert p.directive["modifiers"][0]["wall_loops"] == 4

def test_balanced_adds_acceleration_not_scarf_when_a_seam_zone_exists(seam_part):
    assert plan(seam_part).overrides == {"outer_wall_acceleration": 2000}

def test_balanced_scarf_without_a_seam_zone(plain_cosmetic_part):
    p = plan(plain_cosmetic_part)
    assert p.overrides == {"outer_wall_acceleration": 2000, "seam_slope_type": "all"}
    assert p.directive is None or p.directive["paint"]["block"] == []   # Review Focus 5

def test_quality_irons_a_cosmetic_flat_top(seam_part):
    assert plan(seam_part, goal="quality").overrides["ironing_type"] == "topmost"

def test_owner_keys_win(seam_part):                                      # Review Focus 2
    p = plan(seam_part, goal="quality", fixed={"outer_wall_acceleration", "ironing_type"})
    assert "outer_wall_acceleration" not in p.overrides and "ironing_type" not in p.overrides
    assert not any("разглаж" in line or "ускорен" in line for line in p.lines)

def test_zones_never_lower_walls(seam_part):
    assert plan(seam_part, settings={"wall_loops": 4}).directive["modifiers"] == []

def test_zone_touching_a_cosmetic_face_is_skipped_and_counted(touching_zone_part):
    p = plan(touching_zone_part)
    assert p.directive["modifiers"] == [] and any("задевают видимую грань" in l for l in p.lines)

def test_not_cosmetic_heavy_gets_no_role_settings(mostly_hidden_part):
    assert plan(mostly_hidden_part, goal="quality").overrides == {}

def test_strength_keeps_its_own_logic(seam_part):
    assert plan(seam_part, goal="strength").overrides == {}

def test_small_choice_without_roles():
    p = plan_roles(None, None, goal="balanced", settings={}, fixed=(), file_sha256="a" * 64,
                   height_mm=8.0, small=Small(tower=True))
    assert p.directive["triangles"] is None and p.directive["tower"] == {"size_mm": 15.0, "height_mm": 8.0}

def test_nothing_to_do_is_no_directive():
    assert plan_roles(None, None, goal="balanced", settings={}, fixed=(), file_sha256="a" * 64,
                      height_mm=8.0) == RolePlan({}, None, ())
```

The fixtures (`seam_part`, `plain_cosmetic_part`, `touching_zone_part`, `mostly_hidden_part`) build `RoleMap`/`RoleFacts` values directly in `tests/test_compiler.py`.

- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/test_compiler.py -v` → FAIL.

- [ ] **Step 3: Implement** by the goal tier table above. Rules the table does not say:
  - `enforce`: the `seam` and `hidden` ranges. `block`: the `cosmetic` range only when `facts.seam_cover ≥ SEAM_COVER_MIN`.
  - Modifiers: zones in sidecar order, `touches_cosmetic` skipped, the first `MAX_ZONES` kept, the rest counted as skipped, none at all when the resolved `wall_loops ≥ ZONE_WALLS`.
  - Ironing: `topmost` when `cosmetic_topmost_mm2 ≥ IRON_MIN_MM2` and it is ≥ 95 % of `cosmetic_top_mm2`, else `top` when `cosmetic_top_mm2 ≥ IRON_MIN_MM2`.
  - `small.copies` clamped to `1..MAX_COPIES`.
  - Line fragments (exact copy): «шов в канале» (a `seam` range painted), «шов в скрытых гранях» (only `hidden`), «скошенный шов», «внешняя стенка плавнее (ускорение 2000)», «разглаживание верха», «4 стенки у отверстий и резьбы ({n})», «{n} зон без стенок: задевают видимую грань», «{n} зон без стенок: больше 64», «{n} копии на пластине», «башня для охлаждения».

- [ ] **Step 4: Run**: `uv run pytest tests/test_compiler.py -v` → PASS.
- [ ] **Step 5: Commit**: `git commit -m "Compiler plan: roles and goal to overrides and a 3MF directive"`

---

### Task 7: Slice-agent compiles the work copy

**Files:**
- Create: `src/slice_agent/compile.py`
- Modify: `src/slice_agent/app.py` (`_KNOWN` gains `compile`, `parse_job` parses it into `Job.directive`, `_slice_sync` passes it), `src/slice_agent/runner.py` (`slice_isolated(..., directive=None)`)
- Modify: the slice-agent CLI (`slice_agent.app:main`, beside its `flatten` subcommand) with `slice-agent compile <in.3mf> <directive.json> <out.3mf>` for the owner's GUI check and the gate
- Test: `tests/slice_agent/test_compile.py`, `tests/slice_agent/test_app.py`, `tests/slice_agent/test_runner.py`

**Interfaces:**
- Consumes: the directive of Task 6.
- Produces: `class DirectiveError(ValueError)`, `@dataclass(frozen=True) class Directive` (fields as the JSON), `def parse_directive(raw: object) -> Directive`, `def write_work_copy(src: Path, d: Directive, dest: Path) -> None`. `COMPILED_NAME = "compiled.3mf"` in the work dir.

- [ ] **Step 1: Write the failing tests**

```python
def test_directive_limits():
    for bad in [{"file_sha256": "x"}, {**OK, "copies": 9}, {**OK, "modifiers": [{"min": [0, 0, 0], "max": [1, 1, 1], "wall_loops": 11}]},
                {**OK, "paint": {"enforce": [[4, 2]], "block": []}}, {**OK, "unknown": 1}]:
        with pytest.raises(DirectiveError):
            parse_directive(bad)

def test_paint_lands_on_the_ranges(tmp_path):
    src, _, _ = part(tmp_path)
    write_work_copy(src, parse_directive(directive_for(src, enforce=[[10, 12]], block=[[2, 10]])), tmp_path / "c.3mf")
    tris = triangles_of(tmp_path / "c.3mf")      # helper: [(v1, v2, v3, paint_seam or None)] of the part object
    assert [t[3] for t in tris] == [None, None] + ["8"] * 8 + ["4", "4"]

def test_modifier_and_settings_config(tmp_path):
    ...  # one modifier: a 12-triangle box object in 3D/Objects/object_1.model, a component per volume,
         # model_settings.config: the part `normal_part`, the box `modifier_part` with wall_loops 4,
         # no print key on the <object> (D1). Application stays "cad-workshop". The rels file exists.

def test_copies_and_tower(tmp_path):
    ...  # copies 3: three build items of the part object. tower: one more object, a 15 x 15 x h box, name "tower".

def test_wrong_file_or_triangle_count_is_refused(tmp_path):
    ...  # directive sha != sha256(src) -> DirectiveError("not the uploaded file"), triangles 14 -> DirectiveError

def test_compiled_copy_reads_as_today(tmp_path):
    ...  # bambu_mcp.readymade.read_3mf on the compiled bytes: one plate, the part's size within 0.01 mm
```

App: a job with `compile` slices `compiled.3mf` from the work dir (the stub `popen` sees it as the last argv), a bad `compile` is a 422 `bad_request` with the `DirectiveError` text, a job without `compile` builds today's argv exactly.

- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/slice_agent -k "compile or directive" -v` → FAIL.

- [ ] **Step 3: Implement `parse_directive`**: unknown keys refused, `paint` at most 12 ranges each `0 ≤ s < e ≤ triangles`, `modifiers` at most 64 with finite coordinates within ±1000 mm and `wall_loops` in `WALL_LOOPS_RANGE`, `copies` 1..4, `tower` null or `size_mm` 5..30 and `height_mm` 1..400, `triangles` null only without paint and modifiers.

- [ ] **Step 4: Implement `write_work_copy`**: check the sha256 of `src`. Stream the input's mesh (`iterparse`, cleared as read) into `3D/Objects/object_1.model` as object 1, adding `paint_seam` per range. Modifier and tower boxes as further objects there. Root `3D/3dmodel.model`: one object with a `<component p:path=...>` per volume, a tower object of its own, one build item per copy (x offset by the part's width + 5 mm, `--arrange 1` places them anyway), the tower's item. Copy the input's `Application` metadata and `[Content_Types].xml`, write `3D/_rels/3dmodel.model.rels` and `Metadata/model_settings.config` (object `name`, `extruder` 1, parts with `subtype` and `name`, modifiers with `wall_loops`). Layout as in `spike/roles-3mf/make_3mf.py write_3mf` at `f403da8`, read for the element shape only.

- [ ] **Step 5: Wire it in**: `slice_isolated` writes the work copy before `run_slice` when a directive is given and builds the command with `input_3mf = work / COMPILED_NAME`. A `DirectiveError` there is a failed slice with its text as `detail`.

- [ ] **Step 6: Run**: `uv run pytest tests/slice_agent -q` → PASS.

- [ ] **Step 7: Check against the real CLI on the PC** (needs Studio, not run in CI): build the fixture part through `slice-agent compile`, slice it with `slice_isolated` and read the G-code with the spike's reader (`make_3mf.py analyze` approach): the seam starts of the outer wall sit in the `seam` triangles on every layer, and 4 walls cross the modifier box. Open the compiled 3MF in the Studio GUI: it opens without a warning, the paint and the modifier show (anti-goal). Note the result in the PR description.

- [ ] **Step 8: Commit**: `git commit -m "slice-agent compiles a part's work copy: seam paint, modifiers, copies, tower"`

---

### Task 8: Service wiring, summary line, passport

**Files:**
- Modify: `src/bambu_mcp/slicer.py` (`SliceRequest.compile: Mapping | None = None`, in `to_json` only when not None)
- Modify: `src/bambu_mcp/service.py` (`_plan` computes the role plan, `SlicePlan.role_plan`, `_slice_once` sends `{**plan.settings, **role_plan.overrides}` and the directive, `_finish` stores `result["compiler"]`, `_slice_snapshot` copies it, `OLD_AGENT_COMPILE_TEXT`)
- Modify: `src/bambu_mcp/messages.py` (`compiler_line`, `render_sliced(..., compiler=None)`)
- Modify: `src/bambu_mcp/passport.py` (`"compiler"` from the snapshot)
- Test: `tests/test_service.py`, `tests/test_messages.py`, `tests/test_passport.py`, `tests/test_slicer.py`

**Interfaces:**
- Consumes: `plan_roles`, `Small` (Task 6), `rolemap.load` (Task 3), `Job.compile_json`, `Settings.roles_default` (Task 5), `Manifest.rules` (Task 1).
- Produces:
  - `def roles_on(job: Job, settings: Settings) -> bool` (the job's `compile_json["roles"]` when not null, else `roles_default`).
  - `result_json["compiler"] = {"roles": bool, "overrides": {...}, "directive": {...} | None, "lines": [...], "rules": {...}}`. `settings_json` keeps the settings without role overrides, so a later job's "last job" layer never inherits a role key.
  - `RULE_LABELS = {"bed_chamfer": "фаска по низу ({n})", "teardrop": "каплевидные отверстия ({n})", "sacrificial_bridge": "жертвенный мостик ({n})", "overhang_chamfer": "фаски вместо скруглений ({n})"}`, an unknown rule shows by its name.
  - `def compiler_line(compiler: Mapping | None) -> str | None`: «🧩 Компилятор: » + the fragments joined by «, », None with none. A job with a role map but roles off adds «роли детали не применены (выключены)». A job with a roles note (Task 4) adds «роли детали не прочитаны».
  - `OLD_AGENT_COMPILE_TEXT = "slice-agent на ПК старый: обнови его, чтобы применить роли детали"`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_roles_off_sends_todays_job(service_with_role_job):            # Review Focus 4
    svc, job = service_with_role_job(roles_default=False)
    await svc.slice_job(job.id)
    sent = json.loads(svc.slicer.requests[-1].to_json())
    assert "compile" not in sent and "outer_wall_acceleration" not in sent["overrides"]

async def test_roles_on_sends_the_directive_and_keeps_settings_clean(service_with_role_job):
    svc, job = service_with_role_job(roles_default=True)
    await svc.slice_job(job.id)
    sent = json.loads(svc.slicer.requests[-1].to_json())
    assert sent["compile"]["paint"]["enforce"] == [[10, 12]]
    assert sent["overrides"]["outer_wall_acceleration"] == 2000
    done = svc.store.job(job.id)
    assert "outer_wall_acceleration" not in json.loads(done.settings_json)
    assert json.loads(done.result_json)["compiler"]["lines"]

async def test_old_agent_gets_a_clear_line(service_with_role_job):           # Review Focus 3
    svc, job = service_with_role_job(roles_default=True, agent_answer=(422, "unknown job field: compile"))
    await svc.slice_job(job.id)
    assert OLD_AGENT_COMPILE_TEXT in svc.notifier.last_text

async def test_readymade_job_never_compiles(service_with_readymade_job):     # spec item 9
    svc, job = service_with_readymade_job(roles_default=True)
    await svc.slice_job(job.id)
    assert "compile" not in json.loads(svc.slicer.requests[-1].to_json())

def test_compiler_line():
    assert compiler_line({"lines": ["шов в канале"], "rules": {"bed_chamfer": {"edges": 4}}}) == \
        "🧩 Компилятор: шов в канале, фаска по низу (4)"
    assert compiler_line(None) is None

def test_passport_shows_the_compiler(...): ...   # the print's snapshot carries "compiler", the passport returns it
```

The summary shows `compiler_line` for any job whose manifest has rules, roles or not.

- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/test_service.py tests/test_messages.py tests/test_passport.py -k "compiler or roles or compile" -v` → FAIL.
- [ ] **Step 3: Implement.** `fixed` in `_plan` is the union of the keys of explicit (stored and given), `layer_lock`, the variant and the goal base point. `height_mm` is the manifest plate's object `bbox_mm[2]` (facts' `height_mm` when the role map is there). Kits never get a role plan.
- [ ] **Step 4: Run**: `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit**: `git commit -m "Slices carry the compiler plan, the summary says what it did"`

---

### Task 9: Cooling slowdown in the linter, the small-parts offer

**Files:**
- Modify: `src/slice_agent/lint.py` (per-layer time, `cooling_layers`, `layer_time_s`)
- Modify: `src/bambu_mcp/slicer.py` (`_lint_plate` keeps the two new fields)
- Modify: `src/bambu_mcp/messages.py` (`small_part_line`, `small_part_buttons(job_id)`), `src/bambu_mcp/service.py` (buttons on the summary, `_on_job_press` for `job:<id>:copies:<n>` and `job:<id>:tower`, `slice_job(..., small=...)` stores `compile_json`)
- Test: `tests/slice_agent/test_lint.py`, `tests/test_messages.py`, `tests/test_service.py`

**Interfaces:**
- Produces: lint plate keys `cooling_layers: int`, `layer_time_s: float | None` (median, first `skip` layers out, as `slowed_layers`). `SMALL_SHARE = 0.3`. Buttons `job:<id>:copies:2`, `job:<id>:copies:4`, `job:<id>:tower` with texts «2 копии», «4 копии», «Башня».

- [ ] **Step 1: Write the failing tests**

```python
def test_cooling_layers_are_counted(tmp_path):
    # synthetic gcode.3mf (the lint tests' builder): 20 layers, slow_down_layer_time 8,
    # outer_wall_speed 200, line width 0.42, layer 0.2, flow limit 21 (expected outer speed min(200, 250) = 200 mm/s);
    # layers 2-19 take 8.1 s with outer wall F1200 (20 mm/s), layers 0-1 take 3 s at F12000
    found = lint_plate(path, 1)
    assert found["cooling_layers"] == 18 and found["layer_time_s"] == pytest.approx(8.1, abs=0.05)

def test_a_large_part_has_no_cooling_layers(tmp_path):
    ...  # every layer 30 s at the expected speed -> cooling_layers 0

def test_small_part_offer(service_with_lint):
    svc, job = service_with_lint({"1": {"layers": 100, "cooling_layers": 64, ...}})
    text, buttons = svc.last_summary
    assert "Мелкая деталь: 64 % слоёв замедлены для охлаждения" in text
    assert [b.id for b in buttons[-1]] == [f"job:{job.id}:copies:2", f"job:{job.id}:copies:4", f"job:{job.id}:tower"]

def test_offer_press_reslices_with_the_choice(service_with_lint):
    ...  # press copies:4 -> compile_json {"copies": 4}, a slice starts, the request's directive has copies 4

def test_no_offer_for_a_kit_or_under_the_share(...): ...
```

- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/slice_agent/test_lint.py tests/test_service.py -k "cooling or small" -v` → FAIL.
- [ ] **Step 3: Implement the count.** Layer time: the sum of `length / F` over the layer's G1/G2/G3 moves, travel included (F modal). A layer is cooling-slowed when its time ≥ 0.95 × `slow_down_layer_time` (the filament's, the index `_filament_index` gives) and its outer wall speed < `SLOW_BELOW` × min(`outer_wall_speed`[0], flow limit / (`outer_wall_line_width` × `layer_height`)). Missing settings: `cooling_layers` 0.
- [ ] **Step 4: Implement the offer**: only a part, one filament, `cooling_layers / layers ≥ SMALL_SHARE`, and the job's current choice is not already copies or a tower. The press is the owner's choice per job, never applied unasked.
- [ ] **Step 5: Run**: `uv run pytest -q` → PASS.
- [ ] **Step 6: Commit**: `git commit -m "Linter counts cooling slowdown, the summary offers copies or a tower"`

---

### Task 10: Plate tip from a cosmetic bed face

**Files:**
- Modify: `src/bambu_mcp/service.py` (`_proposal` tips), `src/bambu_mcp/messages.py` (`plate_tip`)
- Test: `tests/test_service.py`, `tests/test_messages.py`

**Interfaces:**
- Consumes: `RoleFacts.cosmetic_bed_mm2` (Task 3), `Store.plates()`.
- Produces: `SMOOTH_PLATES = ("Smooth PEI Plate", "Cool Plate", "High Temp Plate", "Engineering Plate")`, `BED_COSMETIC_MIN_MM2 = 100.0`, `def plate_tip(facts: RoleFacts | None, plate_type: str, plates: Sequence[Plate], explicit: Collection[str]) -> str | None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_tip_names_an_owned_smooth_plate():
    tip = plate_tip(facts(cosmetic_bed_mm2=400), "Textured PEI Plate",
                    [Plate(1, "Текстура", "Textured PEI Plate", True), Plate(2, "Гладкая", "Smooth PEI Plate", False)], ())
    assert tip == "Низ детали виден: на пластине «Гладкая» он выйдет гладким."

def test_tip_without_a_smooth_plate():
    assert plate_tip(facts(cosmetic_bed_mm2=400), "Textured PEI Plate", [Plate(1, "Т", "Textured PEI Plate", True)], ()) == \
        "Низ детали виден: на текстурной пластине он выйдет с текстурой."

@pytest.mark.parametrize("case", ["no facts", "small bed area", "already smooth", "owner chose the plate"])
def test_no_tip(case): ...
```

- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/test_messages.py -k plate_tip -v` → FAIL.
- [ ] **Step 3: Implement**; the tip shows whether roles are on or off (it changes nothing by itself). Plates ordered default first, then by id.
- [ ] **Step 4: Run**: `uv run pytest tests/test_messages.py tests/test_service.py -q` → PASS.
- [ ] **Step 5: Commit**: `git commit -m "Proposal suggests a smooth plate when the part's bottom is seen"`

---

### Task 11: Role-aware evaluation and the MCP parameters

**Files:**
- Modify: `src/bambu_mcp/evaluation.py` (`candidates(..., facts=None)`), `src/bambu_mcp/service.py` (`_slice_variants` sends each variant's own role plan, `evaluate` passes the facts)
- Modify: `src/bambu_mcp/mcp_server.py` (`slice_job` and `evaluate_job` gain `roles: bool | None = None`, `slice_job` gains `copies: int | None = None` and `tower: bool | None = None`, docstrings, the four hints stay declared), `job_status` shows `compile_json` and `result.compiler.lines`
- Test: `tests/test_evaluation.py`, `tests/test_service.py`, `tests/test_mcp_server.py`

**Interfaces:**
- Consumes: `plan_roles` (Task 6), the service helpers of Task 8 and 9.
- Produces: with `facts` given, a grid point that irons is dropped unless `cosmetic_top_mm2 ≥ IRON_MIN_MM2`. Without `facts` the grid is today's.

- [ ] **Step 1: Write the failing tests**

```python
def test_quality_grid_drops_ironing_without_a_cosmetic_top():
    pts = candidates("quality", {}, BASE, None, "0.4", facts=facts(cosmetic_top_mm2=0))
    assert all(p.get("ironing_type", "no ironing") == "no ironing" for p in pts)

def test_quality_grid_keeps_ironing_without_facts():
    assert any(p.get("ironing_type") == "top" for p in candidates("quality", {}, BASE, None, "0.4"))

async def test_each_variant_carries_its_role_plan(...):   # a variant with wall_loops 4 sends no modifiers, one with 2 sends them
    ...

async def test_mcp_slice_job_roles_flag_is_stored(...):   # roles=True -> compile_json {"roles": true}, copies=9 -> ValueError text
    ...
```

- [ ] **Step 2: Run them to see them fail**: `uv run pytest tests/test_evaluation.py tests/test_mcp_server.py -k "roles or ironing or compile" -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run**: `uv run pytest -q` → PASS.
- [ ] **Step 5: Commit**: `git commit -m "Evaluation slices variants with their role plan, MCP roles, copies and tower"`

---

### Task 12: Time gate, docs, changelog fragment

**Files:**
- Create: `scripts/roles_time_gate.py`
- Create: `docs/part-compiler.md` (English: what the back end does, the directive, the decisions D1-D7, how to switch roles on)
- Create: `changes/feat-part-compiler-backend.md`
- Modify: `README.md` or the configuration doc where settings are listed (`roles_default`)

**Interfaces:**
- Consumes: `rolemap`, `compiler.plan_roles`, `runner.slice_isolated`, `slice_agent.output.read_output`, `slice_agent.config.load_config`.
- Produces: `uv run python scripts/roles_time_gate.py <folder>...` on the PC: for each folder's `<name>.print.json` with a role map, slices with the `balanced` base point without and with roles (one at a time, waiting while any `bambu-studio.exe` runs, as the spike did), prints `name, minutes plain, minutes roles, ratio`, exits 1 when a ratio is above 1.10.

- [ ] **Step 1: Write the script** (no unit test: it drives the real CLI; its pieces are tested in Tasks 3, 6, 7).
- [ ] **Step 2: Run it on the PC** on the quality coupons built by cad-workshop dev with roles (`calibration/quality-*`, built with `uv run cad.py build <folder> --print-ready` in `E:/Projects/cad-workshop`, the owner's checkout, read only):
  Run: `uv run python scripts/roles_time_gate.py E:/Projects/cad-workshop/calibration/quality-seam E:/Projects/cad-workshop/calibration/quality-wall E:/Projects/cad-workshop/calibration/quality-small`
  Expected: a table and exit 0. Paste the table into `docs/part-compiler.md` and the PR. A ratio over 1.10 is reported to the owner, `roles_default` stays false either way (switching it on is the owner's word after the gate and a print).
- [ ] **Step 3: Write the changelog fragment** (`### Added`: role map intake, compiler plan, slice-agent work copy and `compile` job field, `GET /models/{id}/roles`, override keys `outer_wall_acceleration` and `seam_slope_type`, linter `cooling_layers`/`layer_time_s`, small-parts offer, plate tip, summary line, `roles_default` setting, store migration 24, MCP `roles`/`copies`/`tower`. `### Changed`: evaluation drops ironing variants of a part whose role map shows no cosmetic flat top).
- [ ] **Step 4: Full verification**

Run: `uv run pytest -q` then `uv run ruff check src tests scripts` then `uv run ruff format --check src tests scripts`
Expected: all pass, no findings.

- [ ] **Step 5: Commit**: `git commit -m "Part compiler: time gate script, docs, changelog fragment"`

- [ ] **Step 6: PR** (on the owner's word only): push `feat/part-compiler-backend`, PR into `dev` naming D1-D7 for review, the gate table, and the Task 7 GUI and G-code check. Deploy to workshop and the PC is a separate step, each with the owner's OK (workshop-server skill). A deployed slice-agent must go first or with the service: the service only sends `compile` when roles are on, and those are off by default.
