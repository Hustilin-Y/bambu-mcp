"""The cad-workshop models under a folder, for the Mini App's 3D view: each `out/<name>.preview.bin`
that `cad.py build` (or `cad.py mesh-preview`) wrote, with its PNG when there is one.

Used by slice-agent on the PC (`GET /models`) and by bambu-service for the server's own folder.
Only `<kind>/out` and `<kind>/<model>/out` are looked at (parts, remixes, calibration), and nothing
that resolves outside the root is listed, so an id never leads out of it.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from bambu_mcp.manifest import MAX_MANIFEST_BYTES

PREVIEW_SUFFIX = ".preview.bin"
PATTERNS = ("*/out/*" + PREVIEW_SUFFIX, "*/*/out/*" + PREVIEW_SUFFIX)
MANIFEST_SUFFIX = ".print.json"
MANIFEST_MAX = MAX_MANIFEST_BYTES  # bambu-service's intake cap: a manifest it takes is listed printable
_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ModelFile:
    id: str           # 16 hex of the sha256 of the preview's path relative to the root
    name: str         # the file's name without .preview.bin
    folder: str       # the model's folder relative to the root, with "/"
    preview: Path
    png: Path | None
    built_at: float   # the preview's mtime
    preview_bytes: int
    manifest: Path | None = None  # out/<name>.print.json when it reads as a manifest: the model is printable
    file_sha256: str | None = None  # the 3MF's sha256 the manifest names
    # What a preview `cad.py build <folder>` does not make printable: "piece" (<name>-<piece> beside
    # <name>), "assembly" (<name>.assembly), "names" (<name>-names) or "probe" (<name>-probe). None: the model.
    derived: str | None = None


DERIVED_BUILD_NOTES = {
    "piece": "a piece of a model in pieces: build the whole model, its manifest is <name>.print.json",
    "assembly": "an assembly preview: it is never printed",
    "names": "a name list: `cad.py names` writes its manifest, not a build",
    "probe": "a probe: `cad.py probe` writes its manifest, not a build",
}


def derived_kind(name: str, siblings: set[str], kit_folder: bool) -> str | None:
    """What kind of derived preview ``name`` is (see ``ModelFile.derived``), None for a model's own.
    ``siblings``: the preview names in the same out folder. A kit folder has no pieces: `cad.py kit`
    builds every kit in it, whatever its name."""
    if name.endswith(".assembly"):
        return "assembly"
    if name.endswith("-names"):
        return "names"
    if name.endswith("-probe"):
        return "probe"
    if not kit_folder and any(name.startswith(other + "-") for other in siblings if other != name):
        return "piece"
    return None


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
                **_manifest(real.with_name(name + MANIFEST_SUFFIX)),
            )
    by_out: dict[str, set[str]] = {}
    for relative, m in found.items():
        by_out.setdefault(str(Path(relative).parent), set()).add(m.name)
    for relative, m in found.items():
        kit_folder = (base / m.folder / "kit.py").is_file()
        kind = derived_kind(m.name, by_out[str(Path(relative).parent)], kit_folder)
        if kind is not None:
            found[relative] = replace(m, derived=kind)
    return sorted(found.values(), key=lambda m: m.built_at, reverse=True)


def read_manifest(path: Path) -> dict | None:
    """The manifest as a dict with a string ``file``, None when it is missing, too big or unreadable."""
    try:
        if not path.is_file() or path.stat().st_size > MANIFEST_MAX:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("file"), str):
        return None
    return data


def _manifest(path: Path) -> dict:
    data = read_manifest(path)
    if data is None:
        return {}
    sha = data.get("file_sha256")
    return {"manifest": path, "file_sha256": sha if isinstance(sha, str) and _SHA256.fullmatch(sha) else None}
