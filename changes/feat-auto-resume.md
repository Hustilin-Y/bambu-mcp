### Added
- Auto resume (owner's decision 2026-12-10): a pause that is neither the owner's nor an emergency is resumed at once, without a question, and the owner is told ("⏸ Пауза: <reason>", "Продолжаю автоматически.", then "▶️ Печать продолжена автоматически: <reason>"). At most 3 times per print, never within 10 minutes of the previous one, the count kept in `meta` across restarts. A print found paused right after a start of the service is handled the same way. Settings `auto_resume` (default true) and `auto_resume_stages` (the resumable `stg_cur` codes, empty by default: the P2S power-loss pause is not known yet).
- Every report that brings PAUSE logs the printer's `stg_cur`, `mc_print_sub_stage`, `print_error` and HMS at INFO. The state keeps `mc_print_sub_stage` as `sub_stage`.

### Changed
- A pause message names the reason when the printer gives one ("⏸ Пауза: закончился филамент"), and an unrecognised pause shows the raw fields. The owner's pauses (the service's Pause button, `pause_print`, `stg_cur` 16, G-code pauses 5 and 30), the emergencies and any pause with an HMS or a print error still wait for the owner's Resume press.
- The rule "a print resumes only on the owner's press" is replaced in the README, `deploy/README.md`, `multiclaude/addon/rules.md` and the add-in README.
