"""slice-agent's Windows branches without Studio: a file another process holds open, the kill path
through taskkill, case-insensitive names.

The simulated tests run everywhere. The ones marked ``windows_only`` hold a real handle or use the
real file system's case rules, and run in the CI job on ``windows-latest`` (and on the owner's PC).
"""

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from slice_agent import app as app_mod
from slice_agent import runner, studio_presets

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling test modules' helpers
from test_app import AUTH, LAYERED, FakeSlicer, files, harness  # noqa: E402
from test_app import make_cfg as app_cfg  # noqa: E402
from test_runner import go, isolated  # noqa: E402
from test_studio_presets import NAME, PETG, user_dir  # noqa: E402
from test_studio_presets import make_cfg as presets_cfg  # noqa: E402

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows file semantics")

TOOLPATH = "example-bracket-7-p1.toolpath.bin"
SLICED = "part-j1-p1.gcode.3mf"
IN_USE = "The process cannot access the file because it is being used by another process"


# ---- a file held open by another process


def test_an_old_toolpath_held_open_never_fails_the_reslice(tmp_path):
    """On Windows the held file cannot be removed: the slice goes on, and the next GET builds anew."""
    cfg, _slicer, _pc, client = harness(tmp_path, slicer=FakeSlicer(gcode=LAYERED))
    assert client.post("/slice", files=files(), headers=AUTH).status_code == 200
    assert client.get(f"/toolpaths/{TOOLPATH}", headers=AUTH).status_code == 200
    path = cfg.sliced_dir / TOOLPATH
    path.write_bytes(b"CWTPold")
    os.utime(path, (1, 1))
    with path.open("rb"):  # the service or a viewer still reading it
        r = client.post("/slice", files=files(), headers=AUTH)
    assert r.status_code == 200, r.text
    r = client.get(f"/toolpaths/{TOOLPATH}", headers=AUTH)
    assert r.status_code == 200 and r.content != b"CWTPold" and r.content[:4] == b"CWTP"


def test_the_toolpath_answer_leaves_no_handle_open(tmp_path):
    """A handle left open would block the next slice's unlink on Windows."""
    cfg, _slicer, _pc, client = harness(tmp_path, slicer=FakeSlicer(gcode=LAYERED))
    client.post("/slice", files=files(), headers=AUTH)
    assert client.get(f"/toolpaths/{TOOLPATH}", headers=AUTH).status_code == 200
    path = cfg.sliced_dir / TOOLPATH
    os.replace(path, path.with_name("moved.bin"))
    path.with_name("moved.bin").unlink()


def _held_sliced(tmp_path):
    cfg, fake = isolated(
        tmp_path, result={"return_code": 0, "error_string": "success"}, files=(SLICED, "plate_1.gcode"),
    )
    final = cfg.sliced_dir / SLICED
    final.parent.mkdir(parents=True)
    final.write_bytes(b"old slice")
    return cfg, fake, final


def _hold(monkeypatch, final: Path, times: int | None) -> list[int]:
    """Path.replace onto ``final`` fails as on Windows while another process has it open: ``times``
    times, or always (None). Returns the attempt counter."""
    real = Path.replace
    attempts = [0]

    def held(self, target):
        if Path(target) == final:
            attempts[0] += 1
            if times is None or attempts[0] <= times:
                raise PermissionError(13, IN_USE, str(target))
        return real(self, target)

    monkeypatch.setattr(Path, "replace", held)
    monkeypatch.setattr(runner, "REPLACE_POLL_S", 0.01)
    return attempts


def test_a_reslice_waits_for_a_sliced_file_released_soon(tmp_path, monkeypatch):
    """A download of the earlier slice ends in a moment: the replace is tried again, the slice succeeds."""
    cfg, fake, final = _held_sliced(tmp_path)
    attempts = _hold(monkeypatch, final, times=2)
    run, out = go(cfg, fake)
    assert run.return_code == 0 and out == final and final.read_bytes() == b"zip"
    assert attempts[0] == 3
    assert [p.name for p in cfg.sliced_dir.iterdir()] == [SLICED]


def test_a_reslice_over_a_sliced_file_held_too_long_is_busy_and_keeps_the_old_file(tmp_path, monkeypatch):
    """Still held after REPLACE_WAIT_S: SlicedFileBusy (the app answers 409 busy, which bambu-service
    retries once), the earlier file stays whole, no work dir is left behind."""
    cfg, fake, final = _held_sliced(tmp_path)
    _hold(monkeypatch, final, times=None)
    monkeypatch.setattr(runner, "REPLACE_WAIT_S", 0.05)
    with pytest.raises(runner.SlicedFileBusy):
        go(cfg, fake)
    assert final.read_bytes() == b"old slice"
    assert [p.name for p in cfg.sliced_dir.iterdir()] == [SLICED]


def test_another_replace_error_is_not_waited_for(tmp_path, monkeypatch):
    cfg, fake, final = _held_sliced(tmp_path)

    def broken(self, target):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", broken)
    with pytest.raises(OSError) as info:
        go(cfg, fake)
    assert not isinstance(info.value, (PermissionError, runner.SlicedFileBusy))
    assert final.read_bytes() == b"old slice"


def test_a_busy_sliced_file_is_a_409_not_a_500(tmp_path):
    def held(cfg, **kw):
        raise runner.SlicedFileBusy("C:\\Users\\me\\sliced\\x.gcode.3mf")

    _cfg, _slicer, _pc, client = harness(tmp_path, slicer=held)
    r = client.post("/slice", files=files(), headers=AUTH)
    assert r.status_code == 409
    assert r.json() == {"error": "busy", "what": "sliced_file",
                        "detail": "the previous sliced file is being downloaded"}
    assert "Users" not in r.text


@windows_only
def test_a_reslice_waits_for_a_real_handle_released_soon(tmp_path, monkeypatch):
    cfg, fake, final = _held_sliced(tmp_path)
    monkeypatch.setattr(runner, "REPLACE_POLL_S", 0.05)
    handle = final.open("rb")
    timer = threading.Timer(0.3, handle.close)
    timer.start()
    try:
        run, out = go(cfg, fake)
    finally:
        timer.join()
        handle.close()
    assert out == final and final.read_bytes() == b"zip"


@windows_only
def test_a_reslice_over_a_real_handle_held_too_long_is_busy(tmp_path, monkeypatch):
    cfg, fake, final = _held_sliced(tmp_path)
    monkeypatch.setattr(runner, "REPLACE_WAIT_S", 0.2)
    monkeypatch.setattr(runner, "REPLACE_POLL_S", 0.05)
    with final.open("rb"), pytest.raises(runner.SlicedFileBusy):
        go(cfg, fake)
    assert final.read_bytes() == b"old slice"
    assert [p.name for p in cfg.sliced_dir.iterdir()] == [SLICED]


# ---- taskkill through runner.kill_tree


class Proc:
    pid = 4242

    def __init__(self) -> None:
        self.killed = False

    def kill(self) -> None:
        self.killed = True


@pytest.mark.parametrize("error", [FileNotFoundError(2, "taskkill.exe"), subprocess.TimeoutExpired("taskkill", 10)])
def test_kill_tree_falls_back_to_the_direct_child_when_taskkill_fails(monkeypatch, error):
    monkeypatch.setattr(runner.sys, "platform", "win32")
    monkeypatch.setenv("SystemRoot", r"C:\Windows")

    def run(argv, **kw):
        raise error

    monkeypatch.setattr(runner.subprocess, "run", run)
    proc = Proc()
    runner.kill_tree(proc)
    assert proc.killed


def test_kill_tree_never_uses_process_groups_on_windows(monkeypatch):
    """os.killpg does not exist on Windows: the win32 branch must not reach it."""
    monkeypatch.setattr(runner.sys, "platform", "win32")
    monkeypatch.setattr(runner.subprocess, "run", lambda argv, **kw: None)
    monkeypatch.delattr(runner.os, "killpg", raising=False)
    proc = Proc()
    runner.kill_tree(proc)
    assert proc.killed


# ---- case-insensitive paths


@pytest.mark.parametrize(("platform", "redacted"), [("win32", True), ("linux", False)])
def test_redaction_ignores_case_on_windows_by_default(tmp_path, monkeypatch, platform, redacted):
    """Studio may print C:\\USERS\\... for C:\\Users\\...: the same path on Windows only."""
    monkeypatch.setattr(app_mod.sys, "platform", platform)
    cfg = app_cfg(tmp_path)
    redact = app_mod.Redactor(cfg, home=tmp_path / "home")
    text = f"loading {str(cfg.profiles_dir).upper()}{os.sep}p.json"
    assert (redact(text) == f"loading <profiles>{os.sep}p.json") is redacted


@windows_only
def test_export_in_another_case_replaces_its_own_preset(tmp_path):
    """On Windows the new name's file is the old one: replaced, one file, the new spelling."""
    cfg = presets_cfg(tmp_path)
    folder = user_dir(cfg, "111")
    folder.mkdir(parents=True)
    studio_presets.export(cfg, NAME, PETG, {})
    other = NAME.replace("black", "BLACK")
    studio_presets.export(cfg, other, PETG, {})
    (only,) = folder.glob("*.json")
    assert only.name == f"{other}.json"
    assert '"name": "' + other + '"' in only.read_text(encoding="utf-8")
