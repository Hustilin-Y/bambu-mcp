/*
 * The Print tab's «Модели» grid (bambu add-in), the owner's only. Served publicly by the relay, so nothing
 * private is in here: the state comes through the chat's signed feed (api.onState), and every request is an
 * api.request the router checks like any message.
 * Since print tab v2 the built print.js (multiclaude/addon/tab) loads this file at runtime and calls mountLegacy.
 * Step 4 moved «Принтер», the job and model detail, the 3D viewer and the start or stop confirmation into the
 * shell: what is left here is the catalog grid, and a cell's tap asks the shell to open the model (open).
 */

const SOURCES = { server: "сервер", pc: "с ПК", job: "задание" };

/* What the grid shows for a state, without the DOM: the tests check this. models null: not asked yet. */
export function view(state) {
  return {
    down: state?.down || null,
    models: modelsOf(state?.models),
    thumbs: state?.thumbs || {},
  };
}

/* The 3D catalog as the router last listed it, each with where it comes from. */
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

/* A small icon set (design 15.7): inline SVG as CSS masks, so no markup is ever injected. */
const ICONS = {
  server: "<rect x='4' y='4' width='16' height='6' rx='1'/><rect x='4' y='14' width='16' height='6' rx='1'/><path d='M8 7h.01M8 17h.01'/>",
  pc: "<rect x='3' y='4' width='18' height='12' rx='1'/><path d='M8 20h8M12 16v4'/>",
  job: "<path d='M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01'/>",
  cube: "<path d='M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10'/>",
};
const ICON_CSS = Object.entries(ICONS).map(([name, body]) => {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${body}</svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  return `.pt-i-${name} { -webkit-mask: ${url} center / contain no-repeat; mask: ${url} center / contain no-repeat; }`;
}).join("\n");

/* replaceChildren and append turn null into the text "null": only real children go in. */
function put(node, ...children) {
  node.replaceChildren(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
}

/* The «Модели» grid inside the Preact shell (print tab v2, design 4): one instance, mounted once. The shell
 * draws the segment control and switches it with show(segment): any other segment draws nothing here. A cell's
 * tap calls open("model", id), the shell's detail. */
export function mountLegacy(root, api, segment = "models", { open } = {}) {
  const { el } = api;
  let state = null;
  const loaded = new Map();  // key -> blob URL, "expired" or "failed": model thumbnails only
  const loading = new Set();
  const body = el("div", {});
  root.append(style(el), el("div", { className: "pt-root" }, body));
  let page = segment;
  const thumbsAsked = new Set();
  let search = "";
  let sourceFilter = "all";  // the grid's filter: all, server, pc
  let modelsError = null;  // the last catalog request's error, shown with a retry
  let modelsAsked = 0;
  let cellObserver = null;
  const thumbQueue = new Set();
  let thumbFlush = null;
  // Kept across draws, so typing isn't cut off by a redraw (polling, a toast).
  const searchInput = el("input", { type: "search", className: "pt-search", placeholder: "Поиск модели" });
  searchInput.addEventListener?.("input", () => { search = searchInput.value; draw(); });
  api.onState((next) => {
    state = next;
    draw();
  });

  /* The shell's segment switch. */
  function show(id) {
    if (id !== "models") cellObserver?.disconnect();
    page = id;
    draw();
    return id === "models" ? askModels() : Promise.resolve();
  }

  /* A redraw re-attaches the kept search field, and a browser blurs a re-attached field: the one being typed in
   * gets its focus and caret back, so the keyboard stays up. */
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
    if (page !== "models") return put(body);  // the shell's own segment is shown
    put(body, v.down ? el("p", { className: "pt-banner" }, v.down) : null, modelsList(v));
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
    return el("button", { className: "pt-cell", onclick: () => open?.("model", m.id) },
      thumb ? picture(thumb, m.name) : el("div", { className: "pt-cell-pic pt-placeholder pt-cell-empty" }, icon("cube")),
      el("span", { className: "pt-cell-name" }, m.name),
      el("span", { className: "sub pt-cell-src" }, ICONS[m.source] ? icon(m.source) : null, SOURCES[m.source] || m.source));
  }

  function icon(name) {
    return el("span", { className: `pt-icon pt-i-${name}`, "aria-hidden": "true" });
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

  /* A cell's picture: drawn from api.file once it is fetched (kept per key), a placeholder until then. */
  function picture(file, label) {
    const url = loaded.get(file.key);
    if (!url || url === "expired" || url === "failed") {
      if (!url) load(file);
      return el("div", { className: "pt-cell-pic pt-placeholder" });
    }
    return el("figure", { className: "pt-cell-pic" }, el("img", { src: url, alt: label }));
  }

  function load(file) {
    if (loading.has(file.key) || !api.file) return;
    loading.add(file.key);
    api.file(file.key).then((got) => loaded.set(file.key, got),
      (error) => loaded.set(file.key, error?.message === "expired" ? "expired" : "failed"))
      .finally(() => { loading.delete(file.key); draw(); });
  }

  /* Let go of the thumbnails the state no longer names. The shell's pictures are its own: never released here. */
  function forgetGone(v) {
    const shown = new Set(Object.entries(v.thumbs).filter(([name]) => name.startsWith("model:")).map(([, t]) => t.key));
    for (const key of [...loaded.keys()]) {
      if (shown.has(key)) continue;
      loaded.delete(key);
      api.file?.release?.(key);
    }
  }

  show(segment);  // the first draw, once every binding above is set
  return { show };
}

function style(el) {
  return el("style", {}, `
.pt-banner { margin: 8px 0; padding: 8px 12px; border-radius: 10px; background: var(--warn); color: #000; }
.pt-warn { color: var(--warn); }
/* the whole tab on the page colour, legacy alone or inside the v2 shell (.bambu-tab): one background, no band */
.addon-tab:has(> .pt-root), .addon-tab:has(> .bambu-tab) { background: var(--bg); }
.pt-root { background: var(--bg); min-height: 100%; }
.pt-button { min-height: 44px; padding: 0 14px; border: 1px solid var(--separator); border-radius: 10px;
  background: transparent; color: var(--text); }
.pt-section { margin: 12px 0; }
.pt-strip { display: flex; flex-wrap: wrap; gap: 6px; }
.pt-placeholder { background: var(--bg); box-shadow: inset 0 0 0 1px var(--separator); }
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
.pt-filter-on { background: var(--accent); color: var(--accent-text); border-color: transparent; }
.pt-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.pt-cell { display: flex; flex-direction: column; gap: 4px; min-height: 44px; padding: 6px; border: 0; border-radius: 12px;
  background: var(--card); color: var(--text); font: inherit; text-align: left; }
.pt-cell-pic { width: 100%; aspect-ratio: 1 / 1; margin: 0; border-radius: 8px; overflow: hidden; }
.pt-cell-pic img { width: 100%; height: 100%; object-fit: cover; display: block; }
.pt-cell-name { font-weight: 600; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow-wrap: anywhere; }
.pt-cell-src { font-size: 12px; }`);
}
