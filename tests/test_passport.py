"""print_passport: what a print was made from, in one answer."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from bambu_mcp.passport import UnknownPrint, passport
from bambu_mcp.store.db import Store

NOW = datetime(2026, 12, 5, 10, 0)
MANIFEST = {
    "name": "quality-wall",
    "source": {"git_commit": "abc1234", "model_sha256": "a" * 64, "original_sha256": None},
}
RESULT = {
    "slicer_version": "02.08.02.61", "process_set": "bmcp-process", "named_set": "bmcp-quality",
    "nozzle": "0.4", "plate_type": "Textured PEI Plate",
    "filament_presets": [{"index": 1, "name": "BMCP PLA", "values_sha256": "b" * 64}],
    "lint": {"1": {"layers": 10}},
}


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def _job(store):
    job_id = store.add_job("quality-wall", "part", json.dumps(MANIFEST), "c" * 64, NOW)
    store.update_job(job_id, result_json=json.dumps(RESULT))
    return job_id


def test_passport_full(store):
    job_id = _job(store)
    print_id = store.open_print(("quality-wall", "t1", "g1"), NOW, "job")
    store.set_print_fields(print_id, job_id=job_id, start_flags='{"bed_leveling": true}', firmware="01.02.03")
    store.close_print(print_id, "finished", NOW, 90.0)
    scan = store.add_scan(print_id, "wall", "png", "d" * 64, 0.2,
                          json.dumps({"index": 1.5, "kind": "clean"}), NOW)
    got = passport(store, print_id)
    assert got["print"]["id"] == print_id and got["print"]["outcome"] == "finished"
    assert got["print"]["name"] == "quality-wall" and got["print"]["ended"] is not None
    assert got["model"] == {"name": "quality-wall", "git_commit": "abc1234", "model_sha256": "a" * 64,
                            "file_sha256": "c" * 64}
    assert got["slicer"] == {"version": "02.08.02.61", "process_set": "bmcp-process", "named_set": "bmcp-quality",
                             "nozzle": "0.4", "plate_type": "Textured PEI Plate"}
    assert got["filaments"] == RESULT["filament_presets"]
    assert got["start_flags"] == {"bed_leveling": True} and got["firmware"] == "01.02.03"
    assert got["k"] == "не отслеживается до KB stage 3"
    assert got["lint"] is None  # no plate known: no entry to pick
    assert got["scans"] == [{"scan_id": scan.id, "coupon": "wall", "index": 1.5, "kind": "clean", "period_layers": None}]


def test_passport_foreign_print(store):
    print_id = store.open_print(("studio-thing", "t2", "g2"), NOW, "external")
    got = passport(store, print_id)
    assert got["model"] is None and got["slicer"] is None
    assert got["filaments"] is None and got["lint"] is None
    assert got["start_flags"] is None and got["firmware"] is None
    assert got["scans"] == [] and got["print"]["name"] == "studio-thing"
    assert got["k"] == "не отслеживается до KB stage 3"


def test_passport_unanalysed_scan_has_no_index(store):
    print_id = store.open_print(("x", "t", "g"), NOW, "external")
    scan = store.add_scan(print_id, "seam", "png", "d" * 64, None, None, NOW)
    assert passport(store, print_id)["scans"] == [{"scan_id": scan.id, "coupon": "seam", "index": None, "kind": None, "period_layers": None}]


def test_passport_unknown_print_error(store):
    with pytest.raises(UnknownPrint, match="999"):
        passport(store, 999)


def test_passport_job_row_missing(store):
    print_id = store.open_print(("gone", "t", "g"), NOW, "job")
    job_id = _job(store)
    store.set_print_fields(print_id, job_id=job_id)
    conn = store._conn()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    conn.commit()
    got = passport(store, print_id)
    assert got["model"] is None and got["slicer"] is None


def test_passport_unparsable_start_flags(store):
    print_id = store.open_print(("x", "t", "g"), NOW, "external")
    store.set_print_fields(print_id, start_flags="{not json")
    assert passport(store, print_id)["start_flags"] is None


@pytest.mark.parametrize("result", ["{broken", "[1, 2]", "null"])
def test_passport_garbage_result_json(store, result):
    job_id = store.add_job("quality-wall", "part", json.dumps(MANIFEST), "c" * 64, NOW)
    store.update_job(job_id, result_json=result)
    print_id = store.open_print(("x", "t", "g"), NOW, "job")
    store.set_print_fields(print_id, job_id=job_id)
    got = passport(store, print_id)
    assert got["model"]["git_commit"] == "abc1234"
    assert got["slicer"]["version"] is None and got["filaments"] is None and got["lint"] is None


def test_passport_prefers_the_start_snapshot_over_the_jobs_current_result(store):
    job_id = _job(store)
    print_id = store.open_print(("quality-wall", "t1", "g1"), NOW, "job")
    snap = {"slicer_version": "01.00.00.00", "process_set": "old-process", "named_set": None, "nozzle": "0.6",
            "plate_type": "Cool Plate", "filament_presets": [{"index": 1, "name": "OLD"}], "lint": {"layers": 3}}
    store.set_print_fields(print_id, job_id=job_id, slice_json=json.dumps(snap))
    got = passport(store, print_id)
    assert got["slice_source"] == "print"
    assert got["slicer"]["version"] == "01.00.00.00" and got["slicer"]["nozzle"] == "0.6"
    assert got["filaments"] == [{"index": 1, "name": "OLD"}] and got["lint"] == {"layers": 3}


def test_passport_of_an_old_row_falls_back_to_the_job_and_says_so(store):
    job_id = _job(store)
    print_id = store.open_print(("quality-wall", "t1", "g1"), NOW, "job")
    store.set_print_fields(print_id, job_id=job_id, plate=1)
    got = passport(store, print_id)
    assert got["slice_source"] == "job (may differ from the printed slice)"
    assert got["slicer"]["version"] == "02.08.02.61" and got["lint"] == RESULT["lint"]["1"]
    store.set_print_fields(print_id, plate=2)
    assert passport(store, print_id)["lint"] is None  # not that plate's
    assert passport(store, store.open_print(("q", "t", "g"), NOW, "job"))["lint"] is None


def test_passport_without_a_job_has_no_slice_source(store):
    print_id = store.open_print(("studio", "t", "g"), NOW, "external")
    assert passport(store, print_id)["slice_source"] is None


COMPILER = {"roles": True, "role_map": "kept", "overrides": {"outer_wall_acceleration": 2000},
            "directive": None, "lines": ["шов в канале"], "rules": {"bed_chamfer": {"edges": 4}}}


def test_passport_shows_the_compiler(store):
    job_id = _job(store)
    print_id = store.open_print(("quality-wall", "t1", "g1"), NOW, "job")
    store.set_print_fields(print_id, job_id=job_id, slice_json=json.dumps({**RESULT, "compiler": COMPILER}))
    assert passport(store, print_id)["compiler"] == COMPILER
    old = store.open_print(("quality-wall", "t2", "g2"), NOW, "job")
    store.set_print_fields(old, job_id=job_id)  # no snapshot: the job's result stands in
    assert passport(store, old)["compiler"] is None
    store.update_job(job_id, result_json=json.dumps({**RESULT, "compiler": COMPILER}))
    assert passport(store, old)["compiler"] == COMPILER
    assert passport(store, store.open_print(("q", "t", "g"), NOW, "job"))["compiler"] is None
