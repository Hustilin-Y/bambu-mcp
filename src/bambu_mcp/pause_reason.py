"""Why the printer paused, and whether the service may resume it by itself (owner 2026-12-10).

The reason is read from the printer's report: ``stg_cur`` (the community list of Bambu stages,
ha-bambulab pybambu/const.py CURRENT_STAGE_IDS, no official source), ``print_error`` and the HMS
list. Only a stage the owner listed in ``auto_resume_stages`` is resumed: the owner's own pauses
and the emergencies below never are, and neither is a pause with an HMS or a print error.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from bambu_mcp.printer.hms import hms_code, severity
from bambu_mcp.printer.state import PrinterState

# The owner's own pauses: from the screen or an app, and the pauses he puts in the G-code (magnets).
OWNER_STAGES: dict[int, str] = {
    5: "пауза из G-code (M400)",
    16: "поставлена вручную",
    30: "пауза из G-code",
}
EMERGENCY_STAGES: dict[int, str] = {
    6: "закончился филамент",
    17: "падает передняя крышка",
    20: "сбой температуры сопла",
    21: "сбой температуры стола",
    23: "пропуск шагов",
    26: "AMS не отвечает",
    27: "слабо крутится вентилятор термобарьера",
    28: "сбой температуры камеры",
    32: "пластик налип на сопло",
    33: "сбой резака",
    34: "ошибка первого слоя",
    35: "засор сопла",
}
NEVER_STAGES = frozenset(OWNER_STAGES) | frozenset(EMERGENCY_STAGES)
SERVICE_PAUSE_TEXT = "поставлена кнопкой «Пауза»"
XCAM_MODULE = 0x0C  # the AI camera's HMS module: spaghetti, first layer, clumps on the nozzle

PauseKind = Literal["owner", "emergency", "resumable", "unknown"]


@dataclass(frozen=True)
class PauseReason:
    kind: PauseKind
    text: str  # Russian, for the owner's message; the raw fields for an unknown pause


def classify(state: PrinterState, resumable: tuple[int, ...] | frozenset[int], *, owner_pause: bool = False) -> PauseReason:
    """The reason of the pause ``state`` reports. ``owner_pause``: the service sent this print's pause."""
    stage = state.stage
    if owner_pause:
        return PauseReason("owner", SERVICE_PAUSE_TEXT)
    if stage in OWNER_STAGES:
        return PauseReason("owner", OWNER_STAGES[stage])
    if stage in EMERGENCY_STAGES:
        return PauseReason("emergency", EMERGENCY_STAGES[stage])
    for h in state.hms:
        if severity(h) != "info" or h.attr >> 24 == XCAM_MODULE:
            return PauseReason("emergency", f"ошибка принтера HMS_{hms_code(h)}")
    if state.print_error:
        return PauseReason("emergency", f"ошибка принтера {state.print_error:08X}")
    if stage is not None and stage in resumable:
        return PauseReason("resumable", f"принтер сам встал на паузу (stg_cur {stage})")
    return PauseReason("unknown", raw_fields(state))


def raw_fields(state: PrinterState) -> str:
    """stg_cur, mc_print_sub_stage, print_error and HMS as the printer sent them, for the log and the owner."""
    def num(value: int | None) -> str:
        return "-" if value is None else str(value)

    error = f"{state.print_error:08X}" if state.print_error else "0"
    hms = " ".join(hms_code(h) for h in state.hms) or "-"
    return f"stg_cur {num(state.stage)}, mc_print_sub_stage {num(state.sub_stage)}, print_error {error}, HMS {hms}"
