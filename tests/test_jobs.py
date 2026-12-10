import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest
from roles_fixtures import part
from starlette.testclient import TestClient

from bambu_mcp import jobs, rolemap
from bambu_mcp.config import Secrets, Settings
from bambu_mcp.jobs import (
    ROLES_NOTE_FILE,
    JobError,
    JobTooLarge,
    JobUpload,
    create_job_from_bytes,
    create_job_from_path,
    job_dir,
    load_job_manifest,
    read_job_file,
)
from bambu_mcp.mcp_server import build_app
from bambu_mcp.store.db import Store

FIX = Path(__file__).parent / "fixtures" / "manifest"
THREE_MF = b"PK\x03\x04fake-3mf-body" + bytes(range(256))
SECRETS = Secrets(
    access_code="87654321",
    serial="01P00A000000001",
    host="192.0.2.7",
    client_tokens={"pc": "pc-token-abc"},
)
BASE_URL = "http://127.0.0.1:8765"


def manifest_bytes(body: bytes = THREE_MF, **changes) -> bytes:
    data = json.loads((FIX / "part.print.json").read_text(encoding="utf-8"))
    data["file_sha256"] = hashlib.sha256(body).hexdigest()
    data.update(changes)
    return json.dumps(data).encode("utf-8")


@pytest.fixture
def store(tmp_path: Path):
    s = Store(tmp_path / "data" / "bambu.db")
    s.migrate()
    yield s
    s.close()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


def _job_dirs(settings: Settings) -> list[str]:
    root = settings.data_dir / "jobs"
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if not p.name.startswith("."))


def _incoming_left(settings: Settings) -> list[Path]:
    incoming = settings.data_dir / "jobs" / ".incoming"
    return list(incoming.iterdir()) if incoming.exists() else []


# -- bytes intake --------------------------------------------------------------------


def test_create_job_stores_files_and_row(store, settings):
    raw = manifest_bytes()
    job = create_job_from_bytes(store, settings, raw, THREE_MF)

    assert job.id >= 1
    assert (job.name, job.kind, job.status) == ("lamp-arm", "part", "new")
    assert job.file_sha256 == hashlib.sha256(THREE_MF).hexdigest()
    assert json.loads(job.manifest_json)["name"] == "lamp-arm"
    assert isinstance(job.created_at, datetime) and job.created_at.tzinfo is not None
    assert (job.settings_json, job.result_json, job.sliced_file, job.error) == (None, None, None, None)

    folder = job_dir(settings, job.id)
    assert folder == settings.data_dir / "jobs" / str(job.id)
    assert sorted(p.name for p in folder.iterdir()) == ["lamp-arm.3mf", "manifest.json"]
    assert (folder / "manifest.json").read_bytes() == raw
    assert read_job_file(settings, job) == THREE_MF
    assert load_job_manifest(settings, job).name == "lamp-arm"
    assert store.job(job.id) == job
    assert _incoming_left(settings) == []


def _kit_bytes(**plate_checks) -> bytes:
    data = json.loads((FIX / "kit.print.json").read_text(encoding="utf-8"))
    data["file_sha256"] = hashlib.sha256(THREE_MF).hexdigest()
    for index, failed in plate_checks.items():
        data["plates"][int(index[1:]) - 1]["checks"]["failed"] = failed
    return json.dumps(data).encode("utf-8")


def test_manifest_that_failed_its_checks_is_refused(store, settings):
    """cad-workshop marks a model that failed its checks with checks.failed: it is not printed."""
    data = json.loads(manifest_bytes())
    data["checks"]["failed"] = True
    with pytest.raises(JobError) as exc:
        create_job_from_bytes(store, settings, json.dumps(data).encode("utf-8"), THREE_MF)
    assert "failed its checks in cad-workshop" in str(exc.value)
    with pytest.raises(JobError) as exc:
        create_job_from_bytes(store, settings, _kit_bytes(p2=True), THREE_MF)  # one kit plate failed
    assert "failed its checks in cad-workshop" in str(exc.value) and "plate 2" in str(exc.value)
    assert store.jobs(10) == []
    assert _job_dirs(settings) == [] and _incoming_left(settings) == []
    assert create_job_from_bytes(store, settings, _kit_bytes(p2=False), THREE_MF).kind == "kit"


def test_job_name_is_the_manifest_name_unchanged(store, settings):
    job = create_job_from_bytes(store, settings, manifest_bytes(name="Lamp Arm v2"), THREE_MF)
    assert job.name == "Lamp Arm v2"


def test_sha_mismatch_refused(store, settings):
    with pytest.raises(JobError) as exc:
        create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF + b"changed")
    assert "sha256" in str(exc.value)
    assert str(settings.data_dir) not in str(exc.value)
    assert store.jobs(10) == []
    assert _job_dirs(settings) == []
    assert _incoming_left(settings) == []


@pytest.mark.parametrize(
    "raw",
    [b"{not json", b"\xff\xfe", json.dumps({"schema": 2}).encode()],
)
def test_bad_manifest_refused_without_paths(store, settings, raw):
    with pytest.raises(JobError) as exc:
        create_job_from_bytes(store, settings, raw, THREE_MF)
    assert str(settings.data_dir) not in str(exc.value)
    assert ".incoming" not in str(exc.value)
    assert store.jobs(10) == []
    assert _incoming_left(settings) == []


def test_manifest_too_large_refused(store, settings):
    raw = manifest_bytes()
    padded = raw[:-1] + b"," + b'"pad": "' + b"x" * (1024 * 1024) + b'"}'
    with pytest.raises(JobTooLarge):
        create_job_from_bytes(store, settings, padded, THREE_MF)


def test_file_too_large_refused(store, settings, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_FILE_BYTES", 100)
    with pytest.raises(JobTooLarge):
        create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    assert store.jobs(10) == []


@pytest.mark.parametrize("name", ["manifest.json", "Manifest.JSON", "manifest.json. "])
def test_manifest_file_may_not_shadow_manifest_json(store, settings, name):
    with pytest.raises(JobError, match="manifest.json"):
        create_job_from_bytes(store, settings, manifest_bytes(file=name), THREE_MF)


def test_rename_failure_leaves_no_row_and_no_files(store, settings, monkeypatch):
    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(jobs.os, "replace", boom)
    with pytest.raises(OSError):
        create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    assert store.jobs(10) == []
    assert _job_dirs(settings) == []
    assert _incoming_left(settings) == []


def test_write_failure_leaves_no_row(store, settings, monkeypatch):
    real = Path.write_bytes

    def failing(self, data):
        if self.suffix == ".3mf":
            raise OSError("disk full")
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", failing)
    with pytest.raises(OSError):
        create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    assert store.jobs(10) == []
    assert _incoming_left(settings) == []


def test_orphan_job_folder_is_replaced(store, settings):
    # A folder under the next id with no row (crash between rename and commit).
    orphan = settings.data_dir / "jobs" / "1"
    orphan.mkdir(parents=True)
    (orphan / "stale.bin").write_bytes(b"old")
    job = create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    assert job.id == 1
    assert sorted(p.name for p in job_dir(settings, 1).iterdir()) == ["lamp-arm.3mf", "manifest.json"]


def test_stale_incoming_entries_are_cleared(store, settings):
    incoming = settings.data_dir / "jobs" / ".incoming"
    incoming.mkdir(parents=True)
    old = incoming / "upload-old.3mf"
    old.write_bytes(b"x")
    fresh = incoming / "upload-fresh.3mf"
    fresh.write_bytes(b"y")
    long_ago = old.stat().st_mtime - 2 * 3600
    os.utime(old, (long_ago, long_ago))
    create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    assert not old.exists()
    assert fresh.exists()  # may belong to an upload in progress


# -- path intake ---------------------------------------------------------------------


def _write_job(folder: Path, body: bytes = THREE_MF) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "lamp-arm.3mf").write_bytes(body)
    path = folder / "lamp-arm.print.json"
    path.write_bytes(manifest_bytes(body))
    return path


def test_path_intake_reads_file_next_to_manifest(store, settings, tmp_path):
    root = tmp_path / "cad" / "out"
    path = _write_job(root / "lamp")
    job = create_job_from_path(store, settings, path, root)
    assert job.status == "new" and read_job_file(settings, job) == THREE_MF
    # a path relative to the allowed root works too
    job2 = create_job_from_path(store, settings, Path("lamp/lamp-arm.print.json"), root)
    assert job2.id == job.id + 1


def test_path_outside_root_refused(store, settings, tmp_path):
    root = tmp_path / "cad" / "out"
    root.mkdir(parents=True)
    outside = _write_job(tmp_path / "elsewhere")
    for candidate in (outside, root / ".." / ".." / "elsewhere" / "lamp-arm.print.json"):
        with pytest.raises(JobError) as exc:
            create_job_from_path(store, settings, candidate, root)
        assert "outside" in str(exc.value)
        assert str(tmp_path) not in str(exc.value)
    assert store.jobs(10) == []


def test_missing_manifest_refused_without_path(store, settings, tmp_path):
    root = tmp_path / "cad"
    root.mkdir()
    with pytest.raises(JobError) as exc:
        create_job_from_path(store, settings, root / "nope.print.json", root)
    assert str(tmp_path) not in str(exc.value)


def _link_dir(link: Path, target: Path) -> None:
    """A directory symlink, or a junction on Windows without the symlink privilege."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))


def test_symlink_escape_refused(store, settings, tmp_path):
    root = tmp_path / "cad"
    root.mkdir()
    _write_job(tmp_path / "secret")
    _link_dir(root / "link", tmp_path / "secret")
    with pytest.raises(JobError, match="outside"):
        create_job_from_path(store, settings, root / "link" / "lamp-arm.print.json", root)
    assert store.jobs(10) == []


def test_file_symlink_escape_refused(store, settings, tmp_path):
    root = tmp_path / "cad"
    folder = root / "lamp"
    folder.mkdir(parents=True)
    (tmp_path / "secret.3mf").write_bytes(THREE_MF)
    try:
        os.symlink(tmp_path / "secret.3mf", folder / "lamp-arm.3mf")
    except OSError:
        pytest.skip("no file symlink privilege on this machine")
    (folder / "lamp-arm.print.json").write_bytes(manifest_bytes())
    with pytest.raises(JobError, match="outside"):
        create_job_from_path(store, settings, folder / "lamp-arm.print.json", root)


def test_link_inside_root_is_allowed(store, settings, tmp_path):
    root = tmp_path / "cad"
    _write_job(root / "real")
    _link_dir(root / "alias", root / "real")
    job = create_job_from_path(store, settings, root / "alias" / "lamp-arm.print.json", root)
    assert job.status == "new"


# -- store -----------------------------------------------------------------------------


def test_update_job_fields_and_status_values(store, settings):
    job = create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    store.update_job(job.id, status="slicing", settings_json='{"wall_loops": 4}')
    store.update_job(job.id, status="sliced", result_json="{}", sliced_file="lamp-arm-1-p1.gcode.3mf")
    got = store.job(job.id)
    assert (got.status, got.settings_json, got.sliced_file) == ("sliced", '{"wall_loops": 4}', "lamp-arm-1-p1.gcode.3mf")
    store.update_job(job.id, status="slice_failed", error="PC did not wake")
    assert store.job(job.id).error == "PC did not wake"
    with pytest.raises(ValueError):
        store.update_job(job.id, status="printing")
    with pytest.raises(ValueError):
        store.update_job(job.id, name="other")
    with pytest.raises(KeyError):
        store.update_job(999, status="new")
    assert store.job(999) is None


def test_jobs_newest_first(store, settings):
    a = create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF)
    b = create_job_from_bytes(store, settings, manifest_bytes(name="other"), THREE_MF)
    assert [j.id for j in store.jobs(10)] == [b.id, a.id]
    assert [j.id for j in store.jobs(1)] == [b.id]


# -- POST /jobs -------------------------------------------------------------------------


class _Service:
    state = None
    link_status = None


@pytest.fixture
def client(store, settings):
    app = build_app(_Service(), store, SECRETS, settings, camera=_no_camera, max_job_file_bytes=4096)
    with TestClient(app, base_url=BASE_URL) as c:
        yield c


async def _no_camera():
    return None


def _post(client, files, token: str | None = "pc-token-abc"):
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    return client.post("/jobs", files=files, headers=headers)


def _parts(raw: bytes | None = None, body: bytes = THREE_MF) -> list:
    return [
        ("manifest", ("whatever.json", manifest_bytes(body) if raw is None else raw, "application/json")),
        ("file", ("../../evil name.3mf", body, "application/octet-stream")),
    ]


def test_jobs_route_requires_token(client, store):
    for token in (None, "wrong", ""):
        r = _post(client, _parts(), token=token)
        assert r.status_code == 401
        assert r.headers["www-authenticate"] == "Bearer"
    assert store.jobs(10) == []
    r = _post(client, _parts())
    assert r.status_code == 201, r.text
    assert r.json() == {"job_id": 1, "name": "lamp-arm", "kind": "part", "status": "new",
                        "role_map_note": None}


def test_jobs_route_stores_under_manifest_file_name(client, store, settings):
    r = _post(client, _parts())
    assert r.status_code == 201
    job = store.job(r.json()["job_id"])
    assert sorted(p.name for p in job_dir(settings, job.id).iterdir()) == ["lamp-arm.3mf", "manifest.json"]
    assert _incoming_left(settings) == []


def test_jobs_route_sha_mismatch_is_422_without_paths(client, store, settings):
    r = _post(client, _parts(raw=manifest_bytes(b"other bytes")))
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "bad_request" and "sha256" in body["detail"]
    assert str(settings.data_dir) not in r.text and ".incoming" not in r.text
    assert store.jobs(10) == []
    assert _incoming_left(settings) == []


def test_jobs_route_bad_manifest_is_422(client, store):
    r = _post(client, _parts(raw=b"{broken"))
    assert r.status_code == 422 and r.json()["error"] == "bad_request"


def test_jobs_route_file_too_large_is_413(client, store, settings):
    big = b"PK\x03\x04" + b"x" * 5000
    r = _post(client, _parts(body=big))
    assert r.status_code == 413
    assert r.json()["error"] == "too_large"
    assert store.jobs(10) == []
    assert _incoming_left(settings) == []


def test_jobs_route_declared_length_too_large_is_413(client, store):
    r = client.post(
        "/jobs",
        content=b"x",
        headers={
            "Authorization": "Bearer pc-token-abc",
            "Content-Type": "multipart/form-data; boundary=abc",
            "Content-Length": str(10**9),
        },
    )
    assert r.status_code == 413


def test_jobs_route_manifest_too_large_is_413(client, store):
    raw = b'{"pad": "' + b"x" * (1024 * 1024 + 10) + b'"}'
    r = _post(client, _parts(raw=raw))
    assert r.status_code == 413


@pytest.mark.parametrize(
    "parts",
    [
        lambda p: p[:1],  # no file
        lambda p: p[1:],  # no manifest
        lambda p: p + p[:1],  # manifest twice
        lambda p: p + p[1:],  # file twice
        lambda p: p + [("extra", ("x", b"1", "text/plain"))],
    ],
    ids=["no-file", "no-manifest", "manifest-twice", "file-twice", "extra-part"],
)
def test_jobs_route_parts_exactly_once(client, store, settings, parts):
    r = _post(client, parts(_parts()))
    assert r.status_code == 422, r.text
    assert r.json()["error"] == "bad_request"
    assert store.jobs(10) == []
    assert _incoming_left(settings) == []


def test_jobs_route_needs_multipart(client):
    r = client.post("/jobs", json={"a": 1}, headers={"Authorization": "Bearer pc-token-abc"})
    assert r.status_code == 422


def test_service_3mf_cap_is_20_mb_and_the_agent_keeps_50():
    from bambu_mcp import upload
    from slice_agent import app as agent_app

    assert jobs.MAX_FILE_BYTES == 20 * 1024 * 1024
    assert upload.MAX_FILE_BYTES == jobs.MAX_FILE_BYTES
    assert agent_app.MAX_FILE_BYTES == 50 * 1024 * 1024



def test_path_intake_keeps_the_model_preview(store, settings, tmp_path):
    """The 3D catalog shows a job's model (design 2026-11-28, 8.2): the preview next to the 3MF is kept."""
    root = tmp_path / "cad"
    path = _write_job(root / "lamp" / "out")
    (root / "lamp" / "out" / "lamp-arm.preview.bin").write_bytes(b"CWPVlamp")
    job = create_job_from_path(store, settings, path, root)
    assert (job_dir(settings, job.id) / "preview.bin").read_bytes() == b"CWPVlamp"
    other = _write_job(root / "nopreview" / "out")
    job2 = create_job_from_path(store, settings, other, root)
    assert not (job_dir(settings, job2.id) / "preview.bin").exists()


# -- ready 3MF ------------------------------------------------------------------------

from bambu_mcp.jobs import create_job_from_3mf  # noqa: E402
from bambu_mcp.manifest import is_multi  # noqa: E402
from test_readymade import build_3mf  # noqa: E402


def test_ready_3mf_becomes_a_job(store, settings, tmp_path):
    root = tmp_path / "prints"
    root.mkdir()
    data = build_3mf(paint={0: "4"})
    (root / "Чукі.3mf").write_bytes(data)
    job = create_job_from_3mf(store, settings, root / "Чукі.3mf", root)
    m = load_job_manifest(settings, job)
    assert job.name == "Chuki" and job.kind == "part"
    assert is_multi(m) and [f.index for f in m.filaments] == [1, 3]
    stored = read_job_file(settings, job)
    assert hashlib.sha256(stored).hexdigest() == job.file_sha256 == m.file_sha256
    assert m.source["original_sha256"] == hashlib.sha256(data).hexdigest()
    assert m.source["original_name"] == "Чукі.3mf"
    assert stored != data  # the cleaned copy


def test_ready_3mf_name_given(store, settings, tmp_path):
    root = tmp_path / "prints"
    root.mkdir()
    (root / "a.3mf").write_bytes(build_3mf())
    assert create_job_from_3mf(store, settings, root / "a.3mf", root, name="Лапка Ася").name == "Lapka Asia"


def test_ready_3mf_outside_root_refused(store, settings, tmp_path):
    root = tmp_path / "prints"
    root.mkdir()
    outside = tmp_path / "x.3mf"
    outside.write_bytes(build_3mf())
    with pytest.raises(JobError, match="outside"):
        create_job_from_3mf(store, settings, outside, root)
    assert store.jobs(10) == []


def test_ready_3mf_symlink_out_of_root_refused(store, settings, tmp_path):
    root = tmp_path / "prints"
    root.mkdir()
    outside = tmp_path / "x.3mf"
    outside.write_bytes(build_3mf())
    try:
        (root / "link.3mf").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks need a privilege here (Windows without developer mode)")
    with pytest.raises(JobError, match="outside"):
        create_job_from_3mf(store, settings, root / "link.3mf", root)
    assert store.jobs(10) == []


def test_ready_3mf_refusal_is_russian(store, settings, tmp_path):
    root = tmp_path / "prints"
    root.mkdir()
    (root / "bad.3mf").write_bytes(b"not a zip")
    with pytest.raises(JobError) as e:
        create_job_from_3mf(store, settings, root / "bad.3mf", root)
    assert "это не 3MF" in str(e.value)
    assert str(tmp_path) not in str(e.value)
    assert store.jobs(10) == []


def test_ready_3mf_bad_transform_is_a_job_error(store, settings, tmp_path):
    from test_readymade import _patched

    root = tmp_path / "prints"
    root.mkdir()
    (root / "bad.3mf").write_bytes(_patched(
        "3D/3dmodel.model", 'transform="1 0 0 0 1 0 0 0 1 40 0 0"', 'transform="1 0 0 0 1 0 0 0 1 4O 0 0"'))
    with pytest.raises(JobError) as e:
        create_job_from_3mf(store, settings, root / "bad.3mf", root)
    assert "положение объекта" in str(e.value)
    assert store.jobs(10) == []


def test_ready_3mf_unnamed_bad_value_is_a_job_error(store, settings, tmp_path, monkeypatch):
    """A ValueError the reader does not turn into a ReadyError still reaches the client as a refusal."""
    from test_readymade import build_3mf

    def broken(_data):
        raise ValueError("could not convert string to float: 'x'")

    monkeypatch.setattr(jobs, "read_and_clean_3mf", broken)
    root = tmp_path / "prints"
    root.mkdir()
    (root / "a.3mf").write_bytes(build_3mf())
    with pytest.raises(JobError) as e:
        create_job_from_3mf(store, settings, root / "a.3mf", root)
    assert "испорчен" in str(e.value) and "float" not in str(e.value)


# -- the role map of a cad-workshop part ---------------------------------------------------

def _part_files(tmp_path: Path, **changes):
    """(manifest path, sidecar bytes) of a part written to tmp_path/out, the manifest naming its role map."""
    out = tmp_path / "out"
    out.mkdir()
    _path, sidecar, manifest = part(out)
    (out / "box.roles.json").write_bytes(sidecar)
    manifest_path = out / "box.print.json"
    manifest_path.write_text(json.dumps({**manifest, "roles": "box.roles.json", **changes}), encoding="utf-8")
    return manifest_path, sidecar


def test_path_intake_keeps_the_role_map(tmp_path, store, settings):
    manifest_path, sidecar = _part_files(tmp_path)
    job = create_job_from_path(store, settings, manifest_path, tmp_path)
    assert rolemap.load(job_dir(settings, job.id)) is not None
    assert (job_dir(settings, job.id) / rolemap.ROLES_FILE).read_bytes() == sidecar
    assert not (job_dir(settings, job.id) / ROLES_NOTE_FILE).exists()


def test_a_manifest_without_roles_leaves_no_note(tmp_path, store, settings):
    manifest_path, _ = _part_files(tmp_path)
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    del data["roles"]
    manifest_path.write_text(json.dumps(data), encoding="utf-8")
    job = create_job_from_path(store, settings, manifest_path, tmp_path)
    assert not (job_dir(settings, job.id) / ROLES_NOTE_FILE).exists()
    assert rolemap.load(job_dir(settings, job.id)) is None


def test_stale_role_map_makes_a_plain_job(tmp_path, store, settings, caplog):
    manifest_path, sidecar = _part_files(tmp_path)
    stale = json.loads(sidecar)
    stale["file_sha256"] = "0" * 64
    (tmp_path / "out" / "box.roles.json").write_text(json.dumps(stale), encoding="utf-8")
    with caplog.at_level("INFO", logger="bambu_mcp.jobs"):
        job = create_job_from_path(store, settings, manifest_path, tmp_path)
    assert rolemap.load(job_dir(settings, job.id)) is None
    assert "another build" in (job_dir(settings, job.id) / ROLES_NOTE_FILE).read_text()
    assert any("not kept" in r.getMessage() for r in caplog.records)
    assert not (job_dir(settings, job.id) / rolemap.FACTS_FILE).exists()


def test_missing_role_map_file_makes_a_plain_job(tmp_path, store, settings):
    manifest_path, _ = _part_files(tmp_path)
    (tmp_path / "out" / "box.roles.json").unlink()
    job = create_job_from_path(store, settings, manifest_path, tmp_path)
    assert rolemap.load(job_dir(settings, job.id)) is None
    assert "not found" in (job_dir(settings, job.id) / ROLES_NOTE_FILE).read_text()


def test_role_map_outside_the_root_is_not_read(tmp_path, store, settings):
    root = tmp_path / "root"
    root.mkdir()
    _part_files(tmp_path)
    outside = tmp_path / "elsewhere.roles.json"
    (tmp_path / "out" / "box.roles.json").replace(outside)
    inner = root / "out"
    inner.mkdir()
    for name in ("box.3mf", "box.print.json"):
        (tmp_path / "out" / name).replace(inner / name)
    try:
        os.symlink(outside, inner / "box.roles.json")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    job = create_job_from_path(store, settings, inner / "box.print.json", root)
    assert rolemap.load(job_dir(settings, job.id)) is None
    assert "outside" in (job_dir(settings, job.id) / ROLES_NOTE_FILE).read_text()


def test_oversized_role_map_makes_a_plain_job(tmp_path, store, settings):
    manifest_path, _ = _part_files(tmp_path)
    (tmp_path / "out" / "box.roles.json").write_bytes(b" " * (rolemap.SIDECAR_MAX_BYTES + 1))
    job = create_job_from_path(store, settings, manifest_path, tmp_path)
    assert rolemap.load(job_dir(settings, job.id)) is None
    assert (job_dir(settings, job.id) / ROLES_NOTE_FILE).exists()


def test_bytes_intake_without_the_sidecar_notes_it(tmp_path, store, settings):
    manifest_path, sidecar = _part_files(tmp_path)
    manifest = manifest_path.read_bytes()
    model = (tmp_path / "out" / "box.3mf").read_bytes()
    plain = create_job_from_bytes(store, settings, manifest, model)
    assert "not sent" in (job_dir(settings, plain.id) / ROLES_NOTE_FILE).read_text()
    kept = create_job_from_bytes(store, settings, manifest, model, sidecar)
    assert rolemap.load(job_dir(settings, kept.id)) is not None


def test_upload_takes_an_optional_roles_part(tmp_path, store, settings):
    manifest_path, sidecar = _part_files(tmp_path)
    model = (tmp_path / "out" / "box.3mf").read_bytes()
    app = build_app(_Service(), store, SECRETS, settings, camera=_no_camera, max_job_file_bytes=1 << 20)
    files = [
        ("manifest", ("m.json", manifest_path.read_bytes(), "application/json")),
        ("file", ("box.3mf", model, "application/octet-stream")),
        ("roles", ("box.roles.json", sidecar, "application/json")),
    ]
    with TestClient(app, base_url=BASE_URL) as c:
        r = _post(c, files)
        assert r.status_code == 201, r.text
        assert rolemap.load(job_dir(settings, r.json()["job_id"])) is not None
        assert r.json()["role_map_note"] is None
        r = _post(c, files + [files[2]])
        assert r.status_code == 422  # roles twice
        r = _post(c, files[:2])  # no sidecar: a plain job, and the answer says why
        assert r.status_code == 201, r.text
        assert r.json()["role_map_note"] == "role map box.roles.json not kept: the role map was not sent"


def test_upload_with_a_full_size_file_and_a_sidecar_is_accepted(tmp_path, store, settings):
    manifest_path, sidecar = _part_files(tmp_path)
    model = (tmp_path / "out" / "box.3mf").read_bytes()
    big = len(model)
    app = build_app(_Service(), store, SECRETS, settings, camera=_no_camera, max_job_file_bytes=big)
    files = [
        ("manifest", ("m.json", manifest_path.read_bytes(), "application/json")),
        ("file", ("box.3mf", model, "application/octet-stream")),
        ("roles", ("box.roles.json", sidecar + b" " * (rolemap.SIDECAR_MAX_BYTES - len(sidecar)), "application/json")),
    ]
    with TestClient(app, base_url=BASE_URL) as c:
        r = _post(c, files)
        assert r.status_code == 201, r.text


@pytest.mark.parametrize("damage", ["unsupported", "corrupt"])
def test_unreadable_model_member_makes_a_plain_job(tmp_path, store, settings, damage):
    manifest_path, sidecar = _part_files(tmp_path)
    path = tmp_path / "out" / "box.3mf"
    raw = bytearray(path.read_bytes())
    name = b"3D/3dmodel.model"
    head = raw.index(b"PK", 0)
    while raw[head + 30 : head + 30 + len(name)] != name:
        head = raw.index(b"PK", head + 1)
    if damage == "unsupported":
        raw[head + 8 : head + 10] = (99).to_bytes(2, "little")  # local header method
        central = raw.index(b"PK")
        while raw[central + 46 : central + 46 + len(name)] != name:
            central = raw.index(b"PK", central + 1)
        raw[central + 10 : central + 12] = (99).to_bytes(2, "little")
    else:
        start = head + 30 + len(name)
        raw[start : start + 8] = bytes([255]) * 8  # garbage deflate stream
    path.write_bytes(bytes(raw))
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["file_sha256"] = hashlib.sha256(raw).hexdigest()
    manifest_path.write_text(json.dumps(data), encoding="utf-8")
    side = json.loads(sidecar)
    side["file_sha256"] = data["file_sha256"]
    (tmp_path / "out" / "box.roles.json").write_text(json.dumps(side), encoding="utf-8")
    job = create_job_from_path(store, settings, manifest_path, tmp_path)
    assert rolemap.load(job_dir(settings, job.id)) is None
    assert (job_dir(settings, job.id) / ROLES_NOTE_FILE).exists()


def test_upload_roles_part_is_capped():
    upload = JobUpload(b"abc", Path("."), 1000, 1000, max_roles=8)
    upload._part = "roles"
    upload.roles = bytearray()
    with pytest.raises(JobTooLarge):
        upload._part_data(b"123456789", 0, 9)


def _facts_on_the_loop(monkeypatch) -> list[bool]:
    """Patch the role facts pass to record whether it ran on an event loop's thread."""
    import asyncio

    seen: list[bool] = []
    real = rolemap.role_facts

    def recording(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append(True)
        except RuntimeError:
            seen.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(rolemap, "role_facts", recording)
    return seen


def test_upload_reads_the_role_facts_off_the_event_loop(tmp_path, store, settings, monkeypatch):
    seen = _facts_on_the_loop(monkeypatch)
    manifest_path, sidecar = _part_files(tmp_path)
    model = (tmp_path / "out" / "box.3mf").read_bytes()
    app = build_app(_Service(), store, SECRETS, settings, camera=_no_camera, max_job_file_bytes=1 << 20)
    files = [
        ("manifest", ("m.json", manifest_path.read_bytes(), "application/json")),
        ("file", ("box.3mf", model, "application/octet-stream")),
        ("roles", ("box.roles.json", sidecar, "application/json")),
    ]
    with TestClient(app, base_url=BASE_URL) as c:
        r = _post(c, files)
    assert r.status_code == 201, r.text
    assert seen == [False]


def test_intakes_never_interleave(tmp_path, store, settings, monkeypatch):
    import threading

    inside = threading.Event()
    release = threading.Event()
    order: list[str] = []
    real = jobs._keep_roles

    def slow(staging, manifest, read_roles):
        order.append("start")
        if not inside.is_set():
            inside.set()
            assert release.wait(5)
        real(staging, manifest, read_roles)
        order.append("end")

    monkeypatch.setattr(jobs, "_keep_roles", slow)
    first = threading.Thread(target=lambda: jobs.create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF))
    first.start()
    assert inside.wait(5)
    second = threading.Thread(target=lambda: jobs.create_job_from_bytes(store, settings, manifest_bytes(), THREE_MF))
    second.start()
    second.join(0.3)
    assert order == ["start"]  # the second intake waits for the first
    release.set()
    first.join(5)
    second.join(5)
    assert order == ["start", "end", "start", "end"]
    assert len(store.jobs(10)) == 2
