# K on the printer: spike (print quality stage 2, KB stage 3)

Date 2026-12-06. Question: how the P2S (fw 01.03, nozzle 0.4) reports and stores pressure advance
(K) per filament and nozzle, and what the service can build on. Part A is a desk study done now.
Part B is a live read-only probe that needs the owner's go and an idle printer.

## Part A: what we know without touching the printer

### From our own captured reports (`tests/fixtures/p2s/*.json`, 2026-11-22/23)

- Every AMS tray carries `cali_idx` (an int, `-1` when none is selected). Slot 1 (AMS 0, tray 0,
  white PETG GFG99) had `cali_idx: 7`, the other slots `-1`, the external spool (`vir_slot[0]`)
  `-1`. The value is stable across idle, running and finish reports.
- **No tray carries `k` or `n`.** The K value itself is not in the push report on this firmware.
  So the service cannot read the K a slot prints with from the reports alone: it only knows *which
  record* of the printer's table is selected.
- `print.cali_version` is `0` in every report.
- `print.nozzle_type` is `"HS01"` and `device.nozzle.info[0]` is
  `{"type": "HS01", "diameter": 0.4, "id": 0, ...}`. The service already reads the diameter there
  (`printer/state.py::_parse_nozzle`), not the type.
- `cali_idx: 7` with only one selected slot means the table has records the owner made in Studio
  (index 7 suggests at least that many were created, some possibly deleted).

### From Bambu Studio's source (read for the format only, nothing copied)

Sources: `src/slic3r/GUI/DeviceCore/DevCalib.cpp`, `DevNozzleSystem.cpp`, `DeviceManager.cpp`
(bambulab/BambuStudio master), Doridian/OpenBambuAPI `mqtt.md`, ha-bambulab `pybambu`.

- Commands on `device/<serial>/request`, `print` namespace: `extrusion_cali_get` (read the table),
  `extrusion_cali_set` (add or edit records), `extrusion_cali_del` (by `cali_idx`),
  `extrusion_cali_sel` (select a record for a tray: `cali_idx` plus the tray's ids).
- The `extrusion_cali_get` answer is a `filaments` list. Each entry: `cali_idx`, `filament_id`
  (the Bambu filament id, e.g. `GFG99`), `setting_id`, `name`, `k_value`, `n_coef`,
  `nozzle_diameter`, `nozzle_id` (e.g. `HS00-0.4`), `extruder_id`, `ams_id`/`slot_id`/`tray_id`,
  `confidence`. So the table is keyed by nozzle (diameter and type) and filament id, records carry
  a name the user typed.
- `tray_id` = `ams_id * 4 + slot_id` for AMS trays, virtual ids for the external spool (as our
  `link.tray_ids`).
- `cali_version` is a change counter of the table: Studio re-reads the table when the reported
  version differs from the one it last read. A comment says it does not change on a nozzle swap.
- Studio drops records with `k_value` outside 0..10.
- Nozzle type string (new style): `H` + flow letter + two material digits + `-` + diameter, e.g.
  `HS01-0.4`. Flow letter: `S`/`A`/`X` standard, `H`/`E` high flow, `U` TPU high flow. Material:
  `00` stainless steel, `01` hardened steel, `05` tungsten carbide. **The owner's `HS01` is a
  standard-flow hardened steel nozzle**, which matters for abrasive filaments (stage 2 item 6).
- ha-bambulab exposes K only for A1 and P1 series and has no `extrusion_cali_*` commands, and
  Studio's `is_support_pa_calibration` is false for P-series in `parse_home_flag`. Neither proves
  the P2S table is closed (it plainly exists: `cali_idx: 7`), but nobody has documented driving it
  from outside on this model.

### Not known yet (Part B answers these)

1. The exact request payload `extrusion_cali_get` needs on the P2S (which of `filament_id`,
   `nozzle_diameter`, `nozzle_id`, `extruder_id` are required), and whether the printer answers a
   third-party MQTT client at all.
2. The exact `extrusion_cali_set` and `extrusion_cali_sel` payloads on this firmware, and whether
   `cali_idx: -1` in a set means "new record".
3. Whether the printer applies the selected record's K at print start, and what wins when the
   sliced G-code also carries `M900` from a preset with `enable_pressure_advance = 1` (our KB
   stage 2 path). The G-code order decides it: the printer's selection is applied at filament
   load, a later `M900` in the file would override it.
4. Whether `cali_version` moves on the P2S at all (it was 0 in every capture).
5. Table size limit per nozzle (no source states one).

## Part B: the live probe (owner's go, printer idle)

`spike/k_probe.py` (throwaway, like `spike/probe.py`, secrets from `spike/.env`, never printed):

1. Connect, subscribe to `device/<serial>/report`, also try `device/<serial>/request` (the
   broker may refuse it: that is a result too).
2. Publish one `extrusion_cali_get` for nozzle 0.4 with an empty `filament_id` (all records),
   dump every answer to `spike/raw/`.
3. Keep listening for 5 minutes while the owner, in Studio's Device tab, selects a different K
   record for one AMS slot and then selects the old one back. Studio's own request (if the
   request topic is readable) and the printer's acks land in the dump.
4. Nothing else is published: no set, no delete, no select from our side.

Then a desk check, no printer: slice one small part with a test calibration
(`pressure_advance = 0.02`) and read whether the G-code has `M900` and where it sits relative to
the filament load block.

## Recommendation (until Part B is done)

- **Keep K in the generated preset** (KB stage 2 path, already live): a `pressure_advance`
  calibration record makes the preset carry `enable_pressure_advance = 1` and the K. This reaches
  the print without touching the printer's table.
- **Read-only first**: parse `cali_idx` per tray and `nozzle_type` into the printer state now. The
  proposal can then say "в слоте выбрана калибровка принтера #7" next to the preset's K, so a
  double source of K is visible, never silent.
- **No writes to the table** (`set`, `sel`, `del`) until Part B confirms the payloads and the
  owner approves widening the link's allow list (`printer/link.py::_is_allowed`), which is a
  safety boundary of the design (sections 9 and 16). That work stays KB stage 3 proper.
- **Record a printer K by command**: once `extrusion_cali_get` works, a tool reads the table and
  stores a chosen record's `k_value` as a `pressure_advance` calibration (`test` = "printer table
  #<cali_idx> <name>"), so a K the owner measured with Studio's flow dynamics wizard lands in the
  KB like the flow ratio does.
