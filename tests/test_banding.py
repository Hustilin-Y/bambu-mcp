import cmath
import io
import math
import random
import subprocess
import sys
import time
import tracemalloc

import pytest
from PIL import Image

from bambu_mcp.banding import BandingError, analyze_wall, fft
from banding_images import add_ticks, jpeg, png, png_header_only, wall, with_background, with_margins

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


def test_clean_wall_stays_clean_for_strong_stripes_and_odd_period():
    # Leakage of the layer stripes must not count as banding.
    for amp, period in ((40, 5.0), (60, 5.0), (40, 5.3)):
        r = analyze_wall(png(wall(amp=amp, period=period)), layer_height_mm=LH, px_per_mm=25)
        assert r.kind == "clean", (amp, period, r.index)
        assert r.index < 0.2


def test_periodic_index_is_the_brightness_variation():
    # A 6-level sine on a mean of 128: RMS 4.24 / 128 = 3.3 %.
    r = analyze_wall(periodic_png(), layer_height_mm=LH, px_per_mm=25)
    assert r.index == pytest.approx(3.3, rel=0.05)


@pytest.mark.parametrize("wave", [None, 50])
@pytest.mark.parametrize("bottom_value", [255, 40], ids=["paper", "base_margin"])
def test_margins_do_not_change_the_result(wave, bottom_value):
    face = wall(wave_period=wave)
    cropped = analyze_wall(png(face), layer_height_mm=LH, px_per_mm=25)
    margined = analyze_wall(png(with_margins(face, top=30, bottom=30, bottom_value=bottom_value)),
                            layer_height_mm=LH, px_per_mm=25)
    assert margined.kind == cropped.kind
    assert margined.index == pytest.approx(cropped.index, abs=0.05, rel=0.1)
    if wave:
        assert margined.period_layers == pytest.approx(cropped.period_layers, abs=0.5)


@pytest.mark.parametrize(
    ("base", "margin"), [(215, 255), (128, 150), (230, 255)], ids=["215_on_255", "128_on_150", "230_on_255"]
)
def test_pale_margins_do_not_change_the_result(base, margin):
    # A margin that contrasts by only 10 to 20 % still must not read as banding.
    face = wall(base=base)
    cropped = analyze_wall(png(face), layer_height_mm=LH, px_per_mm=25)
    margined = analyze_wall(
        png(with_margins(face, top=30, bottom=30, top_value=margin, bottom_value=margin)),
        layer_height_mm=LH, px_per_mm=25,
    )
    assert cropped.kind == "clean"
    assert margined.kind == "clean"
    assert margined.index == pytest.approx(cropped.index, abs=0.05)


def test_strong_slow_wave_is_not_trimmed_as_a_margin():
    r = analyze_wall(png(wall(wave_period=50, wave_amp=30)), layer_height_mm=LH, px_per_mm=25)
    assert r.kind == "periodic"
    assert r.period_layers == pytest.approx(10, abs=0.5)


def test_ticks_are_found_with_margins_around_the_face():
    face = with_margins(add_ticks(wall()), top=30, bottom=30)
    r = analyze_wall(png(face), layer_height_mm=LH)
    assert r.scale_source == "ticks"
    assert r.px_per_mm == pytest.approx(25, abs=0.5)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("rotate", [False, True])
def test_ticks_are_found_on_a_photo_where_the_face_does_not_fill_the_frame(side, rotate):
    # A phone photo: the face ends 5-8 % before the frame edges, the rest is a blurred scene.
    img = with_background(add_ticks(wall(wave_period=50), side=side), left=36, right=52, seed=3)
    if rotate:
        img = img.rotate(90, expand=True)
    r = analyze_wall(png(img), layer_height_mm=LH)
    assert r.scale_source == "ticks"
    assert r.px_per_mm == pytest.approx(25, rel=0.02)
    assert r.axis == ("columns" if rotate else "rows")
    assert r.kind == "periodic"
    assert r.period_layers == pytest.approx(10, abs=0.5)


def test_background_beside_the_face_does_not_change_the_result():
    face = wall(wave_period=50, noise_amp=4, seed=5)
    plain = analyze_wall(png(face), layer_height_mm=LH, px_per_mm=25)
    framed = analyze_wall(png(with_background(face, left=220, right=40, seed=7)), layer_height_mm=LH, px_per_mm=25)
    assert framed.index == pytest.approx(plain.index, rel=0.05)
    assert framed.kind == plain.kind


def test_32_bit_image_is_refused():
    buf = io.BytesIO()
    Image.new("I", (100, 100), 1000).save(buf, "TIFF")
    with pytest.raises(BandingError) as e:
        analyze_wall(buf.getvalue(), layer_height_mm=LH, px_per_mm=25)
    assert "32 бита" in e.value.text


@pytest.mark.parametrize("size", [(600, 1), (600, 2), (1, 600), (10, 10)])
def test_tiny_images_end_as_banding_error_or_a_report(size):
    try:
        analyze_wall(png(Image.new("L", size, 128)), layer_height_mm=LH, px_per_mm=25)
    except BandingError as e:
        assert e.text


def test_too_few_layers_is_refused():
    with pytest.raises(BandingError) as e:
        analyze_wall(png(Image.new("L", (10, 60), 128)), layer_height_mm=LH, px_per_mm=25)
    assert "слоёв" in e.value.text


def test_sixteen_bit_png_is_scaled_not_clipped():
    img = wall(wave_period=50).convert("I;16")
    img = img.point(lambda v: v * 256)
    r16 = analyze_wall(png(img), layer_height_mm=LH, px_per_mm=25)
    r8 = analyze_wall(periodic_png(), layer_height_mm=LH, px_per_mm=25)
    assert r16.kind == "periodic"
    assert r16.index == pytest.approx(r8.index, rel=0.05)


def test_low_resolution_text_names_the_dpi_for_the_layer_height():
    with pytest.raises(BandingError) as e:
        analyze_wall(png(wall()), layer_height_mm=0.12, px_per_mm=600 / 25.4)
    assert "850 dpi" in e.value.text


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
    assert r.px_per_mm == pytest.approx(125)  # as given, in source pixels, however much draft shrank the decode
    assert elapsed < 10
    assert peak < 60 * 1024 * 1024  # advisory: Python objects only, not the Pillow buffers


_RSS_SCRIPT = """
import resource, sys
from bambu_mcp.banding import analyze_wall
data = open(sys.argv[1], "rb").read()
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
r = analyze_wall(data, layer_height_mm=0.2, px_per_mm=125)
after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(r.kind, (after - before) / 1024)
"""


def test_rgb_a4_600dpi_jpeg_stays_under_the_service_memory_limit(tmp_path):
    # A4 at 600 dpi in colour: a full RGB decode plus a grayscale copy would be ~170 MB on top.
    pytest.importorskip("resource", reason="process peak memory is measured with resource (Linux)")
    path = tmp_path / "a4.jpg"
    path.write_bytes(jpeg(wall(4960, 7016, wave_period=250, period=25).convert("RGB")))
    out = subprocess.run([sys.executable, "-c", _RSS_SCRIPT, str(path)], capture_output=True, text=True, check=True)
    kind, growth_mb = out.stdout.split()
    assert kind == "periodic"
    assert float(growth_mb) < 50
