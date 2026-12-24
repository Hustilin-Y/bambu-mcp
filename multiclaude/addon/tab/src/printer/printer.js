/* «Принтер» without the DOM (pure, ported from legacy-print.js view/heroOf, design 2026-11-28 sections 15 and 16):
 * what the page shows for a pushed state. The tests check this. */
import { clock, grams, minutes } from "../format.js";
import { picturesOf } from "../pictures.js";
import { badgeLabels, IDLE, needsAction } from "./slots.js";

export const STATES = {
  IDLE: "Свободен", RUNNING: "Печатает", PAUSE: "На паузе", PREPARE: "Готовится", FINISH: "Готово",
  FAILED: "Ошибка", UNKNOWN: "Нет данных",
};
const OUTCOMES = { finished: "готово", failed: "ошибка", cancelled: "остановлено" };
const START_FROM = ["IDLE", "FINISH", "FAILED", "UNKNOWN"];  // the service's own (events._START_FROM)
const CLAIMABLE = ["new", "sliced", "slice_failed"];  // a job that can be sliced or evaluated now
const JOB_STATUSES = { new: "Новое", slicing: "Нарезается…", sliced: "Готово к печати", slice_failed: "Не нарезалось" };
const HEX = /^#[0-9a-fA-F]{6}$/;

export function printerView(state, now = Date.now() / 1000) {
  const snap = state?.snapshot;
  const pictures = { ...picturesOf(state?.files, state?.logo), thumbs: state?.thumbs || {}, tasks: snap?.tasks || {} };
  if (!snap) {
    return { loading: true, down: state?.down || null, buttons: [], slots: [], jobs: [], history: [], notes: [], ams: [], ...pictures };
  }
  const status = snap.status || {};
  const printer = snap.printer || {};
  const gcode = status.gcode_state || "UNKNOWN";
  const pending = snap.pending || [];
  const control = pending.find((p) => p.kind === "control") || null;
  const down = state.down || null;
  const stoppable = printer.stoppable_states || [];
  const buttons = [];
  if (!down) {
    buttons.push("snapshot");  // the service answers: no button draws it, the detail's print buttons need it
    if (gcode === "RUNNING") buttons.push("pause");
    if (gcode === "PAUSE" && control) buttons.push("resume");
    if (stoppable.includes(gcode)) buttons.push("stop");
  }
  const printBlocked = down ? "Сервис не отвечает" : pending.some((p) => p.kind === "start") ? "Подтверждение уже ждёт"
    : START_FROM.includes(gcode) ? null
      : gcode === "PAUSE" ? "Принтер на паузе"
        : status.remaining_min != null ? `Принтер занят до ${clock(now + status.remaining_min * 60)}` : "Принтер занят";
  const hero = heroOf(snap, state, buttons, now);
  const running = { jobId: whole(status.job_id), plate: whole(status.job_plate) ?? whole(status.plate),
    layer: whole(status.layer), total: whole(status.total_layers), paths: foreignPaths(status), ...stepOf(status, gcode) };
  return {
    loading: false,
    down,
    status: { state: gcode, link: status.link || null, label: STATES[gcode] || gcode },
    buttons,
    resume: control && gcode === "PAUSE" ? { message_id: control.message_id, index: 0, label: control.labels?.[0] || "" } : null,
    confirmOpen: pending.some((p) => p.kind === "start" || p.kind === "stop"),
    slots: (snap.slots || []).map((s) => slotOf(s, stoppable.includes(gcode) ? status.slot_in_use : null)),
    idleStates: printer.idle_states || IDLE,
    ams: Array.isArray(snap.ams) ? snap.ams : [],
    dryRange: printer.ams_drying || null,
    jobs: (snap.jobs || []).map((j) => ({
      id: j.id, name: j.name, status: j.status, statusLabel: JOB_STATUSES[j.status] || j.status,
      plates: j.plates || [], model_id: j.model_id || null,
      slot: j.slot ?? null, goal: j.goal || null, progress: j.progress || null, variants: j.variants || null,
      onServer: Boolean(j.on_server), toolpath: j.toolpath || null, toolpathKb: j.toolpath_kb ?? null, toolpathFailed: Boolean(j.toolpath_failed),
      canSlice: CLAIMABLE.includes(j.status), canEvaluate: CLAIMABLE.includes(j.status) && j.kind !== "kit", kind: j.kind || "part",
      printBlocked,
    })),
    slotChoices: (snap.slots || []).map((s) => ({
      value: s.slot === "external" ? "0" : String(s.slot),
      label: `${s.slot === "external" ? "Внешняя" : `Слот ${s.slot}`}: ${s.spool?.material || s.tray_type || "пусто"}`,
    })),
    goals: snap.goals || [],
    history: (snap.history || []).map((h) => ({
      name: h.name, outcome: OUTCOMES[h.outcome] || h.outcome || "идёт", grams: h.grams, cost: h.cost,
      gramsNote: h.grams == null && h.grams_note ? `граммы неизвестны: ${h.grams_note}` : null,
    })),
    // the router keeps the last state while the tab is closed: a note over since then is not shown again
    notes: (snap.notes || []).filter((n) => !(n.until <= now)).map((n) => n.text),
    symbol: snap.currency?.symbol || "",
    bed: Array.isArray(printer.bed_mm) ? printer.bed_mm.slice(0, 2) : null,
    truncated: Boolean(snap.truncated),
    hero,
    tiles: tilesOf(status.telemetry),
    chips: chipsOf(status.telemetry),
    running,
    task: taskOf(status, hero, running, pictures.thumbs, now),
    strip: stripOf(status, hero, now),
    preparing: snap.preparing && typeof snap.preparing === "object" ? snap.preparing : null,
    ...pictures,
  };
}

/* One slot tile. inUse: the slot the printer feeds from while a print runs (null otherwise). */
function slotOf(s, inUse) {
  const out = s.present === false && s.slot !== "external";  // the AMS feels nothing there (16.5a), the holder has no sensor
  const type = out ? "" : s.spool?.material || s.tray_type || "";
  const left = s.spool && !out ? grams(s.spool.remaining_g) : "";
  const away = out && s.spool ? `пусто · №${s.spool.id} вынута` : null;
  const chip = away || [s.slot === "external" && !type ? "Внешняя" : type || "пусто", left].filter(Boolean).join(" ");
  return {
    key: String(s.slot),
    number: s.slot === "external" ? 0 : s.slot,
    label: s.slot === "external" ? "Внешняя катушка" : `Слот ${s.slot}`,
    color: out ? null : colorOf(s),
    material: away || [type || "пусто", s.spool?.color_name].filter(Boolean).join(" "),
    grams: left,
    chip: s.ask ? `❓ ${chip}` : chip,
    ask: Boolean(s.ask), differs: Boolean(s.differs), present: s.present ?? null, trayType: s.tray_type || null,
    remaining: out ? null : s.spool?.remaining_g ?? null, net: out ? null : s.spool?.net_g ?? null,
    spoolId: s.spool?.id ?? null, spoolTitle: [s.spool?.material, s.spool?.color_name].filter(Boolean).join(" "),
    badges: out ? [] : badgeLabels(s.spool?.badges),
    alert: !out && needsAction(s.spool?.badges),  // the tile's «!»: only what asks for an action
    inUse: inUse != null && String(inUse) === String(s.slot),
  };
}

function colorOf(slot) {
  const hex = slot.spool?.color_hex || (slot.color_rgba ? `#${slot.color_rgba.slice(0, 6)}` : null);
  return hex && HEX.test(hex) ? hex : null;
}

/* The status card (design 15.4): what the printer does, how far, what next, and its buttons. */
export function heroOf(snap, state, buttons, now) {
  const status = snap.status || {};
  const gcode = status.gcode_state || "UNKNOWN";
  const hms = status.hms || [];
  const grave = hms.find((h) => h.severity === "fatal" || h.severity === "serious");
  const actions = buttons.filter((b) => b === "pause" || b === "resume");
  const stop = buttons.includes("stop");
  const layer = status.layer != null && status.total_layers ? `слой ${status.layer}/${status.total_layers}` : "";
  const detail = [status.job_name, status.plate ? `стол ${status.plate}` : "", layer].filter(Boolean).join(" · ") || null;
  const base = { progress: null, line: null, detail: null, codes: [], actions, stop, print: null };
  if (state.down) {
    const at = state.updated ? `Данные на ${clock(state.updated)}.` : null;
    return { ...base, tone: "down", word: "Нет связи с сервисом принтера", line: at, actions: [], stop: false };
  }
  if (grave && gcode !== "PAUSE") {
    return { ...base, tone: "error", word: "Ошибка принтера", line: grave.text || "принтер сообщил об ошибке",
      codes: hms.map((h) => h.code), detail: status.job_name || null };
  }
  if (gcode === "RUNNING" || gcode === "PREPARE") {
    const left = status.remaining_min;
    return { ...base, tone: "run", word: gcode === "RUNNING" ? "Печатает" : "Готовится",
      progress: gcode === "RUNNING" && status.percent != null ? status.percent : null,
      line: gcode === "RUNNING" && left != null ? `ещё ${minutes(left)}, до ${clock(now + left * 60)}` : null, detail };
  }
  if (gcode === "PAUSE") {
    return { ...base, tone: "pause", word: "На паузе", progress: status.percent ?? null,
      line: [hms[0]?.text || (hms.length ? "принтер остановился сам" : "на паузе"),
        actions.includes("resume") ? "" : "продолжить можно на принтере"].filter(Boolean).join(". "),
      codes: hms.map((h) => h.code), detail };
  }
  if (gcode === "FAILED") {  // a stop by the owner ends here too: no alarm without a grave HMS
    return { ...base, tone: "done", word: "Печать прервана", line: "сними деталь со стола, если она там", detail: status.job_name || null };
  }
  if (gcode === "FINISH") {
    return { ...base, tone: "done", word: "Готово", line: "сними деталь со стола", detail: status.job_name || null };
  }
  const next = (snap.jobs || []).find((j) => j.status === "sliced" && j.kind !== "kit" && (j.plates || []).length);
  return { ...base, tone: gcode === "IDLE" ? "idle" : "unknown", word: STATES[gcode] || gcode,
    print: next ? { job_id: next.id, plate: next.plates[0].index, name: next.name } : null };
}

/* ---- the visual step (plan 2026-12-03-print-tab-visual): tiles, chips, the task row, the strip, the jobs ---- */

const whole = (x) => (typeof x === "number" && Number.isFinite(x) ? Math.round(x) : null);
const SPEEDS = { 1: "Тихий", 2: "Стандарт", 3: "Спорт", 4: "Турбо" };

/* The P2S speed level's name, null for anything else. */
export function speedName(level) {
  return SPEEDS[level] || null;
}

/* A temperature as the tiles and chips write it: «220» and «/220°C», or «°C» when the heater is off or unknown. */
function heat(now, target) {
  const value = whole(now);
  if (value == null) return null;
  const aim = whole(target);
  return { value: String(value), unit: aim ? `/${aim}°C` : "°C" };
}

/* The six read-only tiles (owner's order), value null where the printer has not said (an older service too). */
export function tilesOf(t) {
  const x = t && typeof t === "object" ? t : {};
  const plain = (n, unit) => (whole(n) == null ? { value: null, unit } : { value: String(whole(n)), unit });
  const tile = (label, got, unit) => ({ label, value: got?.value ?? null, unit: got?.unit ?? unit });
  const speed = speedName(x.speed_level);
  return [
    tile("Сопло", heat(x.nozzle, x.nozzle_target), "°C"),
    tile("Стол", heat(x.bed, x.bed_target), "°C"),
    tile("Камера", heat(x.chamber, null), "°C"),
    tile("Обдув детали", plain(x.fan_part, "%"), "%"),
    tile("Боковой вентилятор", plain(x.fan_aux, "%"), "%"),
    { label: "Скорость", value: speed, unit: speed && whole(x.speed_percent) != null ? `${whole(x.speed_percent)}%` : "" },
  ];
}

/* The nozzle and bed chips over the stage: only with a value. */
function chipsOf(t) {
  const x = t && typeof t === "object" ? t : {};
  return { nozzle: heat(x.nozzle, x.nozzle_target), bed: heat(x.bed, x.bed_target) };
}

/* What the printer does within the print (stg_cur, status.stage from the service): its step, whether it still
 * prepares (PREPARE, or RUNNING before the first layer with the step known: heating, levelling, the plate check),
 * and whether the head stands (preparing, a pause, a stop mid-print such as a filament change). Without the step
 * (an older service) RUNNING counts as printing, as before. */
export function stepOf(status, gcode) {
  const s = status.stage;
  const step = s && Number.isInteger(s.code) ? { code: s.code, text: typeof s.text === "string" && s.text ? s.text : "Подготовка" } : null;
  const preparing = gcode === "PREPARE" || (gcode === "RUNNING" && step != null && !(whole(status.layer) >= 1));
  return { step, preparing, still: preparing || gcode === "PAUSE" || (step != null && step.code !== 0) };
}

/* A print started elsewhere's toolpaths, built by the service from its file (plan 2026-12-03-print-tab-visual,
 * Task 13): the journal's print id, the file's version, size and plate. null without them. */
function foreignPaths(status) {
  const id = whole(status.toolpath_print);
  if (id == null || status.job_id != null || !status.toolpath) return null;
  return { printId: id, version: status.toolpath, kb: whole(status.toolpath_kb), plate: whole(status.toolpath_plate) };
}

/* The status card's task row: the running job's thumbnail, its name and plate, percent, time left, layer. Without a
 * percent the state's word (hero) is the big text. */
function taskOf(status, hero, running, thumbs, now) {
  const left = hero.progress != null && status.remaining_min != null && status.gcode_state === "RUNNING" ? status.remaining_min : null;
  const named = running.step && running.step.code !== 0 && running.step.text !== "Подготовка" ? running.step.text : null;
  const layer = running.preparing ? (named ? `Подготовка: ${named}` : "Подготовка")
    : status.layer != null && status.total_layers ? `Слой ${status.layer}/${status.total_layers}` : "";
  const until = left != null ? `до ${clock(now + left * 60)}` : "";
  const plate = running.plate;
  return {
    thumb: running.jobId != null && plate != null ? thumbs[`plate:${running.jobId}:${plate}`] || null : null,
    title: [status.job_name, status.job_name && plate ? `стол ${plate}` : ""].filter(Boolean).join(" · ") || null,
    percent: hero.progress,
    left: left != null ? `ещё ${minutes(left)}` : null,
    layer: hero.progress != null || running.preparing ? [layer, until].filter(Boolean).join(" · ") || null : null,
    word: hero.word, tone: hero.tone, codes: hero.codes,
    // the word says it already: a pause without a reason does not repeat «на паузе» under «На паузе»
    line: (hero.progress != null && hero.tone === "run") || hero.line?.toLowerCase() === hero.word.toLowerCase() ? null : hero.line,
  };
}

/* The compact strip on «Слоты» and «История»: what prints (or the state's word), percent and time left. */
function stripOf(status, hero, now) {
  const printing = hero.tone === "run" && status.gcode_state === "RUNNING" && status.job_name;
  const percent = hero.tone === "down" ? null : hero.progress;
  const left = percent != null && status.gcode_state === "RUNNING" && status.remaining_min != null ? `ещё ${minutes(status.remaining_min)}` : null;
  return {
    title: printing ? `${hero.word} · ${status.job_name}` : hero.word,
    right: [percent != null ? `${percent}%` : null, left].filter(Boolean).join(" · ") || null,
    percent,
  };
}

/* «Задания»: the first ready job as the large card, the other ready ones, then the rest, in snapshot order. */
export function jobsLayout(jobs) {
  const ready = (jobs || []).filter((j) => j.status === "sliced");
  return { lead: ready[0] || null, rest: [...ready.slice(1), ...(jobs || []).filter((j) => j.status !== "sliced")] };
}

/* A job row's numbers: «N стола» for a kit, the total time, grams and money (money left out when no plate has it). */
export function jobNumbers(j, symbol, money) {
  const plates = j.plates;
  if (!plates.length) return "";
  const sum = (key) => plates.reduce((total, p) => total + (Number(p[key]) || 0), 0);
  return [plates.length > 1 ? `${plates.length} стола` : "", minutes(sum("minutes")), grams(sum("grams")),
    money(plates.every((p) => p.cost == null) ? null : sum("cost"), symbol)].filter(Boolean).join(" · ");
}

/* A row prints at once: sliced, not a kit, with plates. */
export const printable = (j) => j.status === "sliced" && j.kind !== "kit" && j.plates.length > 0;

/* The plate thumbnails the rows want (design 15.4): asked once per page life, at most 12 names a request, a
 * failed request lets its names be asked again, a name the state dropped (old, re-sliced) is asked again.
 * request(names) -> Promise<answer>. */
export function createThumbs(request) {
  const asked = new Set();
  const seen = new Set();
  function send(names) {
    names.forEach((name) => asked.add(name));
    const forget = () => names.forEach((name) => asked.delete(name));
    let sent;
    try {
      sent = request(names);
    } catch {
      forget();
      return;
    }
    Promise.resolve(sent).then((answer) => { if (answer?.error) forget(); }, forget);
  }
  /* v: printerView's. Sends what is due, at most one request of 12. */
  function ask(v) {
    for (const name of asked) {
      if (v.thumbs[name]) seen.add(name);
      else if (seen.has(name)) { seen.delete(name); asked.delete(name); }
    }
    const names = v.jobs.filter((j) => j.status === "sliced" && j.plates[0]?.picture)
      .map((j) => `plate:${j.id}:${j.plates[0].index}`)
      .filter((name) => !asked.has(name) && !v.thumbs[name]).slice(0, 12);
    if (names.length) send(names);
  }
  return { ask };
}
