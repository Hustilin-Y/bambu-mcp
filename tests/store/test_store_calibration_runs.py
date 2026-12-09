"""Calibration runs, their jobs and fit results (filament KB stage 5B, schema 25)."""

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from bambu_mcp.store.db import Store

NOW = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
PLAN = {"values": [0.2, 0.4, 0.6], "range": {"start": 0.2, "stop": 0.6, "step": 0.2}}


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "bambu.db")
    s.migrate()
    yield s
    s.close()


def _run(store: Store, kind="retraction", plan=PLAN, material="PETG", variable="filament_retraction_length", spool=2):
    return store.add_run(
        kind=kind, line_id="sunlu-petg", spool_id=spool, slot=1, nozzle_diameter="0.4", nozzle_type="standard",
        material=material, variable=variable, plan=plan, process="0.20mm Standard @BBL P2S", now=NOW,
    )


def _job(store: Store, name="retraction") -> int:
    return store.add_job(name, "part", '{"schema": 1}', "a" * 64, NOW)


def test_migration_25_from_v24_keeps_rows(tmp_path: Path):
    s = Store(tmp_path / "old.db")
    s.migrate()
    sid = s.add_spool("SUNLU", "PETG", "Black", "#000000", None, 700, 1000)
    conn = s._conn()
    conn.executescript(
        "BEGIN; DROP TABLE calibration_run_jobs; DROP TABLE calibration_runs; DROP TABLE fit_results;"
        " ALTER TABLE prints DROP COLUMN failure; ALTER TABLE prints DROP COLUMN failure_note; PRAGMA user_version = 24; COMMIT;"
    )
    s.migrate()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 26
    assert [sp.id for sp in s.spools()] == [sid]
    assert s.runs() == [] and s.fit_results() == []
    s.close()


def test_add_run_and_read_back(store):
    run = _run(store)
    assert run.status == "building" and run.plan == PLAN and run.kind == "retraction"
    assert store.run(run.id) == run
    assert store.run(999) is None
    assert store.runs(open_only=True) == [run]


def test_run_kind_and_status_are_checked(store):
    with pytest.raises(sqlite3.IntegrityError):
        _run(store, kind="flow")
    run = _run(store)
    with pytest.raises(sqlite3.IntegrityError):
        store.set_run_status(run.id, "open", now=NOW)


def test_run_for_job(store):
    run = _run(store)
    job = _job(store)
    store.add_run_job(run.id, job, 0.4)
    found, value = store.run_for_job(job)
    assert found.id == run.id and value == 0.4
    assert [(j.job_id, j.value) for j in store.run_jobs(run.id)] == [(job, 0.4)]
    assert store.run_for_job(_job(store)) is None
    with pytest.raises(sqlite3.IntegrityError):
        store.add_run_job(_run(store).id, job, 0.2)  # a job belongs to one run


def test_set_run_status_only_from(store):
    run = _run(store)
    assert store.set_run_status(run.id, "ready", now=NOW, only_from=("building",))
    assert not store.set_run_status(run.id, "ready", now=NOW, only_from=("building",))
    assert store.set_run_status(run.id, "cancelled", now=NOW, only_from=("building", "ready"))
    closed = store.run(run.id)
    assert closed.status == "cancelled" and closed.closed_at == NOW
    assert store.runs(open_only=True) == []


def test_fail_interrupted_runs(store):
    building = _run(store)
    ready = _run(store)
    store.set_run_status(ready.id, "ready", now=NOW)
    assert store.fail_runs("building", "interrupted", NOW) == [building.id]
    assert store.run(building.id).status == "failed" and store.run(building.id).error == "interrupted"
    assert store.run(ready.id).status == "ready"


def _cal_fields():
    return dict(line_id="sunlu-petg", scope="line", scope_key="", printer_profile="P2S", nozzle_diameter="0.4",
                nozzle_type="standard", values={"filament_retraction_length": 0.4}, test="retraction run #1")


def test_close_run_with_calibration(store):
    run = _run(store)
    store.set_run_status(run.id, "ready", now=NOW)
    cal = store.close_run_with_calibration(run.id, 0.4, _cal_fields(), "ok", date(2026, 12, 6), NOW)
    assert cal.active and cal.values == {"filament_retraction_length": 0.4}
    done = store.run(run.id)
    assert (done.status, done.winner, done.calibration_id, done.closed_at) == ("done", 0.4, cal.id, NOW)


def test_close_run_with_calibration_rolls_back(store, monkeypatch):
    run = _run(store)
    store.set_run_status(run.id, "ready", now=NOW)

    def boom(*a, **kw):
        raise RuntimeError("disk")

    monkeypatch.setattr(store, "add_calibration", boom)
    with pytest.raises(RuntimeError):
        store.close_run_with_calibration(run.id, 0.4, _cal_fields(), None, date(2026, 12, 6), NOW)
    assert store.run(run.id).status == "ready"


def test_close_only_a_ready_run(store):
    run = _run(store)
    with pytest.raises(ValueError, match="ready"):
        store.close_run_with_calibration(run.id, 0.4, _cal_fields(), None, date(2026, 12, 6), NOW)
    assert store.calibrations() == []


def test_fit_results_deactivate_the_previous(store):
    plan = {"values": [0.0, 0.05, 0.1], "feature": "press"}
    first = _run(store, kind="fit", plan=plan, variable="press_fit_mm")
    store.set_run_status(first.id, "ready", now=NOW)
    a = store.close_run_with_fit(first.id, 0.1, date(2026, 12, 6), None, NOW)
    pla = _run(store, kind="fit", plan=plan, variable="press_fit_mm", material="PLA")
    store.set_run_status(pla.id, "ready", now=NOW)
    p = store.close_run_with_fit(pla.id, 0.05, date(2026, 12, 6), None, NOW)
    second = _run(store, kind="fit", plan=plan, variable="press_fit_mm")
    store.set_run_status(second.id, "ready", now=NOW)
    b = store.close_run_with_fit(second.id, 0.05, date(2026, 12, 6), "tight", NOW)
    assert (b.material, b.nozzle_diameter, b.feature, b.value, b.run_id, b.active) == ("PETG", "0.4", "press", 0.05, second.id, True)
    active = store.fit_results()
    assert {r.id for r in active} == {p.id, b.id}
    assert {r.id for r in store.fit_results(active_only=False)} == {a.id, p.id, b.id}
    assert [r.id for r in store.fit_results("petg")] == [b.id]
    assert store.run(second.id).fit_id == b.id and store.run(second.id).status == "done"


def test_fit_results_of_one_material_in_any_case_stay_one_active(store):
    plan = {"values": [0.0, 0.05, 0.1], "feature": "press"}
    rows = []
    for material in ("pla", "PLA"):
        run = _run(store, kind="fit", plan=plan, variable="press_fit_mm", material=material)
        store.set_run_status(run.id, "ready", now=NOW)
        rows.append(store.close_run_with_fit(run.id, 0.05, date(2026, 12, 6), None, NOW))
    assert [r.id for r in store.fit_results("PLA")] == [rows[1].id]


def test_set_run_material(store):
    run = _run(store, kind="fit", plan={"values": [0.1], "feature": "press"}, variable="press_fit_mm",
               material="petg")
    store.set_run_material(run.id, "PETG")
    assert store.run(run.id).material == "PETG"
