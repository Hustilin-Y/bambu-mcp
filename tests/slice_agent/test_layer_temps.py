import json
import sys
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


def test_gcode_json_is_the_cli_format():
    data = json.loads(layer_temps.gcode_json(((11.0, 245), (21.0, 240)), 0.2, 0.2))
    assert data == {
        "mode": "SingleExtruder",
        "gcodes": [
            {"type": "Custom", "print_z": 11.2, "extruder": 1, "color": "", "extra": "M104 S245"},
            {"type": "Custom", "print_z": 21.2, "extruder": 1, "color": "", "extra": "M104 S240"},
        ],
    }


def test_gcode_json_refuses_two_sections_on_one_layer():
    with pytest.raises(ValueError, match="two tower sections"):
        layer_temps.gcode_json(((10.9, 245), (11.0, 240)), 0.2, 0.2)


def test_gcode_json_refuses_a_temperature_out_of_range():
    with pytest.raises(ValueError, match="outside"):
        layer_temps.gcode_json(((11.0, 400),), 0.2, 0.2)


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
        seen["input"] = Path(argv[-1]).name
        with zipfile.ZipFile(argv[-1]) as z:
            seen["members"] = sorted(z.namelist())
        if "--load-custom-gcodes" in argv:
            path = Path(argv[argv.index("--load-custom-gcodes") + 1])
            seen["json_name"] = path.name
            seen["json"] = json.loads(path.read_text(encoding="utf-8"))
        return real(argv, **kw)

    return popen


def _events(seen):
    return [(g["print_z"], g["extra"]) for g in seen["json"]["gcodes"]]


def test_slice_isolated_hands_the_cli_the_layer_temps(tmp_path):
    # Studio CLI ignores Metadata/custom_gcode_per_layer.xml in a 3MF it did not write (live 2026-12-07,
    # Studio 02.08): the temperatures go in through --load-custom-gcodes, the input is sliced as it is.
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    _process(cfg)
    src = _zip(tmp_path / "upload.3mf", MEMBERS)
    seen = {}
    run, final = slice_isolated(cfg, out_name="part-j1-p1", popen=_capture(fake, seen), killer=mark_killed,
                                layer_temps=((11.0, 245), (21.0, 240)), **{**iso_kwargs(), "input_3mf": src})
    assert run.return_code == 0 and final is not None
    argv = fake.calls["argv"]
    assert argv[-1] == str(src) and seen["members"] == sorted(MEMBERS)
    assert seen["json_name"] == layer_temps.JSON_NAME
    assert _events(seen) == [(11.2, "M104 S245"), (21.2, "M104 S240")]
    assert argv.index("--load-custom-gcodes") < len(argv) - 2
    assert "--skip-modified-gcodes" not in argv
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
    assert _events(seen) == [(11.4, "M104 S245")]


def test_slice_isolated_layer_temps_compose_with_the_compiled_copy(tmp_path):
    src, directive = _part_directive(tmp_path)
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    _process(cfg)
    seen = {}
    run, final = slice_isolated(cfg, out_name="part-j1-p1", popen=_capture(fake, seen), killer=mark_killed,
                                directive=directive, layer_temps=((5.0, 240),), **{**iso_kwargs(), "input_3mf": src})
    assert run.return_code == 0 and final is not None
    assert seen["input"] == COMPILED_NAME
    assert "3D/Objects/object_1.model" in seen["members"]
    assert _events(seen) == [(5.2, "M104 S240")]


def test_slice_isolated_bad_layer_heights_are_a_failed_slice(tmp_path):
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"})
    cfg.profiles_dir.mkdir(parents=True, exist_ok=True)
    (cfg.profiles_dir / "process-standard.json").write_text(json.dumps({"layer_height": "0.2"}))
    src = _zip(tmp_path / "upload.3mf", MEMBERS)
    run, final = slice_isolated(cfg, out_name="part-j1-p1", popen=fake, killer=mark_killed,
                                layer_temps=((11.0, 245),), **{**iso_kwargs(), "input_3mf": src})
    assert final is None and "layer temperatures:" in run.error_string
    assert "argv" not in fake.calls and list(cfg.sliced_dir.iterdir()) == []


def test_slice_isolated_without_layer_temps_is_unchanged(tmp_path):
    cfg, fake = isolated(tmp_path, result={"return_code": 0, "error_string": "success"}, files=("part-j1-p1.gcode.3mf",))
    slice_isolated(cfg, out_name="part-j1-p1", popen=fake, killer=mark_killed, layer_temps=(), **iso_kwargs())
    assert fake.calls["argv"][-1] == str(Path("C:/in/part.3mf"))
    assert "--load-custom-gcodes" not in fake.calls["argv"]
