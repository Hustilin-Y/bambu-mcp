"""bambu_mcp.contract, the check CI runs on manifests cad-workshop has just built (contract.yml)."""

import json
from pathlib import Path

from roles_fixtures import part

from bambu_mcp import contract


def _sample(tmp_path: Path, name: str = "box", **changes) -> Path:
    """A part written as cad-workshop writes it: manifest, 3MF and role map in one out folder."""
    out = tmp_path / name
    out.mkdir(parents=True)
    _path, sidecar, manifest = part(out)
    (out / "box.roles.json").write_bytes(sidecar)
    path = out / "box.print.json"
    path.write_text(json.dumps({**manifest, "roles": "box.roles.json", **changes}), encoding="utf-8")
    return path


def test_a_sound_manifest_passes(tmp_path, capsys):
    _sample(tmp_path)
    assert contract.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "OK   box.print.json: part, 1 plate(s)" in out and "role map" in out
    assert "1 of 1 manifests pass" in out


def test_a_manifest_the_intake_refuses_fails(tmp_path, capsys):
    _sample(tmp_path, "ok")
    _sample(tmp_path, "bad", print_ready=False)
    assert contract.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "FAIL box.print.json: refused at intake: manifest is not print_ready" in out
    assert "1 of 2 manifests pass" in out


def test_a_failed_model_fails(tmp_path, capsys):
    path = _sample(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["checks"]["failed"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    assert contract.main([str(path)]) == 1
    assert "failed its checks in cad-workshop" in capsys.readouterr().out


def test_a_3mf_changed_after_the_build_fails(tmp_path, capsys):
    path = _sample(tmp_path)
    (path.parent / "box.3mf").write_bytes(b"PK\x03\x04 another build")
    assert contract.main([str(path)]) == 1
    assert "does not match the manifest sha256" in capsys.readouterr().out


def test_a_role_map_the_intake_would_drop_fails(tmp_path, capsys):
    # the intake keeps such a job as a plain one and only notes it: for the seam that is a break
    path = _sample(tmp_path)
    (path.parent / "box.roles.json").write_text("{}", encoding="utf-8")
    assert contract.main([str(path)]) == 1
    assert "FAIL box.print.json: role map box.roles.json not kept" in capsys.readouterr().out


def test_a_preview_the_intake_would_not_keep_fails(tmp_path, capsys, monkeypatch):
    path = _sample(tmp_path)
    (path.parent / "box.preview.bin").write_bytes(b"preview")
    monkeypatch.setattr("bambu_mcp.jobs._keep_preview", lambda *a: None)
    assert contract.main([str(path)]) == 1
    assert "preview box.preview.bin not kept" in capsys.readouterr().out


def test_nothing_to_check_is_an_error(tmp_path, capsys):
    assert contract.main([str(tmp_path)]) == 2
    assert "no *.print.json" in capsys.readouterr().err
