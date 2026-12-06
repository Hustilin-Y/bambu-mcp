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


# -- a line's calibration history (print tab v2 step 7) -----------------------------------------------------

def _cal(store, day, values, scope="line", key="", nozzle="0.4", kind="standard", notes=None):
    from datetime import UTC, date, datetime
    return store.add_calibration("sunlu-petg", scope, key, "Bambu Lab P2S", nozzle, kind, values, "flow rate",
                                 date.fromisoformat(day), notes, datetime.fromisoformat(day + "T12:00:00").replace(tzinfo=UTC))


def test_calibrations_empty(api):
    r = api.get("/v1/catalogue/lines/sunlu-petg/calibrations", headers=APP)
    assert r.status_code == 200 and r.json() == {"line_id": "sunlu-petg", "calibrations": []}


def test_calibrations_newest_first_with_replaced_and_labels(api):
    old = _cal(api.store, "2026-12-01", {"pressure_advance": 0.03, "filament_flow_ratio": 0.97})
    _cal(api.store, "2026-12-02", {"nozzle_temperature": 245}, scope="colour", key="jet-black", kind="high-flow")
    _cal(api.store, "2026-12-03", {"filament_flow_ratio": 0.98, "textured_plate_temp": 75}, notes="new roll")
    got = api.get("/v1/catalogue/lines/sunlu-petg/calibrations", headers=APP).json()["calibrations"]
    assert [c["measured_on"] for c in got] == ["2026-12-03", "2026-12-02", "2026-12-01"]
    newest, colour, first = got
    assert newest["active"] and newest["replaced_on"] is None and newest["notes"] == "new roll"
    assert newest["scope_label"] == "вся линейка" and newest["nozzle"] == "0.4 мм, обычное"
    assert [r["key"] for r in newest["rows"]] == ["filament_flow_ratio", "textured_plate_temp"]
    assert newest["rows"][0] == {"key": "filament_flow_ratio", "label": "поток", "value": 0.98}
    assert colour["scope_label"] == "цвет jet-black" and colour["nozzle"] == "0.4 мм, высокопоточное"
    assert colour["active"] and colour["replaced_on"] is None  # another key: not replaced
    assert first["id"] == old.id and not first["active"] and first["replaced_on"] == "2026-12-03"
    assert [r["label"] for r in first["rows"]] == ["поток", "K"]


def test_calibration_switched_off_by_hand_has_no_replacement(api):
    c = _cal(api.store, "2026-12-01", {"pressure_advance": 0.03}, scope="spool", key="7")
    api.store.set_calibration_active(c.id, False)
    got = api.get("/v1/catalogue/lines/sunlu-petg/calibrations", headers=APP).json()["calibrations"]
    assert got[0]["scope_label"] == "катушка #7" and not got[0]["active"] and got[0]["replaced_on"] is None


def test_calibrations_need_the_app_token(api):
    assert api.get("/v1/catalogue/lines/sunlu-petg/calibrations").status_code in (401, 403)
