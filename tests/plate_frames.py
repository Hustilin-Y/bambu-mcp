"""Synthetic camera frames of the P2S bed for the empty-plate check tests.

No real camera frames live in git (the room is in the shot). These frames copy the layout of the
real one: a bright back wall at the top, a dark textured bed as a trapezoid around the default ROI,
a black front rim below, and a specular glare in the front right. Deterministic for a given seed.
"""

from __future__ import annotations

import io
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

# The bed as the camera sees it, normalised (x, y), a little larger than plate_check.DEFAULT_ROI.
BED = ((0.0, 0.42), (0.12, 0.29), (0.30, 0.26), (0.72, 0.25), (0.92, 0.29), (1.0, 0.40), (1.0, 0.84),
       (0.5, 0.68), (0.0, 0.47))
GLARE = (0.80, 0.62, 0.97, 0.80)


def _px(points, size):
    w, h = size
    return [(x * w, y * h) for x, y in points]


def _noise(size, seed, amplitude):
    """A grey image of values 0..2*amplitude, seeded."""
    rng = random.Random(seed)
    raw = Image.frombytes("L", size, rng.randbytes(size[0] * size[1]))
    return raw.point(lambda v: v * (2 * amplitude) // 255)


def plate(
    seed: int = 0,
    *,
    texture: int = 7,
    light: float = 1.0,
    offset: int = 0,
    dy: int = 0,
    part: tuple[float, float, float, float, int] | None = None,
    glare: bool = True,
    size: tuple[int, int] = (640, 360),
    bed_gray: int = 70,
) -> bytes:
    """One JPEG frame. ``texture`` is the plate's identity (the same plate keeps it), ``seed`` the
    frame's own sensor noise. ``part`` is (x, y, w, h, gray) in normalised coordinates."""
    w, h = size
    img = Image.new("L", size, 15)  # the front rim and below
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w, int(0.27 * h)], fill=150)  # the back wall
    bed = Image.new("L", size, 0)
    ImageDraw.Draw(bed).polygon(_px(BED, size), fill=255)
    surface = ImageChops.add(Image.new("L", size, bed_gray), _noise(size, 1000 + texture, 12), 1.0, -12)
    img.paste(surface, (0, 0), bed)
    if part is not None:
        x, y, pw, ph, gray = part
        draw.rectangle([x * w, y * h, (x + pw) * w, (y + ph) * h], fill=gray)
    if glare:
        spot = Image.new("L", size, 0)
        ImageDraw.Draw(spot).ellipse([GLARE[0] * w, GLARE[1] * h, GLARE[2] * w, GLARE[3] * h], fill=255)
        spot = spot.filter(ImageFilter.GaussianBlur(max(2, w // 160)))
        img = ImageChops.lighter(img, spot)
    img = ImageChops.add(img, _noise(size, seed, 3), 1.0, -3)
    if light != 1.0 or offset:
        img = img.point(lambda v: max(0, min(255, round(v * light + offset))))
    if dy:
        moved = Image.new("L", size, 15)
        moved.paste(img, (0, dy))
        img = moved
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=85)
    return buf.getvalue()
