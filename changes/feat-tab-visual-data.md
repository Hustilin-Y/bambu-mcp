### Added
- Read-only printer telemetry in the tab snapshot (`status.telemetry`): nozzle and bed temperature with their targets, chamber temperature, part, aux and chamber fan percent, speed level and percent. Read from the P2S report (`nozzle_temper`, `bed_temper`, their `*_target_temper`, `device.ctc`, `cooling_fan_speed`, `big_fan1_speed`, `big_fan2_speed`, `spd_lvl`, `spd_mag`), with the packed `device.*` values and the airduct percents as fallbacks. Nothing in the tab shows them yet (the visual step's PR 2 does).
- The running print's job and plate in the snapshot (`status.job_id`, `status.job_plate`), the toolpath file's size per job (`toolpath_kb`) and a slot spool's net grams (`net_g`), for the visual step's stage and spool circles.
- The tab's private logo: the router puts `~/.config/bambu/tab-logo.png` (beside `miniapp.json`, never in the repo) for the page like a camera frame, as `state.logo`. How to install it: `multiclaude/addon/README.md`.

### Changed
- A bed temperature outside -20..500 °C in a report is ignored instead of kept.

Deploy: `bambu-service` restart only while the printer is idle (the parser and the snapshot changed), then `install.sh` and `assistant relay deploy` for the router. No tab files change.
