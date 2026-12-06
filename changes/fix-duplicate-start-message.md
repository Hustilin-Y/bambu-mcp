### Fixed
- A print started from Telegram right after a finished one was announced twice ("Печать началась") when the printer's status push already named the new job while still in FINISH: the event detector held the start one report as if it were the old job, so the press fallback and the event both sent it. The detector now compares a start with the job that ended, not with the previous report.
