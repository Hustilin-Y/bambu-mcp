"""The 3D catalog (bambu_mcp.models): server models, PC models synced from slice-agent, job previews."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bambu_mcp.config import Settings
from bambu_mcp.jobs import job_dir
from bambu_mcp.models import Catalog, sync_pc
from bambu_mcp.store.db import Store
from slice_agent.models import model_id

T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def _model(root: Path, folder: str, name: str, png: bool = True) -> None:
    out = root / folder / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.preview.bin").write_bytes(b"CWPV" + name.encode())
    if png:
        (out / f"{name}.png").write_bytes(b"\x89PNG" + name.encode())


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "cad"
    root.mkdir()
    settings = Settings(data_dir=tmp_path / "data", jobs_root_allowed=root)
    store = Store(tmp_path / "bambu.db")
    store.migrate()
    yield root, settings, store
    store.close()


class FakeAgent:
    def __init__(self, models=None, up=True):
        self.models = models or {}  # hex id -> (entry, preview bytes, png bytes or None)
        self.up = up
        self.fetched = []

    async def health(self):
        return self.up

    async def list_models(self):
        return [entry for entry, _, _ in self.models.values()]

    async def fetch_model_file(self, model, kind, dest, max_bytes=8 * 1024 * 1024):
        self.fetched.append((model, kind))
        _, preview, png = self.models[model]
        Path(dest).write_bytes(preview if kind == "preview.bin" else png)


def _pc_entry(hex_id, name, built_at=100.0, size=8, png=True):
    return {"id": hex_id, "name": name, "folder": f"parts/{name}", "built_at": built_at, "preview_bytes": size,
            "has_png": png}


def test_server_models_are_listed_and_served(env):
    root, settings, store = env
    _model(root, "parts/bracket", "bracket")
    _model(root, "calibration", "gauge", png=False)
    catalog = Catalog(settings, store)
    entries = {e["name"]: e for e in catalog.entries()}
    assert set(entries) == {"bracket", "gauge"}
    bracket = entries["bracket"]
    assert bracket["source"] == "server" and bracket["id"] == "s-" + model_id("parts/bracket/out/bracket.preview.bin")
    assert bracket["has_png"] is True and entries["gauge"]["has_png"] is False
    assert catalog.file(bracket["id"], "preview.bin").read_bytes() == b"CWPVbracket"
    assert catalog.file(entries["gauge"]["id"], "png") is None
    assert str(root) not in json.dumps(catalog.entries())


async def test_pc_sync_downloads_skips_unchanged_and_deletes_gone(env):
    root, settings, store = env
    agent = FakeAgent({"a" * 16: (_pc_entry("a" * 16, "lamp"), b"CWPVlamp", b"\x89PNGlamp"),
                       "b" * 16: (_pc_entry("b" * 16, "hook", png=False), b"CWPVhook", None)})
    catalog = Catalog(settings, store)
    assert await sync_pc(catalog, agent) is True
    pc = {e["name"]: e for e in catalog.entries() if e["source"] == "pc"}
    assert set(pc) == {"lamp", "hook"} and pc["lamp"]["synced_at"] > 0
    assert catalog.file("p-" + "a" * 16, "preview.bin").read_bytes() == b"CWPVlamp"
    assert catalog.file("p-" + "a" * 16, "png").read_bytes() == b"\x89PNGlamp"
    assert catalog.file("p-" + "b" * 16, "png") is None
    fetched = len(agent.fetched)

    await sync_pc(catalog, agent)
    assert len(agent.fetched) == fetched  # nothing changed, nothing fetched

    del agent.models["b" * 16]
    agent.models["a" * 16] = (_pc_entry("a" * 16, "lamp", built_at=200.0), b"CWPVlamp2", b"\x89PNGlamp")
    await sync_pc(catalog, agent)
    assert {e["name"] for e in catalog.entries() if e["source"] == "pc"} == {"lamp"}
    assert catalog.file("p-" + "a" * 16, "preview.bin").read_bytes() == b"CWPVlamp2"
    assert not (Path(settings.data_dir) / "models" / "pc" / ("b" * 16)).exists()


async def test_pc_sync_does_nothing_while_the_pc_sleeps(env):
    root, settings, store = env
    catalog = Catalog(settings, store)
    agent = FakeAgent({"a" * 16: (_pc_entry("a" * 16, "lamp", png=False), b"CWPVlamp", None)})
    await sync_pc(catalog, agent)
    agent.up = False
    agent.models.clear()
    assert await sync_pc(catalog, agent) is False
    assert [e["name"] for e in catalog.entries() if e["source"] == "pc"] == ["lamp"]  # the cache stays


async def test_pc_sync_refuses_odd_ids(env):
    root, settings, store = env
    agent = FakeAgent({"../../x": (_pc_entry("../../x", "evil"), b"CWPV", None)})
    catalog = Catalog(settings, store)
    await sync_pc(catalog, agent)
    assert catalog.entries() == [] and agent.fetched == []


def test_ids_never_resolve_outside(env):
    root, settings, store = env
    catalog = Catalog(settings, store)
    for bad in ("p-../../../etc", "s-nothere", "j-abc", "j--1", "x-1", "p-" + "a" * 16):
        assert catalog.file(bad, "preview.bin") is None
    assert catalog.file("s-" + "0" * 16, "secret") is None


def test_a_job_preview_is_listed(env):
    root, settings, store = env
    job_id = store.add_job("bracket", "part", "{}", "a" * 64, T0)
    folder = job_dir(settings, job_id)
    folder.mkdir(parents=True)
    (folder / "preview.bin").write_bytes(b"CWPVjob")
    catalog = Catalog(settings, store)
    (entry,) = [e for e in catalog.entries() if e["source"] == "job"]
    assert entry["id"] == f"j-{job_id}" and entry["name"] == "bracket"
    assert catalog.file(entry["id"], "preview.bin").read_bytes() == b"CWPVjob"
    assert catalog.job_model_id(job_id) == f"j-{job_id}"
    assert catalog.job_model_id(job_id + 1) is None


def test_models_root_defaults_to_the_jobs_root(tmp_path):
    other = tmp_path / "other"
    _model(other, "parts/x", "x")
    settings = Settings(data_dir=tmp_path / "d", jobs_root_allowed=tmp_path / "jobs", models_root=other)
    store = Store(tmp_path / "b.db")
    store.migrate()
    assert [e["name"] for e in Catalog(settings, store).entries()] == ["x"]
    store.close()



async def test_a_failed_list_keeps_the_cache(env):
    """Review fix: the PC falling asleep between /health and /models must not wipe its models."""
    root, settings, store = env
    catalog = Catalog(settings, store)
    agent = FakeAgent({"a" * 16: (_pc_entry("a" * 16, "lamp", png=False), b"CWPVlamp", None)})
    await sync_pc(catalog, agent)

    async def failed():
        return None
    agent.list_models = failed
    assert await sync_pc(catalog, agent) is False
    assert [e["name"] for e in catalog.entries() if e["source"] == "pc"] == ["lamp"]


# -- printable models (design 2026-11-28, 14.4) -----------------------------------------------

SHA = "e" * 64


def test_server_entries_say_whether_a_model_is_printable(env):
    root, settings, store = env
    _model(root, "parts/bracket", "bracket")
    (root / "parts/bracket/out/bracket.print.json").write_text(json.dumps({"file": "bracket.3mf", "file_sha256": SHA}))
    _model(root, "parts/hook", "hook")
    catalog = Catalog(settings, store)
    entries = {e["name"]: e for e in catalog.entries()}
    assert (entries["bracket"]["printable"], entries["bracket"]["file_sha256"]) == (True, SHA)
    assert (entries["hook"]["printable"], entries["hook"]["file_sha256"]) == (False, None)
    found = catalog.resolve(entries["bracket"]["id"])
    assert found["manifest"] == (root / "parts/bracket/out/bracket.print.json").resolve()
    assert found["source"] == "server" and found["name"] == "bracket"
    assert catalog.resolve(entries["hook"]["id"])["manifest"] is None
    assert catalog.resolve("s-" + "0" * 16) is None and catalog.resolve("../x") is None


async def test_pc_entries_keep_printable_and_a_valid_sha(env):
    root, settings, store = env
    agent = FakeAgent({
        "a" * 16: ({**_pc_entry("a" * 16, "lamp"), "printable": True, "file_sha256": SHA}, b"CWPVlamp", b"\x89PNG"),
        "b" * 16: ({**_pc_entry("b" * 16, "hook"), "printable": True, "file_sha256": "nope"}, b"CWPVhook", b"\x89PNG"),
        "c" * 16: (_pc_entry("c" * 16, "old-agent"), b"CWPVold", b"\x89PNG"),
    })
    catalog = Catalog(settings, store)
    await sync_pc(catalog, agent)
    pc = {e["name"]: e for e in catalog.entries() if e["source"] == "pc"}
    assert (pc["lamp"]["printable"], pc["lamp"]["file_sha256"]) == (True, SHA)
    assert (pc["hook"]["printable"], pc["hook"]["file_sha256"]) == (True, None)
    assert (pc["old-agent"]["printable"], pc["old-agent"]["file_sha256"]) == (False, None)
    found = catalog.resolve("p-" + "a" * 16)
    assert found["source"] == "pc" and found["file_sha256"] == SHA and found["manifest"] is None
    # A build on the PC makes a model printable without changing its preview: the next sync says so.
    agent.models["c" * 16] = ({**_pc_entry("c" * 16, "old-agent"), "printable": True, "file_sha256": SHA},
                              b"CWPVold", b"\x89PNG")
    await sync_pc(catalog, agent)
    assert catalog.resolve("p-" + "c" * 16)["printable"] is True


async def test_entries_say_what_a_derived_preview_is(env):
    """A piece, assembly, name list or probe preview is marked, so the tab offers no build for it."""
    root, settings, store = env
    _model(root, "parts/drawer", "drawer")
    _model(root, "parts/drawer", "drawer-a")
    _model(root, "parts/drawer", "drawer.assembly")
    agent = FakeAgent({
        "a" * 16: ({**_pc_entry("a" * 16, "tag-names"), "derived": "names"}, b"CWPVt", b"PNG"),
        "b" * 16: ({**_pc_entry("b" * 16, "odd"), "derived": ["piece"]}, b"CWPVo", b"PNG"),
        "c" * 16: ({**_pc_entry("c" * 16, "new-kind"), "derived": "something"}, b"CWPVn", b"PNG"),
        "d" * 16: (_pc_entry("d" * 16, "old-agent"), b"CWPVd", b"PNG"),
    })
    catalog = Catalog(settings, store)
    await sync_pc(catalog, agent)
    found = {e["name"]: e["derived"] for e in catalog.entries()}
    assert found == {"drawer": None, "drawer-a": "piece", "drawer.assembly": "assembly", "tag-names": "names",
                     "odd": None, "new-kind": None, "old-agent": None}


def test_job_entries_are_not_printable(env):
    root, settings, store = env
    job_id = store.add_job("bracket", "part", "{}", "a" * 64, T0)
    folder = job_dir(settings, job_id)
    folder.mkdir(parents=True)
    (folder / "preview.bin").write_bytes(b"CWPV")
    (entry,) = Catalog(settings, store).entries()
    assert entry["printable"] is False and entry["file_sha256"] is None
