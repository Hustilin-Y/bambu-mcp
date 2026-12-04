import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.config import Settings
from bambu_mcp.scans import ScanError, attach_scan
from bambu_mcp.store.db import Store
from banding_images import png, wall

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
WALL = png(wall(), dpi=25.4 * 25)  # 25 px/mm, 5 px per 0.2 mm layer


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "data" / "bambu.db")
    s.migrate()
    yield s
    s.close()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    path = tmp_path / "scans_in"
    path.mkdir()
    return path


@pytest.fixture
def settings(tmp_path: Path, root: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", scans_root=root)


@pytest.fixture
def print_id(store: Store) -> int:
    return store.open_print(("coupon", "t1", "g1"), NOW, "external")


def put(root: Path, name: str = "scan.png", data: bytes = WALL) -> Path:
    path = root / name
    path.write_bytes(data)
    return path


def attach(store, settings, print_id, path, coupon="wall", layer=0.2, px=None):
    return attach_scan(store, settings, print_id, path, coupon, layer, px)


def refused(store, settings, print_id, path, **kw) -> str:
    with pytest.raises(ScanError) as exc:
        attach(store, settings, print_id, path, **kw)
    return exc.value.text


def test_root_unset_refuses(store, tmp_path, print_id, root):
    off = Settings(data_dir=tmp_path / "data")
    assert "scans_root" in refused(store, off, print_id, put(root))


def test_path_outside_root_refused(store, settings, print_id, tmp_path):
    outside = tmp_path / "elsewhere.png"
    outside.write_bytes(WALL)
    assert "вне папки" in refused(store, settings, print_id, outside)
    assert store.scans_for_print(print_id) == []


def test_symlink_escape_refused(store, settings, print_id, root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(WALL)
    link = root / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:  # Windows without the symlink privilege: a junction resolves the same way
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True)
        if made.returncode != 0:
            pytest.skip("cannot make a link on this machine")
    assert "вне папки" in refused(store, settings, print_id, link / "secret.png")


def test_relative_path_refused(store, settings, print_id):
    assert "абсолютным" in refused(store, settings, print_id, Path("scan.png"))


def test_unknown_print_refused(store, settings, root):
    assert "99" in refused(store, settings, 99, put(root))


def test_unknown_coupon_refused(store, settings, print_id, root):
    assert "купон" in refused(store, settings, print_id, put(root), coupon="bridge").lower()


def test_wall_scan_stored_and_analysed(store, settings, print_id, root):
    path = put(root)
    scan, report = attach(store, settings, print_id, path)
    assert report is not None and report.kind == "clean" and report.scale_source == "dpi"
    copy = settings.data_dir / "scans" / f"{scan.id}.png"
    assert scan.file == copy.name
    assert copy.read_bytes() == WALL
    assert scan.sha256 == hashlib.sha256(WALL).hexdigest()
    assert (scan.coupon, scan.layer_height_mm) == ("wall", 0.2)
    assert json.loads(scan.report_json)["kind"] == "clean"
    assert store.scans_for_print(print_id) == [scan]
    path.unlink()  # the stored copy does not depend on the assistant's file
    assert copy.exists()


def test_layer_height_from_job(store, settings, print_id, root):
    job_id = store.add_job("lamp", "part", "{}", "00", NOW)
    store.update_job(job_id, status="sliced", result_json=json.dumps(
        {"plates": [{"index": 1, "layer_height": 0.4}, {"index": 2, "layer_height": 0.2}]}))
    store.set_print_fields(print_id, job_id=job_id, plate=2)
    scan, report = attach(store, settings, print_id, put(root), layer=None)
    assert scan.layer_height_mm == 0.2
    assert report is not None


def test_no_layer_height_asks_for_it(store, settings, print_id, root):
    assert "layer_height_mm" in refused(store, settings, print_id, put(root), layer=None)
    assert store.scans_for_print(print_id) == []


def test_bad_layer_height_refused(store, settings, print_id, root):
    assert "layer_height_mm" in refused(store, settings, print_id, put(root), layer=-1.0)


def test_seam_scan_stored_not_analysed(store, settings, print_id, root):
    scan, report = attach(store, settings, print_id, put(root), coupon="seam", layer=None)
    assert report is None and scan.report_json is None and scan.layer_height_mm is None
    assert (settings.data_dir / "scans" / scan.file).read_bytes() == WALL


def test_not_an_image_refused(store, settings, print_id, root):
    text = refused(store, settings, print_id, put(root, "x.png", b"%PDF-1.4 not a picture"))
    assert "JPEG, PNG или TIFF" in text
    assert store.scans_for_print(print_id) == []
    assert not (settings.data_dir / "scans").exists() or not list((settings.data_dir / "scans").iterdir())


def test_too_big_refused(store, settings, print_id, root, monkeypatch):
    monkeypatch.setattr("bambu_mcp.scans.MAX_BYTES", 10)
    assert "60 МБ" in refused(store, settings, print_id, put(root))


def test_analysis_failure_stores_nothing(store, settings, print_id, root):
    tiny = png(wall(width=10, height=10))
    assert refused(store, settings, print_id, put(root, "tiny.png", tiny))
    assert store.scans_for_print(print_id) == []
