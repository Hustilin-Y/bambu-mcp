"""Synthetic wall scans for the banding tests (and, later, the scan intake tests).

A wall seen face on, layers as horizontal rows: brightness depends on the row only. Deterministic for a
given seed. 25 px/mm and 0.2 mm layers make a layer period of 5 px.
"""

from __future__ import annotations

import io
import math
import random
import struct
import zlib

from PIL import Image, ImageDraw


def wall(
    width: int = 600,
    height: int = 1200,
    *,
    period: float = 5.0,
    amp: float = 20.0,
    wave_period: float | None = None,
    wave_amp: float = 6.0,
    noise_amp: float = 0.0,
    seed: int = 0,
    base: float = 128.0,
) -> Image.Image:
    """Sinusoidal layer stripes, plus an optional slow brightness wave and random row offsets."""
    rng = random.Random(seed)
    column = Image.new("L", (1, height))
    values = []
    for row in range(height):
        v = base + amp * math.sin(2 * math.pi * row / period)
        if wave_period:
            v += wave_amp * math.sin(2 * math.pi * row / wave_period)
        if noise_amp:
            v += rng.uniform(-noise_amp, noise_amp)
        values.append(max(0, min(255, round(v))))
    column.putdata(values)
    return column.resize((width, height), Image.NEAREST)


def add_ticks(img: Image.Image, *, side: str = "left", spacing: int = 125, thickness: int = 15, depth: int = 70) -> Image.Image:
    """Dark tick grooves every ``spacing`` px in the 10 % end strip of the face."""
    out = img.copy()
    width, height = out.size
    strip = max(1, width // 10)
    x0, x1 = (0, strip - 1) if side == "left" else (width - strip, width - 1)
    draw = ImageDraw.Draw(out)
    for y in range(spacing // 2, height, spacing):
        draw.rectangle((x0, y, x1, y + thickness - 1), fill=max(0, 128 - depth))
    return out


def with_margins(img: Image.Image, *, top: int = 0, bottom: int = 0, top_value: int = 255, bottom_value: int = 255) -> Image.Image:
    """The face with a flat band above and below: white paper, or a dark base margin."""
    width, height = img.size
    out = Image.new("L", (width, height + top + bottom), top_value)
    out.paste(img, (0, top))
    out.paste(Image.new("L", (width, bottom), bottom_value), (0, top + height))
    return out


def with_background(img: Image.Image, *, left: int, right: int, seed: int = 0) -> Image.Image:
    """The face with an out-of-focus scene at either side, as a phone photo has it.

    Each side band is blurred (no layer texture), a few grey levels off the face on average and wavy
    along the layers: slow sinusoids with periods in the tick search range, so a tick strip that takes
    in the background loses the ticks.
    """
    rng = random.Random(seed)
    width, height = img.size
    out = Image.new("L", (width + left + right, height))
    out.paste(img, (left, 0))
    for x0, band in ((0, left), (left + width, right)):
        if band <= 0:
            continue
        level = rng.uniform(100, 115)
        waves = [(rng.uniform(80, 400), rng.uniform(0, 2 * math.pi), rng.uniform(15, 30)) for _ in range(6)]
        column = Image.new("L", (1, height))
        column.putdata([
            max(0, min(255, round(level + sum(a * math.sin(2 * math.pi * y / p + f) for p, f, a in waves))))
            for y in range(height)
        ])
        out.paste(column.resize((band, height), Image.NEAREST), (x0, 0))
    return out


def png(img: Image.Image, *, dpi: float | None = None) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", dpi=(dpi, dpi) if dpi else None)
    return buf.getvalue()


def jpeg(img: Image.Image, *, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def png_header_only(width: int, height: int) -> bytes:
    """A PNG that claims width x height but holds no pixels: enough for Pillow to read the size."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"\x00")) + chunk(b"IEND", b"")
