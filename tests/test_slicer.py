import asyncio
import hashlib
import json
import math
import zipfile
from pathlib import Path

import httpx
import pytest

from bambu_mcp.names import slug
from bambu_mcp.slicer import (
    MAX_JSON_BYTES,
    MAX_PNG_BYTES,
    FetchError,
    GatewayWaker,
    SliceClient,
    SliceOutcome,
    SliceRequest,
    WakeError,
)
from slice_agent.app import create_app
from slice_agent.config import AgentConfig
from slice_agent.profiles import base_file
from slice_agent.runner import SliceRun

GATEWAY = "http://192.0.2.10:8780"
GATEWAY_KEY = "gateway-secret-key"
AGENT = "http://192.0.2.20:11436"
TOKEN = "slice-secret-token"
PNG = b"\x89PNG\r\n\x1a\nplate"
UPLOAD = b"PK\x03\x04" + b"model-bytes" * 10


# -- names.slug ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("lamp-arm", "lamp-arm"),
        ("Lamp Arm v2", "lamp-arm-v2"),
        ("  odd__name..here  ", "odd-name-here"),
        ("a" * 60, "a" * 40),
        ("x" * 39 + " y", "x" * 39),  # cut at 40, then trimmed again
        ("...", "job"),
        ("___", "job"),
        ("CON", "con-job"),  # a reserved Windows name alone is refused by the slice-agent
        ("com1", "com1-job"),
        ("console", "console"),
    ],
)
def test_slug(name, expected):
    assert slug(name) == expected


# -- GatewayWaker -------------------------------------------------------------------


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Gateway:
    def __init__(self, status: int = 202) -> None:
        self.status = status
        self.requests: list[tuple[str, str, str | None]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path, request.headers.get("authorization")))
        if self.status == 0:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(self.status, json={"ok": True})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def probe(answers: list[bool]):
    calls: list[int] = []

    async def ready() -> bool:
        calls.append(1)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    return ready, calls


async def test_wake_polls_until_ready():
    gw, t = Gateway(), FakeTime()
    ready, calls = probe([False, False, False, True])
    async with gw.client() as http:
        waker = GatewayWaker(GATEWAY, GATEWAY_KEY, http, ready=ready, clock=t.clock, sleep=t.sleep)
        assert await waker.wake_and_wait() is True
    assert gw.requests == [("POST", "/wake", f"Bearer {GATEWAY_KEY}")]
    assert len(calls) == 4  # once before /wake, then every 5 s
    assert t.sleeps == [5.0, 5.0, 5.0]


async def test_wake_skips_the_gateway_when_already_ready():
    gw, t = Gateway(), FakeTime()
    ready, _ = probe([True])
    async with gw.client() as http:
        waker = GatewayWaker(GATEWAY, GATEWAY_KEY, http, ready=ready, clock=t.clock, sleep=t.sleep)
        assert await waker.wake_and_wait() is True
    assert gw.requests == [] and t.sleeps == []


async def test_wake_timeout_returns_false():
    gw, t = Gateway(), FakeTime()
    ready, calls = probe([False])
    async with gw.client() as http:
        waker = GatewayWaker(GATEWAY, GATEWAY_KEY, http, ready=ready, clock=t.clock, sleep=t.sleep)
        assert await waker.wake_and_wait(budget_s=120) is False
    assert sum(t.sleeps) == pytest.approx(120)
    assert len(calls) == 1 + 24
    assert len(gw.requests) == 1  # /wake is posted once, never again


@pytest.mark.parametrize(
    ("status", "kind", "error"),
    [
        (401, "refused", "the gateway refused the wake request (HTTP 401)"),
        (500, "refused", "the gateway refused the wake request (HTTP 500)"),
        (0, "unreachable", "the gateway did not answer the wake request (ConnectError)"),
    ],
)
async def test_wake_refused_or_unreachable_gateway_raises_at_once(status, kind, error, caplog):
    gw, t = Gateway(status), FakeTime()
    ready, calls = probe([False])
    async with gw.client() as http:
        waker = GatewayWaker(GATEWAY, GATEWAY_KEY, http, ready=ready, clock=t.clock, sleep=t.sleep)
        with pytest.raises(WakeError) as exc:
            await waker.wake_and_wait()
    assert exc.value.kind == kind and str(exc.value) == error
    assert t.sleeps == [] and len(calls) == 1
    assert GATEWAY_KEY not in caplog.text and GATEWAY_KEY not in str(exc.value)


async def test_wake_without_gateway_only_probes():
    t = FakeTime()
    ready, calls = probe([False])
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as http:
        waker = GatewayWaker(None, None, http, ready=ready, clock=t.clock, sleep=t.sleep)
        with pytest.raises(WakeError) as exc:
            await waker.wake_and_wait()
    assert exc.value.kind == "not_configured"
    assert len(calls) == 1 and t.sleeps == []


# -- SliceClient against the real slice-agent app -------------------------------------


def make_cfg(tmp_path: Path) -> AgentConfig:
    cfg = AgentConfig(
        studio_exe=Path("C:/BS/bambu-studio.exe"),
        studio_data=tmp_path / "data",
        studio_resources=tmp_path / "res",
        profiles_dir=tmp_path / "profiles",
        sliced_dir=tmp_path / "sliced",
        slice_token=TOKEN,
    )
    cfg.profiles_dir.mkdir(parents=True, exist_ok=True)
    for name in cfg.filaments:  # as `slice-agent flatten` leaves them: no Studio presets needed
        base_file(cfg, name).write_text(json.dumps({"inherits": name}), encoding="utf-8")
    return cfg


def write_sliced(path: Path, plates=(1,)) -> Path:
    """A minimal synthetic .gcode.3mf (ruling R1: never a real sliced file)."""
    info = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>", "<header>",
            '<header_item key="X-BBL-Client-Version" value="02.08.02.61"/>', "</header>"]
    for i in plates:
        info += [f'<plate><metadata key="index" value="{i}"/><metadata key="prediction" value="{600 * i}"/>',
                 f'<filament id="1" type="PETG" used_g="{1.5 * i}"/></plate>']
    info.append("</config>")
    settings = {"printable_area": ["0x0", "256x0", "256x256", "0x256"], "printer_model": "Bambu Lab P2S",
                "nozzle_diameter": ["0.4"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Metadata/slice_info.config", "\n".join(info))
        z.writestr("Metadata/project_settings.config", json.dumps(settings))
        for i in plates:
            z.writestr(f"Metadata/plate_{i}.gcode", "G1 X0\n")
            z.writestr(f"Metadata/plate_{i}.png", PNG + bytes([i]))
    return path


class FakeStudio:
    def __init__(self, plates=(1,)) -> None:
        self.plates = plates
        self.calls: list[dict] = []

    def __call__(self, cfg, *, out_name, input_3mf, **kw):
        self.calls.append({"out_name": out_name, "upload": input_3mf.read_bytes(), **kw})
        return SliceRun(0, "success"), write_sliced(cfg.sliced_dir / f"{out_name}.gcode.3mf", self.plates)


def no_pc_agent() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))


def request(**changes) -> SliceRequest:
    data = dict(
        job_id=7, name="lamp-arm", kit=False, plates=(1,), nozzle="0.4", process_set="standard",
        filament="Generic PETG @BBL P2S", plate_type="Textured PEI Plate",
        overrides={"wall_loops": 4, "sparse_infill_density": 25, "enable_support": False},
    )
    data.update(changes)
    return SliceRequest(**data)


async def test_slice_client_against_the_agent(tmp_path):
    studio = FakeStudio()
    cfg = make_cfg(tmp_path)
    app = create_app(cfg, slicer=studio, pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        assert await client.health() is True
        outcome = await client.slice(request(), UPLOAD)
        sliced = (cfg.sliced_dir / "lamp-arm-7-p1.gcode.3mf").read_bytes()
        assert outcome == SliceOutcome(
            "ok",
            file="lamp-arm-7-p1.gcode.3mf",
            plates=({"index": 1, "minutes": 10.0, "grams": {"1": 1.5}},),  # keyed by filament id
            slicer_version="02.08.02.61",
            sha256=hashlib.sha256(sliced).hexdigest(),
            toolpath="lamp-arm-7-p1.toolpath.bin",  # named always, built when fetched
            lint={"1": {"layers": 0, "slowed_layers": 0, "over_flow_moves": 0, "outer_wall_mm_s": None,
                        "flow_limit_mm3_s": None, "max_flow_mm3_s": None, "slowed_ranges_mm": [],
                        "cooling_layers": 0, "layer_time_s": None}},  # the nulls stay
        )
        assert await client.fetch_png(outcome.file, 1) == PNG + b"\x01"
        assert await client.fetch_png(outcome.file, 2) is None
        dest = tmp_path / "cache" / outcome.file
        dest.parent.mkdir()
        assert await client.fetch_file(outcome.file, dest) == outcome.sha256
        assert dest.read_bytes() == sliced
    call = studio.calls[0]
    assert call["out_name"] == "lamp-arm-7-p1" and call["upload"] == UPLOAD
    assert call["nozzle"] == "0.4" and call["process_set"] == "standard"
    assert call["filament"] == "Generic PETG @BBL P2S" and call["plate_type"] == "Textured PEI Plate"
    assert call["kit"] is False
    assert call["overrides"].values == {"wall_loops": 4, "sparse_infill_density": 25, "enable_support": False}


async def test_slice_client_kit_names_the_kit_file(tmp_path):
    app = create_app(make_cfg(tmp_path), slicer=FakeStudio(plates=(1, 2)), pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        outcome = await SliceClient(AGENT, TOKEN, http).slice(request(kit=True, plates=(1, 2)), UPLOAD)
    assert outcome.status == "ok" and outcome.file == "lamp-arm-7-kit.gcode.3mf"
    assert [p["index"] for p in outcome.plates] == [1, 2]


async def test_slice_client_422_from_the_agent_is_a_failure_with_detail(tmp_path):
    app = create_app(make_cfg(tmp_path), slicer=FakeStudio(), pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        outcome = await SliceClient(AGENT, TOKEN, http).slice(request(filament="Unknown PLA"), UPLOAD)
    assert outcome.status == "failed"
    assert outcome.detail == "unknown filament: 'Unknown PLA'"


# -- SliceClient answers, MockTransport ------------------------------------------------


class Agent:
    def __init__(self, response: httpx.Response | Exception) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def client(self) -> SliceClient:
        return SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


OK_BODY = {
    "file": "lamp-arm-7-p1.gcode.3mf",
    "plates": [{"index": 1, "minutes": 100.5, "grams": {"PETG": 14.25}}],
    "slicer_version": "02.08.02.61",
}


async def test_slice_sends_bearer_and_multipart():
    agent = Agent(httpx.Response(200, json=OK_BODY))
    outcome = await agent.client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.plates[0]["minutes"] == 100.5
    req = agent.requests[0]
    assert req.method == "POST" and str(req.url) == f"{AGENT}/slice"
    assert req.headers["authorization"] == f"Bearer {TOKEN}"
    assert req.headers["content-type"].startswith("multipart/form-data")
    assert b'name="job"' in req.content and b'name="file"' in req.content


@pytest.mark.parametrize(
    ("response", "status", "detail"),
    [
        (httpx.Response(409, json={"error": "busy"}), "busy", ""),
        (httpx.Response(409, json={"error": "busy", "what": "sliced_file", "detail": "x"}), "busy", "sliced_file"),
        (httpx.Response(409, text=""), "busy", ""),
        (httpx.Response(422, json={"error": "bad_request", "detail": "plates must be [1]"}), "failed",
         "plates must be [1]"),
        (httpx.Response(500, json={"error": "slice_failed", "detail": "plate 2 is not in the sliced file",
                                   "log_tail": "x"}), "failed", "plate 2 is not in the sliced file"),
        (httpx.Response(500, text="<html>oops</html>"), "failed", "slice-agent answered HTTP 500"),
        (httpx.Response(401, json={"error": "unauthorized"}), "failed", "slice-agent refused the token"),
        (httpx.Response(404, json={"error": "nope"}), "failed", "slice-agent answered HTTP 404"),
        (httpx.ConnectError("refused"), "unreachable", "ConnectError"),
        (httpx.ReadTimeout("slow"), "unreachable", "ReadTimeout"),
    ],
)
async def test_slice_answers(response, status, detail):
    outcome = await Agent(response).client().slice(request(), UPLOAD)
    assert outcome.status == status
    assert outcome.detail == detail
    assert TOKEN not in outcome.detail


@pytest.mark.parametrize(
    ("raw", "detail"),
    [
        (r"cannot open C:\Users\owner\AppData\Local\bambu-mcp\profiles\x.json", "cannot open <path>"),
        ("missing D:/work/x.3mf", "missing <path>"),
        (r"log at <sliced>\.work-lamp-arm-7-p1\log.txt", "log at <sliced><path>"),
        ("see /home/owner/studio.log, then retry", "see <path>, then retry"),
        ("bad file profiles/process-standard.json", "bad file <path>"),
        (r"\\pc\share\sliced", "<path>"),
        ("<profiles> missing, support_type tree(auto), 25%", "<profiles> missing, support_type tree(auto), 25%"),
        ("plates must be [1], not /2", "plates must be [1], not /2"),
    ],
)
async def test_slice_failure_detail_hides_paths(raw, detail):
    agent = Agent(httpx.Response(500, json={"error": "slice_failed", "detail": raw}))
    outcome = await agent.client().slice(request(), UPLOAD)
    assert outcome.detail == detail


async def test_slice_failure_detail_is_capped():
    agent = Agent(httpx.Response(500, json={"error": "slice_failed", "detail": "x" * 500}))
    outcome = await agent.client().slice(request(), UPLOAD)
    assert outcome.status == "failed" and len(outcome.detail) <= 200


@pytest.mark.parametrize(
    "body",
    [
        [],
        {**OK_BODY, "file": "other-7-p1.gcode.3mf"},  # not the file this job asked for
        {**OK_BODY, "file": "../lamp-arm-7-p1.gcode.3mf"},
        {**OK_BODY, "plates": []},
        {**OK_BODY, "plates": [{"index": 2, "minutes": 1, "grams": {}}]},  # a part is plate 1
        {**OK_BODY, "plates": [{"index": 1, "minutes": "long", "grams": {}}]},
        {**OK_BODY, "plates": [{"index": 1, "minutes": -1, "grams": {}}]},
        {**OK_BODY, "plates": [{"index": 1, "minutes": 1, "grams": {"PETG": "a lot"}}]},
        {**OK_BODY, "plates": [{"index": 1, "minutes": 1, "grams": []}]},
        {**OK_BODY, "sha256": "not-a-hash"},
        {**OK_BODY, "sha256": "A" * 64},  # the agent sends lower-case hex
        {**OK_BODY, "sha256": 12},
    ],
)
async def test_slice_unexpected_ok_body_is_a_failure(body):
    outcome = await Agent(httpx.Response(200, json=body)).client().slice(request(), UPLOAD)
    assert outcome.status == "failed"
    assert outcome.detail == "slice-agent answered with an unexpected result"


async def test_ok_body_carries_the_sha256_and_an_older_agent_none():
    sha = "ab" * 32
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "sha256": sha})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.sha256 == sha
    # An agent from before phase 3 sends no sha256: the slice is fine, the print asks for a re-slice.
    outcome = await Agent(httpx.Response(200, json=OK_BODY)).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.sha256 is None


async def test_health_false_when_unreachable_or_not_ok():
    for response in (httpx.ConnectError("down"), httpx.Response(200, json={"ok": False}),
                     httpx.Response(503), httpx.Response(200, text="not json")):
        assert await Agent(response).client().health() is False


async def test_fetch_png():
    agent = Agent(httpx.Response(200, content=PNG, headers={"content-type": "image/png"}))
    client = agent.client()
    assert await client.fetch_png("lamp-arm-7-p1.gcode.3mf", 1) == PNG
    req = agent.requests[0]
    assert str(req.url) == f"{AGENT}/sliced/lamp-arm-7-p1.gcode.3mf/plate/1.png"
    assert req.headers["authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    "response",
    [httpx.Response(404), httpx.Response(200, content=b"not a png"), httpx.ConnectError("down")],
)
async def test_fetch_png_missing_is_none(response):
    assert await Agent(response).client().fetch_png("lamp-arm-7-p1.gcode.3mf", 1) is None


@pytest.mark.parametrize("name", ["../secret.gcode.3mf", "a/b.gcode.3mf", "lamp-arm.3mf", ""])
async def test_fetch_png_refuses_odd_names_without_a_request(name):
    agent = Agent(httpx.Response(200, content=PNG))
    assert await agent.client().fetch_png(name, 1) is None
    assert agent.requests == []


# -- response size caps --------------------------------------------------------------


async def test_oversized_ok_body_is_a_clean_failure():
    body = {**OK_BODY, "padding": "x" * MAX_JSON_BYTES}
    outcome = await Agent(httpx.Response(200, json=body)).client().slice(request(), UPLOAD)
    assert outcome == SliceOutcome("failed", detail="slice-agent answered with an oversized body")


async def test_oversized_error_body_is_a_clean_failure():
    body = {"error": "slice_failed", "detail": "x" * (MAX_JSON_BYTES + 1)}
    outcome = await Agent(httpx.Response(500, json=body)).client().slice(request(), UPLOAD)
    assert outcome == SliceOutcome("failed", detail="slice-agent answered with an oversized body")


async def test_oversized_health_body_is_not_healthy():
    body = {"ok": True, "padding": "x" * MAX_JSON_BYTES}
    assert await Agent(httpx.Response(200, json=body)).client().health() is False


async def test_streamed_body_over_the_cap_is_cut_off():
    chunks_read = []

    async def stream():
        for _ in range(100):
            chunks_read.append(1)
            yield b"x" * (64 * 1024)

    agent = Agent(httpx.Response(200, content=stream()))
    outcome = await agent.client().slice(request(), UPLOAD)
    assert outcome.detail == "slice-agent answered with an oversized body"
    assert len(chunks_read) < 100  # stopped reading at the cap


def _endless(status: int, chunks_read: list) -> httpx.Response:
    """A JSON-looking answer of 100 chunks of 64 KB: far over every JSON cap."""

    async def stream():
        yield b'{"padding": "'
        for _ in range(100):
            chunks_read.append(1)
            yield b"x" * (64 * 1024)

    return httpx.Response(status, content=stream())


async def _call(client: SliceClient, method: str):
    if method == "list_models":
        return await client.list_models()
    if method == "export_preset":
        return await client.export_preset("BMCP x", "Generic PETG @BBL P2S", {})
    if method == "start_build":
        return await client.start_build("0" * 16)
    if method == "start_calibration_build":
        return await client.start_calibration_build({"test": "temp_tower"})
    return await client.build_status("0" * 16)


@pytest.mark.parametrize("method, status", [
    ("list_models", 200), ("export_preset", 200), ("export_preset", 409), ("start_build", 202),
    ("start_build", 409), ("start_calibration_build", 202), ("build_status", 200),
])
async def test_json_answers_over_the_cap_are_refused_unread(method, status):
    """Every JSON answer is read streamed up to its cap: an oversized one is cut off, never held whole."""
    chunks_read: list = []
    agent = Agent(_endless(status, chunks_read))
    try:
        result = await _call(agent.client(), method)
    except FetchError:
        result = "refused"
    assert result in (None, "refused")
    assert len(chunks_read) < 100  # stopped reading at the cap


async def test_png_over_the_cap_is_none():
    big = PNG + b"\0" * MAX_PNG_BYTES
    agent = Agent(httpx.Response(200, content=big, headers={"content-type": "image/png"}))
    assert await agent.client().fetch_png("lamp-arm-7-p1.gcode.3mf", 1) is None
    exact = PNG + b"\0" * (MAX_PNG_BYTES - len(PNG))
    agent = Agent(httpx.Response(200, content=exact, headers={"content-type": "image/png"}))
    assert await agent.client().fetch_png("lamp-arm-7-p1.gcode.3mf", 1) == exact


# -- fetch_file ----------------------------------------------------------------------


async def test_fetch_file_streams_and_caps(tmp_path):
    chunk = b"z" * (64 * 1024)
    chunks_read = []

    def streamed(count: int):
        async def stream():
            for _ in range(count):
                chunks_read.append(1)
                yield chunk
        return stream()

    agent = Agent(httpx.Response(200, content=streamed(4)))
    dest = tmp_path / "lamp-arm-7-p1.gcode.3mf"
    sha = await agent.client().fetch_file("lamp-arm-7-p1.gcode.3mf", dest)
    assert sha == hashlib.sha256(chunk * 4).hexdigest()
    assert dest.read_bytes() == chunk * 4
    req = agent.requests[0]
    assert str(req.url) == f"{AGENT}/sliced/lamp-arm-7-p1.gcode.3mf"
    assert req.headers["authorization"] == f"Bearer {TOKEN}"

    chunks_read.clear()
    over = tmp_path / "over.gcode.3mf"
    agent = Agent(httpx.Response(200, content=streamed(100)))
    with pytest.raises(FetchError, match="over"):
        await agent.client().fetch_file("lamp-arm-7-p1.gcode.3mf", over, max_bytes=3 * len(chunk))
    assert len(chunks_read) < 100  # stopped reading at the cap, never the whole body
    assert not over.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == [dest.name]  # no partial file left

    exact = tmp_path / "exact.gcode.3mf"
    agent = Agent(httpx.Response(200, content=streamed(3)))
    await agent.client().fetch_file("lamp-arm-7-p1.gcode.3mf", exact, max_bytes=3 * len(chunk))
    assert exact.stat().st_size == 3 * len(chunk)


async def test_two_fetches_of_one_file_use_their_own_part_files(tmp_path):
    """Two prepares of one job may fetch at once: neither may write into the other's file."""

    def body(byte: bytes):
        async def stream():
            for _ in range(4):
                await asyncio.sleep(0)  # let the other fetch write in between
                yield byte * 1024
        return stream()

    def handler(req: httpx.Request) -> httpx.Response:
        handler.count += 1
        return httpx.Response(200, content=body(b"a" if handler.count == 1 else b"b"))

    handler.count = 0
    client = SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    dest = tmp_path / "lamp-arm-7-p1.gcode.3mf"
    shas = await asyncio.gather(
        client.fetch_file("lamp-arm-7-p1.gcode.3mf", dest), client.fetch_file("lamp-arm-7-p1.gcode.3mf", dest)
    )
    assert sorted(shas) == sorted(hashlib.sha256(b * 4096).hexdigest() for b in (b"a", b"b"))
    assert hashlib.sha256(dest.read_bytes()).hexdigest() in shas  # whole, one of the two
    assert sorted(p.name for p in tmp_path.iterdir()) == [dest.name]


async def test_fetch_file_declared_length_over_the_cap_reads_nothing(tmp_path):
    agent = Agent(httpx.Response(200, content=b"x" * 100))
    with pytest.raises(FetchError, match="over"):
        await agent.client().fetch_file("lamp-arm-7-p1.gcode.3mf", tmp_path / "f.gcode.3mf", max_bytes=99)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "response",
    [httpx.Response(404, json={"error": "not_found"}), httpx.Response(401), httpx.ConnectError("down"),
     httpx.ReadTimeout("slow")],
)
async def test_fetch_file_failure_raises_and_leaves_nothing(tmp_path, response):
    dest = tmp_path / "lamp-arm-7-p1.gcode.3mf"
    with pytest.raises(FetchError) as info:
        await Agent(response).client().fetch_file("lamp-arm-7-p1.gcode.3mf", dest)
    assert TOKEN not in str(info.value) and AGENT not in str(info.value)
    assert list(tmp_path.iterdir()) == []
    assert "ПК" in info.value.text and not any("a" <= c <= "z" for c in info.value.text)


@pytest.mark.parametrize("name", ["../secret.gcode.3mf", "a/b.gcode.3mf", "lamp-arm.3mf", ""])
async def test_fetch_file_refuses_odd_names_without_a_request(tmp_path, name):
    agent = Agent(httpx.Response(200, content=b"x"))
    with pytest.raises(FetchError):
        await agent.client().fetch_file(name, tmp_path / "f.gcode.3mf")
    assert agent.requests == []


FEATURES_BODY = {
    "outer_wall": 120.5, "inner_wall": 240.0, "top_surface": 30.25, "bottom_surface": 30.0,
    "sparse_infill": 400.0, "internal_solid_infill": 55.5, "support": 0.0, "other": 12.0,
}


async def test_ok_body_carries_features_and_layer_height():
    plate = {**OK_BODY["plates"][0], "features": FEATURES_BODY, "layer_height": 0.2}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "plates": [plate]})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok"
    assert outcome.plates[0]["features"] == FEATURES_BODY
    assert outcome.plates[0]["layer_height"] == 0.2


async def test_old_agent_without_features():
    outcome = await Agent(httpx.Response(200, json=OK_BODY)).client().slice(request(), UPLOAD)
    assert outcome.status == "ok"
    assert "features" not in outcome.plates[0] and "layer_height" not in outcome.plates[0]


@pytest.mark.parametrize(
    "extra",
    [
        {"features": None},
        {"features": []},
        {"features": {**FEATURES_BODY, "outer_wall": -1}},
        {"features": {**FEATURES_BODY, "outer_wall": "big"}},
        {"features": {**FEATURES_BODY, "outer_wall": True}},
        {"features": {k: v for k, v in FEATURES_BODY.items() if k != "support"}},
        {"features": {**FEATURES_BODY, "extra": 1.0}},
        {"layer_height": 0},
        {"layer_height": "0.2"},
        {"layer_height": None},
    ],
)
async def test_unusable_features_are_dropped_not_fatal(extra):
    plate = {**OK_BODY["plates"][0], **extra}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "plates": [plate]})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok"  # features are a metric: a bad one costs the strength column, not the slice
    assert outcome.plates[0] == {"index": 1, "minutes": 100.5, "grams": {"PETG": 14.25}}


async def test_slice_client_gets_features_from_the_agent(tmp_path):
    cfg = make_cfg(tmp_path)

    def studio(cfg, *, out_name, input_3mf, **kw):
        path = write_sliced(cfg.sliced_dir / f"{out_name}.gcode.3mf")
        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n) for n in z.namelist()}
        settings = json.loads(members["Metadata/project_settings.config"])
        settings.update(filament_diameter=["1.75"], layer_height="0.2")
        members["Metadata/project_settings.config"] = json.dumps(settings).encode()
        members["Metadata/plate_1.gcode"] = b"M83\n;TYPE:Outer wall\nG1 X1 Y1 E10\n"
        with zipfile.ZipFile(path, "w") as z:
            for name, data in members.items():
                z.writestr(name, data)
        return SliceRun(0, "success"), path

    app = create_app(cfg, slicer=studio, pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        outcome = await SliceClient(AGENT, TOKEN, http).slice(request(), UPLOAD)
    assert outcome.status == "ok", outcome.detail
    (plate,) = outcome.plates
    assert plate["features"]["outer_wall"] == pytest.approx(10 * math.pi * 0.875**2, abs=0.01)
    assert sum(plate["features"].values()) == plate["features"]["outer_wall"]
    assert plate["layer_height"] == 0.2



# -- the PC's models for the 3D catalog (design 2026-11-28, 8.2) ----------------------------


async def test_slice_client_lists_and_fetches_pc_models(tmp_path):
    cfg = make_cfg(tmp_path)
    models = tmp_path / "cad"
    out = models / "parts" / "lamp" / "out"
    out.mkdir(parents=True)
    (out / "lamp.preview.bin").write_bytes(b"CWPVlamp")
    (out / "lamp.png").write_bytes(b"\x89PNGlamp")
    from dataclasses import replace
    app = create_app(replace(cfg, models_dir=models), slicer=FakeStudio(), pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        (entry,) = await client.list_models()
        assert entry["name"] == "lamp" and entry["has_png"] is True
        dest = tmp_path / "got.bin"
        await client.fetch_model_file(entry["id"], "preview.bin", dest)
        assert dest.read_bytes() == b"CWPVlamp"
        await client.fetch_model_file(entry["id"], "png", dest)
        assert dest.read_bytes() == b"\x89PNGlamp"
        with pytest.raises(FetchError):
            await client.fetch_model_file("0" * 16, "png", dest)
        with pytest.raises(FetchError):
            await client.fetch_model_file(entry["id"], "preview.bin", dest, max_bytes=3)
        with pytest.raises(ValueError):
            await client.fetch_model_file("../x", "png", dest)



async def test_list_models_failure_is_none_not_empty():
    agent = Agent(httpx.Response(503))
    assert await agent.client().list_models() is None
    agent = Agent(httpx.ConnectError("down"))
    assert await agent.client().list_models() is None


# -- builds and printable models (design 2026-11-28, 14.4 and 14.5) ---------------------------


def _printable_app(tmp_path, *, manifest=True, run=None):
    from dataclasses import replace

    models = tmp_path / "cad"
    out = models / "parts" / "lamp" / "out"
    out.mkdir(parents=True)
    (out / "lamp.preview.bin").write_bytes(b"CWPVlamp")
    (out / "lamp.3mf").write_bytes(b"PK3MF" * 100)
    if manifest:
        (out / "lamp.print.json").write_text(json.dumps({"file": "lamp.3mf", "file_sha256": "d" * 64}))

    def built(argv, cwd, timeout_s):
        (out / "lamp.print.json").write_text(json.dumps({"file": "lamp.3mf", "file_sha256": "d" * 64}))
        return 0, "ok"

    cfg = replace(make_cfg(tmp_path), models_dir=models)
    return create_app(cfg, slicer=FakeStudio(), pc_agent=no_pc_agent(), build_run=run or built)


async def test_slice_client_says_a_derived_preview_is_not_built(tmp_path):
    app = _printable_app(tmp_path, manifest=False)
    (tmp_path / "cad/parts/lamp/out/lamp-a.preview.bin").write_bytes(b"CWPVpiece")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        piece = next(m for m in await client.list_models() if m["name"] == "lamp-a")
        assert piece["derived"] == "piece"
        with pytest.raises(FetchError) as info:
            await client.start_build(piece["id"])
    assert "piece" in str(info.value) and "собери саму модель" in info.value.text


async def test_slice_client_fetches_a_manifest_up_to_the_intake_cap():
    """A PC model's manifest is fetched up to the size the job intake takes (1 MiB), refused past it."""
    from bambu_mcp.manifest import MAX_MANIFEST_BYTES

    body = b'{"file": "kit.3mf", "padding": "' + b"x" * (300 * 1024) + b'"}'
    assert await Agent(httpx.Response(200, content=body)).client().fetch_model_manifest("0" * 16) == body
    over = b"x" * (MAX_MANIFEST_BYTES + 1)
    with pytest.raises(FetchError):
        await Agent(httpx.Response(200, content=over)).client().fetch_model_manifest("0" * 16)


async def test_slice_client_fetches_a_printable_model(tmp_path):
    app = _printable_app(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        (entry,) = await client.list_models()
        assert entry["printable"] is True and entry["file_sha256"] == "d" * 64
        manifest = await client.fetch_model_manifest(entry["id"])
        assert json.loads(manifest)["file"] == "lamp.3mf"
        dest = tmp_path / "got.3mf"
        await client.fetch_model_3mf(entry["id"], dest)
        assert dest.read_bytes() == b"PK3MF" * 100
        with pytest.raises(FetchError):
            await client.fetch_model_3mf(entry["id"], dest, max_bytes=10)
        with pytest.raises(FetchError):
            await client.fetch_model_manifest("0" * 16)
        with pytest.raises(ValueError):
            await client.fetch_model_3mf("../x", dest)


async def test_slice_client_starts_and_follows_a_build(tmp_path):
    app = _printable_app(tmp_path, manifest=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
            client = SliceClient(AGENT, TOKEN, http)
            (entry,) = await client.list_models()
            build_id = await client.start_build(entry["id"])
            for _ in range(500):
                status = await client.build_status(build_id)
                if status["state"] != "running":
                    break
                await asyncio.sleep(0.01)
            assert status["state"] == "done"
            assert await client.build_status("0" * 16) is None
            with pytest.raises(FetchError) as printable:
                await client.start_build(entry["id"])
            assert printable.value.text == "модель уже готова к печати"
            with pytest.raises(FetchError) as unknown:
                await client.start_build("0" * 16)
            assert unknown.value.text == "модель пропала с ПК"


async def test_slice_client_build_busy(tmp_path):
    def busy(request):
        return httpx.Response(409, json={"error": "busy"})

    client = SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(busy)))
    with pytest.raises(FetchError) as caught:
        await client.start_build("a" * 16)
    assert caught.value.text == "на ПК уже идёт сборка"


# -- toolpaths (spec 18.4) ----------------------------------------------------------------


async def test_slice_answer_names_the_toolpath():
    body = {**OK_BODY, "toolpath": "lamp-arm-7-p1.toolpath.bin"}
    outcome = await Agent(httpx.Response(200, json=body)).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.toolpath == "lamp-arm-7-p1.toolpath.bin"


@pytest.mark.parametrize("value", [None, "missing", "../x.toolpath.bin", "other-1-p1.toolpath.bin", 5])
async def test_slice_answer_without_a_usable_toolpath(value):
    body = dict(OK_BODY) if value == "missing" else {**OK_BODY, "toolpath": value}
    outcome = await Agent(httpx.Response(200, json=body)).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.toolpath is None


async def test_fetch_toolpath_streams_and_caps(tmp_path):
    agent = Agent(httpx.Response(200, content=b"CWTP" + b"x" * 96))
    dest = tmp_path / "toolpath.bin"
    await agent.client().fetch_toolpath("lamp-arm-7-p1.toolpath.bin", dest)
    assert dest.read_bytes() == b"CWTP" + b"x" * 96
    req = agent.requests[0]
    assert str(req.url) == f"{AGENT}/toolpaths/lamp-arm-7-p1.toolpath.bin"
    assert req.extensions["timeout"]["read"] >= 180  # the PC builds the file on this request
    assert req.headers["authorization"] == f"Bearer {TOKEN}"
    over = tmp_path / "over.bin"
    with pytest.raises(FetchError, match="over"):
        await Agent(httpx.Response(200, content=b"x" * 100)).client().fetch_toolpath(
            "lamp-arm-7-p1.toolpath.bin", over, max_bytes=99
        )
    assert sorted(p.name for p in tmp_path.iterdir()) == [dest.name]


@pytest.mark.parametrize("name", ["../x.toolpath.bin", "lamp-arm-7-p1.gcode.3mf", "a/b.toolpath.bin", ""])
async def test_fetch_toolpath_refuses_odd_names_without_a_request(tmp_path, name):
    agent = Agent(httpx.Response(200, content=b"x"))
    with pytest.raises(FetchError):
        await agent.client().fetch_toolpath(name, tmp_path / "t.bin")
    assert agent.requests == []


async def test_fetch_toolpath_failure_leaves_nothing(tmp_path):
    with pytest.raises(FetchError):
        await Agent(httpx.Response(404)).client().fetch_toolpath("lamp-arm-7-p1.toolpath.bin", tmp_path / "t.bin")
    assert list(tmp_path.iterdir()) == []


def test_slice_request_json_single_has_no_filament_list():
    body = json.loads(request().to_json())
    assert "filaments" not in body and "colors" not in body
    assert body["filament"] == "Generic PETG @BBL P2S"


def test_slice_request_json_multi():
    four = ("Generic PETG @BBL P2S",) * 4
    colours = ("#FFFFFF", "#FFFFFF", "#792B36", "#FFFFFF")
    body = json.loads(request(filaments=four, colors=colours).to_json())
    assert body["filaments"] == list(four) and body["colors"] == list(colours)
    assert body["filament"] == "Generic PETG @BBL P2S"  # an older agent refuses the list by name


async def test_multi_slice_reaches_the_agent(tmp_path):
    studio = FakeStudio()
    cfg = make_cfg(tmp_path)
    app = create_app(cfg, slicer=studio, pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        two = ("Generic PETG @BBL P2S",) * 2
        outcome = await client.slice(request(filaments=two, colors=("#FFFFFF", "#000000")), UPLOAD)
    assert outcome.status == "ok"
    assert studio.calls[0]["filaments"] == two


# -- linked spools: generated filament presets (filament KB stage 2) ---------------------

UNLINKED_JSON = (
    b'{"job_id": 7, "name": "lamp-arm", "kit": false, "plates": [1], "nozzle": "0.4", "process_set": "standard",'
    b' "filament": "Generic PETG @BBL P2S", "plate_type": "Textured PEI Plate",'
    b' "overrides": {"wall_loops": 4, "sparse_infill_density": 25, "enable_support": false}}'
)


UNLINKED_MULTI_JSON = (
    b'{"job_id": 7, "name": "lamp-arm", "kit": false, "plates": [1], "nozzle": "0.4", "process_set": "standard",'
    b' "filament": "Generic PETG @BBL P2S", "plate_type": "Textured PEI Plate",'
    b' "overrides": {"wall_loops": 4, "sparse_infill_density": 25, "enable_support": false},'
    b' "filaments": ["Generic PETG @BBL P2S", "Generic PETG @BBL P2S", "Generic PETG HF @BBL P2S",'
    b' "Generic PETG @BBL P2S"], "colors": ["#FFFFFF", "#FFFFFF", "#1E4FC8", "#FFFFFF"]}'
)


def test_slice_request_json_of_an_unlinked_spool_is_unchanged():
    assert request().to_json() == UNLINKED_JSON


def test_slice_request_json_of_unlinked_multi_spools_is_unchanged():
    four = ("Generic PETG @BBL P2S", "Generic PETG @BBL P2S", "Generic PETG HF @BBL P2S", "Generic PETG @BBL P2S")
    colours = ("#FFFFFF", "#FFFFFF", "#1E4FC8", "#FFFFFF")
    assert request(filaments=four, colors=colours).to_json() == UNLINKED_MULTI_JSON
    no_copy = request(filaments=four, colors=colours, filament_overrides=(None,) * 4, filament_names=(None,) * 4)
    assert no_copy.to_json() == UNLINKED_MULTI_JSON


def test_slice_request_json_single_with_a_preset_copy():
    body = json.loads(request(
        filament="SUNLU PETG @BBL P2S",
        filament_overrides=({"filament_flow_ratio": 0.97},),
        filament_names=("BMCP SUNLU PETG black @P2S 0.4",),
    ).to_json())
    assert body["filament"] == "SUNLU PETG @BBL P2S"
    assert body["filament_overrides"] == {"filament_flow_ratio": 0.97}  # one filament: a dict, not a list
    assert body["filament_names"] == "BMCP SUNLU PETG black @P2S 0.4"


def test_slice_request_json_multi_aligns_the_copies_with_the_filaments():
    body = json.loads(request(
        filaments=("SUNLU PETG @BBL P2S", "Generic PETG @BBL P2S"),
        colors=("#000000", "#FFFFFF"),
        filament_overrides=({"filament_flow_ratio": 0.97}, None),
        filament_names=("BMCP SUNLU PETG black @P2S 0.4", None),
    ).to_json())
    assert body["filament_overrides"] == [{"filament_flow_ratio": 0.97}, None]
    assert body["filament_names"] == ["BMCP SUNLU PETG black @P2S 0.4", None]


def test_slice_request_json_without_a_copy_sends_no_new_fields():
    body = json.loads(request(
        filaments=("Generic PETG @BBL P2S",) * 2, colors=("#000000", "#FFFFFF"),
        filament_overrides=(None, None), filament_names=(None, None),
    ).to_json())
    assert "filament_overrides" not in body and "filament_names" not in body


class Bases:
    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return response

    def client(self) -> SliceClient:
        return SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(self.handler)))


async def test_bases_are_asked_once_and_cached():
    agent = Bases(httpx.Response(200, json={"bases": ["Generic PETG @BBL P2S", "SUNLU PLA+ @BBL P2S"]}))
    client = agent.client()
    assert client.known_bases() is None
    assert await client.bases() == frozenset({"Generic PETG @BBL P2S", "SUNLU PLA+ @BBL P2S"})
    assert await client.bases() == frozenset({"Generic PETG @BBL P2S", "SUNLU PLA+ @BBL P2S"})
    assert client.known_bases() == frozenset({"Generic PETG @BBL P2S", "SUNLU PLA+ @BBL P2S"})
    (req,) = agent.requests
    assert str(req.url) == f"{AGENT}/filament-bases"
    assert req.headers["authorization"] == f"Bearer {TOKEN}"


async def test_bases_are_asked_again_once_forgotten():
    agent = Bases(httpx.Response(200, json={"bases": ["A @BBL P2S"]}), httpx.Response(200, json={"bases": ["B @BBL P2S"]}))
    client = agent.client()
    assert await client.bases() == frozenset({"A @BBL P2S"})
    client.forget_bases()
    assert client.known_bases() is None
    assert await client.bases() == frozenset({"B @BBL P2S"})


async def test_an_old_agent_without_the_route_has_no_bases_and_is_asked_again():
    agent = Bases(httpx.Response(404, json={"error": "not_found"}))
    client = agent.client()
    assert await client.bases() is None
    assert await client.bases() is None
    assert len(agent.requests) == 2  # a 404 is never kept: the agent may be updated meanwhile


async def test_an_agent_updated_after_a_404_gives_its_bases():
    agent = Bases(httpx.Response(404), httpx.Response(200, json={"bases": ["SUNLU PETG @BBL P2S"]}))
    client = agent.client()
    assert await client.bases() is None
    assert await client.bases() == frozenset({"SUNLU PETG @BBL P2S"})
    assert client.known_bases() == frozenset({"SUNLU PETG @BBL P2S"})


class Restarting:
    """An agent that answers bases A, goes down, and comes back (updated) with bases B."""

    def __init__(self) -> None:
        self.up, self.bases = True, ["A @BBL P2S"]
        self.base_requests = 0

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(200, json={"ok": True}) if self.up else httpx.Response(503)
        self.base_requests += 1
        return httpx.Response(200, json={"bases": self.bases})


async def test_bases_are_kept_while_the_agent_is_up_and_dropped_once_it_was_down():
    agent = Restarting()
    client = SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(agent.handler)))
    assert await client.bases() == frozenset({"A @BBL P2S"})
    assert await client.health() is True
    assert await client.bases() == frozenset({"A @BBL P2S"}) and agent.base_requests == 1
    agent.up = False
    assert await client.health() is False  # the waker's probe sees the PC down
    assert client.known_bases() is None
    agent.up, agent.bases = True, ["A @BBL P2S", "B @BBL P2S"]
    assert await client.health() is True
    assert await client.bases() == frozenset({"A @BBL P2S", "B @BBL P2S"}) and agent.base_requests == 2


@pytest.mark.parametrize(
    "response",
    [httpx.ConnectError("refused"), httpx.Response(500), httpx.Response(200, json={"bases": "x"}),
     httpx.Response(200, json={"bases": [1]}), httpx.Response(200, text="nope")],
)
async def test_bases_that_did_not_come_are_none_and_not_cached(response):
    agent = Bases(response)
    client = agent.client()
    assert await client.bases() is None
    assert await client.bases() is None
    assert len(agent.requests) == 2


async def test_a_preset_copy_reaches_the_agent(tmp_path):
    studio = FakeStudio()
    cfg = make_cfg(tmp_path)
    app = create_app(cfg, slicer=studio, pc_agent=no_pc_agent())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        outcome = await client.slice(request(
            filament_overrides=({"filament_flow_ratio": 0.97},), filament_names=("BMCP ACME PETG @P2S 0.4",),
        ), UPLOAD)
    assert outcome.status == "ok"
    assert studio.calls[0]["filament_overrides"] == ({"filament_flow_ratio": 0.97},)
    assert studio.calls[0]["filament_names"] == ("BMCP ACME PETG @P2S 0.4",)


# -- Studio presets (filament KB stage 2, Task 8) ------------------------------------

_SCANNED = {"name": "Elegoo PLA Black P2S", "inherits": "Generic PLA @BBL P2S", "account": "1234",
            "values": {"filament_flow_ratio": 1.0189}, "other_keys": ["filament_notes"]}


async def test_studio_presets_are_listed():
    agent = Bases(httpx.Response(200, json={"presets": [_SCANNED, "junk", {"name": 5}]}))
    client = agent.client()
    assert await client.studio_presets() == [_SCANNED]
    (req,) = agent.requests
    assert str(req.url) == f"{AGENT}/studio-presets"
    assert req.headers["authorization"] == f"Bearer {TOKEN}"


async def test_studio_presets_of_an_old_agent_ask_for_an_update():
    client = Bases(httpx.Response(404, json={"error": "not_found"})).client()
    with pytest.raises(FetchError, match="update slice-agent") as e:
        await client.studio_presets()
    assert "обнови slice-agent на ПК" in e.value.text
    with pytest.raises(FetchError, match="HTTP 500"):
        await Bases(httpx.Response(500)).client().studio_presets()
    with pytest.raises(FetchError, match="ConnectError"):
        await Bases(httpx.ConnectError("down")).client().studio_presets()


async def test_export_preset_posts_name_base_values():
    answer = {"name": "BMCP X @P2S 0.4", "account": "1234", "file": "BMCP X @P2S 0.4.json"}
    agent = Bases(httpx.Response(200, json=answer))
    client = agent.client()
    got = await client.export_preset("BMCP X @P2S 0.4", "Generic PLA @BBL P2S", {"filament_flow_ratio": 0.98})
    assert got == answer
    (req,) = agent.requests
    assert str(req.url) == f"{AGENT}/studio-presets/export" and req.method == "POST"
    assert json.loads(req.content) == {"name": "BMCP X @P2S 0.4", "base": "Generic PLA @BBL P2S",
                                       "values": {"filament_flow_ratio": 0.98}}


async def test_export_preset_refusal_names_the_reason():
    detail = r"C:\Users\o\AppData\Roaming\BambuStudio\user\1234\filament\x.json already holds a preset named 'BMCP X'"
    client = Bases(httpx.Response(409, json={"error": "export_refused", "detail": detail})).client()
    with pytest.raises(FetchError, match="already holds") as e:
        await client.export_preset("BMCP X", "Generic PLA @BBL P2S", {})
    assert "AppData" not in str(e.value)
    with pytest.raises(FetchError, match="update slice-agent"):
        await Bases(httpx.Response(404)).client().export_preset("BMCP X", "B", {})


# -- lint (G-code linter answer) -------------------------------------------------------

LINT_PLATE = {
    "layers": 40, "outer_wall_mm_s": 60.0, "slowed_layers": 8, "slowed_ranges_mm": [[8.0, 15.0]],
    "flow_limit_mm3_s": 12.0, "max_flow_mm3_s": 13.5, "over_flow_moves": 3,
}


async def test_outcome_keeps_lint():
    body = {**OK_BODY, "lint": {"1": LINT_PLATE}}
    outcome = await Agent(httpx.Response(200, json=body)).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint == {"1": LINT_PLATE}


async def test_outcome_keeps_the_nulls_the_agent_sends():
    plate = {**LINT_PLATE, "outer_wall_mm_s": None, "flow_limit_mm3_s": None, "max_flow_mm3_s": None,
             "slowed_layers": 0, "slowed_ranges_mm": [], "over_flow_moves": 0}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": {"1": plate}})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint == {"1": plate}


async def test_outcome_without_lint_is_none():
    outcome = await Agent(httpx.Response(200, json=OK_BODY)).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint is None
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": None})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint is None


@pytest.mark.parametrize(
    "lint",
    [
        [], "x", 7, {"1": "x"}, {"x": LINT_PLATE}, {"1": {**LINT_PLATE, "outer_wall_mm_s": 1e9}},
        {"1": {**LINT_PLATE, "slowed_ranges_mm": [[1, 2]] * 11}},
        {"1": {**LINT_PLATE, "slowed_ranges_mm": [[1, "a"]]}},
        {"1": {**LINT_PLATE, "slowed_ranges_mm": [[1, 2, 3]]}},
        {"1": {**LINT_PLATE, "over_flow_moves": True}},
        {"1": {**LINT_PLATE, "slowed_layers": -1}},
        {"1": {k: v for k, v in LINT_PLATE.items() if k != "layers"}},
    ],
)
async def test_outcome_bad_lint_ignored(lint):
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": lint})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint is None


async def test_outcome_drops_only_the_bad_plate():
    lint = {"1": LINT_PLATE, "2": {**LINT_PLATE, "layers": "many"}, "3": None}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": lint})).client().slice(request(), UPLOAD)
    assert outcome.lint == {"1": LINT_PLATE}


def _raw_body(lint_json: str) -> bytes:
    """An OK body with the lint written as raw JSON text (huge ints and NaN cannot go through json.dumps)."""
    head = json.dumps(OK_BODY)[:-1]
    return f'{head}, "lint": {lint_json}}}'.encode()


@pytest.mark.parametrize(
    "plate_json",
    [
        '{"layers": 40, "outer_wall_mm_s": 60, "slowed_layers": 8, "slowed_ranges_mm": [[8, 15]],'
        ' "flow_limit_mm3_s": 12, "max_flow_mm3_s": 1' + "0" * 400 + ', "over_flow_moves": 3}',
        '{"layers": 40, "outer_wall_mm_s": 60, "slowed_layers": 8, "slowed_ranges_mm": [[8, 1' + "0" * 400 + ']],'
        ' "flow_limit_mm3_s": 12, "max_flow_mm3_s": 13, "over_flow_moves": 3}',
        '{"layers": 40, "outer_wall_mm_s": NaN, "slowed_layers": 8, "slowed_ranges_mm": [[8, 15]],'
        ' "flow_limit_mm3_s": 12, "max_flow_mm3_s": 13, "over_flow_moves": 3}',
        '{"layers": 40, "outer_wall_mm_s": 60, "slowed_layers": 8, "slowed_ranges_mm": [[8, Infinity]],'
        ' "flow_limit_mm3_s": 12, "max_flow_mm3_s": 13, "over_flow_moves": 3}',
        '{"layers": 40, "outer_wall_mm_s": 60, "slowed_layers": 8, "slowed_ranges_mm": [[15, 8]],'
        ' "flow_limit_mm3_s": 12, "max_flow_mm3_s": 13, "over_flow_moves": 3}',
        '{"layers": 40, "outer_wall_mm_s": 60, "slowed_layers": 8, "slowed_ranges_mm": [[-1, 8]],'
        ' "flow_limit_mm3_s": 12, "max_flow_mm3_s": 13, "over_flow_moves": 3}',
    ],
)
async def test_huge_or_nonfinite_lint_never_fails_the_slice(plate_json):
    resp = httpx.Response(200, content=_raw_body('{"1": ' + plate_json + "}"),
                          headers={"content-type": "application/json"})
    outcome = await Agent(resp).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint is None


async def test_outcome_keeps_the_cooling_fields():
    plate = {**LINT_PLATE, "cooling_layers": 12, "layer_time_s": 8.1}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": {"1": plate}})).client().slice(request(), UPLOAD)
    assert outcome.lint == {"1": plate}
    plate = {**LINT_PLATE, "cooling_layers": 0, "layer_time_s": None}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": {"1": plate}})).client().slice(request(), UPLOAD)
    assert outcome.lint == {"1": plate}


async def test_an_older_agent_lint_has_no_cooling_fields():
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": {"1": LINT_PLATE}})).client().slice(
        request(), UPLOAD)
    assert "cooling_layers" not in outcome.lint["1"] and "layer_time_s" not in outcome.lint["1"]


@pytest.mark.parametrize("bad", [{"cooling_layers": -1}, {"cooling_layers": 1.5}, {"cooling_layers": True},
                                 {"cooling_layers": None}, {"layer_time_s": "8"}, {"layer_time_s": -1.0},
                                 {"layer_time_s": True}])
async def test_bad_cooling_fields_drop_the_plate(bad):
    lint = {"1": {**LINT_PLATE, "cooling_layers": 3, "layer_time_s": 8.0, **bad}}
    outcome = await Agent(httpx.Response(200, json={**OK_BODY, "lint": lint})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and outcome.lint is None


async def test_lint_for_a_plate_not_asked_for_is_dropped():
    body = {**OK_BODY, "lint": {"1": LINT_PLATE, "2": LINT_PLATE}}
    outcome = await Agent(httpx.Response(200, json=body)).client().slice(request(), UPLOAD)
    assert outcome.lint == {"1": LINT_PLATE}


async def test_huge_feature_volume_is_ignored_not_fatal():
    raw = json.dumps({**OK_BODY, "plates": [{**OK_BODY["plates"][0], "layer_height": 0.2}]})[:-1]
    feats = ", ".join(f'"{k}": 1' for k in FEATURES_BODY).replace('"outer_wall": 1', '"outer_wall": 1' + "0" * 400)
    text = raw.replace('"layer_height": 0.2', f'"layer_height": 0.2, "features": {{{feats}}}') + "}"
    outcome = await Agent(httpx.Response(200, content=text.encode(),
                                         headers={"content-type": "application/json"})).client().slice(request(), UPLOAD)
    assert outcome.status == "ok" and "features" not in outcome.plates[0]


async def test_slice_client_fetches_a_model_role_map(tmp_path):
    app = _printable_app(tmp_path)
    out = tmp_path / "cad" / "parts" / "lamp" / "out"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
        client = SliceClient(AGENT, TOKEN, http)
        (entry,) = await client.list_models()
        assert await client.fetch_model_roles(entry["id"]) is None  # the manifest names none
        (out / "lamp.roles.json").write_bytes(b'{"schema": 1}')
        (out / "lamp.print.json").write_text(
            json.dumps({"file": "lamp.3mf", "file_sha256": "d" * 64, "roles": "lamp.roles.json"}))
        assert await client.fetch_model_roles(entry["id"]) == b'{"schema": 1}'
        (out / "lamp.roles.json").write_bytes(b" " * (2 * 1024 * 1024 + 1))
        with pytest.raises(FetchError):
            await client.fetch_model_roles(entry["id"])
        with pytest.raises(ValueError):
            await client.fetch_model_roles("../x")


def test_request_sends_the_compile_directive_only_when_there_is_one():
    assert "compile" not in json.loads(request().to_json())
    directive = {"file_sha256": "a" * 64, "triangles": 12, "paint": {"enforce": [[10, 12]], "block": []},
                 "modifiers": [], "copies": 1, "tower": None}
    assert json.loads(request(compile=directive).to_json())["compile"] == directive


def test_request_sends_layer_temps_only_when_there_are_some():
    assert "layer_temps" not in json.loads(request().to_json())
    body = json.loads(request(layer_temps=((11.0, 245), (21.0, 240))).to_json())
    assert body["layer_temps"] == [{"z_from_mm": 11.0, "temp": 245}, {"z_from_mm": 21.0, "temp": 240}]


# -- calibration builds (filament KB stage 5B) -------------------------------------------------------


def _cal_client(status, body=None, text=None):
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, json.loads(request.content), request.headers.get("authorization")))
        if text is not None:
            return httpx.Response(status, text=text)
        return httpx.Response(status, json=body)

    return SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(handler))), seen


async def test_start_calibration_build_sends_the_body():
    client, seen = _cal_client(202, {"build_id": "ab" * 8})
    body = {"kind": "model", "folder": "temp-tower", "set": {"START_C": 250}}
    assert await client.start_calibration_build(body) == "ab" * 8
    ((method, path, sent, auth),) = seen
    assert (method, path, sent) == ("POST", "/calibration-builds", body) and auth == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    "status, body, text, words",
    [
        (404, None, "Not Found", "обнови slice-agent"),
        (405, None, "Method Not Allowed", "обнови slice-agent"),
        (404, {"error": "not_found"}, None, "папка моделей"),
        (400, {"error": "bad_request", "detail": "material 'PLA-CF' is not in printer.toml, known: PETG, PLA"}, None,
         "PLA-CF"),
        (409, {"error": "busy"}, None, "уже идёт другая сборка"),
        (500, {"error": "x"}, None, "не принял"),
    ],
)
async def test_start_calibration_build_refusals(status, body, text, words):
    client, _ = _cal_client(status, body, text)
    with pytest.raises(FetchError) as caught:
        await client.start_calibration_build({"kind": "model"})
    assert words in caught.value.text


async def test_start_calibration_build_unreachable():
    def handler(request):
        raise httpx.ConnectError("down", request=request)

    client = SliceClient(AGENT, TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(FetchError) as caught:
        await client.start_calibration_build({"kind": "model"})
    assert "не ответил" in caught.value.text
