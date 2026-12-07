import json
from dataclasses import replace

from plate_frames import plate

from bambu_mcp.plate_check import (
    PlateCheckSettings,
    PlateVerdict,
    annotate,
    judge,
    prepare,
    roi_mask,
    too_dark,
)

CFG = PlateCheckSettings()
PART = (0.42, 0.62, 0.08, 0.10, 200)


def test_prepare_is_small_grayscale():
    im = prepare(plate())
    assert im.mode == "L" and im.size == (160, 90)


def test_roi_mask_marks_the_inside():
    mask = roi_mask(CFG.roi)
    assert mask.getpixel((80, 60)) == 255 and mask.getpixel((80, 5)) == 0


def test_default_roi_covers_the_bed_not_the_back_wall():
    # On the P2S frame the bed is the lower half: its centre and front must be inside the ROI,
    # the back wall (upper third) and the right side frame outside.
    mask = roi_mask(CFG.roi)
    for x, y in ((0.5, 0.6), (0.3, 0.85), (0.65, 0.8), (0.4, 0.5)):
        assert mask.getpixel((int(x * 160), int(y * 90))) == 255, (x, y)
    for x, y in ((0.5, 0.3), (0.9, 0.6), (0.05, 0.4)):
        assert mask.getpixel((int(x * 160), int(y * 90))) == 0, (x, y)


def test_same_empty_plate_is_empty():
    v = judge(plate(seed=1), plate(seed=2), CFG)
    assert v.status == "empty" and v.reason is None and v.score < CFG.empty_max


def test_part_on_plate_is_occupied():
    v = judge(plate(seed=1, part=PART), plate(seed=2), CFG)
    assert v.status == "occupied" and v.blocks


def test_dark_part_on_dark_plate_is_occupied():
    v = judge(plate(seed=1, part=(0.42, 0.62, 0.08, 0.10, 30)), plate(seed=2), CFG)
    assert v.status == "occupied"


def test_part_on_1280x720_frame_is_occupied():
    v = judge(plate(seed=1, part=PART, size=(1280, 720)), plate(seed=2, size=(1280, 720)), CFG)
    assert v.status == "occupied"


def test_dimmer_light_still_empty():
    v = judge(plate(seed=1, light=0.7), plate(seed=2), CFG)
    assert v.status == "empty"


def test_brighter_light_still_empty():
    v = judge(plate(seed=1, light=1.25), plate(seed=2), CFG)
    assert v.status == "empty"


def test_glare_change_alone_is_not_occupied():
    v = judge(plate(seed=1, glare=False), plate(seed=2, glare=True), CFG)
    assert v.status != "occupied"


def test_small_bed_shift_is_absorbed():
    v = judge(plate(seed=1, dy=8), plate(seed=2), CFG)  # 8 px of 360 = 2 px at 160x90
    assert v.status == "empty" and v.shift is not None and v.shift[1] != 0


def test_shift_beyond_search_is_unsure():
    v = judge(plate(seed=1, dy=60), plate(seed=2), CFG)
    assert (v.status, v.reason) in {("unsure", "shifted"), ("unsure", "mismatch")}


def test_another_plate_is_not_occupied():
    v = judge(plate(seed=1, texture=3, bed_gray=140), plate(seed=2), CFG)
    assert v.status != "occupied"


def test_no_reference_is_unsure():
    assert judge(plate(), None, CFG).reason == "no_reference"


def test_no_frame_is_unsure():
    assert judge(None, plate(), CFG).reason == "camera"


def test_too_dark_is_unsure():
    assert judge(plate(light=0.2), plate(), CFG).reason == "dark"
    assert too_dark(plate(light=0.2), CFG) and not too_dark(plate(), CFG)


def test_light_off_is_unsure():
    assert judge(plate(), plate(), CFG, light_on=False).reason == "light_off"


def test_garbage_bytes_are_unsure_not_raised():
    assert judge(b"not a jpeg", plate(), CFG) == PlateVerdict("unsure", "error", None, None, None)
    assert judge(plate(), b"not a jpeg", CFG).reason == "error"


def test_extreme_light_is_unsure():
    assert judge(plate(light=0.4), plate(), CFG).reason == "light"  # a gain of 2.5


def test_doubt_band_is_unsure():
    cfg = replace(CFG, empty_max=0.01, occupied_min=500)
    assert judge(plate(seed=1), plate(seed=2), cfg).reason == "doubt"


def test_thresholds_move_the_verdict():
    strict = replace(CFG, occupied_min=0.3, empty_max=0.1)
    assert judge(plate(seed=1), plate(seed=2), strict).status == "occupied"


def test_reference_time_is_kept():
    assert judge(plate(seed=1), plate(seed=2), CFG, reference_at=123.0).reference_at == 123.0


def test_to_dict_is_json_safe():
    d = judge(plate(seed=1, part=PART), plate(seed=2), CFG).to_dict()
    assert json.loads(json.dumps(d))["status"] == "occupied"


def test_annotate_returns_jpeg():
    v = judge(plate(part=PART), plate(), CFG)
    out = annotate(plate(part=PART, size=(1920, 1080)), v, CFG)
    assert out[:2] == b"\xff\xd8"
