"""The tab's spool inventory and slot control under ``/v1/`` (design 2026-11-28, 16.4, 16.5).

A printer write happens only here on the owner's press, only while the printer is idle, through
``spools.load_tray`` (sent once). While it prints, a put changes only our mapping. Answers are in
Russian for the tab.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from bambu_mcp.catalogue import Catalogue
from bambu_mcp.catalogue.local import catalogue_for
from bambu_mcp.config import Settings
from bambu_mcp.materials import material_key, material_of, materials, preset_name
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY
from bambu_mcp.proposal import slot_number, slot_position
from bambu_mcp.prices.track import PriceIndex
from bambu_mcp.spool_card import BadgeReader, card, spool_entry
from bambu_mcp.spool_edit import NET_MAX, NET_MIN, PRICE_MAX, KbRefused, check_kb_fields, finite_number, label_text
from bambu_mcp.spools import RU, SPOOL_HEX_RE, SpoolRefused, load_tray
from bambu_mcp.store.db import Store
from bambu_mcp.store.models import Spool
from bambu_mcp.weighing import WeighRefused, weigh

log = logging.getLogger(__name__)


def slot_in_use(state: Any, settings: Settings) -> int | None:
    """The owner's number of the slot feeding a print now, None when nothing prints."""
    if state.gcode_state not in settings.profile.stoppable_states:
        return None
    tray = getattr(state, "tray_now", None)
    if isinstance(tray, int) and 0 <= tray <= 15:
        return tray + 1
    return 0 if tray == 254 else None


def inventory(store: Store, settings: Settings, everything: bool, service: Any) -> dict[str, Any]:
    every = store.spools(active_only=False)
    listed = materials(settings.profile, every)
    mappings = store.all_slot_mappings()
    badges = BadgeReader(store, settings, service)
    catalogue = badges.loaded_catalogue()  # None when the knowledge base is broken: own tares only
    shown = [s for s in every if everything or s.active]
    prices = PriceIndex(store, catalogue)
    defaults: dict[str, dict[str, Any]] = {}
    for s in every:  # by id: the newest spool of a material wins, retired ones included
        key = material_key(s, settings.profile)
        if key is not None:
            defaults[key] = {"brand": s.brand, "price": round(s.price_uah, 2), "net_g": s.net_g}
    return {
        "spools": [spool_entry(s, mappings.get(s.id, []), settings, listed, catalogue, badges(s), prices.cheaper_pct(s))
                   for s in shown],
        "materials": [{"key": m.key, "label": m.label, "type": m.tray_type} for m in listed],
        "defaults": defaults,
    }


def _refused(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status)


async def _body(request: Request) -> dict[str, Any] | None:
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else {}
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


_number = finite_number  # the checks the MCP spool tools share (spool_edit)
_text = label_text


class _Bad(Exception):
    pass


FIELD_NAMES = {"brand": "бренд", "material": "материал", "color_name": "название цвета", "color_hex": "цвет",
               "price": "цена", "net_g": "вес катушки"}


def _fields(body: dict[str, Any], store: Store, settings: Settings, current: Spool | None) -> dict[str, Any]:
    """Store fields from the tab's body. A new spool needs them all. _Bad with the reason."""
    out: dict[str, Any] = {}
    needed = ("brand", "material", "color_name", "color_hex", "price", "net_g") if current is None else ()
    missing = [FIELD_NAMES[name] for name in needed if name not in body]
    if missing:
        raise _Bad(f"не хватает полей катушки: {', '.join(missing)}")
    if "brand" in body:
        out["brand"] = _text(body["brand"]) or _raise("бренд: от 1 до 40 знаков")
    if "color_name" in body:
        out["color_name"] = _text(body["color_name"]) or _raise("название цвета: от 1 до 40 знаков")
    if "color_hex" in body:
        hex_ = body["color_hex"]
        if not (isinstance(hex_, str) and SPOOL_HEX_RE.fullmatch(hex_)):
            raise _Bad("цвет должен быть #RRGGBB")
        out["color_hex"] = hex_.upper()
    if "price" in body:
        price = _number(body["price"], 0, PRICE_MAX)
        out["price_uah"] = price if price is not None else _raise("цена: число от 0")
    if "net_g" in body:
        net = _number(body["net_g"], NET_MIN, NET_MAX)
        out["net_g"] = net if net is not None else _raise("вес катушки: от 1 до 10000 г")
    net_g = out.get("net_g", current.net_g if current else None)
    if "remaining_g" in body:
        left = _number(body["remaining_g"], 0, net_g or 0)
        out["remaining_g"] = left if left is not None else _raise("осталось: от 0 до веса катушки")
    elif current is not None and "net_g" in out and current.remaining_g > out["net_g"]:
        out["remaining_g"] = out["net_g"]
    if "material" in body:
        try:
            material = material_of(str(body["material"]), settings.profile, store.spools(active_only=False))
        except KeyError:
            raise _Bad("такого материала нет") from None
        out.update(material=material.tray_type, filament_preset=preset_name(material, settings.profile),
                   tray_info_idx=material.tray_info_idx, nozzle_temp_min=material.nozzle_min,
                   nozzle_temp_max=material.nozzle_max)
    if "active" in body:
        if not isinstance(body["active"], bool):
            raise _Bad("active: да или нет")
        out["active"] = body["active"]
    if current is not None:  # the knowledge-base fields and clear: the same checks as MCP update_spool
        try:
            out.update(check_kb_fields(body, store, _catalogue_if_needed(body, store), current))
        except KbRefused as exc:
            raise _Bad(str(exc)) from None
    return out


KB_BROKEN_EDIT = "база филаментов сейчас не читается, линейку не сменить. Подробности в журнале сервиса"


def _catalogue_if_needed(body: dict[str, Any], store: Store) -> Catalogue | None:
    """The catalogue only for an edit that names a line or a kind (the only checks that read it): a broken local
    knowledge base must not stop an edit of price or grams."""
    if body.get("line_id") is None and body.get("spool_kind") is None:
        return None
    try:
        return catalogue_for(store)
    except Exception:
        log.exception("spool edit: the catalogue could not be read")
        raise _Bad(KB_BROKEN_EDIT) from None


def _raise(reason: str) -> Any:
    raise _Bad(reason)


# The tab's last «Добавить» requests, {the sheet's key: spool id}: one repeated after a late answer adds nothing.
ADD_KEYS_META = "spool_add_keys"
ADD_KEYS_KEPT = 20
ADD_KEY_RE = re.compile(r"[A-Za-z0-9-]{1,64}", re.ASCII)


def _made_spools(store: Store) -> dict[str, int]:
    try:
        made = json.loads(store.get_meta(ADD_KEYS_META) or "{}")
    except ValueError:
        return {}
    return made if isinstance(made, dict) else {}


def spool_routes(service: Any, store: Store, settings: Settings) -> list[Route]:
    profile = settings.profile

    def entry(spool_id: int) -> dict[str, Any]:
        every = store.spools(active_only=False)
        spool = next(s for s in every if s.id == spool_id)
        badges = BadgeReader(store, settings, service)
        catalogue = badges.loaded_catalogue()
        return spool_entry(spool, store.spool_slots(spool_id), settings, materials(profile, every),
                           catalogue, badges(spool), PriceIndex(store, catalogue).cheaper_pct(spool))

    async def list_spools(request: Request) -> Response:
        return JSONResponse(inventory(store, settings, request.query_params.get("all") == "1", service))

    async def one_spool(request: Request) -> Response:
        spool_id = request.path_params["spool_id"]
        spool = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
        if spool is None:
            return _refused(404, "нет такой катушки")
        return JSONResponse(card(spool, store, settings, service))

    async def add(request: Request) -> Response:
        body = await _body(request)
        if body is None:
            return _refused(422, "не понял катушку")
        try:
            f = _fields(body, store, settings, None)
        except _Bad as exc:
            return _refused(422, str(exc))
        key = body.get("key")
        if key is not None and not (isinstance(key, str) and ADD_KEY_RE.fullmatch(key)):
            return _refused(422, "не понял запрос")
        with store.transaction():
            made = _made_spools(store)
            if key in made:  # the tab gave up waiting and asked again, maybe with a field changed
                current = next(s for s in store.spools(active_only=False) if s.id == made[key])
                changed = {k: v for k, v in f.items() if getattr(current, k) != v}
                if "net_g" in changed:
                    changed["remaining_g"] = changed["net_g"]
                store.update_spool(current.id, **changed)
                return JSONResponse(entry(current.id))
            spool_id = store.add_spool(
                f["brand"], f["material"], f["color_name"], f["color_hex"], f["filament_preset"], f["price_uah"],
                f["net_g"], tray_info_idx=f["tray_info_idx"], nozzle_temp_min=f["nozzle_temp_min"],
                nozzle_temp_max=f["nozzle_temp_max"])
            if key is not None:
                recent = [*made.items(), (key, spool_id)][-ADD_KEYS_KEPT:]
                store.set_meta(ADD_KEYS_META, json.dumps(dict(recent)))
        return JSONResponse(entry(spool_id))

    async def edit(request: Request) -> Response:
        spool_id = request.path_params["spool_id"]
        current = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
        if current is None:
            return _refused(404, "нет такой катушки")
        body = await _body(request)
        if body is None:
            return _refused(422, "не понял катушку")
        try:
            f = _fields(body, store, settings, current)
        except _Bad as exc:
            return _refused(422, str(exc))
        active = f.pop("active", None)
        retire = active is False
        if active is True:
            f["active"] = True
        if retire:
            in_use = slot_in_use(service.state, settings)
            if in_use is not None and in_use in {slot_number(a, s) for a, s in store.spool_slots(spool_id)}:
                return _refused(409, "катушка печатает сейчас")
        with store.transaction():
            if f:
                store.update_spool(spool_id, **f)
            if retire:
                store.retire_spool(spool_id)
        service.check_low_stock()
        return JSONResponse(entry(spool_id))

    async def weigh_spool(request: Request) -> Response:
        spool_id = request.path_params["spool_id"]
        body = await _body(request)
        gross = _number(body.get("gross_g"), float("-inf"), float("inf")) if body is not None else None
        if gross is None:
            return _refused(400, "вес: число в граммах")
        try:
            result = weigh(store, catalogue_for(store), settings, spool_id, gross, datetime.now(UTC))
        except KeyError:
            return _refused(404, "нет такой катушки")
        except WeighRefused as exc:
            return _refused(409, exc.ru or exc.reason)
        service.check_low_stock()
        # The tab shows the note only with ``warn``, and every note is one to read.
        return JSONResponse({"spool": entry(spool_id), "warn": bool(result.note_ru), "note": result.note_ru})

    def position(number: int) -> tuple[int, int] | None:
        try:
            ams, slot = slot_position(number, profile.max_slot_number)
        except ValueError:
            return None
        if (ams, slot) == (EXTERNAL_AMS, EXTERNAL_TRAY) and not profile.external_spool:
            return None
        return ams, slot

    def tips_of(spool: Spool) -> list[str]:
        """The spool line's tips, read after the placement: optional, never fails the put."""
        try:
            return list(catalogue_for(store).tips(spool.line_id))
        except Exception:
            log.exception("slot put: the tips of spool %d failed, answered without them", spool.id)
            return []

    async def put(request: Request) -> Response:
        number = request.path_params["slot"]
        where = position(number)
        if where is None:
            return _refused(422, RU["bad_slot"])
        body = await _body(request)
        if body is None or "spool_id" not in body:
            return _refused(422, "не понял, какую катушку")
        spool_id = body["spool_id"]
        if spool_id is not None and (isinstance(spool_id, bool) or not isinstance(spool_id, int)):
            return _refused(422, "не понял, какую катушку")
        if slot_in_use(service.state, settings) == number:
            return _refused(409, "слот печатает сейчас")
        answer = {"slot": number, "spool_id": spool_id, "sent": False, "why": None, "tips": []}
        if spool_id is None:
            store.place_spool(*where, None)
            return JSONResponse(answer)
        spool = next((s for s in store.spools(active_only=False) if s.id == spool_id), None)
        if spool is None:
            return _refused(404, "нет такой катушки")
        if not spool.active:
            return _refused(422, "катушка убрана со склада, сначала верни её")
        feeding = slot_in_use(service.state, settings)
        if feeding is not None and feeding in {slot_number(a, s) for a, s in store.spool_slots(spool_id)}:
            where = "с внешней катушки" if feeding == 0 else f"из слота {feeding}"
            return _refused(409, f"№{spool_id} сейчас печатает {where}")
        if service.state.gcode_state not in profile.idle_states:
            store.place_spool(*where, spool_id)
            return JSONResponse({**answer, "why": RU["busy"], "tips": tips_of(spool)})
        try:
            load_tray(service, store, profile, spool, *where, place=True)
        except SpoolRefused as exc:
            if exc.code == "no_unit":  # no such unit installed: nothing to map
                return _refused(409, RU["no_unit"])
            store.place_spool(*where, spool_id)
            return JSONResponse({**answer, "why": RU.get(exc.code, exc.reason), "tips": tips_of(spool)})
        return JSONResponse({**answer, "sent": True, "tips": tips_of(spool)})

    async def send(request: Request) -> Response:
        where = position(request.path_params["slot"])
        if where is None:
            return _refused(422, RU["bad_slot"])
        spool = store.slot_spool(*where)
        if spool is None:
            return _refused(404, "в слоте нет катушки")
        try:
            load_tray(service, store, profile, spool, *where, place=False)
        except SpoolRefused as exc:
            if exc.code == "busy":
                return _refused(409, "Принтер занят, отправить можно после печати.")
            return _refused(409, RU.get(exc.code, exc.reason))
        return JSONResponse({"sent": True})

    return [
        Route("/v1/spools", list_spools, methods=["GET"]),
        Route("/v1/spools", add, methods=["POST"]),
        Route("/v1/spools/{spool_id:int}", one_spool, methods=["GET"]),
        Route("/v1/spools/{spool_id:int}", edit, methods=["POST"]),
        Route("/v1/spools/{spool_id:int}/weigh", weigh_spool, methods=["POST"]),
        Route("/v1/slots/{slot:int}", put, methods=["POST"]),
        Route("/v1/slots/{slot:int}/send", send, methods=["POST"]),
    ]

