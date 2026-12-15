# bambu-mcp: working rules

A Python service that monitors and drives a Bambu Lab printer (the owner's P2S) over LAN-only MQTT, FTPS and the camera, with an MCP server, Telegram notifications through the multiclaude service-notify add-in, and a Print tab in the multiclaude chat Mini App. Slicing runs on the owner's Windows PC (`slice_agent`), never on the server. Public repo (MIT).

## Language

- Talk to the owner in their language (usually Russian).
- Everything in the repo is in English: code, comments, docs, commit messages, PR descriptions. Telegram and Mini App texts for the owner are Russian on purpose: keep them so.

## Commands

- Tests: `uv run pytest -q` (Python 3.12+, uv only, nothing installed globally). `tests/test_addon.py` needs bash and jq and skips on Windows.
- slice-agent tests alone: `uv run pytest -q tests/slice_agent` (CI also runs them on Windows).
- The tab (Preact, `multiclaude/addon/tab`): `npm ci && npm run build`, tests `node --test "tests/tab/*.test.mjs"`. `multiclaude/addon/relay-public/print.js` is committed build output and CI checks it is a fresh build. A build on Windows can differ from CI's Linux build: rebuild on Linux (workshop, Node 22) when CI says it is stale.
- CI: `.github/workflows/tests.yml` (pytest on Linux, slice-agent on Windows, the tab).
- The seam with cad-workshop: `.github/workflows/contract.yml` builds cad-workshop's example manifests (`contract/cad_samples.py`, run in a cad-workshop checkout's environment) and feeds them to the real job intake (`uv run python -m bambu_mcp.contract DIR`). cad-workshop's CI runs the same against this repo's `dev`. When the intake changes what it accepts, run it locally against a cad-workshop checkout first. A new manifest shape gets a sample in `contract/cad_samples.py`.
- The seam with multiclaude: `multiclaude/test.sh [CHECKOUT_OR_URL] [--branch NAME]` installs the add-in into a throwaway clone of a multiclaude core and runs `multiclaude/tests/` there (Linux, WSL on the PC). CI (`multiclaude-core.yml`) runs it against the fork's `live`, and the pre-deploy check of a new `live` runs it against the candidate. When the router module starts using another core function or hook, add a test there.

## Layout

- `src/bambu_mcp/`: the service. `service.py` (entry point), `mcp_server.py` (tools), `printer/` (MQTT, FTPS), `store/` (SQLite, `schema.sql`), `app_*.py` (the Mini App `/v1/` API), `prices/`, `catalogue/`.
- `src/slice_agent/`: the slicing agent on the PC (Bambu Studio CLI).
- `src/bambu_profiles/`: printer model profiles (`p2s` verified, `a1` partly).
- `multiclaude/`: the multiclaude add-in (`install.sh`, `addon/` with `rules.md`, `setup`, the tab, `router/`).
- `deploy/`: manual install and the server's systemd unit. `docs/`: spec and plans in `docs/superpowers/`, `roadmap.md`, `backlog.md`, `history.md` (the owner's decisions and lessons by date: add to it when the owner decides something), owner check lists `*-check.md`.
- `spike/`: one-off probes, mostly git-ignored.

## Rules

- Every MCP tool declares all four hints explicitly (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`), set when the tool is written. Use the constants in `mcp_server.py` (`READ`, `WRITE`, `WRITE_OPEN`, `WRITE_IDEMPOTENT`, `DESTRUCTIVE`, `DESTRUCTIVE_IDEMPOTENT`). A new idempotent write goes into `IDEMPOTENT_WRITES` in `tests/test_mcp_server.py`. A new tool also gets a line in the README's tool table and in `multiclaude/addon/rules.md` (a test checks both).
- A print starts or stops only on the owner's press of the service's button (Telegram or the Mini App). There is no `start_print` tool, and none gets added. Auto resume covers only pauses that are neither the owner's nor an emergency (`pause_reason.py`).
- Never commit Bambu Studio profiles or HMS tables (AGPL-3.0): they are generated locally from the installed Studio.
- The owner's tab logo (`tab-logo.*`) lives only on the server, never in the repo or `relay-public/`.
- No owner values in code or tests (IPs, serials, access codes, tokens): `tests/test_no_owner_values.py` checks it.
- The store schema has numbered versions (`store/db.py`). When two branches add a migration, the one merged second renumbers.
- Deploying to workshop (the server) and restarting `bambu-service` or the PC's slice-agent need the owner's OK. Check that no print is in its preparation stage first. Deploy only pushed commits, with `workshop-ops` (`python workshop_deploy.py plan bambu`, then `deploy`), see `deploy/README.md`, section 1.
- Update `docs/roadmap.md` status in the same PR that changes it.

## Git

- Branch model: `main` is the release branch, `dev` is the default branch. Work branches come from `dev` and go back into `dev` by PR.
- A worker session in its own worktree commits and pushes its own work branch and opens or updates its PR into `dev` without asking. Everything else (merging, pushing to `dev` or `main`, releases, deploys) needs the owner's OK, see "Working with several sessions".
- Before committing, check `git status` for `assets/`, `result.json`, `.env`, data and logo files: they stay out.

## Working with several sessions

Several Claude Code sessions may work on this repo at the same time. One of them is the lead. This section is the same in all the owner's repos: change it only in workshop-backup's `shared/multi-session-section.md` and run `tools/check_shared_rules.py` there.

- One session = one git worktree = one branch cut from `dev` = one PR into `dev`. Never two writing sessions in one checkout. Each worktree has its own ports, `.env` copy and test data.
- Worktrees made by hand live in `E:\Projects\_wt\<repo>-<topic>`. Worktrees the desktop app makes stay in its `<repo>\.claude\worktrees\`.
- A worker session commits and pushes its own work branch and opens or updates its PR into `dev` without asking. It brings the PR to green CI and stops there: it never merges.
- The lead session splits the work, writes the briefs, reviews and merges PRs into `dev`, one at a time, after the owner's OK.
- The owner's OK in the current session (the lead may relay it, quoting the owner's words) is needed for: merging, pushing to `dev`, `main` or any other shared branch, force-pushing, releases, deploys and GitHub settings. `main` and `dev` take changes only through PRs, and branch protection applies to admins too. A repo without a remote: the branch stands in for the PR and the lead merges it into `dev` locally after the owner's OK.
- Asking for the OK: small PRs may go to the owner in one batch for one "yes" (the lead's default, the owner can ask otherwise). A release, a deploy or a risky merge gets a five-line card first: what changes for the owner, which parts are touched, what can break, how it was checked, how to roll back.
- Before starting, check `gh pr list` and `git worktree list` for work on the same files. A draft PR as a claim only for a task expected to take longer than a day: open it after the first commit and list the files and areas it touches.
- Contract first: when parallel tasks share an interface (a type, an API, a schema), land a small contract PR into `dev` before starting them.
- Short-lived branches, small PRs. After each merge into `dev`, rebase the open branches on `dev`.
- Large files: when a feature touches part of a file of several thousand lines, first move that part into its own module, in the same PR or a small one before it, then change it. No refactoring for its own sake.
- Checks: whatever a test can check goes into tests. The owner's check list for a feature has 3 to 5 points at most, only what can be seen only on the real device (the printer, the phone, the game).
- Changelog: a PR into `dev` adds `changes/<branch>.md` (the branch name with `/` as `-`, see `changes/README.md`) and never edits `CHANGELOG.md`. Branch context and handoff notes go into the PR description, not into a shared file.
- Shared files change only in a release: the version bump and `CHANGELOG.md`. Name migrations by timestamp where the tool allows it. A lockfile conflict is regenerated, never merged by hand.
- Release: run the full test suite on `dev`. One fresh-context agent reviews the seams between parts and the areas changed since the last release (a multi-agent review only for a big milestone). Refresh the project map: workshop-backup `map/README.md` says how. Then land a small PR into `dev` that folds `changes/*.md` (all but `README.md`) into a dated `CHANGELOG.md` section, deletes them and bumps the version. Then `dev` -> `main` as a merge commit, never squash (squash is fine for branches into `dev`).
- Not used here: nightly CI, a staging environment, required GitHub reviews.
