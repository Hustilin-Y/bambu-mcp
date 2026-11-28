// The Print tab's view logic (design 2026-11-28, 6.6). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { view } from "../../multiclaude/addon/relay-public/print.js";

const printer = { model: "P2S", stoppable_states: ["PAUSE", "PREPARE", "RUNNING"], ams_units: 4 };

function state(gcode, extra = {}) {
  return {
    snapshot: {
      status: { gcode_state: gcode, percent: 42, job_name: "bracket", layer: 3, total_layers: 9, remaining_min: 72, hms: [] },
      printer, slots: [], jobs: [], history: [], pending: [], notes: [], currency: { code: "UAH", symbol: "грн" },
      ...extra,
    },
    updated: 1, down: null,
  };
}

const control = (labels) => ({ message_id: "9", kind: "control", text: "t", labels, expires_at: null });

test("pause only while running", () => {
  assert.ok(view(state("RUNNING")).buttons.includes("pause"));
  assert.ok(!view(state("PAUSE")).buttons.includes("pause"));
  assert.ok(!view(state("IDLE")).buttons.includes("pause"));
});

test("resume needs a control pending", () => {
  assert.ok(!view(state("PAUSE")).buttons.includes("resume"));
  const v = view(state("PAUSE", { pending: [control(["▶️ Продолжить", "Остановить…"])] }));
  assert.ok(v.buttons.includes("resume"));
  assert.deepEqual(v.resume, { message_id: "9", index: 0 });
});

test("stop follows the profile's stoppable states", () => {
  assert.ok(view(state("PREPARE")).buttons.includes("stop"));
  assert.ok(!view(state("FINISH")).buttons.includes("stop"));
  const a1 = state("PREPARE");
  a1.snapshot.printer = { ...printer, stoppable_states: ["RUNNING"] };
  assert.ok(!view(a1).buttons.includes("stop"));
});

test("snapshot always offered while the service answers", () => {
  assert.ok(view(state("IDLE")).buttons.includes("snapshot"));
});

test("a1 state shows one external slot", () => {
  const s = state("IDLE", { slots: [{ slot: "external", tray_type: "PLA", color_rgba: "FFFFFFFF", spool: null }] });
  const v = view(s);
  assert.equal(v.slots.length, 1);
  assert.equal(v.slots[0].label, "Внешняя катушка");
});

test("start pending opens the sheet with its labels", () => {
  const pending = [{ message_id: "901", kind: "start", text: "🖨 Печатать?", labels: ["Стол чистый, печатать", "Отмена"], expires_at: 5 }];
  const v = view(state("IDLE", { pending }));
  assert.deepEqual(v.confirm, { message_id: "901", kind: "start", text: "🖨 Печатать?", labels: ["Стол чистый, печатать", "Отмена"] });
});

test("the newest start or stop pending wins, control never opens the sheet", () => {
  const pending = [
    { message_id: "902", kind: "stop", text: "stop?", labels: ["Да, остановить", "Отмена"], expires_at: 5 },
    { message_id: "901", kind: "start", text: "go?", labels: ["a", "b"], expires_at: 5 },
    control(["⏸ Пауза", "Остановить…"]),
  ];
  assert.equal(view(state("RUNNING", { pending })).confirm.message_id, "902");
  assert.equal(view(state("RUNNING", { pending: [control(["⏸ Пауза", "Остановить…"])] })).confirm, null);
});

test("down state shows the banner and keeps the data", () => {
  const s = state("RUNNING");
  s.down = "Сервис принтера не отвечает, данные на 12:00";
  const v = view(s);
  assert.equal(v.down, s.down);
  assert.equal(v.status.state, "RUNNING");
  assert.deepEqual(v.buttons, []);
});

test("no state yet", () => {
  const v = view(null);
  assert.equal(v.loading, true);
  assert.deepEqual(v.buttons, []);
});

test("jobs list their plates and notes show", () => {
  const s = state("IDLE", {
    jobs: [{ id: 7, name: "bracket", kind: "kit", status: "sliced", plates: [{ index: 1, minutes: 60, grams: 12.5, cost: 9.1 }, { index: 2, minutes: 5, grams: 1, cost: null }] }],
    notes: [{ at: 1, text: "Печать не подготовлена: принтер занят" }],
  });
  const v = view(s);
  assert.deepEqual(v.jobs[0].plates.map((p) => p.index), [1, 2]);
  assert.equal(v.notes[0], "Печать не подготовлена: принтер занят");
});

// A DOM stand-in: enough for mount() to draw, so runtime errors in drawing show here.
function fakeApi() {
  const node = (tag, props = {}, ...children) => {
    const n = { tag, props, children: [], hidden: props.hidden, append(...c) { this.children.push(...c.flat().filter(Boolean)); },
      replaceChildren(...c) { this.children = c.flat().filter(Boolean); } };
    n.append(...children);
    return n;
  };
  const api = { el: node, listeners: [], requests: [], toasts: [],
    onState(fn) { this.listeners.push(fn); },
    async request(action, values) { this.requests.push([action, values]); return { text: "ok" }; },
    toast(t) { this.toasts.push(t); } };
  const root = node("div");
  return { api, root };
}

function find(n, pred, out = []) {
  if (n && typeof n === "object") {
    if (pred(n)) out.push(n);
    for (const c of n.children || []) find(c, pred, out);
  }
  return out;
}

test("mount draws every state without throwing, and buttons send strings", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const pending = [{ message_id: "901", kind: "start", text: "go?", labels: ["Стол чистый, печатать", "Отмена"], expires_at: 5 },
    control(["▶️ Продолжить", "Остановить…"])];
  const s = state("PAUSE", { pending, jobs: [{ id: 7, name: "b", status: "sliced", plates: [{ index: 1, minutes: 5, grams: 1, cost: 2 }] }],
    slots: [{ slot: 1, tray_type: "PLA", color_rgba: "FF0000FF", spool: { material: "PLA", color_hex: "#FF0000", remaining_g: 640 } }] });
  for (const next of [null, state("IDLE"), s, { ...s, down: "x" }]) api.listeners[0](next);
  api.listeners[0](s);
  const buttons = find(root, (n) => n.tag === "button");
  const go = buttons.find((b) => b.children.includes("Стол чистый, печатать"));
  await go.props.onclick();
  const resume = buttons.find((b) => b.children.includes("▶️ Продолжить"));
  await resume.props.onclick();
  assert.deepEqual(api.requests, [["confirm", { message_id: "901", index: "0" }], ["confirm", { message_id: "9", index: "0" }]]);
  for (const [, values] of api.requests) for (const v of Object.values(values)) assert.equal(typeof v, "string");
});

// -- phase 2: pictures -------------------------------------------------------------------

test("view lists the pictures the state names", () => {
  const s = state("IDLE");
  s.files = [{ name: "camera", key: "k1", at: 100 }, { name: "plate:7:1", key: "k2", at: 90 }];
  const v = view(s);
  assert.deepEqual(v.camera, { key: "k1", at: 100 });
  assert.deepEqual(v.plates["7:1"], { key: "k2", at: 90 });
  assert.equal(view(state("IDLE")).camera, null);
});

test("the camera button asks for a picture in the tab, a plate row asks for its plate", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE", { jobs: [{ id: 7, name: "b", status: "sliced", plates: [{ index: 1, minutes: 5, grams: 1, cost: 2, picture: true }] }] }));
  const buttons = find(root, (n) => n.tag === "button");
  await buttons.find((b) => b.children.includes("📷 Снимок")).props.onclick();
  await buttons.find((b) => b.children.includes("🖼 Стол")).props.onclick();
  assert.deepEqual(api.requests, [["camera", {}], ["plate", { job_id: "7", plate: "1" }]]);
});

test("a picture shows from api.file, an expired one says so", async () => {
  const { api, root } = fakeApi();
  api.file = async (key) => { if (key === "old") throw new Error("expired"); return `blob:${key}`; };
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const s = state("IDLE");
  s.files = [{ name: "camera", key: "k1", at: 100 }];
  api.listeners[0](s);
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(find(root, (n) => n.tag === "img" && n.props.src === "blob:k1").length === 1);
  s.files = [{ name: "camera", key: "old", at: 200 }];
  api.listeners[0]({ ...s });
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(find(root, (n) => n.children?.includes?.("Картинка устарела, обнови.")).length === 1);
});


test("the plate button shows only where the service kept a picture", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE", { jobs: [{ id: 7, name: "b", status: "sliced", plates: [
    { index: 1, minutes: 5, grams: 1, cost: 2, picture: true }, { index: 2, minutes: 5, grams: 1, cost: 2, picture: false }] }] }));
  assert.equal(find(root, (n) => n.tag === "button" && n.children.includes("🖼 Стол")).length, 1);
});

test("a picture the state no longer names is released", async () => {
  const { api, root } = fakeApi();
  const released = [];
  api.file = Object.assign(async (key) => `blob:${key}`, { release: (key) => released.push(key) });
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const s = state("IDLE");
  s.files = [{ name: "camera", key: "k1", at: 100 }];
  api.listeners[0](s);
  await new Promise((r) => setTimeout(r, 0));
  api.listeners[0]({ ...s, files: [{ name: "camera", key: "k2", at: 200 }] });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(released, ["k1"]);
});

// -- phase 3: 3D models -------------------------------------------------------------------

const MODELS = [
  { id: "s-0000000000000001", name: "lamp", folder: "parts/lamp", source: "server", built_at: 100, has_png: true, synced_at: null },
  { id: "p-00000000000000aa", name: "hook", folder: "parts/hook", source: "pc", built_at: 90, has_png: false, synced_at: 1764320400 },
  { id: "j-7", name: "bracket", folder: null, source: "job", built_at: 80, has_png: false, synced_at: null },
];

test("view lists the models with where they come from", () => {
  const s = state("IDLE");
  s.models = MODELS;
  const v = view(s);
  assert.deepEqual(v.models.map((m) => m.badge.split(",")[0]), ["сервер", "с ПК", "задание"]);
  assert.match(v.models[1].badge, /^с ПК, синхронизировано \d\d:\d\d$/);
  assert.equal(view(state("IDLE")).models, null);
});

test("the models list asks for the catalog and a model, a job's 3D button asks for its model", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const s = state("IDLE", { jobs: [{ id: 7, name: "bracket", status: "sliced", model_id: "j-7", plates: [] }] });
  api.listeners[0](s);
  await find(root, (n) => n.tag === "button" && n.children.includes("🧊 Модели"))[0].props.onclick();
  api.listeners[0]({ ...s, models: MODELS });
  await find(root, (n) => n.tag === "button" && n.children.includes("hook"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes("🧊 3D"))[0].props.onclick();
  assert.deepEqual(api.requests, [["models", {}], ["model", { id: "p-00000000000000aa" }], ["model", { id: "j-7" }]]);
});

test("an opened model is drawn by the viewer, with a plate switch for a kit", async () => {
  const { api, root } = fakeApi();
  api.file = async (key) => `blob:${key}`;
  const mod = await import("../../multiclaude/addon/relay-public/print.js");
  const mounted = [];
  mod.setViewerHooks({
    bytes: async (url) => new TextEncoder().encode(url).buffer,
    module: async () => ({
      parse: () => ({ plates: [1, 2], bbox: [0, 0, 0, 1, 1, 1], groups: [] }),
      mount: (canvas, model) => { mounted.push(model); return { setPlate: (n) => mounted.push(n), destroy() {} }; },
    }),
  });
  mod.mount(root, api);
  const s = state("IDLE");
  s.models = MODELS;
  api.listeners[0](s);
  await find(root, (n) => n.tag === "button" && n.children.includes("🧊 Модели"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
  assert.equal(mounted.length, 1);
  const plate2 = find(root, (n) => n.tag === "button" && n.children.includes("Стол 2"));
  assert.equal(plate2.length, 1);
  plate2[0].props.onclick();
  assert.deepEqual(mounted.slice(1), [2]);
});

test("a preview that won't read says so", async () => {
  const { api, root } = fakeApi();
  api.file = async (key) => `blob:${key}`;
  const mod = await import("../../multiclaude/addon/relay-public/print.js");
  mod.setViewerHooks({ bytes: async () => new ArrayBuffer(4), module: async () => ({ parse: () => { throw new Error("bad"); }, mount() {} }) });
  mod.mount(root, api);
  const s = state("IDLE");
  s.models = MODELS;
  api.listeners[0](s);
  await find(root, (n) => n.tag === "button" && n.children.includes("🧊 Модели"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
  assert.equal(find(root, (n) => n.children?.includes?.("Не удалось прочитать модель.")).length, 1);
});

// -- review fixes (phase 3) -------------------------------------------------------------

async function openWith(api, root, mod, s, name) {
  await find(root, (n) => n.tag === "button" && n.children.includes("🧊 Модели"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes(name))[0].props.onclick();
}
const ticks = async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0)); };

test("a model that won't read offers its picture, and the picture shows", async () => {
  const { api, root } = fakeApi();
  api.file = Object.assign(async (key) => `blob:${key}`, { release() {} });
  const mod = await import("../../multiclaude/addon/relay-public/print.js");
  mod.setViewerHooks({ bytes: async () => new ArrayBuffer(4), module: async () => ({ parse: () => { throw new Error("bad"); }, mount() {} }) });
  mod.mount(root, api);
  const s = { ...state("IDLE"), models: MODELS };
  api.listeners[0](s);
  await openWith(api, root, mod, s, "lamp");
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  await ticks();
  await find(root, (n) => n.tag === "button" && n.children.includes("Показать картинку"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "modelpng:s-0000000000000001", key: "kp", at: 2 }, { name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  await ticks();
  assert.equal(find(root, (n) => n.tag === "img" && n.props.src === "blob:kp").length, 1);
});

test("a job model has no picture to offer", async () => {
  const { api, root } = fakeApi();
  api.file = async (key) => `blob:${key}`;
  const mod = await import("../../multiclaude/addon/relay-public/print.js");
  mod.setViewerHooks({ bytes: async () => new ArrayBuffer(4), module: async () => ({ parse: () => { throw new Error("bad"); }, mount() {} }) });
  mod.mount(root, api);
  const s = { ...state("IDLE"), models: MODELS };
  api.listeners[0](s);
  await openWith(api, root, mod, s, "bracket");
  api.listeners[0]({ ...s, files: [{ name: "model:j-7", key: "k1", at: 1 }] });
  await ticks();
  assert.equal(find(root, (n) => n.tag === "button" && n.children.includes("Показать картинку")).length, 0);
});

test("reopening a model waits for its new file and lets the old viewer go", async () => {
  const { api, root } = fakeApi();
  api.file = Object.assign(async (key) => `blob:${key}`, { release() {} });
  const mod = await import("../../multiclaude/addon/relay-public/print.js");
  const events = [];
  mod.setViewerHooks({ bytes: async (url) => new TextEncoder().encode(url).buffer,
    module: async () => ({ parse: (b) => ({ plates: [], key: new TextDecoder().decode(b) }),
      mount: (c, model) => { events.push(`mount ${model.key}`); return { setPlate() {}, destroy: () => events.push(`destroy ${model.key}`) }; } }) });
  mod.mount(root, api);
  const s = { ...state("IDLE"), models: MODELS };
  api.listeners[0](s);
  await openWith(api, root, mod, s, "lamp");
  const first = { ...s, files: [{ name: "model:s-0000000000000001", key: "k1", at: 1 }] };
  api.listeners[0](first);
  await ticks();
  await openWith(api, root, mod, first, "lamp");  // again, the old file still in the state
  await ticks();
  assert.deepEqual(events, ["mount blob:k1", "destroy blob:k1"]);
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k2", at: 2 }] });
  await ticks();
  assert.deepEqual(events, ["mount blob:k1", "destroy blob:k1", "mount blob:k2"]);
});

test("the search field stays the same field while typing and polling", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const s = { ...state("IDLE"), models: MODELS };
  api.listeners[0](s);
  await find(root, (n) => n.tag === "button" && n.children.includes("🧊 Модели"))[0].props.onclick();
  const before = find(root, (n) => n.tag === "input")[0];
  api.listeners[0]({ ...s, updated: 2 });
  assert.equal(find(root, (n) => n.tag === "input")[0], before);
});
