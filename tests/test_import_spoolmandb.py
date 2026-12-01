import importlib.util
import json
from pathlib import Path

import pytest

from bambu_mcp.catalogue import parse_lines

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = Path(__file__).parent / "fixtures" / "spoolmandb_sample.json"


def _load_script():
    spec = importlib.util.spec_from_file_location("import_spoolmandb", ROOT / "scripts" / "import_spoolmandb.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


imp = _load_script()


def sample() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def one(name: str, material: str, **extra) -> dict:
    f = {"name": name, "material": material, "density": 1.2, "diameters": [1.75],
         "weights": [{"weight": 1000, "spool_weight": 189, "spool_type": "plastic"}]}
    f.update(extra)
    return {"manufacturer": "Sunlu", "filaments": [f]}


def test_convert_maps_fields():
    text = imp.convert(sample(), "SUNLU", ref="abc123")
    lines = {line.id: line for line in parse_lines(text, "converted")}
    assert set(lines) == {"sunlu-petg", "sunlu-silk-pla-plus"}

    petg = lines["sunlu-petg"]
    assert petg.brand == "SUNLU"
    assert petg.name == "PETG"
    assert "{color_name}" not in petg.name
    assert petg.material == "PETG"
    assert petg.density == 1.27
    assert petg.nozzle_c == (255, 255)
    assert petg.bed_c == (70, 70)
    assert petg.diameter_mm == 1.75
    spool = petg.spool("plastic")
    assert (spool.net_g, spool.tare_g, spool.tare_source) == (1000, 189, "spoolmandb")
    assert petg.verified is False
    assert petg.researched is False
    assert "https://github.com/Donkie/SpoolmanDB/blob/abc123/filaments/sunlu.json" in petg.sources

    silk = lines["sunlu-silk-pla-plus"]
    assert silk.name == "Silk PLA+"
    assert silk.material == "PLA"
    assert "plus" in silk.tags
    assert "glossy" in silk.tags
    assert silk.nozzle_c == (210, 230)  # a range wins over the single temperature
    assert silk.bed_c == (50, 60)


@pytest.mark.parametrize(
    "material, family, tags",
    [
        ("PLA+", "PLA", {"plus"}),
        ("WOOD", "PLA", {"wood"}),
        ("TPU-90A", "TPU", {"90a"}),
        ("TPU-95A", "TPU", {"95a"}),
        ("PA6-CF", "PA", {"cf", "pa6"}),
        ("PA12-CF", "PA", {"cf", "pa12"}),
        ("PA6-GF", "PA", {"gf", "pa6"}),
        ("ABS-GF", "ABS", {"gf"}),
        ("PETG", "PETG", set()),
    ],
)
def test_material_mapping(material, family, tags):
    (line,) = parse_lines(imp.convert(one("{color_name}", material), "SUNLU"), "m")
    assert line.material == family
    assert tags <= set(line.tags)


def test_easy_pa_is_pa():
    (line,) = parse_lines(imp.convert(one("Easy {color_name}", "PA"), "SUNLU"), "m")
    assert (line.id, line.material) == ("sunlu-easy-pa", "PA")


@pytest.mark.parametrize("material", ["PEEK", "PP", "PC+ABS"])
def test_unmappable_material_goes_to_a_comment(material):
    data = sample()
    data["filaments"].append(one("2.0 {color_name}", material)["filaments"][0])
    text = imp.convert(data, "SUNLU")
    assert len(parse_lines(text, "m")) == 2
    comments = [ln for ln in text.splitlines() if ln.startswith("#")]
    assert any(material in ln for ln in comments)
    assert not any(material in ln for ln in text.splitlines() if not ln.startswith("#"))


def test_version_goes_after_the_material():
    (line,) = parse_lines(imp.convert(one("2.0 {color_name}", "PETG"), "SUNLU"), "m")
    assert (line.id, line.name) == ("sunlu-petg-2-0", "PETG 2.0")


def test_dash_and_trailing_words_in_name():
    (a,) = parse_lines(imp.convert(one("High Speed Matte - {color_name}", "PETG"), "SUNLU"), "m")
    (b,) = parse_lines(imp.convert(one("High Speed {color_name} Marble", "PLA"), "SUNLU"), "m")
    assert a.id == "sunlu-high-speed-matte-petg"
    assert b.id == "sunlu-high-speed-marble-pla"


def test_glow_flag_names_a_separate_line():
    data = one("{color_name}", "PLA", glow=True)
    data["filaments"].append(one("{color_name}", "PLA", glow=False)["filaments"][0])
    ids = {line.id for line in parse_lines(imp.convert(data, "SUNLU"), "m")}
    assert ids == {"sunlu-pla", "sunlu-glow-pla"}


def test_duplicate_ids_fail_loudly():
    data = one("{color_name}", "PLA")
    data["filaments"].append(one("{color_name}", "PLA")["filaments"][0])
    with pytest.raises(ValueError, match="sunlu-pla"):
        imp.convert(data, "SUNLU")


def test_spool_type_defaults_to_plastic_and_cardboard_kept():
    data = one("{color_name}", "ABS", weights=[{"weight": 1000, "spool_weight": 189}])
    data["filaments"].append(
        one("RAPID {color_name}", "PETG", weights=[{"weight": 1000, "spool_weight": 154, "spool_type": "cardboard"}])[
            "filaments"
        ][0]
    )
    lines = {line.id: line for line in parse_lines(imp.convert(data, "ELEGOO"), "m")}
    assert lines["elegoo-abs"].spool("plastic").tare_g == 189
    assert lines["elegoo-rapid-petg"].spool("cardboard").tare_g == 154
    assert "hs" in lines["elegoo-rapid-petg"].tags


def test_fill_finish_and_flags_become_tags():
    data = one("{color_name}", "PLA-CF", fill="carbon fiber", finish="matte", translucent=True)
    (line,) = parse_lines(imp.convert(data, "SUNLU"), "m")
    assert {"cf", "matte", "translucent"} <= set(line.tags)
