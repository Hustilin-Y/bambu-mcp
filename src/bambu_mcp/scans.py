"""Scans of printed reference coupons: intake, a stored copy, and the banding analysis.

The owner sends a scan to the assistant, which saves it under ``scans_root`` and calls the ``attach_scan``
tool with the absolute path. The scan is copied to ``<data dir>/scans/<scan id>.<ext>`` so the assistant's
file may be deleted. A wall coupon (and the small one) is analysed by ``banding.analyze_wall``, the others
are stored for the eye. Everything the owner reads is Russian.

Blocking (image decoding, a few seconds of CPU on a big scan): call it off the event loop.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from bambu_mcp.banding import BandingError, BandingReport, analyze_wall
from bambu_mcp.config import Settings
from bambu_mcp.jobs import JobError, _inside, jobs_root
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Scan

# Decoded images are large next to the service's MemoryMax: one image analysis at a time, scans and the
# plate check alike. A thread lock taken inside the worker thread (``locked``): a cancelled caller cannot
# release it while the decode still runs.
IMAGE_WORK_LOCK = threading.Lock()


def locked[T](fn: Callable[..., T], *args: object, **kwargs: object) -> T:
    """``fn(*args)`` holding the image-work lock. Run it in a worker thread: ``asyncio.to_thread(locked, fn, ...)``."""
    with IMAGE_WORK_LOCK:
        return fn(*args, **kwargs)

SCANS_DIR = "scans"
COUPONS = ("wall", "seam", "small", "other")
ANALYSED = ("wall", "small")
MAX_BYTES = 16 * 1024 * 1024
EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "TIFF": "tif"}
SCALE_WORDS = {"dpi": "по DPI файла", "ticks": "по рискам купона", "given": "задан вручную"}


class ScanError(Exception):
    """The scan is refused. ``text`` is Russian, for the owner."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


def scans_dir(settings: Settings) -> Path:
    """Next to the job folders: same data directory, same file system."""
    return jobs_root(settings).parent / SCANS_DIR


def kind_text(kind: str, period_layers: float | None) -> str:
    if kind == "clean":
        return "чисто"
    if kind == "periodic":
        return f"полосы каждые {period_layers:.1f} слоёв: механика"
    return "неровные полосы: экструзия"


def report_text(report: BandingReport | dict) -> str:
    """The owner's answer. A stored report is a dict: only the fields used here are read, so a later
    change of ``BandingReport`` never breaks the listing of old rows."""
    r = asdict(report) if isinstance(report, BandingReport) else report
    return (
        f"Индекс полос {r['index']:.2f} %: {kind_text(r['kind'], r.get('period_layers'))}. "
        f"Масштаб {r['px_per_mm']:.1f} px/мм, {SCALE_WORDS.get(r.get('scale_source'), 'источник неизвестен')}."
    )


def _layer_height(store: Store, print_id: int, given: float | None) -> float:
    if given is not None:
        return given
    row = store.print_by_id(print_id)
    job = store.job(row.job_id) if row and row.job_id is not None else None
    if job and job.result_json:
        try:
            plates = json.loads(job.result_json)["plates"]
            wanted = row.plate or 1
            value = next(p["layer_height"] for p in plates if p.get("index") == wanted)
            if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
                return float(value)
        except (ValueError, KeyError, StopIteration, AttributeError, TypeError):
            pass
    raise ScanError("Высота слоя этой печати неизвестна, передайте layer_height_mm.")


def _read(path: Path, root: Path) -> bytes:
    try:
        resolved = _inside(path, root.resolve(), "файл скана")
    except JobError as exc:
        text = "Файл скана не найден." if "not found" in str(exc) else "Файл скана вне папки scans_root."
        raise ScanError(text) from None
    try:
        if not resolved.is_file():
            raise ScanError("Путь скана не указывает на файл.")
        if resolved.stat().st_size > MAX_BYTES:
            raise ScanError("Файл скана больше 16 МБ. Сохраните скан как JPEG или уменьшите разрешение.")
        return resolved.read_bytes()
    except OSError:
        raise ScanError("Файл скана не читается.") from None


def _image_ext(data: bytes) -> str:
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        fmt = None
    if fmt not in EXTENSIONS:
        raise ScanError("Это не изображение JPEG, PNG или TIFF.")
    return EXTENSIONS[fmt]


def attach_scan(
    store: Store,
    settings: Settings,
    print_id: int,
    path: Path,
    coupon: str,
    layer_height_mm: float | None,
    px_per_mm: float | None,
) -> tuple[Scan, BandingReport | None]:
    root = settings.scans_root
    if root is None:
        raise ScanError("Приём сканов выключен: задайте scans_root в config.toml.")
    if coupon not in COUPONS:
        raise ScanError(f"Купон {coupon!r} неизвестен, допустимы: {', '.join(COUPONS)}.")
    if not path.is_absolute():
        raise ScanError("Путь к скану должен быть абсолютным.")
    if store.print_by_id(print_id) is None:
        raise ScanError(f"Печать {print_id} не найдена.")
    if layer_height_mm is not None and (not math.isfinite(layer_height_mm) or layer_height_mm <= 0):
        raise ScanError("layer_height_mm должна быть положительным числом.")
    if px_per_mm is not None and (not math.isfinite(px_per_mm) or px_per_mm <= 0):
        raise ScanError("px_per_mm должна быть положительным числом.")
    data = _read(path, root)
    ext = _image_ext(data)

    report: BandingReport | None = None
    layer: float | None = layer_height_mm
    if coupon in ANALYSED:
        layer = _layer_height(store, print_id, layer_height_mm)
        try:
            report = analyze_wall(data, layer_height_mm=layer, px_per_mm=px_per_mm)
        except BandingError as exc:
            raise ScanError(exc.text) from None

    target_dir = scans_dir(settings)
    target_dir.mkdir(parents=True, exist_ok=True)
    with store.transaction():  # a failed copy takes the row back
        scan = store.add_scan(
            print_id, coupon, ext, hashlib.sha256(data).hexdigest(), layer,
            json.dumps(asdict(report)) if report else None, datetime.now(timezone.utc),
        )
        part = target_dir / f"{scan.file}.part"
        try:
            part.write_bytes(data)
            os.replace(part, target_dir / scan.file)
        except BaseException as exc:
            part.unlink(missing_ok=True)
            if isinstance(exc, OSError):
                raise ScanError("Не удалось сохранить копию скана.") from None
            raise
    return scan, report
