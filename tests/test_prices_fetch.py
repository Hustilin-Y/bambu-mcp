import asyncio
import ipaddress
import ssl

import httpx
import pytest
from prices_mock import StreamingMockTransport

from bambu_mcp.prices.fetch import Fetched, check_client, check_url, fetch, is_public, new_client
from bambu_mcp.prices.settings import PricesSettings

PUBLIC = ipaddress.ip_address("93.184.216.34")
SETTINGS = PricesSettings(timeout_s=5.0, max_bytes=2000)
PRODUCT = (
    "<html><head><title>PLA</title></head><body><h1>PLA</h1>"
    '<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer","price":"659","priceCurrency":"UAH"}}</script>'
    "</body></html>"
)


def _resolver(table: dict[str, list[str]]):
    calls: list[str] = []

    async def resolve(host: str):
        calls.append(host)
        if host not in table:
            raise OSError(f"[Errno -2] Name or service not known: {host}")
        return [ipaddress.ip_address(a) for a in table[host]]

    resolve.calls = calls
    return resolve


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=StreamingMockTransport(handler), trust_env=False)


async def _get(url, handler, table=None, settings=SETTINGS) -> Fetched:
    resolver = _resolver(table if table is not None else {"shop.example.ua": [str(PUBLIC)]})
    async with _client(handler) as client:
        return await fetch(url, client=client, settings=settings, resolver=resolver)


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://shop.example.ua/p", "not https"),
        ("ftp://shop.example.ua/p", "not https"),
        ("https://shop.example.ua:8443/p", "port not allowed"),
        ("https://user:pw@shop.example.ua/p", "userinfo in url"),
        ("https://user@shop.example.ua/p", "userinfo in url"),
        ("https://127.0.0.1/p", "literal ip"),
        ("https://93.184.216.34/p", "literal ip"),
        ("https://[::1]/p", "literal ip"),
        ("https:///p", "no host"),
        ("https://localhost/p", "not a public host name"),
        ("https://127.1/p", "literal ip"),
        ("https://0x7f.1/p", "literal ip"),
        ("https://10.0.1/p", "literal ip"),
        ("https://shop.0X1F/p", "literal ip"),
        ("https://shop.example.ua/" + "a" * 2000, "url too long"),
        ("https://shop.example.ua/a b", "whitespace in url"),
        ("https://shop.example.ua:99999/p", "bad url"),
        ("", "empty url"),
    ],
)
def test_check_url_refusals(url, reason):
    assert check_url(url) == reason


def test_check_url_accepts():
    assert check_url("https://shop.example.ua/product/pla/?p=1") is None
    assert check_url("https://shop.example.ua:443/p") is None
    assert check_url("HTTPS://Shop.Example.UA/p") is None


@pytest.mark.parametrize(
    "address",
    ["10.0.0.1", "10.20.30.1", "172.16.0.5", "127.0.0.1", "169.254.1.1", "100.64.0.1", "100.127.255.254",
     "224.0.0.1", "239.1.1.1", "240.0.0.1", "0.0.0.0", "::1", "fd00::1", "fe80::1", "::ffff:10.1.1.1", "ff02::1", "::"],
)
def test_not_public(address):
    assert is_public(ipaddress.ip_address(address)) is False


@pytest.mark.parametrize("address", ["93.184.216.34", "8.8.8.8", "2606:4700::6810:84e5", "::ffff:8.8.8.8"])
def test_public(address):
    assert is_public(ipaddress.ip_address(address)) is True


async def test_ok_pins_ip_with_host_and_sni():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=PRODUCT)

    got = await _get("https://shop.example.ua/product/pla/?p=1#top", handler)
    assert got == Fetched("ok", 200, PRODUCT, None, "https://shop.example.ua/product/pla/?p=1#top")
    (request,) = seen
    assert request.url.host == str(PUBLIC)
    assert request.url.raw_path == b"/product/pla/?p=1"
    assert request.headers["host"] == "shop.example.ua"
    assert request.extensions["sni_hostname"] == "shop.example.ua"
    assert request.headers["user-agent"] == SETTINGS.user_agent
    assert "cookie" not in request.headers


async def test_ipv6_address_pinned():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, text=PRODUCT)

    got = await _get("https://shop.example.ua/p", handler, {"shop.example.ua": ["2606:4700::6810:84e5"]})
    assert got.status == "ok"
    assert seen[0].url.host == "2606:4700::6810:84e5"


@pytest.mark.parametrize("bad", ["10.1.2.3", "127.0.0.1", "fd12::1", "100.64.3.3", "169.254.169.254"])
async def test_private_addresses_refused(bad):
    def handler(request):  # pragma: no cover - never reached
        raise AssertionError("connected")

    got = await _get("https://shop.example.ua/p", handler, {"shop.example.ua": [str(PUBLIC), bad]})
    assert (got.status, got.reason) == ("error", f"address not public: {ipaddress.ip_address(bad)}")


async def test_refused_url_never_resolves():
    resolver = _resolver({})
    async with _client(lambda r: httpx.Response(200)) as client:
        got = await fetch("http://shop.example.ua/p", client=client, settings=SETTINGS, resolver=resolver)
    assert (got.status, got.reason) == ("error", "not https")
    assert resolver.calls == []


async def test_dns_failure():
    got = await _get("https://nowhere.example.ua/p", lambda r: httpx.Response(200), {})
    assert got.status == "error" and got.reason.startswith("dns: ")
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200), {"shop.example.ua": []})
    assert got.reason == "dns: no address"


async def test_redirect_followed_with_checks():
    def handler(request):
        host = request.headers["host"]
        if host == "shop.example.ua":
            return httpx.Response(301, headers={"location": "https://www.shop.example.ua/uk/p"})
        assert request.url.host == "93.184.216.35"
        assert request.extensions["sni_hostname"] == "www.shop.example.ua"
        return httpx.Response(200, text=PRODUCT)

    table = {"shop.example.ua": [str(PUBLIC)], "www.shop.example.ua": ["93.184.216.35"]}
    got = await _get("https://shop.example.ua/p", handler, table)
    assert (got.status, got.final_url) == ("ok", "https://www.shop.example.ua/uk/p")


async def test_relative_redirect():
    def handler(request):
        if request.url.path == "/p":
            return httpx.Response(302, headers={"location": "/uk/p"})
        return httpx.Response(200, text=PRODUCT)

    got = await _get("https://shop.example.ua/p", handler)
    assert (got.status, got.final_url) == ("ok", "https://shop.example.ua/uk/p")


async def test_redirect_to_private_host_refused():
    def handler(request):
        assert request.headers["host"] == "shop.example.ua"
        return httpx.Response(302, headers={"location": "https://router.example.ua/admin"})

    table = {"shop.example.ua": [str(PUBLIC)], "router.example.ua": ["10.20.30.1"]}
    got = await _get("https://shop.example.ua/p", handler, table)
    assert (got.status, got.reason, got.final_url) == (
        "error", "address not public: 10.20.30.1", "https://router.example.ua/admin"
    )


async def test_redirect_to_http_or_ip_refused():
    for location, reason in (("http://shop.example.ua/p", "not https"), ("https://10.0.0.1/", "literal ip")):
        got = await _get("https://shop.example.ua/p", lambda r, loc=location: httpx.Response(302, headers={"location": loc}))
        assert (got.status, got.reason) == ("error", reason)


async def test_three_redirects_ok_four_refused():
    def chain(n):
        def handler(request):
            step = int(request.url.path.strip("/") or 0)
            if step < n:
                return httpx.Response(302, headers={"location": f"/{step + 1}"})
            return httpx.Response(200, text=PRODUCT)
        return handler

    assert (await _get("https://shop.example.ua/0", chain(3))).status == "ok"
    got = await _get("https://shop.example.ua/0", chain(4))
    assert (got.status, got.reason, got.http) == ("error", "too many redirects", 302)


async def test_size_cap_streamed_and_declared():
    async def stream():
        for _ in range(10):
            yield b"x" * 500

    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, content=stream()))
    assert (got.status, got.reason, got.html) == ("error", "too large", None)
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, headers={"content-length": "99999"}, content=b"x"))
    assert got.reason == "too large"


async def test_challenge_blocked():
    pow_page = "<html><head><script>document.cookie='p=1';location.reload()</script></head><body></body></html>"
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, text=pow_page))
    assert (got.status, got.http, got.reason, got.html) == ("blocked", 200, "challenge", None)
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(403, text="<html><body>no</body></html>"))
    assert (got.status, got.http) == ("blocked", 403)


async def test_http_errors():
    big = "<html><title>Not found</title><body>" + "x" * 1000 + "</body></html>"
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(404, text=big))
    assert (got.status, got.http, got.reason) == ("error", 404, "http 404")
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(500, text=big))
    assert got.reason == "http 500"
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(204))
    assert got.reason == "http 204"
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(301))
    assert got.reason == "http 301 without location"


async def test_charset_decoding():
    body = PRODUCT.replace("PLA", "Пластик").encode("cp1251")
    got = await _get(
        "https://shop.example.ua/p",
        lambda r: httpx.Response(200, headers={"content-type": "text/html; charset=windows-1251"}, content=body),
    )
    assert "Пластик" in got.html
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, content=b"<p>\xff</p>" + PRODUCT.encode()))
    assert got.status == "ok" and "�" in got.html


async def test_tls_error():
    def handler(request):
        err = ssl.SSLCertVerificationError(1, "certificate verify failed")
        err.verify_message = "certificate has expired"
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]") from err

    got = await _get("https://shop.example.ua/p", handler)
    assert (got.status, got.reason) == ("error", "tls: certificate verify failed (certificate has expired)")


async def test_timeouts():
    def handler(request):
        raise httpx.ReadTimeout("read timed out")

    got = await _get("https://shop.example.ua/p", handler)
    assert (got.status, got.reason) == ("error", "timeout")

    async def slow(host):
        await asyncio.sleep(5)
        return [PUBLIC]

    async with _client(lambda r: httpx.Response(200, text=PRODUCT)) as client:
        got = await fetch("https://shop.example.ua/p", client=client, settings=PricesSettings(timeout_s=0.05), resolver=slow)
    assert (got.status, got.reason) == ("error", "timeout")


async def test_connect_error():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    got = await _get("https://shop.example.ua/p", handler)
    assert (got.status, got.reason) == ("error", "ConnectError: connection refused")


async def test_cookies_never_sent():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/p":
            return httpx.Response(302, headers={"location": "/q", "set-cookie": "sid=abc; Path=/"})
        return httpx.Response(200, text=PRODUCT, headers={"set-cookie": "x=1"})

    async with _client(handler) as client:
        client.cookies.set("owner", "secret")
        got = await fetch("https://shop.example.ua/p", client=client, settings=SETTINGS,
                          resolver=_resolver({"shop.example.ua": [str(PUBLIC)]}))
        assert got.status == "ok"
        assert all("cookie" not in r.headers for r in seen)
        assert len(client.cookies) == 0


async def test_new_client():
    client = new_client(PricesSettings(timeout_s=7.0))
    try:
        assert client.follow_redirects is False
        assert client.timeout.read == 7.0
        assert client._trust_env is False
        assert client._transport._pool._max_keepalive_connections == 0
        check_client(client)
    finally:
        await client.aclose()


def test_check_url_numeric_looking_names_still_allowed():
    assert check_url("https://3d4u.com.ua/p") is None
    assert check_url("https://shop.123abc/p") is None


@pytest.mark.parametrize(
    ("make", "problem"),
    [
        (lambda: httpx.AsyncClient(), "trust_env"),
        (lambda: httpx.AsyncClient(trust_env=False), "keep-alive"),
        (
            lambda: httpx.AsyncClient(
                trust_env=False, limits=httpx.Limits(max_keepalive_connections=0),
                mounts={"https://": httpx.AsyncHTTPTransport(proxy="http://proxy.example:3128")},
            ),
            "proxy",
        ),
        (lambda: httpx.AsyncClient(trust_env=False, transport=httpx.ASGITransport(app=None)), "transport"),
    ],
)
async def test_unsafe_clients_refused(make, problem):
    client = make()
    try:
        with pytest.raises(ValueError, match=problem):
            check_client(client)
        with pytest.raises(ValueError, match="unsafe prices client"):
            await fetch("https://shop.example.ua/p", client=client, settings=SETTINGS,
                        resolver=_resolver({"shop.example.ua": [str(PUBLIC)]}))
    finally:
        await client.aclose()


async def test_http2_client_refused():
    """HTTP/2 shares one connection between concurrent requests to an origin (the IP here).
    ``h2`` is not installed, so ``http2=True`` cannot even be built: the pool flag is set by hand."""
    client = httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_keepalive_connections=0))
    try:
        client._transport._pool._http2 = True
        with pytest.raises(ValueError, match="http2 must be off"):
            check_client(client)
        del client._transport._pool._http2
        with pytest.raises(ValueError, match="http2 must be off"):  # fails closed on a missing flag
            check_client(client)
    finally:
        await client.aclose()


async def test_safe_client_without_new_client_accepted():
    client = httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_keepalive_connections=0))
    try:
        check_client(client)
    finally:
        await client.aclose()


async def test_new_client_never_reuses_a_connection():
    """Two requests to the same address over a keep-alive capable server use two connections."""
    accepted = 0

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal accepted
        accepted += 1
        try:
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                if not head:
                    break
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: keep-alive\r\n\r\nok")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        async with new_client(SETTINGS) as client:
            for name in ("a.example.ua", "b.example.ua"):
                response = await client.get(f"http://127.0.0.1:{port}/", headers={"Host": name})
                assert response.text == "ok"
        assert accepted == 2
        # Control: a pooling client does reuse it, which is what the pin must never allow.
        accepted = 0
        async with httpx.AsyncClient(trust_env=False) as pooled:
            for name in ("a.example.ua", "b.example.ua"):
                await pooled.get(f"http://127.0.0.1:{port}/", headers={"Host": name})
        assert accepted == 1
    finally:
        server.close()
        await server.wait_closed()


def _gzip(data: bytes) -> bytes:
    import gzip

    return gzip.compress(data)


async def _chunks(blob: bytes, size: int = 65536):
    for i in range(0, len(blob), size):
        yield blob[i : i + size]


async def test_gzip_and_deflate_decoded_and_accept_encoding_sent():
    import zlib

    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        encoding = "gzip" if request.url.path == "/g" else "deflate"
        blob = _gzip(PRODUCT.encode()) if encoding == "gzip" else zlib.compress(PRODUCT.encode())
        return httpx.Response(200, headers={"content-encoding": encoding}, content=_chunks(blob, 7))

    for path in ("/g", "/d"):
        got = await _get(f"https://shop.example.ua{path}", handler)
        assert (got.status, got.html) == ("ok", PRODUCT)
    assert seen[0].headers["accept-encoding"] == "gzip, deflate"


@pytest.mark.parametrize("size", [1, 2, 7, 65536])
async def test_raw_deflate_without_zlib_header_accepted(size):
    """Some servers send ``deflate`` as a raw stream without the zlib header. httpx took it."""
    import zlib

    packer = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    blob = packer.compress(PRODUCT.encode()) + packer.flush()

    def handler(request):
        return httpx.Response(200, headers={"content-encoding": "deflate"}, content=_chunks(blob, size))

    got = await _get("https://shop.example.ua/p", handler)
    assert (got.status, got.html) == ("ok", PRODUCT)


async def test_deflate_edge_bodies():
    import zlib

    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, headers={"content-encoding": "deflate"}, content=_chunks(b"")))
    assert (got.status, got.html) == ("ok", "")
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, headers={"content-encoding": "deflate"}, content=_chunks(b"x")))
    assert (got.status, got.reason) == ("error", "bad compressed body")
    # A zlib-wrapped body fed one byte at a time still takes the header path.
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, headers={"content-encoding": "deflate"}, content=_chunks(zlib.compress(PRODUCT.encode()), 1)))
    assert (got.status, got.html) == ("ok", PRODUCT)


async def test_bytes_response_body_is_read_through_the_raw_stream():
    """No test shim in the fetch: a gzip body given as plain bytes is decoded by the fetch itself."""
    handler = lambda r: httpx.Response(200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(_gzip(PRODUCT.encode())))  # noqa: E731
    got = await _get("https://shop.example.ua/p", handler)
    assert (got.status, got.html) == ("ok", PRODUCT)
    from bambu_mcp.prices import fetch as fetch_module

    assert not hasattr(fetch_module, "_raw_chunks")


async def test_gzip_bomb_capped_without_expanding():
    import tracemalloc

    bomb = _gzip(b"\0" * 50_000_000)  # 50 MB of zeros, about 50 KB compressed

    def handler(request):
        return httpx.Response(200, headers={"content-encoding": "gzip"}, content=_chunks(bomb))

    settings = PricesSettings(timeout_s=10.0, max_bytes=3_000_000)
    tracemalloc.start()
    try:
        got = await _get("https://shop.example.ua/p", handler, settings=settings)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert (got.status, got.reason) == ("error", "too large")
    assert peak < 12_000_000, peak  # the cap plus a chunk, never one 67 MB inflation


async def test_unsupported_or_corrupt_encoding():
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, headers={"content-encoding": "br"}, content=_chunks(b"xx")))
    assert (got.status, got.reason) == ("error", "unsupported content-encoding: br")
    got = await _get("https://shop.example.ua/p", lambda r: httpx.Response(200, headers={"content-encoding": "gzip"}, content=_chunks(b"not gzip")))
    assert (got.status, got.reason) == ("error", "bad compressed body")


async def test_next_address_tried_on_connect_failure():
    tried: list[str] = []

    def handler(request):
        tried.append(request.url.host)
        if request.url.host == "2606:4700::1":
            raise httpx.ConnectError("network unreachable")
        return httpx.Response(200, text=PRODUCT)

    table = {"shop.example.ua": ["2606:4700::1", str(PUBLIC)]}
    got = await _get("https://shop.example.ua/p", handler, table)
    assert got.status == "ok"
    assert tried == ["2606:4700::1", str(PUBLIC)]


async def test_tls_failure_not_retried_on_next_address():
    tried: list[str] = []

    def handler(request):
        tried.append(request.url.host)
        raise httpx.ConnectError("tls") from ssl.SSLCertVerificationError(1, "certificate verify failed")

    got = await _get("https://shop.example.ua/p", handler, {"shop.example.ua": [str(PUBLIC), "93.184.216.35"]})
    assert got.reason.startswith("tls: certificate verify failed")
    assert tried == [str(PUBLIC)]
