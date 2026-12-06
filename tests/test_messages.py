import pytest

from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from bambu_mcp.config import Settings
from bambu_mcp.cost import CostBreakdown, Money, full_cost
from bambu_mcp.events import Event, EventKind
from bambu_mcp.messages import (
    _setting_parts,
    post_print_buttons,
    render_cost,
    render_event,
    spool_buttons,
    tariff_reminder,
)
from bambu_mcp.printer.hms import HmsTexts
from bambu_mcp.printer.state import Hms, PrinterState
from bambu_mcp.store.models import Amortization, Spool, Tariff

AT = datetime(2026, 11, 22, 12, 30, tzinfo=UTC)  # 14:30 Kyiv
TARIFF = Tariff(valid_from=date(2024, 6, 1), day_uah=4.32, night_uah=None)


def state(**kw) -> PrinterState:
    return replace(PrinterState.empty(), subtask_name="Benchy", gcode_state="FINISH", **kw)


def event(kind, st=None, hms=None) -> Event:
    return Event(kind, ("Benchy", "1", "t"), AT, st or state(), hms)


def test_render_finished_ru():
    cost = full_cost(8, SPOOL, 52, 0.4444, TARIFF, AMORT, currency="UAH")
    text = render_event(event(EventKind.FINISHED), HmsTexts(), cost, symbol="грн")
    assert "✅ Печать завершена" in text
    assert "Benchy" in text
    assert "14:30" in text
    assert text.split("\n")[-4:] == SAMPLE_LINES


def test_render_finished_without_cost():
    text = render_event(event(EventKind.FINISHED), HmsTexts(), None)
    assert "✅ Печать завершена" in text
    assert "грн" not in text and "итого" not in text


def test_render_finished_without_filament_cost():
    cost = full_cost(8, None, 52, 0.4444, TARIFF, None, currency="UAH")
    text = render_event(event(EventKind.FINISHED), HmsTexts(), cost, symbol="грн")
    assert "⚡ свет 1.92 грн (0.44 кВт·ч × 4.32)" in text
    assert "🧵 пластик: цена неизвестна" in text


# -- cost lines (evaluation Task 2) ------------------------------------------------

SPOOL = Spool(
    id=3, brand="Bambu", material="PLA", color_name="Black", color_hex="#000000", filament_preset=None,
    price_uah=700.0, net_g=1000.0, remaining_g=1000.0, active=True,
)
AMORT = Amortization(date(2024, 6, 1), 30000.0, 5000.0, 2.0, "UAH")
TWO_ZONE = Tariff(valid_from=date(2024, 6, 1), day_uah=4.32, night_uah=2.16)
SAMPLE_LINES = [
    "🧵 пластик 5.60 грн (8 г × 700 грн/кг)",
    "⚡ свет 1.92 грн (0.44 кВт·ч × 4.32)",
    "🛠 амортизация 6.93 грн (52 мин × 8.00 грн/ч)",
    "💰 итого 14.45 грн",
]


def test_render_cost_exact_lines():
    cost = full_cost(8, SPOOL, 52, 0.4444, TARIFF, AMORT, currency="UAH")
    assert render_cost(cost, "грн") == SAMPLE_LINES


def test_render_cost_without_amortization_excludes_it():
    cost = full_cost(8, SPOOL, 52, 0.4444, TARIFF, None, currency="UAH")
    assert render_cost(cost, "грн") == [*SAMPLE_LINES[:2], "🛠 амортизация: не задана", "💰 итого 7.52 грн"]


def test_render_cost_before_slicing_has_no_time():
    cost = full_cost(8, SPOOL, None, None, TARIFF, AMORT, currency="UAH")
    assert render_cost(cost, "грн") == [SAMPLE_LINES[0], "⏱ время неизвестно до нарезки", "💰 итого 5.60 грн"]


def test_render_cost_two_zone_says_if_started_now():
    start = datetime(2026, 6, 1, 19, 0, tzinfo=UTC)  # 22:00 Kyiv, the night starts at 23:00
    cost = full_cost(8, SPOOL, 120, 0.45, TWO_ZONE, None, currency="UAH", start=start, settings=Settings())
    power = render_cost(cost, "грн", start_now=True)[1]
    assert power.startswith(f"⚡ свет {cost.power.amount:.2f} грн (0.45 кВт·ч × ")
    assert power.endswith(" в среднем, если начать сейчас)")
    assert "если начать сейчас" not in render_cost(cost, "грн")[1]
    single = full_cost(8, SPOOL, 52, 0.4444, TARIFF, None, currency="UAH")
    assert "если начать сейчас" not in render_cost(single, "грн", start_now=True)[1]


def test_render_cost_escapes_the_symbol():
    cost = full_cost(8, SPOOL, 52, 0.4444, TARIFF, AMORT, currency="UAH")
    lines = render_cost(cost, "<$*>")
    assert lines[-1] == "💰 итого 14.45 &lt;\\$\\*&gt;"
    assert all("<" not in line and "*>" not in line for line in lines)


def test_render_cost_refused_names_the_input_in_russian():
    eur = Tariff(valid_from=date(2024, 6, 1), day_uah=0.25, night_uah=None, currency="EUR")
    cases = {
        "катушка 3 в UAH": full_cost(8, SPOOL, 52, 0.44, eur, None, currency="EUR"),
        "тариф с 01.06.2024 в UAH": full_cost(8, None, 52, 0.44, TARIFF, None, currency="EUR"),
        "амортизация с 01.06.2024 в UAH": full_cost(8, None, 52, 0.44, eur, AMORT, currency="EUR"),
    }
    for words, cost in cases.items():
        (line,) = render_cost(cost, "€")
        assert line.startswith("Стоимость не посчитана: ") and words in line and "EUR" in line
        assert "—" not in line and ";" not in line


def test_tariff_reminder_uses_the_symbol():
    assert tariff_reminder(TARIFF, "€") == "Проверь тариф на электроэнергию: сейчас 4.32 €/кВт·ч с 01.06.2024"
    assert tariff_reminder(TWO_ZONE, "грн") == (
        "Проверь тариф на электроэнергию: сейчас день 4.32 / ночь 2.16 грн/кВт·ч с 01.06.2024"
    )


def test_settings_summary_shows_the_new_whitelist_keys():
    parts = _setting_parts({
        "wall_generator": "classic", "top_shell_layers": 6, "bottom_shell_layers": 5,
        "outer_wall_speed": 60, "seam_position": "back", "ironing_type": "top",
    })
    assert parts == ["стенки classic", "верх/низ 6/5", "внешняя стенка 60 мм/с", "шов сзади", "разглаживание"]
    assert _setting_parts({"top_shell_layers": 7}) == ["верх 7 слоёв"]
    assert _setting_parts({"bottom_shell_layers": 3, "ironing_type": "no ironing"}) == [
        "низ 3 слоя", "без разглаживания"
    ]


def test_settings_summary_shows_acceleration_and_scarf():
    assert _setting_parts({"outer_wall_acceleration": 2000, "seam_slope_type": "all"}) == [
        "ускорение внешней стенки 2000", "скошенный шов"
    ]
    assert _setting_parts({"seam_slope_type": "none"}) == ["без скошенного шва"]


def test_explicit_no_scarf_is_named():
    from bambu_mcp.messages import explicit_line

    line = explicit_line({"seam_slope_type": "none"})
    assert line == "✍️ твои настройки: без скошенного шва"
    assert "—" not in line and ";" not in line


def test_no_hardcoded_grn_left():
    """The currency symbol comes from the store: only its stored default spells it."""
    src = Path(__file__).resolve().parents[1] / "src"
    allowed = {src / "bambu_mcp" / "store" / "db.py"}
    found = [
        f"{path.relative_to(src)}:{n}"
        for path in sorted(src.rglob("*.py"))
        if path not in allowed
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if "грн" in line
    ]
    assert found == []


def test_render_hms_unknown_text():
    h = Hms(attr=0x0C000300, code=0x00010001)
    text = render_event(event(EventKind.HMS_ERROR, hms=h), HmsTexts(), None)
    assert r"0C00\_0300\_0001\_0001" in text  # escaped for Markdown


def test_render_hms_known_text():
    h = Hms(attr=0x0C000300, code=0x00030001)
    texts = HmsTexts(hms={"0C00_0300_0003_0001": "Nozzle clogged"})
    text = render_event(event(EventKind.HMS_WARNING, hms=h), texts, None)
    assert "Nozzle clogged" in text and r"0C00\_0300\_0003\_0001" in text


def test_render_plate_cooled_shows_the_bed_temperature():
    text = render_event(event(EventKind.PLATE_COOLED, state(bed_temp=34.5)), HmsTexts(), None)
    assert text.split("\n") == ["🧊 Стол остыл, можно снимать", "Benchy, 14:30", "Стол: 34.5 °C"]


def test_render_other_kinds_have_title():
    for kind in EventKind:
        if kind in (EventKind.HMS_ERROR, EventKind.HMS_WARNING):
            continue
        assert "Benchy" in render_event(event(kind), HmsTexts(), None)


def test_post_print_button_ids():
    rows = post_print_buttons(12)
    ids = [b.id for row in rows for b in row]
    assert ids == ["fit:12:ok", "fit:12:tight", "fit:12:loose", "fit:12:failed"]
    assert all(b.text for row in rows for b in row)


def _spool(i: int) -> Spool:
    return Spool(i, "Brand", "PLA", "Red", "#ff0000", None, 600.0, 1000.0, 800.0, True)


def test_spool_buttons_ids():
    rows = spool_buttons(12, [_spool(3), _spool(4), _spool(5)])
    ids = [b.id for row in rows for b in row]
    assert ids == ["spool:12:3", "spool:12:4", "spool:12:5", "spool:12:none"]
    assert all(len(row) <= 8 for row in rows)
    assert all(len(b.text) <= 64 for row in rows for b in row)


def test_render_duration_hours_padded():
    for kind in (EventKind.FINISHED, EventKind.FAILED, EventKind.CANCELLED):
        text = render_event(event(kind), HmsTexts(), None, duration_min=65)
        assert "Длительность: 1 ч 05 мин" in text


def test_render_duration_under_hour():
    text = render_event(event(EventKind.FINISHED), HmsTexts(), None, duration_min=28)
    assert "Длительность: 28 мин" in text


def test_render_duration_full_hours_and_omitted():
    assert "Длительность: 2 ч 00 мин" in render_event(
        event(EventKind.FINISHED), HmsTexts(), None, duration_min=120
    )
    assert "Длительность" not in render_event(event(EventKind.FINISHED), HmsTexts(), None)
    assert "Длительность" not in render_event(
        event(EventKind.STARTED), HmsTexts(), None, duration_min=65
    )


def test_render_uses_given_timezone():
    from zoneinfo import ZoneInfo

    assert "14:30" in render_event(event(EventKind.STARTED), HmsTexts(), None)
    assert "12:30" in render_event(event(EventKind.STARTED), HmsTexts(), None, tz=ZoneInfo("UTC"))
    assert "21:30" in render_event(
        event(EventKind.STARTED), HmsTexts(), None, tz=ZoneInfo("Asia/Tokyo")
    )


def test_md_literal_escapes_markdown_and_html():
    from bambu_mcp.messages import md_literal

    assert md_literal("a_b*c`d[e]f~g|h=i$j\\k") == r"a\_b\*c\`d\[e\]f\~g\|h\=i\$j\\k"
    assert md_literal("<b>&") == "&lt;b&gt;&amp;"
    assert md_literal("plain кубик 1.0") == "plain кубик 1.0"


def test_job_name_and_hms_text_are_escaped():
    st = state()
    st = replace(st, subtask_name="my_part*v2")
    text = render_event(event(EventKind.STARTED, st), HmsTexts(), None)
    assert r"my\_part\*v2" in text and "my_part" not in text

    h = Hms(attr=0x0C000300, code=0x00030001)
    texts = HmsTexts(hms={"0C00_0300_0003_0001": "Check *nozzle* [A]"})
    text = render_event(event(EventKind.HMS_WARNING, st, hms=h), texts, None)
    assert r"Check \*nozzle\* \[A\]" in text
    assert r"0C00\_0300\_0003\_0001" in text


def test_questions_escape_the_name():
    from bambu_mcp.messages import fit_question, spool_question

    assert fit_question("a_b") == r"Как села деталь «a\_b»?"
    assert fit_question(None) == "Как села деталь «без названия»?"
    assert spool_question("a_b").startswith(r"С какой катушки печаталась «a\_b»?")


def test_render_end_unknown_and_lost():
    finished = Event(EventKind.FINISHED, ("Benchy", "1", "t"), AT, state(), end_unknown=True)
    text = render_event(finished, HmsTexts(), None, duration_min=30)
    assert text.startswith("✅ Печать завершена")
    assert "Точное время окончания неизвестно" in text
    assert "Длительность" not in text

    lost = Event(EventKind.FAILED, ("Benchy", "1", "t"), AT, state(), end_unknown=True, lost=True)
    text = render_event(lost, HmsTexts(), None)
    assert text.splitlines()[0] == "❌ Печать прервана, пока сервис не видел"
    assert "Benchy" in text


# -- the final fix round: a cost in another currency, refusals at close, the variant table --


def test_render_cost_in_another_currency_shows_its_iso_code():
    cost = full_cost(8, SPOOL, 52, 0.4444, TARIFF, AMORT, currency="UAH")
    lines = render_cost(cost, "€", code="EUR")  # recorded in UAH, the currency is EUR now
    assert lines[-1] == "💰 итого 14.45 UAH" and lines[0] == "🧵 пластик 5.60 UAH (8 г × 700 UAH/кг)"
    assert not any("€" in line for line in lines)
    assert render_cost(cost, "грн", code="UAH") == SAMPLE_LINES


def test_render_finished_in_another_currency_and_refused():
    cost = full_cost(8, SPOOL, 52, 0.4444, TARIFF, AMORT, currency="UAH")
    text = render_event(event(EventKind.FINISHED), HmsTexts(), cost, symbol="€", code="EUR")
    assert text.split("\n")[-1] == "💰 итого 14.45 UAH" and "€" not in text
    refused = full_cost(None, None, 52, 0.44, TARIFF, None, currency="EUR")
    text = render_event(event(EventKind.FINISHED), HmsTexts(), refused, symbol="€", code="EUR")
    assert text.split("\n")[-1] == "Стоимость не посчитана: тариф с 01.06.2024 в UAH, а печать в EUR"


def test_emoji_markup_matches_the_owners_samples():
    from bambu_mcp.messages import EMOJI, explicit_line, goal_buttons, goal_line, keycap, render_variants

    assert [keycap(n) for n in (1, 6, 10, 11, 16)] == ["1️⃣", "6️⃣", "🔟", "11", "16"]
    base = {"n": 1, "status": "ok", "settings": {"wall_loops": 3, "sparse_infill_density": 15,
            "sparse_infill_pattern": "gyroid"}, "minutes": 40, "grams": 7.0, "cost": 10.0, "currency": "UAH",
            "strength_ratio": 1.0}
    chosen = {**base, "n": 2, "minutes": 49, "grams": 8.0, "cost": 12.8, "strength_ratio": 1.2,
              "settings": {"wall_loops": 3, "sparse_infill_density": 25, "sparse_infill_pattern": "gyroid",
                           "top_shell_layers": 7, "bottom_shell_layers": 5}}
    lines = render_variants([base, chosen], 2, "грн", code="UAH")
    assert lines[0] == "📊 Варианты:"
    assert lines[2] == "2️⃣ ✅ 3 стенки 25% gyroid, верх/низ 7/5 · ⏱ 49 мин · ⚖️ 8 г · 💰 12.80 грн · 💪 1.2×"
    assert goal_line("strength", None, "owner", None) == "🎯 цель: прочно (выбрал ты)"
    assert explicit_line({"wall_loops": 4}) == "✍️ твои настройки: 4 стенки"
    texts = [b.text for row in goal_buttons(1, "strength") for b in row]
    assert texts == ["⚖️ Обычно", "⚡ Быстро", "✅ 💪 Прочно", "✨ Красиво", "💸 Дёшево", "🪶 Легко", "🎯 Точно",
                     "💧 Герметично"]
    assert all(len(t) <= 64 for t in texts) and EMOJI["chosen"] == "✅"


def test_render_variants_uses_each_entry_currency():
    from bambu_mcp.messages import render_variants

    base = {"n": 1, "status": "ok", "settings": {"wall_loops": 3}, "minutes": 50, "grams": 8.0,
            "cost": 14.454, "currency": "UAH", "strength_ratio": 1.0}
    other = {**base, "n": 2, "settings": {"wall_loops": 4}, "currency": "EUR", "cost": 1.5, "strength_ratio": None}
    lines = render_variants([base, other], 1, "грн", code="UAH")
    assert lines == [
        "📊 Варианты:",
        "1️⃣ ✅ 3 стенки · ⏱ 50 мин · ⚖️ 8 г · 💰 14.45 грн · 💪 1.0×",
        "2️⃣ 4 стенки · ⏱ 50 мин · ⚖️ 8 г · 💰 1.50 EUR · 💪 ?",
    ]


def test_control_buttons_order():
    from bambu_mcp.messages import PAUSE_BUTTON_TEXT, RESUME_BUTTON_TEXT, STOP_ASK_TEXT, control_buttons

    running = control_buttons("12", False)
    paused = control_buttons("12", True)
    assert [(b.id, b.text) for b in running[0]] == [("pause:12", PAUSE_BUTTON_TEXT), ("stop:ask:12", STOP_ASK_TEXT)]
    assert [(b.id, b.text) for b in paused[0]] == [("resume:12", RESUME_BUTTON_TEXT), ("stop:ask:12", STOP_ASK_TEXT)]
    assert len(running) == len(paused) == 1


def test_render_halfway_ru():
    st = replace(state(percent=50, remaining_min=65, layer=40, total_layers=80), gcode_state="RUNNING")
    text = render_event(event(EventKind.HALFWAY, st), HmsTexts(), None)
    assert text.splitlines() == ["🕐 Половина печати", "Benchy, 14:30", "Готово 50%, осталось 1 ч 05 мин", "Слой 40 из 80"]
    assert ";" not in text and "—" not in text
    bare = render_event(event(EventKind.HALFWAY, state(percent=51)), HmsTexts(), None)
    assert bare.splitlines()[2] == "Готово 51%"


def test_cost_line_says_why_plastic_is_unknown():
    from bambu_mcp.cost import CostBreakdown, Money
    from bambu_mcp.messages import render_cost

    cost = CostBreakdown(None, Money(1.0, "UAH"), None, Money(1.0, "UAH"), "UAH", plastic_note="в принтере нет флешки")
    assert render_cost(cost, "грн")[0] == "🧵 пластик: граммы неизвестны, в принтере нет флешки"


def _confirmation(filaments=()):
    from bambu_mcp.messages import render_start_confirmation
    from bambu_mcp.proposal import SlotChoice

    return render_start_confirmation(
        "paw", plate=None, slot_choice=SlotChoice(0, 2, 5, None, color_name="древесный", tray_type="PLA"),
        minutes=35, grams=10.1, plate_type="Textured PEI Plate", warnings=(), filaments=filaments,
    ).split("\n")


def test_single_colour_confirmation_names_the_slot():
    assert _confirmation()[1].startswith("слот 3")


def test_multi_colour_confirmation_has_no_single_slot_line():
    lines = _confirmation(("🎨 Цвет 1 (#FFFFFF): слот 3", "🎨 Цвет 3 (#792B36): слот 4"))
    assert lines[1] == r"Всего \~35 мин, 10 г"
    assert lines[2:4] == ["🎨 Цвет 1 (#FFFFFF): слот 3", "🎨 Цвет 3 (#792B36): слот 4"]
    assert not any(line.startswith("слот ") for line in lines)


def test_drying_reminder_text():
    from bambu_mcp.messages import drying_reminder

    a = Spool(id=7, brand="SUNLU", material="PETG", color_name="белый", color_hex="#FFFFFF", filament_preset=None,
              price_uah=1, net_g=1000, remaining_g=900, active=True)
    b = replace(a, id=3, material="PA", color_name="чёрный")
    text = drying_reminder({0: [(a, 25)], 1: [(b, None)]})
    assert "AMS 1" in text and "AMS 2" in text
    assert "№7 SUNLU PETG белый" in text and "25 дн. назад" in text
    assert "№3 SUNLU PA чёрный: когда сушилась, неизвестно" in text
    assert text.endswith("Сушить: попроси ассистента или нажми в Складе.")
    assert "—" not in text and ";" not in text


# -- the empty-plate check's line (plan 2026-12-04-plate-check) ------------------------------------

def _verdict(status, reason=None):
    from bambu_mcp.plate_check import PlateVerdict

    return PlateVerdict(status, reason, None, None, None)


def test_plate_verdict_empty():
    from bambu_mcp.messages import render_plate_verdict

    assert render_plate_verdict(_verdict("empty"), "Textured PEI Plate") == (
        "Стол пуст ✓ (по снимку). Кнопка действует 10 минут.")


def test_plate_verdict_occupied():
    from bambu_mcp.messages import render_plate_verdict

    assert render_plate_verdict(_verdict("occupied"), "Textured PEI Plate") == (
        "⚠️ На столе что-то есть, глянь на снимок. Если стол пуст, просто нажми «Печатать». "
        "Кнопка действует 10 минут.")


@pytest.mark.parametrize(
    ("reason", "why"),
    [
        ("no_reference", "нет снимка пустого стола для Textured PEI"),
        ("dark", "слишком темно"),
        ("light_off", "свет в камере выключен"),
        ("light", "свет сильно другой, чем на эталоне"),
        ("mismatch", "снимок не похож на эталон"),
        ("shifted", "стол стоит не так, как на эталоне"),
        ("doubt", "результат неуверенный"),
        ("error", "ошибка проверки"),
    ],
)
def test_plate_verdict_unsure(reason, why):
    from bambu_mcp.messages import render_plate_verdict

    assert render_plate_verdict(_verdict("unsure", reason), "Textured PEI Plate") == (
        f"Проверить стол не удалось: {why}. Глянь на снимок. Кнопка действует 10 минут.")


def test_plate_verdict_camera_failed():
    from bambu_mcp.messages import render_plate_verdict

    assert render_plate_verdict(_verdict("unsure", "camera"), "Cool Plate") == (
        "Проверить стол не удалось: камера не ответила. Посмотри на стол сам. Кнопка действует 10 минут.")


def test_plate_verdict_escapes_the_plate_name():
    from bambu_mcp.messages import render_plate_verdict

    assert r"Odd\_Plate" in render_plate_verdict(_verdict("unsure", "no_reference"), "Odd_Plate")


def test_no_verdict_keeps_old_line():
    assert _confirmation()[-1] == "Проверь, что стол чистый и пустой. Кнопка действует 10 минут."


def test_confirmation_ends_with_the_verdict():
    from bambu_mcp.messages import render_start_confirmation
    from bambu_mcp.proposal import SlotChoice

    text = render_start_confirmation(
        "paw", plate=None, slot_choice=SlotChoice(0, 2, 5, None, color_name="древесный", tray_type="PLA"),
        minutes=35, grams=10.1, plate_type="Textured PEI Plate", warnings=(), plate_verdict=_verdict("empty"),
    )
    assert text.split("\n")[-1] == "Стол пуст ✓ (по снимку). Кнопка действует 10 минут."
    assert "Проверь, что стол" not in text


def test_verdict_texts_have_no_em_dash_or_semicolon():
    from bambu_mcp.messages import render_plate_verdict

    reasons = ["no_reference", "camera", "dark", "light_off", "light", "mismatch", "shifted", "doubt", "error"]
    lines = [render_plate_verdict(_verdict("empty"), "Cool Plate"),
             render_plate_verdict(_verdict("occupied"), "Cool Plate"),
             *(render_plate_verdict(_verdict("unsure", r), "Cool Plate") for r in reasons)]
    assert not any("—" in line or ";" in line for line in lines)


def test_question_with_verdict_fits_a_photo_caption():
    """With a frame the question goes as a photo caption: Telegram takes at most 1024 characters."""
    from bambu_mcp.messages import CAPTION_MAX, render_start_confirmation
    from bambu_mcp.proposal import SlotChoice

    cost = CostBreakdown(Money(123.45, "UAH"), Money(45.67, "UAH"), Money(12.5, "UAH"), Money(181.62, "UAH"), "UAH",
                         grams=812.4, price_per_kg=650.0, kwh=4.8, power_rate=4.32, two_zone=True, minutes=1439,
                         amort_rate=0.5)
    text = render_start_confirmation(
        "очень длинное имя задания для проверки длины подписи под снимком стола",
        plate=12, slot_choice=SlotChoice(0, 2, 5, None, color_name="древесный", tray_type="PLA"),
        minutes=1439, grams=812.4, plate_type="Textured PEI Plate",
        warnings=("в катушке может не хватить пластика: нужно 812 г, осталось 790 г",
                  "сопло 0.4 мм, а файл нарезан под 0.6 мм, проверь перед печатью",
                  "катушка давно не сушилась, PETG тянет влагу"),
        cost=cost,
        filaments=tuple(f"🎨 Цвет {i} (#79{i}B36): слот {i}, PETG Basic тёмно-зелёный, 203 г" for i in range(1, 5)),
        plate_verdict=_verdict("unsure", "no_reference"),
    )
    assert len(text) <= CAPTION_MAX == 1024


def test_price_drop_notice():
    from bambu_mcp.messages import price_drop_notice

    text = price_drop_notice("PLA+ ELEGOO", "чёрный", "hotline.ua", 784.0, 784.0, 850.0,
                             "https://hotline.ua/ua/x/", symbol="грн")
    assert text == ("📉 PLA+ ELEGOO, чёрный: 784 грн в hotline.ua (784 грн/кг), за 30 дней было от 850 грн.\n"
                    "[Открыть](https://hotline.ua/ua/x/)")
    paid = price_drop_notice("PETG SUNLU", None, "shop.example.ua", 650.5, None, None,
                             "https://shop.example.ua/p(1)", symbol="грн", paid_per_kg=800.0)
    assert paid.startswith("📉 PETG SUNLU: 650.5 грн в shop.example.ua, ты платил 800 грн/кг.")
    assert paid.endswith("[Открыть](https://shop.example.ua/p%281%29)")
    for t in (text, paid):
        assert "—" not in t and ";" not in t


def test_compiler_line():
    from bambu_mcp.messages import compiler_line

    assert compiler_line({"lines": ["шов в канале"], "rules": {"bed_chamfer": {"edges": 4}}}) == \
        "🧩 Компилятор: шов в канале, фаска по низу (4)"
    assert compiler_line(None) is None
    assert compiler_line({"roles": True, "role_map": "kept", "lines": [], "rules": {}}) is None
    rules = {"teardrop": {"holes": 2}, "sacrificial_bridge": {"holes": 1}, "overhang_chamfer": {"edges": 3, "faces": 2},
             "new_rule": {"edges": 1}}
    assert compiler_line({"lines": [], "rules": rules}) == (
        "🧩 Компилятор: каплевидные отверстия (2), жертвенный мостик (1), фаски вместо скруглений (5), "
        "new\\_rule (1)"
    )
    off = {"roles": False, "role_map": "kept", "lines": [], "rules": {}}
    assert compiler_line(off) == "🧩 Компилятор: роли детали не применены (выключены)"
    unread = {"roles": True, "role_map": "unread", "lines": [], "rules": {"bed_chamfer": {"edges": 1}}}
    assert compiler_line(unread) == "🧩 Компилятор: фаска по низу (1), роли детали не прочитаны"
    for text in (compiler_line(off), compiler_line(unread)):
        assert "—" not in text and ";" not in text


def test_small_part_line_and_buttons():
    from bambu_mcp.messages import small_part_buttons, small_part_line

    line = small_part_line({"layers": 100, "cooling_layers": 64})
    assert "Мелкая деталь: 64 % слоёв замедлены для охлаждения" in line
    assert "—" not in line and ";" not in line
    assert small_part_line({"layers": 3, "cooling_layers": 1}).count("33 %") == 1
    (row,) = small_part_buttons(7)
    assert [(b.id, b.text) for b in row] == [("job:7:copies:2", "2 копии"), ("job:7:copies:4", "4 копии"),
                                             ("job:7:tower", "Башня")]


def test_small_part_offer_without_a_tower():
    from bambu_mcp.messages import small_part_buttons, small_part_line

    line = small_part_line({"layers": 100, "cooling_layers": 64}, tower=False)
    assert "Мелкая деталь: 64 % слоёв" in line and "Копии на пластине" in line and "башн" not in line
    assert "—" not in line and ";" not in line
    (row,) = small_part_buttons(7, tower=False)
    assert [b.id for b in row] == ["job:7:copies:2", "job:7:copies:4"]


def _bed_facts(mm2: float):
    from bambu_mcp.rolemap import RoleFacts

    return RoleFacts(height_mm=30.0, cosmetic_share=0.1, seam_cover=0.5, cosmetic_bed_mm2=mm2,
                     cosmetic_top_mm2=0.0, cosmetic_topmost_mm2=0.0)


def test_tip_names_an_owned_smooth_plate():
    from bambu_mcp.messages import plate_tip
    from bambu_mcp.store.models import Plate

    plates = [Plate(1, "Текстура", "Textured PEI Plate", True), Plate(3, "Холодная", "Cool Plate", False),
              Plate(2, "Гладкая", "Smooth PEI Plate", False)]
    tip = plate_tip(_bed_facts(400), "Textured PEI Plate", plates, ())
    assert tip == "Низ детали виден: на пластине «Гладкая» он выйдет гладким."
    plates[1] = Plate(3, "Холодная", "Cool Plate", True)  # a smooth default goes first
    assert "«Холодная»" in plate_tip(_bed_facts(400), "Textured PEI Plate", plates, "")


def test_tip_without_a_smooth_plate():
    from bambu_mcp.messages import plate_tip
    from bambu_mcp.store.models import Plate

    tip = plate_tip(_bed_facts(400), "Textured PEI Plate", [Plate(1, "Т", "Textured PEI Plate", True)], ())
    assert tip == "Низ детали виден: на текстурной пластине он выйдет с текстурой."
    assert "—" not in tip and ";" not in tip


@pytest.mark.parametrize("case", ["no facts", "small bed area", "already smooth", "owner chose the plate"])
def test_no_tip(case):
    from bambu_mcp.messages import plate_tip
    from bambu_mcp.store.models import Plate

    plates = [Plate(1, "Т", "Textured PEI Plate", True), Plate(2, "Г", "Smooth PEI Plate", False)]
    facts, plate_type, explicit = _bed_facts(400), "Textured PEI Plate", ()
    if case == "no facts":
        facts = None
    elif case == "small bed area":
        facts = _bed_facts(99.9)
    elif case == "already smooth":
        plate_type = "Smooth PEI Plate"
    else:
        explicit = ("curr_bed_type",)
    assert plate_tip(facts, plate_type, plates, explicit) is None


def test_single_part_button():
    from bambu_mcp.messages import single_part_buttons

    ((button,),) = single_part_buttons(7)
    assert button.id == "job:7:single" and button.text == "Одна деталь"
