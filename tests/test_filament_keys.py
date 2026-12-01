import math

import pytest

from bambu_profiles.filament_keys import KEYS, FilamentKeyError, check_values, preset_values


def test_registry_has_all_keys():
    assert len(KEYS) == 22
    assert KEYS["pressure_advance"].kind == "float"
    assert KEYS["nozzle_temperature"].kind == "int"


@pytest.mark.parametrize("name", sorted(KEYS))
def test_bounds_accepted(name):
    key = KEYS[name]
    for bound in (key.low, key.high):
        value = int(bound) if key.kind == "int" else float(bound)
        assert check_values({name: value}) == {name: value}


@pytest.mark.parametrize(
    "values, name",
    [
        ({"bogus": 1}, "bogus"),
        ({"filament_flow_ratio": 0.69}, "filament_flow_ratio"),
        ({"filament_flow_ratio": 1.31}, "filament_flow_ratio"),
        ({"nozzle_temperature": 149}, "nozzle_temperature"),
        ({"nozzle_temperature": 321}, "nozzle_temperature"),
        ({"fan_max_speed": -1}, "fan_max_speed"),
        ({"fan_max_speed": 101}, "fan_max_speed"),
        ({"pressure_advance": True}, "pressure_advance"),
        ({"nozzle_temperature": False}, "nozzle_temperature"),
        ({"pressure_advance": math.nan}, "pressure_advance"),
        ({"filament_density": "1.24"}, "filament_density"),
        ({"nozzle_temperature": 250.5}, "nozzle_temperature"),
        ({"pressure_advance": math.inf}, "pressure_advance"),
    ],
)
def test_rejected(values, name):
    with pytest.raises(FilamentKeyError, match=name):
        check_values(values)


def test_int_key_accepts_integral_float():
    out = check_values({"nozzle_temperature": 250.0})
    assert out == {"nozzle_temperature": 250}
    assert isinstance(out["nozzle_temperature"], int)


def test_preset_values_pressure_advance():
    assert preset_values({"filament_flow_ratio": 0.98, "pressure_advance": 0.025}) == {
        "filament_flow_ratio": ["0.98"],
        "pressure_advance": ["0.025"],
        "enable_pressure_advance": ["1"],
    }


def test_preset_values_int_and_float_formats():
    assert preset_values({"nozzle_temperature": 250}) == {"nozzle_temperature": ["250"]}
    assert preset_values({"filament_density": 1.0}) == {"filament_density": ["1"]}
    assert preset_values({"filament_flow_ratio": 0.9800000}) == {"filament_flow_ratio": ["0.98"]}
