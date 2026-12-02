/*
 * The Print tab of the chat Mini App (bambu add-in), the owner's only. Served publicly by the relay, so
 * nothing private is in here: the printer's state comes through the chat's signed feed (api.onState), and
 * every action is an api.request the router checks like any message. Starting, resuming and stopping a
 * print are presses on the buttons the service sent to Telegram (action "confirm"), never requests of
 * their own. Design: bambu-mcp docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md, 6.6.
 * Since print tab v2 the built print.js (multiclaude/addon/tab) loads this file at runtime and calls mountLegacy.
 */

import { IDLE, SPOOL_CSS, spoolsUi } from "./spools.js";

const STATES = {
  IDLE: "Свободен", RUNNING: "Печатает", PAUSE: "На паузе", PREPARE: "Готовится", FINISH: "Готово",
  FAILED: "Ошибка", UNKNOWN: "Нет данных",
};
const SOURCES = { server: "сервер", pc: "с ПК", job: "задание" };

/* How the tab fetches a model's bytes and loads the viewer: replaced in the tests. */
let viewerHooks = {
  bytes: (url) => fetch(url).then((r) => r.arrayBuffer()),
  module: () => import("./viewer.js"),
  toolpath: () => import("./toolpath.js"),  // lazy: only when the owner opens Траектории (spec 18.4)
};
export function setViewerHooks(hooks) {
  viewerHooks = { ...viewerHooks, ...hooks };
}

const OUTCOMES = { finished: "готово", failed: "ошибка", cancelled: "остановлено" };
const START_LIKE = ["prepare", "confirm"];  // never two at once: a start, a resume, a stop's press (design 15.6)
const START_FROM = ["IDLE", "FINISH", "FAILED", "UNKNOWN"];  // the service's own (events._START_FROM)
const CLAIMABLE = ["new", "sliced", "slice_failed"];  // a job that can be sliced or evaluated now
const JOB_STATUSES = { new: "Новое", slicing: "Нарезается…", sliced: "Готово к печати", slice_failed: "Не нарезалось" };

/* What the tab shows for a state, without the DOM: the tests check this. */
export function view(state, now = Date.now() / 1000) {
  const snap = state?.snapshot;
  const tasks = state?.snapshot?.tasks || {};
  const pictures = { ...picturesOf(state?.files), models: modelsOf(state?.models, tasks), tasks, thumbs: state?.thumbs || {} };
  if (!snap) return { loading: true, down: state?.down || null, buttons: [], slots: [], jobs: [], history: [], notes: [], confirm: null, ...pictures };
  const status = snap.status || {};
  const printer = snap.printer || {};
  const gcode = status.gcode_state || "UNKNOWN";
  const pending = snap.pending || [];
  const control = pending.find((p) => p.kind === "control") || null;
  const down = state.down || null;
  const buttons = [];
  if (!down) {
    buttons.push("snapshot");
    if (gcode === "RUNNING") buttons.push("pause");
    if (gcode === "PAUSE" && control) buttons.push("resume");
    if ((printer.stoppable_states || []).includes(gcode)) buttons.push("stop");
  }
  const sheet = pending.find((p) => p.kind === "start" || p.kind === "stop") || null;
  return {
    loading: false,
    down,
    status: {
      state: gcode,
      link: status.link || null,
      label: STATES[gcode] || gcode,
      job: status.job_name || null,
      percent: status.percent ?? null,
      layer: status.layer ?? null,
      layers: status.total_layers ?? null,
      remaining: status.remaining_min ?? null,
      hms: (status.hms || []).map((h) => `${h.severity}: ${h.code}`),
      model: printer.model || "",
    },
    buttons,
    resume: control && gcode === "PAUSE" ? { message_id: control.message_id, index: 0 } : null,
    confirm: sheet ? { message_id: sheet.message_id, kind: sheet.kind, text: sheet.text, labels: sheet.labels,
      checklist: sheet.kind === "start" ? checklistOf(sheet, state.files, snap.currency?.symbol || "", now) : null } : null,
    slots: (snap.slots || []).map((s) => {
      const out = s.present === false && s.slot !== "external";  // the AMS feels nothing there (16.5a), the holder has no sensor
      const type = out ? "" : s.spool?.material || s.tray_type || "";
      const left = s.spool && !out ? grams(s.spool.remaining_g) : "";
      const number = s.slot === "external" ? 0 : s.slot;
      const away = out && s.spool ? `пусто · №${s.spool.id} вынута` : null;
      const chip = away || [s.slot === "external" && !type ? "Внешняя" : type || "пусто", left].filter(Boolean).join(" ");
      return {
        key: String(s.slot),
        number,
        label: s.slot === "external" ? "Внешняя катушка" : `Слот ${s.slot}`,
        color: out ? null : colorOf(s),
        material: away || [type || "пусто", s.spool?.color_name].filter(Boolean).join(" "),
        grams: left,
        chip: s.ask ? `❓ ${chip}` : chip,
        ask: Boolean(s.ask), differs: Boolean(s.differs), present: s.present ?? null, trayType: s.tray_type || null,
        spoolId: s.spool?.id ?? null, spoolTitle: [s.spool?.material, s.spool?.color_name].filter(Boolean).join(" "),
        badges: out ? [] : badgeLabels(s.spool?.badges),
        alert: !out && needsAction(s.spool?.badges),  // the tile's «!»: only what asks for an action
        inUse: (printer.stoppable_states || []).includes(gcode) && status.slot_in_use != null && String(status.slot_in_use) === String(s.slot),
      };
    }),
    idleStates: printer.idle_states || IDLE,
    ams: Array.isArray(snap.ams) ? snap.ams : [],
    dryRange: printer.ams_drying || null,
    jobs: (snap.jobs || []).map((j) => ({
      id: j.id, name: j.name, status: j.status, statusLabel: JOB_STATUSES[j.status] || j.status,
      plates: j.plates || [], model_id: j.model_id || null,
      slot: j.slot ?? null, goal: j.goal || null, progress: j.progress || null, variants: j.variants || null,
      onServer: Boolean(j.on_server), toolpath: j.toolpath || null, toolpathFailed: Boolean(j.toolpath_failed), canSlice: CLAIMABLE.includes(j.status),
      canEvaluate: CLAIMABLE.includes(j.status) && j.kind !== "kit", kind: j.kind || "part",
      printBlocked: down ? "Сервис не отвечает" : pending.some((p) => p.kind === "start") ? "Подтверждение уже ждёт"
        : START_FROM.includes(gcode) ? null
          : gcode === "PAUSE" ? "Принтер на паузе"
            : status.remaining_min != null ? `Принтер занят до ${clock(now + status.remaining_min * 60)}` : "Принтер занят",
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
    notes: (snap.notes || []).map((n) => n.text),
    symbol: snap.currency?.symbol || "",
    bed: Array.isArray(printer.bed_mm) ? printer.bed_mm.slice(0, 2) : null,
    truncated: Boolean(snap.truncated),
    hero: heroOf(snap, state, buttons, now),
    preparing: snap.preparing && typeof snap.preparing === "object" ? snap.preparing : null,  // the service's, up to 120 s
    ...pictures,
  };
}

/* A start confirmation as a checklist (design 15.6): the bed's frame, the slot and what it needs, time, cost.
 * null without the service's facts: the sheet then shows the service's own text. */
function checklistOf(sheet, files, symbol, now) {
  const f = sheet.facts;
  if (!f || typeof f !== "object") return null;
  const frameFile = (files || []).find((x) => x.name === `confirm:${sheet.message_id}`);
  const age = frameFile ? Math.max(0, Math.round(now - frameFile.at)) : null;
  const need = [`нужно ${grams(f.grams)}`, f.spool_grams != null ? `из ${grams(f.spool_grams)}` : ""].filter(Boolean).join(" ");
  return {
    title: `Печать ${f.name}, стол ${f.plate}`,
    thumb: `plate:${f.job_id}:${f.plate}`,
    slot: [f.slot === "external" ? "Внешняя катушка" : f.slot != null ? `Слот ${f.slot}` : "Слот не выбран",
      [f.material, f.color].filter(Boolean).join(" "), need].filter(Boolean).join(" · "),
    color: /^#[0-9a-fA-F]{6}$/.test(f.color_hex || "") ? f.color_hex : null,
    low: f.spool_grams != null && Number(f.grams) > Number(f.spool_grams),
    numbers: [minutes(f.minutes), money(f.cost, symbol), f.on_server ? "без ПК" : "разбудит ПК"].filter(Boolean).join(" · "),
    plate: f.plate_type ? `На столе: ${f.plate_type}` : null,
    frame: frameFile ? { key: frameFile.key, at: frameFile.at } : null,
    frameAge: age == null ? null : age < 60 ? `снимок ${age}${NB}с назад` : `снимок ${Math.round(age / 60)}${NB}мин назад`,
  };
}

/* The first screen's card for the printer's state (design 15.4): what it does, how far, what next. */
function heroOf(snap, state, buttons, now) {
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
    const at = state.updated ? ` Данные на ${clock(state.updated)}.` : "";
    return { ...base, tone: "down", word: "Нет связи с сервисом принтера", line: at.trim() || null, actions: [], stop: false };
  }
  if (grave && gcode !== "PAUSE") {
    return { ...base, tone: "error", word: "Ошибка принтера", line: grave?.text || "принтер сообщил об ошибке",
      codes: hms.map((h) => h.code), detail: status.job_name || null };
  }
  if (gcode === "RUNNING" || gcode === "PREPARE") {
    const left = status.remaining_min;
    const until = left != null ? clock(now + left * 60) : null;
    return { ...base, tone: "run", word: gcode === "RUNNING" ? "Печатает" : "Готовится",
      progress: gcode === "RUNNING" && status.percent != null ? status.percent : null,
      line: gcode === "RUNNING" && left != null ? `ещё ${minutes(left)}, до ${until}` : null, detail };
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

/* The pictures the router put for this page: the newest camera frame, and plates by "<job>:<plate>". */
function picturesOf(files) {
  const camera = (files || []).find((f) => f.name === "camera");
  const plates = {};
  for (const f of files || []) {
    if (f.name.startsWith("plate:")) plates[f.name.slice(6)] = { key: f.key, at: f.at };
  }
  const modelFiles = {};
  for (const f of files || []) {
    if (f.name.startsWith("model:")) modelFiles[f.name.slice(6)] = { key: f.key, at: f.at };
    if (f.name.startsWith("modelpng:")) modelFiles[`png:${f.name.slice(9)}`] = { key: f.key, at: f.at };
    if (f.name.startsWith("toolpath:")) modelFiles[`tp:${f.name.slice(9)}`] = { key: f.key, at: f.at };
  }
  return { camera: camera ? { key: camera.key, at: camera.at } : null, plates, modelFiles };
}

/* The 3D catalog as the router last listed it, each with where it comes from. null: not asked yet. */
function modelsOf(models, tasks = {}) {
  if (!Array.isArray(models)) return null;
  return models.map((m) => ({
    ...m,
    badge: m.source === "pc" && m.synced_at ? `с ПК, синхронизировано ${clock(m.synced_at)}` : SOURCES[m.source] || m.source,
    // what it takes to print it: a job at once, a build on the PC first, or the assistant (server builds)
    next: m.source === "job" ? null : m.printable ? "job" : m.source === "pc" ? "build" : "assistant",
    task: tasks[m.id] || null,
  }));
}

function elapsed(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function variantLine(x, symbol) {
  if (!x.ok) return `${x.n}. не нарезался`;
  return [`${x.n}.`, minutes(x.minutes), grams(x.grams), money(x.cost, symbol), x.chosen ? "✓" : ""]
    .filter(Boolean).join(" · ");
}

function clock(seconds) {
  return new Date(seconds * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}

/* The slot's spool badges (print tab v2, step 3), as the tab's «Склад» labels them. Unknown keys are left out. */
const BADGES = [["low", "мало"], ["dry_due", "пора сушить"], ["no_calibration", "нет калибровки"], ["no_line", "без линейки"]];

const ACTION_BADGES = ["low", "dry_due"];  // buy or dry: the tile's «!». No calibration or no line stay words only

function badgeLabels(badges) {
  return Array.isArray(badges) ? BADGES.filter(([key]) => badges.includes(key)).map(([, label]) => label) : [];
}

function needsAction(badges) {
  return Array.isArray(badges) && ACTION_BADGES.some((key) => badges.includes(key));
}

function colorOf(slot) {
  const hex = slot.spool?.color_hex || (slot.color_rgba ? `#${slot.color_rgba.slice(0, 6)}` : null);
  return hex && /^#[0-9a-fA-F]{6}$/.test(hex) ? hex : null;
}

const NB = " ";  // between a number and its unit
const MONEY = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const KOPECKS = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function minutes(m) {
  if (m == null || !Number.isFinite(Number(m))) return "";
  const total = Math.round(Number(m));
  return total >= 60 ? `${Math.floor(total / 60)}${NB}ч ${total % 60}${NB}мин` : `${total}${NB}мин`;
}

export function money(value, symbol) {
  if (value == null || !Number.isFinite(Number(value))) return "";
  const n = Number(value);
  return `${(Number.isInteger(n) ? MONEY : KOPECKS).format(n)}${symbol ? NB + symbol : ""}`;
}

export function grams(value) {
  if (value == null || !Number.isFinite(Number(value))) return "";
  return `${Math.round(Number(value))}${NB}г`;
}

/* A small icon set (design 15.7): inline SVG as CSS masks, so no markup is ever injected. */
const ICONS = {
  server: "<rect x='4' y='4' width='16' height='6' rx='1'/><rect x='4' y='14' width='16' height='6' rx='1'/><path d='M8 7h.01M8 17h.01'/>",
  pc: "<rect x='3' y='4' width='18' height='12' rx='1'/><path d='M8 20h8M12 16v4'/>",
  job: "<path d='M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01'/>",
  camera: "<path d='M4 8h3l2-3h6l2 3h3v11H4z'/><circle cx='12' cy='13' r='3.5'/>",
  print: "<path d='M7 9V3h10v6M7 17H4v-7h16v7h-3'/><rect x='7' y='14' width='10' height='7'/>",
  cube: "<path d='M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10'/>",
  image: "<rect x='3' y='5' width='18' height='14' rx='2'/><path d='M3 16l5-5 4 4 3-3 6 6'/>",
  layers: "<path d='M12 3l9 5-9 5-9-5z'/><path d='M3 13l9 5 9-5'/>",
  support: "<path d='M4 20V10M10 20V4M16 20v-8M21 20H3'/>",
  infill: "<rect x='3' y='3' width='18' height='18' rx='2'/><path d='M3 9h18M3 15h18M9 3v18M15 3v18'/>",
  slice: "<circle cx='6' cy='6' r='3'/><circle cx='6' cy='18' r='3'/><path d='M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12'/>",
  pause: "<rect x='6' y='5' width='4' height='14' rx='1'/><rect x='14' y='5' width='4' height='14' rx='1'/>",
  play: "<path d='M7 5l12 7-12 7z'/>",
  stop: "<rect x='6' y='6' width='12' height='12' rx='2'/>",
  spark: "<path d='M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6'/>",
};
const ICON_CSS = Object.entries(ICONS).map(([name, body]) => {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${body}</svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  return `.pt-i-${name} { -webkit-mask: ${url} center / contain no-repeat; mask: ${url} center / contain no-repeat; }`;
}).join("\n");

/* An action's key: the action and its values, so two jobs' buttons wait apart. */
function keyOf(action, values = {}) {
  return [action, ...Object.keys(values).sort().map((k) => values[k])].join("|");
}

/* replaceChildren and append turn null into the text "null": only real children go in. */
function put(node, ...children) {
  node.replaceChildren(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
}

/* The legacy views inside the Preact shell (print tab v2, design 4): one instance for every segment, mounted once.
 * The shell draws the segment control and switches it with show(segment). When legacy navigates by itself
 * («К моделям») it asks the shell through go, so the shell's control stays in sync. */
export function mountLegacy(root, api, segment = "printer", { go } = {}) {
  const { el } = api;
  let state = null;
  let shownSwitch = "";  // the paths switch last drawn (switchKey); before the first draw runs
  const running = new Set();  // keys of the actions sent and not answered yet (design 15.6)
  const loaded = new Map();  // key -> blob URL, or "expired"
  const loading = new Set();
  const body = el("div", {});
  const viewerBox = el("div", { className: "pt-viewer", hidden: true });  // kept across draws: the canvas lives here
  const actionsBox = el("div", {});  // the opened model's way to a print, redrawn with every state
  const choices = new Map();  // job id -> {slot, goal} the owner picked in the tab
  const refreshed = new Set();  // finished builds the catalog was asked again for
  const sheet = el("div", { className: "pt-sheet", hidden: true });
  const nav = el("div", { className: "pt-nav" });
  root.append(style(el), el("div", { className: "pt-root" }, nav, viewerBox, body, sheet));
  // "printer" or "models" (design 15.5), or "spools" while the shell shows its own «Склад»: from the start, so a
  // state the shell's api replays at once never draws another page first
  let page = segment;
  let detail = null;  // {kind: "job" | "model", id}: a view of its own, 3D on top
  let allHistory = false;
  let slotPicked = null;
  let picking = false;  // the slot's spool picker is open (design 16.7)
  const spools = spoolsUi({ el, ask, draw: () => draw(), view: (name, params) => api.view(name, params) });
  const thumbsAsked = new Set();
  const thumbsSeen = new Set();  // asked names the state has named since
  let search = "";
  let sourceFilter = "all";
  let modelsError = null;
  let modelsAsked = 0;  // the last catalog request's error, shown with a retry  // the models grid's filter: all, server, pc
  let cellObserver = null;
  const thumbQueue = new Set();
  let thumbFlush = null;
  let opened = null;  // {id, name, hasPng, stale, key, handle, plates, plate, error, touched, full, size}
  // Kept across draws, so typing isn't cut off by a redraw (polling, a toast).
  const searchInput = el("input", { type: "search", className: "pt-search", placeholder: "Поиск модели" });
  searchInput.addEventListener?.("input", () => { search = searchInput.value; draw(); });
  api.onState((next) => {
    state = next;
    draw();
  });

  /* The shell's segment switch: an open detail is left first. */
  function show(id) {
    if (detail) closeDetail();
    return goTo(id);
  }

  function navigate(id) {
    return go ? go(id) : show(id);
  }

  async function ask(action, values = {}) {
    if (waits(action, values)) return;
    const key = keyOf(action, values);
    running.add(key);
    draw();
    let answer;
    try {
      answer = await api.request(action, values);
    } catch (error) {
      answer = { error: `Не отправилось: ${error?.message || error}` };
    } finally {
      running.delete(key);
    }
    if (answer?.error) api.toast(answer.error);
    else if (answer?.text) api.toast(answer.text);
    draw();
    return answer;
  }

  /* A button waits only while its own action runs, and a start-like one also while any other start-like does:
   * two starts are never sent at once. */
  function waits(action, values = {}) {
    if (running.has(keyOf(action, values))) return true;
    if (!startLike(action, values)) return false;
    return Boolean(view(state).preparing) || [...running].some((k) => START_LIKE.includes(k.split("|")[0]));
  }

  /* prepare, and a confirm press other than a sheet's Отмена (a cancel never waits) */
  function startLike(action, values) {
    return action === "prepare" || (action === "confirm" && !(values.index !== "0" && view(state).confirm?.message_id === values.message_id));
  }

  /* The service's prepare in flight (design 15.6): its button keeps its wait until the confirmation is out. */
  function inFlight(jobId, plate) {
    const p = view(state).preparing;
    return Boolean(p) && String(p.job_id) === String(jobId) && (plate == null || String(p.plate) === String(plate));
  }

  /* A button for an action: disabled while it waits (or when off), its label a wait sign while it runs. */
  function act(label, action, values = {}, { className = "pt-button", off = false, icon: name = null, aria = null } = {}) {
    const mine = running.has(keyOf(action, values)) || (action === "prepare" && inFlight(values.job_id, values.plate));
    const busy = aria ? "⏳" : action === "prepare" ? "⏳ Готовлю…" : "⏳ …";  // an icon-only button stays its size
    return el("button", { className, disabled: off || waits(action, values), onclick: () => ask(action, values),
      ...(aria ? { "aria-label": aria, title: aria } : {}) },
      mine ? busy : [name ? icon(name) : null, label]);
  }

  function icon(name) {
    return el("span", { className: `pt-icon pt-i-${name}`, "aria-hidden": "true" });
  }

  function preparing(jobId) {
    return inFlight(jobId) || [...running].some((k) => k.startsWith(`prepare|${jobId}|`));
  }

  /* A redraw re-attaches the kept fields (the models search), and a browser blurs a
   * re-attached field: the one being typed in gets its focus and caret back, so the keyboard stays up. */
  function draw() {
    const doc = globalThis.document;
    const field = doc?.activeElement;
    const typing = field && /^(input|textarea|select)$/i.test(field.tagName || field.tag || "") ? field : null;
    const caret = typing && typeof typing.selectionStart === "number" ? [typing.selectionStart, typing.selectionEnd] : null;
    drawPage();
    if (typing && doc.activeElement !== typing && typing.isConnected !== false) {
      typing.focus?.({ preventScroll: true });
      try {
        if (caret) typing.setSelectionRange?.(...caret);
      } catch { /* a field type with no caret */ }
    }
  }

  function drawPage() {
    const v = view(state);
    forgetGone(v);
    const parts = [];
    if (v.down) parts.push(el("p", { className: "pt-banner" }, v.down));
    // On the shell's «Склад» this root holds nothing but the sheet, so sticky would leave it under the stock list:
    // it floats at the screen's bottom edge instead, as it hung over the old list.
    sheet.className = page === "spools" ? "pt-sheet pt-sheet-float" : "pt-sheet";
    if (page === "spools") {  // the shell's «Склад» is shown: only a start or stop confirmation comes from here
      put(nav);
      viewerBox.hidden = true;
      drawSheet(v.confirm, v);
      // room under the stock list as tall as the sheet, so its last rows can scroll above it
      const room = v.confirm ? el("div", { className: "pt-sheet-room" }) : null;
      put(body, room);
      if (room && sheet.offsetHeight) room.style.height = `${sheet.offsetHeight + 16}px`;
      return;
    }
    if (v.loading) {
      put(body, ...parts, ...[0, 1, 2].map(() => el("div", { className: "pt-card pt-skeleton", "aria-hidden": "true" })));
      drawSheet(null);
      return;
    }
    drawNav();
    if (detail) {
      put(body, ...parts, ...detailBody(v));
      finishDraw(v);
      return;
    }
    if (page === "models") {
      put(body, ...parts, modelsList(v));
      finishDraw(v);
      return;
    }
    parts.push(statusCard(v), ...v.notes.map((n) => el("p", { className: "pt-note" }, n)));
    parts.push(section("Слоты", v.slots.length ? slotStrip(v) : [el("p", { className: "sub" }, "Принтер не прислал слоты.")]));
    parts.push(...spools.dryCards(v));
    const readyJobs = v.jobs.filter((j) => j.status === "sliced");
    const working = v.jobs.filter((j) => j.status !== "sliced");
    if (readyJobs.length) parts.push(section("Готово к печати", readyJobs.map((j) => jobRow(j, v))));
    if (working.length) parts.push(section("В работе", working.map((j) => jobRow(j, v))));
    if (!v.jobs.length) {
      parts.push(section("Задания", [el("p", { className: "sub" }, "Нет заданий. Открой модель и нажми «Создать задание»"),
        el("button", { className: "pt-button", onclick: () => navigate("models") }, "К моделям")]));
    }
    const shownHistory = allHistory ? v.history : v.history.slice(0, 3);
    parts.push(section("История", v.history.length ? [...shownHistory.map((h) => historyNode(h, v)),
      v.history.length > 3 && !allHistory ? el("button", { className: "pt-link", onclick: () => { allHistory = true; draw(); } }, "Вся история ▸") : null]
      : [el("p", { className: "sub" }, "Печатей ещё не было.")]));
    if (v.truncated) parts.push(el("p", { className: "sub" }, "Старые задания не поместились."));
    parts.push(el("button", { className: "pt-button", onclick: capabilities }, "Что умеет система ▸"));
    put(body, ...parts);
    finishDraw(v);
  }

  function finishDraw(v) {
    drawSheet(v.confirm, v);
    syncViewer(v);
    drawActions(v);
    refreshAfterBuilds(v);
    askThumbs(v);
    const job = detailJob(v);
    if (opened?.mode === "paths" && !(job?.toolpath && job.status === "sliced" && job.toolpath === opened.version)) {  // sliced again: the old paths go
      if (job?.model_id) openModel(job.model_id, job.name); else closeModel();
    } else if (opened?.error || (detail && !opened) || switchKey(job) !== shownSwitch) drawViewer();  // its picture may have come
  }

  // function declarations, so the first draw (run before this point in mount) can call them
  // The job a detail shows: the job itself, or for a model the newest job made from it, so a model
  // opened from Модели looks the same as its job opened from the printer page.
  function detailJob(v) {
    if (detail?.kind === "job") return v.jobs.find((j) => j.id === detail.id) || null;
    if (detail?.kind === "model") return v.jobs.filter((j) => j.model_id === detail.id).sort((a, b) => b.id - a.id)[0] || null;
    return null;
  }
  function switchKey(job) { return job ? `${job.status}:${job.toolpath}:${job.toolpathFailed}` : ""; }

  /* A sliced job's view: Модель · Траектории, or when its toolpaths come (spec 18.4). */
  function pathsSwitch() {
    const job = detailJob(view(state));
    shownSwitch = switchKey(job);
    if (job?.status !== "sliced") return null;
    if (!job.toolpath) {
      return el("p", { className: "sub" }, job.toolpathFailed ? "Для этой нарезки траекторий нет" : "Траектории появятся после новой нарезки");
    }
    const on = opened?.mode === "paths";
    const seg = (label, paths, go) => el("button", { className: `pt-seg${on === paths ? " pt-seg-on" : ""}`,
      "aria-pressed": String(on === paths), onclick: () => (on === paths ? null : go()) }, label);
    return el("div", { className: "pt-segs" },
      job.model_id ? seg("Модель", false, () => openModel(job.model_id, job.name)) : null,
      seg("Траектории", true, () => openPaths(job)));
  }

  async function openPaths(job) {
    const plate = opened?.plate || job.plates[0]?.index || 1;  // a kit: the plate the owner looks at
    opened?.handle?.destroy?.();
    if (opened?.key) api.file?.release?.(opened.key);
    const id = `tp:${job.id}`;
    opened = { id, job, version: job.toolpath, name: job.name, mode: "paths", stale: view(state).modelFiles?.[id]?.key || null, key: null, handle: null,
      plates: [], plate, upTo: null, ghost: true, hidden: new Set(), error: null };
    drawViewer("Загружаю траектории…");
    const mine = opened;
    const answer = await api.request("toolpath", { job_id: String(job.id) });
    if (opened !== mine) return;
    if (answer?.error) {
      mine.error = answer.error;
      drawViewer();
    }
  }

  const nextFrame = (fn) => (globalThis.requestAnimationFrame || ((f) => setTimeout(f, 0)))(fn);

  function drawLines(o) {
    const plate = o.file.plates.find((p) => p.index === o.plate);
    if (!plate) {  // a kit plate the agent left out: none of another plate's lines stay
      o.upTo = null;
      o.handle?.setLines?.(null);
      return;
    }
    if (o.upTo == null) o.upTo = plate.layers.length - 1;
    o.handle?.setLines?.(o.tp.lines(plate, { upTo: o.upTo, ghost: o.ghost, hidden: o.hidden }));
    o.size = o.handle?.size?.() || o.size;
  }

  /* The layer's number in the G-code, of the plate's last one: a thinned file skips layers, keeps the top one. */
  function layerText(o) {
    const layers = o.file.plates.find((p) => p.index === o.plate)?.layers || [];
    const z = layers[o.upTo]?.z ?? 0;
    return `слой ${layers[o.upTo]?.number ?? o.upTo + 1} из ${layers.at(-1)?.number ?? layers.length} · ${String(Math.round(z * 100) / 100).replace(".", ",")}${NB}мм`;
  }

  /* A kit plate missing from the toolpaths: slice-agent leaves out a plate whose G-code is over its cap. */
  function skippedPlate(o) {
    if (!o.file || o.error || o.file.plates.some((p) => p.index === o.plate)) return null;
    return el("p", { className: "sub" }, `Траектории стола ${o.plate} не построены: его G-code слишком большой.`);
  }

  /* Under the toolpaths: the layer slider, all layers or up to it, supports and infill, a thinned file. */
  function pathsTools(o) {
    if (!o.file || o.error || o.upTo == null) return null;
    const label = el("div", { className: "sub" }, layerText(o));
    const layers = o.file.plates.find((p) => p.index === o.plate)?.layers.length || 1;
    const flip = (names) => {
      for (const n of names) if (o.hidden.has(n)) o.hidden.delete(n); else o.hidden.add(n);
      drawLines(o);
      drawViewer();
    };
    const chip = (text, on, go, name) => el("button", { className: `pt-tile${on ? " pt-tile-on" : ""}`, "aria-pressed": String(on), onclick: go },
      icon(name), el("span", {}, text));
    return el("div", {},
      el("input", { type: "range", className: "pt-range", min: "0", max: String(layers - 1), value: String(o.upTo), "aria-label": "Слой",
        oninput: (event) => {
          o.upTo = Number(event.target.value);
          put(label, layerText(o));
          if (!o.frame) o.frame = nextFrame(() => { o.frame = 0; if (opened === o) drawLines(o); });  // one rebuild per frame
        } }),
      label,
      el("div", { className: "pt-tiles" },
        chip("Слои выше", o.ghost, () => { o.ghost = !o.ghost; drawLines(o); drawViewer(); }, "layers"),
        chip("Поддержки", !o.hidden.has("support"), () => flip(["support"]), "support"),
        chip("Заполнение", !o.hidden.has("sparse_infill"), () => flip(["sparse_infill", "internal_solid_infill"]), "infill")),
      o.file.simplified ? el("div", { className: "sub" }, "упрощено") : null);
  }

  /* The way back from a detail (the segments are the shell's). */
  function drawNav() {
    put(nav, detail && !api.back ? el("button", { className: "pt-link", onclick: closeDetail }, "‹ Назад") : null);
  }

  async function goTo(id) {
    if (id !== "models") cellObserver?.disconnect();
    page = id;
    draw();
    if (id === "models") await askModels();
  }

  /* A fresh catalog each visit, straight to the router (never dropped as busy). An error shows with a retry. */
  async function askModels() {
    const mine = ++modelsAsked;  // only the newest request's answer counts
    modelsError = null;
    draw();
    let answer;
    try {
      answer = await api.request("models", {});
    } catch (error) {
      answer = { error: `Не отправилось: ${error?.message || error}` };
    }
    if (mine !== modelsAsked) return;
    modelsError = answer?.error || null;
    draw();
  }

  /* A job or a model in a view of its own: the viewer above (viewerBox), this below it. */
  function openDetail(kind, id) {
    detail = { kind, id };
    api.back?.(backPressed);
    const v = view(state);
    if (kind === "job") {
      const job = v.jobs.find((j) => j.id === id);
      if (job?.model_id) openModel(job.model_id, job.name);
      else { closeModel(); draw(); }
    } else {
      const model = (v.models || []).find((m) => m.id === id);
      openModel(id, model?.name || "", Boolean(model?.has_png));
    }
    draw();
    nav.scrollIntoView?.({ block: "start" });
  }

  function backPressed() {
    if (opened?.full) fullScreen(false);
    else closeDetail();
  }

  function closeDetail() {
    detail = null;
    api.back?.(null);
    closeModel();
    draw();
  }

  function detailBody(v) {
    const j = detailJob(v);
    if (detail.kind !== "job" && !j) return [];  // a model with no job: its way to a print sits under its viewer (actionsBox)
    if (!j) return [el("p", { className: "sub" }, "Задания больше нет в списке.")];
    return [el("div", { className: "pt-card" },
      el("div", { className: "pt-title" }, j.name),
      el("div", { className: "sub" }, `${j.statusLabel} · №${j.id}`),
      j.status === "sliced" && j.printBlocked ? el("div", { className: "sub pt-reason" }, j.printBlocked) : null,
      ...jobNode(j, v))];
  }

  /* The models page (design 15.7): search, a source filter and a two-column grid with pictures. */
  function modelsList(v) {
    if (modelsError) {
      return el("div", { className: "pt-section" }, el("p", { className: "pt-warn" }, modelsError),
        el("button", { className: "pt-button", onclick: askModels }, "Повторить"));
    }
    if (!v.models) {
      return el("div", { className: "pt-grid" }, ...[0, 1, 2, 3, 4, 5].map(() =>
        el("div", { className: "pt-cell pt-skeleton", "aria-hidden": "true" })));
    }
    const words = search.trim().toLowerCase();
    const shown = v.models.filter((m) => (sourceFilter === "all" || m.source === sourceFilter)
      && (!words || m.name.toLowerCase().includes(words) || (m.folder || "").toLowerCase().includes(words)));
    const chip = (key, label) => el("button", { className: `pt-filter${sourceFilter === key ? " pt-filter-on" : ""}`,
      "aria-pressed": String(sourceFilter === key), onclick: () => { sourceFilter = key; draw(); } }, label);
    const grid = shown.map((m) => modelCell(m, v));
    watchCells(grid, shown);
    return el("div", { className: "pt-section" }, searchInput,
      el("div", { className: "pt-strip pt-filters" }, chip("all", "Все"), chip("server", "Сервер"), chip("pc", "ПК")),
      grid.length ? el("div", { className: "pt-grid" }, ...grid) : el("p", { className: "sub" }, "Моделей нет."));
  }

  function modelCell(m, v) {
    const thumb = v.thumbs[`model:${m.id}`];
    return el("button", { className: "pt-cell", onclick: () => openDetail("model", m.id) },
      thumb ? picture(thumb, m.name, "pt-cell-pic") : el("div", { className: "pt-cell-pic pt-placeholder pt-cell-empty" }, icon("cube")),
      el("span", { className: "pt-cell-name" }, m.name),
      el("span", { className: "sub pt-cell-src" }, ICONS[m.source] ? icon(m.source) : null, SOURCES[m.source] || m.source));
  }

  /* Pictures only for cells on screen (an IntersectionObserver), each once, at most 12 names a request.
   * Without an observer: the first 12 cells. */
  function watchCells(nodes, models) {
    cellObserver?.disconnect();
    const wanted = new Map();
    nodes.forEach((node, i) => {
      const m = models[i];
      if (m.has_png && /^[sp]-/.test(m.id)) wanted.set(node, `model:${m.id}`);
    });
    const Observer = globalThis.IntersectionObserver;
    if (!Observer) {
      queueThumbs([...wanted.values()].slice(0, 12));
      return;
    }
    cellObserver = new Observer((entries) =>
      queueThumbs(entries.filter((e) => e.isIntersecting && wanted.has(e.target)).map((e) => wanted.get(e.target))));
    for (const node of wanted.keys()) cellObserver.observe(node);
  }

  /* A thumbs request that fails or is refused lets its names be asked again later. */
  function requestThumbs(names) {
    const forget = () => names.forEach((name) => thumbsAsked.delete(name));
    let sent;
    try {
      sent = api.request("thumbs", { names: names.join(",") });
    } catch {
      return forget();
    }
    Promise.resolve(sent).then((answer) => { if (answer?.error) forget(); }, forget);
  }

  function queueThumbs(names) {
    const fresh = state?.thumbs || {};
    for (const name of names) if (!thumbsAsked.has(name) && !fresh[name]) thumbQueue.add(name);
    if (!thumbQueue.size || thumbFlush) return;
    thumbFlush = setTimeout(() => {  // after the draw: cells seen together go in as few requests as can be
      thumbFlush = null;
      const all = [...thumbQueue];
      thumbQueue.clear();
      for (let i = 0; i < all.length; i += 12) {
        const chunk = all.slice(i, i + 12).filter((name) => !thumbsAsked.has(name));
        chunk.forEach((name) => thumbsAsked.add(name));
        if (chunk.length) requestThumbs(chunk);
      }
    }, 0);
  }

  /* Rows' plate pictures: asked once per page life, at most 12 names a request (design 15.4). */
  function askThumbs(v) {
    for (const name of thumbsAsked) {
      if (v.thumbs[name]) thumbsSeen.add(name);
      else if (thumbsSeen.has(name)) { thumbsSeen.delete(name); thumbsAsked.delete(name); }  // dropped: old or re-sliced
    }
    const names = v.jobs.filter((j) => j.status === "sliced" && j.plates[0]?.picture)
      .map((j) => `plate:${j.id}:${j.plates[0].index}`)
      .filter((name) => !thumbsAsked.has(name) && !v.thumbs[name]).slice(0, 12);
    if (!names.length) return;
    names.forEach((name) => thumbsAsked.add(name));
    requestThumbs(names);
  }

  /* A finished build makes its model printable: ask for the catalog again, once per build. */
  function refreshAfterBuilds(v) {
    for (const [id, task] of Object.entries(v.tasks || {})) {
      const key = `${id}:${task.started_at}`;
      if (task.kind !== "build" || task.state !== "done" || refreshed.has(key)) continue;
      refreshed.add(key);
      if (v.models) api.request("models", {});
    }
  }

  /* Under an opened model: build it on the PC, make a job, or say who builds it. */
  function drawActions(v) {
    const m = opened && (v.models || []).find((x) => x.id === opened.id);
    if (!m || !m.next) return put(actionsBox);
    const t = m.task;
    const parts = [];
    if (t?.state === "running") parts.push(el("p", { className: "sub" }, t.kind === "build" ? `Сборка… ${elapsed(t.elapsed_s)}` : "Создаю задание…"));
    if (t?.state === "failed") {
      parts.push(el("p", { className: "pt-warn" }, t.error || "не получилось"));
      if (t.log_tail) parts.push(el("details", {}, el("summary", {}, "Подробнее"), el("pre", { className: "pt-log" }, t.log_tail)));
    }
    if (t?.state === "done" && t.job_id) parts.push(el("p", { className: "sub" }, `Задание j${t.job_id} создано, оно в списке заданий.`));
    const building = t?.state === "running";
    if (m.next === "assistant") parts.push(el("p", { className: "sub" }, "Нет файла для печати. Собрать для печати можно через ассистента."));
    if (m.next === "build") {
      parts.push(el("p", { className: "sub" }, "Нет файла для печати."),
        act("🛠 Собрать на ПК", "build", { model: m.id }, { off: building || Boolean(v.down) }));
    }
    if (m.next === "job") {
      parts.push(act("➕ Создать задание", "job", { model: m.id }, { className: "pt-button primary", off: building || Boolean(v.down) }));
    }
    put(actionsBox, ...parts);
  }

  async function openModel(id, name, hasPng = false) {
    opened?.handle?.destroy?.();
    if (opened?.key) api.file?.release?.(opened.key);
    // The file the state names now is the last opening's: wait for the one this opening asks for.
    const stale = view(state).modelFiles?.[id]?.key || null;
    opened = { id, name, hasPng, stale, key: null, handle: null, plates: [], plate: 0, error: null };
    drawActions(view(state));
    drawViewer("Загружаю модель…");
    viewerBox.scrollIntoView?.({ behavior: "smooth", block: "start" });
    const mine = opened;
    // Straight to the router, not through ask(): a read starts nothing, and a busy tab must not drop it.
    const answer = await api.request("model", { id });
    if (opened !== mine) return;
    if (answer?.error) {
      mine.error = answer.error;
      drawViewer();
    }
  }

  /* Load the opened model once its file is there, and keep the canvas across draws. */
  function syncViewer(v) {
    if (!opened) return;
    const file = v.modelFiles?.[opened.id];
    if (!file || file.key === opened.key || file.key === opened.stale) return;
    opened.key = file.key;
    const canvas = el("canvas", { className: "pt-canvas" });
    opened.canvas = canvas;
    drawViewer("Загружаю модель…");
    const mine = opened;
    const paths = mine.mode === "paths";
    (async () => {
      try {
        const url = await api.file(file.key);
        const [buffer, viewer, tp] = await Promise.all([viewerHooks.bytes(url), viewerHooks.module(), paths ? viewerHooks.toolpath() : null]);
        const model = paths ? { groups: [], plates: [] } : viewer.parse(buffer);
        const read = paths ? tp.parse(buffer) : null;
        if (opened !== mine) return;
        mine.handle?.destroy?.();
        if (paths) {
          // a kit lists all its plates, the ones the file left out too (they say so, never show another)
          const listed = (mine.job?.plates || []).map((p) => p.index).filter((n) => n != null);
          const all = [...new Set([...listed, ...read.plates.map((p) => p.index)])].sort((a, b) => a - b);
          Object.assign(mine, { tp, file: read, plates: all });
          if (!mine.plates.includes(mine.plate)) mine.plate = mine.plates[0];
          if (mine.plate == null) throw new Error("empty");
        } else {
          mine.plates = model.plates || [];
          mine.plate = mine.plates[0] || 0;  // a kit opens on its first plate (design 8.1)
        }
        mine.error = null;
        mine.handle = viewer.mount(canvas, model, { bed: v.bed || [256, 256], plate: paths ? 0 : mine.plate, inline: !mine.full,
          onTouch: () => { mine.touched = true; mine.hint?.remove?.(); },  // no redraw mid-touch
          onLost: () => {
            if (opened !== mine) return;
            mine.error = paths ? "Телефон выгрузил 3D, открой траектории снова." : "Телефон выгрузил 3D, открой модель снова.";
            drawViewer();
          } });
        mine.size = mine.handle.size?.() || null;
        if (paths) drawLines(mine);
        drawViewer();
      } catch (error) {
        if (opened !== mine) return;
        mine.error = error?.message === "expired" ? (paths ? "Траектории устарели, открой их снова." : "Модель устарела, открой её снова.")
          : paths ? "Не удалось прочитать траектории." : "Не удалось прочитать модель.";
        drawViewer();
      }
    })();
  }

  function drawViewer(note) {
    viewerBox.hidden = !opened && !detail;
    const switcher = pathsSwitch();
    if (!opened) {
      // a job without a model preview: say so where the 3D would be
      return put(viewerBox, switcher, detail ? el("p", { className: "sub pt-nopreview" }, "3D-превью для этого задания нет") : null);
    }
    const o = opened;
    const paths = o.mode === "paths";
    const pick = (n) => {
      o.plate = n;
      if (paths) { o.upTo = null; drawLines(o); } else { o.handle?.setPlate(n); o.size = o.handle?.size?.() || o.size; }
      drawViewer();
      if (detail) draw();  // the job's print bar below prints the plate shown: redraw it with the new one
    };
    const job = detailJob(view(state));
    const plateMeta = (n) => minutes(job?.plates?.find((p) => p.index === n)?.minutes);
    const choicesShown = paths ? o.plates : [0, ...o.plates];
    const plates = o.plates.length > 1 ? el("div", { className: "pt-seg-cards", style: `grid-template-columns: repeat(${Math.min(choicesShown.length, 4)}, minmax(0, 1fr))` },
      ...choicesShown.map((n) => el("button", { className: `pt-seg-card${o.plate === n ? " pt-seg-card-on" : ""}`,
        "aria-pressed": String(o.plate === n), onclick: () => pick(n) },
        el("span", {}, n ? `Стол ${n}` : "Все"), n && plateMeta(n) ? el("span", { className: "sub" }, plateMeta(n)) : null))) : null;
    const size = o.size ? o.size.map((x) => Math.round(x)).join(`${NB}×${NB}`) + `${NB}мм` : null;
    const ready = o.canvas && !o.error && o.handle;
    const frame = el("div", { className: `pt-frame${o.full ? " pt-full" : ""}` },
      !o.error && !o.canvas ? el("div", { className: "pt-canvas pt-loading" }, note || (paths ? "Загружаю траектории…" : "Загружаю модель…")) : null,
      o.canvas && !o.error ? o.canvas : null,
      ready && !o.touched ? (o.hint = el("div", { className: "pt-hint" }, "Крути пальцем · щипок: зум · двойной тап: сброс")) : null,
      ready ? el("div", { className: "pt-tools" },
        el("button", { className: "pt-tool", "aria-label": "Сбросить вид", onclick: () => o.handle.reset?.() }, "⟲"),
        o.full ? el("button", { className: "pt-tool", onclick: () => fullScreen(false) }, "Свернуть")
          : el("button", { className: "pt-tool", "aria-label": "Во весь экран", onclick: () => fullScreen(true) }, "⤢")) : null);
    put(viewerBox,
      detail?.kind === "model" && !job ? el("div", { className: "pt-title" }, o.name) : null,
      detail?.kind === "model" && !job ? el("div", { className: "sub" }, view(state).models?.find((m) => m.id === o.id)?.badge || "") : null,
      switcher,
      frame,
      o.error ? el("p", { className: "sub" }, o.error) : null,
      o.error ? el("button", { className: "pt-button", onclick: () => (paths ? openPaths(o.job) : openModel(o.id, o.name, o.hasPng)) }, "Повторить") : null,
      paths ? skippedPlate(o) : null,
      paths ? pathsTools(o) : null,
      o.error && o.hasPng ? el("button", { className: "pt-button", onclick: () => ask("modelpng", { id: o.id }) }, "Показать картинку") : null,
      plates,
      size ? el("div", { className: "sub" }, size) : null,
      actionsBox,
      o.error && state?.files ? pngOf(view(state)) : null);
  }

  function fullScreen(on) {
    if (!opened) return;
    opened.full = on;
    opened.handle?.setInline?.(!on);
    drawViewer();
  }

  function pngOf(v) {
    const file = v.modelFiles?.[`png:${opened.id}`];
    return file ? picture(file, opened.name) : null;
  }

  function closeModel() {
    opened?.handle?.destroy?.();
    if (opened?.key) api.file?.release?.(opened.key);
    opened = null;
    drawViewer();
  }

  function statusCard(v) {
    const h = v.hero;
    const actions = {
      pause: ["Пауза", "pause", {}, "pause"],
      resume: ["Продолжить", "confirm", v.resume ? { message_id: v.resume.message_id, index: String(v.resume.index) } : {}, "play"],
    };
    const waiting = Boolean(v.confirm);
    const primary = [
      ...h.actions.map((b) => act(actions[b][0], actions[b][1], actions[b][2], { className: "pt-button primary", icon: actions[b][3] })),
      h.print ? act(`Печатать ${h.print.name}`, "prepare", { job_id: String(h.print.job_id), plate: String(h.print.plate) },
        { className: "pt-button primary", off: waiting, icon: "print" }) : null,
      v.down ? null : act("Снимок", "camera", {}, { icon: "camera" }),
    ];
    return el("div", { className: `pt-card pt-hero pt-${h.tone}` },
      v.camera ? el("button", { className: "pt-frame-tap", "aria-label": "Новый снимок", disabled: Boolean(v.down) || waits("camera"),
        onclick: () => ask("camera") }, picture(v.camera, "Снимок")) : null,
      el("div", { className: "pt-hero-head" }, el("span", { className: "pt-dot" }), el("span", { className: "pt-word" }, h.word),
        h.progress != null ? el("span", { className: "pt-percent" }, `${h.progress}%`) : null),
      h.progress != null ? el("div", { className: "pt-bar" }, el("div", { className: "pt-bar-fill", style: `width:${Math.max(0, Math.min(100, h.progress))}%` })) : null,
      h.line ? el("div", { className: "pt-hero-line" }, h.line) : null,
      h.detail ? el("div", { className: "sub" }, h.detail) : null,
      h.codes.length ? el("div", { className: "sub pt-codes" }, h.codes.join(", ")) : null,
      heroActions([...primary, h.stop ? act("Стоп", "stop", {}, { className: "pt-button pt-stop", icon: "stop" }) : null]));
  }

  /* The status card's buttons: one row of equal width, however many there are (design: variant C). */
  function heroActions(buttons) {
    const shown = buttons.filter(Boolean);
    return el("div", { className: "pt-hero-actions", style: `grid-template-columns: repeat(${Math.max(shown.length, 1)}, minmax(0, 1fr))` }, ...shown);
  }

  /* A picture the router put for this page: drawn from api.file once it is fetched (kept per key). */
  function picture(file, label, className = "pt-picture") {
    const time = new Date(file.at * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    const url = loaded.get(file.key);
    const row = className === "pt-row-thumb";
    if (row && (!url || url === "expired" || url === "failed")) {
      if (!url) load(file);
      return el("div", { className: "pt-row-thumb pt-placeholder" });
    }
    if (url === "expired") return el("p", { className: "sub" }, "Картинка устарела, обнови.");
    if (url === "failed") return el("p", { className: "sub" }, "Картинка не загрузилась.");
    if (!url) {
      load(file);
      return el("p", { className: "sub" }, "Загружаю картинку…");
    }
    return el("figure", { className }, el("img", { src: url, alt: label }),
      el("figcaption", { className: "sub" }, `${label}, ${time}`));
  }

  function load(file) {
    if (loading.has(file.key) || !api.file) return;
    loading.add(file.key);
    api.file(file.key).then((got) => loaded.set(file.key, got),
      (error) => loaded.set(file.key, error?.message === "expired" ? "expired" : "failed"))
      .finally(() => { loading.delete(file.key); draw(); });
  }

  /* Let go of pictures the state no longer names (api.file keeps them until then). */
  function forgetGone(v) {
    const shown = new Set([v.camera?.key, v.confirm?.checklist?.frame?.key, ...Object.values(v.plates || {}).map((p) => p.key),
      ...Object.values(v.thumbs || {}).map((t) => t.key),
      ...Object.values(v.modelFiles || {}).map((f) => f.key)].filter(Boolean));
    for (const key of [...loaded.keys()]) {
      if (shown.has(key)) continue;
      loaded.delete(key);
      api.file?.release?.(key);
    }
  }

  /* Slots as a strip of chips (design 15.4): a tap shows that slot's full line under it. */
  function slotStrip(v) {
    const picked = v.slots.find((s) => s.key === slotPicked);
    return [el("div", { className: "pt-slot-grid" }, ...v.slots.map((s) => el("button", {
      className: `pt-chip pt-slot-tile${s.inUse ? " pt-in-use" : ""}${s.key === slotPicked ? " pt-picked" : ""}`,
      title: [`${s.label}: ${s.material}`, s.badges.join(", ")].filter(Boolean).join(". "),
      onclick: () => { slotPicked = slotPicked === s.key ? null : s.key; picking = false; draw(); } },
    el("span", { className: "pt-swatch", style: s.color ? `background:${s.color}` : "" }), s.inUse ? el("span", {}, "▶") : null, s.chip,
    s.alert ? el("span", { className: "pt-slot-mark", "aria-hidden": "true" }, "!") : null))),
    picked ? slotNode(picked) : null,
    ...(picked ? spools.slotPanel(picked, v, picking, (on) => { picking = on; draw(); }) : [])];
  }

  function slotNode(s) {
    return el("div", { className: "pt-slot" },
      el("span", { className: "pt-swatch", style: s.color ? `background:${s.color}` : "" }),
      el("span", {}, `${s.label}: ${s.material}`), s.grams ? el("span", { className: "sub" }, `· ${s.grams}`) : null,
      ...s.badges.map((label) => el("span", { className: "pt-badge" }, label)));
  }

  /* A slim row: thumbnail, name, status, the numbers, one primary button. Its name opens the job's view. */
  function jobRow(j, v) {
    const toggle = () => openDetail("job", j.id);  // a row opens the job's detail view (design 15.5)
    const thumb = v.thumbs[`plate:${j.id}:${j.plates[0]?.index}`];
    const plates = j.plates;
    const sum = (key) => plates.reduce((total, p) => total + (Number(p[key]) || 0), 0);
    const numbers = plates.length ? [plates.length > 1 ? `${plates.length} стола` : "", minutes(sum("minutes")),
      grams(sum("grams")), money(plates.every((p) => p.cost == null) ? null : sum("cost"), v.symbol)].filter(Boolean).join(" · ") : "";
    const printable = j.status === "sliced" && j.kind !== "kit" && plates.length;
    const primary = printable
      ? act("Печать", "prepare", { job_id: String(j.id), plate: String(plates[0].index) },
        { className: "pt-button primary", off: Boolean(j.printBlocked), icon: "print" })
      : el("button", { className: "pt-button primary", onclick: toggle }, "Открыть");
    return el("div", { className: "pt-card pt-job" },
      el("div", { className: "pt-job-head" },
        thumb ? picture(thumb, j.name, "pt-row-thumb") : el("div", { className: "pt-row-thumb pt-placeholder" }),
        el("div", { className: "pt-job-text" },
          el("button", { className: "pt-row-title", onclick: toggle }, j.name),
          el("div", { className: "sub" }, `${j.statusLabel} · №${j.id}`),
          numbers ? el("div", { className: "sub" }, numbers) : null),
        primary),
      preparing(j.id) ? el("div", { className: "sub pt-reason" }, j.onServer ? "Готовлю печать…" : "Готовлю печать… (будит ПК)")
        : printable && j.printBlocked ? el("div", { className: "sub pt-reason" }, j.printBlocked) : null);
  }

  /* A job's plates as one list: a row each (number, its numbers, preview and print as icons), the
   * slicer picture under its row once asked for, then the job's own settings (design: variant B rows). */
  function jobNode(j, v) {
    const canPrint = ["sliced", "chosen"].includes(j.status) && v.buttons.length && !v.down;
    const rows = j.plates.map((p) => [el("div", { className: "pt-plate-row" },
      el("div", { className: "pt-plate-num" }, String(p.index)),
      el("div", { className: "pt-plate-text" },
        el("div", { className: "pt-plate-name" }, `Стол ${p.index}`),
        el("div", { className: "sub" }, [minutes(p.minutes), grams(p.grams), money(p.cost, v.symbol)].filter(Boolean).join(" · "))),
      p.picture ? act("", "plate", { job_id: String(j.id), plate: String(p.index) },
        { className: "pt-icon-btn", off: Boolean(v.down), icon: "image", aria: `Превью слайсера, стол ${p.index}` }) : null,
      canPrint ? act("", "prepare", { job_id: String(j.id), plate: String(p.index) },
        { className: "pt-icon-btn primary", off: Boolean(j.printBlocked), icon: "print", aria: `Печатать стол ${p.index}` }) : null),
      v.plates[`${j.id}:${p.index}`] ? picture(v.plates[`${j.id}:${p.index}`], "Превью слайсера", "pt-thumb") : null]);
    return [
      j.status === "sliced" ? el("div", { className: "sub" }, j.onServer ? "печать без ПК" : "печать разбудит ПК") : null,
      rows.length ? el("div", { className: "pt-plates" }, ...rows.flat()) : null,
      ...flowOf(j, v),
      canPrint && j.plates.length ? printBar(j, v) : null];
  }

  /* The job's main action, pinned to the bottom of the screen (design: variant C): print the plate the
   * viewer shows, else the first; the slicer picture of that plate beside it. Whether the printer may
   * start is printBlocked's, from the service's own start states (FAILED after a cancel included). */
  function printBar(j, v) {
    const shown = opened?.plate && j.plates.some((p) => p.index === opened.plate) ? opened.plate : j.plates[0].index;
    const p = j.plates.find((x) => x.index === shown);
    const values = { job_id: String(j.id), plate: String(shown) };
    return el("div", { className: "pt-actionbar" },
      p.picture ? act("", "plate", values, { className: "pt-icon-btn pt-bar-side", off: Boolean(v.down), icon: "image", aria: "Превью слайсера" }) : null,
      act(j.plates.length > 1 ? `Печатать стол ${shown}` : "Печатать", "prepare", values,
        { className: "pt-button primary pt-bar-main", off: Boolean(j.printBlocked), icon: "print" }));
  }

  /* Slot, goal, slice, evaluate, the evaluation's progress and its variants (design 14.7). */
  function flowOf(j, v) {
    const parts = [];
    if (j.progress) {
      parts.push(el("p", { className: "sub" }, `Варианты ${j.progress.done}/${j.progress.total}`),
        ...(j.progress.variants || []).map((x) => el("div", { className: "sub" }, variantLine(x, v.symbol))));
    }
    if (!j.canSlice) return parts;
    // Shown: the stored slot and goal. Sent: only what the owner changed here, so a stored goal never
    // comes back as a new one (that would drop the evaluation's winner, design 14.6).
    const stored = { slot: j.slot == null ? "" : String(j.slot), goal: j.goal || "" };
    const touched = choices.get(j.id) || {};
    const pick = { ...stored, ...touched };
    const off = Boolean(v.down);
    const select = (key, empty, options) => el("select", { className: "pt-select", disabled: off,
      onchange: (event) => { choices.set(j.id, { ...(choices.get(j.id) || {}), [key]: event.target.value }); draw(); } },
      el("option", { value: "", selected: pick[key] === "" }, empty),
      ...options.map((o) => el("option", { value: o.value, selected: pick[key] === o.value }, o.label)));
    parts.push(el("div", { className: "pt-grid2" },
      select("slot", "Слот по материалу", v.slotChoices),
      select("goal", "Цель задания", v.goals.map((g) => ({ value: g.key, label: g.label })))));
    const values = { job_id: String(j.id), slot: touched.slot ?? "", goal: touched.goal ?? "" };
    parts.push(el("div", { className: j.canEvaluate ? "pt-grid2" : "pt-grid1" },
      act("Нарезать", "slice", values, { off, icon: "slice" }),
      j.canEvaluate ? act("Подобрать", "evaluate", values, { off, icon: "spark" }) : null));
    for (const x of j.variants || []) {
      parts.push(el("div", { className: "pt-row" }, el("span", { className: "sub" }, variantLine(x, v.symbol)),
        x.ok && !x.chosen ? act("Выбрать", "variant", { job_id: String(j.id), n: String(x.n) }, { off }) : null));
    }
    return parts;
  }

  function historyNode(h, v) {
    return el("div", { className: "pt-hist" }, el("span", {}, h.name),
      el("span", { className: "sub" }, [h.outcome, grams(h.grams) || h.gramsNote, money(h.cost, v.symbol)]
        .filter(Boolean).join(" · ")));
  }

  function drawSheet(confirm, v = null) {
    sheet.hidden = !confirm;
    if (!confirm) return put(sheet);
    const c = confirm.checklist;
    put(sheet,
      ...(c ? [
        el("div", { className: "pt-job-head" }, v?.thumbs?.[c.thumb] ? picture(v.thumbs[c.thumb], "Стол", "pt-row-thumb") : null,
          el("div", { className: "pt-title" }, c.title)),
        c.frame ? picture(c.frame, "Стол") : el("p", { className: "sub" }, "Снимаю стол…"),
        c.frameAge ? el("div", { className: "sub" }, c.frameAge) : null,
        el("div", { className: `pt-slot${c.low ? " pt-warn" : ""}` },
          el("span", { className: "pt-swatch", style: c.color ? `background:${c.color}` : "" }), el("span", {}, c.slot)),
        el("div", {}, c.numbers),
        c.plate ? el("div", { className: "sub" }, c.plate) : null,
      ] : [el("div", { className: "pt-confirm" }, confirm.text)]),
      el("div", { className: "pt-row" }, ...confirm.labels.map((label, index) =>
        act(label, "confirm", { message_id: confirm.message_id, index: String(index) },
          { className: `pt-button${index === 0 ? " primary" : ""}` }))),
      c ? el("div", { className: "sub pt-confirm pt-service-text" }, confirm.text) : null);
  }

  async function capabilities() {
    const answer = await ask("capabilities");
    if (!answer?.text) return;
    let caps;
    try {
      caps = JSON.parse(answer.text);
    } catch {
      return;
    }
    const groups = { read: "Смотреть", change: "Менять", destructive: "Опасное (нужно подтверждение)" };
    const p = caps.printer || {};
    sheet.hidden = false;
    put(sheet,
      el("div", { className: "pt-title" }, "Что умеет система"),
      el("p", { className: "sub" }, [p.model, p.ams_units ? `AMS: ${p.ams_units} × ${p.ams_slots}` : "без AMS, внешняя катушка",
        `камера ${p.camera}`, `носитель ${p.storage}`].filter(Boolean).join(" · ")),
      ...(p.unverified?.length ? [el("p", { className: "sub" }, `Не проверено на живом принтере: ${p.unverified.join(", ")}`)] : []),
      ...Object.entries(groups).map(([key, title]) => section(title,
        (caps.tools || []).filter((t) => t.class === key).map((t) => el("div", { className: "pt-hist" },
          el("code", {}, t.name), el("span", { className: "sub" }, t.summary))))),
      section("Кнопки", (caps.buttons || []).map((b) => el("div", { className: "pt-hist" },
        el("span", {}, b.label), el("span", { className: "sub" }, b.what)))),
      el("button", { className: "pt-button", onclick: draw }, "Закрыть"));
  }

  function section(title, children) {
    return el("div", { className: "pt-section" }, el("div", { className: "pt-head" }, title), ...children);
  }

  goTo(segment);  // the first draw, once every binding above is set
  return { show };
}

function style(el) {
  return el("style", {}, `
.pt-banner { margin: 8px 0; padding: 8px 12px; border-radius: 10px; background: var(--warn); color: #000; }
.pt-note { margin: 8px 0; padding: 8px 12px; border-radius: 10px; background: var(--card); }
.pt-card { margin: 8px 0; padding: 10px 12px; border-radius: 12px; background: var(--card); }
.pt-title { font-weight: 600; overflow-wrap: anywhere; }
.pt-warn { color: var(--warn); }
.pt-badge { padding: 1px 8px; border: 1px solid currentColor; border-radius: 10px; color: var(--warn); font-size: 12px; white-space: nowrap; }
.pt-slot-mark { margin-left: auto; color: var(--warn); font-weight: 700; }
.pt-hero { padding: 12px 14px; }
.pt-strip { display: flex; flex-wrap: wrap; gap: 6px; }
.pt-chip { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; padding: 0 10px; border-radius: 22px;
  border: 1px solid var(--separator); background: var(--card); color: var(--text); font: inherit; }
.pt-chip .pt-swatch { width: 16px; height: 16px; border-radius: 50%; }
.pt-in-use { box-shadow: 0 0 0 2px var(--accent); border-color: transparent; }
.pt-picked { border-color: var(--accent); }
.pt-job-head { display: flex; gap: 10px; align-items: center; }
.pt-job-text { flex: 1; min-width: 0; }
.pt-row-thumb { width: 56px; height: 56px; flex: none; margin: 0; border-radius: 8px; overflow: hidden; }
.pt-row-thumb img { width: 56px; height: 56px; object-fit: cover; display: block; }
.pt-row-thumb figcaption { display: none; }
.pt-placeholder { background: var(--bg); box-shadow: inset 0 0 0 1px var(--separator); }
.pt-row-title { display: block; padding: 0; min-height: 0; border: 0; background: transparent; color: var(--text);
  font: inherit; font-weight: 600; text-align: left; overflow-wrap: anywhere; }
.pt-reason { margin-top: 6px; }
.pt-job-body { margin-top: 8px; border-top: 1px solid var(--separator); padding-top: 6px; }
.pt-link { min-height: 44px; padding: 0; border: 0; background: transparent; color: var(--accent); font: inherit; }
.pt-hero-head { display: flex; align-items: center; gap: 8px; font-size: 20px; font-weight: 600; margin-top: 4px; }
.pt-percent { margin-left: auto; font-variant-numeric: tabular-nums; }
.pt-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--hint); flex: none; }
.pt-run .pt-dot, .pt-bar-fill { background: var(--accent); }
.pt-pause .pt-dot { background: #e0a100; }
.pt-done .pt-dot { background: #31b545; }
.pt-error .pt-dot, .pt-down .pt-dot { background: #e5484d; }
.pt-bar { height: 8px; border-radius: 4px; background: var(--separator); overflow: hidden; margin: 8px 0 6px; }
.pt-bar-fill { height: 100%; border-radius: 4px; }
.pt-codes { font-family: ui-monospace, monospace; font-size: 12px; }
.pt-hero-actions { display: grid; gap: 8px; margin-top: 12px; }
.pt-hero-actions > * { width: 100%; min-width: 0; justify-content: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pt-hero-line { font-weight: 600; line-height: 1.35; margin-top: 2px; }
.pt-stop { color: #e5484d; border-color: color-mix(in srgb, #e5484d 45%, transparent); }
.pt-slot-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.pt-slot-tile { width: 100%; min-width: 0; justify-content: flex-start; border-radius: 14px; overflow: hidden; white-space: nowrap; }
.pt-danger { margin-left: auto; min-height: 44px; padding: 0 10px; border: 0; background: transparent; color: #e5484d; font: inherit; }
.pt-danger:disabled { opacity: 0.45; }
.pt-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 6px; }
.pt-grid1, .pt-grid2 { display: grid; gap: 8px; margin-top: 8px; }
.pt-grid2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.pt-grid1 > *, .pt-grid2 > * { width: 100%; min-width: 0; justify-content: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pt-plates { margin-top: 8px; border-radius: 12px; overflow: hidden; background: var(--bg); }
.pt-plate-row { display: flex; align-items: center; gap: 12px; padding: 10px 12px; }
.pt-plate-row + .pt-plate-row, .pt-plates > .pt-thumb + .pt-plate-row { border-top: 1px solid var(--separator); }
.pt-plate-num { flex: none; width: 36px; height: 36px; border-radius: 10px; background: var(--card); display: flex;
  align-items: center; justify-content: center; font-weight: 700; }
.pt-plate-text { flex: 1; min-width: 0; }
.pt-plate-name { font-weight: 600; }
.pt-icon-btn { flex: none; width: 44px; height: 44px; padding: 0; display: inline-flex; align-items: center; justify-content: center;
  border: 1px solid var(--separator); border-radius: 12px; background: transparent; color: var(--text); font: inherit; }
.pt-icon-btn.primary { background: var(--accent); color: var(--accent-text); border: 0; }
.pt-icon-btn:disabled { opacity: 0.45; }
.pt-icon-btn .pt-icon { width: 20px; height: 20px; }
.pt-actionbar { display: flex; gap: 10px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--separator); }
.pt-bar-main { flex: 1; min-height: 52px; border-radius: 14px; font-weight: 600; justify-content: center; }
.pt-bar-side { width: 52px; height: 52px; border-radius: 14px; }
.pt-tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }
.pt-tile { min-height: 64px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
  border: 0; border-radius: 14px; background: var(--bg); color: var(--hint, #7d8b99); font: inherit; font-size: 12px; }
.pt-tile .pt-icon { width: 20px; height: 20px; }
.pt-tile-on { background: color-mix(in srgb, var(--accent) 18%, transparent); color: var(--accent); }
.pt-seg-cards { display: grid; gap: 8px; margin-top: 8px; }
.pt-seg-card { min-height: 56px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
  border: 1px solid var(--separator); border-radius: 14px; background: var(--bg); color: var(--text); font: inherit; font-weight: 600; }
.pt-seg-card .sub { font-weight: 400; font-size: 11px; }
.pt-seg-card-on { border: 2px solid var(--accent); }
/* the whole tab on the page colour, legacy alone or inside the v2 shell (.bambu-tab): one background, no band */
.addon-tab:has(> .pt-root), .addon-tab:has(> .bambu-tab) { background: var(--bg); }
.pt-root { background: var(--bg); min-height: 100%; }
.pt-button { min-height: 44px; padding: 0 14px; border: 1px solid var(--separator); border-radius: 10px;
  background: transparent; color: var(--text); }
.pt-button.primary { background: var(--accent); color: var(--accent-text); border: 0; }
.pt-button:disabled { opacity: 0.45; }
.pt-section { margin: 12px 0; }
.pt-head { font-weight: 600; margin-bottom: 4px; }
.pt-slot, .pt-hist { display: flex; gap: 8px; align-items: baseline; padding: 4px 0; flex-wrap: wrap; }
.pt-swatch { width: 20px; height: 20px; border-radius: 6px; box-shadow: 0 0 0 1px var(--separator); display: inline-block;
  flex: none; align-self: center; }
.pt-sheet { position: sticky; bottom: 0; margin-top: 12px; padding: 12px; border-radius: 14px; background: var(--card);
  box-shadow: 0 -2px 12px rgba(0, 0, 0, 0.25); }
.pt-sheet-float { position: fixed; left: 8px; right: 8px; bottom: calc(8px + var(--tg-safe-area-inset-bottom, env(safe-area-inset-bottom, 0px))); z-index: 25; margin: 0; max-height: 70vh; overflow-y: auto; }
.pt-sheet-room { height: 40vh; }
.pt-confirm { white-space: pre-wrap; margin-bottom: 8px; }
.pt-service-text { margin: 10px 0 0; font-size: 13px; }
.pt-sheet .pt-picture img { max-height: 28vh; object-fit: cover; }
.pt-sheet .pt-picture figcaption { display: none; }
.pt-picture { margin: 8px 0 0; }
.pt-frame-tap { display: block; width: 100%; padding: 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: left; }
.pt-viewer { margin: 12px 0; padding: 10px 12px; border-radius: 12px; background: var(--card); }
.pt-segs { display: flex; gap: 4px; padding: 3px; margin: 4px 0 8px; border-radius: 12px; background: var(--card); }
.pt-seg { flex: 1; min-height: 40px; border: 0; border-radius: 9px; background: transparent; color: var(--text); font: inherit; }
.pt-seg-on { background: var(--accent); color: var(--accent-text); }
.pt-frame { position: relative; }
.pt-frame.pt-full { position: fixed; inset: 0; z-index: 20; background: var(--bg);
  padding: calc(8px + var(--tg-safe-area-inset-top, 0px) + var(--tg-content-safe-area-inset-top, 0px)) 8px
    calc(8px + var(--tg-safe-area-inset-bottom, 0px)); }
.pt-frame.pt-full .pt-tools { top: calc(8px + var(--tg-safe-area-inset-top, 0px) + var(--tg-content-safe-area-inset-top, 0px)); }
.pt-frame.pt-full .pt-canvas { height: 100%; max-height: none; aspect-ratio: auto; }
.pt-hint { position: absolute; left: 8px; bottom: 8px; padding: 4px 8px; border-radius: 8px; font-size: 13px;
  background: rgba(0, 0, 0, 0.55); color: #fff; pointer-events: none; }
.pt-tools { position: absolute; top: 8px; right: 8px; display: flex; gap: 6px; }
.pt-tool { min-width: 44px; min-height: 44px; border: 0; border-radius: 10px; background: rgba(0, 0, 0, 0.45); color: #fff; font: inherit; }
.pt-canvas { width: 100%; aspect-ratio: 1 / 1; max-height: 50vh; display: block; border-radius: 10px; border: 1px solid var(--separator);
  background: var(--bg); touch-action: pan-y; box-sizing: border-box; }
.pt-loading { display: flex; align-items: center; justify-content: center; color: var(--hint); }
.pt-search { width: 100%; min-height: 44px; margin: 8px 0; padding: 6px 10px; border: 1px solid var(--separator);
  border-radius: 10px; background: var(--card); color: var(--text); font: inherit; }
.pt-icon { display: inline-block; width: 1.1em; height: 1.1em; vertical-align: -0.2em; margin-right: 6px; background: currentColor; flex: none; }
.pt-cell-src .pt-icon { width: 14px; height: 14px; margin-right: 4px; }
.pt-cell-empty { display: flex; align-items: center; justify-content: center; color: var(--hint); }
.pt-cell-empty .pt-icon { width: 32px; height: 32px; margin: 0; }
${ICON_CSS}
.pt-skeleton { min-height: 72px; background: linear-gradient(90deg, var(--card), var(--separator), var(--card));
  background-size: 200% 100%; animation: pt-shimmer 1.2s linear infinite; }
.pt-cell.pt-skeleton { aspect-ratio: 3 / 4; }
@keyframes pt-shimmer { from { background-position: 100% 0; } to { background-position: -100% 0; } }
@media (prefers-reduced-motion: reduce) { .pt-skeleton { animation: none; } }
.pt-filters { margin: 0 0 8px; }
.pt-filter { min-height: 44px; padding: 0 16px; border-radius: 22px; border: 1px solid var(--separator); background: transparent;
  color: var(--text); font: inherit; }
.pt-range { width: 100%; min-height: 44px; accent-color: var(--accent); }
.pt-filter-on { background: var(--accent); color: var(--accent-text); border-color: transparent; }
.pt-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.pt-cell { display: flex; flex-direction: column; gap: 4px; min-height: 44px; padding: 6px; border: 0; border-radius: 12px;
  background: var(--card); color: var(--text); font: inherit; text-align: left; }
.pt-cell-pic { width: 100%; aspect-ratio: 1 / 1; margin: 0; border-radius: 8px; overflow: hidden; }
.pt-cell-pic img { width: 100%; height: 100%; object-fit: cover; display: block; }
.pt-cell-pic figcaption { display: none; }
.pt-cell-name { font-weight: 600; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow-wrap: anywhere; }
.pt-cell-src { font-size: 12px; }
.pt-model { display: block; width: 100%; text-align: left; min-height: 44px; margin: 4px 0; padding: 6px 10px;
  border: 1px solid var(--separator); border-radius: 10px; background: transparent; color: var(--text); }
.pt-picture img { width: 100%; border-radius: 10px; display: block; }
.pt-thumb { margin: 6px 0 0; display: flex; gap: 8px; align-items: center; }
.pt-thumb img { width: 72px; height: 72px; object-fit: cover; border-radius: 8px; box-shadow: 0 0 0 1px var(--separator); }
.pt-select { min-height: 44px; padding: 0 8px; border: 1px solid var(--separator); border-radius: 10px;
  background: var(--card); color: var(--text); font: inherit; max-width: 100%; }
.pt-log { white-space: pre-wrap; font-size: 12px; overflow-wrap: anywhere; }
${SPOOL_CSS}`);
}
