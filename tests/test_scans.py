import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.config import Settings
from bambu_mcp.scans import ScanError, attach_scan
from bambu_mcp.store.db import Store
from banding_images import jpeg, png, wall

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


def test_layer_height_is_found_by_the_plate_index_not_the_position(store, settings, print_id, root):
    job_id = store.add_job("lamp", "part", "{}", "00", NOW)
    store.update_job(job_id, status="sliced", result_json=json.dumps(
        {"plates": [{"index": 3, "layer_height": 0.12}, {"index": 2, "layer_height": 0.28}]}))
    store.set_print_fields(print_id, job_id=job_id, plate=2)
    scan, _report = attach(store, settings, print_id, put(root), layer=None)
    assert scan.layer_height_mm == 0.28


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
    assert "16 МБ" in refused(store, settings, print_id, put(root))


def test_analysis_failure_stores_nothing(store, settings, print_id, root):
    tiny = png(wall(width=10, height=10))
    assert refused(store, settings, print_id, put(root, "tiny.png", tiny))
    assert store.scans_for_print(print_id) == []


def test_bad_layer_height_refused_for_seam_too(store, settings, print_id, root):
    assert "layer_height_mm" in refused(store, settings, print_id, put(root), coupon="seam", layer=0.0)
    assert store.scans_for_print(print_id) == []


def test_failed_copy_leaves_no_row_and_no_part_file(store, settings, print_id, root, monkeypatch):
    def boom(src, dst):
        raise RuntimeError("disk gone")

    monkeypatch.setattr("bambu_mcp.scans.os.replace", boom)
    with pytest.raises(RuntimeError):
        attach(store, settings, print_id, put(root))
    assert store.scans_for_print(print_id) == []
    assert list((settings.data_dir / "scans").glob("*.part")) == []


def test_report_text_reads_a_stored_dict_tolerantly():
    from bambu_mcp.scans import report_text

    old = {"index": 3.0, "kind": "periodic", "period_layers": 12.0, "px_per_mm": 25.0, "scale_source": "dpi",
           "field_from_the_future": 1}
    assert "каждые 12.0 слоёв: механика" in report_text(old)


_PEAK_SCRIPT = """
import resource, sys
from datetime import datetime
from pathlib import Path
from bambu_mcp.config import Settings
from bambu_mcp.scans import attach_scan
from bambu_mcp.store.db import Store
root, data = Path(sys.argv[1]), Path(sys.argv[2])
store = Store(data / "b.db"); store.migrate()
pid = store.open_print(("a", "t", "g"), datetime(2026, 1, 1), "external")
settings = Settings(data_dir=data, scans_root=root)
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
_, report = attach_scan(store, settings, pid, root / "a4.jpg", "wall", 0.2, 125)
after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(report.kind, (after - before) / 1024)
"""


def test_a4_600dpi_rgb_jpeg_attach_stays_under_the_memory_budget(tmp_path):
    # bambu-service has about 50 MB of headroom under MemoryMax: the whole call must grow less than that.
    pytest.importorskip("resource", reason="process peak memory is measured with resource (Linux)")
    root = tmp_path / "in"
    root.mkdir()
    (root / "a4.jpg").write_bytes(jpeg(wall(4960, 7016, wave_period=250, period=25).convert("RGB")))
    data = tmp_path / "data"
    data.mkdir()
    out = subprocess.run([sys.executable, "-c", _PEAK_SCRIPT, str(root), str(data)],
                         capture_output=True, text=True, check=True)
    kind, growth_mb = out.stdout.split()
    assert kind == "periodic"
    assert float(growth_mb) < 50
