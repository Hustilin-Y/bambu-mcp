"""AMS drying refusals and the printer's reasons in Russian (design 2026-11-28, 17.4, 17.5)."""

from __future__ import annotations

DRY_WATCH_S = 30.0  # a start shows in the printer's reports within this, or it was not taken
EARLY_LEFT_MIN = 10  # a run that ended with more minutes left than this was stopped, not finished
OWN_STOP_S = 300.0  # an end within this after our stop is ours: no Telegram text
ACTIVE = ("checking", "drying", "cooling", "stopping")

# dry_sf_reason codes (Bambu Studio DevFilaSystem.cpp)
REASONS = {
    0: "Принтер занят задачей",
    1: "Не хватает мощности",
    2: "AMS занят",
    3: "Филамент в выходе AMS: выгрузи его",
    4: "AMS запускается",
    5: "Недоступно в этом режиме",
    6: "Уже сушит",
    7: "Идёт обновление",
    8: "Нужно питание от адаптера",
    9: "AMS закрывается",
    10: "Филамент в выходе AMS: выгрузи вручную",
}

TEXTS = {
    "unsupported": "Этот принтер не умеет сушить AMS.",
    "no_unit": "Принтер не прислал этот AMS.",
    "busy": "Во время печати сушка недоступна.",
    "offline": "Принтер не на связи.",
    "stale": "Жду отчёт принтера, попробуй через пару секунд.",
    "already": "AMS уже сушит, сначала останови.",
    "not_drying": "AMS сейчас не сушит.",
    "stopping": "AMS уже останавливается.",
    "range": "Температура или время вне допустимого.",
    "refused": "Принтер не принял команду сушки.",
}


def reason_text(codes: tuple[int, ...]) -> str:
    return "; ".join(REASONS.get(c, f"причина {c}") for c in codes)


class DryRefused(Exception):
    """Nothing was sent. ``code`` a key of TEXTS (or "reason"), ``text`` Russian, the message English."""

    def __init__(self, code: str, english: str, text: str | None = None) -> None:
        super().__init__(english)
        self.code = code
        self.text = text or TEXTS.get(code, english)
