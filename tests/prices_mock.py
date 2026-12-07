"""A ``MockTransport`` for the shop-page fetch tests.

``httpx.Response(200, text=...)`` reads its body at construction, so ``aiter_raw`` would raise
``StreamConsumed``. The fetch reads the raw stream (it decompresses with a cap itself), so this
transport hands such a response back with its raw bytes as a fresh stream, as a real server
response arrives.
"""

from __future__ import annotations

import httpx


class StreamingMockTransport(httpx.MockTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if isinstance(response.stream, httpx.ByteStream):
            raw = b"".join(response.stream)
            response = httpx.Response(
                response.status_code, headers=response.headers, stream=httpx.ByteStream(raw), request=request,
            )
        return response
