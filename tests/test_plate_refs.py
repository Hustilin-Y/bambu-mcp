from plate_frames import plate

from bambu_mcp.config import Settings
from bambu_mcp.plate_refs import REFS_DIR, PlateRefs


def test_slug_of_textured_pei():
    assert PlateRefs.slug("Textured PEI Plate") == "textured-pei-plate"


def test_save_load_roundtrip(tmp_path):
    refs = PlateRefs(tmp_path / "r")
    frame = plate()
    assert refs.save("Textured PEI Plate", frame, 100.0) is False
    assert refs.load("Textured PEI Plate") == (frame, 100.0)


def test_save_twice_keeps_one_previous(tmp_path):
    refs = PlateRefs(tmp_path)
    first, second = plate(seed=1), plate(seed=2)
    refs.save("Cool Plate", first, 1.0)
    assert refs.save("Cool Plate", second, 2.0) is True
    assert refs.load("Cool Plate") == (second, 2.0)
    assert (tmp_path / "cool-plate.prev.jpg").read_bytes() == first
    refs.save("Cool Plate", plate(seed=3), 3.0)
    assert (tmp_path / "cool-plate.prev.jpg").read_bytes() == second
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "cool-plate.jpg", "cool-plate.json", "cool-plate.prev.jpg", "cool-plate.prev.json"]


def test_load_missing_is_none(tmp_path):
    assert PlateRefs(tmp_path / "none").load("Cool Plate") is None


def test_load_broken_meta_is_none(tmp_path):
    refs = PlateRefs(tmp_path)
    refs.save("Cool Plate", plate(), 1.0)
    (tmp_path / "cool-plate.json").write_text("{")
    assert refs.load("Cool Plate") is None


def test_entries_lists_types(tmp_path):
    refs = PlateRefs(tmp_path)
    refs.save("Cool Plate", plate(), 5.0)
    refs.save("Textured PEI Plate", plate(), 6.0)
    assert refs.entries() == [
        {"plate_type": "Cool Plate", "taken_at": 5.0},
        {"plate_type": "Textured PEI Plate", "taken_at": 6.0},
    ]


def test_refs_dir_is_under_data_dir(tmp_path):
    settings = Settings(data_dir=tmp_path)
    assert PlateRefs.for_settings(settings).root == tmp_path / REFS_DIR
