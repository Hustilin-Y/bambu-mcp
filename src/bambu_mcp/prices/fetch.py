"""One guarded HTTPS GET of a shop page.

The links are owner-supplied and the service runs on the home LAN, so every hop is checked:
``https`` on port 443 only, a host name (no literal IP), every resolved address public. The
request then goes to the checked address itself (``https://<ip>/path``) with ``Host: <name>`` and
the TLS server name set through httpcore's ``sni_hostname`` request extension, so the certificate
is verified for the name and DNS cannot change between the check and the connect. Redirects are
followed by hand (at most 3), each through the same checks. The body is capped, the whole fetch
is time-limited, TLS stays verified, and no cookie is ever sent. A bot-protection challenge ends
as ``blocked`` and is never bypassed.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import ssl
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from bambu_mcp.prices.extract import is_challenge
from bambu_mcp.prices.settings import PricesSettings

__all__ = ["Fetched", "check_client", "check_url", "default_resolver", "fetch", "is_public", "new_client"]

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str], Awaitable[list[IPAddress]]]

MAX_URL = 2000
MAX_REDIRECTS = 3
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"
_ACCEPT_LANGUAGE = "uk,ru;q=0.8,en;q=0.5"
_ACCEPT_ENCODING = "gzip, deflate"  # decoded here with an output cap, never by httpx
_NUMERIC_LABEL = re.compile(r"0x[0-9a-f]*|[0-9]+", re.I)


@dataclass(frozen=True)
class Fetched:
    status: str  # ok | blocked | error
    http: int | None  # the last response's status code
    html: str | None  # the decoded body, only when ok
    reason: str | None  # short English reason when not ok
    final_url: str  # the URL of the last hop


def check_client(client: httpx.AsyncClient) -> None:
    """Refuse a client that could carry a pinned request over the wrong connection.

    httpcore pools connections by origin, and the origin of a pinned request is the IP. A kept
    alive connection verified for one host name would be reused for another name on the same
    IP without a certificate check for it. So the client must keep no connections alive, speak
    no HTTP/2 (one connection is shared by concurrent requests to the same origin there, and
    ``Connection: close`` means nothing), use no proxies (``trust_env`` off, no mounts) and send
    through httpx's own transport (or the test ``MockTransport``). Fails closed when httpx's
    internals are not what this expects.
    """
    problem = None
    transport = getattr(client, "_transport", None)
    if getattr(client, "_trust_env", True) is not False:
        problem = "trust_env must be off"
    elif getattr(client, "_mounts", {"?": None}):
        problem = "no proxy mounts allowed"
    elif isinstance(transport, httpx.MockTransport):
        pass
    elif not isinstance(transport, httpx.AsyncHTTPTransport):
        problem = f"unexpected transport {type(transport).__name__}"
    elif getattr(getattr(transport, "_pool", None), "_max_keepalive_connections", None) != 0:
        problem = "keep-alive must be off (max_keepalive_connections=0)"
    elif getattr(getattr(transport, "_pool", None), "_http2", None) is not False:
        problem = "http2 must be off"
    if problem:
        raise ValueError(f"unsafe prices client: {problem}. Use prices.fetch.new_client()")


def new_client(settings: PricesSettings) -> httpx.AsyncClient:
    """The dedicated client for shop pages: no proxies from the environment, no redirects,
    no kept-alive connections (a pooled connection is keyed by IP, so it is never reused for
    another host name that resolves to the same address)."""
    return httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=settings.timeout_s,
        limits=httpx.Limits(max_keepalive_connections=0),
    )


def check_url(url: str) -> str | None:
    """Why the URL is refused, or None. Also used when the owner adds a link."""
    if not isinstance(url, str) or not url:
        return "empty url"
    if len(url) > MAX_URL:
        return "url too long"
    if any(c.isspace() or ord(c) < 0x20 for c in url):
        return "whitespace in url"
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return "bad url"
    if parts.scheme.lower() != "https":
        return "not https"
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return "userinfo in url"
    if port not in (None, 443):
        return "port not allowed"
    host = parts.hostname
    if not host:
        return "no host"
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        return "literal ip"
    labels = host.strip(".").split(".")
    if len(labels) < 2:
        return "not a public host name"
    if _NUMERIC_LABEL.fullmatch(labels[-1]):
        return "literal ip"  # 127.1, 0x7f.1 and the like: the resolver reads them as addresses
    return None


def is_public(address: IPAddress) -> bool:
    """A global unicast address: not private, loopback, link-local, CGNAT, multicast, reserved
    or an IPv6 unique local address (an IPv4-mapped IPv6 address is judged by its IPv4 part)."""
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if address.version == 4 and address in _CGNAT:
        return False
    return address.is_global and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


async def default_resolver(host: str) -> list[IPAddress]:
    """The host's addresses through the system resolver, in its order, without duplicates."""
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
    )
    out: list[IPAddress] = []
    for info in infos:
        address = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        if address not in out:
            out.append(address)
    return out


def _tls_reason(exc: BaseException) -> str | None:
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, ssl.SSLCertVerificationError):
            detail = getattr(cur, "verify_message", None) or ""
            return "tls: certificate verify failed" + (f" ({detail})" if detail else "")
        if isinstance(cur, ssl.SSLError):
            return f"tls: {getattr(cur, 'reason', None) or type(cur).__name__}".lower()
        cur = cur.__cause__ or cur.__context__
    return None


def _short(text: object, limit: int = 120) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _decode(body: bytes, charset: str | None) -> str:
    if charset:
        try:
            return body.decode(charset, errors="replace")
        except (LookupError, UnicodeError):  # an unknown charset, or one without "replace" (idna)
            pass
    return body.decode("utf-8", errors="replace")


class _BadEncoding(Exception):
    pass


def _decompressor(encoding: str):
    """A zlib decompressor for the response's Content-Encoding, None for identity."""
    encoding = encoding.strip().lower()
    if encoding in ("", "identity"):
        return None
    if encoding in ("gzip", "x-gzip"):
        return zlib.decompressobj(16 + zlib.MAX_WBITS)
    if encoding == "deflate":
        return _Deflate()
    raise _BadEncoding(f"unsupported content-encoding: {_short(encoding, 40)}")


class _Deflate:
    """``Content-Encoding: deflate``: zlib-wrapped as RFC 9110 says, or raw deflate as some
    servers (old IIS) send it. httpx accepts both, so this does too. The first two bytes decide:
    a valid zlib header (method 8, window up to 32 KB, header checksum) means zlib, else raw."""

    def __init__(self) -> None:
        self._head = b""
        self._obj = None

    def decompress(self, data: bytes, max_length: int) -> bytes:
        if self._obj is None:
            self._head += data
            if len(self._head) < 2:
                return b""
            data, self._head = self._head, b""
            cmf, flg = data[0], data[1]
            wrapped = cmf & 0x0F == 8 and cmf >> 4 <= 7 and (cmf << 8 | flg) % 31 == 0
            self._obj = zlib.decompressobj(zlib.MAX_WBITS if wrapped else -zlib.MAX_WBITS)
        return self._obj.decompress(data, max_length)

    @property
    def unconsumed_tail(self) -> bytes:
        return self._obj.unconsumed_tail if self._obj is not None else b""

    def flush(self) -> bytes:
        if self._obj is None:
            if self._head:
                raise zlib.error("truncated deflate body")
            return b""
        return self._obj.flush()


async def _read_capped(response: httpx.Response, max_bytes: int) -> bytes | None:
    """The decoded body, or None when it is larger than ``max_bytes``.

    The raw stream is decompressed here with ``max_length``, so a compression bomb never
    expands past the cap (httpx's own decoders inflate a whole raw chunk at once).
    """
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        return None
    decoder = _decompressor(response.headers.get("content-encoding", ""))
    chunks: list[bytes] = []
    size = 0
    try:
        async for raw in response.aiter_raw():
            data = raw
            while data:
                if decoder is None:
                    out, data = data, b""
                else:
                    out = decoder.decompress(data, max_bytes - size + 1)
                    data = decoder.unconsumed_tail
                size += len(out)
                if size > max_bytes:
                    return None
                chunks.append(out)
        if decoder is not None:
            out = decoder.flush()
            size += len(out)
            if size > max_bytes:
                return None
            chunks.append(out)
    except zlib.error:
        raise _BadEncoding("bad compressed body") from None
    return b"".join(chunks)


async def _send(
    client: httpx.AsyncClient,
    target: httpx.URL,
    host: str,
    addresses: list[IPAddress],
    settings: PricesSettings,
) -> httpx.Response:
    """Send to the checked addresses in turn: the next one only when a TCP connect fails
    (not on a TLS failure). All of them passed the public-address check."""
    for i, address in enumerate(addresses):
        request = client.build_request(
            "GET",
            target.copy_with(host=str(address), fragment=None),
            headers={
                "Host": host,
                "User-Agent": settings.user_agent,
                "Accept": _ACCEPT,
                "Accept-Language": _ACCEPT_LANGUAGE,
                "Accept-Encoding": _ACCEPT_ENCODING,
                "Connection": "close",
            },
            extensions={"sni_hostname": host},
        )
        request.headers.pop("Cookie", None)
        try:
            return await client.send(request, stream=True, follow_redirects=False)
        except httpx.ConnectError as exc:
            if i == len(addresses) - 1 or _tls_reason(exc) is not None:
                raise
    raise AssertionError("unreachable")  # addresses is never empty here


async def _fetch(
    hops: list[str], client: httpx.AsyncClient, settings: PricesSettings, resolver: Resolver
) -> Fetched:
    for hop in range(MAX_REDIRECTS + 1):
        current = hops[-1]
        refused = check_url(current)
        if refused:
            return Fetched("error", None, None, refused, current)
        try:
            target = httpx.URL(current)
            host = target.raw_host.decode("ascii")  # IDNA form, for DNS, Host and SNI
        except (httpx.InvalidURL, UnicodeError):
            return Fetched("error", None, None, "bad url", current)
        try:
            addresses = await resolver(host)
        except (OSError, UnicodeError) as exc:
            return Fetched("error", None, None, _short(f"dns: {exc}"), current)
        if not addresses:
            return Fetched("error", None, None, "dns: no address", current)
        private = next((a for a in addresses if not is_public(a)), None)
        if private is not None:
            return Fetched("error", None, None, f"address not public: {private}", current)
        response = await _send(client, target, host, addresses, settings)
        try:
            client.cookies.clear()  # nothing a shop sets is ever sent back
            code = response.status_code
            if code in _REDIRECTS:
                location = response.headers.get("location")
                if not location:
                    return Fetched("error", code, None, f"http {code} without location", current)
                if hop == MAX_REDIRECTS:
                    return Fetched("error", code, None, "too many redirects", current)
                hops.append(urljoin(current, location.strip()))
                continue
            try:
                body = await _read_capped(response, settings.max_bytes)
            except _BadEncoding as exc:
                return Fetched("error", code, None, str(exc), current)
            if body is None:
                return Fetched("error", code, None, "too large", current)
            html = _decode(body, response.charset_encoding)
            del body
            if is_challenge(code, html):
                return Fetched("blocked", code, None, "challenge", current)
            if code == 200:
                return Fetched("ok", code, html, None, current)
            return Fetched("error", code, None, f"http {code}", current)
        finally:
            await response.aclose()
    raise AssertionError("unreachable")  # the loop always returns


async def fetch(
    url: str,
    *,
    client: httpx.AsyncClient,
    settings: PricesSettings,
    resolver: Resolver = default_resolver,
) -> Fetched:
    """GET a shop page under the guard. Never raises for network trouble: ``error`` instead.

    Raises ``ValueError`` for a client that does not pass ``check_client`` (a programming
    error, not a page problem).
    """
    check_client(client)
    hops = [url]
    try:
        async with asyncio.timeout(settings.timeout_s):
            return await _fetch(hops, client, settings, resolver)
    except (TimeoutError, httpx.TimeoutException):
        return Fetched("error", None, None, "timeout", hops[-1])
    except httpx.HTTPError as exc:
        reason = _tls_reason(exc) or _short(f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__)
        return Fetched("error", None, None, reason, hops[-1])
    except ssl.SSLError as exc:
        return Fetched("error", None, None, _tls_reason(exc) or "tls", hops[-1])
