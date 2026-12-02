// The legacy «Модели» grid (design 2026-11-28 15.7), what is left of legacy-print.js after print tab v2 step 4:
// «Принтер», the detail and the confirmation are the shell's (printer.test, detail.test, confirm.test).
// Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { mountLegacy, view } from "../../multiclaude/addon/relay-public/legacy-print.js";

/* The shell drives one legacy instance: mounted once, its segment switched with show(). */
let legacy = null;
let opened = [];
function mount(root, api, segment = "printer") {
  opened = [];
  legacy = mountLegacy(root, api, segment, { open: (kind, id) => opened.push([kind, id]) });
  return legacy;
}
const segment = (id) => legacy.show(id);

function state(extra = {}) {
  return { snapshot: { status: { gcode_state: "IDLE" }, jobs: [], slots: [], pending: [] }, updated: 1, down: null, ...extra };
}

function browserApi() {
  const node = (tag, props = {}, ...children) => {
    const n = { tag, props, children: [], hidden: props.hidden,
      append(...c) { this.children.push(...c.flat().map((x) => (x === null || x === undefined ? String(x) : x))); },
      replaceChildren(...c) { this.children = c.flat().map((x) => (x === null || x === undefined ? String(x) : x)); } };
    n.children = children.flat().filter((x) => x !== null && x !== undefined && x !== false);
    return n;
  };
  const released = [];
  const api = { el: node, listeners: [], requests: [], toasts: [], released,
    onState(fn) { this.listeners.push(fn); },
    async request(action, values) { this.requests.push([action, values]); return { text: "ok" }; },
    toast(t) { this.toasts.push(t); },
    file: Object.assign(async () => "blob:x", { release(key) { released.push(key); } }) };
  return { api, root: node("div") };
}

function find(n, pred, out = []) {
  if (n && typeof n === "object") {
    if (pred(n)) out.push(n);
    for (const c of n.children || []) find(c, pred, out);
  }
  return out;
}

const textNodes = (n, out = []) => {
  if (typeof n === "string") out.push(n);
  else if (n && typeof n === "object") for (const c of n.children || []) textNodes(c, out);
  return out;
};
const ticks = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); };
const buttonsNamed = (root, label) => find(root, (n) => n.tag === "button" && textNodes(n).includes(label));

const MODELS = [
  { id: "s-0000000000000001", name: "lamp", folder: "parts/lamp", source: "server", built_at: 100, has_png: true, synced_at: null },
  { id: "p-00000000000000aa", name: "hook", folder: "parts/hook", source: "pc", built_at: 90, has_png: false, synced_at: 1764320400 },
  { id: "j-7", name: "bracket", folder: null, source: "job", built_at: 80, has_png: false, synced_at: null },
];

const gridModels = (n, extra = {}) => Array.from({ length: n }, (_, i) => ({ id: `s-${(i + 1).toString(16).padStart(16, "0")}`,
  name: `m${i + 1}`, folder: `parts/m${i + 1}`, source: i % 2 ? "pc" : "server", built_at: 1000 - i, has_png: true, synced_at: null, ...extra }));

/* A stand-in IntersectionObserver: the test says which observed cells came on screen. */
function fakeObserver() {
  const made = [];
  class Observer {
    constructor(callback) { this.callback = callback; this.nodes = []; made.push(this); }
    observe(node) { this.nodes.push(node); }
    unobserve(node) { this.nodes = this.nodes.filter((n) => n !== node); }
    disconnect() { this.nodes = []; }
  }
  const show = (pred) => {
    const live = made.filter((o) => o.nodes.length);
    for (const o of live) o.callback(o.nodes.filter(pred).map((target) => ({ target, isIntersecting: true })), o);
  };
  return { Observer, made, show };
}

async function onModels(api, root, models) {
  mount(root, api);
  api.listeners[0](state());
  await segment("models");
  api.listeners[0](state({ models }));
}

const cells = (root) => find(root, (n) => /(^| )pt-cell( |$)/.test(n.props?.className || ""));
const thumbRequests = (api) => api.requests.filter(([a]) => a === "thumbs").map(([, v]) => v.names.split(","));
const skeletons = (root) => find(root, (n) => /pt-skeleton/.test(n.props?.className || ""));

test("view lists the models with where they come from", () => {
  const v = view(state({ models: MODELS }));
  assert.deepEqual(v.models.map((m) => m.badge.split(",")[0]), ["сервер", "с ПК", "задание"]);
  assert.match(v.models[1].badge, /^с ПК, синхронизировано \d\d:\d\d$/);
  assert.equal(view(state()).models, null);
  assert.equal(view(null).models, null);
});

test("a cell's tap asks the shell to open the model, legacy opens nothing of its own", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);
  await buttonsNamed(root, "hook")[0].props.onclick();
  assert.deepEqual(opened, [["model", "p-00000000000000aa"]]);
  assert.deepEqual(api.requests.filter(([a]) => a !== "thumbs"), [["models", {}]]);  // no model request: the shell's detail asks
});

test("another segment draws nothing and asks nothing, the models segment asks a fresh catalog each visit", async () => {
  const { api, root } = browserApi();
  mount(root, api, "printer");
  api.listeners[0](state({ models: MODELS }));
  await ticks();
  assert.deepEqual(api.requests, []);
  assert.deepEqual(textNodes(find(root, (n) => n.props?.className === "pt-root")[0]), []);
  await segment("models");
  assert.equal(cells(root).length, 3);
  await segment("spools");
  assert.equal(cells(root).length, 0);
  await segment("models");
  assert.equal(api.requests.filter(([a]) => a === "models").length, 2);
});

test("legacy starts on the segment it is given and draws no segment control", async () => {
  const { api, root } = browserApi();
  mount(root, api, "models");
  api.listeners[0](state({ models: MODELS }));
  await ticks();
  assert.ok(api.requests.some(([a]) => a === "models"));
  assert.equal(buttonsNamed(root, "hook").length, 1);
  assert.equal(find(root, (n) => n.tag === "button" && /(^| )pt-seg( |$)/.test(n.props?.className || "")).length, 0);
});

test("mount survives a state handed over at once, as the real api does with a cached state", () => {
  // The chat shell calls onState's listener inside onState when it already holds a state, so the
  // first draw runs in the middle of mount: helpers it calls must exist by then (no TDZ error).
  const { api, root } = browserApi();
  api.onState = function (fn) { this.listeners.push(fn); fn(state({ models: MODELS })); };
  assert.doesNotThrow(() => mount(root, api, "models"));
});

test("no state ever puts the text null on the page", async () => {
  const { api, root } = browserApi();
  mount(root, api, "models");
  for (const s of [null, state(), state({ models: MODELS }), { ...state({ models: MODELS }), down: "x" }]) {
    api.listeners[0](s);
    assert.ok(!textNodes(root).includes("null"));
    assert.ok(!textNodes(root).includes("undefined"));
  }
});

test("the search field stays the same field while typing and polling", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);
  const before = find(root, (n) => n.tag === "input")[0];
  api.listeners[0](state({ models: MODELS, updated: 2 }));
  assert.equal(find(root, (n) => n.tag === "input")[0], before);
});

test("the models page is a grid of cells in catalog order, filtered by source and search", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);
  assert.deepEqual(cells(root).map((c) => textNodes(c).find((t) => ["lamp", "hook", "bracket"].includes(t))), ["lamp", "hook", "bracket"]);
  assert.deepEqual(cells(root).map((c) => textNodes(c).at(-1)), ["сервер", "с ПК", "задание"]);  // short, the sync time lives in the model's view
  const chip = (label) => find(root, (n) => n.tag === "button" && /pt-filter/.test(n.props?.className || "") && n.children.includes(label))[0];
  chip("ПК").props.onclick();
  assert.deepEqual(cells(root).map((c) => textNodes(c).includes("hook")), [true]);
  chip("Сервер").props.onclick();
  assert.equal(cells(root).length, 1);
  chip("Все").props.onclick();
  assert.equal(cells(root).length, 3);
});

test("a cell on screen asks its picture once, at most 12 a request, cells off screen ask nothing", async () => {
  const { Observer, show } = fakeObserver();
  globalThis.IntersectionObserver = Observer;
  try {
    const { api, root } = browserApi();
    const models = gridModels(30);
    await onModels(api, root, models);
    assert.deepEqual(thumbRequests(api), []);  // nothing seen yet
    show((n) => textNodes(n).some((t) => /^m([1-9]|1[0-9]|2[0-5])$/.test(t)));  // 25 cells on screen
    await new Promise((r) => setTimeout(r, 0));
    const asked = thumbRequests(api);
    assert.deepEqual(asked.map((names) => names.length), [12, 12, 1]);
    assert.equal(new Set(asked.flat()).size, 25);
    assert.ok(!asked.flat().includes(`model:${models[29].id}`));
    show(() => true);
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(new Set(thumbRequests(api).flat()).size, 30);  // the rest, each once
    assert.equal(thumbRequests(api).flat().length, 30);
  } finally {
    delete globalThis.IntersectionObserver;
  }
});

test("without IntersectionObserver the first 12 pictures are asked, and a picture shows in its cell", async () => {
  const { api, root } = browserApi();
  const models = gridModels(20);
  await onModels(api, root, models);
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(thumbRequests(api).map((n) => n.length), [12]);
  api.listeners[0](state({ models, thumbs: { [`model:${models[0].id}`]: { key: "M".repeat(32), at: 1 } } }));
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(find(cells(root)[0], (n) => n.tag === "img").length, 1);
  assert.equal(find(cells(root)[1], (n) => n.tag === "img").length, 0);
});

test("a thumbnail the state drops is released, the shell's pictures never are", async () => {
  const { api, root } = browserApi();
  const models = gridModels(2);
  const thumbs = { [`model:${models[0].id}`]: { key: "M".repeat(32), at: 1 }, "plate:7:1": { key: "P".repeat(32), at: 1 } };
  await onModels(api, root, models);
  api.listeners[0](state({ models, thumbs, files: [{ name: "camera", key: "C".repeat(32), at: 1 }] }));
  await ticks();
  api.listeners[0](state({ models }));
  assert.deepEqual(api.released, ["M".repeat(32)]);
});

test("a model without a picture or from a job asks none", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);  // lamp has one, hook and bracket do not
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(thumbRequests(api), [["model:s-0000000000000001"]]);
});

test("the catalog loads behind skeleton cells", async () => {
  const { api, root } = browserApi();
  mount(root, api);
  api.listeners[0](null);
  assert.equal(skeletons(root).length, 0);  // «Принтер» is the shell's: legacy draws nothing there
  await segment("models");
  assert.equal(skeletons(root).length, 6);
  for (const s of skeletons(root)) assert.equal(s.props["aria-hidden"], "true");
});

test("a catalog that won't load says why and retries", async () => {
  const { api, root } = browserApi();
  mount(root, api);
  api.request = async function (action, values) { this.requests.push([action, values]); return { error: "Сервис принтера не отвечает." }; };
  api.listeners[0](state());
  await segment("models");
  assert.ok(textNodes(root).includes("Сервис принтера не отвечает."));
  assert.equal(skeletons(root).length, 0);
  api.request = async function (action, values) { this.requests.push([action, values]); return { text: "ok" }; };
  await buttonsNamed(root, "Повторить")[0].props.onclick();
  assert.equal(api.requests.filter(([a]) => a === "models").length, 2);
  assert.equal(skeletons(root).length, 6);
});

test("icons are CSS masks, hidden from screen readers", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);
  const css = find(root, (n) => n.tag === "style")[0].children.join("");
  for (const name of ["server", "pc", "job", "cube"]) {
    const rule = css.split("\n").find((line) => line.startsWith(`.pt-i-${name} {`)) || "";
    assert.ok(rule.includes("mask:") && rule.includes('url("data:image/svg+xml,'), name);
  }
  const icons = find(root, (n) => /(^| )pt-icon( |$)/.test(n.props?.className || ""));
  assert.ok(icons.length >= 3);
  for (const i of icons) assert.equal(i.props["aria-hidden"], "true");
  assert.ok(find(cells(root)[1], (n) => /pt-i-pc/.test(n.props?.className || "")).length);
});

test("a catalog request that throws, or a late older answer, never leaves the page stuck", async () => {
  const { api, root } = browserApi();
  mount(root, api);
  api.request = async function (action, values) { this.requests.push([action, values]); throw new Error("offline"); };
  api.listeners[0](state());
  await segment("models");
  assert.ok(textNodes(root).some((t) => /^Не отправилось/.test(t)));
  assert.equal(buttonsNamed(root, "Повторить").length, 1);
  let releaseOld;
  api.request = function (action, values) {
    this.requests.push([action, values]);
    return this.requests.length === 2 ? new Promise((r) => { releaseOld = () => r({ error: "старая ошибка" }); }) : Promise.resolve({ text: "ok" });
  };
  const older = buttonsNamed(root, "Повторить")[0].props.onclick();  // slow, will fail
  await segment("models");
  api.listeners[0](state({ models: MODELS }));
  releaseOld();
  await older;
  assert.ok(!textNodes(root).includes("старая ошибка"));
  assert.equal(cells(root).length, 3);
});

test("typing in the search keeps focus through redraws", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);
  const input = find(root, (n) => n.tag === "input")[0];
  const parentOf = (target) => find(root, (n) => (n.children || []).includes(target))[0];
  const body = parentOf(parentOf(input));  // the redrawn body: a put there detaches the field, as a browser blurs it
  const put = body.replaceChildren.bind(body);
  body.replaceChildren = (...c) => { globalThis.document.activeElement = null; put(...c); };
  let focused = 0;
  input.focus = () => { focused++; globalThis.document.activeElement = input; };
  input.setSelectionRange = () => {};
  input.value = "la";
  globalThis.document = { activeElement: input };
  try {
    api.listeners[0](state({ models: MODELS }));  // a picture batch arrives mid-typing
    assert.equal(focused, 1);
    assert.equal(globalThis.document.activeElement, input);
    globalThis.document.activeElement = null;  // not typing: focus is not taken
    api.listeners[0](state({ models: MODELS }));
    assert.equal(focused, 1);
  } finally {
    delete globalThis.document;
  }
});

test("source filter chips are 44 px targets and a failed thumbs request can be asked again", async () => {
  const { api, root } = browserApi();
  mount(root, api);
  const css = find(root, (n) => n.tag === "style")[0].children.join("");
  assert.match(css, /\.pt-filter \{[^}]*min-height: 44px/);
  assert.match(css, /\.pt-root\s*\{[^}]*background:\s*var\(--bg\)/);
  assert.match(css, /\.addon-tab:has\(> \.bambu-tab\)[^{]*\{[^}]*background:\s*var\(--bg\)/);  // one background inside the v2 shell
  const { api: api2, root: root2 } = browserApi();
  let fail = true;
  api2.request = async function (action, values) {
    this.requests.push([action, values]);
    if (action === "thumbs" && fail) throw new Error("offline");
    return { text: "ok" };
  };
  await onModels(api2, root2, MODELS);
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  fail = false;
  api2.listeners[0](state({ models: MODELS }));
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(api2.requests.filter(([a]) => a === "thumbs").length, 2);
});
