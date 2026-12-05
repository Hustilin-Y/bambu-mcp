"""The tab's catalogue reads under ``/v1/catalogue/`` (print tab v2 step 3, design 3): the compact
lines list for the line picker, one line in full and its calibration history (step 7). Answers are in Russian for the tab."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.spool_card import calibration_history, line_entry, lines_list
from bambu_mcp.store.db import Store


def catalogue_routes(store: Store) -> list[Route]:
    async def lines(request: Request) -> Response:
        return JSONResponse(lines_list(catalogue_for(store)))

    async def one_line(request: Request) -> Response:
        line_id = request.path_params["line_id"]
        line = catalogue_for(store).lines.get(line_id)
        if line is None:
            return JSONResponse({"error": f"линейка {line_id} не найдена"}, status_code=404)
        return JSONResponse(line_entry(line))

    async def calibrations(request: Request) -> Response:
        # A line gone from the catalogue keeps its history: the calibrations are read by id alone.
        line_id = request.path_params["line_id"]
        rows = store.calibrations(line_id, active_only=False)
        return JSONResponse({"line_id": line_id, "calibrations": calibration_history(rows)})

    return [
        Route("/v1/catalogue/lines", lines, methods=["GET"]),
        Route("/v1/catalogue/lines/{line_id}", one_line, methods=["GET"]),
        Route("/v1/catalogue/lines/{line_id}/calibrations", calibrations, methods=["GET"]),
    ]
