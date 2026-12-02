"""The tab's catalogue reads: the lines list for the picker and one line in full."""

from bambu_mcp.catalogue.local import catalogue_for
from test_app_spools import APP, api  # noqa: F401 - the tab API fixture


def test_lines_list(api):
    r = api.get("/v1/catalogue/lines", headers=APP)
    assert r.status_code == 200
    lines = r.json()["lines"]
    assert len(lines) == len(catalogue_for(api.store).lines)
    assert {"id": "sunlu-petg", "brand": "SUNLU", "name": "PETG", "material": "PETG", "tags": [],
            "local": False} in lines
    assert len(r.content) < 32 * 1024


def test_lines_list_includes_local_lines(api):
    api.store.put_local_line("my-petg", {"brand": "Mine", "name": "PETG", "material": "PETG"})
    lines = {x["id"]: x for x in api.get("/v1/catalogue/lines", headers=APP).json()["lines"]}
    assert lines["my-petg"]["local"] is True


def test_one_line_in_full(api):
    r = api.get("/v1/catalogue/lines/sunlu-petg", headers=APP)
    assert r.status_code == 200
    line = r.json()
    assert line["id"] == "sunlu-petg" and line["verified"] is False
    assert line["reference"]["nozzle_c"] == [240, 260] and line["values"] == {}
    assert line["tips"] and line["sources"]


def test_unknown_line_404_in_russian(api):
    r = api.get("/v1/catalogue/lines/nope", headers=APP)
    assert r.status_code == 404 and r.json() == {"error": "линейка nope не найдена"}


def test_lines_need_the_app_token(api):
    assert api.get("/v1/catalogue/lines").status_code in (401, 403)
    assert api.get("/v1/catalogue/lines/sunlu-petg").status_code in (401, 403)
