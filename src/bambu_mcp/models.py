"""The Print tab's 3D catalog: every cad-workshop model with a light preview (design 2026-11-28, 8.2).

- Server models: the cad-workshop folder on this machine (``models_root``, by default the
  ``jobs_root_allowed`` folder), scanned at most once a minute. Ids ``s-<16 hex>``.
- PC models: listed by slice-agent on the owner's PC and cached in ``data_dir/models/pc/`` by
  ``sync_pc`` while the PC is awake. It never wakes the PC. Ids ``p-<16 hex>``.
- Job models: a job created from a manifest next to a preview keeps a copy (``jobs/<id>/preview.bin``).
  Ids ``j-<job id>``.

Previews are only copied here, never converted: the mesh work is done by ``cad.py build``.
An id resolves only to a file in its own folder, and nothing in an entry names a path on disk.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Protocol

from bambu_mcp.config import Settings
from bambu_mcp.jobs import job_dir
from bambu_mcp.store.db import Store
from slice_agent.models import DERIVED_BUILD_NOTES, scan_models

log = logging.getLogger(__name__)

PREVIEW_MAX = 8 * 1024 * 1024  # the file channel's cap: a bigger preview is not offered
PNG_MAX = 5 * 1024 * 1024
SCAN_EVERY_S = 60
SYNC_EVERY_S = 600
JOB_PREVIEW = "preview.bin"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_HEX16 = re.compile(r"[0-9a-f]{16}")
_JOB_ID = re.compile(r"[1-9][0-9]{0,9}")
KINDS = ("preview.bin", "png")
DERIVED_KINDS = frozenset(DERIVED_BUILD_NOTES)  # what a PC preview may say it is (slice_agent.models)


def _derived(value: object) -> str | None:
    """A PC preview's ``derived`` kind as the agent sent it, None for anything else."""
    return value if isinstance(value, str) and value in DERIVED_KINDS else None


class ModelSource(Protocol):
    async def health(self) -> bool: ...

    async def list_models(self) -> list[dict[str, Any]]: ...

    async def fetch_model_file(self, model: str, kind: str, dest: Path, max_bytes: int = PREVIEW_MAX) -> None: ...


class Catalog:
    def __init__(self, settings: Settings, store: Store, clock=time.time) -> None:
        self._settings = settings
        self._store = store
        self._clock = clock
        self._root = settings.models_root or settings.jobs_root_allowed
        self._scanned: tuple[float, list] = (-1e18, [])
        self.pc_dir = Path(settings.data_dir) / "models" / "pc"

    # -- reading -------------------------------------------------------------------

    def entries(self) -> list[dict[str, Any]]:
        """Every model, newest first: ``{id, name, folder, source, built_at, has_png, synced_at}``."""
        found = [
            self._server_entry(m) for m in self._server() if m.preview_bytes <= PREVIEW_MAX
        ]
        index = self._pc_index()
        found += [self._pc_entry(m, index) for m in index.get("models", [])]
        for job in self._store.jobs(50):
            path = job_dir(self._settings, job.id) / JOB_PREVIEW
            with contextlib.suppress(OSError):
                if path.is_file():
                    found.append({"id": f"j-{job.id}", "name": job.name, "folder": None, "source": "job",
                                  "built_at": path.stat().st_mtime, "has_png": False, "synced_at": None,
                                  "printable": False, "file_sha256": None, "derived": None})
        return sorted(found, key=lambda e: e["built_at"] or 0, reverse=True)

    def file(self, model: str, kind: str) -> Path | None:
        """The model's preview (``preview.bin``) or PNG (``png``), None when there is none."""
        if kind not in KINDS:
            return None
        source, _, key = model.partition("-")
        if source == "s" and _HEX16.fullmatch(key):
            m = next((m for m in self._server() if m.id == key), None)
            return None if m is None else (m.preview if kind == "preview.bin" else m.png)
        if source == "p" and _HEX16.fullmatch(key):
            if not any(e.get("id") == key for e in self._pc_index().get("models", [])):
                return None
            path = self.pc_dir / key / ("preview.bin" if kind == "preview.bin" else "model.png")
            return path if path.is_file() else None
        if source == "j" and _JOB_ID.fullmatch(key) and kind == "preview.bin":
            path = job_dir(self._settings, int(key)) / JOB_PREVIEW
            return path if path.is_file() else None
        return None

    def resolve(self, model: str) -> dict[str, Any] | None:
        """A server or PC model's entry plus ``manifest`` (the server model's manifest path, None
        for a PC model or one without), None for an unknown id. Jobs are not models here."""
        source, _, key = str(model).partition("-")
        if not _HEX16.fullmatch(key):
            return None
        if source == "s":
            m = next((m for m in self._server() if m.id == key), None)
            return None if m is None else {**self._server_entry(m), "manifest": m.manifest}
        if source == "p":
            index = self._pc_index()
            m = next((m for m in index.get("models", []) if isinstance(m, dict) and m.get("id") == key), None)
            return None if m is None else {**self._pc_entry(m, index), "manifest": None}
        return None

    @staticmethod
    def _server_entry(m: Any) -> dict[str, Any]:
        return {"id": f"s-{m.id}", "name": m.name, "folder": m.folder, "source": "server", "built_at": m.built_at,
                "has_png": m.png is not None, "synced_at": None, "printable": m.manifest is not None,
                "file_sha256": m.file_sha256, "derived": m.derived}

    @staticmethod
    def _pc_entry(m: dict[str, Any], index: dict[str, Any]) -> dict[str, Any]:
        return {"id": f"p-{m['id']}", "name": m["name"], "folder": m["folder"], "source": "pc",
                "built_at": m["built_at"], "has_png": bool(m.get("has_png")), "synced_at": index.get("synced_at"),
                "printable": bool(m.get("printable")), "file_sha256": m.get("file_sha256"),
                "derived": _derived(m.get("derived"))}

    def job_model_id(self, job_id: int) -> str | None:
        path = job_dir(self._settings, job_id) / JOB_PREVIEW
        return f"j-{job_id}" if path.is_file() else None

    def _server(self) -> list:
        at, found = self._scanned
        now = self._clock()
        if now - at >= SCAN_EVERY_S:
            found = scan_models(self._root)
            self._scanned = (now, found)
        return found

    def _pc_index(self) -> dict[str, Any]:
        try:
            data = json.loads((self.pc_dir / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def forget_scan(self) -> None:
        self._scanned = (-1e18, [])


async def sync_pc(catalog: Catalog, agent: ModelSource) -> bool:
    """Bring the PC's models into the cache while slice-agent answers. False when it doesn't (the
    cache stays as it was). Fetches only what is new or changed, deletes what is gone."""
    if not await agent.health():
        return False
    listed = await agent.list_models()
    if not isinstance(listed, list):
        return False  # no answer is not "no models": the cache stays
    wanted = {}
    for entry in listed:
        if not isinstance(entry, dict) or not _HEX16.fullmatch(str(entry.get("id", ""))):
            continue
        size = entry.get("preview_bytes")
        if not isinstance(size, int) or size <= 0 or size > PREVIEW_MAX:
            continue
        wanted[entry["id"]] = {
            "id": entry["id"], "name": str(entry.get("name", ""))[:120], "folder": str(entry.get("folder", ""))[:200],
            "built_at": float(entry.get("built_at") or 0), "preview_bytes": size, "has_png": bool(entry.get("has_png")),
            "printable": entry.get("printable") is True,
            # an older agent sends none: its previews stay buildable as before
            "derived": _derived(entry.get("derived")),
            "file_sha256": sha if isinstance(sha := entry.get("file_sha256"), str) and _SHA256.fullmatch(sha) else None,
        }
    old = {m["id"]: m for m in catalog._pc_index().get("models", []) if isinstance(m, dict)}
    catalog.pc_dir.mkdir(parents=True, exist_ok=True)
    kept = []
    for key, entry in wanted.items():
        folder = catalog.pc_dir / key
        before = old.get(key)
        fresh = (before is not None and before.get("built_at") == entry["built_at"]
                 and before.get("preview_bytes") == entry["preview_bytes"] and (folder / "preview.bin").is_file())
        if not fresh:
            try:
                folder.mkdir(exist_ok=True)
                await _fetch(agent, key, "preview.bin", folder / "preview.bin", PREVIEW_MAX)
                if entry["has_png"]:
                    await _fetch(agent, key, "png", folder / "model.png", PNG_MAX)
                else:
                    (folder / "model.png").unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001 - one model failing leaves the rest
                log.warning("PC model %s not synced: %s", key, type(exc).__name__)
                if before is not None:
                    kept.append(before)
                continue
        kept.append(entry)
    for child in catalog.pc_dir.iterdir():
        if child.is_dir() and child.name not in {e["id"] for e in kept}:
            shutil.rmtree(child, ignore_errors=True)
    _write_index(catalog.pc_dir / "index.json", {"synced_at": time.time(), "models": kept})
    log.info("PC models synced: %d", len(kept))
    return True


async def _fetch(agent: ModelSource, key: str, kind: str, dest: Path, cap: int) -> None:
    tmp = dest.with_name(dest.name + ".part")
    try:
        await agent.fetch_model_file(key, kind, tmp, cap)
        os.replace(tmp, dest)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def _write_index(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
