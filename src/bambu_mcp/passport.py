"""The print passport: what a print was made from, in one answer (spec: print quality program, stage 1).

Everything is read from rows that already exist (the print, its job's manifest and result, its scans), so a
print without a job (started from Studio, or foreign) answers with the parts it has and null for the rest.
"""

from __future__ import annotations

import json
from typing import Any

from bambu_mcp.store.db import Store

SOURCE_PRINT = "print"
SOURCE_JOB = "job (may differ from the printed slice)"
K_NOTE = "не отслеживается до KB stage 3"


class UnknownPrint(LookupError):
    """No print has this id."""


def _object(text: str | None) -> dict:
    try:
        value = json.loads(text) if text else None
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _json_or_none(text: str | None) -> Any:
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _plate_lint(lint: Any, plate: int | None) -> Any:
    """One plate's entry of a job's plate-keyed lint, null when the plate is unknown."""
    return lint.get(str(plate)) if plate is not None and isinstance(lint, dict) else None


def passport(store: Store, print_id: int) -> dict[str, Any]:
    """The passport of print ``print_id``. Raises ``UnknownPrint``."""
    row = store.print_by_id(print_id)
    if row is None:
        raise UnknownPrint(f"print {print_id} not found")
    job = store.job(row.job_id) if row.job_id is not None else None
    model = slicer = filaments = lint = slice_source = compiler = None
    if job is not None:
        manifest, result = _object(job.manifest_json), _object(job.result_json)
        source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}
        model = {
            "name": job.name,
            "git_commit": source.get("git_commit"),
            "model_sha256": source.get("model_sha256"),
            "file_sha256": job.file_sha256,
        }
        # The snapshot taken at the start describes the printed slice. Older prints have none: the job's
        # current result stands in, and a later re-slice may have changed it.
        snap = _object(row.slice_json)
        if snap:
            slice_source = SOURCE_PRINT
        else:
            snap = {**result, "lint": _plate_lint(result.get("lint"), row.plate)}
            slice_source = SOURCE_JOB
        slicer = {
            "version": snap.get("slicer_version"),
            "process_set": snap.get("process_set"),
            "named_set": snap.get("named_set"),
            "nozzle": snap.get("nozzle"),
            "plate_type": snap.get("plate_type"),
        }
        filaments = snap.get("filament_presets")
        lint = snap.get("lint")
        compiler = snap.get("compiler")  # what the part compiler applied, None before it existed
    scans = []
    for scan in store.scans_for_print(print_id):
        report = _object(scan.report_json)
        scans.append({
            "scan_id": scan.id,
            "coupon": scan.coupon,
            "index": report.get("index"),
            "kind": report.get("kind"),
            "period_layers": report.get("period_layers"),
        })
    return {
        "print": {
            "id": row.id,
            "name": row.identity[0],
            "started": row.started_at.isoformat(),
            "ended": row.ended_at.isoformat() if row.ended_at else None,
            "outcome": row.outcome,
            "spool_id": row.spool_id,
        },
        "model": model,
        "slicer": slicer,
        "slice_source": slice_source,
        "filaments": filaments,
        "start_flags": _json_or_none(row.start_flags),
        "firmware": row.firmware,
        "k": K_NOTE,
        "lint": lint,
        "compiler": compiler,
        "scans": scans,
    }
