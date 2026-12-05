"""The tab's shop prices under ``/v1/`` (plan 2026-12-05-prices, Task 6). Answers are in Russian.

The router's client waits 5 seconds, a shop page may take 20. So adding a link starts its first
check in the background, and «Проверить сейчас» waits ``CHECK_WAIT_S`` for the result, then
answers 202 while the check goes on: the next ``/v1/prices`` read shows it (``checking``).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.prices.track import PriceRefused, PriceTracker, check_entry, link_entry, prices_view
from bambu_mcp.spool_edit import COLOUR_SLUG_RE
from bambu_mcp.store.db import Store

CHECK_WAIT_S = 3.0
LINK_FIELDS = {"line_id", "url", "colour_slug", "net_g", "manual"}
PRICE_FIELDS = {"price_uah", "in_stock"}
UNAVAILABLE = "Цены сейчас недоступны"
_STATUS = {"no_link": 404, "too_soon": 409, "busy": 409, "off": 409, "manual": 409, "readable": 409,
           "duplicate": 409}


def _refused(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status)


def _refusal(exc: PriceRefused) -> JSONResponse:
    return _refused(_STATUS.get(exc.code, 400), exc.text)


async def _body(request: Request) -> dict[str, Any] | None:
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else {}
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _slug(value: object) -> bool:
    return isinstance(value, str) and COLOUR_SLUG_RE.fullmatch(value) is not None


def price_routes(service: Any, store: Store) -> list[Route]:
    def tracker() -> PriceTracker | None:
        found = getattr(service, "prices", None)
        return found if isinstance(found, PriceTracker) else None

    def entry(link_id: int) -> dict[str, Any] | None:
        link = store.price_link(link_id)
        if link is None:
            return None
        line = catalogue_for(store).lines.get(link.line_id)
        prices = tracker()
        return link_entry(store, link, line, None, datetime.now(UTC), prices.checking() if prices else ())

    async def view(request: Request) -> Response:
        line_id, colour = request.query_params.get("line_id"), request.query_params.get("colour_slug") or None
        if not _slug(line_id) or (colour is not None and not _slug(colour)):
            return _refused(400, "Не понял, какая линейка и какой цвет")
        spool = None
        raw_spool = request.query_params.get("spool_id") or None
        if raw_spool is not None:  # per kg with the spool's kind, as its card and the list badge count it
            if not raw_spool.isascii() or not raw_spool.isdigit():
                return _refused(400, "Не понял, какая катушка")
            # A spool deleted while its card is open is ignored: the section still shows the line.
            spool = next((s for s in store.spools(active_only=False) if s.id == int(raw_spool)), None)
        prices = tracker()
        return JSONResponse(prices_view(store, catalogue_for(store), line_id, colour, datetime.now(UTC),
                                        spool=spool, checking=prices.checking() if prices else ()))

    async def add(request: Request) -> Response:
        prices = tracker()
        if prices is None:
            return _refused(409, UNAVAILABLE)
        body = await _body(request)
        if body is None or not set(body) <= LINK_FIELDS:
            return _refused(400, "Не понял ссылку")
        manual = body.get("manual", False)
        try:
            link = prices.add_link(body.get("line_id"), body.get("url"), colour_slug=body.get("colour_slug") or None,
                                   net_g=body.get("net_g"), manual=manual)
        except PriceRefused as exc:
            return _refusal(exc)
        checking = False
        if not link.manual and prices.available:
            try:
                prices.start_check(link.id)  # in the background: the first price shows at the next read
                checking = True
            except PriceRefused:
                pass
        return JSONResponse({"link": entry(link.id), "checking": checking})

    async def remove(request: Request) -> Response:
        prices = tracker()
        if prices is None:
            return _refused(409, UNAVAILABLE)
        try:
            prices.remove_link(request.path_params["link_id"])
        except PriceRefused as exc:
            return _refusal(exc)
        return JSONResponse({"removed": True})

    async def check(request: Request) -> Response:
        prices = tracker()
        if prices is None:
            return _refused(409, UNAVAILABLE)
        link_id = request.path_params["link_id"]
        try:
            task = prices.start_check(link_id)
        except PriceRefused as exc:
            return _refusal(exc)
        done, _ = await asyncio.wait({task}, timeout=CHECK_WAIT_S)
        if not done:
            return JSONResponse({"pending": True, "link": entry(link_id)}, status_code=202)
        try:
            result = task.result()
        except Exception:  # logged by the tracker's task: the tab gets a plain answer
            return _refused(400, "Проверка не удалась, подробности в журнале сервиса")
        return JSONResponse({"check": check_entry(result), "link": entry(link_id)})

    async def price(request: Request) -> Response:
        prices = tracker()
        if prices is None:
            return _refused(409, UNAVAILABLE)
        body = await _body(request)
        if body is None or not set(body) <= PRICE_FIELDS or "price_uah" not in body:
            return _refused(400, "Не понял цену")
        try:
            result = prices.record_price(request.path_params["link_id"], body["price_uah"], body.get("in_stock"))
        except PriceRefused as exc:
            return _refusal(exc)
        return JSONResponse({"check": check_entry(result), "link": entry(result.link_id)})

    return [
        Route("/v1/prices", view, methods=["GET"]),
        Route("/v1/price-links", add, methods=["POST"]),
        Route("/v1/price-links/{link_id:int}/remove", remove, methods=["POST"]),
        Route("/v1/price-links/{link_id:int}/check", check, methods=["POST"]),
        Route("/v1/price-links/{link_id:int}/price", price, methods=["POST"]),
    ]
