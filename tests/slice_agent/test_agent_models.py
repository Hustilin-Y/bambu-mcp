"""The cad-workshop models slice-agent lists for the Mini App's 3D view (design 2026-11-28, 8.2)."""

import os
from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from slice_agent.app import create_app
from slice_agent.models import model_id, scan_models
from test_app import AUTH, PcAgent, make_cfg


def _model(root, folder, name, png=True):
    out = root / folder / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.preview.bin").write_bytes(b"CWPV" + name.encode())
    (out / f"{name}.3mf").write_bytes(b"PK")
    if png:
        (out / f"{name}.png").write_bytes(b"\x89PNG" + name.encode())
    return out


def test_scan_finds_parts_remixes_and_calibration(tmp_path):
    _model(tmp_path, "parts/bracket", "bracket")
    _model(tmp_path, "remix/caulk-gun", "caulk-gun", png=False)
    _model(tmp_path, "calibration", "tolerance-gauge")
    (tmp_path / "parts" / "bracket" / "out" / "notes.bin").write_bytes(b"x")
    (tmp_path / "deep" / "a" / "b" / "out").mkdir(parents=True)
    (tmp_path / "deep" / "a" / "b" / "out" / "too-deep.preview.bin").write_bytes(b"x")
    found = {m.name: m for m in scan_models(tmp_path)}
    assert set(found) == {"bracket", "caulk-gun", "tolerance-gauge"}
    assert found["bracket"].folder == "parts/bracket" and found["bracket"].png is not None
    assert found["caulk-gun"].png is None
    assert found["tolerance-gauge"].folder == "calibration"
    assert found["bracket"].id == model_id("parts/bracket/out/bracket.preview.bin")
    assert len(found["bracket"].id) == 16


def test_scan_of_a_missing_root_is_empty(tmp_path):
    assert scan_models(tmp_path / "nope") == []
    assert scan_models(None) == []


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_scan_skips_a_link_out_of_the_root(tmp_path):
    outside = _model(tmp_path / "elsewhere", "parts/x", "x")
    root = tmp_path / "root"
    (root / "parts" / "x").mkdir(parents=True)
    (root / "parts" / "x" / "out").symlink_to(outside)
    assert scan_models(root) == []


def _client(tmp_path, models_dir):
    cfg = replace(make_cfg(tmp_path), models_dir=models_dir)
    return TestClient(create_app(cfg, pc_agent=PcAgent().client()), raise_server_exceptions=False)


def test_models_routes(tmp_path):
    root = tmp_path / "cad"
    _model(root, "parts/bracket", "bracket")
    client = _client(tmp_path, root)
    listed = client.get("/models", headers=AUTH)
    assert listed.status_code == 200
    (entry,) = listed.json()["models"]
    assert entry["name"] == "bracket" and entry["folder"] == "parts/bracket" and entry["has_png"] is True
    assert entry["preview_bytes"] == len(b"CWPVbracket") and entry["built_at"] > 0
    assert str(root) not in listed.text
    preview = client.get(f"/models/{entry['id']}/preview.bin", headers=AUTH)
    assert preview.status_code == 200 and preview.content == b"CWPVbracket"
    png = client.get(f"/models/{entry['id']}/png", headers=AUTH)
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert client.get("/models/0000000000000000/preview.bin", headers=AUTH).status_code == 404
    assert client.get("/models", headers={}).status_code == 401


def test_no_models_dir_lists_nothing(tmp_path):
    client = _client(tmp_path, None)
    assert client.get("/models", headers=AUTH).json() == {"models": []}
