"""The print gate: what a start confirmation is bound to, its ids, and the pre-flight checks."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from bambu_mcp.manifest import ManifestError, parse_manifest
from bambu_mcp.messages import _HINT_WORDS, md_literal
from bambu_mcp.printer.hms import hms_code, severity
from bambu_mcp.printer.state import EXTERNAL_AMS, EXTERNAL_TRAY, PrinterState, ordered_states
from bambu_mcp.proposal import EXTERNAL_SLOT_NUMBER, SlotChoice, _color_match, job_material, slot_number, slot_words
from bambu_mcp.store.models import CONFIRMATION_TTL_S, Job, Spool
from bambu_profiles import PrinterProfile, load_profile
from slice_agent.output import OutputError, read_output

__all__ = [
    "CONFIRMATION_TTL_S",
    "SPOOL_MARGIN",
    "ControlRefused",
    "Preflight",
    "PrintRefused",
    "PrintFileError",
    "PrintFileInfo",
    "gate_hash",
    "new_confirmation_id",
    "preflight",
    "print_file_info",
]

SPOOL_MARGIN = 1.15  # the spool must hold the plate's grams plus 15 %
# Storage kind -> (about it, without it), in the genitive the sentences need.
_STORAGE = {"usb": ("флешке", "флешки"), "sd": ("microSD-карте", "microSD-карты")}
BLOCKING_HMS = {"fatal": "критическая", "serious": "серьёзная"}
NOZZLE_TOLERANCE_MM = 0.001
_MD5_RE = re.compile(r"[0-9A-Fa-f]{32}")
_MD5_MAX_BYTES = 256


class PrintRefused(Exception):
    """A print was not prepared. ``lines``: Russian, Markdown-escaped, one per reason.

    ``str()`` is for Claude: the English ``detail`` when there is one, else the lines.
    """

    def __init__(self, lines: list[str], detail: str | None = None) -> None:
        self.lines = list(lines)
        super().__init__(detail or "print refused: " + " / ".join(self.lines))


class ControlRefused(Exception):
    """``pause_print`` or ``request_stop`` sent nothing. The message is English, for Claude."""


def new_confirmation_id() -> str:
    """A random 128-bit id, as 32 hex characters."""
    return secrets.token_hex(16)


def gate_hash(
    file_sha256: str,
    plate: int,
    ams: int,
    slot: int,
    serial: str,
    nozzle: str,
    plate_type: str,
    slots: dict[int, int] | None = None,
    spools: dict[int, int] | None = None,
) -> str:
    """sha256 hex of a canonical JSON of everything a start confirmation is bound to.

    ``slots`` {filament index: slot} binds a multi-colour start to its whole mapping; without it
    the hash is exactly the single-slot one. ``spools`` {filament index (0: the only one): spool id}
    binds it to the spools the owner read in the question.

    The press recomputes it from the current state: any difference means the owner
    confirmed something else, and the start is refused.
    """
    canonical = json.dumps(
        {
            "ams": ams,
            "file_sha256": file_sha256,
            "nozzle": nozzle,
            "plate": plate,
            "plate_type": plate_type,
            "serial": serial,
            "slot": slot,
            **({"slots": {str(k): v for k, v in sorted(slots.items())}} if slots else {}),
            **({"spools": {str(k): v for k, v in sorted(spools.items())}} if spools else {}),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# -- the print file ------------------------------------------------------------------


class PrintFileError(Exception):
    """The sliced file cannot be printed as is. English, no path: safe to show to Claude."""


@dataclass(frozen=True)
class FilamentUse:
    """One filament of a sliced plate: its index in the file, material and grams."""

    index: int
    material: str
    grams: float


@dataclass(frozen=True)
class PrintFileInfo:
    """One plate of a sliced file: what ``project_file`` sends and pre-flight checks."""

    md5: str  # Metadata/plate_<n>.gcode.md5, as Bambu Studio wrote it
    grams: float  # all filaments of the plate
    minutes: float
    filament_types: tuple[str, ...]  # distinct materials of the plate, in file order
    filament_count: int = 1  # filament ids the plate uses: project_file maps exactly one slot
    # What the file was sliced for; None only for an info built by hand (the check is skipped).
    printer_model: str | None = None
    bed_xy: tuple[int, int] | None = None
    filaments: tuple[FilamentUse, ...] = ()  # each filament the plate uses


def _plate_md5(path: Path, plate: int) -> str:
    name = f"Metadata/plate_{plate}.gcode.md5"
    try:
        with zipfile.ZipFile(path) as z:
            try:
                info = z.getinfo(name)
            except KeyError:
                raise PrintFileError(f"{name} missing") from None
            with z.open(info) as f:
                raw = f.read(_MD5_MAX_BYTES + 1)
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError) as e:
        raise PrintFileError(f"cannot read {name}: {type(e).__name__}") from None
    text = raw[:_MD5_MAX_BYTES].decode("ascii", errors="replace").strip()
    if len(raw) > _MD5_MAX_BYTES or not _MD5_RE.fullmatch(text):
        raise PrintFileError(f"{name} is not an md5")
    return text


def print_file_info(path: Path, plate: int) -> PrintFileInfo:
    """Read plate ``plate`` of the sliced file at ``path``. ``PrintFileError`` when unusable."""
    try:
        result = read_output(path, plate)
    except OutputError as e:
        # "cannot open" carries the OS error, and with it the path: never shown.
        detail = "cannot open it" if str(e).startswith("cannot open") else str(e)
        raise PrintFileError(f"sliced file: {detail}") from None
    found = next((p for p in result.plates if p.index == plate), None)
    if found is None:
        raise PrintFileError(f"sliced file has no plate {plate}")
    if plate in result.gcode_missing:
        raise PrintFileError(f"sliced file has no Metadata/plate_{plate}.gcode")
    types = tuple(dict.fromkeys(t for t in found.filament_types if t))
    uses = []
    for pos, (fid, grams) in enumerate(found.grams_by_filament.items()):
        material = found.filament_types[pos] if pos < len(found.filament_types) else ""
        try:
            uses.append(FilamentUse(int(fid), material, grams))
        except ValueError:
            raise PrintFileError(f"sliced file has a filament id {fid!r}") from None
    return PrintFileInfo(
        md5=_plate_md5(path, plate),
        grams=sum(found.grams_by_filament.values()),
        minutes=found.minutes,
        filament_types=types,
        filament_count=len(found.grams_by_filament),
        printer_model=result.printer_model,
        bed_xy=result.bed_xy,
        filaments=tuple(uses),
    )


# -- pre-flight ----------------------------------------------------------------------


@dataclass(frozen=True)
class Preflight:
    """Russian lines, Markdown-escaped, one per problem, in the Global Constraints' order.

    Any ``blocking`` line refuses the start. ``warnings`` are shown with the confirmation.
    """

    blocking: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _norm(text: str | None) -> str:
    return (text or "").strip().casefold()


def _result(job: Job) -> dict:
    try:
        data = json.loads(job.result_json or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _nozzle_line(state: PrinterState, nozzle: str) -> str | None:
    if state.nozzle_diameter is None:
        return "Нет данных о сопле принтера, подожди отчёт принтера"
    try:
        wanted = float(nozzle)
    except ValueError:
        wanted = math.nan
    if not abs(state.nozzle_diameter - wanted) <= NOZZLE_TOLERANCE_MM:  # NaN never matches
        return (
            f"Сопло на принтере {state.nozzle_diameter:g} мм, "
            f"а задание нарезано под {md_literal(nozzle)} мм"
        )
    return None


def _slot_lines(
    state: PrinterState, fresh: bool, slot_choice: SlotChoice, spool: Spool | None, info: PrintFileInfo
) -> list[str]:
    """Slot empty, unmapped, or holding another material than the sliced file's."""
    if slot_choice.ams is None or slot_choice.slot is None:
        return ["Слот AMS не выбран, выбери слот и нарежь заново"]
    number = slot_number(slot_choice.ams, slot_choice.slot)
    tray = next((t for t in state.trays if (t.ams, t.slot) == (slot_choice.ams, slot_choice.slot)), None)
    loaded = tray is not None and isinstance(tray.tray_type, str) and tray.tray_type.strip()
    words = slot_words(number)
    external = number == EXTERNAL_SLOT_NUMBER
    if fresh and not loaded:
        return ["Внешняя катушка пустая, заправь её" if external else f"Слот {number} пустой, заправь его"]
    if spool is None:
        return [f"{words['to'].capitalize()} не привязана катушка, привяжи её"]
    if not spool.active:
        return [
            f"Катушка {spool.id} {words['in']} списана, привяжи "
            + ("другую" if external else "к слоту другую")
        ]
    if info.filament_count > 1:
        n = info.filament_count
        return [f"Пластина нарезана под несколько филаментов ({n}), а печать идёт из одного слота"]
    if len(info.filament_types) != 1:
        listed = ", ".join(md_literal(t) for t in info.filament_types) or "не указан"
        return [f"Материал пластины в файле: {listed}, а печать идёт из одного слота"]
    if fresh and tray is not None and _norm(tray.tray_type) != _norm(info.filament_types[0]):
        return [
            f"{words['in'].capitalize()} {md_literal(str(tray.tray_type))}, "
            f"а файл нарезан под {md_literal(info.filament_types[0])}"
        ]
    return []


def _file_line(expected_sha256: str | None, file_sha256: str | None) -> str | None:
    if not expected_sha256:
        return "Задание нарезано до проверки файлов, нарежь заново"
    if not file_sha256:
        return "Нарезанного файла нет, нарежь заново"
    if file_sha256 != expected_sha256:
        return "Нарезанный файл изменился после нарезки, нарежь заново"
    return None


def _warnings(
    state: PrinterState, fresh: bool, job: Job, plate: int, slot_choice: SlotChoice, spool: Spool | None
) -> list[str]:
    out = []
    tray = None
    if fresh and slot_choice.ams is not None:
        tray = next((t for t in state.trays if (t.ams, t.slot) == (slot_choice.ams, slot_choice.slot)), None)
    sliced_slot = _result(job).get("slot")
    color = sliced_slot.get("color") if isinstance(sliced_slot, dict) else None  # the colour at slicing
    if tray is not None and isinstance(color, str) and color and not _color_match(tray, spool, color):
        where = slot_words(slot_number(tray.ams, tray.slot))["in"]
        out.append(f"Цвет {where} не тот, что при нарезке ({md_literal(color)})")
    try:
        manifest = parse_manifest(json.loads(job.manifest_json))
    except (ValueError, ManifestError):
        return out
    want, reason = job_material(manifest)
    have = tray.tray_type if tray is not None else None
    if isinstance(have, str) and have.strip() and _norm(have) != _norm(want):
        because = f" ({md_literal(reason)})" if reason else ""
        where = slot_words(slot_number(tray.ams, tray.slot))["in"]
        out.append(f"Задание просит {md_literal(want)}{because}, а {where} {md_literal(have)}")
    for p in manifest.plates:
        if p.index == plate and p.hint_conflicts:
            words = ", ".join(_HINT_WORDS.get(k, md_literal(k)) for k in p.hint_conflicts)
            out.append(f"Пластина {plate}: у деталей разные подсказки ({words}), взяты общие настройки")
    return out


EXTERNAL_IN_HEAD_TEXT = (
    "В голове осталась нить с внешней катушки: принтер не выгружает её сам и напечатает ею. "
    "Вытащи нить из головы руками и нажми «Вытащил» в сообщении о внешней катушке"
)
AMS_TO_EXTERNAL_TEXT = (
    "Прошлая печать шла из AMS, а эта с внешней катушки: проверь, что нить AMS выгружена "
    "и в голову вставлена нить внешней катушки"
)


def manual_unload_needed(last_feed: tuple[int, int] | None, slot_choice: SlotChoice) -> bool:
    """True when the last print fed from the external spool and this one asks for an AMS slot.

    The printer cannot pull external filament back: its end-of-print unload cuts it and then
    reports nothing loaded, while the strand stays gripped in the extruder. A start from an
    AMS slot then prints with that strand (2026-11-29, job 7 plate 5).
    """
    external = (EXTERNAL_AMS, EXTERNAL_TRAY)
    if last_feed != external or slot_choice.ams is None or slot_choice.slot is None:
        return False
    return (slot_choice.ams, slot_choice.slot) != external


def _ams_to_external(last_feed: tuple[int, int] | None, slot_choice: SlotChoice) -> bool:
    external = (EXTERNAL_AMS, EXTERNAL_TRAY)
    return last_feed is not None and last_feed != external and (slot_choice.ams, slot_choice.slot) == external


def preflight(
    state: PrinterState,
    job: Job,
    plate: int,
    slot_choice: SlotChoice,
    spool: Spool | None,
    info: PrintFileInfo,
    expected_sha256: str | None,
    file_sha256: str | None,
    nozzle: str,
    *,
    fresh: bool,
    profile: PrinterProfile | None = None,
    last_feed: tuple[int, int] | None = None,
    choices: dict[int, SlotChoice] | None = None,
    spools_by_filament: dict[int, Spool | None] | None = None,
) -> Preflight:
    """The hard stops and warnings of a start, in the Global Constraints' order.

    ``fresh``: the link is CONNECTED and a report arrived since (``Service.state_fresh``).
    Without it, or with an UNKNOWN state, everything read from printer reports is stale:
    one line says so instead of one per stale field. ``expected_sha256`` is the sha256
    recorded at slicing (None for a job sliced before phase 3), ``file_sha256`` the one of
    the fetched file (None when it is missing). ``profile`` (default P2S) gives the
    idle states a print may start from and the storage the printer prints from.
    ``last_feed``: the source the service saw feeding the last print (``Service.last_feed``),
    None when unknown or cleared by the owner.
    """
    profile = profile or load_profile()
    start_states = ordered_states(profile.idle_states)
    fresh = fresh and state.gcode_state != "UNKNOWN"
    blocking: list[str] = []
    if not fresh:
        blocking.append("Принтер не на связи или ещё не прислал отчёт после подключения")
    else:
        if state.gcode_state not in profile.idle_states:
            wanted = " или ".join([", ".join(start_states[:-1]), start_states[-1]] if len(start_states) > 1 else start_states)
            blocking.append(f"Принтер занят: {md_literal(state.gcode_state)}, нужен {wanted}")
        for h in state.hms:
            level = BLOCKING_HMS.get(severity(h))
            if level is not None:
                code = md_literal(f"HMS_{hms_code(h)}")
                blocking.append(f"Ошибка принтера {code} ({level}), сначала устрани её")
        for unit in state.drying:
            # The P2S answers project_file during drying with nothing at all (power limit).
            blocking.append(f"AMS {unit + 1} сушит филамент, а во время сушки принтер не начинает печать: останови сушку")
        if state.sdcard is None:
            blocking.append(f"Нет данных о {_STORAGE[profile.storage][0]}, подожди отчёт принтера")
        elif not state.sdcard:
            blocking.append(f"В принтере нет {_STORAGE[profile.storage][1]}, вставь её")
        nozzle_line = _nozzle_line(state, nozzle)
        if nozzle_line:
            blocking.append(nozzle_line)
    if choices:
        # Only the filaments this plate prints with: a kit's other plates use the rest.
        printed = {f.index for f in info.filaments if f.grams > 0}
        choices = {i: c for i, c in choices.items() if i in printed}
        if not choices:
            blocking.append("В нарезанном файле нет граммов по цветам этой пластины, нарежь заново")
            return Preflight(blocking=blocking, warnings=[])
        blocking += _multi_lines(state, fresh, plate, choices, spools_by_filament or {}, info)
        first = choices[min(choices)] if choices else slot_choice
        if manual_unload_needed(last_feed, first):
            blocking.append(EXTERNAL_IN_HEAD_TEXT)
    else:
        blocking += _slot_lines(state, fresh, slot_choice, spool, info)
        if manual_unload_needed(last_feed, slot_choice):
            blocking.append(EXTERNAL_IN_HEAD_TEXT)
        if spool is not None and slot_choice.ams is not None:
            need = info.grams * SPOOL_MARGIN
            if spool.remaining_g < need:
                blocking.append(
                    f"На катушке осталось {math.floor(spool.remaining_g)} г, а нужно {math.ceil(need)} г "
                    f"(пластина {plate}: {info.grams:.0f} г и запас 15%)"
                )
    file_line = _file_line(expected_sha256, file_sha256)
    if file_line:
        blocking.append(file_line)
    # The slice-agent checks the file against its own profile, which may not be this printer's.
    if info.printer_model is not None and info.printer_model != profile.model_name:
        blocking.append(
            f"Файл нарезан для {md_literal(info.printer_model or 'неизвестного принтера')}, "
            f"а принтер {md_literal(profile.model_name)}: проверь printer в slice-agent.toml и нарежь заново"
        )
    elif info.bed_xy is not None and info.bed_xy != profile.bed_mm[:2]:
        blocking.append(
            f"Файл нарезан под стол {info.bed_xy[0]}x{info.bed_xy[1]}, а у принтера {profile.bed_area}: нарежь заново"
        )
    if choices:
        warnings = []
        if MULTI_UNVERIFIED in profile.unverified:
            warnings.append(MULTI_UNVERIFIED_TEXT)
        return Preflight(blocking=blocking, warnings=warnings)
    warnings = _warnings(state, fresh, job, plate, slot_choice, spool)
    if _ams_to_external(last_feed, slot_choice):
        warnings.insert(0, AMS_TO_EXTERNAL_TEXT)
    return Preflight(blocking=blocking, warnings=warnings)


MULTI_UNVERIFIED = "multi_filament"
MULTI_UNVERIFIED_TEXT = (
    "Многоцветная печать ещё не проверена на этом принтере: смотри за первыми слоями"
)
MULTI_EXTERNAL_TEXT = "Многоцветная печать идёт только из слотов AMS, не с внешней катушки"


def _multi_lines(
    state: PrinterState,
    fresh: bool,
    plate: int,
    choices: dict[int, SlotChoice],
    spools: dict[int, Spool | None],
    info: PrintFileInfo,
) -> list[str]:
    """Per used filament: its slot as a one-filament start would check it, prefixed «Цвет N: »;
    then the grams of each spool summed over the filaments it feeds."""
    out: list[str] = []
    by_index = {f.index: f for f in info.filaments if f.grams > 0}
    if any((c.ams, c.slot) == (EXTERNAL_AMS, EXTERNAL_TRAY) for c in choices.values()):
        out.append(MULTI_EXTERNAL_TEXT)
    for index, choice in sorted(choices.items()):
        use = by_index.get(index)
        one = PrintFileInfo(
            md5=info.md5, grams=use.grams if use else 0.0, minutes=info.minutes,
            filament_types=(use.material,) if use and use.material else info.filament_types[:1],
            filament_count=1,
        )
        out += [f"Цвет {index}: {line}" for line in _slot_lines(state, fresh, choice, spools.get(index), one)]
    unknown = sorted(set(by_index) - set(choices))
    for index in unknown:
        out.append(f"Цвет {index}: в файле есть, а слота для него нет, нарежь заново")
    need: dict[int, float] = {}
    left: dict[int, Spool] = {}
    for index, choice in choices.items():
        spool = spools.get(index)
        if spool is None or choice.ams is None:
            continue
        need[spool.id] = need.get(spool.id, 0.0) + (by_index[index].grams if index in by_index else 0.0)
        left[spool.id] = spool
    for spool_id, grams in sorted(need.items()):
        spool = left[spool_id]
        want = grams * SPOOL_MARGIN
        if spool.remaining_g < want:
            out.append(
                f"На катушке {md_literal(spool.color_name)} осталось {math.floor(spool.remaining_g)} г, "
                f"а нужно {math.ceil(want)} г (пластина {plate}: {grams:.0f} г и запас 15%)"
            )
    return out
