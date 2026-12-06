"""The per-shop offers of a hotline.ua product page, read from its server-rendered Nuxt state.

The page carries ``window.__NUXT__=(function(a,b,...){...;return {...}}(arg1,arg2,...))``. Repeated
values are hoisted into the function's parameters, so a node may read ``price:S`` where ``S`` is
the n-th parameter and its value the n-th argument. This module tokenizes that literal text,
resolves bare identifiers through the parameter map and never evaluates JavaScript. Anything
that is not a plain literal (calls, operators, functions) is skipped as opaque.

The offers are the ``node`` objects of the ``edges`` lists whose node has a ``conversionUrl``
(``state.product.offers.edges[].node`` on the probed page).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from bambu_mcp.prices.extract import parse_price

__all__ = ["ShopOffer", "offers"]

_BASE = "https://hotline.ua"
_NEW = frozenset({"новый", "новий", "new"})
_MARKER = "window.__NUXT__"
_START_RE = re.compile(r"window\.__NUXT__\s*=\s*\(\s*function\s*\(([^)]{0,20000})\)\s*\{")
# Bounds against hostile pages (a 3 MB body is allowed by fetch). The probed page (470 KB) has
# 270 parameters and 2 946 values. MAX_VALUES caps the materialised tree: at the cap the most
# expensive shape measured ({a:1} objects) peaks at about 11 MB (tracemalloc). Numbers are
# floats, not Decimals, for the same reason. Above any bound, or nested deeper: None.
MAX_PARAMS = 5_000
MAX_VALUES = 100_000
MAX_DEPTH = 64
_TOKEN_RE = re.compile(
    r"""\s*(?:
      (?P<q>["'])
     |(?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
     |(?P<id>[A-Za-z_$][\w$]*)
     |(?P<p>[{}\[\]():,;])
     |(?P<other>\S)
    )""",
    re.S | re.X,
)
_JS_ESCAPES = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "0": "\0"}


@dataclass(frozen=True)
class ShopOffer:
    """One shop's offer on a hotline product page. ``price`` is in UAH (usually whole hryvnias)."""

    shop: str
    website: str | None
    price: Decimal
    url: str  # absolute hotline /go/price/<id>/ link
    shipping: str | None
    condition: str | None


class _Opaque:
    """A value that is not a plain literal (a call, an expression, a function)."""

    def __repr__(self) -> str:
        return "<opaque>"


OPAQUE = _Opaque()


@dataclass(frozen=True)
class _Ref:
    """A bare identifier in the body, resolved through the parameter map later."""

    name: str


class _Truncated(Exception):
    """The text ended inside a value (or a string never closes)."""


class _TooLarge(Exception):
    """The state is bigger or deeper than the bounds allow."""


def _string_end(text: str, start: int, quote: str) -> int:
    """The index after the quote that closes a string whose body starts at ``start``, or -1.

    A plain ``find`` loop: a regex with a repeated group keeps a backtracking mark per
    repetition, about 190 MB for 3 MB of escaped quotes that never close.
    """
    pos = start
    while True:
        end = text.find(quote, pos)
        if end < 0:
            return -1
        slashes = end
        while slashes > start and text[slashes - 1] == "\\":
            slashes -= 1
        if (end - slashes) % 2 == 0:
            return end + 1
        pos = end + 1


class _Tokens:
    """A token stream with one token of lookahead. Tokens are ``(kind, text)``.

    Linear in the text: each token is matched once from its position. A string that never
    closes ends the stream with ``_Truncated`` (nothing after it can be trusted) instead of
    being retried from every later character.
    """

    def __init__(self, text: str, pos: int) -> None:
        self._text = text
        self._pos = pos
        self._next: tuple[str, str] | None = None
        self.values = 0  # values materialised so far, bounded by MAX_VALUES
        self._advance()

    def _advance(self) -> None:
        match = _TOKEN_RE.match(self._text, self._pos)
        if match is None or match.lastgroup is None:
            self._next = None
            self._pos = len(self._text)
            return
        kind = match.lastgroup
        if kind == "q":
            end = _string_end(self._text, match.end(), match.group("q"))
            if end < 0:
                self._next = None
                self._pos = len(self._text)
                raise _Truncated
            self._next = ("str", self._text[match.start("q") : end])
            self._pos = end
            return
        self._next = (kind, match.group(kind))
        self._pos = match.end()

    def count(self) -> None:
        self.values += 1
        if self.values > MAX_VALUES:
            raise _TooLarge

    def peek(self) -> tuple[str, str] | None:
        return self._next

    def take(self) -> tuple[str, str]:
        token = self._next
        if token is None:
            raise _Truncated
        self._advance()
        return token


def _decode_string(raw: str) -> str:
    """A JS string literal. JSON first (``\\uXXXX``, ``\\/``), then the JS-only escapes."""
    if raw[0] == '"':
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    body = raw[1:-1]

    def unescape(m: re.Match[str]) -> str:
        esc = m.group(1)
        if esc[0] == "u":
            return chr(int(esc[1:], 16))
        if esc[0] == "x":
            return chr(int(esc[1:], 16))
        return _JS_ESCAPES.get(esc, esc)

    return re.sub(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", unescape, body, flags=re.S)


def _number(text: str) -> float | _Opaque:
    """A number as a float (24 bytes, a Decimal is 104). Prices are read back via ``repr``."""
    try:
        value = float(text)
    except ValueError:
        return OPAQUE
    return value if math.isfinite(value) else OPAQUE


_CLOSERS = frozenset({",", "}", "]", ")", ";"})


def _skip_rest(tokens: _Tokens) -> None:
    """Skip the rest of an expression up to a closer at depth 0 (not consumed)."""
    depth = 0
    while True:
        token = tokens.peek()
        if token is None:
            raise _Truncated
        kind, text = token
        if kind == "p":
            if text in "{[(":
                depth += 1
            elif text in "}])":
                if depth == 0:
                    return
                depth -= 1
            elif depth == 0 and text in ",;":
                return
        tokens.take()


def _value(tokens: _Tokens, depth: int = 0) -> Any:
    """Parse one value. Literals become Python values, identifiers ``_Ref``, the rest ``OPAQUE``."""
    if depth > MAX_DEPTH:
        raise _TooLarge
    tokens.count()
    kind, text = tokens.take()
    if kind == "str":
        value: Any = _decode_string(text)
    elif kind == "num":
        value = _number(text)
    elif kind == "other" and text == "-" and (tokens.peek() or ("", ""))[0] == "num":
        value = _number("-" + tokens.take()[1])
    elif kind == "id":
        if text == "true":
            value = True
        elif text == "false":
            value = False
        elif text in ("null", "undefined"):
            value = None
        elif text == "void" and tokens.peek() == ("num", "0"):
            tokens.take()
            value = None
        else:
            value = _Ref(text)
    elif kind == "p" and text == "{":
        value = _object(tokens, depth + 1)
    elif kind == "p" and text == "[":
        value = _array(tokens, depth + 1)
    elif kind == "other" and text == "!" and tokens.peek() in (("num", "0"), ("num", "1")):
        value = tokens.take()[1] == "0"  # minified true / false
    else:
        if kind == "p" and text == "(":
            _skip_rest(tokens)
            tokens.take()  # its ')'
        _skip_rest(tokens)
        return OPAQUE
    nxt = tokens.peek()
    if nxt is None:
        raise _Truncated
    if not (nxt[0] == "p" and nxt[1] in _CLOSERS):
        _skip_rest(tokens)  # a call, a member access or an operator follows: not a plain literal
        return OPAQUE
    return value


def _object(tokens: _Tokens, depth: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    while True:
        kind, text = tokens.take()
        if kind == "p" and text == "}":
            return out
        if kind == "p" and text == ",":
            continue
        if kind in ("id", "num") or kind == "str":
            key = _decode_string(text) if kind == "str" else text
            if tokens.peek() == ("p", ":"):
                tokens.take()
                out[key] = _value(tokens, depth)
                continue
        _skip_rest(tokens)  # shorthand, spread, getter or method: skipped


def _array(tokens: _Tokens, depth: int) -> list[Any]:
    out: list[Any] = []
    while True:
        token = tokens.peek()
        if token is None:
            raise _Truncated
        if token == ("p", "]"):
            tokens.take()
            return out
        if token == ("p", ","):
            tokens.take()
            continue
        out.append(_value(tokens, depth))


def _arguments(tokens: _Tokens) -> list[Any]:
    """The IIFE's argument list, after its ``(``. Raises ``_Truncated`` without the ``)``."""
    out: list[Any] = []
    while True:
        token = tokens.peek()
        if token is None:
            raise _Truncated
        if token == ("p", ")"):
            tokens.take()
            return out
        if token == ("p", ","):
            tokens.take()
            continue
        if len(out) >= MAX_PARAMS:
            raise _TooLarge
        out.append(_value(tokens))


def _skip_to_return(tokens: _Tokens) -> None:
    """Skip the statements before the body's top-level ``return`` (e.g. ``bo[0]="..."``)."""
    depth = 0
    while True:
        kind, text = tokens.take()
        if kind == "p" and text in "{[(":
            depth += 1
        elif kind == "p" and text in "}])":
            depth -= 1
            if depth < 0:
                raise _Truncated  # the body ended without a return
        elif depth == 0 and (kind, text) == ("id", "return"):
            return


def _state(html: str) -> tuple[Any, dict[str, Any]] | None:
    """The returned state tree (with ``_Ref`` leaves) and the parameter map, or None."""
    at = html.find(_MARKER)
    start = _START_RE.match(html, at) if at >= 0 else None
    if start is None:
        return None
    names = [n.strip() for n in start.group(1).split(",") if n.strip()]
    if len(names) > MAX_PARAMS:
        return None
    try:
        tokens = _Tokens(html, start.end())
        _skip_to_return(tokens)
        tree = _value(tokens)
        # The function body ends: optional ';', then '}' and the argument list's '('.
        if tokens.peek() == ("p", ";"):
            tokens.take()
        if tokens.take() != ("p", "}"):
            return None
        if tokens.take() != ("p", "("):
            return None
        args = _arguments(tokens)
    except (_Truncated, _TooLarge, RecursionError, ValueError):
        return None
    if len(args) < len(names):
        return None
    return tree, dict(zip(names, args))


def _resolve(value: Any, params: dict[str, Any]) -> Any:
    if isinstance(value, _Ref):
        return params.get(value.name, OPAQUE)
    return value


def _nodes(tree: Any) -> Iterator[dict[str, Any]]:
    """Every ``node`` of an ``edges`` list that carries a ``conversionUrl``."""
    stack = [tree]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            edges = item.get("edges")
            if isinstance(edges, list):
                for edge in edges:
                    node = edge.get("node") if isinstance(edge, dict) else None
                    if isinstance(node, dict) and "conversionUrl" in node:
                        yield node
            stack.extend(v for v in item.values() if isinstance(v, (dict, list)))
        elif isinstance(item, list):
            stack.extend(v for v in item if isinstance(v, (dict, list)))


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _offer(node: dict[str, Any], params: dict[str, Any]) -> ShopOffer | None:
    get = lambda key: _resolve(node.get(key), params)  # noqa: E731
    visible, raw_condition = get("visible"), get("condition")
    if visible is False or visible is OPAQUE or raw_condition is OPAQUE:
        return None  # hidden, or a field that cannot be read: not trusted
    condition = _text(raw_condition)
    if condition is not None and condition.lower() not in _NEW:
        return None
    shop = _text(get("firmTitle"))
    url = _text(get("conversionUrl"))
    raw_price = get("price")
    if isinstance(raw_price, float):
        price = Decimal(repr(raw_price))
        price = price if price > 0 else None
    else:
        price = parse_price(raw_price)
    if shop is None or url is None or price is None:
        return None
    if url.startswith("/"):
        url = _BASE + url
    elif not url.startswith(_BASE + "/"):
        return None  # only hotline's own links are opened
    extra = get("firmExtraInfo")
    website = _text(_resolve(extra.get("website"), params)) if isinstance(extra, dict) else None
    website = website or _text(get("website"))
    return ShopOffer(shop, website, price, url, _text(get("shipping")), condition)


def offers(html: str) -> list[ShopOffer] | None:
    """The page's per-shop offers, cheapest first: visible and new only.

    None when the page has no ``__NUXT__`` state, the state is cut short or it has no offer
    list. The caller then keeps the ``AggregateOffer`` low/high/count.
    """
    parsed = _state(html)
    if parsed is None:
        return None
    tree, params = parsed
    nodes = list(_nodes(tree))
    if not nodes:
        return None
    seen: set[str] = set()
    out: list[ShopOffer] = []
    for node in nodes:
        offer = _offer(node, params)
        if offer is None or offer.url in seen:
            continue
        seen.add(offer.url)
        out.append(offer)
    return sorted(out, key=lambda o: (o.price, o.shop))
