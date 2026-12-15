"""The seam with cad-workshop: feed real ``<name>.print.json`` manifests through the job intake.

    python -m bambu_mcp.contract PATH [PATH ...]

PATH is a manifest or a folder searched for ``*.print.json``. Each manifest goes through what
``create_job`` does on the server (``jobs.create_job_from_path``: parse and validate, refuse
``checks.failed``, check the 3MF against its sha256, keep the role map and the preview), into a
throwaway data folder, then through the readers a job meets later (the stored manifest, the goal).
A manifest the intake would refuse, a role map it would drop or a preview it would not keep is a
FAIL. Exit 0 when every manifest passes, 1 when one fails, 2 when there is nothing to check.

cad-workshop's CI runs this against manifests it has just built (tools/contract in that repo), and
tests/test_cad_contract.py runs it against the samples committed in tests/fixtures/cad-contract.
A change on either side that breaks the other then fails a PR, not a print.
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from bambu_mcp.config import Settings
from bambu_mcp.evaluation import job_goal
from bambu_mcp.jobs import JobError, create_job_from_path, job_dir, load_job_manifest, roles_note
from bambu_mcp.manifest import ManifestError
from bambu_mcp.store.db import Store

MANIFEST_SUFFIX = ".print.json"


@dataclass(frozen=True)
class Result:
    path: Path
    ok: bool
    detail: str


def find_manifests(paths: Iterable[Path]) -> list[Path]:
    found: list[Path] = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            found.extend(sorted(p.rglob("*" + MANIFEST_SUFFIX)))
        else:
            found.append(p)
    return found


def _summary(manifest) -> str:
    parts = [manifest.kind, f"{len(manifest.plates)} plate(s)", manifest.material]
    if manifest.filaments:
        parts.append(f"{len(manifest.filaments)} filaments")
    if manifest.copies > 1:
        parts.append(f"{manifest.copies} copies")
    if manifest.roles:
        parts.append("role map")
    if manifest.calibration is not None:
        parts.append(f"calibration {manifest.calibration.test}")
    if manifest.hints:
        parts.append("hints " + ",".join(sorted(manifest.hints)))
    return ", ".join(parts)


def check_manifest(path: Path, store: Store, settings: Settings) -> Result:
    """One manifest through the intake. Never raises for a refusal: it is the FAIL detail."""
    path = Path(path).resolve()
    try:
        job = create_job_from_path(store, settings, path, path.parent)
    except (JobError, ManifestError) as exc:
        return Result(path, False, f"refused at intake: {exc}")
    problems: list[str] = []
    manifest = load_job_manifest(settings, job)
    if manifest.roles is not None and (note := roles_note(settings, job.id)) is not None:
        problems.append(note)
    preview = path.parent / (manifest.file.removesuffix(".3mf") + ".preview.bin")
    if preview.is_file() and not (job_dir(settings, job.id) / "preview.bin").is_file():
        problems.append(f"preview {preview.name} not kept")
    try:
        job_goal(job, manifest)
        json.loads(job.manifest_json)
    except (ValueError, KeyError) as exc:
        problems.append(f"stored job does not read back: {exc}")
    if problems:
        return Result(path, False, "; ".join(problems))
    return Result(path, True, _summary(manifest))


def check_all(paths: Sequence[Path]) -> list[Result]:
    manifests = find_manifests(paths)
    results: list[Result] = []
    with tempfile.TemporaryDirectory(prefix="bambu-contract-") as tmp:
        data = Path(tmp) / "data"
        store = Store(data / "bambu.db")
        store.migrate()
        try:
            settings = Settings(data_dir=data)
            results = [check_manifest(m, store, settings) for m in manifests]
        finally:
            store.close()
    return results


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if args else 2
    results = check_all([Path(a) for a in args])
    if not results:
        print("no *.print.json manifests found in " + " ".join(args), file=sys.stderr)
        return 2
    for r in results:
        print(f"{'OK  ' if r.ok else 'FAIL'} {r.path.name}: {r.detail}")
    failed = sum(not r.ok for r in results)
    print(f"{len(results) - failed} of {len(results)} manifests pass bambu-mcp's intake")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
