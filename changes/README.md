# Changelog fragments

Every PR into `dev` adds one file here instead of editing `CHANGELOG.md`, so parallel PRs never conflict on the changelog.

- Name: the branch name with `/` replaced by `-`, e.g. `feat-live-camera.md`.
- Content: Keep a Changelog sections, only the ones you need:

```markdown
### Added
- What is new.

### Changed
- What behaves differently.

### Fixed
- What was broken.
```

The release PR `dev` → `main` folds all fragments into a new dated section of `CHANGELOG.md` (same headings merged) and deletes them. This README stays.
