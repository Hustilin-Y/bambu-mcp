"""The empty-plate check: a fresh bed frame against a stored frame of the empty plate.

Advisory only. A verdict never starts, blocks or delays a print: the owner's press on the service's
Telegram button is still the only start. Every failure ends as ``unsure``, ``judge`` never raises.

Pillow only (no numpy on the service): every step is a C-level Pillow op on 160x90 images.

1. Decode with JPEG DCT scaling (``draft``), grayscale, 160x90, a 3x3 box blur against the plate's
   texture and JPEG noise.
2. Too dark (mean inside the ROI under ``dark_mean``): unsure.
3. Mask = the ROI polygon minus glare (pixels >= 235 in either frame, grown by 1 px).
4. Light match: the current frame times ``gain`` = median(reference) / median(current) inside the
   mask (light changes are mostly a factor, medians ignore a part on the bed). A gain outside
   ``gain_min..gain_max``: unsure.
5. Shift search, dx -4..4, dy -8..8 (the P2S bed rests at another height after a tall print). The
   best shift at the edge of the search: unsure.
6. D = the larger of |intensity difference| and |edge difference| (edges catch a dark part on a dark plate).
7. 8x8 blocks with at least 60 % of their pixels in the mask. ``floor`` = the median block score:
   above ``floor_max`` the frame is not like the reference at all (unsure). ``excess`` = score - floor.
8. Any block with excess >= ``occupied_min``: occupied. Else max excess < ``empty_max``: empty.
   Else unsure (doubt).
"""

from __future__ import annotations

import io
import logging
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

log = logging.getLogger(__name__)

Status = Literal["empty", "occupied", "unsure"]
Reason = Literal["no_reference", "camera", "dark", "light_off", "light", "mismatch", "shifted", "doubt", "error"]

WORK_SIZE = (160, 90)
BLOCK = 8  # a 20x11 grid at 160x90: the ROI holds about 70 blocks
BLOCK_COVER = 0.6
MIN_BLOCKS = 30
SHIFT_X = 4
SHIFT_Y = 8
GLARE = 235
ANNOTATE_WIDTH = 960

# The bed of the P2S as its camera sees it (checked on a live 16:9 frame of 2026-12-04, the empty
# Textured PEI Plate), normalised (x, y), clockwise. The bed fills the lower half of the frame: its
# back edge is at about y 0.45, its front edge runs out of the frame at the bottom. The ROI leaves out
# the back wall, the toolhead parked top left, the right side frame, the QR label bottom right and the
# lowest strip of the frame.
DEFAULT_ROI: tuple[tuple[float, float], ...] = (
    (0.07, 0.72), (0.22, 0.55), (0.32, 0.46), (0.62, 0.44), (0.78, 0.53),
    (0.79, 0.86), (0.62, 0.96), (0.20, 0.96), (0.07, 0.86),
)


@dataclass(frozen=True)
class PlateCheckSettings:
    """``[plate_check]`` in config.toml. Scores are gray levels (0..255) of the block difference."""

    enabled: bool = True
    empty_max: float = 12.0
    occupied_min: float = 25.0
    floor_max: float = 20.0
    dark_mean: float = 25.0
    gain_min: float = 0.5
    gain_max: float = 2.0
    timeout_s: float = 8.0
    roi: tuple[tuple[float, float], ...] = field(default=DEFAULT_ROI)


@dataclass(frozen=True)
class PlateVerdict:
    status: Status
    reason: Reason | None
    score: float | None  # the largest block excess over the floor
    floor: float | None  # the median block score
    shift: tuple[int, int] | None  # (dx, dy) at 160x90 that aligned the frames
    blocks: tuple[tuple[int, int], ...] = ()  # (column, row) of the blocks that differ
    reference_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "score": None if self.score is None else round(self.score, 1),
            "floor": None if self.floor is None else round(self.floor, 1),
            "shift": None if self.shift is None else list(self.shift),
            "blocks": [list(b) for b in self.blocks],
            "reference_at": self.reference_at,
        }


class PlateCheckError(Exception):
    """A frame Pillow cannot read."""


def _unsure(reason: Reason, reference_at: float | None = None, **kw: Any) -> PlateVerdict:
    return PlateVerdict("unsure", reason, kw.get("score"), kw.get("floor"), kw.get("shift"),
                        reference_at=reference_at)


def _decode(jpeg: bytes) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(jpeg))
        im.draft("L", (WORK_SIZE[0] * 2, WORK_SIZE[1] * 2))
        return im.convert("L").resize(WORK_SIZE, Image.Resampling.BOX)
    except Exception as exc:  # noqa: BLE001 - any unreadable input is the same failure
        raise PlateCheckError(f"{type(exc).__name__}: {exc}") from None


def prepare(jpeg: bytes) -> Image.Image:
    """The frame as the comparison sees it: L, 160x90, box-blurred. Raises ``PlateCheckError``."""
    return _decode(jpeg).filter(ImageFilter.BoxBlur(1))


def roi_mask(roi: Sequence[tuple[float, float]], size: tuple[int, int] = WORK_SIZE) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon([(x * size[0], y * size[1]) for x, y in roi], fill=255)
    return mask


def _mean(img: Image.Image, mask: Image.Image) -> float:
    return ImageStat.Stat(img, mask).mean[0]


def _median(img: Image.Image, mask: Image.Image) -> float:
    hist = img.histogram(mask)
    half, seen = sum(hist) / 2, 0
    for value, count in enumerate(hist):
        seen += count
        if seen >= half:
            return float(value)
    return 0.0


def too_dark(jpeg: bytes, cfg: PlateCheckSettings) -> bool:
    """Whether the frame is too dark to judge (mean inside the ROI under ``dark_mean``)."""
    return _mean(_decode(jpeg), roi_mask(cfg.roi)) < cfg.dark_mean


def _glare(img: Image.Image) -> Image.Image:
    """255 where the frame is not glare, 0 where it is (grown by 1 px)."""
    hot = img.point(lambda v: 255 if v >= GLARE else 0).filter(ImageFilter.MaxFilter(3))
    return ImageChops.invert(hot)


def _boxes(dx: int, dy: int) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
    """The reference's window and the current frame's window when ref(x, y) ~ cur(x + dx, y + dy)."""
    w, h = WORK_SIZE
    ref = (max(0, -dx), max(0, -dy), w - max(0, dx), h - max(0, dy))
    return ref, (ref[0] + dx, ref[1] + dy, ref[2] + dx, ref[3] + dy)


def compare(reference: Image.Image, current: Image.Image, cfg: PlateCheckSettings,
            reference_at: float | None = None) -> PlateVerdict:
    """Both from ``prepare``. Pure, no I/O."""
    roi = roi_mask(cfg.roi)
    ref_ok, cur_ok = _glare(reference), _glare(current)
    mask0 = ImageChops.multiply(ImageChops.multiply(roi, ref_ok), cur_ok)
    if ImageStat.Stat(mask0).sum[0] == 0:
        return _unsure("error", reference_at)
    gain = _median(reference, mask0) / max(_median(current, mask0), 1.0)
    if not cfg.gain_min <= gain <= cfg.gain_max:
        return _unsure("light", reference_at)
    current = current.point([min(255, round(v * gain)) for v in range(256)])

    ref_mask = ImageChops.multiply(roi, ref_ok)
    best: tuple[float, int, int] | None = None
    for dy in range(-SHIFT_Y, SHIFT_Y + 1):
        for dx in range(-SHIFT_X, SHIFT_X + 1):
            rb, cb = _boxes(dx, dy)
            m = ImageChops.multiply(ref_mask.crop(rb), cur_ok.crop(cb))
            if ImageStat.Stat(m).sum[0] == 0:
                continue
            residual = _mean(ImageChops.difference(reference.crop(rb), current.crop(cb)), m)
            if best is None or residual < best[0]:
                best = (residual, dx, dy)
    if best is None:
        return _unsure("error", reference_at)
    _, dx, dy = best
    shift = (dx, dy)
    if abs(dx) == SHIFT_X or abs(dy) == SHIFT_Y:
        return _unsure("shifted", reference_at, shift=shift)

    rb, cb = _boxes(dx, dy)
    r_win, c_win = reference.crop(rb), current.crop(cb)
    d_int = ImageChops.difference(r_win, c_win)
    d_edge = ImageChops.difference(r_win.filter(ImageFilter.FIND_EDGES), c_win.filter(ImageFilter.FIND_EDGES))
    diff = Image.new("L", WORK_SIZE, 0)
    diff.paste(ImageChops.lighter(d_int, d_edge), rb[:2])
    mask = Image.new("L", WORK_SIZE, 0)
    mask.paste(ImageChops.multiply(ref_mask.crop(rb), cur_ok.crop(cb)), rb[:2])

    scores: dict[tuple[int, int], float] = {}
    for row in range(WORK_SIZE[1] // BLOCK):
        for col in range(WORK_SIZE[0] // BLOCK):
            box = (col * BLOCK, row * BLOCK, (col + 1) * BLOCK, (row + 1) * BLOCK)
            m = mask.crop(box)
            if ImageStat.Stat(m).mean[0] / 255 < BLOCK_COVER:
                continue
            scores[(col, row)] = _mean(diff.crop(box), m)
    if len(scores) < MIN_BLOCKS:
        return _unsure("error", reference_at, shift=shift)
    floor = statistics.median(scores.values())
    excess = {b: s - floor for b, s in scores.items()}
    top = max(excess.values())
    if floor > cfg.floor_max:
        return _unsure("mismatch", reference_at, score=top, floor=floor, shift=shift)
    hits = tuple(sorted(b for b, e in excess.items() if e >= cfg.occupied_min))
    if hits:
        return PlateVerdict("occupied", None, top, floor, shift, hits, reference_at)
    if top < cfg.empty_max:
        return PlateVerdict("empty", None, top, floor, shift, (), reference_at)
    return _unsure("doubt", reference_at, score=top, floor=floor, shift=shift)


def judge(
    current: bytes | None,
    reference: bytes | None,
    cfg: PlateCheckSettings,
    *,
    reference_at: float | None = None,
    light_on: bool | None = None,
) -> PlateVerdict:
    """The verdict for a fresh frame. Never raises: any failure is ``unsure``."""
    if reference is None:
        return _unsure("no_reference")
    if current is None:
        return _unsure("camera", reference_at)
    if light_on is False:
        return _unsure("light_off", reference_at)
    try:
        cur_raw, ref_raw = _decode(current), _decode(reference)
        roi = roi_mask(cfg.roi)
        if _mean(cur_raw, roi) < cfg.dark_mean:
            return _unsure("dark", reference_at)
        if _mean(ref_raw, roi) < cfg.dark_mean:
            return _unsure("error", reference_at)
        blur = ImageFilter.BoxBlur(1)
        return compare(ref_raw.filter(blur), cur_raw.filter(blur), cfg, reference_at)
    except PlateCheckError:
        return _unsure("error", reference_at)
    except Exception:
        log.exception("the plate check failed")
        return _unsure("error", reference_at)


def annotate(jpeg: bytes, verdict: PlateVerdict, cfg: PlateCheckSettings) -> bytes:
    """The frame with the ROI outlined and the differing blocks boxed, for tuning. JPEG."""
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    if im.width > ANNOTATE_WIDTH:
        im = im.resize((ANNOTATE_WIDTH, round(im.height * ANNOTATE_WIDTH / im.width)))
    draw = ImageDraw.Draw(im)
    w, h = im.size
    draw.polygon([(x * w, y * h) for x, y in cfg.roi], outline=(255, 200, 0), width=2)
    sx, sy = w / WORK_SIZE[0], h / WORK_SIZE[1]
    dx, dy = verdict.shift or (0, 0)
    for col, row in verdict.blocks:
        x0, y0 = (col * BLOCK + dx) * sx, (row * BLOCK + dy) * sy
        draw.rectangle([x0, y0, x0 + BLOCK * sx, y0 + BLOCK * sy], outline=(255, 40, 40), width=3)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()
