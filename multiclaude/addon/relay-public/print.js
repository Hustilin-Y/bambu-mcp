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
const CLAIMABLE = ["new", "sliced", "slice_failed"];  // a job that can be sliced or evaluated now
const JOB_STATUSES = { new: "Новое", slicing: "Нарезается…", sliced: "Готово к печати", slice_failed: "Не нарезалось" };

/* What the tab shows for a state, without the DOM: the tests check this. */
export function view(state) {
  const snap = state?.snapshot;
  const tasks = state?.snapshot?.tasks || {};
  const pictures = { ...picturesOf(state?.files), models: modelsOf(state?.models, tasks), tasks };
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
    slots: (snap.slots || []).map((s) => ({
      label: s.slot === "external" ? "Внешняя катушка" : `Слот ${s.slot}`,
      color: colorOf(s),
      material: [s.spool?.material || s.tray_type || "пусто", s.spool?.color_name].filter(Boolean).join(" "),
      grams: s.spool ? grams(s.spool.remaining_g) : "",
    })),
    jobs: (snap.jobs || []).map((j) => ({
      id: j.id, name: j.name, status: j.status, statusLabel: JOB_STATUSES[j.status] || j.status,
      plates: j.plates || [], model_id: j.model_id || null,
      slot: j.slot ?? null, goal: j.goal || null, progress: j.progress || null, variants: j.variants || null,
      onServer: Boolean(j.on_server), canSlice: CLAIMABLE.includes(j.status),
      canEvaluate: CLAIMABLE.includes(j.status) && j.kind !== "kit",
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
    ...pictures,
  };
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
  root.append(style(el), el("div", { className: "pt-root" }, body, viewerBox, sheet));
  let modelsOpen = false;
  let search = "";
  let opened = null;  // {id, name, hasPng, stale, key, handle, plates, plate, error}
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
    parts.push(statusCard(v), ...v.notes.map((n) => el("p", { className: "pt-note" }, n)));
    parts.push(section("Слоты", v.slots.length ? v.slots.map(slotNode) : [el("p", { className: "sub" }, "Принтер не прислал слоты.")]));
    parts.push(section("Задания", v.jobs.length ? v.jobs.map((j) => jobNode(j, v)) : [el("p", { className: "sub" }, "Заданий нет.")]));
    parts.push(section("История", v.history.length ? v.history.map((h) => historyNode(h, v)) : [el("p", { className: "sub" }, "Печатей ещё не было.")]));
    if (v.truncated) parts.push(el("p", { className: "sub" }, "Старые задания не поместились."));
    parts.push(modelsSection(v));
    parts.push(el("button", { className: "pt-button", onclick: capabilities }, "Что умеет система ▸"));
    put(body, ...parts);
    drawSheet(v.confirm);
    syncViewer(v);
    drawActions(v);
    refreshAfterBuilds(v);
    if (opened?.error) drawViewer();  // its picture may have come
  }

  /* A finished build makes its model printable: ask for the catalog again, once per build. */
  function refreshAfterBuilds(v) {
    for (const [id, task] of Object.entries(v.tasks || {})) {
      const key = `${id}:${task.started_at}`;
      if (task.kind !== "build" || task.state !== "done" || refreshed.has(key)) continue;
      refreshed.add(key);
      if (modelsOpen) api.request("models", {});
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

  function modelsSection(v) {
    const open = el("button", { className: "pt-button", disabled: busy || Boolean(v.down),
      onclick: async () => { modelsOpen = true; await ask("models"); } }, "🧊 Модели");
    if (!modelsOpen || !v.models) return section("Модели", [open]);
    const words = search.trim().toLowerCase();
    const shown = v.models.filter((m) => !words || m.name.toLowerCase().includes(words) || (m.folder || "").toLowerCase().includes(words));
    return section("Модели", [open, searchInput, ...(shown.length ? shown.map((m) =>
      el("button", { className: "pt-model", disabled: busy, onclick: () => openModel(m.id, m.name, m.has_png) }, m.name,
        el("span", { className: "sub" }, ` ${m.badge}`)))
      : [el("p", { className: "sub" }, "Моделей нет.")])]);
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
    const answer = await ask("model", { id });
    if (answer?.error) {
      opened.error = answer.error;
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
        mine.handle = viewer.mount(canvas, model, { bed: v.bed || [256, 256], plate: mine.plate, onLost: () => {
          if (opened !== mine) return;
          mine.error = "Телефон выгрузил 3D, открой модель снова.";
          drawViewer();
        } });
        drawViewer();
      } catch (error) {
        if (opened !== mine) return;
        mine.error = error?.message === "expired" ? "Модель устарела, открой её снова." : "Не удалось прочитать модель.";
        drawViewer();
      }
    })();
  }

  function drawViewer(note) {
    viewerBox.hidden = !opened;
    if (!opened) return put(viewerBox);
    const plates = opened.plates.length > 1 ? el("div", { className: "pt-row" },
      ...[0, ...opened.plates].map((n) => el("button", { className: `pt-button${opened.plate === n ? " primary" : ""}`,
        onclick: () => { opened.plate = n; opened.handle?.setPlate(n); drawViewer(); } }, n ? `Стол ${n}` : "Все столы"))) : null;
    put(viewerBox,
      el("div", { className: "pt-row" }, el("div", { className: "pt-title" }, opened.name),
        el("button", { className: "pt-button", onclick: closeModel }, "Закрыть")),
      actionsBox,
      opened.error ? el("p", { className: "sub" }, opened.error) : null,
      opened.error && opened.hasPng ? el("button", { className: "pt-button", onclick: () => ask("modelpng", { id: opened.id }) }, "Показать картинку") : null,
      !opened.error && note && opened.canvas ? el("p", { className: "sub" }, note) : null,
      // until the canvas comes, a frame its size holds the place (and the scroll lands on it)
      !opened.error && !opened.canvas ? el("div", { className: "pt-canvas pt-loading" }, note || "Загружаю модель…") : null,
      opened.canvas && !opened.error ? opened.canvas : null,
      plates,
      opened.error && state?.files ? pngOf(view(state)) : null);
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
    const s = v.status;
    const line = [s.model, s.label, s.percent != null && s.state !== "IDLE" ? `${s.percent}%` : "",
      s.layer != null && s.layers ? `слой ${s.layer}/${s.layers}` : "", s.remaining ? `ещё ${minutes(s.remaining)}` : ""]
      .filter(Boolean).join(" · ");
    const actions = {
      snapshot: ["📷 Снимок", () => ask("camera")],
      pause: ["⏸ Пауза", () => ask("pause")],
      resume: ["▶️ Продолжить", () => ask("confirm", { message_id: v.resume.message_id, index: String(v.resume.index) })],
      stop: ["⏹ Стоп", () => ask("stop")],
    };
    return el("div", { className: "pt-card" },
      el("div", { className: "pt-title" }, line),
      v.camera ? picture(v.camera, "Снимок") : null,
      s.job ? el("div", { className: "sub" }, s.job) : null,
      ...s.hms.map((h) => el("div", { className: "pt-warn" }, `⚠ HMS ${h}`)),
      el("div", { className: "pt-row" }, ...v.buttons.map((b) =>
        el("button", { className: "pt-button", disabled: busy, onclick: actions[b][1] }, actions[b][0]))));
  }

  /* A picture the router put for this page: drawn from api.file once it is fetched (kept per key). */
  function picture(file, label, className = "pt-picture") {
    const time = new Date(file.at * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    const url = loaded.get(file.key);
    if (url === "expired") return el("p", { className: "sub" }, "Картинка устарела, обнови.");
    if (url === "failed") return el("p", { className: "sub" }, "Картинка не загрузилась.");
    if (!url) {
      if (!loading.has(file.key) && api.file) {
        loading.add(file.key);
        api.file(file.key).then((got) => loaded.set(file.key, got),
          (error) => loaded.set(file.key, error?.message === "expired" ? "expired" : "failed"))
          .finally(() => { loading.delete(file.key); draw(); });
      }
      return el("p", { className: "sub" }, "Загружаю картинку…");
    }
    return el("figure", { className }, el("img", { src: url, alt: label }),
      el("figcaption", { className: "sub" }, `${label}, ${time}`));
  }

  /* Let go of pictures the state no longer names (api.file keeps them until then). */
  function forgetGone(v) {
    const shown = new Set([v.camera?.key, ...Object.values(v.plates || {}).map((p) => p.key),
      ...Object.values(v.modelFiles || {}).map((f) => f.key)].filter(Boolean));
    for (const key of [...loaded.keys()]) {
      if (shown.has(key)) continue;
      loaded.delete(key);
      api.file?.release?.(key);
    }
  }

  function slotNode(s) {
    return el("div", { className: "pt-slot" },
      el("span", { className: "pt-swatch", style: s.color ? `background:${s.color}` : "" }),
      el("span", {}, `${s.label}: ${s.material}`), s.grams ? el("span", { className: "sub" }, `· ${s.grams}`) : null);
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
    return el("div", { className: "pt-card" }, el("div", { className: "pt-title" }, j.name),
      el("div", { className: "sub" }, `${j.statusLabel} · №${j.id}`),
      j.model_id ? null : el("div", { className: "sub" }, "3D-превью для этого задания нет"),
      j.status === "sliced" ? el("div", { className: "sub" }, j.onServer ? "печать без ПК" : "печать разбудит ПК") : null,
      j.model_id ? el("button", { className: "pt-button", disabled: busy || Boolean(v.down),
        onclick: () => openModel(j.model_id, j.name) }, "🧊 3D") : null, ...plates, ...flowOf(j, v));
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
.pt-canvas { width: 100%; height: 60vh; display: block; border-radius: 10px; border: 1px solid var(--separator);
  background: var(--bg); touch-action: none; box-sizing: border-box; }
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
