"""The cad-workshop models under a folder, for the Mini App's 3D view: each `out/<name>.preview.bin`
that `cad.py build` (or `cad.py mesh-preview`) wrote, with its PNG when there is one.

Used by slice-agent on the PC (`GET /models`) and by bambu-service for the server's own folder.
Only `<kind>/out` and `<kind>/<model>/out` are looked at (parts, remixes, calibration), and nothing
that resolves outside the root is listed, so an id never leads out of it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

PREVIEW_SUFFIX = ".preview.bin"
PATTERNS = ("*/out/*" + PREVIEW_SUFFIX, "*/*/out/*" + PREVIEW_SUFFIX)


@dataclass(frozen=True)
class ModelFile:
    id: str           # 16 hex of the sha256 of the preview's path relative to the root
    name: str         # the file's name without .preview.bin
    folder: str       # the model's folder relative to the root, with "/"
    preview: Path
    png: Path | None
    built_at: float   # the preview's mtime
    preview_bytes: int


def model_id(relative: str) -> str:
    return hashlib.sha256(relative.encode("utf-8")).hexdigest()[:16]


def scan_models(root: Path | None) -> list[ModelFile]:
    """Every model with a preview under root, newest first. Empty when root is None or missing."""
    if root is None:
        return []
    try:
        base = Path(root).resolve(strict=True)
    except OSError:
        return []
    found: dict[str, ModelFile] = {}
    for pattern in PATTERNS:
        for path in base.glob(pattern):
            try:
                real = path.resolve(strict=True)
                relative = real.relative_to(base).as_posix()
                stat = real.stat()
            except (OSError, ValueError):
                continue  # gone meanwhile, or a link out of the root
            if not real.is_file():
                continue
            name = real.name[: -len(PREVIEW_SUFFIX)]
            png = real.with_name(name + ".png")
            out_dir = Path(relative).parent
            found[relative] = ModelFile(
                id=model_id(relative),
                name=name,
                folder=out_dir.parent.as_posix(),
                preview=real,
                png=png if png.is_file() else None,
                built_at=stat.st_mtime,
                preview_bytes=stat.st_size,
            )
    return sorted(found.values(), key=lambda m: m.built_at, reverse=True)
