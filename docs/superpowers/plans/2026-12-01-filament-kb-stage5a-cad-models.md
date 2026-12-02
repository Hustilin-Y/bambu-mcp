# Filament KB stage 5, part A: calibration models in cad-workshop — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A temperature tower and a retraction test model in cad-workshop, and a `calibration` block in
the print manifest of those models and of every fit coupon, so bambu-mcp knows which value each
section or print carries.

**Architecture:** Two new model folders under `calibration/`, built like any model (`cad.py build
<folder> --print-ready --set NAME=VALUE`). A small `cadlib/calibration.py` builds and checks the
manifest block; `cadlib/manifest.build_manifest` gains an optional `calibration` argument; `cad.py`
passes the model's `CALIBRATION(p)` (or the coupon's samples) into it. No slicer knowledge in the
CAD repo: the block only names the variable and the values.

**Tech Stack:** Python 3.12, uv, build123d, trimesh, pytest.

**Spec:** bambu-mcp repo, `docs/superpowers/specs/2026-12-01-filament-knowledge-base-design.md`,
section 7 "Stage 5 decisions" (items 2, 3, 4, 5, 6, 15). This plan runs in the **cad-workshop** repo
(on the PC: `E:\Projects\cad-workshop`, local `main` is stale, branch from `origin/dev`).

## Global Constraints

- Branch from `dev`, PR into `dev`; changelog fragment `changes/<branch>.md` (Keep a Changelog headings).
- Everything in the repo in English. Never commit unless the owner allowed it in this run.
- Model parameters are module-level names in mm (or °C) at the top of `model.py`; tolerances and
  printer facts come from `printer.toml` (CLAUDE.md:21).
- Each new model folder gets a README with a short change history (CLAUDE.md:54).
- Run `uv run cad.py build --all` and `uv run pytest -q` after any change to `cadlib` (CLAUDE.md:53).
- Manifest stays `schema` 1. The new top-level key `calibration` is optional; a manifest without
  it is byte-for-byte as before (existing fixtures unchanged).
- Geometry is our own, from the facts of proven designs, never a copied model file.

## Manifest block (the contract bambu-mcp reads)

```json
"calibration": {
  "test": "temp_tower" | "retraction" | "fit",
  "variable": "nozzle_temperature" | "filament_retraction_length" | "filament_retraction_speed" | "<printer.toml key>",
  "sections": [{"z_from_mm": 0.0, "z_to_mm": 11.0, "value": 250}, ...],   // temp_tower only
  "value": 0.6,                                                           // retraction only
  "samples": [{"label": ".05", "value": 0.05}, ...]                        // fit only
}
```

Exactly one of `sections`, `value`, `samples`, matching `test`. Sections are contiguous, ordered
bottom-up, cover the model's full height. Values are numbers (int for temperatures).

## Review Focus

1. `--set BLOCKS=1` or `STEP_C=0`: the build must fail with a clear message, not write a manifest.
2. A tower whose bottom value minus `(BLOCKS-1)*STEP_C` drops under 150 °C: refused by `_validate`.
3. `--set VALUE=0` for retraction length is valid (a 0 mm test print) and its label reads "0.0".
4. A coupon with `stepped=False` (leak, bend, snap) must not get a `calibration` block.
5. The tower's section boundaries must match the geometry (the label of block i lies inside section i).

---

### Task A1: `calibration` manifest block and coupon samples

**Files:**
- Create: `cadlib/calibration.py`
- Modify: `cadlib/manifest.py` (`build_manifest`, add keyword `calibration: dict | None = None`)
- Modify: `cad.py` (`_write_print_manifest`, `cmd_coupon`)
- Test: `tests/test_calibration_block.py`, extend `tests/test_coupon.py`

**Interfaces:**
- Produces: `cadlib.calibration.block(test: str, variable: str, *, sections: list[dict] | None = None,
  value: float | None = None, samples: list[dict] | None = None) -> dict` (raises `ValueError`).
- Produces: `TESTS = ("temp_tower", "retraction", "fit")`.
- Produces: a model module may define `CALIBRATION(p) -> dict` (result of `block`); `cad.py` calls it
  after a successful build and passes it to `build_manifest(calibration=...)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_block_tower_sections_contiguous():
    b = block("temp_tower", "nozzle_temperature",
              sections=[{"z_from_mm": 0, "z_to_mm": 11, "value": 250},
                        {"z_from_mm": 11, "z_to_mm": 21, "value": 245}])
    assert b == {"test": "temp_tower", "variable": "nozzle_temperature",
                 "sections": [{"z_from_mm": 0.0, "z_to_mm": 11.0, "value": 250},
                              {"z_from_mm": 11.0, "z_to_mm": 21.0, "value": 245}]}

def test_block_refuses_gap_and_wrong_shape():
    with pytest.raises(ValueError):   # gap between sections
        block("temp_tower", "nozzle_temperature", sections=[{"z_from_mm": 0, "z_to_mm": 10, "value": 250},
                                                            {"z_from_mm": 11, "z_to_mm": 21, "value": 245}])
    with pytest.raises(ValueError):   # retraction needs value, not sections
        block("retraction", "filament_retraction_length", sections=[])
    with pytest.raises(ValueError):
        block("flow", "x", value=1)

def test_build_manifest_without_calibration_has_no_key(): ...   # existing call, "calibration" not in result
def test_build_manifest_with_calibration(): ...                 # key present, equal to the block

# tests/test_coupon.py
def test_coupon_manifest_has_samples(tmp_path): # `cad.py coupon press --print-ready` into tmp out
    m = json.loads(manifest_path.read_text())
    assert m["calibration"]["test"] == "fit"
    assert m["calibration"]["variable"] == "press_fit_mm"
    assert m["calibration"]["samples"][0] == {"label": ".00", "value": 0.0}   # label_text(0.0)
def test_unstepped_coupon_has_no_block(): ...  # leak: "calibration" not in manifest
```

- [ ] **Step 2: Run, expect FAIL** — `uv run pytest tests/test_calibration_block.py tests/test_coupon.py -q`
- [ ] **Step 3: Implement** `block`, the `build_manifest` keyword (key added only when not None),
  `_write_print_manifest` reading `getattr(module, "CALIBRATION", None)` and calling it with the
  profile, and in `cmd_coupon` a `CALIBRATION` for stepped features: variable = `made.key`, samples
  from `coupon.values(...)` with `coupon.label_text`. Kits do not carry the block (YAGNI).
- [ ] **Step 4: Run, expect PASS**, then `uv run cad.py build --all` and `uv run pytest -q` green.
- [ ] **Step 5: Commit** `feat: calibration block in the print manifest`

### Task A2: temperature tower model

**Files:**
- Create: `calibration/temp-tower/model.py`, `calibration/temp-tower/README.md`
- Test: `tests/test_temp_tower.py`

**Interfaces:**
- Consumes: `cadlib.calibration.block`.
- Produces (bambu-mcp builds it with these, exact names): `START_C` (int, bottom block, hottest,
  default 250), `STEP_C` (int, default 5), `BLOCKS` (int, default 7). Output name `temp-tower`
  (`out/temp-tower.3mf`, `.print.json`, `.preview.bin`).

Geometry (facts from proven towers, our own drawing): a base plate `BASE_H` 1.0 mm; `BLOCKS` blocks
`BLOCK_H` 10.0 mm high on it, footprint about 45 x 10 mm; each block has a 45° overhang on one side,
a steeper overhang (about 30° from horizontal) on the other, a bridge no longer than
`p.max_bridge_mm`, and the block's temperature embossed on the front with `cadlib.text.label`.
Section i (0-based) is `z_from = 0 if i == 0 else BASE_H + i*BLOCK_H`, `z_to = BASE_H + (i+1)*BLOCK_H`,
value `START_C - i*STEP_C`. `PRINT_HINTS` carries no goal (bambu-mcp pins the process).

- [ ] **Step 1: Write the failing tests**

```python
def test_tower_sections_and_height():
    m = build_with(START_C=240, STEP_C=5, BLOCKS=3)          # helper: load_model + apply_overrides + run
    cal = m.module.CALIBRATION(m.profile)
    assert [s["value"] for s in cal["sections"]] == [240, 235, 230]
    assert cal["sections"][-1]["z_to_mm"] == pytest.approx(m.mesh.extents[2])
    assert m.bodies == 1

def test_tower_refuses_too_cold_and_degenerate():
    for bad in ({"START_C": 160, "STEP_C": 5, "BLOCKS": 4},   # 145 at the top
                {"BLOCKS": 1}, {"STEP_C": 0}):
        with pytest.raises(UserError): build_with(**bad)
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement** `build(p)`, `_validate(p)` (BLOCKS 2..12, STEP_C 1..20, top value ≥ 150,
  START_C ≤ 320), `CALIBRATION(p)`, README (what to look at: strings, gloss, overhangs, bridge sag,
  snap a block off for layer strength; pick the middle of the good range).
- [ ] **Step 4: Run, expect PASS**; `uv run cad.py build calibration/temp-tower --print-ready --set START_C=250`
  writes the manifest with 7 sections; `build --all` green.
- [ ] **Step 5: Commit** `feat: temperature tower calibration model`

### Task A3: retraction test model

**Files:**
- Create: `calibration/retraction/model.py`, `calibration/retraction/README.md`
- Test: `tests/test_retraction_model.py`

**Interfaces:**
- Produces (exact names): `VARIABLE` (`"length"` default, or `"speed"`), `VALUE` (float, default 0.8).
  Output name `retraction`. `CALIBRATION(p)` = `block("retraction", "filament_retraction_length"
  | "filament_retraction_speed", value=VALUE)`.

Geometry: thin base about 30 x 8 x 0.6 mm, two pillars Ø3 x 10 mm, centres about 22 mm apart, the
label on the base: VALUE formatted with one decimal for length ("0.6"), integer for speed ("30").

- [ ] **Step 1: Write the failing tests**: label text for `VALUE=0` length is "0.0", for speed 30 is "30";
  `CALIBRATION` variable follows `VARIABLE`; `VARIABLE="flow"` refused; one body; height 10.6 mm ± 0.01.
- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement** `build`, `_validate` (length 0..10, speed 1..120, the registry ranges of
  bambu-mcp), `CALIBRATION`, README (look at strings between the pillars and blobs, pick the
  shortest clean length; z-hop is never changed by a run).
- [ ] **Step 4: Run, expect PASS**; `build --all` and `pytest -q` green.
- [ ] **Step 5: Commit** `feat: retraction test calibration model`, plus the changelog fragment
  `changes/<branch>.md` (`### Added`: both models, the manifest block) in the same or a last commit.
