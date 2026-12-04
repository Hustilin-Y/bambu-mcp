import cmath
import math
import random
import time
import tracemalloc

import pytest

from bambu_mcp.banding import BandingError, analyze_wall, fft
from banding_images import add_ticks, jpeg, png, png_header_only, wall

LH = 0.2


def periodic_png():
    return png(wall(wave_period=50))


def test_fft_matches_direct_dft():
    rng = random.Random(1)
    x = [complex(rng.uniform(-1, 1)) for _ in range(64)]
    direct = [sum(x[n] * cmath.exp(-2j * math.pi * k * n / 64) for n in range(64)) for k in range(64)]
    assert max(abs(a - b) for a, b in zip(fft(x), direct, strict=True)) < 1e-9


def test_fft_rejects_non_power_of_two():
    with pytest.raises(ValueError):
        fft([0j] * 6)


def test_clean_stripes_only_layer_period():
    r = analyze_wall(png(wall()), layer_height_mm=LH, px_per_mm=25)
    assert r.kind == "clean"
    assert r.period_layers is None
    assert r.axis == "rows"
    assert r.scale_source == "given"
    assert r.layer_peak_px == pytest.approx(5, abs=0.25)


def test_periodic_banding_every_10_layers():
    r = analyze_wall(periodic_png(), layer_height_mm=LH, px_per_mm=25)
    assert r.kind == "periodic"
    assert r.period_layers == pytest.approx(10, abs=0.5)
    assert r.index > 0.5


def test_noise_banding():
    r = analyze_wall(png(wall(noise_amp=8, seed=3)), layer_height_mm=LH, px_per_mm=25)
    assert r.kind == "noise"
    assert r.period_layers is None
    assert r.index > 0.5


def test_rotated_scan_same_index():
    upright = analyze_wall(periodic_png(), layer_height_mm=LH, px_per_mm=25)
    rotated = analyze_wall(png(wall(wave_period=50).rotate(90, expand=True)), layer_height_mm=LH, px_per_mm=25)
    assert upright.axis == "rows"
    assert rotated.axis == "columns"
    assert rotated.index == pytest.approx(upright.index, rel=0.05)


def test_dpi_scale():
    r = analyze_wall(png(wall(), dpi=635), layer_height_mm=LH)
    assert r.scale_source == "dpi"
    assert r.px_per_mm == pytest.approx(25.0, abs=0.01)


def test_low_dpi_of_a_phone_photo_is_not_trusted():
    with pytest.raises(BandingError):
        analyze_wall(png(wall(), dpi=72), layer_height_mm=LH)


@pytest.mark.parametrize("side", ["left", "right"])
def test_ticks_scale(side):
    img = add_ticks(wall(), side=side)
    r = analyze_wall(png(img), layer_height_mm=LH)
    assert r.scale_source == "ticks"
    assert r.px_per_mm == pytest.approx(25, abs=0.5)
    assert r.axis == "rows"


def test_ticks_scale_on_a_rotated_scan():
    img = add_ticks(wall()).rotate(90, expand=True)
    r = analyze_wall(png(img), layer_height_mm=LH)
    assert r.scale_source == "ticks"
    assert r.px_per_mm == pytest.approx(25, abs=0.5)
    assert r.axis == "columns"


def test_refuses_huge_image():
    with pytest.raises(BandingError) as e:
        analyze_wall(png_header_only(9000, 9000), layer_height_mm=LH, px_per_mm=25)
    assert "только купон" in e.value.text


def test_refuses_garbage():
    with pytest.raises(BandingError):
        analyze_wall(b"not an image", layer_height_mm=LH, px_per_mm=25)


def test_refuses_low_resolution():
    with pytest.raises(BandingError) as e:
        analyze_wall(png(wall(period=3)), layer_height_mm=LH, px_per_mm=15)  # 3 px per layer
    assert "разрешение" in e.value.text


def test_refuses_no_scale():
    with pytest.raises(BandingError) as e:
        analyze_wall(png(wall()), layer_height_mm=LH)
    assert "масштаб" in e.value.text


def test_error_texts_follow_the_house_style():
    # Russian owner texts carry no em dash and no semicolon.
    for data, kwargs in ((png_header_only(9000, 9000), {"px_per_mm": 25}), (png(wall()), {}), (b"x", {})):
        with pytest.raises(BandingError) as e:
            analyze_wall(data, layer_height_mm=LH, **kwargs)
        assert "—" not in e.value.text
        assert ";" not in e.value.text


@pytest.mark.slow
def test_big_jpeg_is_fast_and_light():
    data = jpeg(wall(4000, 6000, wave_period=250, period=25))  # 600 dpi would be 23.6 px/mm: layer 0.2 mm
    tracemalloc.start()
    start = time.perf_counter()
    r = analyze_wall(data, layer_height_mm=LH, px_per_mm=125)
    elapsed = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert r.kind == "periodic"
    assert elapsed < 10
    assert peak < 60 * 1024 * 1024  # advisory: Python objects only, not the Pillow buffers
