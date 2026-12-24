"""Russian Telegram texts and button layouts for print events."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from datetime import date, tzinfo
from zoneinfo import ZoneInfo

from bambu_mcp.cost import CostBreakdown, CurrencyMismatch, sum_costs
from bambu_mcp.evaluation import GOALS, broken_rules
from bambu_mcp.events import Event, EventKind
from bambu_mcp.manifest import Manifest, PlateInfo, parse_manifest
from bambu_mcp.notify import Button
from bambu_mcp.plate_check import PlateVerdict
from bambu_mcp.printer.hms import HmsTexts, describe, hms_code
from bambu_mcp.proposal import (
    EXTERNAL_LABEL,
    EXTERNAL_SLOT_NUMBER,
    MAX_SLOT_NUMBER,
    SlotChoice,
    UsableSlot,
    hint_overrides,
    job_material,
    slot_number,
    slot_words,
)
from bambu_mcp.rolemap import RoleFacts
from bambu_mcp.store.db import DEFAULT_CURRENCY
from bambu_mcp.store.models import Job, Plate, Spool, Tariff

DEFAULT_TZ = ZoneInfo("Europe/Kyiv")  # the service passes settings.timezone
DEFAULT_SYMBOL = DEFAULT_CURRENCY[1]  # the service passes the store's currency symbol
NO_NAME = "без названия"
END_UNKNOWN_TEXT = "Точное время окончания неизвестно: сервис не видел конец печати"
LOST_TITLE = "❌ Печать прервана, пока сервис не видел"
_BUTTON_TEXT_MAX = 64
_SPOOLS_PER_ROW = 2
_SLOTS_PER_ROW = 4
_GOALS_PER_ROW = 4
MAX_BUTTONS = 24  # per Telegram message (global constraints)
# The owner's emoji markup, one table: marks, line prefixes, goal buttons and the keycap
# digits that number the variants and the AMS slots (above 10: plain digits).
EMOJI: dict[str, str] = {
    "chosen": "✅",
    "failed": "❌",
    "printer": "🖨",
    "goal": "🎯",
    "explicit": "✍️",
    "variants": "📊",
    "time": "⏱",
    "weight": "⚖️",
    "money": "💰",
    "strength": "💪",
    "plastic": "🧵",
    "power": "⚡",
    "amort": "🛠",
    "evaluate": "🔍",
    "reset": "♻️",
    # goal buttons
    "balanced": "⚖️",
    "speed": "⚡",
    "quality": "✨",
    "cheap": "💸",
    "light": "🪶",
    "fit": "🎯",
    "watertight": "💧",
    # keycap digits
    "1": "1️⃣",
    "2": "2️⃣",
    "3": "3️⃣",
    "4": "4️⃣",
    "5": "5️⃣",
    "6": "6️⃣",
    "7": "7️⃣",
    "8": "8️⃣",
    "9": "9️⃣",
    "10": "🔟",
}
_GOAL_EMOJI = {"strength": EMOJI["strength"]}  # "strength" is also the table's strength mark
EVAL_BUTTON_TEXT = f"{EMOJI['evaluate']} Подобрать"
RESET_BUTTON_TEXT = f"{EMOJI['reset']} Сбросить мои настройки"
CHOSEN_MARK = f"{EMOJI['chosen']} "
# The external strand left in the head after a print from the external spool (printgate.manual_unload_needed).
UNLOAD_ASK_TEXT = (
    f"{EMOJI['plastic']} Последняя печать шла с внешней катушки. Принтер не может сам выгрузить эту нить: "
    "она остаётся в голове, и печать из AMS пойдёт ею.\n"
    "Вытащи нить внешней катушки из головы руками и нажми кнопку."
)
UNLOAD_BUTTON_TEXT = f"{EMOJI['chosen']} Вытащил"
UNLOAD_DONE_TEXT = f"{EMOJI['chosen']} Отметил: нити внешней катушки в голове нет, можно печатать из AMS."
UNLOAD_STALE_TEXT = "Эта кнопка уже не действует: источник нити с тех пор сменился."


def unload_buttons(at: int) -> list[list[Button]]:
    """«✅ Вытащил» (``feed:unloaded:<at>``): ``at`` names the external-feed record it clears."""
    return [[Button(f"feed:unloaded:{at}", UNLOAD_BUTTON_TEXT)]]


def keycap(n: int) -> str:
    """1️⃣ .. 🔟 for 1..10, the plain number above."""
    return EMOJI.get(str(n), str(n)) if 1 <= n <= 10 else str(n)


def goal_emoji(key: str) -> str:
    return _GOAL_EMOJI.get(key) or EMOJI[key]
# Characters the add-in's rich Markdown reads as formatting (multiclaude telegram.markdown_literal).
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_~=|\[\]$])")

_TITLES: dict[EventKind, str] = {
    EventKind.STARTED: "▶️ Печать началась",
    EventKind.FIRST_LAYER_DONE: "🧱 Первый слой готов",
    EventKind.HALFWAY: "🕐 Половина печати",
    EventKind.PAUSED: "⏸ Печать на паузе",
    EventKind.RESUMED: "▶️ Печать продолжена",
    EventKind.FINISHED: "✅ Печать завершена",
    EventKind.FAILED: "❌ Печать прервана ошибкой",
    EventKind.CANCELLED: "🛑 Печать отменена",
    EventKind.PLATE_COOLED: "🧊 Стол остыл, можно снимать",
}


def md_literal(text: str) -> str:
    """``text`` shown as written in the add-in's Markdown (job names, printer texts)."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MARKDOWN_SPECIAL.sub(r"\\\1", text)


def job_name(name: str | None) -> str:
    return md_literal(name) if name else NO_NAME


def fit_question(name: str | None) -> str:
    return f"Как села деталь «{job_name(name)}»?"


def failure_question(name: str | None, cancelled: bool) -> str:
    what = "отменена" if cancelled else "прервана"
    return f"Почему «{job_name(name)}» {what}? Причина попадёт в журнал печати."


# (code, button text): the codes are journal.FAILURE_REASONS, two buttons a row.
FAILURE_BUTTONS = (
    ("adhesion", "🧲 Отлипла от стола"),
    ("spaghetti", "🍝 Спагетти"),
    ("layer_shift", "↔️ Сдвиг слоёв"),
    ("extrusion", "🚱 Недоэкструзия / засор"),
    ("warping", "〰️ Коробление"),
    ("supports", "🏗 Поддержки"),
    ("filament", "🧵 Филамент"),
    ("owner", "✋ Отменил сам"),
    ("other", "❓ Другое"),
)


def failure_buttons(print_id: int) -> list[list[Button]]:
    buttons = [Button(f"fail:{print_id}:{code}", text) for code, text in FAILURE_BUTTONS]
    return [buttons[i:i + 2] for i in range(0, len(buttons), 2)]


# A print closed as interrupted unseen (IDLE or another job after a restart or a link drop):
# (code, button text) of the owner's answer, ``end:<print id>:<code>``.
UNSEEN_END_BUTTONS = (("finished", "Допечаталась"), ("interrupted", "Прервана"))
_UNSEEN_END_WORDS = {"finished": "допечаталась", "interrupted": "прервана"}


def unseen_end_question(name: str | None) -> str:
    return f"Печать «{job_name(name)}»: не видел, чем закончилась. Допечаталась или прервана?"


def unseen_end_buttons(print_id: int) -> list[list[Button]]:
    return [[Button(f"end:{print_id}:{code}", text) for code, text in UNSEEN_END_BUTTONS]]


def unseen_end_answer(name: str | None, code: str) -> str:
    return f"Печать «{job_name(name)}»: {_UNSEEN_END_WORDS[code]}"


def spool_question(name: str | None) -> str:
    return (
        f"С какой катушки печаталась «{job_name(name)}»? "
        "Граммы спишутся, только когда ты их укажешь."
    )


# -- money: the one cost formatter ------------------------------------------------

_MISMATCH_WORDS = {"spool": "катушка", "tariff": "тариф", "amortization": "амортизация"}


def money_text(amount: float, symbol: str) -> str:
    """``amount`` with two decimals and the escaped currency symbol: '14.45 €'."""
    return f"{amount:.2f} {md_literal(symbol)}"


def _number(value: float) -> str:
    """At most two decimals, no trailing zeros: 700, 733.33."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _mismatch_input(m: CurrencyMismatch) -> str:
    word = _MISMATCH_WORDS.get(m.kind)
    if word is None:
        return md_literal(m.input_name)
    if m.kind == "spool":
        return f"{word} {md_literal(m.ref)}"
    try:
        when = date.fromisoformat(m.ref).strftime("%d.%m.%Y")
    except ValueError:
        when = md_literal(m.ref)
    return f"{word} с {when}"


def render_cost_refused(m: CurrencyMismatch) -> str:
    return (
        f"Стоимость не посчитана: {_mismatch_input(m)} в {md_literal(m.currency)}, "
        f"а валюта сейчас {md_literal(m.expected)}. Пересчёта нет, задай это заново в {md_literal(m.expected)}"
    )


def render_cost_refused_short(m: CurrencyMismatch) -> str:
    """A refusal at a print's close: 'Стоимость не посчитана: тариф с 01.06.2024 в UAH, а печать в EUR'."""
    return (
        f"Стоимость не посчитана: {_mismatch_input(m)} в {md_literal(m.currency)}, "
        f"а печать в {md_literal(m.expected)}"
    )


def currency_label(currency: str | None, symbol: str, code: str | None) -> str:
    """The symbol to show for an amount in ``currency``: the current ``symbol``, or the amount's
    own ISO code when it is not the current currency ``code`` (nothing is converted)."""
    if code is not None and currency and currency != code:
        return currency
    return symbol


def render_cost(
    cost: CostBreakdown | CurrencyMismatch, symbol: str, *, start_now: bool = False, code: str | None = None
) -> list[str]:
    """The Russian cost lines: plastic, electricity, amortization, total. Markdown-escaped.

    ``start_now``: a predicted cost priced as if the print started now, which the
    electricity line says under a two-zone tariff. ``code``: the current currency. A cost
    recorded in another one shows its own ISO code, never the current ``symbol``.
    """
    if isinstance(cost, CurrencyMismatch):
        return [render_cost_refused(cost)]
    symbol = currency_label(cost.currency, symbol, code)
    sym = md_literal(symbol)
    lines = []
    if cost.plastic is None and cost.plastic_note:
        lines.append(f"{EMOJI['plastic']} пластик: граммы неизвестны, {md_literal(cost.plastic_note)}")
    elif cost.plastic is None:
        lines.append(f"{EMOJI['plastic']} пластик: цена неизвестна")
    elif cost.grams is not None and cost.price_per_kg is not None:
        lines.append(
            f"{EMOJI['plastic']} пластик {money_text(cost.plastic.amount, symbol)} "
            f"({_grams(cost.grams)} × {_number(cost.price_per_kg)} {sym}/кг)"
        )
    else:
        lines.append(f"{EMOJI['plastic']} пластик {money_text(cost.plastic.amount, symbol)}")
    if cost.power is None:
        lines.append(f"{EMOJI['time']} время неизвестно до нарезки")
    else:
        power = f"{EMOJI['power']} свет {money_text(cost.power.amount, symbol)}"
        if cost.kwh is not None and cost.power_rate is not None:
            rate = f"{cost.power_rate:.2f}" + (" в среднем" if cost.two_zone else "")
            when = ", если начать сейчас" if cost.two_zone and start_now else ""
            power += f" ({cost.kwh:.2f} кВт·ч × {rate}{when})"
        lines.append(power)
        if cost.amort is None:
            lines.append(f"{EMOJI['amort']} амортизация: не задана")
        elif cost.minutes is not None and cost.amort_rate is not None:
            lines.append(
                f"{EMOJI['amort']} амортизация {money_text(cost.amort.amount, symbol)} "
                f"({round(cost.minutes)} мин × {cost.amort_rate:.2f} {sym}/ч)"
            )
        else:
            lines.append(f"{EMOJI['amort']} амортизация {money_text(cost.amort.amount, symbol)}")
    lines.append(f"{EMOJI['money']} итого {money_text(cost.total.amount, symbol)}")
    return lines


def tariff_reminder(tariff: Tariff, symbol: str) -> str:
    sym = md_literal(symbol)
    if tariff.night_uah is None:
        rate = f"{tariff.day_uah:.2f} {sym}/кВт·ч"
    else:
        rate = f"день {tariff.day_uah:.2f} / ночь {tariff.night_uah:.2f} {sym}/кВт·ч"
    return f"Проверь тариф на электроэнергию: сейчас {rate} с {tariff.valid_from:%d.%m.%Y}"


DRY_REMIND_UNKNOWN = "когда сушилась, неизвестно"
DRY_REMIND_CLOSING = "Сушить: попроси ассистента или нажми в Складе."


def drying_reminder(units: Mapping[int, Sequence[tuple[Spool, int | None]]]) -> str:
    """The daily drying reminder: spools per AMS unit (index from 0) with the days since their drying,
    None when the date is unknown."""
    blocks = ["💧 Пора сушить катушки в AMS."]
    for ams in sorted(units):
        lines = [f"AMS {ams + 1}"]
        for spool, days in units[ams]:
            when = DRY_REMIND_UNKNOWN if days is None else f"сушилась {days} дн. назад"
            name = md_literal(f"{spool.brand} {spool.material} {spool.color_name}")
            lines.append(f"• №{spool.id} {name}: {when}")
        blocks.append("\n".join(lines))
    blocks.append(DRY_REMIND_CLOSING)
    return "\n\n".join(blocks)


def low_stock_notice(spool: Spool, symbol: str, code: str | None = None) -> str:
    """One spool's low-stock message: its remaining grams and, when recorded, the last purchase
    (price in the spool's own currency, seller). ``symbol``/``code``: the current currency."""
    name = md_literal(f"{spool.brand} {spool.material} {spool.color_name}")
    text = f"Катушка №{spool.id} {name}: осталось {round(spool.remaining_g)} г."
    if spool.price_uah > 0:
        label = md_literal(currency_label(spool.currency, symbol, code))
        text += f" Последняя покупка {_number(spool.price_uah)} {label}"
        text += f", продавец {md_literal(spool.seller)}." if spool.seller else "."
    return text


def price_drop_notice(line_title: str, colour: str | None, host: str, price: float, per_kg: float | None,
                      was: float | None, url: str, *, symbol: str, paid_per_kg: float | None = None) -> str:
    """A shop price under its 30-day low or under the price paid: «📉 PLA+ ELEGOO, чёрный: 784 <symbol>
    в hotline.ua (784 <symbol>/кг), за 30 дней было от 850 <symbol>.», then a link «Открыть» to the page.
    Amounts in UAH, ``symbol`` is how the store spells it."""
    unit = md_literal(symbol)
    name = md_literal(line_title) + (f", {md_literal(colour)}" if colour else "")
    text = f"📉 {name}: {_number(price)} {unit} в {md_literal(host)}"
    if per_kg is not None:
        text += f" ({_number(per_kg)} {unit}/кг)"
    if was is not None:
        text += f", за 30 дней было от {_number(was)} {unit}."
    elif paid_per_kg is not None:
        text += f", ты платил {_number(paid_per_kg)} {unit}/кг."
    else:
        text += "."
    target = url.replace("(", "%28").replace(")", "%29")
    return f"{text}\n[Открыть]({target})"


def _duration(minutes: int) -> str:
    hours, mins = divmod(max(minutes, 0), 60)
    return f"{hours} ч {mins:02d} мин" if hours else f"{mins} мин"


def render_event(
    event: Event,
    texts: HmsTexts,
    cost: CostBreakdown | CurrencyMismatch | None,
    duration_min: int | None = None,
    *,
    tz: tzinfo = DEFAULT_TZ,
    symbol: str = DEFAULT_SYMBOL,
    code: str | None = None,
) -> str:
    """``cost``: the closed print's, a ``CurrencyMismatch`` when it was refused at the close.
    ``code``: the current currency (a cost recorded in another shows its ISO code)."""
    state = event.state
    name = job_name(state.subtask_name)
    when = event.at.astimezone(tz).strftime("%H:%M")

    if event.kind in (EventKind.HMS_ERROR, EventKind.HMS_WARNING) and event.hms is not None:
        icon = "🚨" if event.kind is EventKind.HMS_ERROR else "⚠️"
        title = "Ошибка принтера" if event.kind is EventKind.HMS_ERROR else "Предупреждение принтера"
        # describe() keeps the raw code in the text, so unknown codes stay searchable.
        detail = describe(event.hms, texts)
        if hms_code(event.hms) not in detail:  # defensive: never lose the code
            detail = f"{hms_code(event.hms)} {detail}"
        return "\n".join([f"{icon} {title}", f"{name}, {when}", md_literal(detail)])

    if event.lost:
        return "\n".join([LOST_TITLE, f"{name}, {when}"])
    lines = [_TITLES.get(event.kind, f"ℹ️ {event.kind}"), f"{name}, {when}"]
    if event.end_unknown:
        lines.append(END_UNKNOWN_TEXT)
        duration_min = cost = None  # neither is known without the end time
    if event.kind is EventKind.HALFWAY and state.percent is not None:
        done = f"Готово {state.percent}%"
        if state.remaining_min is not None:
            done += f", осталось {_duration(state.remaining_min)}"
        lines.append(done)
    if event.kind in (EventKind.PAUSED, EventKind.RESUMED, EventKind.FIRST_LAYER_DONE, EventKind.HALFWAY):
        if state.layer is not None and state.total_layers:
            lines.append(f"Слой {state.layer} из {state.total_layers}")
    if event.kind is EventKind.PLATE_COOLED and state.bed_temp is not None:
        lines.append(f"Стол: {state.bed_temp:g} °C")
    if duration_min is not None and event.kind in (
        EventKind.FINISHED,
        EventKind.FAILED,
        EventKind.CANCELLED,
    ):
        lines.append(f"Длительность: {_duration(duration_min)}")
    if event.kind is EventKind.FINISHED and isinstance(cost, CurrencyMismatch):
        lines.append(render_cost_refused_short(cost))
    elif event.kind is EventKind.FINISHED and cost is not None:
        lines.extend(render_cost(cost, symbol, code=code))
    return "\n".join(lines)


def post_print_buttons(print_id: int) -> list[list[Button]]:
    return [
        [
            Button(f"fit:{print_id}:ok", "✅ Села отлично"),
            Button(f"fit:{print_id}:tight", "🔒 Туго"),
        ],
        [
            Button(f"fit:{print_id}:loose", "🔓 Люфт"),
            Button(f"fit:{print_id}:failed", "❌ Не подошла"),
        ],
    ]


def _spool_label(spool: Spool) -> str:
    return f"{spool.brand} {spool.material} {spool.color_name}"[:_BUTTON_TEXT_MAX]


def spool_buttons(print_id: int, spools: Sequence[Spool]) -> list[list[Button]]:
    buttons = [Button(f"spool:{print_id}:{s.id}", _spool_label(s)) for s in spools]
    rows = [buttons[i : i + _SPOOLS_PER_ROW] for i in range(0, len(buttons), _SPOOLS_PER_ROW)]
    rows.append([Button(f"spool:{print_id}:none", "Другая / не знаю")])
    return rows


def slot_buttons(
    job_id: int, usable: Sequence[UsableSlot], chosen: int | None, limit: int = MAX_SLOT_NUMBER
) -> list[list[Button]]:
    """The proposal's slot rows: ``job:<id>:slot:<n>``, the ``chosen`` number marked.

    At most ``limit`` slots, in slot order. The chosen one is always among them.
    """
    shown = list(usable[: max(limit, 0)])
    if limit > 0 and chosen is not None and all(u.number != chosen for u in shown):
        extra = [u for u in usable if u.number == chosen]
        if extra:
            shown = sorted([*shown[:-1], extra[0]], key=lambda u: u.number)
    buttons = [
        Button(
            f"job:{job_id}:slot:{u.number}",
            f"{CHOSEN_MARK if u.number == chosen else ''}"
            f"{keycap(u.number) if u.number != EXTERNAL_SLOT_NUMBER else 'внешняя'} "
            f"{u.spool.material} {u.spool.color_name}"[:_BUTTON_TEXT_MAX],
        )
        for u in shown
    ]
    return [buttons[i : i + _SLOTS_PER_ROW] for i in range(0, len(buttons), _SLOTS_PER_ROW)]


def filament_lines(choices: Mapping[int, SlotChoice], colours: Mapping[int, str]) -> list[str]:
    """One line per used filament of a multi-colour job: its file colour and the slot it prints from."""
    lines = []
    for index in sorted(choices):
        c = choices[index]
        head = f"🎨 Цвет {index} ({md_literal(colours.get(index, '?'))}):"
        if c.ams is None or c.slot is None:
            lines.append(f"{head} нет слота")
        else:
            where = slot_words(slot_number(c.ams, c.slot))["nom"]
            spool = " ".join(md_literal(x) for x in (c.tray_type, c.color_name) if x)
            left = f" (\\~{c.remaining_g:.0f} г)" if c.remaining_g is not None else ""
            lines.append(f"{head} {where} {spool}{left}".rstrip())
        if c.warning:
            lines.append(c.warning)
    return lines


SMOOTH_PLATES = ("Smooth PEI Plate", "Cool Plate", "High Temp Plate", "Engineering Plate")
BED_COSMETIC_MIN_MM2 = 100.0  # a visible bottom smaller than this is not worth a tip
_PLATE_KEY = "curr_bed_type"


def plate_tip(
    facts: RoleFacts | None, plate_type: str, plates: Sequence[Plate], explicit: Collection[str]
) -> str | None:
    """A tip when the part's bottom is cosmetic and the plate would texture it: the owner's first smooth
    plate (default first, then by id), else a warning about the textured one. None without facts, with a
    small bottom, on a smooth plate already, or when the owner named the plate (``explicit`` keys)."""
    if facts is None or facts.cosmetic_bed_mm2 < BED_COSMETIC_MIN_MM2:
        return None
    if plate_type in SMOOTH_PLATES or _PLATE_KEY in explicit:
        return None
    smooth = sorted((p for p in plates if p.bed_type in SMOOTH_PLATES), key=lambda p: (not p.is_default, p.id))
    if smooth:
        return f"Низ детали виден: на пластине «{smooth[0].name}» он выйдет гладким."
    return "Низ детали виден: на текстурной пластине он выйдет с текстурой."


def tip_lines(tips: Sequence[str]) -> list[str]:
    """«Совет: <tip>» per tip, escaped like the other proposal lines."""
    return [f"Совет: {md_literal(tip)}" for tip in tips]


def filament_pick_buttons(job_id: int, indexes: Sequence[int]) -> list[list[Button]]:
    """«Цвет N: сменить слот» per used filament: ``job:<id>:fpick:<n>``, two per row."""
    buttons = [Button(f"job:{job_id}:fpick:{i}", f"🎨 Цвет {i}: сменить слот") for i in indexes]
    return [buttons[i : i + 2] for i in range(0, len(buttons), 2)]


def filament_slot_buttons(job_id: int, index: int, usable: Sequence[UsableSlot], chosen: int | None) -> list[list[Button]]:
    """The slot rows for one filament: ``job:<id>:fslot:<n>:<slot>``, the ``chosen`` one marked."""
    buttons = [
        Button(
            f"job:{job_id}:fslot:{index}:{u.number}",
            f"{CHOSEN_MARK if u.number == chosen else ''}{keycap(u.number)} {u.spool.material} {u.spool.color_name}"[
                :_BUTTON_TEXT_MAX
            ],
        )
        for u in usable
        if u.number != EXTERNAL_SLOT_NUMBER
    ]
    return [buttons[i : i + _SLOTS_PER_ROW] for i in range(0, len(buttons), _SLOTS_PER_ROW)]


def goal_buttons(job_id: int, current: str) -> list[list[Button]]:
    """The proposal's goal rows: ``job:<id>:goal:<key>``, two rows of 4, the ``current`` one marked."""
    buttons = [
        Button(
            f"job:{job_id}:goal:{g.key}",
            f"{CHOSEN_MARK if g.key == current else ''}{goal_emoji(g.key)} {g.label}",
        )
        for g in GOALS.values()
    ]
    return [buttons[i : i + _GOALS_PER_ROW] for i in range(0, len(buttons), _GOALS_PER_ROW)]


def reset_buttons(job_id: int) -> list[list[Button]]:
    """«♻️ Сбросить мои настройки» (``job:<id>:reset``): clears the owner's explicit settings."""
    return [[Button(f"job:{job_id}:reset", RESET_BUTTON_TEXT)]]


def explicit_line(explicit: Mapping) -> str | None:
    """'твои настройки: 4 стенки, 25% gyroid': what «Сбросить мои настройки» clears. None: none."""
    if not explicit:
        return None
    parts = _setting_parts(explicit)
    covered = {
        "wall_loops", "sparse_infill_density", "sparse_infill_pattern", "enable_support", "brim_type",
        "layer_height", "wall_generator", "top_shell_layers", "bottom_shell_layers", "outer_wall_speed",
        "seam_position", "ironing_type",
        "outer_wall_acceleration", "seam_slope_type",
    }
    if "enable_support" in explicit and explicit.get("enable_support"):
        covered.add("support_type")
    parts += [md_literal(f"{k} {v}") for k, v in explicit.items() if k not in covered]
    return f"{EMOJI['explicit']} твои настройки: {', '.join(parts)}"


def eval_buttons(job_id: int) -> list[list[Button]]:
    """«🔍 Подобрать»: a part's evaluation run (``job:<id>:eval``). A kit has none."""
    return [[Button(f"job:{job_id}:eval", EVAL_BUTTON_TEXT)]]


_VARIANTS_PER_ROW = 3
EVALUATING_TEXT = "🔍 Подбираю варианты…"
VARIANTS_TITLE = f"{EMOJI['variants']} Варианты:"
# Settings a table line names only when they differ from the run's baseline.
_SHORT_EXTRA_KEYS = (
    "layer_height", "wall_generator", "top_shell_layers", "bottom_shell_layers", "outer_wall_speed",
    "seam_position", "ironing_type", "outer_wall_acceleration", "seam_slope_type",
)


def variant_buttons(job_id: int, variants: Sequence[Mapping], chosen: int | None) -> list[list[Button]]:
    """«1️⃣», «✅ 2️⃣», … for each variant that sliced (``job:<id>:variant:<n>``), the chosen one marked."""
    buttons = [
        Button(f"job:{job_id}:variant:{v['n']}", f"{CHOSEN_MARK if v['n'] == chosen else ''}{keycap(v['n'])}")
        for v in variants
        if v.get("status") == "ok"
    ]
    return [buttons[i : i + _VARIANTS_PER_ROW] for i in range(0, len(buttons), _VARIANTS_PER_ROW)]


def _short_settings(settings: Mapping, baseline: Mapping) -> str:
    """'3 стенки 25% gyroid, верх/низ 7/5': walls and infill, then the settings this variant
    changes against the baseline."""
    core = ["wall_loops", "sparse_infill_density", "sparse_infill_pattern"]
    extra = [k for k in _SHORT_EXTRA_KEYS if settings.get(k) != baseline.get(k) and k in settings]
    if "top_shell_layers" in extra or "bottom_shell_layers" in extra:
        extra += [k for k in ("top_shell_layers", "bottom_shell_layers") if k in settings and k not in extra]
    head = " ".join(_setting_parts({k: settings[k] for k in core if k in settings}))
    tail = _setting_parts({k: settings[k] for k in extra if k in settings})
    return ", ".join([head, *tail]) if head else ", ".join(tail)


ONLY_BASELINE_TEXT = "Нарезался только базовый вариант, остальные не нарезались"
STRENGTH_UNKNOWN_TEXT = "Прочность неизвестна: агент на ПК её не измерил, выбран базовый вариант цели"


def render_variants(
    variants: Sequence[Mapping],
    chosen: int | None,
    symbol: str,
    *,
    code: str | None = None,
    strength_unknown: bool = False,
) -> list[str]:
    """The evaluation table, at most 6 lines after its title:
    '2️⃣ ✅ 3 стенки 25% gyroid, верх/низ 7/5 · ⏱ 49 мин · ⚖️ 8 г · 💰 12.80 <symbol> · 💪 1.2×'.

    Strength is against the first (the balanced baseline). A variant priced in another
    currency than ``code`` (the current one) shows its ISO code. Then a sentence when only
    the baseline sliced, and one when ``strength_unknown`` kept the goal's base point.
    """
    if not variants:
        return []
    baseline = variants[0].get("settings") or {}
    lines = [VARIANTS_TITLE]
    for v in variants[:6]:
        n, short = v["n"], _short_settings(v.get("settings") or {}, baseline)
        if v.get("status") != "ok":
            lines.append(f"{keycap(n)} {EMOJI['failed']} {short} · не нарезан")
            continue
        mark = CHOSEN_MARK if n == chosen else ""
        cost = v.get("cost")
        label = currency_label(v.get("currency") if isinstance(v.get("currency"), str) else None, symbol, code)
        money = money_text(cost, label) if isinstance(cost, int | float) else f"? {md_literal(label)}"
        ratio = v.get("strength_ratio")
        strength = f"{ratio:.1f}×" if isinstance(ratio, int | float) else "?"
        lines.append(
            f"{keycap(n)} {mark}{short} · {EMOJI['time']} {round(v['minutes'])} мин · "
            f"{EMOJI['weight']} {v['grams']:.0f} г · {EMOJI['money']} {money} · {EMOJI['strength']} {strength}"
        )
    shown = variants[:6]
    if len(shown) > 1 and shown[0].get("status") == "ok" and all(v.get("status") != "ok" for v in shown[1:]):
        lines.append(ONLY_BASELINE_TEXT)
    if strength_unknown:
        lines.append(STRENGTH_UNKNOWN_TEXT)
    return lines


_GOAL_SOURCES = {"owner": "выбрал ты", "fallback": "по умолчанию"}


def goal_warning(primary: str, settings: Mapping) -> str | None:
    """A line when ``settings`` (an explicit setting wins over the base point) break the
    goal's rules: '⚠️ Цель «Точно» требует: стенок не меньше 3, ...'. None when they hold."""
    goal = GOALS[primary]
    lim = goal.limits
    words = {
        "wall_loops": f"стенок не меньше {lim.min_walls}",
        "wall_generator": f"генератор стенок {lim.wall_generator}",
        "outer_wall_speed": f"внешняя стенка не быстрее {lim.max_outer_wall_speed or 0:g} мм/с",
        "top_shell_layers": f"верх не меньше {lim.min_top_bottom} слоёв",
        "bottom_shell_layers": f"низ не меньше {lim.min_top_bottom} слоёв",
    }
    broken = broken_rules(goal, settings)
    if not broken:
        return None
    return f"⚠️ Цель «{goal.label}» требует: {', '.join(words[k] for k in broken)}"


def goal_line(primary: str, secondary: str | None, source: str, reason: str | None) -> str:
    """'цель: прочно, затем красиво (от ассистента: <reason>)'."""
    words = GOALS[primary].label.lower()
    if secondary is not None:
        words += f", затем {GOALS[secondary].label.lower()}"
    if source == "assistant":
        why = f"от ассистента: {md_literal(reason)}" if reason else "от ассистента"
    else:
        why = _GOAL_SOURCES[source]
    return f"{EMOJI['goal']} цель: {words} ({why})"


# -- job proposal and slice summary ------------------------------------------------

_HINT_WORDS = {
    "walls": "стенки",
    "infill_pct": "заполнение",
    "infill_pattern": "рисунок заполнения",
    "supports": "поддержки",
    "brim": "кайма",
    "material": "материал",
    "material_reason": "причина материала",
    "goal": "цель",
    "goal_reason": "причина цели",
    "loads": "нагрузка",
}
_BRIM_WORDS = {"no_brim": "без каймы", "auto_brim": "кайма авто", "outer_only": "кайма снаружи"}
_SEAM_WORDS = {"back": "шов сзади", "aligned": "шов по линии", "nearest": "шов ближайший", "random": "шов случайный"}
_IRONING_WORDS = {"no ironing": "без разглаживания", "top": "разглаживание", "topmost": "разглаживание верха"}
_PLATE_SUFFIX = " Plate"


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _about(text: str) -> str:
    """'~' for "about", escaped: a pair of tildes is strikethrough in the add-in's Markdown."""
    return f"\\~{text}"


def _grams(value: float) -> str:
    return f"{value:.0f} г"


def _infill(density: object, pattern: object) -> str:
    if density is None:
        return f"заполнение {md_literal(str(pattern))}"
    return f"{density}% {md_literal(str(pattern))}" if pattern else f"{density}% заполнение"


def _setting_parts(settings: Mapping) -> list[str]:
    """The settings in words, in a fixed order. Keys left to the process preset are omitted."""
    parts = []
    if "wall_loops" in settings:
        n = int(settings["wall_loops"])
        parts.append(f"{n} {_plural(n, 'стенка', 'стенки', 'стенок')}")
    density, pattern = settings.get("sparse_infill_density"), settings.get("sparse_infill_pattern")
    if density is not None or pattern is not None:
        parts.append(_infill(density, pattern))
    if "enable_support" in settings:
        if not settings["enable_support"]:
            parts.append("без поддержек")
        elif "support_type" in settings:
            parts.append(f"поддержки {md_literal(str(settings['support_type']).removesuffix('(auto)'))}")
        else:
            parts.append("с поддержками")
    if "brim_type" in settings:
        brim = str(settings["brim_type"])
        parts.append(_BRIM_WORDS.get(brim, md_literal(brim)))
    if "layer_height" in settings:
        parts.append(f"слой {settings['layer_height']} мм")
    if "wall_generator" in settings:
        parts.append(f"стенки {md_literal(str(settings['wall_generator']))}")
    parts += _shell_parts(settings)
    if "outer_wall_speed" in settings:
        speed = settings["outer_wall_speed"]
        shown = f"{speed:g}" if isinstance(speed, int | float) else md_literal(str(speed))
        parts.append(f"внешняя стенка {shown} мм/с")
    if "seam_position" in settings:
        seam = str(settings["seam_position"])
        parts.append(_SEAM_WORDS.get(seam, f"шов {md_literal(seam)}"))
    if "ironing_type" in settings:
        ironing = str(settings["ironing_type"])
        parts.append(_IRONING_WORDS.get(ironing, f"разглаживание {md_literal(ironing)}"))
    if "outer_wall_acceleration" in settings:
        parts.append(f"ускорение внешней стенки {md_literal(str(settings['outer_wall_acceleration']))}")
    if "seam_slope_type" in settings:
        parts.append("без скошенного шва" if settings["seam_slope_type"] == "none" else "скошенный шов")
    return parts


def _shell_parts(settings: Mapping) -> list[str]:
    top, bottom = settings.get("top_shell_layers"), settings.get("bottom_shell_layers")
    if top is not None and bottom is not None:
        return [f"верх/низ {md_literal(str(top))}/{md_literal(str(bottom))}"]
    for word, value in (("верх", top), ("низ", bottom)):
        if value is not None:
            n = int(value)
            return [f"{word} {n} {_plural(n, 'слой', 'слоя', 'слоёв')}"]
    return []


def _slot_text(choice: SlotChoice) -> str:
    if choice.ams is None or choice.slot is None:
        return "слот не выбран"
    number = slot_number(choice.ams, choice.slot)
    words = [EXTERNAL_LABEL if number == EXTERNAL_SLOT_NUMBER else f"слот {number}"]
    if choice.tray_type:
        words.append(md_literal(choice.tray_type))
    if choice.color_name:
        words.append(md_literal(choice.color_name))
    left = _grams(choice.remaining_g) if choice.remaining_g is not None else "? г"
    return f"{' '.join(words)} ({_about(left)})"


def _job_head(manifest: Manifest, settings: Mapping, choice: SlotChoice, plate_type: str) -> str:
    """'<name>, пластина 1: <slot>, <settings>, <bed>.' (a kit: '<name>, N пластин: ...')."""
    bed = str(settings.get("curr_bed_type", plate_type)).removesuffix(_PLATE_SUFFIX)
    body = ", ".join([_slot_text(choice), *_setting_parts(settings), md_literal(bed)])
    if manifest.kind == "kit":
        n = len(manifest.plates)
        where = f"{n} {_plural(n, 'пластина', 'пластины', 'пластин')}"
    else:
        where = f"пластина {manifest.plates[0].index}"
    return f"{EMOJI['printer']} {job_name(manifest.name)}, {where}: {body}."


def _support_words(settings: Mapping) -> str:
    keys = ("enable_support", "support_type") if settings.get("enable_support") else ("enable_support",)
    return ", ".join(_setting_parts({k: settings[k] for k in keys if k in settings}))


def _plate_support_note(plate: PlateInfo, settings: Mapping) -> str | None:
    """A plate's supports wish the kit's one setting does not follow, in words.

    A stated ``none``/``tree``/``normal`` hint is compared as is. Without one (or with
    ``auto``) only a plate whose checks suggest supports is noted when the kit has none:
    the kit's auto supports add nothing where a plate does not need them.
    """
    hint = plate.hints.get("supports", "auto")
    wish = hint_overrides({"supports": hint}, plate.checks)
    enabled = bool(settings.get("enable_support"))
    if hint == "auto":
        if not wish["enable_support"] or enabled:
            return None
    elif wish["enable_support"] == enabled and (
        not enabled or "support_type" not in wish or wish["support_type"] == settings.get("support_type")
    ):
        return None
    have = _support_words(settings) or "по профилю"
    return f"в CAD {_support_words(wish)}, в настройках {have}"


def _plate_notes(manifest: Manifest, settings: Mapping) -> list[str]:
    """Kit plates: hints their parts disagree on, and plate hints the job settings differ from.

    A kit is sliced with one set of overrides, so the owner sees what a plate asked for.
    """
    if manifest.kind != "kit":
        return []
    material = job_material(manifest)[0]
    notes = []
    for plate in manifest.plates:
        if plate.hint_conflicts:
            words = ", ".join(_HINT_WORDS.get(k, md_literal(k)) for k in plate.hint_conflicts)
            notes.append(f"Пластина {plate.index}: у деталей разные подсказки ({words}), взяты общие настройки")
        hinted = {k: v for k, v in plate.hints.items() if k in ("walls", "infill_pct", "infill_pattern", "brim")}
        for key, value in hint_overrides(hinted).items():
            if key == "enable_support" or settings.get(key) == value:
                continue  # supports are compared below
            have = ", ".join(_setting_parts({key: settings[key]})) if key in settings else "по профилю"
            want = ", ".join(_setting_parts({key: value}))
            notes.append(f"Пластина {plate.index}: в CAD {want}, в настройках {have}")
        support_note = _plate_support_note(plate, settings)
        if support_note:
            notes.append(f"Пластина {plate.index}: {support_note}")
        plate_material = plate.hints.get("material")
        if plate_material and plate_material.casefold() != material.casefold():
            notes.append(
                f"Пластина {plate.index}: в CAD материал {md_literal(plate_material)}, "
                f"а набор печатается одним слотом"
            )
    return notes


def _spool_warnings(manifest: Manifest, choice: SlotChoice, grams: Mapping[int, float]) -> list[str]:
    if choice.remaining_g is None:
        return []
    left = _about(_grams(choice.remaining_g))
    over = [i for i in sorted(grams) if grams[i] > choice.remaining_g]
    out = [f"⚠️ На катушке {left}, а пластине {i} нужно {_about(_grams(grams[i]))}" for i in over]
    total = sum(grams.values())
    if not over and manifest.kind == "kit" and total > choice.remaining_g:
        out.append(f"⚠️ На катушке {left}, а набору нужно {_about(_grams(total))}")
    return out


def _job_manifest(job: Job) -> Manifest:
    return parse_manifest(json.loads(job.manifest_json))  # checked at intake


def render_proposal(
    job: Job,
    settings: Mapping,
    slot_choice: SlotChoice,
    plate_type: str,
    estimate: Mapping[int, float] | None,
    cost: CostBreakdown | CurrencyMismatch | None = None,
    *,
    symbol: str = DEFAULT_SYMBOL,
    goal: tuple[str, str | None, str, str | None] | None = None,
    stale_minutes: bool = False,
    explicit: Mapping | None = None,
) -> str:
    """What the service is about to slice. ``estimate``: grams per plate index (None: the manifest's).

    Plain text, no buttons. ``plate_type`` is the bed when ``settings`` has no ``curr_bed_type``.
    ``cost``: the predicted cost of the whole job (its lines follow the grams), priced as
    if the print started now. ``stale_minutes``: its time comes from a slice made with other
    settings, which a line says. ``goal``: (primary, secondary, source, reason) from
    ``evaluation.job_goal``, its line follows the cost. ``explicit``: the owner's stored
    settings, named on their own line after the goal.
    """
    manifest = _job_manifest(job)
    grams = dict(estimate) if estimate is not None else {p.index: p.estimate_g for p in manifest.plates}
    head = _job_head(manifest, settings, slot_choice, plate_type)
    if manifest.kind == "kit":
        lines = [head, *(f"Пластина {i}: {_about(_grams(g))}" for i, g in sorted(grams.items()))]
    else:
        lines = [f"{head} {_about(_grams(sum(grams.values())))}"]
    if cost is not None:
        lines += render_cost(cost, symbol, start_now=True)
        if stale_minutes:
            lines.append(STALE_MINUTES_TEXT)
    if goal is not None:
        lines.append(goal_line(*goal))
    owner_line = explicit_line(explicit or {})
    if owner_line:
        lines.append(owner_line)
    material, reason = job_material(manifest)
    if reason:
        lines.append(f"Почему {md_literal(material)}: {md_literal(reason)}")
    lines += _plate_notes(manifest, settings)
    if slot_choice.warning:
        lines.append(slot_choice.warning)
    lines += _spool_warnings(manifest, slot_choice, grams)
    return "\n".join(lines)


STALE_MINUTES_TEXT = "время и свет по прошлой нарезке, настройки с тех пор изменились"


def _result_text(minutes: float, grams: float) -> str:
    return f"{_about(_duration(round(minutes)))}, {_grams(grams)}"


def lint_lines(lint: Mapping | None, *, named: bool = False) -> list[str]:
    """The G-code linter's findings as ⚠️ lines, plate by plate. ``lint`` is the job result's ``lint``
    (plate key as a string). Nothing for a missing plate, an older agent or a clean plate.
    ``named``: a kit, each line says which plate it is about."""
    lines: list[str] = []
    if not isinstance(lint, Mapping):
        return lines
    for key in sorted(lint, key=lambda k: int(k) if str(k).isdecimal() else 0):
        found = lint[key]
        if not isinstance(found, Mapping):
            continue
        prefix = f"Пластина {key}: " if named else ""
        if (found.get("slowed_layers") or 0) > 0:
            ranges = ", ".join(f"{_number(a)}–{_number(b)}" for a, b in found.get("slowed_ranges_mm", ()))
            where = f" ({ranges} мм)" if ranges else ""
            layers = found["layers"]
            lines.append(
                f"⚠️ {prefix}{found['slowed_layers']} из {layers} {_plural(layers, 'слоя', 'слоёв', 'слоёв')} печатаются медленнее ради "
                f"охлаждения{where}: на стенке может проступить полоса"
            )
        if (found.get("over_flow_moves") or 0) > 0 and found.get("flow_limit_mm3_s") is not None:
            moves = found["over_flow_moves"]
            lines.append(
                f"⚠️ {prefix}{moves} {_plural(moves, 'движение', 'движения', 'движений')} быстрее предела расхода "
                f"{_number(found['flow_limit_mm3_s'])} мм³/с: подача может не успевать"
            )
    return lines


RULE_LABELS = {
    "bed_chamfer": "фаска по низу ({n})",
    "teardrop": "каплевидные отверстия ({n})",
    "sacrificial_bridge": "жертвенный мостик ({n})",
    "overhang_chamfer": "фаски вместо скруглений ({n})",
}
ROLES_OFF_TEXT = "роли детали не применены (выключены)"
ROLES_UNREAD_TEXT = "роли детали не прочитаны"


def _rule_text(rule: str, counts: object) -> str:
    n = sum(v for v in counts.values() if isinstance(v, int)) if isinstance(counts, Mapping) else 0
    label = RULE_LABELS.get(rule)
    return label.format(n=n) if label else f"{md_literal(rule)} ({n})"


def compiler_line(compiler: Mapping | None) -> str | None:
    """The slice summary's line on what the part compiler did: its fragments (the role plan's lines,
    then the CAD side's geometry rules), and why a part's roles were not applied. None with nothing to say.

    ``compiler`` is the job result's ``compiler`` record: ``lines``, ``rules`` ({rule: {unit: n}}),
    ``roles`` (on or off for this slice) and ``role_map`` ("kept", "unread", None: the manifest names none).
    """
    if not isinstance(compiler, Mapping):
        return None
    fragments = [str(line) for line in compiler.get("lines") or ()]
    rules = compiler.get("rules")
    if isinstance(rules, Mapping):
        fragments += [_rule_text(str(rule), counts) for rule, counts in rules.items()]
    if compiler.get("role_map") == "unread":
        fragments.append(ROLES_UNREAD_TEXT)
    elif compiler.get("role_map") == "kept" and compiler.get("roles") is False:
        fragments.append(ROLES_OFF_TEXT)
    return f"🧩 Компилятор: {', '.join(fragments)}" if fragments else None


def render_sliced(
    job: Job,
    plate_results: Sequence[Mapping],
    costs: Sequence[CostBreakdown | CurrencyMismatch],
    *,
    settings: Mapping,
    slot_choice: SlotChoice,
    plate_type: str,
    symbol: str = DEFAULT_SYMBOL,
    lint: Mapping | None = None,
    compiler: Mapping | None = None,
) -> str:
    """The slice summary, plain text.

    ``plate_results`` are the slice-agent's plates (``{"index", "minutes", "grams":
    {filament: g}}``), ``costs`` one per plate in the same order, priced as if the print
    started now. A kit lists each plate with its total, then the cost lines of the sum.
    The slot's warning (a material mismatch) ends the text, as in the proposal: a job
    sliced without a proposal shows it only here. The linter's ⚠️ lines (``lint``, see ``lint_lines``)
    follow it. The part compiler's line (``compiler_line``) comes before those warnings.
    """
    if not plate_results or len(plate_results) != len(costs):
        raise ValueError("render_sliced needs one cost per plate result")
    manifest = _job_manifest(job)
    head = _job_head(manifest, settings, slot_choice, plate_type)
    rows = [
        (int(p["index"]), float(p["minutes"]), sum(float(g) for g in p["grams"].values()), c)
        for p, c in zip(plate_results, costs, strict=True)
    ]
    line = compiler_line(compiler)
    tail = [line] if line else []
    tail += [slot_choice.warning] if slot_choice.warning else []
    tail += lint_lines(lint, named=manifest.kind == "kit")
    if manifest.kind != "kit":
        _index, minutes, grams, cost = rows[0]
        cost_lines = render_cost(cost, symbol, start_now=True)
        return "\n".join([f"{head} {_result_text(minutes, grams)}", *cost_lines, *tail])
    lines = [head]
    for i, m, g, c in rows:
        money = f", {_about(money_text(c.total.amount, symbol))}" if isinstance(c, CostBreakdown) else ""
        lines.append(f"Пластина {i}: {_result_text(m, g)}{money}")
    lines.append(f"Всего: {_result_text(sum(r[1] for r in rows), sum(r[2] for r in rows))}")
    lines += render_cost(sum_costs(costs), symbol, start_now=True)
    return "\n".join([*lines, *tail])


# -- printing (phase 3) ----------------------------------------------------------------

PRINT_BUTTON_TEXT = "Печатать…"
START_BUTTON_TEXT = "Стол чистый, печатать"  # the owner confirms the bed in the press itself
START_CANCEL_TEXT = "Отмена"
STOP_ASK_TEXT = "Остановить…"
STOP_GO_TEXT = "Да, остановить"
_PLATES_PER_ROW = 4


def print_buttons(job_id: int) -> list[list[Button]]:
    """The sliced summary's button: ``job:<id>:print``."""
    return [[Button(f"job:{job_id}:print", PRINT_BUTTON_TEXT)]]


SMALL_COPIES = (2, 4)  # the button and reply text "{n} копии" is right only for 2..4 (5+: "копий")
TOWER_BUTTON_TEXT = "Башня"
SINGLE_BUTTON_TEXT = "Одна деталь"


def small_part_line(found: Mapping, *, tower: bool = True) -> str:
    """The slice summary's offer for a small part: the share of its layers the slicer slowed for cooling.
    ``found`` is the plate's lint entry (``layers`` > 0, ``cooling_layers``). ``tower`` False: the
    part's height is unknown, so only copies are offered."""
    share = round(100 * found["cooling_layers"] / found["layers"])
    what = "Копии на пластине или башня рядом дадут" if tower else "Копии на пластине дадут"
    return f"🐢 Мелкая деталь: {share} % слоёв замедлены для охлаждения. {what} слою остыть, пока печатается другое"


def small_part_buttons(job_id: int, *, tower: bool = True) -> list[list[Button]]:
    """The offer's row: ``job:<id>:copies:2``, ``job:<id>:copies:4`` and, with ``tower``, ``job:<id>:tower``."""
    copies = [Button(f"job:{job_id}:copies:{n}", f"{n} копии") for n in SMALL_COPIES]
    return [[*copies, Button(f"job:{job_id}:tower", TOWER_BUTTON_TEXT)] if tower else copies]


def single_part_buttons(job_id: int) -> list[list[Button]]:
    """The way back from a copies or tower choice: ``job:<id>:single`` slices one part again."""
    return [[Button(f"job:{job_id}:single", SINGLE_BUTTON_TEXT)]]


def plate_question(name: str | None) -> str:
    return f"Какую пластину «{job_name(name)}» печатать?"


def plate_buttons(job_id: int, plates: Sequence[int]) -> list[list[Button]]:
    """One ``job:<id>:print:<n>`` button per plate of a kit."""
    buttons = [Button(f"job:{job_id}:print:{n}", f"Пластина {n}") for n in plates]
    return [buttons[i : i + _PLATES_PER_ROW] for i in range(0, len(buttons), _PLATES_PER_ROW)]


def start_buttons(confirm_id: str) -> list[list[Button]]:
    return [[Button(f"start:{confirm_id}:go", START_BUTTON_TEXT), Button(f"start:{confirm_id}:cancel", START_CANCEL_TEXT)]]


PAUSE_BUTTON_TEXT = "⏸ Пауза"
BED_OFF_TEXT = "Выключить стол"
RESUME_BUTTON_TEXT = "▶️ Продолжить"


def control_buttons(task_id: str, paused: bool) -> list[list[Button]]:
    """A print's buttons: Pause (or Resume while paused) first, then the stop question.
    ``task_id`` is the print's control key: its task id, or a local key for a print without one.

    The Mini App relies on the order: index 0 pauses or resumes, index 1 asks to stop.
    """
    first = (
        Button(f"resume:{task_id}", RESUME_BUTTON_TEXT) if paused else Button(f"pause:{task_id}", PAUSE_BUTTON_TEXT)
    )
    return [[first, Button(f"stop:ask:{task_id}", STOP_ASK_TEXT)]]


SNAP_NOW_TEXT = "📷 Снимок сейчас"


def snap_buttons(key: str) -> list[list[Button]]:
    """A print's "📷 Снимок сейчас": one camera frame now. ``key`` is the print's control key."""
    return [[Button(f"snap:{key}", SNAP_NOW_TEXT)]]


def stop_buttons(confirm_id: str) -> list[list[Button]]:
    return [[Button(f"stop:{confirm_id}:go", STOP_GO_TEXT), Button(f"stop:{confirm_id}:cancel", START_CANCEL_TEXT)]]


def render_stop_confirmation(name: str | None) -> str:
    """The question the stop button answers. A stopped print cannot be resumed."""
    return "\n".join(
        [
            f"⏹ Остановить печать «{job_name(name)}»?",
            "Продолжить её потом будет нельзя. Кнопка действует 10 минут.",
        ]
    )


def render_start_confirmation(
    name: str | None,
    *,
    plate: int | None,
    slot_choice: SlotChoice,
    minutes: float,
    grams: float,
    plate_type: str,
    warnings: Sequence[str],
    cost: CostBreakdown | CurrencyMismatch | None = None,
    symbol: str = DEFAULT_SYMBOL,
    filaments: Sequence[str] = (),
    plate_verdict: PlateVerdict | None = None,
) -> str:
    """The question the start button answers. ``plate`` None for a part (always plate 1).
    ``filaments``: a multi-colour start's «Цвет N → слот» lines (``filament_lines``).

    ``cost``: the plate's predicted cost, priced as if the print started now.
    ``plate_verdict``: the empty-plate check's verdict, None when the check is off.
    """
    where = f", пластина {plate}" if plate is not None else ""
    size = f"{_about(_duration(round(minutes)))}, {_grams(grams)}"
    lines = [
        f"🖨 Печатать «{job_name(name)}»{where}?",
        # A multi-colour start names each colour's slot below: one slot here would read as the only one.
        f"Всего {size}" if filaments else f"{_slot_text(slot_choice)}, {size}",
        *filaments,
        *(render_cost(cost, symbol, start_now=True) if cost is not None else ()),
        f"На столе должна лежать {md_literal(plate_type)}",
        *(f"⚠️ {w}" for w in warnings),
        render_plate_verdict(plate_verdict, plate_type),
    ]
    return "\n".join(lines)


CAPTION_MAX = 1024  # Telegram's limit for a photo caption: a question with the bed frame must fit
_BUTTON_LIFE = "Кнопка действует 10 минут."
PLATE_EMPTY_TEXT = "Стол пуст ✓ (по снимку)"
PLATE_OCCUPIED_TEXT = "⚠️ На столе что-то есть"
PLATE_UNSURE_TEXT = "Проверить стол не удалось"
_PLATE_WHY = {
    "dark": "слишком темно",
    "light_off": "свет в камере выключен",
    "light": "свет сильно другой, чем на эталоне",
    "mismatch": "снимок не похож на эталон",
    "shifted": "стол стоит не так, как на эталоне",
    "doubt": "результат неуверенный",
    "error": "ошибка проверки",
}


def render_plate_verdict(verdict: PlateVerdict | None, plate_type: str) -> str:
    """The start question's last line: the empty-plate check's verdict. Advisory, the press still starts."""
    if verdict is None:
        return f"Проверь, что стол чистый и пустой. {_BUTTON_LIFE}"
    if verdict.status == "empty":
        return f"{PLATE_EMPTY_TEXT}. {_BUTTON_LIFE}"
    if verdict.status == "occupied":
        return f"{PLATE_OCCUPIED_TEXT}, глянь на снимок. Если стол пуст, просто нажми «Печатать». {_BUTTON_LIFE}"
    if verdict.reason == "camera":
        return f"{PLATE_UNSURE_TEXT}: камера не ответила. Посмотри на стол сам. {_BUTTON_LIFE}"
    if verdict.reason == "no_reference":
        why = f"нет снимка пустого стола для {md_literal(plate_type.removesuffix(_PLATE_SUFFIX))}"
    else:
        why = _PLATE_WHY.get(verdict.reason or "error", _PLATE_WHY["error"])
    return f"{PLATE_UNSURE_TEXT}: {why}. Глянь на снимок. {_BUTTON_LIFE}"


def render_print_refused(name: str | None, lines: Sequence[str], *, started: bool) -> str:
    """Why a print was not prepared (``started`` False) or not started. ``lines`` are escaped."""
    what = "не запущена" if started else "не подготовлена"
    return "\n".join([f"❌ Печать «{job_name(name)}» {what}:", *lines])


def render_print_started(name: str | None, plate: int | None) -> str:
    where = f", пластина {plate}" if plate is not None else ""
    return f"▶️ Печать началась\n«{job_name(name)}»{where}"


def render_start_unconfirmed(name: str | None, watch_s: float, gcode_state: str, subtask_name: str | None) -> str:
    """The printer did not report our task in the watch window. The command is never sent again."""
    job = f"«{job_name(subtask_name)}»" if subtask_name else "без задания"
    return "\n".join(
        [
            f"⚠️ Принтер не подтвердил старт «{job_name(name)}» за {watch_s:.0f} с",
            f"Последнее, что он прислал: {md_literal(gcode_state)}, {job}",
            "Команда повторно не отправляется. Посмотри на принтер, и если печати нет, подготовь её заново.",
        ]
    )


# Every button kind the service sends to Telegram, for the Mini App's Capabilities screen.
# The senders use the same text constants, so the screen can't drift from the buttons.
BUTTONS: tuple[dict[str, str], ...] = (
    {"label": START_BUTTON_TEXT, "what": "starts the print the confirmation names, after the checks run again"},
    {"label": START_CANCEL_TEXT, "what": "cancels a start or stop confirmation"},
    {"label": PAUSE_BUTTON_TEXT, "what": "pauses the running print"},
    {"label": RESUME_BUTTON_TEXT, "what": "resumes the paused print (no tool can; the service resumes by itself only a pause neither the owner's nor an emergency)"},
    {"label": STOP_ASK_TEXT, "what": "asks for a stop confirmation"},
    {"label": STOP_GO_TEXT, "what": "stops the print, it cannot be resumed then"},
    {"label": BED_OFF_TEXT, "what": "turns off a bed left heating with no print"},
    {"label": SNAP_NOW_TEXT, "what": "sends one camera frame of the print now, at most one a minute"},
)


# -- where a filament's settings come from (filament KB stage 2) -----------------------------

_VALUE_WORDS = {
    "filament_flow_ratio": "поток",
    "pressure_advance": "K",
    "filament_max_volumetric_speed": "макс. расход",
    "nozzle_temperature": "температура сопла",
    "nozzle_temperature_initial_layer": "температура сопла",
    "nozzle_temperature_range_low": "диапазон сопла",
    "nozzle_temperature_range_high": "диапазон сопла",
    "filament_retraction_length": "ретракт",
    "filament_retraction_speed": "ретракт",
    "fan_min_speed": "обдув",
    "fan_max_speed": "обдув",
    "overhang_fan_speed": "обдув",
    "filament_density": "плотность",
    "slow_down_layer_time": "время слоя",
}
_CALIBRATION_PREFIX = "калибровка "


def value_word(key: str) -> str | None:
    """The Russian word for a filament preset key (the chat's settings lines and the tab's spool card), None
    for a key without one."""
    if key.endswith("_plate_temp") or key.endswith("_plate_temp_initial_layer"):
        return "стол"
    return _VALUE_WORDS.get(key)


def _value_word(key: str) -> str:
    return value_word(key) or key


def _source_words(source: str) -> str:
    """«из калибровки 03.12» for a calibration source, «из каталога» for the catalogue's."""
    if source.startswith(_CALIBRATION_PREFIX):
        return "из калибровки " + source[len(_CALIBRATION_PREFIX):].split(",")[0]
    return "из каталога" if source == "каталог" else f"из {source}"


def _and(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " и " + items[-1]


def _value_phrases(values: Mapping[str, object]) -> dict[str, list[str]]:
    """The source words of each group, with its values: «поток 0.98», «K 0.025», «стол»."""
    groups: dict[str, dict[str, list[object]]] = {}
    for key, v in values.items():
        words = _source_words(v.source)  # type: ignore[attr-defined]
        groups.setdefault(words, {}).setdefault(_value_word(key), []).append(v.value)  # type: ignore[attr-defined]
    out: dict[str, list[str]] = {}
    for words, by_word in groups.items():
        out[words] = [f"{w} {vs[0]:g}" if len(vs) == 1 else w for w, vs in by_word.items()]
    return out


def filament_source_lines(resolution, manual_preset: str, prefix: str = "") -> list[str]:
    """The proposal's lines for one filament: its preset and where the values come from, then the
    resolver's notes. ``resolution`` None: a hand-made preset (``manual_preset``), no calibration.
    ``prefix``: «Цвет 2: » in a multi-colour job."""
    if resolution is None:
        plain = md_literal(manual_preset) if manual_preset else "не задан"
        return [f"{prefix}{'ручной' if prefix else 'Ручной'} пресет {plain}, без калибровки из базы"]
    parts = [f"{_and(words)} {src}" for src, words in _value_phrases(resolution.values).items()]
    rest = md_literal(resolution.base.split(" @")[0])
    parts.append(f"{'остальное' if parts else 'всё'} из {rest}")
    head = f"{prefix}{'пресет' if prefix else 'Пресет'} {md_literal(resolution.preset_name)}"
    lines = [f"{head}: {', '.join(parts)}"]
    if resolution.notes_ru:
        notes = ". ".join(n[:1].upper() + n[1:] for n in resolution.notes_ru)
        lines.append(md_literal(notes))
    return lines
