import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from slice_agent import layer_temps
from slice_agent.compile import COMPILED_NAME
from slice_agent.runner import slice_isolated

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runner import _part_directive, iso_kwargs, isolated, mark_killed


def test_top_z():
    assert layer_temps.top_z(11.0, 0.2, 0.2) == 11.2
    assert layer_temps.top_z(10.0, 0.2, 0.2) == 10.2


def test_top_z_odd_layer():
    # bottoms: 0, 0.2, 0.48, ..., 0.2 + 0.28 * 39 = 11.12 -> that layer prints at 11.4
    assert layer_temps.top_z(11.0, 0.2, 0.28) == 11.4
    assert layer_temps.top_z(0.1, 0.2, 0.2) == 0.4  # never the first layer: its bottom is 0


@pytest.mark.parametrize(
    "raw",
    [
        [{"z_from_mm": 11.0, "temp": 400}],
        [{"z_from_mm": 11.0, "temp": 245.0}],
        [{"z_from_mm": 11.0, "temp": True}],
        [{"z_from_mm": 21.0, "temp": 240}, {"z_from_mm": 11.0, "temp": 245}],
        [{"z_from_mm": float(i + 1), "temp": 200} for i in range(21)],
        [],
        [{"z_from_mm": 0, "temp": 200}],
        [{"z_from_mm": 11.0, "temp": 245, "gcode": "M112"}],
        {"z_from_mm": 11.0, "temp": 245},
    ],
)
def test_parse_refuses(raw):
    with pytest.raises(ValueError):
        layer_temps.parse(raw)


def test_parse_ok():
    assert layer_temps.parse([{"z_from_mm": 11, "temp": 245}, {"z_from_mm": 21.0, "temp": 240}]) == (
        (11.0, 245), (21.0, 240))


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


MEMBERS = {"3D/3dmodel.model": b"<model/>", "Metadata/model_settings.config": b"<config/>", "[Content_Types].xml": b"x"}


def test_inject_writes_the_studio_xml(tmp_path):
    src = _zip(tmp_path / "in.3mf", MEMBERS)
    dst = tmp_path / "out.3mf"
    layer_temps.inject(src, dst, ((11.0, 245), (21.0, 240)), 0.2, 0.2)
    with zipfile.ZipFile(dst) as z:
        for name, data in MEMBERS.items():
            assert z.read(name) == data
        root = ET.fromstring(z.read(layer_temps.MEMBER))
    assert root.tag == "custom_gcodes_per_layer"
    plate = root.find("plate")
    assert plate.find("plate_info").get("id") == "1"
    layers = plate.findall("layer")
    assert [(lyr.get("top_z"), lyr.get("type"), lyr.get("gcode"), lyr.get("extra")) for lyr in layers] == [
        ("11.2", "4", "M104 S245", "M104 S245"), ("21.2", "4", "M104 S240", "M104 S240")]
    assert plate.find("mode").get("value") == "SingleExtruder"


def test_inject_refuses_an_input_with_per_layer_gcode(tmp_path):
    src = _zip(tmp_path / "in.3mf", {**MEMBERS, layer_temps.MEMBER: b"<x/>"})
    with pytest.raises(ValueError, match="already has per-layer G-code"):
        layer_temps.inject(src, tmp_path / "out.3mf", ((11.0, 245),), 0.2, 0.2)
    assert not (tmp_path / "out.3mf").exists()


def test_inject_refuses_a_non_zip(tmp_path):
    src = tmp_path / "in.3mf"
    src.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="not a 3MF"):
        layer_temps.inject(src, tmp_path / "out.3mf", ((11.0, 245),), 0.2, 0.2)


def test_process_heights():
    assert layer_temps.process_heights({"layer_height": "0.2", "initial_layer_print_height": "0.2"}, {}) == (0.2, 0.2)
    assert layer_temps.process_heights({"layer_height": "0.2", "initial_layer_print_height": ["0.25"]},
                                       {"layer_height": 0.16}) == (0.25, 0.16)
    with pytest.raises(ValueError, match="initial_layer_print_height"):
        layer_temps.process_heights({"layer_height": "0.2"}, {})


# -- the runner: the CLI slices the layered copy ------------------------------------------------------


def _process(cfg):
    cfg.profiles_dir.mkdir(parents=True, exist_ok=True)
    (cfg.profiles_dir / "process-standard.json").write_text(
        json.dumps({"layer_height": "0.2", "initial_layer_print_height": "0.2"}))


def _capture(fake, seen):
    real = fake.__call__

    def popen(argv, **kw):
        path = Path(argv[-1])
        seen["input"] = path.name
        with zipfile.ZipFile(path) as z:
            seen["members"] = sorted(z.namelist())
            seen["xml"] = z.read(layer_temps.MEMBER).decode() if layer_temps.MEMBER in z.namelist() else None
        return real(argv, **kw)

    return popen


def test_slice_isolated_slices_the_layered_copy(tmp_path):
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    _process(cfg)
    src = _zip(tmp_path / "upload.3mf", MEMBERS)
    seen = {}
    run, final = slice_isolated(cfg, out_name="part-j1-p1", popen=_capture(fake, seen), killer=mark_killed,
                                layer_temps=((11.0, 245),), **{**iso_kwargs(), "input_3mf": src})
    assert run.return_code == 0 and final is not None
    assert seen["input"] == layer_temps.LAYERED_NAME
    assert 'top_z="11.2"' in seen["xml"] and 'gcode="M104 S245"' in seen["xml"]
    assert "--skip-modified-gcodes" not in fake.calls["argv"] and "--load-custom-gcodes" not in fake.calls["argv"]
    assert [p.name for p in cfg.sliced_dir.iterdir()] == ["part-j1-p1.gcode.3mf"]


def test_slice_isolated_layer_temps_follow_the_layer_override(tmp_path):
    from slice_agent.runner import Overrides

    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    _process(cfg)
    src = _zip(tmp_path / "upload.3mf", MEMBERS)
    seen = {}
    kwargs = {**iso_kwargs(), "input_3mf": src, "overrides": Overrides.parse({"layer_height": 0.28}, "0.4")}
    slice_isolated(cfg, out_name="part-j1-p1", popen=_capture(fake, seen), killer=mark_killed,
                   layer_temps=((11.0, 245),), **kwargs)
    assert 'top_z="11.4"' in seen["xml"]


def test_slice_isolated_layer_temps_compose_with_the_compiled_copy(tmp_path):
    src, directive = _part_directive(tmp_path)
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    _process(cfg)
    seen = {}
    run, final = slice_isolated(cfg, out_name="part-j1-p1", popen=_capture(fake, seen), killer=mark_killed,
                                directive=directive, layer_temps=((5.0, 240),), **{**iso_kwargs(), "input_3mf": src})
    assert run.return_code == 0 and final is not None
    assert seen["input"] == layer_temps.LAYERED_NAME
    # the compiled copy's members, plus the per-layer G-code
    assert "3D/Objects/object_1.model" in seen["members"] and layer_temps.MEMBER in seen["members"]
    assert 'gcode="M104 S240"' in seen["xml"]
    assert COMPILED_NAME != layer_temps.LAYERED_NAME


def test_slice_isolated_bad_layer_input_is_a_failed_slice(tmp_path):
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"})
    _process(cfg)
    src = _zip(tmp_path / "upload.3mf", {**MEMBERS, layer_temps.MEMBER: b"<x/>"})
    run, final = slice_isolated(cfg, out_name="part-j1-p1", popen=fake, killer=mark_killed,
                                layer_temps=((11.0, 245),), **{**iso_kwargs(), "input_3mf": src})
    assert final is None and "already has per-layer G-code" in run.error_string
    assert "argv" not in fake.calls and list(cfg.sliced_dir.iterdir()) == []


def test_slice_isolated_without_layer_temps_is_unchanged(tmp_path):
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    slice_isolated(cfg, out_name="part-j1-p1", popen=fake, killer=mark_killed, layer_temps=(), **iso_kwargs())
    assert fake.calls["argv"][-1] == str(Path("C:/in/part.3mf"))
