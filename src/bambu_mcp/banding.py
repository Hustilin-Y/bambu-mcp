"""Banding analysis of a scanned reference wall coupon.

The owner prints a wall coupon and scans its face on a flatbed scanner (or takes a phone photo with side
light). This module turns the image into a banding index and a class: ``clean``, ``periodic`` (the
mechanics: a ripple that repeats every N layers) or ``noise`` (the extrusion: uneven, no period).

Pillow and the standard library only (no numpy on the service, MemoryMax 150M). Pixel work stays in
Pillow: the profiles are built in strips of ``CHUNK`` lines as float32 so a 4000x6000 scan never exists
as floats at once. Only the 1-D profiles (a few thousand values) go through the own radix-2 FFT.

1. Open, refuse over ``MAX_PIXELS`` before decoding (a JPEG may be brought under the cap by ``draft``),
   grayscale.
2. Scale in px per mm: the given value, else the DPI of the file, else the tick strip of the coupon
   (grooves every 5 mm), looked for in both end strips of the face.
3. For each axis a profile = the mean over the central 60 % band, detrended by a linear fit. The layers
   lie along the axis whose spectrum has the larger peak within +-10 % of the layer frequency.
4. ``index`` = 100 x RMS of the profile below 0.8 x the layer frequency, divided by the profile mean.
5. ``kind`` from the index and from the strongest peak in that low band against its median power.
"""

from __future__ import annotations

import array
import cmath
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from PIL import Image

MAX_PIXELS = 40_000_000
MIN_PX_PER_LAYER = 4.0

TICK_SPACING_MM = 5.0
TICK_PERIOD_MAX_PX = 400.0
TICK_STRIP = 0.10  # each end strip of the face
TICK_MIN_AMPLITUDE = 1.0  # grey levels of the tick fundamental
TICK_MIN_RATIO = 10.0  # tick peak over the median amplitude of the searched band
MIN_TRUSTED_DPI = 100.0  # JPEGs of phones carry 72 or 1 and mean nothing

CENTRAL_BAND = (0.2, 0.8)
LAYER_WINDOW = 0.10  # the layer peak is searched within +-10 % of the layer frequency
LOW_PASS = 0.8  # of the layer frequency
CHUNK = 256

CLEAN_INDEX = 0.5  # percent
# First guess was 6, but the max of ~200 independent exponential bins over their median is already
# about 7.6 for plain white noise, so 6 called noise "periodic". 15 leaves ~0.6 % of false positives.
PERIODIC_PEAK_RATIO = 15.0

Kind = Literal["clean", "periodic", "noise"]
Axis = Literal["rows", "columns"]
ScaleSource = Literal["dpi", "ticks", "given"]


class BandingError(Exception):
    """The image cannot be analysed. ``text`` is Russian, for the owner."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


@dataclass(frozen=True)
class BandingReport:
    index: float
    kind: Kind
    period_layers: float | None
    px_per_mm: float
    scale_source: ScaleSource
    axis: Axis
    layer_peak_px: float


def fft(values: Sequence[complex]) -> list[complex]:
    """Iterative radix-2 FFT. The length must be a power of two."""
    n = len(values)
    if n == 0 or n & (n - 1):
        raise ValueError("length must be a power of two")
    bits = n.bit_length() - 1
    a = [values[int(f"{i:0{bits}b}"[::-1], 2) if bits else 0] for i in range(n)]
    size = 2
    while size <= n:
        half = size // 2
        twiddle = [cmath.exp(-2j * math.pi * k / size) for k in range(half)]
        for start in range(0, n, size):
            for k in range(half):
                even = a[start + k]
                odd = a[start + k + half] * twiddle[k]
                a[start + k] = even + odd
                a[start + k + half] = even - odd
        size *= 2
    return a


def _detrend(profile: Sequence[float]) -> list[float]:
    n = len(profile)
    mean_x = (n - 1) / 2
    mean_y = sum(profile) / n
    sxx = sum((i - mean_x) ** 2 for i in range(n))
    sxy = sum((i - mean_x) * (v - mean_y) for i, v in enumerate(profile))
    slope = sxy / sxx if sxx else 0.0
    return [v - mean_y - slope * (i - mean_x) for i, v in enumerate(profile)]


def _padded_fft(samples: Sequence[float]) -> tuple[list[complex], int]:
    size = 1
    while size < len(samples):
        size *= 2
    return fft([complex(v) for v in samples] + [0j] * (size - len(samples))), size


def _amplitudes(profile: Sequence[float]) -> tuple[list[float], int]:
    """One-sided amplitude spectrum (grey levels) of the detrended, Hann-windowed profile."""
    n = len(profile)
    window = [0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1)) for i in range(n)] if n > 1 else [1.0]
    spectrum, size = _padded_fft([v * w for v, w in zip(_detrend(profile), window, strict=True)])
    norm = 2 / sum(window)
    return [abs(spectrum[k]) * norm for k in range(size // 2 + 1)], size


def _peak(amps: Sequence[float], lo: int, hi: int) -> tuple[float, float]:
    """The strongest bin in lo..hi: (amplitude, fractional bin from a parabola through the log amplitudes)."""
    lo = max(lo, 1)
    hi = min(max(hi, lo), len(amps) - 2)
    best = max(range(lo, hi + 1), key=lambda k: amps[k])
    if best <= 0 or amps[best - 1] <= 0 or amps[best + 1] <= 0 or amps[best] <= 0:
        return amps[best], float(best)
    left, mid, right = (math.log(amps[best + d]) for d in (-1, 0, 1))
    denom = left - 2 * mid + right
    shift = 0.5 * (left - right) / denom if denom else 0.0
    return amps[best], best + max(-0.5, min(0.5, shift))


def _profile(gray: Image.Image, axis: Axis, cross_lo: float, cross_hi: float) -> list[float]:
    """Mean over the band cross_lo..cross_hi of the other dimension, one value per row (or column)."""
    width, height = gray.size
    values: list[float] = []
    if axis == "rows":
        x0 = int(width * cross_lo)
        x1 = max(x0 + 1, int(width * cross_hi))
        for y in range(0, height, CHUNK):
            y1 = min(height, y + CHUNK)
            strip = gray.crop((x0, y, x1, y1)).convert("F").resize((1, y1 - y), Image.BOX)
            values.extend(array.array("f", strip.tobytes()))
    else:
        y0 = int(height * cross_lo)
        y1 = max(y0 + 1, int(height * cross_hi))
        for x in range(0, width, CHUNK):
            x1 = min(width, x + CHUNK)
            strip = gray.crop((x, y0, x1, y1)).convert("F").resize((x1 - x, 1), Image.BOX)
            values.extend(array.array("f", strip.tobytes()))
    return values


def _open(data: bytes) -> tuple[Image.Image, float, tuple[float, float] | None]:
    """Grayscale image, the factor by which JPEG draft shrank it (1.0 if it did not) and the file DPI."""
    try:
        img = Image.open(io.BytesIO(data))
        width, height = img.size
        shrink = 1.0
        if width * height > MAX_PIXELS and img.format == "JPEG":
            factor = math.ceil(math.sqrt(width * height / MAX_PIXELS))
            img.draft("L", (width // factor, height // factor))
            shrink = width / img.size[0]
        if img.size[0] * img.size[1] > MAX_PIXELS:
            raise BandingError(
                f"Снимок слишком большой ({width} x {height} пикселей). "
                "Сканируйте только купон, без полей и соседних предметов, или уменьшите разрешение."
            )
        dpi = img.info.get("dpi")
        gray = img.convert("L")
    except BandingError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise BandingError(
            "Не удалось открыть изображение. Пришлите скан или фото купона в формате JPEG или PNG."
        ) from None
    return gray, shrink, dpi


def _tick_scale(gray: Image.Image, axis: Axis, layer_height_mm: float) -> float | None:
    """px per mm from the tick strip: the stronger of the two end strips, period / 5 mm."""
    # A tick period is at least 5 mm / layer height times the minimum px per layer, which also keeps
    # the layer stripes of the wall itself out of the search.
    lo_period = max(2.0, MIN_PX_PER_LAYER * TICK_SPACING_MM / layer_height_mm)
    if lo_period >= TICK_PERIOD_MAX_PX:
        return None
    best: tuple[float, float] | None = None
    for cross in ((0.0, TICK_STRIP), (1.0 - TICK_STRIP, 1.0)):
        profile = _profile(gray, axis, *cross)
        if len(profile) < 2 * lo_period:
            continue
        amps, size = _amplitudes(profile)
        lo, hi = math.ceil(size / TICK_PERIOD_MAX_PX), math.floor(size / lo_period)
        if hi <= lo + 1:
            continue
        amplitude, bin_ = _peak(amps, lo, hi)
        band = sorted(amps[lo : hi + 1])
        if amplitude < TICK_MIN_AMPLITUDE or amplitude < TICK_MIN_RATIO * band[len(band) // 2]:
            continue
        if best is None or amplitude > best[0]:
            best = (amplitude, size / bin_)
    return None if best is None else best[1] / TICK_SPACING_MM


def analyze_wall(data: bytes, *, layer_height_mm: float, px_per_mm: float | None = None) -> BandingReport:
    gray, shrink, dpi = _open(data)
    scale: float | None = None
    source: ScaleSource = "ticks"
    if px_per_mm is not None:
        scale, source = px_per_mm / shrink, "given"
    elif dpi and min(dpi) >= MIN_TRUSTED_DPI:
        scale, source = min(dpi) / 25.4 / shrink, "dpi"

    candidates: list[tuple[Axis, float]] = []
    for axis in ("rows", "columns"):
        axis_scale = scale if scale is not None else _tick_scale(gray, axis, layer_height_mm)
        if axis_scale is not None:
            candidates.append((axis, axis_scale))
    if not candidates:
        raise BandingError(
            "Не удалось определить масштаб изображения. Укажите разрешение сканера (600 dpi) "
            "или снимите купон так, чтобы в кадре была полоса с рисками через 5 мм."
        )
    if any(layer_height_mm * s < MIN_PX_PER_LAYER for _, s in candidates):
        raise BandingError(
            f"Слишком низкое разрешение: на один слой приходится меньше {MIN_PX_PER_LAYER:g} пикселей. "
            "Сканируйте купон с разрешением 600 dpi."
        )

    best = None
    for axis, axis_scale in candidates:
        profile = _profile(gray, axis, *CENTRAL_BAND)
        amps, size = _amplitudes(profile)
        f_layer = 1 / (layer_height_mm * axis_scale)
        amplitude, bin_ = _peak(amps, math.ceil((1 - LAYER_WINDOW) * f_layer * size),
                                math.floor((1 + LAYER_WINDOW) * f_layer * size))
        if best is None or amplitude > best[0]:
            best = (amplitude, bin_, axis, axis_scale, profile, amps, size, f_layer)
    _, layer_bin, axis, axis_scale, profile, amps, size, f_layer = best

    n = len(profile)
    mean = sum(profile) / n
    if mean <= 0:
        raise BandingError("Изображение слишком тёмное, анализ невозможен. Пересканируйте купон.")
    k_max = math.floor(LOW_PASS * f_layer * size)
    spectrum, _ = _padded_fft(_detrend(profile))
    energy = 2 / size * sum(abs(spectrum[k]) ** 2 for k in range(1, k_max + 1))
    index = 100 * math.sqrt(energy / n) / mean

    kind: Kind = "noise"
    period_layers: float | None = None
    if index < CLEAN_INDEX:
        kind = "clean"
    else:
        k_min = math.ceil(2 * size / n)
        low = [a * a for a in amps[k_min : k_max + 1]]
        if len(low) >= 8:
            median = sorted(low)[len(low) // 2]
            peak_amp, peak_bin = _peak(amps, k_min, k_max)
            if peak_amp**2 > PERIODIC_PEAK_RATIO * median:
                kind = "periodic"
                period_layers = (size / peak_bin) / (layer_height_mm * axis_scale)
    return BandingReport(
        index=index,
        kind=kind,
        period_layers=period_layers,
        px_per_mm=axis_scale,
        scale_source=source,
        axis=axis,
        layer_peak_px=size / layer_bin,
    )
