/*
 * The Print tab of the chat Mini App (bambu add-in), the owner's only. Served publicly by the relay, so
 * nothing private is in here: the printer's state comes through the chat's signed feed (api.onState), and
 * every action is an api.request the router checks like any message. Starting, resuming and stopping a
 * print are presses on the buttons the service sent to Telegram (action "confirm"), never requests of
 * their own. Design: bambu-mcp docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md, 6.6.
 */

const STATES = {
  IDLE: "Свободен", RUNNING: "Печатает", PAUSE: "На паузе", PREPARE: "Готовится", FINISH: "Готово",
  FAILED: "Ошибка", UNKNOWN: "Нет данных",
};
const SOURCES = { server: "сервер", pc: "с ПК", job: "задание" };

/* How the tab fetches a model's bytes and loads the viewer: replaced in the tests. */
let viewerHooks = {
  bytes: (url) => fetch(url).then((r) => r.arrayBuffer()),
  module: () => import("./viewer.js"),
};
export function setViewerHooks(hooks) {
  viewerHooks = { ...viewerHooks, ...hooks };
}

const OUTCOMES = { finished: "готово", failed: "ошибка", cancelled: "остановлено" };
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
    confirm: sheet ? { message_id: sheet.message_id, kind: sheet.kind, text: sheet.text, labels: sheet.labels } : null,
    slots: (snap.slots || []).map((s) => {
      const type = s.spool?.material || s.tray_type || "";
      const left = s.spool ? grams(s.spool.remaining_g) : "";
      return {
        key: String(s.slot),
        label: s.slot === "external" ? "Внешняя катушка" : `Слот ${s.slot}`,
        color: colorOf(s),
        material: [type || "пусто", s.spool?.color_name].filter(Boolean).join(" "),
        grams: left,
        chip: [s.slot === "external" && !type ? "Внешняя" : type || "пусто", left].filter(Boolean).join(" "),
        inUse: (gcode === "RUNNING" || gcode === "PAUSE") && status.slot_in_use != null && String(status.slot_in_use) === String(s.slot),
      };
    }),
    jobs: (snap.jobs || []).map((j) => ({
      id: j.id, name: j.name, status: j.status, statusLabel: JOB_STATUSES[j.status] || j.status,
      plates: j.plates || [], model_id: j.model_id || null,
      slot: j.slot ?? null, goal: j.goal || null, progress: j.progress || null, variants: j.variants || null,
      onServer: Boolean(j.on_server), canSlice: CLAIMABLE.includes(j.status),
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
    })),
    notes: (snap.notes || []).map((n) => n.text),
    symbol: snap.currency?.symbol || "",
    bed: Array.isArray(printer.bed_mm) ? printer.bed_mm.slice(0, 2) : null,
    truncated: Boolean(snap.truncated),
    hero: heroOf(snap, state, buttons, now),
    ...pictures,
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

/* replaceChildren and append turn null into the text "null": only real children go in. */
function put(node, ...children) {
  node.replaceChildren(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
}

export function mount(root, api) {
  const { el } = api;
  let state = null;
  let busy = false;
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
  let page = "printer";  // or "models" (design 15.5)
  let detail = null;  // {kind: "job" | "model", id}: a view of its own, 3D on top
  let allHistory = false;
  let slotPicked = null;
  const thumbsAsked = new Set();
  const thumbsSeen = new Set();  // asked names the state has named since
  let search = "";
  let opened = null;  // {id, name, hasPng, stale, key, handle, plates, plate, error, touched, full, size}
  // Kept across draws, so typing isn't cut off by a redraw (polling, a toast).
  const searchInput = el("input", { type: "search", className: "pt-search", placeholder: "Поиск модели" });
  searchInput.addEventListener?.("input", () => { search = searchInput.value; draw(); });
  api.onState((next) => {
    state = next;
    draw();
  });
  draw();

  async function ask(action, values = {}) {
    if (busy) return;
    busy = true;
    draw();
    const answer = await api.request(action, values);
    busy = false;
    if (answer?.error) api.toast(answer.error);
    else if (answer?.text) api.toast(answer.text);
    draw();
    return answer;
  }

  function draw() {
    const v = view(state);
    forgetGone(v);
    const parts = [];
    if (v.down) parts.push(el("p", { className: "pt-banner" }, v.down));
    if (v.loading) {
      put(body, ...parts, el("p", { className: "sub" }, "Загружаю…"));
      drawSheet(null);
      return;
    }
    drawNav(v);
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
    const readyJobs = v.jobs.filter((j) => j.status === "sliced");
    const working = v.jobs.filter((j) => j.status !== "sliced");
    if (readyJobs.length) parts.push(section("Готово к печати", readyJobs.map((j) => jobRow(j, v))));
    if (working.length) parts.push(section("В работе", working.map((j) => jobRow(j, v))));
    if (!v.jobs.length) parts.push(section("Задания", [el("p", { className: "sub" }, "Заданий нет.")]));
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
    drawSheet(v.confirm);
    syncViewer(v);
    drawActions(v);
    refreshAfterBuilds(v);
    askThumbs(v);
    if (opened?.error || (detail && !opened)) drawViewer();  // its picture may have come
  }

  /* Under the tab bar: Принтер | Модели, or the way back from a detail. */
  function drawNav(v) {
    if (detail) {
      put(nav, api.back ? null : el("button", { className: "pt-link", onclick: closeDetail }, "‹ Назад"));
      return;
    }
    const seg = (id, label) => el("button", { className: `pt-seg${page === id ? " pt-seg-on" : ""}`, "aria-pressed": String(page === id),
      onclick: async () => {
        page = id;
        draw();
        if (id === "models") await api.request("models", {});  // a fresh catalog each visit, never dropped as busy
      } }, label);
    put(nav, el("div", { className: "pt-segs" }, seg("printer", "Принтер"), seg("models", "Модели")));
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
    if (detail.kind !== "job") return [];  // a model's way to a print sits under its viewer (actionsBox)
    const j = v.jobs.find((x) => x.id === detail.id);
    if (!j) return [el("p", { className: "sub" }, "Задания больше нет в списке.")];
    return [el("div", { className: "pt-card" },
      el("div", { className: "pt-title" }, j.name),
      el("div", { className: "sub" }, `${j.statusLabel} · №${j.id}`),
      j.status === "sliced" && j.printBlocked ? el("div", { className: "sub pt-reason" }, j.printBlocked) : null,
      ...jobNode(j, v))];
  }

  function modelsList(v) {
    if (!v.models) return el("p", { className: "sub" }, "Загружаю модели…");
    const words = search.trim().toLowerCase();
    const shown = v.models.filter((m) => !words || m.name.toLowerCase().includes(words) || (m.folder || "").toLowerCase().includes(words));
    return section("Модели", [searchInput, ...(shown.length ? shown.map((m) =>
      el("button", { className: "pt-model", disabled: busy, onclick: () => openDetail("model", m.id) }, m.name,
        el("span", { className: "sub" }, ` ${m.badge}`)))
      : [el("p", { className: "sub" }, "Моделей нет.")])]);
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
    api.request("thumbs", { names: names.join(",") });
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
    const running = t?.state === "running";
    if (m.next === "assistant") parts.push(el("p", { className: "sub" }, "Нет файла для печати. Собрать для печати можно через ассистента."));
    if (m.next === "build") {
      parts.push(el("p", { className: "sub" }, "Нет файла для печати."),
        el("button", { className: "pt-button", disabled: busy || running || Boolean(v.down),
          onclick: () => ask("build", { model: m.id }) }, "🛠 Собрать на ПК"));
    }
    if (m.next === "job") {
      parts.push(el("button", { className: "pt-button primary", disabled: busy || running || Boolean(v.down),
        onclick: () => ask("job", { model: m.id }) }, "➕ Создать задание"));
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
    (async () => {
      try {
        const url = await api.file(file.key);
        const [buffer, viewer] = await Promise.all([viewerHooks.bytes(url), viewerHooks.module()]);
        const model = viewer.parse(buffer);
        if (opened !== mine) return;
        mine.handle?.destroy?.();
        mine.plates = model.plates || [];
        mine.plate = mine.plates[0] || 0;  // a kit opens on its first plate (design 8.1)
        mine.error = null;
        mine.handle = viewer.mount(canvas, model, { bed: v.bed || [256, 256], plate: mine.plate, inline: !mine.full,
          onTouch: () => { mine.touched = true; mine.hint?.remove?.(); },  // no redraw mid-touch
          onLost: () => {
            if (opened !== mine) return;
            mine.error = "Телефон выгрузил 3D, открой модель снова.";
            drawViewer();
          } });
        mine.size = mine.handle.size?.() || null;
        drawViewer();
      } catch (error) {
        if (opened !== mine) return;
        mine.error = error?.message === "expired" ? "Модель устарела, открой её снова." : "Не удалось прочитать модель.";
        drawViewer();
      }
    })();
  }

  function drawViewer(note) {
    viewerBox.hidden = !opened && !detail;
    if (!opened) {
      // a job without a model preview: say so where the 3D would be
      return put(viewerBox, detail ? el("p", { className: "sub pt-nopreview" }, "3D-превью для этого задания нет") : null);
    }
    const o = opened;
    const plates = o.plates.length > 1 ? el("div", { className: "pt-row" },
      ...[0, ...o.plates].map((n) => el("button", { className: `pt-button${o.plate === n ? " primary" : ""}`,
        onclick: () => { o.plate = n; o.handle?.setPlate(n); o.size = o.handle?.size?.() || o.size; drawViewer(); } }, n ? `Стол ${n}` : "Все столы"))) : null;
    const size = o.size ? o.size.map((x) => Math.round(x)).join(`${NB}×${NB}`) + `${NB}мм` : null;
    const ready = o.canvas && !o.error && o.handle;
    const frame = el("div", { className: `pt-frame${o.full ? " pt-full" : ""}` },
      !o.error && !o.canvas ? el("div", { className: "pt-canvas pt-loading" }, note || "Загружаю модель…") : null,
      o.canvas && !o.error ? o.canvas : null,
      ready && !o.touched ? (o.hint = el("div", { className: "pt-hint" }, "Крути пальцем · щипок: зум · двойной тап: сброс")) : null,
      ready ? el("div", { className: "pt-tools" },
        el("button", { className: "pt-tool", "aria-label": "Сбросить вид", onclick: () => o.handle.reset?.() }, "⟲"),
        o.full ? el("button", { className: "pt-tool", onclick: () => fullScreen(false) }, "Свернуть")
          : el("button", { className: "pt-tool", "aria-label": "Во весь экран", onclick: () => fullScreen(true) }, "⤢")) : null);
    put(viewerBox,
      detail?.kind === "model" ? el("div", { className: "pt-title" }, o.name) : null,
      frame,
      o.error ? el("p", { className: "sub" }, o.error) : null,
      o.error ? el("button", { className: "pt-button", onclick: () => openModel(o.id, o.name, o.hasPng) }, "Повторить") : null,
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
      pause: ["⏸ Пауза", () => ask("pause")],
      resume: ["▶️ Продолжить", () => ask("confirm", { message_id: v.resume.message_id, index: String(v.resume.index) })],
    };
    const waiting = Boolean(v.confirm);
    const primary = [
      ...h.actions.map((b) => el("button", { className: "pt-button primary", disabled: busy, onclick: actions[b][1] }, actions[b][0])),
      h.print ? el("button", { className: "pt-button primary", disabled: busy || waiting,
        onclick: () => ask("prepare", { job_id: String(h.print.job_id), plate: String(h.print.plate) }) },
      `🖨 Печатать ${h.print.name}`) : null,
      v.down ? null : el("button", { className: "pt-button", disabled: busy, onclick: () => ask("camera") }, "📷 Снимок"),
    ];
    return el("div", { className: `pt-card pt-hero pt-${h.tone}` },
      v.camera ? picture(v.camera, "Снимок") : null,
      el("div", { className: "pt-hero-head" }, el("span", { className: "pt-dot" }), el("span", { className: "pt-word" }, h.word),
        h.progress != null ? el("span", { className: "pt-percent" }, `${h.progress}%`) : null),
      h.progress != null ? el("div", { className: "pt-bar" }, el("div", { className: "pt-bar-fill", style: `width:${Math.max(0, Math.min(100, h.progress))}%` })) : null,
      h.line ? el("div", {}, h.line) : null,
      h.detail ? el("div", { className: "sub" }, h.detail) : null,
      h.codes.length ? el("div", { className: "sub pt-codes" }, h.codes.join(", ")) : null,
      el("div", { className: "pt-row pt-hero-actions" }, ...primary,
        h.stop ? el("button", { className: "pt-danger", disabled: busy, onclick: () => ask("stop") }, "Стоп…") : null));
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
    const shown = new Set([v.camera?.key, ...Object.values(v.plates || {}).map((p) => p.key),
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
    return [el("div", { className: "pt-strip" }, ...v.slots.map((s) => el("button", {
      className: `pt-chip${s.inUse ? " pt-in-use" : ""}${s.key === slotPicked ? " pt-picked" : ""}`, title: `${s.label}: ${s.material}`,
      onclick: () => { slotPicked = slotPicked === s.key ? null : s.key; draw(); } },
    el("span", { className: "pt-swatch", style: s.color ? `background:${s.color}` : "" }), s.inUse ? el("span", {}, "▶") : null, s.chip))),
    picked ? slotNode(picked) : null];
  }

  function slotNode(s) {
    return el("div", { className: "pt-slot" },
      el("span", { className: "pt-swatch", style: s.color ? `background:${s.color}` : "" }),
      el("span", {}, `${s.label}: ${s.material}`), s.grams ? el("span", { className: "sub" }, `· ${s.grams}`) : null);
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
      ? el("button", { className: "pt-button primary", disabled: busy || Boolean(j.printBlocked),
        onclick: () => ask("prepare", { job_id: String(j.id), plate: String(plates[0].index) }) }, "🖨 Печать")
      : el("button", { className: "pt-button primary", onclick: toggle }, "Открыть");
    return el("div", { className: "pt-card pt-job" },
      el("div", { className: "pt-job-head" },
        thumb ? picture(thumb, j.name, "pt-row-thumb") : el("div", { className: "pt-row-thumb pt-placeholder" }),
        el("div", { className: "pt-job-text" },
          el("button", { className: "pt-row-title", onclick: toggle }, j.name),
          el("div", { className: "sub" }, `${j.statusLabel} · №${j.id}`),
          numbers ? el("div", { className: "sub" }, numbers) : null),
        primary),
      printable && j.printBlocked ? el("div", { className: "sub pt-reason" }, j.printBlocked) : null);
  }

  function jobNode(j, v) {
    const plates = j.plates.map((p) => el("div", { className: "pt-row" },
      el("span", { className: "sub" }, [`стол ${p.index}`, minutes(p.minutes), grams(p.grams), money(p.cost, v.symbol)]
        .filter(Boolean).join(" · ")),
      ["sliced", "chosen"].includes(j.status) && v.buttons.length && !v.down
        ? el("button", { className: "pt-button", disabled: busy || v.status.state !== "IDLE" && v.status.state !== "FINISH",
          onclick: () => ask("prepare", { job_id: String(j.id), plate: String(p.index) }) }, "🖨 Печать")
        : null,
      p.picture ? el("button", { className: "pt-button", disabled: busy || Boolean(v.down),
        onclick: () => ask("plate", { job_id: String(j.id), plate: String(p.index) }) }, "🖼 Превью слайсера") : null,
      v.plates[`${j.id}:${p.index}`] ? picture(v.plates[`${j.id}:${p.index}`], "Превью слайсера", "pt-thumb") : null));
    return [
      j.status === "sliced" ? el("div", { className: "sub" }, j.onServer ? "печать без ПК" : "печать разбудит ПК") : null,
      ...plates, ...flowOf(j, v)];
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
    const off = busy || Boolean(v.down);
    const select = (key, empty, options) => el("select", { className: "pt-select", disabled: off,
      onchange: (event) => { choices.set(j.id, { ...(choices.get(j.id) || {}), [key]: event.target.value }); draw(); } },
      el("option", { value: "", selected: pick[key] === "" }, empty),
      ...options.map((o) => el("option", { value: o.value, selected: pick[key] === o.value }, o.label)));
    parts.push(el("div", { className: "pt-row" },
      select("slot", "Слот по материалу", v.slotChoices),
      select("goal", "Цель задания", v.goals.map((g) => ({ value: g.key, label: g.label })))));
    const values = { job_id: String(j.id), slot: touched.slot ?? "", goal: touched.goal ?? "" };
    parts.push(el("div", { className: "pt-row" },
      el("button", { className: "pt-button", disabled: off, onclick: () => ask("slice", values) }, "✂️ Нарезать"),
      j.canEvaluate ? el("button", { className: "pt-button", disabled: off, onclick: () => ask("evaluate", values) }, "🔬 Подобрать варианты") : null));
    for (const x of j.variants || []) {
      parts.push(el("div", { className: "pt-row" }, el("span", { className: "sub" }, variantLine(x, v.symbol)),
        x.ok && !x.chosen ? el("button", { className: "pt-button", disabled: off,
          onclick: () => ask("variant", { job_id: String(j.id), n: String(x.n) }) }, "Выбрать") : null));
    }
    return parts;
  }

  function historyNode(h, v) {
    return el("div", { className: "pt-hist" }, el("span", {}, h.name),
      el("span", { className: "sub" }, [h.outcome, grams(h.grams), money(h.cost, v.symbol)]
        .filter(Boolean).join(" · ")));
  }

  function drawSheet(confirm) {
    sheet.hidden = !confirm;
    if (!confirm) return put(sheet);
    put(sheet,
      el("div", { className: "pt-confirm" }, confirm.text),
      el("div", { className: "pt-row" }, ...confirm.labels.map((label, index) =>
        el("button", { className: `pt-button${index === 0 ? " primary" : ""}`, disabled: busy,
          onclick: () => ask("confirm", { message_id: confirm.message_id, index: String(index) }) }, label))));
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
}

function style(el) {
  return el("style", {}, `
.pt-banner { margin: 8px 0; padding: 8px 12px; border-radius: 10px; background: var(--warn); color: #000; }
.pt-note { margin: 8px 0; padding: 8px 12px; border-radius: 10px; background: var(--card); }
.pt-card { margin: 8px 0; padding: 10px 12px; border-radius: 12px; background: var(--card); }
.pt-title { font-weight: 600; overflow-wrap: anywhere; }
.pt-warn { color: var(--warn); }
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
.pt-hero-actions { margin-top: 10px; }
.pt-danger { margin-left: auto; min-height: 44px; padding: 0 10px; border: 0; background: transparent; color: #e5484d; font: inherit; }
.pt-danger:disabled { opacity: 0.45; }
.pt-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 6px; }
.addon-tab:has(> .pt-root) { background: var(--bg); }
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
.pt-confirm { white-space: pre-wrap; margin-bottom: 8px; }
.pt-picture { margin: 8px 0 0; }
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
.pt-model { display: block; width: 100%; text-align: left; min-height: 44px; margin: 4px 0; padding: 6px 10px;
  border: 1px solid var(--separator); border-radius: 10px; background: transparent; color: var(--text); }
.pt-picture img { width: 100%; border-radius: 10px; display: block; }
.pt-thumb { margin: 6px 0 0; display: flex; gap: 8px; align-items: center; }
.pt-thumb img { width: 72px; height: 72px; object-fit: cover; border-radius: 8px; box-shadow: 0 0 0 1px var(--separator); }
.pt-select { min-height: 44px; padding: 0 8px; border: 1px solid var(--separator); border-radius: 10px;
  background: var(--card); color: var(--text); font: inherit; max-width: 100%; }
.pt-log { white-space: pre-wrap; font-size: 12px; overflow-wrap: anywhere; }
`);
}
