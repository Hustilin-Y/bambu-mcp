### Changed
- A print found idle, or replaced by another print, after a service restart or an MQTT link drop is still closed as interrupted with its grams given back, but its message is now the question «Печать «<name>»: не видел, чем закончилась. Допечаталась или прервана?» with two buttons (owner's decision of 2026-12-10). «Допечаталась» books it as finished: the plate's grams on the spool a print of its job books at the start (a print started elsewhere: its file's grams), the plastic's cost, then the fit and spool questions a finish asks. The end time stays unknown, so no duration and no power cost. «Прервана» keeps it as it is and asks why (the failure-reason buttons). No answer keeps it interrupted. Only the first press counts. FINISH or FAILED found after a restart or a drop work as before.
- `multiclaude/addon/setup` has no default printer model: an empty answer asks again, and input that ends without a model stops the setup (it used to pick `a1`).

### Fixed
- deploy/README.md (step 3) and `camera.py` state that the camera's RTSPS stream is not TLS-verified (`tls_verify=0`), so a device on the LAN could inject frames: a risk the owner accepted on 2026-12-10, no code change.
- README: the `p2s` default is the one of `printer` in config.toml, not of the add-in's setup.
