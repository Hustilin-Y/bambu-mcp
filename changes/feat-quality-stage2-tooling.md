### Added
- `spool_links` (read only): active spools without a catalogue line, each with up to 3 candidate lines (same brand and material) and why they matched. Linking stays with `update_spool` after the owner confirms.
- `record_wizard`: stores what the owner read off Bambu Studio's wizards for a spool (flow ratio, max volumetric speed, flow dynamics K) as a calibration of the spool's line, colour, batch or spool, and answers the spool's new preset name.
- Guide `docs/studio-wizards-guide.md` for running the Studio flow ratio and max volumetric speed wizards.
- K on the printer spike report `docs/k-on-printer-spike.md` (part A) and the read-only probe `spike/k_probe.py` for the owner's live run (part B).
