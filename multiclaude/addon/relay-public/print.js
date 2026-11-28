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

/* What the tab shows for a state, without the DOM: the tests check this. */
export function view(state) {
  const snap = state?.snapshot;
  const pictures = { ...picturesOf(state?.files), models: modelsOf(state?.models) };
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
      material: s.spool?.material || s.tray_type || "пусто",
      grams: s.spool ? `${s.spool.remaining_g} г` : "",
    })),
    jobs: (snap.jobs || []).map((j) => ({ id: j.id, name: j.name, status: j.status, plates: j.plates || [], model_id: j.model_id || null })),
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
function modelsOf(models) {
  if (!Array.isArray(models)) return null;
  return models.map((m) => ({
    ...m,
    badge: m.source === "pc" && m.synced_at ? `с ПК, синхронизировано ${clock(m.synced_at)}` : SOURCES[m.source] || m.source,
  }));
}

function clock(seconds) {
  return new Date(seconds * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}

function colorOf(slot) {
  const hex = slot.spool?.color_hex || (slot.color_rgba ? `#${slot.color_rgba.slice(0, 6)}` : null);
  return hex && /^#[0-9a-fA-F]{6}$/.test(hex) ? hex : null;
}

function minutes(m) {
  if (m == null) return "";
  return m >= 60 ? `${Math.floor(m / 60)} ч ${m % 60} мин` : `${m} мин`;
}

export function mount(root, api) {
  const { el } = api;
  let state = null;
  let busy = false;
  const loaded = new Map();  // key -> blob URL, or "expired"
  const loading = new Set();
  const body = el("div", {});
  const viewerBox = el("div", { className: "pt-viewer", hidden: true });  // kept across draws: the canvas lives here
  const sheet = el("div", { className: "pt-sheet", hidden: true });
  root.append(style(el), body, viewerBox, sheet);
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
      body.replaceChildren(...parts, el("p", { className: "sub" }, "Загружаю…"));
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
    body.replaceChildren(...parts);
    drawSheet(v.confirm);
    syncViewer(v);
    if (opened?.error) drawViewer();  // its picture may have come
  }

  function modelsSection(v) {
    const open = el("button", { className: "pt-button", disabled: busy || Boolean(v.down),
      onclick: async () => { modelsOpen = true; await ask("models"); } }, "🧊 Модели");
    if (!modelsOpen || !v.models) return section("3D", [open]);
    const words = search.trim().toLowerCase();
    const shown = v.models.filter((m) => !words || m.name.toLowerCase().includes(words) || (m.folder || "").toLowerCase().includes(words));
    return section("3D", [open, searchInput, ...(shown.length ? shown.map((m) =>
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
    drawViewer();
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
        mine.error = null;
        mine.handle = viewer.mount(canvas, model, { bed: v.bed || [256, 256], onLost: () => {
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
    if (!opened) return viewerBox.replaceChildren();
    const plates = opened.plates.length > 1 ? el("div", { className: "pt-row" },
      ...[0, ...opened.plates].map((n) => el("button", { className: `pt-button${opened.plate === n ? " primary" : ""}`,
        onclick: () => { opened.plate = n; opened.handle?.setPlate(n); drawViewer(); } }, n ? `Стол ${n}` : "Все столы"))) : null;
    viewerBox.replaceChildren(
      el("div", { className: "pt-row" }, el("div", { className: "pt-title" }, opened.name),
        el("button", { className: "pt-button", onclick: closeModel }, "Закрыть")),
      opened.error ? el("p", { className: "sub" }, opened.error) : null,
      opened.error && opened.hasPng ? el("button", { className: "pt-button", onclick: () => ask("modelpng", { id: opened.id }) }, "Показать картинку") : null,
      !opened.error && note ? el("p", { className: "sub" }, note) : null,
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
  function picture(file, label) {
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
    return el("figure", { className: "pt-picture" }, el("img", { src: url, alt: label }),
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
      el("span", {}, `${s.label}: ${s.material}`), s.grams ? el("span", { className: "sub" }, ` ${s.grams}`) : null);
  }

  function jobNode(j, v) {
    const plates = j.plates.map((p) => el("div", { className: "pt-row" },
      el("span", { className: "sub" }, [`стол ${p.index}`, minutes(p.minutes), p.grams != null ? `${p.grams} г` : "",
        p.cost != null ? `${p.cost} ${v.symbol}` : ""].filter(Boolean).join(" · ")),
      ["sliced", "chosen"].includes(j.status) && v.buttons.length && !v.down
        ? el("button", { className: "pt-button", disabled: busy || v.status.state !== "IDLE" && v.status.state !== "FINISH",
          onclick: () => ask("prepare", { job_id: String(j.id), plate: String(p.index) }) }, "🖨 Печать")
        : null,
      p.picture ? el("button", { className: "pt-button", disabled: busy || Boolean(v.down),
        onclick: () => ask("plate", { job_id: String(j.id), plate: String(p.index) }) }, "🖼 Стол") : null,
      v.plates[`${j.id}:${p.index}`] ? picture(v.plates[`${j.id}:${p.index}`], `Стол ${p.index}`) : null));
    return el("div", { className: "pt-card" }, el("div", { className: "pt-title" }, `${j.name} (j${j.id})`),
      el("div", { className: "sub" }, j.status),
      j.model_id ? el("button", { className: "pt-button", disabled: busy || Boolean(v.down),
        onclick: () => openModel(j.model_id, j.name) }, "🧊 3D") : null, ...plates);
  }

  function historyNode(h, v) {
    return el("div", { className: "pt-hist" }, el("span", {}, h.name),
      el("span", { className: "sub" }, [h.outcome, h.grams != null ? `${Math.round(h.grams)} г` : "",
        h.cost != null ? `${h.cost} ${v.symbol}` : ""].filter(Boolean).join(" · ")));
  }

  function drawSheet(confirm) {
    sheet.hidden = !confirm;
    if (!confirm) return sheet.replaceChildren();
    sheet.replaceChildren(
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
    sheet.replaceChildren(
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
.pt-button { min-height: 40px; padding: 0 14px; border: 1px solid var(--separator); border-radius: 10px;
  background: transparent; color: var(--text); }
.pt-button.primary { background: var(--accent); color: var(--accent-text); border: 0; }
.pt-button:disabled { opacity: 0.45; }
.pt-section { margin: 12px 0; }
.pt-head { font-weight: 600; margin-bottom: 4px; }
.pt-slot, .pt-hist { display: flex; gap: 8px; align-items: baseline; padding: 4px 0; flex-wrap: wrap; }
.pt-swatch { width: 14px; height: 14px; border-radius: 4px; border: 1px solid var(--separator); display: inline-block; }
.pt-sheet { position: sticky; bottom: 0; margin-top: 12px; padding: 12px; border-radius: 14px; background: var(--card);
  box-shadow: 0 -2px 12px rgba(0, 0, 0, 0.25); }
.pt-confirm { white-space: pre-wrap; margin-bottom: 8px; }
.pt-picture { margin: 8px 0 0; }
.pt-viewer { margin: 12px 0; padding: 10px 12px; border-radius: 12px; background: var(--card); }
.pt-canvas { width: 100%; height: 60vh; display: block; border-radius: 10px; background: var(--chat-bg, var(--bg)); touch-action: none; }
.pt-search { width: 100%; min-height: 40px; margin: 8px 0; padding: 6px 10px; border: 1px solid var(--separator);
  border-radius: 10px; background: var(--card); color: var(--text); font: inherit; }
.pt-model { display: block; width: 100%; text-align: left; min-height: 40px; margin: 4px 0; padding: 6px 10px;
  border: 1px solid var(--separator); border-radius: 10px; background: transparent; color: var(--text); }
.pt-picture img { width: 100%; border-radius: 10px; display: block; }
`);
}
