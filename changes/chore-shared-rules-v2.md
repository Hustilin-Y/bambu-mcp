### Added
- `docs/history.md`: the owner's decisions, deploy milestones and lessons since 2026-11-22, moved out of a session's memory so every session sees them.

### Changed
- Shared "Working with several sessions" section, second version: worker sessions push their own branch and open PRs into `dev` without asking (merges, shared branches, releases, deploys and GitHub settings still need the owner's OK), a five-line card before a release, deploy or risky merge, small PRs approved in a batch, draft-PR claims only for tasks longer than a day, large files split when a feature touches them, owner check lists of 3 to 5 points, a fresh-context review and a project map refresh in the release, and what is not used (nightly CI, staging, required reviews). The canonical copy is in workshop-backup `shared/multi-session-section.md`, checked by `tools/check_shared_rules.py`.
- `CLAUDE.md` "Git": the commit and push rule now matches the section.
- Worktrees made by hand go to `E:\Projects\_wt\<repo>-<topic>`.
