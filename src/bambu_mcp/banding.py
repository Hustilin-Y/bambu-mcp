"""Banding analysis of a scanned reference wall coupon.

The owner prints a wall coupon and scans its face on a flatbed scanner (or takes a phone photo with side
light). This module turns the image into a banding index and a class: ``clean``, ``periodic`` (the
mechanics: a ripple that repeats every N layers) or ``noise`` (the extrusion: uneven, no period).

Pillow and the standard library only (no numpy on the service, MemoryMax 150M). Pixel work stays in
Pillow: the profiles are built in strips of ``CHUNK`` lines as float32 so a 4000x6000 scan never exists
as floats at once. Only the 1-D profiles (a few thousand values) go through the own radix-2 FFT.

1. Open, refuse over ``MAX_PIXELS`` before decoding (a JPEG may be brought under the cap by ``draft``),
   grayscale.
2. For each axis, the face's extent across the layers: on a phone photo it does not fill the frame. The
   face is where the lines along the axis differ from their neighbours (the layer texture), the blurred
   scene beside it is not. Without such an edge (a scan of the face alone) the extent is the whole image.
3. Scale in px per mm: the given value, else the DPI of the file, else the tick strip of the coupon
   (grooves every 5 mm), looked for in both end strips of the face.
4. For each axis a profile = the mean over the central 60 % band of the face, detrended by a linear fit. The layers
   lie along the axis whose spectrum has the larger peak within +-10 % of the layer frequency.
5. ``index`` = 100 x RMS of the profile below 0.8 x the layer frequency, divided by the profile mean.
6. ``kind`` from the index and from the strongest peak in that low band against its median power.
"""

from __future__ import annotations

import array
import cmath
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageChops

MAX_PIXELS = 20_000_000
MIN_PX_PER_LAYER = 4.0

TICK_SPACING_MM = 5.0
TICK_PERIOD_MAX_PX = 400.0
TICK_STRIP = 0.10  # each end strip of the face
TICK_MIN_AMPLITUDE = 1.0  # grey levels of the tick fundamental
TICK_MIN_RATIO = 10.0  # tick peak over the median amplitude of the searched band
MIN_TRUSTED_DPI = 100.0  # JPEGs of phones carry 72 or 1 and mean nothing

CENTRAL_BAND = (0.2, 0.8)  # of the face
FACE_REL = 0.4  # a cross position belongs to the face while its layer texture is this share of the face's
FACE_SMOOTH = 0.01  # the texture profile is smoothed over this share of its length
FACE_MIN_TEXTURE = 1.0  # grey levels: weaker texture in the middle and there is no face to find
FACE_MIN_SHARE = 0.3  # a face found narrower than this share of the image is not trusted
LAYER_WINDOW = 0.10  # the layer peak is searched within +-10 % of the layer frequency
LOW_PASS = 0.8  # of the layer frequency
CHUNK = 256
MIN_LAYERS = 20  # fewer layers on the wall than this and the spectrum says nothing
TRIM_SMOOTH_LAYERS = 3  # the profile is smoothed over this many layers to find the wall edges
TRIM_REL = 0.2  # an outer run that departs from the median by more than this share is margin
TRIM_MAD = 6.0  # ... or by more than this many MADs
FLAT_TOL_REL = 0.01  # an end run is flat while it stays within this share of its own level (min 1 grey level)
STEP_REL = 0.02  # a flat end run is a margin if its level differs from the wall's by this share ...
STEP_MAD = 3.0  # ... and by this many MADs of the wall

CLEAN_INDEX = 0.5  # percent
# First guess was 6, but the max of ~200 independent exponential bins over their median is already
# about 7.6 for plain white noise, so 6 called noise "periodic". 15 leaves ~0.6 % of false positives.
PERIODIC_PEAK_RATIO = 15.0
PERIODIC_MIN_PERCENT = 0.3  # and the peak amplitude is at least this share of the profile mean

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


@dataclass(frozen=True)
class _Spectrum:
    amps: list[float]  # one-sided amplitude (grey levels) per bin
    size: int  # padded FFT length
    window_power: float  # sum of squared window, to turn bin power into variance


def _amplitudes(profile: Sequence[float]) -> _Spectrum:
    """Spectrum of the detrended, Hann-windowed profile. The window keeps the strong layer peak's
    sidelobes out of the low band."""
    n = len(profile)
    window = [0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1)) for i in range(n)] if n > 1 else [1.0]
    spectrum, size = _padded_fft([v * w for v, w in zip(_detrend(profile), window, strict=True)])
    norm = 2 / sum(window)
    return _Spectrum([abs(spectrum[k]) * norm for k in range(size // 2 + 1)], size, sum(w * w for w in window))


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


def _texture(gray: Image.Image, axis: Axis) -> list[float]:
    """Mean absolute difference between neighbouring lines along the axis, per cross position.

    For ``rows`` (layers as rows) that is, per column, how much each row differs from the next one.
    """
    width, height = gray.size
    if axis == "rows":
        if height < 2:
            return [0.0] * width
        sums = [0.0] * width
        for y in range(0, height - 1, CHUNK):
            y1 = min(height - 1, y + CHUNK)
            diff = ImageChops.difference(gray.crop((0, y, width, y1)), gray.crop((0, y + 1, width, y1 + 1)))
            means = array.array("f", diff.convert("F").resize((width, 1), Image.BOX).tobytes())
            for x, v in enumerate(means):
                sums[x] += v * (y1 - y)
        return [v / (height - 1) for v in sums]
    if width < 2:
        return [0.0] * height
    sums = [0.0] * height
    for x in range(0, width - 1, CHUNK):
        x1 = min(width - 1, x + CHUNK)
        diff = ImageChops.difference(gray.crop((x, 0, x1, height)), gray.crop((x + 1, 0, x1 + 1, height)))
        means = array.array("f", diff.convert("F").resize((1, height), Image.BOX).tobytes())
        for y, v in enumerate(means):
            sums[y] += v * (x1 - x)
    return [v / (width - 1) for v in sums]


def _face_extent(gray: Image.Image, axis: Axis) -> tuple[float, float]:
    """The face's extent across the layers, as shares of the image: (0.0, 1.0) when it fills the frame.

    From the middle outwards while the smoothed layer texture stays above FACE_REL of its median over
    the middle half: the background of a photo is out of focus and has hardly any. Grown from the middle
    rather than trimmed from the ends, so a sharp object at the frame edge does not stop the trim.
    """
    texture = _texture(gray, axis)
    n = len(texture)
    if n < 8:
        return 0.0, 1.0
    w = max(1, round(FACE_SMOOTH * n))
    smooth = _smoothed(texture, w)
    middle = _median(smooth[n // 4 : n - n // 4])
    if middle < FACE_MIN_TEXTURE:
        return 0.0, 1.0
    limit = FACE_REL * middle
    lo = hi = n // 2
    while lo > 0 and smooth[lo - 1] >= limit:
        lo -= 1
    while hi < n and smooth[hi] >= limit:
        hi += 1
    # The smoothing smears the edge by up to its width: keep that much off the background, as a safety edge.
    if lo > 0:
        lo += w
    if hi < n:
        hi -= w
    if hi - lo < FACE_MIN_SHARE * n:
        return 0.0, 1.0
    return lo / n, hi / n


def _within(extent: tuple[float, float], lo: float, hi: float) -> tuple[float, float]:
    """The band lo..hi (shares of the face) as shares of the image."""
    start, span = extent[0], extent[1] - extent[0]
    return start + lo * span, start + hi * span


def _bytes_per_pixel(img: Image.Image) -> int:
    return len(img.getbands()) * (2 if img.mode.startswith("I;16") else 4 if img.mode in ("I", "F") else 1)


def _open(data: bytes) -> tuple[Image.Image, float, tuple[float, float] | None]:
    """Grayscale image, the factor by which JPEG draft shrank it (1.0 if it did not) and the file DPI.

    A JPEG always goes through ``draft("L", ...)`` so libjpeg emits grayscale directly: a full RGB decode
    plus an L copy would not fit the service's memory limit. Other formats are capped on decoded bytes.
    """
    too_big = (
        "Снимок слишком большой ({w} x {h} пикселей). "
        "Сканируйте только купон, без полей и соседних предметов, или уменьшите разрешение."
    )
    try:
        img = Image.open(io.BytesIO(data))
        width, height = img.size
        dpi = img.info.get("dpi")
        shrink = 1.0
        if img.format == "JPEG":
            factor = max(1, math.ceil(math.sqrt(width * height / MAX_PIXELS)))
            img.draft("L", (width // factor, height // factor))
            shrink = width / img.size[0]
        if img.size[0] * img.size[1] * _bytes_per_pixel(img) > MAX_PIXELS:
            raise BandingError(too_big.format(w=width, h=height))
        if img.mode in ("I", "F"):
            raise BandingError(
                "Формат изображения (32 бита на канал) не поддерживается. "
                "Сохраните скан как JPEG или PNG на 8 или 16 бит."
            )
        if img.mode.startswith("I;16"):
            img = img.point(lambda v: v * (1 / 256))
        gray = img if img.mode == "L" else img.convert("L")
    except BandingError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise BandingError(
            "Не удалось открыть изображение. Пришлите скан или фото купона в формате JPEG или PNG."
        ) from None
    return gray, shrink, dpi


def _smoothed(profile: Sequence[float], width: int) -> list[float]:
    n = len(profile)
    w = max(1, min(width, n))
    csum = [0.0]
    for v in profile:
        csum.append(csum[-1] + v)
    return [(csum[min(n, i + w)] - csum[i]) / min(w, n - i) for i in range(n)]


def _median(values: Sequence[float]) -> float:
    return sorted(values)[len(values) // 2]


def _trim_margins(profile: list[float], smooth_px: int) -> list[float]:
    """Cut the margins around the wall, a pale one included (white paper against a white filament)."""
    return _trim_outliers(_trim_flat_steps(profile, smooth_px), smooth_px)


def _trim_flat_steps(profile: list[float], smooth_px: int) -> list[float]:
    """Cut a flat run at either end that sits at another level than the wall (a step edge).

    Even a few percent of level shift between margin and wall leaks into the whole spectrum as a 1/f
    ramp and shows as banding. A flat run (smoothed profile within a tight tolerance of its first value)
    is told from real banding by its flatness: a ripple or a slow wave does not hold still for layers.
    """
    n = len(profile)
    w = max(1, min(smooth_px, n))
    smooth = _smoothed(profile, w)

    def run(values: Sequence[float]) -> int:
        tol = max(1.0, FLAT_TOL_REL * abs(values[0]))
        k = 0
        while k < len(values) and abs(values[k] - values[0]) <= tol:
            k += 1
        return k

    min_run = max(2, w // 2)
    lo_run, hi_run = run(smooth), run(smooth[::-1])
    if lo_run + hi_run >= n:
        return profile
    inner = smooth[lo_run : n - hi_run]
    inner_median = _median(inner)
    inner_mad = _median([abs(v - inner_median) for v in inner])
    limit = max(STEP_REL * abs(inner_median), STEP_MAD * inner_mad)
    lo = hi = 0
    if lo_run >= min_run and abs(smooth[0] - inner_median) > limit:
        lo = lo_run + w
    if hi_run >= min_run and abs(smooth[-1] - inner_median) > limit:
        hi = hi_run + w
    if lo + hi >= n:
        return profile
    return profile[lo : n - hi]


def _trim_outliers(profile: list[float], smooth_px: int) -> list[float]:
    """Cut the outer runs that are not the wall (paper, the base margin): they dominate the spectrum.

    The profile is smoothed over a few layers so the stripes do not count, and runs at either end that
    depart from the median by more than TRIM_REL of it (or TRIM_MAD MADs) are dropped, plus the smoothing
    width as a safety edge.
    """
    n = len(profile)
    w = max(1, min(smooth_px, n))
    smooth = _smoothed(profile, w)
    median = _median(smooth)
    mad = _median([abs(v - median) for v in smooth])
    limit = max(TRIM_MAD * mad, TRIM_REL * abs(median))
    lo, hi = 0, n
    while lo < hi and abs(smooth[lo] - median) > limit:
        lo += 1
    while hi > lo and abs(smooth[hi - 1] - median) > limit:
        hi -= 1
    if lo > 0:
        lo = min(hi, lo + w)
    if hi < n:
        hi = max(lo, hi - w)
    return profile[lo:hi]


def _tick_scale(gray: Image.Image, axis: Axis, layer_height_mm: float, face: tuple[float, float]) -> float | None:
    """px per mm from the tick strip: the stronger of the two end strips, period / 5 mm."""
    # A tick period is at least 5 mm / layer height times the minimum px per layer, which also keeps
    # the layer stripes of the wall itself out of the search.
    lo_period = max(2.0, MIN_PX_PER_LAYER * TICK_SPACING_MM / layer_height_mm)
    if lo_period >= TICK_PERIOD_MAX_PX:
        return None
    best: tuple[float, float] | None = None
    for cross in (_within(face, 0.0, TICK_STRIP), _within(face, 1.0 - TICK_STRIP, 1.0)):
        profile = _trim_margins(_profile(gray, axis, *cross), round(TRIM_SMOOTH_LAYERS * MIN_PX_PER_LAYER))
        if len(profile) < 2 * lo_period:
            continue
        amps, size = (sp := _amplitudes(profile)).amps, sp.size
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

    candidates: list[tuple[Axis, float, tuple[float, float]]] = []
    for axis in ("rows", "columns"):
        face = _face_extent(gray, axis)
        axis_scale = scale if scale is not None else _tick_scale(gray, axis, layer_height_mm, face)
        if axis_scale is not None:
            candidates.append((axis, axis_scale, face))
    if not candidates:
        raise BandingError(
            "Не удалось определить масштаб изображения. Укажите разрешение сканера (600 dpi) "
            "или снимите купон так, чтобы в кадре была полоса с рисками через 5 мм."
        )
    if any(layer_height_mm * s < MIN_PX_PER_LAYER for _, s, _ in candidates):
        dpi_needed = math.ceil(MIN_PX_PER_LAYER * 25.4 / layer_height_mm / 50) * 50
        raise BandingError(
            f"Слишком низкое разрешение: на один слой приходится меньше {MIN_PX_PER_LAYER:g} пикселей. "
            f"Для слоя {layer_height_mm:g} мм сканируйте купон с разрешением не ниже {dpi_needed} dpi."
        )

    best = None
    for axis, axis_scale, face in candidates:
        layer_px = layer_height_mm * axis_scale
        band = _within(face, *CENTRAL_BAND)
        profile = _trim_margins(_profile(gray, axis, *band), round(TRIM_SMOOTH_LAYERS * layer_px))
        if len(profile) < MIN_LAYERS * layer_px:
            continue
        spec = _amplitudes(profile)
        f_layer = 1 / layer_px
        amplitude, bin_ = _peak(spec.amps, math.ceil((1 - LAYER_WINDOW) * f_layer * spec.size),
                                math.floor((1 + LAYER_WINDOW) * f_layer * spec.size))
        if best is None or amplitude > best[0]:
            best = (amplitude, bin_, axis, axis_scale, profile, spec, f_layer)
    if best is None:
        raise BandingError(
            f"На снимке слишком мало слоёв для анализа: нужно не меньше {MIN_LAYERS}. "
            "Сканируйте купон целиком, без обрезки."
        )
    _, layer_bin, axis, axis_scale, profile, spec, f_layer = best
    amps, size = spec.amps, spec.size

    n = len(profile)
    mean = sum(profile) / n
    if mean <= 0:
        raise BandingError("Изображение слишком тёмное, анализ невозможен. Пересканируйте купон.")
    # Variance below the cutoff from the windowed spectrum: (amp * sum(w) / 2)^2 is the bin power, and a
    # bin of a signal of variance v holds v * sum(w^2) on average.
    k_max = math.floor(LOW_PASS * f_layer * size)
    window_sum = n / 2
    variance = 2 / size * sum((amps[k] * window_sum / 2) ** 2 for k in range(1, k_max + 1)) / spec.window_power
    index = 100 * math.sqrt(variance) / mean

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
            if peak_amp**2 > PERIODIC_PEAK_RATIO * median and 100 * peak_amp / mean >= PERIODIC_MIN_PERCENT:
                kind = "periodic"
                period_layers = (size / peak_bin) / (layer_height_mm * axis_scale)
    return BandingReport(
        index=index,
        kind=kind,
        period_layers=period_layers,
        px_per_mm=axis_scale * shrink,  # source pixels, as the scan file has them
        scale_source=source,
        axis=axis,
        layer_peak_px=size * shrink / layer_bin,
    )
