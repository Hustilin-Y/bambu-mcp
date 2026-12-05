"""The print passport: what a print was made from, in one answer (spec: print quality program, stage 1).

Everything is read from rows that already exist (the print, its job's manifest and result, its scans), so a
print without a job (started from Studio, or foreign) answers with the parts it has and null for the rest.
"""

from __future__ import annotations

import json
from typing import Any

from bambu_mcp.store.db import Store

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


def passport(store: Store, print_id: int) -> dict[str, Any]:
    """The passport of print ``print_id``. Raises ``UnknownPrint``."""
    row = store.print_by_id(print_id)
    if row is None:
        raise UnknownPrint(f"print {print_id} not found")
    job = store.job(row.job_id) if row.job_id is not None else None
    model = slicer = filaments = lint = None
    if job is not None:
        manifest, result = _object(job.manifest_json), _object(job.result_json)
        source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}
        model = {
            "name": job.name,
            "git_commit": source.get("git_commit"),
            "model_sha256": source.get("model_sha256"),
            "file_sha256": job.file_sha256,
        }
        slicer = {
            "version": result.get("slicer_version"),
            "process_set": result.get("process_set"),
            "named_set": result.get("named_set"),
            "nozzle": result.get("nozzle"),
            "plate_type": result.get("plate_type"),
        }
        filaments = result.get("filament_presets")
        lint = result.get("lint")
    scans = []
    for scan in store.scans_for_print(print_id):
        report = _object(scan.report_json)
        scans.append({"id": scan.id, "coupon": scan.coupon, "index": report.get("index"), "kind": report.get("kind")})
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
        "filaments": filaments,
        "start_flags": _json_or_none(row.start_flags),
        "firmware": row.firmware,
        "k": K_NOTE,
        "lint": lint,
        "scans": scans,
    }
