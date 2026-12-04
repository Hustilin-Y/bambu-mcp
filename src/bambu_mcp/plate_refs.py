"""Reference frames of the empty plate, one per plate type, in the service data dir (never in git).

``<root>/<slug>.jpg`` holds the frame and ``<root>/<slug>.json`` its plate type and when it was taken.
A new reference moves the old pair to ``<slug>.prev.*`` first: one previous copy for a manual rollback.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

REFS_DIR = "plate_refs"


class PlateRefRefused(Exception):
    """No reference of the empty plate was recorded. ``lines``: Russian, one per reason. ``str()`` is English."""

    def __init__(self, lines: list[str], detail: str) -> None:
        self.lines = list(lines)
        super().__init__(detail)


class PlateRefs:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @classmethod
    def for_settings(cls, settings: Any) -> PlateRefs:
        return cls(Path(settings.data_dir) / REFS_DIR)

    @staticmethod
    def slug(plate_type: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", plate_type.lower()).strip("-")

    def _paths(self, plate_type: str, suffix: str = "") -> tuple[Path, Path]:
        base = self.slug(plate_type) + suffix
        return self.root / f"{base}.jpg", self.root / f"{base}.json"

    def save(self, plate_type: str, jpeg: bytes, now: float) -> bool:
        """Store ``jpeg`` as the reference. True when it replaced one."""
        self.root.mkdir(parents=True, exist_ok=True)
        jpg, meta = self._paths(plate_type)
        prev_jpg, prev_meta = self._paths(plate_type, ".prev")
        replaced = jpg.exists()
        if replaced:
            os.replace(jpg, prev_jpg)
            if meta.exists():
                os.replace(meta, prev_meta)
        for path, data in (
            (jpg, jpeg),
            (meta, json.dumps({"plate_type": plate_type, "taken_at": now}, ensure_ascii=False).encode("utf-8")),
        ):
            temp = path.with_name(path.name + ".tmp")
            temp.write_bytes(data)
            os.replace(temp, path)
        return replaced

    def load(self, plate_type: str) -> tuple[bytes, float] | None:
        """The reference frame and when it was taken, None when there is none or it is unreadable."""
        jpg, meta = self._paths(plate_type)
        try:
            data = jpg.read_bytes()
            taken_at = float(json.loads(meta.read_text(encoding="utf-8"))["taken_at"])
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("the empty-plate reference for %s is unreadable", plate_type)
            return None
        return data, taken_at

    def entries(self) -> list[dict[str, Any]]:
        """Every stored reference: plate type and when it was taken, by plate type."""
        out = []
        if not self.root.is_dir():
            return out
        for meta in sorted(self.root.glob("*.json")):
            if meta.name.endswith(".prev.json"):
                continue
            try:
                raw = json.loads(meta.read_text(encoding="utf-8"))
                out.append({"plate_type": str(raw["plate_type"]), "taken_at": float(raw["taken_at"])})
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return sorted(out, key=lambda e: e["plate_type"])
