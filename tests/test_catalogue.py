from __future__ import annotations

import pytest

from bambu_mcp.catalogue import (
    Catalogue,
    CatalogueError,
    Line,
    _load_dir,
    effective_hygroscopic,
    load_builtin,
    merge,
    parse_lines,
)

MINIMAL = """
[[line]]
id = "sunlu-petg"
brand = "SUNLU"
name = "PETG"
material = "PETG"

[[line.spool]]
kind = "plastic"
net_g = 1000
tare_g = 189
tare_source = "spoolmandb"
"""


def doc(extra: str = "", spool_extra: str = "", lid: str = "sunlu-petg", material: str = "PETG") -> str:
    return f"""
[[line]]
id = "{lid}"
brand = "SUNLU"
name = "PETG"
material = "{material}"
{extra}

[[line.spool]]
kind = "plastic"
net_g = 1000
tare_g = 189
tare_source = "spoolmandb"
{spool_extra}
"""


def test_parse_minimal_line():
    (line,) = parse_lines(MINIMAL, "mem")
    assert isinstance(line, Line)
    assert line.spool("plastic").tare_g == 189
    assert line.spool("cardboard") is None
    assert line.verified is False
    assert line.researched is False
    assert line.diameter_mm == 1.75
    assert line.local is False
    assert line.tags == ()
    assert line.nozzle_c is None


def test_parse_full_line():
    text = doc(
        'tags = ["silk"]\ndiameter_mm = 2.85\ndensity = 1.27\nnozzle_c = [230, 250]\nbed_c = [70, 80]\n'
        'base_preset = "Generic PETG"\ntray_info_idx = "GFG99"\ndry_c = 65\ndry_h = 8\n'
        'hygroscopic = "medium"\nnotes = ["a"]\nsources = ["https://x"]\nverified = true\nresearched = true'
    )
    (line,) = parse_lines(text, "mem")
    assert line.nozzle_c == (230, 250)
    assert line.bed_c == (70, 80)
    assert line.dry_h == 8.0
    assert line.hygroscopic == "medium"
    assert line.tags == ("silk",)
    assert line.verified and line.researched


@pytest.mark.parametrize(
    "text",
    [
        MINIMAL + MINIMAL,
        doc(material="NOPE"),
        doc(spool_extra='\n[[line.spool]]\nkind = "wood"\nnet_g = 1\ntare_g = 1\ntare_source = "x"'),
        doc().replace("tare_g = 189", "tare_g = 601"),
        doc().replace("tare_g = 189", "tare_g = -1"),
        doc().replace("net_g = 1000", "net_g = 0"),
        doc().replace("net_g = 1000", "net_g = 10001"),
        doc(lid="Sunlu_PETG"),
        doc(lid="sunlu--petg"),
        doc(extra="nozzle_c = [260, 240]"),
        doc(extra="nozle_c = [240, 260]"),
        doc(extra='hygroscopic = "extreme"'),
        doc(spool_extra="colour = 1"),
    ],
)
def test_rejects_bad_lines(text):
    with pytest.raises(CatalogueError) as e:
        parse_lines(text, "origin.toml")
    assert "origin.toml" in str(e.value)
    assert "sunlu" in str(e.value).lower() or "line 0" in str(e.value)


def test_missing_id_reports_index():
    with pytest.raises(CatalogueError, match=r"origin.toml.*line 0"):
        parse_lines('[[line]]\nbrand = "x"\n', "origin.toml")


def test_duplicate_id_across_files_fails():
    a = parse_lines(MINIMAL, "a.toml")
    b = parse_lines(MINIMAL, "b.toml")
    with pytest.raises(CatalogueError, match="sunlu-petg") as e:
        merge(("a.toml", a), ("b.toml", b))
    assert "a.toml" in str(e.value) and "b.toml" in str(e.value)
    with pytest.raises(CatalogueError, match="sunlu-petg"):
        merge(a, b)


def test_load_dir_names_bad_file(tmp_path):
    (tmp_path / "good.toml").write_text(MINIMAL, encoding="utf-8")
    (tmp_path / "bad.toml").write_text(doc(material="NOPE", lid="bad-one"), encoding="utf-8")
    with pytest.raises(CatalogueError) as e:
        _load_dir(tmp_path)
    assert "bad.toml" in str(e.value) and "bad-one" in str(e.value)


def test_load_dir_names_both_files_on_duplicate(tmp_path):
    (tmp_path / "a.toml").write_text(MINIMAL, encoding="utf-8")
    (tmp_path / "b.toml").write_text(MINIMAL, encoding="utf-8")
    with pytest.raises(CatalogueError) as e:
        _load_dir(tmp_path)
    assert "a.toml" in str(e.value) and "b.toml" in str(e.value)


def test_catalogue_lines_are_read_only():
    cat = merge(parse_lines(MINIMAL, "a"))
    with pytest.raises(TypeError):
        cat.lines["x"] = cat.get("sunlu-petg")  # type: ignore[index]


def test_find_is_case_insensitive():
    lines = parse_lines(MINIMAL, "a")
    lines += parse_lines(
        doc(lid="elegoo-petg", extra='tags = ["Silk"]').replace('"SUNLU"', '"ELEGOO"'), "b"
    )
    cat = merge(lines)
    assert isinstance(cat, Catalogue)
    assert [l.id for l in cat.find(brand="Elegoo")] == ["elegoo-petg"]
    assert len(cat.find(material="petg")) == 2
    assert [l.id for l in cat.find(text="silk")] == ["elegoo-petg"]
    assert len(cat.find()) == 2
    assert cat.get("sunlu-petg").brand == "SUNLU"
    with pytest.raises(KeyError):
        cat.get("nope")


def test_builtin_loads():
    assert isinstance(load_builtin(), Catalogue)


def test_tips_parse():
    (line,) = parse_lines(doc('tips = ["Сушить перед печатью.", "Хранить в пакете."]'), "mem")
    assert line.tips == ("Сушить перед печатью.", "Хранить в пакете.")
    (plain,) = parse_lines(MINIMAL, "mem")
    assert plain.tips == ()


@pytest.mark.parametrize(
    "tips",
    [
        '["Сушить — обязательно."]',
        '["Сушить; потом печатать."]',
        '["' + "а" * 141 + '"]',
        '["раз", "два", "три", "четыре"]',
        '[""]',
        '"не список"',
    ],
)
def test_bad_tips_name_the_line(tips):
    with pytest.raises(CatalogueError) as e:
        parse_lines(doc(f"tips = {tips}"), "origin.toml")
    assert "origin.toml" in str(e.value)
    assert "sunlu-petg" in str(e.value)
    assert "tips" in str(e.value)


def test_tip_of_exactly_140_chars_is_fine():
    (line,) = parse_lines(doc('tips = ["' + "а" * 140 + '"]'), "mem")
    assert len(line.tips[0]) == 140


def test_effective_hygroscopic_explicit_wins():
    (line,) = parse_lines(doc('hygroscopic = "low"'), "mem")
    assert effective_hygroscopic(line) == "low"


@pytest.mark.parametrize(
    ("material", "level"),
    [
        ("PA", "high"),
        ("PC", "high"),
        ("TPU", "high"),
        ("PVA", "high"),
        ("PETG", "medium"),
        ("PETG-CF", "medium"),
        ("ABS", "medium"),
        ("ASA", "medium"),
        ("PLA", "low"),
        ("PLA-CF", "low"),
        ("PLA-S", "low"),
    ],
)
def test_effective_hygroscopic_material_default(material, level):
    line = Line(id="x", brand="B", name="N", material=material)
    assert effective_hygroscopic(line) == level


@pytest.mark.parametrize(
    ("material", "level"),
    [("PA-CF", "high"), ("PAHT-CF", "high"), ("PA12", "high"), ("PPA-CF", "high"), ("PC-ABS", "high"),
     ("PET-CF", "medium"), ("PETG-HF", "medium"), ("ASA-CF", "medium"), ("pa-cf", "high"),
     ("PLA-CF", "low"), ("PLA+", "low"), ("", "low")],
)
def test_effective_hygroscopic_composites_take_the_base(material, level):
    line = Line(id="x", brand="B", name="N", material=material)
    assert effective_hygroscopic(line) == level


def test_effect_parses_and_defaults_to_none():
    assert parse_lines(doc(), "t")[0].effect is None
    (line,) = parse_lines(doc('effect = "silk"\ncolour_effects = {glow-green = "glow"}'), "t")
    assert line.effect == "silk" and dict(line.colour_effects) == {"glow-green": "glow"}
    assert parse_lines(doc(), "t")[0].colour_effects == {}


def test_unknown_effect_refused():
    text = '[[line]]\nid="x"\nbrand="B"\nname="N"\nmaterial="PLA"\neffect="sparkly"\n'
    with pytest.raises(CatalogueError, match="effect"):
        parse_lines(text, "t")


@pytest.mark.parametrize("extra", [
    'colour_effects = {"Not A Slug" = "glow"}',
    'colour_effects = {glow-green = "sparkly"}',
    'colour_effects = ["glow"]',
])
def test_bad_colour_effects_refused(extra):
    with pytest.raises(CatalogueError, match="colour_effects"):
        parse_lines(doc(extra), "t")
