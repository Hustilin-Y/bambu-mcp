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
  const pending = [{ message_id: "901", kind: "start", text: "Печатать?", labels: ["Стол чистый, печатать", "Отмена"], expires_at: 5 }];
  const v = view(state("IDLE", { pending }));
  assert.deepEqual(v.confirm, { message_id: "901", kind: "start", text: "Печатать?", labels: ["Стол чистый, печатать", "Отмена"],
    checklist: null });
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
    const n = { tag, props, children: [], hidden: props.hidden, remove() { this.removed = true; },
      append(...c) { this.children.push(...c.flat().filter(Boolean)); },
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
  const resume = buttons.find((b) => b.children.includes("Продолжить"));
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
  await find(root, (n) => n.tag === "button" && n.children.includes("Снимок"))[0].props.onclick();
  expandAll(root);  // the job's detail holds its plate's preview button
  await find(root, (n) => n.tag === "button" && String(n.props["aria-label"] || "").startsWith("Превью слайсера, стол"))[0].props.onclick();
  assert.deepEqual(api.requests.filter(([a]) => a !== "thumbs"), [["camera", {}], ["plate", { job_id: "7", plate: "1" }]]);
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
    expandAll(root);
  assert.equal(find(root, (n) => n.tag === "button" && String(n.props["aria-label"] || "").startsWith("Превью слайсера, стол")).length, 1);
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
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  api.listeners[0]({ ...s, models: MODELS });
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("hook"))[0].props.onclick();
  goBack(root);
  find(root, (n) => n.tag === "button" && n.children.includes("Принтер") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();  // the job's detail: its 3D on top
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
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
  assert.equal(mounted.length, 1);
  const plate2 = find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 2"));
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
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0));
  assert.equal(find(root, (n) => n.children?.includes?.("Не удалось прочитать модель.")).length, 1);
});

// -- review fixes (phase 3) -------------------------------------------------------------

/* Leave a detail view with the tab's own «‹ Назад» (no api.back in the fake). */
function goBack(root) {
  const back = find(root, (n) => n.tag === "button" && n.children.includes("‹ Назад"));
  if (back.length) back[0].props.onclick();
}

async function openWith(api, root, mod, s, name) {
  goBack(root);
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes(name))[0].props.onclick();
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
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  const before = find(root, (n) => n.tag === "input")[0];
  api.listeners[0]({ ...s, updated: 2 });
  assert.equal(find(root, (n) => n.tag === "input")[0], before);
});

// -- phase 4: from a model to a print (design 14.7) --------------------------------------------

const PC = "p-00000000000000aa";
const SRV = "s-0000000000000001";
const FLOW_MODELS = [
  { id: SRV, name: "lamp", folder: "parts/lamp", source: "server", built_at: 100, has_png: false, synced_at: null, printable: false },
  { id: PC, name: "hook", folder: "parts/hook", source: "pc", built_at: 90, has_png: false, synced_at: 1764320400, printable: false },
  { id: "p-00000000000000bb", name: "clip", folder: "parts/clip", source: "pc", built_at: 80, has_png: false, synced_at: 1, printable: true },
];
const GOALS = [{ key: "balanced", label: "Обычно" }, { key: "speed", label: "Быстро" }];
const FLOW_SLOTS = [
  { slot: 1, tray_type: "PLA", color_rgba: "FFFFFFFF", spool: { material: "PLA", color_hex: "#FFFFFF", remaining_g: 640 } },
  { slot: "external", tray_type: "PETG", color_rgba: null, spool: null },
];

function flowState(extra = {}, models = FLOW_MODELS) {
  const s = state("IDLE", { goals: GOALS, slots: FLOW_SLOTS, tasks: {}, ...extra });
  s.models = models;
  return s;
}

test("view says what a model needs before it prints", () => {
  const v = view(flowState({ tasks: { [PC]: { kind: "build", state: "running", elapsed_s: 42 } } }));
  const byId = Object.fromEntries(v.models.map((m) => [m.id, m]));
  assert.equal(byId[SRV].next, "assistant");
  assert.equal(byId[PC].next, "build");
  assert.deepEqual(byId[PC].task, { kind: "build", state: "running", elapsed_s: 42 });
  assert.equal(byId["p-00000000000000bb"].next, "job");
  assert.deepEqual(v.slotChoices.map((c) => c.value), ["1", "0"]);
  assert.deepEqual(v.goals, GOALS);
});

test("view gives a job its choices, progress and variants", () => {
  const jobs = [
    { id: 3, name: "clip", kind: "part", status: "new", plates: [], slot: 1, goal: "speed", progress: null, variants: null, on_server: false },
    { id: 4, name: "hook", kind: "part", status: "slicing", plates: [], slot: null, goal: null,
      progress: { done: 2, total: 6, variants: [{ n: 1, ok: true, minutes: 70, grams: 18, cost: 9 }] }, variants: null, on_server: false },
    { id: 5, name: "lamp", kind: "kit", status: "sliced", plates: [{ index: 1, minutes: 5, grams: 1, cost: 2 }], slot: null, goal: null,
      progress: null, variants: [{ n: 1, ok: true, minutes: 70, grams: 18, cost: 9, chosen: true }, { n: 2, ok: false, chosen: false }], on_server: true },
  ];
  const v = view(flowState({ jobs }));
  assert.deepEqual(v.jobs.map((j) => [j.id, j.canSlice, j.canEvaluate]), [[3, true, true], [4, false, false], [5, true, false]]);
  assert.equal(v.jobs[1].progress.done, 2);
  assert.equal(v.jobs[2].onServer, true);
  assert.equal(v.jobs[2].variants.length, 2);
});

test("an opened PC model offers a build, a printable one a job", async () => {
  const { api, root } = fakeApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks({ bytes: async () => new ArrayBuffer(0), module: async () => ({ parse() { throw new Error("x"); }, mount() {} }) });
  mount(root, api);
  api.listeners[0](flowState());
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("hook"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes("🛠 Собрать на ПК"))[0].props.onclick();
  goBack(root);
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("clip"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes("➕ Создать задание"))[0].props.onclick();
  goBack(root);
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  assert.ok(find(root, (n) => n.children?.some?.((c) => typeof c === "string" && c.includes("через ассистента"))).length);
  assert.deepEqual(api.requests.filter(([a]) => a === "build" || a === "job"),
    [["build", { model: PC }], ["job", { model: "p-00000000000000bb" }]]);
});

test("a running build shows its time, a failed one its reason, and a done one refreshes the list", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](flowState());
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("hook"))[0].props.onclick();
  api.listeners[0](flowState({ tasks: { [PC]: { kind: "build", state: "running", elapsed_s: 65 } } }));
  assert.ok(find(root, (n) => n.children?.includes?.("Сборка… 1:05")).length);
  api.listeners[0](flowState({ tasks: { [PC]: { kind: "build", state: "failed", elapsed_s: 70, error: "сборка не прошла проверки модели", log_tail: "FAIL: wall" } } }));
  assert.ok(find(root, (n) => n.children?.includes?.("сборка не прошла проверки модели")).length);
  assert.ok(find(root, (n) => n.children?.includes?.("FAIL: wall")).length);
  const before = api.requests.filter(([a]) => a === "models").length;
  api.listeners[0](flowState({ tasks: { [PC]: { kind: "build", state: "done", elapsed_s: 80, started_at: 5 } } }));
  await ticks();
  api.listeners[0](flowState({ tasks: { [PC]: { kind: "build", state: "done", elapsed_s: 80, started_at: 5 } } }));
  await ticks();
  assert.equal(api.requests.filter(([a]) => a === "models").length, before + 1);  // once per finished build
});

test("a job sends its slot and goal with slice and evaluate, and a variant is chosen", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const jobs = [{ id: 3, name: "clip", kind: "part", status: "new", plates: [], slot: 1, goal: null, progress: null,
    variants: [{ n: 1, ok: true, minutes: 70, grams: 18, cost: 9, chosen: true }, { n: 2, ok: true, minutes: 52, grams: 15, cost: 7, chosen: false },
      { n: 3, ok: false, minutes: null, grams: null, cost: null, chosen: false }], on_server: false }];
  api.listeners[0](flowState({ jobs }));
  expandAll(root);
  const [slotSelect, goalSelect] = find(root, (n) => n.tag === "select");
  slotSelect.props.onchange({ target: { value: "0" } });
  goalSelect.props.onchange({ target: { value: "speed" } });
  await find(root, (n) => n.tag === "button" && n.children.includes("Нарезать"))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && n.children.includes("Подобрать"))[0].props.onclick();
  const choose = find(root, (n) => n.tag === "button" && n.children.includes("Выбрать"));
  assert.equal(choose.length, 1);  // only the ok one that isn't chosen
  await choose[0].props.onclick();
  assert.deepEqual(api.requests, [
    ["slice", { job_id: "3", slot: "0", goal: "speed" }],
    ["evaluate", { job_id: "3", slot: "0", goal: "speed" }],
    ["variant", { job_id: "3", n: "2" }],
  ]);
  for (const [, values] of api.requests) for (const v of Object.values(values)) assert.equal(typeof v, "string");
});

test("a slicing job shows its progress and offers nothing, a sliced one says whether the PC wakes", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const slicing = { id: 4, name: "hook", kind: "part", status: "slicing", plates: [], slot: null, goal: null,
    progress: { done: 3, total: 6, variants: [] }, variants: null, on_server: false };
  api.listeners[0](flowState({ jobs: [slicing] }));
  expandAll(root);
  assert.ok(find(root, (n) => n.children?.includes?.("Варианты 3/6")).length);
  assert.equal(find(root, (n) => n.tag === "button" && n.children.includes("Нарезать")).length, 0);
  const sliced = { ...slicing, status: "sliced", progress: null, plates: [{ index: 1, minutes: 5, grams: 1, cost: 2 }] };
  api.listeners[0](flowState({ jobs: [{ ...sliced, on_server: true }] }));
  assert.ok(find(root, (n) => n.children?.includes?.("печать без ПК")).length);
  api.listeners[0](flowState({ jobs: [sliced] }));
  assert.ok(find(root, (n) => n.children?.includes?.("печать разбудит ПК")).length);
});

test("print.js stays under its size budget", async () => {
  const { readFileSync } = await import("node:fs");
  const { gzipSync } = await import("node:zlib");
  const source = readFileSync(new URL("../../multiclaude/addon/relay-public/print.js", import.meta.url));
  assert.ok(gzipSync(source).length < 60 * 1024);
});


test("slicing after an evaluation keeps its winner: the stored goal is not sent again", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const jobs = [{ id: 3, name: "clip", kind: "part", status: "new", plates: [], slot: 1, goal: "speed", progress: null,
    variants: [{ n: 1, ok: true, minutes: 70, grams: 18, cost: 9, chosen: true }], on_server: false }];
  api.listeners[0](flowState({ jobs }));
  expandAll(root);
  await find(root, (n) => n.tag === "button" && n.children.includes("Нарезать"))[0].props.onclick();
  const [, goalSelect] = find(root, (n) => n.tag === "select");
  goalSelect.props.onchange({ target: { value: "balanced" } });
  await find(root, (n) => n.tag === "button" && n.children.includes("Нарезать"))[0].props.onclick();
  assert.deepEqual(api.requests, [
    ["slice", { job_id: "3", slot: "", goal: "" }],
    ["slice", { job_id: "3", slot: "", goal: "balanced" }],
  ]);
});

// -- UX step 1 (design 15.3) -------------------------------------------------------------------

/* Like fakeApi, but replaceChildren and append behave as a browser's: null becomes the text "null".
 * The shell's el() drops nulls among its own children, as before. */
function browserApi() {
  const node = (tag, props = {}, ...children) => {
    const n = { tag, props, children: [], hidden: props.hidden,
      append(...c) { this.children.push(...c.flat().map((x) => (x === null || x === undefined ? String(x) : x))); },
      replaceChildren(...c) { this.children = c.flat().map((x) => (x === null || x === undefined ? String(x) : x)); },
      scrollIntoView() { this.scrolled = (this.scrolled || 0) + 1; } };
    n.children = children.flat().filter((x) => x !== null && x !== undefined && x !== false);
    return n;
  };
  const api = { el: node, listeners: [], requests: [], toasts: [],
    onState(fn) { this.listeners.push(fn); },
    async request(action, values) { this.requests.push([action, values]); return { text: "ok" }; },
    toast(t) { this.toasts.push(t); },
    file: Object.assign(async () => "blob:x", { release() {} }) };
  return { api, root: node("div") };
}

const textNodes = (n, out = []) => {
  if (typeof n === "string") out.push(n);
  else if (n && typeof n === "object" && !n.removed) for (const c of n.children || []) textNodes(c, out);
  return out;
};

test("no state ever puts the text null on the page", async () => {
  const { api, root } = browserApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks({ bytes: async () => new ArrayBuffer(0), module: async () => ({ parse() { throw new Error("bad"); }, mount() {} }) });
  mount(root, api);
  const jobs = [{ id: 7, name: "b", kind: "part", status: "sliced", plates: [{ index: 1, minutes: 85.13, grams: 14.2, cost: 30.987, picture: true }],
    model_id: null, slot: null, goal: null, progress: null, variants: null, on_server: true }];
  const states = [null, state("IDLE"), state("RUNNING", { jobs }), state("PAUSE", { pending: [control(["▶️ Продолжить"])] }),
    { ...state("FINISH", { jobs }), down: "x" }];
  for (const s of states) {
    api.listeners[0](s);
    assert.ok(!textNodes(root).includes("null"), `null in ${s?.snapshot?.status?.gcode_state || "loading"}`);
  }
  api.listeners[0](flowState());
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("hook"))[0].props.onclick();
  await ticks();
  assert.ok(!textNodes(root).includes("null"), "null in an opened model");
  assert.ok(!textNodes(root).includes("undefined"));
});

test("numbers read as a person writes them", async () => {
  const { minutes, money, grams } = await import("../../multiclaude/addon/relay-public/print.js");
  const nb = " ";
  assert.equal(minutes(85.13), `1${nb}ч 25${nb}мин`);
  assert.equal(minutes(45.6), `46${nb}мин`);
  assert.equal(minutes(null), "");
  assert.equal(money(30.987, "грн"), `30,99${nb}грн`);
  assert.equal(money(30.5, "грн"), `30,50${nb}грн`);
  assert.equal(money(9, "грн"), `9${nb}грн`);
  assert.equal(money(null, "грн"), "");
  assert.equal(grams(18.04), `18${nb}г`);
});

test("a plate row shows rounded time, grams and money", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE", { jobs: [{ id: 7, name: "b", status: "sliced", plates: [{ index: 1, minutes: 85.13, grams: 14.2, cost: 30.987 }] }] }));
  const text = textNodes(root).join(" ");
  assert.ok(!/\d\.\d{3,}/.test(text), text);
  assert.ok(text.includes("30,99"));
});


test("the style keeps cards apart from the page and targets at 44 px", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const css = find(root, (n) => n.tag === "style")[0].children.join("");
  assert.match(css, /\.pt-root\s*\{[^}]*background:\s*var\(--bg\)/);
  assert.match(css, /\.pt-canvas\s*\{[^}]*border:\s*1px solid var\(--separator\)/);
  for (const cls of ["pt-button", "pt-model", "pt-select"]) {
    assert.match(css, new RegExp(String.raw`\.${cls}[^{]*\{[^}]*min-height:\s*44px`), cls);
  }
  assert.match(css, /\.pt-swatch\s*\{[^}]*width:\s*20px/);
  assert.equal(find(root, (n) => n.props?.className === "pt-root").length, 1);
});

test("a slot names its spool's colour", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE", { slots: [{ slot: 2, tray_type: "PETG", color_rgba: "0000FFFF",
    spool: { material: "PETG", color_name: "синий", color_hex: "#0000FF", remaining_g: 994.4 } }] }));
  find(root, (n) => n.tag === "button" && /pt-chip/.test(n.props?.className || ""))[0].props.onclick();
  const text = textNodes(root).join(" ");
  assert.ok(text.includes("Слот 2: PETG синий"), text);
  assert.ok(text.includes("Слот 2: PETG синий · 994 г"), text);
});


test("a kit opens on its first plate, and opening a model scrolls it into view", async () => {
  const { api, root } = browserApi();
  const mod = await import("../../multiclaude/addon/relay-public/print.js");
  const options = [];
  mod.setViewerHooks({
    bytes: async (url) => new TextEncoder().encode(url).buffer,
    module: async () => ({
      parse: () => ({ plates: [1, 2], bbox: [0, 0, 0, 1, 1, 1], groups: [] }),
      mount: (canvas, model, opts) => { options.push(opts); return { setPlate() {}, destroy() {} }; },
    }),
  });
  mod.mount(root, api);
  const s = state("IDLE");
  s.models = MODELS;
  api.listeners[0](s);
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  const box = find(root, (n) => n.props?.className === "pt-viewer")[0];
  assert.equal(box.scrolled, 1);
  assert.ok(textNodes(box).includes("Загружаю модель…"));
  // a frame the canvas's size stands in while it loads, so the scroll lands on the viewer
  assert.equal(find(box, (n) => /pt-canvas/.test(n.props?.className || "")).length, 1);
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  await ticks();
  assert.equal(options[0].plate, 1);
  const chip = find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 1"))[0];
  assert.match(chip.props.className, /pt-seg-card-on/);
});


test("job statuses read in Russian and titles carry no job id", async () => {
  const { view } = await import("../../multiclaude/addon/relay-public/print.js");
  const jobs = ["new", "slicing", "sliced", "slice_failed", "odd"].map((status, i) => ({ id: i + 1, name: `p${i}`, status, plates: [] }));
  assert.deepEqual(view(state("IDLE", { jobs })).jobs.map((j) => j.statusLabel),
    ["Новое", "Нарезается…", "Готово к печати", "Не нарезалось", "odd"]);
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE", { jobs }));
  const titles = find(root, (n) => n.props?.className === "pt-row-title").flatMap((n) => n.children.filter((c) => typeof c === "string"));
  assert.ok(titles.length && titles.every((t) => !/\(j\d+\)/.test(t)), titles.join("|"));
  assert.ok(find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || "")).length);
  assert.equal(find(root, (n) => n.props?.className === "pt-head" && n.children.includes("3D")).length, 0);
});

test("the slicer's plate picture is a small thumbnail, and a job without 3D says so", async () => {
  const { api, root } = fakeApi();
  api.file = Object.assign(async (key) => `blob:${key}`, { release() {} });
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const jobs = [
    { id: 7, name: "drawer", status: "sliced", model_id: null, plates: [{ index: 1, minutes: 5, grams: 1, cost: 2, picture: true }] },
    { id: 8, name: "hook", status: "sliced", model_id: "j-8", plates: [{ index: 1, minutes: 5, grams: 1, cost: 2, picture: true }] },
  ];
  const s = state("IDLE", { jobs });
  api.listeners[0]({ ...s, files: [{ name: "plate:7:1", key: "kp", at: 1 }] });
  expandAll(root);
  await ticks();
  api.listeners[0]({ ...s, files: [{ name: "plate:7:1", key: "kp", at: 1 }] });
  const thumb = find(root, (n) => n.tag === "figure");
  assert.equal(thumb.length, 1);
  assert.equal(thumb[0].props.className, "pt-thumb");
  assert.ok(textNodes(thumb[0]).some((t) => t.startsWith("Превью слайсера")));
  assert.ok(textNodes(root).includes("3D-превью для этого задания нет"));
  assert.ok(textNodes(root).some((t) => t.includes("№7")));  // the number stays findable, small
  assert.equal(find(root, (n) => n.tag === "button" && n.children.includes("🧊 3D")).length, 0);  // the detail's viewer replaces it
  const css = find(root, (n) => n.tag === "style")[0].children.join("");
  assert.match(css, /\.pt-thumb img\s*\{[^}]*width:\s*72px/);
});


// -- UX step 2: the hero card (design 15.4) -----------------------------------------------------

const NOW = 1764320400;  // a fixed clock for "до HH:MM"
const ready = { id: 7, name: "drawer", kind: "part", status: "sliced", plates: [{ index: 1, minutes: 85, grams: 28, cost: 31 }] };

test("printing: progress, time left and the end time, Pause first and Stop apart", () => {
  const s = state("RUNNING", { status: { gcode_state: "RUNNING", percent: 42, job_name: "drawer-base", layer: 13, total_layers: 31,
    remaining_min: 72, hms: [], plate: 1 } });
  const h = view(s, NOW).hero;
  assert.equal(h.tone, "run");
  assert.equal(h.word, "Печатает");
  assert.equal(h.progress, 42);
  assert.match(h.line, /^ещё 1\u00a0ч 12\u00a0мин, до \d\d:\d\d$/);
  assert.equal(h.detail, "drawer-base · стол 1 · слой 13/31");
  assert.deepEqual(h.actions, ["pause"]);
  assert.equal(h.stop, true);
});

test("finished: no percent or layer, a word to take the part off", () => {
  const h = view(state("FINISH"), NOW).hero;
  assert.equal(h.tone, "done");
  assert.equal(h.word, "Готово");
  assert.equal(h.progress, null);
  assert.equal(h.line, "сними деталь со стола");
  assert.ok(!/слой|%/.test(h.detail || ""));
});

test("paused: why, and Продолжить through the service's button", () => {
  const s = state("PAUSE", { pending: [control(["▶️ Продолжить", "Остановить…"])],
    status: { gcode_state: "PAUSE", percent: 50, hms: [{ code: "0300_0100_0001_0007", severity: "serious", text: "Filament runout" }] } });
  const h = view(s, NOW).hero;
  assert.equal(h.tone, "pause");
  assert.equal(h.word, "На паузе");
  assert.equal(h.line, "Filament runout");
  assert.deepEqual(h.actions, ["resume"]);
});

test("an error: plain words, the code small", () => {
  const s = state("FAILED", { status: { gcode_state: "FAILED", hms: [{ code: "0300_0100_0001_0007", severity: "fatal", text: null }] } });
  const h = view(s, NOW).hero;
  assert.equal(h.tone, "error");
  assert.equal(h.word, "Ошибка принтера");
  assert.equal(h.line, "принтер сообщил об ошибке");
  assert.deepEqual(h.codes, ["0300_0100_0001_0007"]);
});

test("idle: the first ready job is the primary action", () => {
  const h = view(state("IDLE", { jobs: [{ id: 3, name: "new one", status: "new", plates: [] }, ready] }), NOW).hero;
  assert.equal(h.tone, "idle");
  assert.equal(h.word, "Свободен");
  assert.deepEqual(h.print, { job_id: 7, plate: 1, name: "drawer" });
});

test("service down: says so with the age of what it shows", () => {
  const s = { ...state("RUNNING"), down: "ConnectionRefusedError", updated: NOW - 300 };
  const h = view(s, NOW).hero;
  assert.equal(h.tone, "down");
  assert.match(h.word, /нет связи/i);
});

test("the hero card draws Stop as a separate red text button and the progress bar", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("RUNNING"));
  const stop = find(root, (n) => n.tag === "button" && n.children.includes("Стоп"))[0];
  assert.match(stop.props.className, /pt-stop/);
  assert.ok(find(root, (n) => n.props?.className === "pt-bar").length);
  await stop.props.onclick();
  assert.deepEqual(api.requests.at(-1), ["stop", {}]);
});


// -- UX step 2: job groups and slim rows (design 15.4) ------------------------------------------

/* Open every job row (their full phase 4 controls), as the owner's «Открыть» does. */
function expandAll(root) {
  for (let i = 0; i < 50; i++) {
    const closed = find(root, (n) => n.tag === "button" && n.props?.className === "pt-row-title");
    if (!closed.length) return;
    closed[0].props.onclick();
  }
}

const sliced = (id, extra = {}) => ({ id, name: `p${id}`, kind: "part", status: "sliced", model_id: null,
  plates: [{ index: 1, minutes: 85, grams: 28.2, cost: 30.987, picture: true }], ...extra });

test("jobs fall into ready and in-work groups, each row with one primary button", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const jobs = [sliced(7), { id: 8, name: "hook", kind: "part", status: "new", plates: [] },
    sliced(9, { kind: "kit", plates: [{ index: 1, minutes: 10, grams: 2, cost: 1 }, { index: 2, minutes: 20, grams: 3, cost: 2 }] })];
  api.listeners[0](state("IDLE", { jobs }));
  const heads = find(root, (n) => n.props?.className === "pt-head").map((n) => n.children[0]);
  assert.ok(heads.indexOf("Готово к печати") >= 0 && heads.indexOf("Готово к печати") < heads.indexOf("В работе"), heads.join("|"));
  const rows = find(root, (n) => n.props?.className === "pt-card pt-job");
  const primaries = rows.map((r) => find(r, (n) => n.tag === "button" && /primary/.test(n.props.className || "")).map((b) => textNodes(b).join("")));
  assert.deepEqual(primaries, [["Печать"], ["Открыть"], ["Открыть"]]);  // a kit's plates are inside
  assert.ok(textNodes(rows[0]).some((t) => t.includes("1\u00a0ч 25\u00a0мин · 28\u00a0г · 30,99")));
  assert.equal(find(root, (n) => n.tag === "select").length, 0);  // the slicing form is not on the main screen
});

test("Открыть shows the job's full controls and hides them again", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](flowState({ jobs: [{ id: 8, name: "hook", kind: "part", status: "new", plates: [], slot: null, goal: null }] }));
  const open = find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0];
  open.props.onclick();
  assert.ok(find(root, (n) => n.tag === "button" && n.children.includes("Нарезать")).length);
  goBack(root);
  assert.equal(find(root, (n) => n.tag === "button" && n.children.includes("Нарезать")).length, 0);
});

test("a disabled Печать says why", async () => {
  const { view } = await import("../../multiclaude/addon/relay-public/print.js");
  const running = state("RUNNING", { jobs: [sliced(7)], status: { gcode_state: "RUNNING", remaining_min: 30, percent: 10, hms: [] } });
  assert.match(view(running, NOW).jobs[0].printBlocked, /^Принтер занят до \d\d:\d\d$/);
  const waiting = state("IDLE", { jobs: [sliced(7)], pending: [{ message_id: "1", kind: "start", text: "t", labels: ["a"] }] });
  assert.equal(view(waiting, NOW).jobs[0].printBlocked, "Подтверждение уже ждёт");
  assert.equal(view({ ...state("IDLE", { jobs: [sliced(7)] }), down: "x" }, NOW).jobs[0].printBlocked, "Сервис не отвечает");
  assert.equal(view(state("IDLE", { jobs: [sliced(7)] }), NOW).jobs[0].printBlocked, null);
});

test("history shows the last three, all of them on a tap", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const history = Array.from({ length: 5 }, (_, i) => ({ name: `h${i}`, outcome: "finished", grams: 1, cost: 1 }));
  api.listeners[0](state("IDLE", { history }));
  assert.equal(find(root, (n) => n.props?.className === "pt-hist").length, 3);
  find(root, (n) => n.tag === "button" && n.children.includes("Вся история ▸"))[0].props.onclick();
  assert.equal(find(root, (n) => n.props?.className === "pt-hist").length, 5);
});

test("history says why the grams of a print started elsewhere are unknown", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const history = [{ name: "ring", outcome: "finished", grams: null, grams_note: "файла печати нет на флешке принтера", cost: 1 }];
  api.listeners[0](state("IDLE", { history }));
  const [row] = find(root, (n) => n.props?.className === "pt-hist");
  assert.match(JSON.stringify(row), /граммы неизвестны: файла печати нет на флешке принтера/);
});

test("rows ask for their thumbnails once, at most 12 at a time, and show them", async () => {
  const { api, root } = fakeApi();
  api.file = Object.assign(async (key) => `blob:${key}`, { release() {} });
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const jobs = Array.from({ length: 15 }, (_, i) => sliced(i + 1));
  api.listeners[0](state("IDLE", { jobs }));
  api.listeners[0](state("IDLE", { jobs }));
  const asks = api.requests.filter(([a]) => a === "thumbs");
  assert.equal(asks[0][1].names.split(",").length, 12);
  assert.equal(asks[0][1].names.split(",")[0], "plate:1:1");
  const asked = asks.flatMap(([, v]) => v.names.split(","));
  assert.equal(new Set(asked).size, asked.length);  // never twice
  assert.ok(asks.every(([, v]) => v.names.split(",").length <= 12));
  assert.equal(asked.length, 15);
  api.listeners[0]({ ...state("IDLE", { jobs }), thumbs: { "plate:1:1": { key: "t1", at: 1 } } });
  await ticks();
  api.listeners[0]({ ...state("IDLE", { jobs }), thumbs: { "plate:1:1": { key: "t1", at: 1 } } });
  const first = find(root, (n) => n.props?.className === "pt-card pt-job")[0];
  assert.equal(find(first, (n) => n.tag === "img" && n.props.src === "blob:t1").length, 1);
});


// -- UX step 2: the slots strip (design 15.4) ----------------------------------------------------

const STRIP = [
  { slot: 1, tray_type: "PETG", color_rgba: "FFFFFFFF", spool: { material: "PETG", color_name: "белый", color_hex: "#FFFFFF", remaining_g: 994 } },
  { slot: 2, tray_type: "PLA", color_rgba: "0000FFFF", spool: { material: "PLA", color_name: "синий", color_hex: "#0000FF", remaining_g: 120 } },
  { slot: "external", tray_type: null, color_rgba: null, spool: null },
];

test("slots are chips with material and grams, the one in use marked while printing", async () => {
  const { view } = await import("../../multiclaude/addon/relay-public/print.js");
  const printing = view(state("RUNNING", { slots: STRIP, status: { gcode_state: "RUNNING", slot_in_use: 2, hms: [] } }), NOW);
  assert.deepEqual(printing.slots.map((s) => [s.chip, s.inUse]), [["PETG 994 г", false], ["PLA 120 г", true], ["Внешняя", false]]);
  const idle = view(state("IDLE", { slots: STRIP, status: { gcode_state: "IDLE", slot_in_use: 2, hms: [] } }), NOW);
  assert.ok(idle.slots.every((s) => !s.inUse));
});

test("the strip draws chips, the in-use one with a mark, a tap shows the slot's full line", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("RUNNING", { slots: STRIP, status: { gcode_state: "RUNNING", slot_in_use: 2, percent: 1, hms: [] } }));
  const chips = find(root, (n) => n.tag === "button" && /pt-chip/.test(n.props?.className || ""));
  assert.equal(chips.length, 3);
  assert.match(chips[1].props.className, /pt-in-use/);
  assert.ok(find(chips[1], (n) => n.children?.includes?.("▶")).length);
  chips[0].props.onclick();
  assert.ok(textNodes(root).join(" ").includes("Слот 1: PETG белый · 994 г"));
});


// -- UX step 2: review fixes ----------------------------------------------------------------------

test("after a stop or a failure without a grave HMS the tab still lets the owner print", async () => {
  const { view } = await import("../../multiclaude/addon/relay-public/print.js");
  const failed = view(state("FAILED", { jobs: [sliced(7)], status: { gcode_state: "FAILED", hms: [] } }), NOW);
  assert.equal(failed.hero.word, "Печать прервана");
  assert.notEqual(failed.hero.tone, "error");
  assert.equal(failed.jobs[0].printBlocked, null);
  const unknown = view(state("UNKNOWN", { jobs: [sliced(7)] }), NOW);
  assert.equal(unknown.jobs[0].printBlocked, null);  // the service allows a start from UNKNOWN too
  const grave = view(state("FAILED", { status: { gcode_state: "FAILED", hms: [{ code: "1", severity: "fatal", text: "x" }] } }), NOW);
  assert.equal(grave.hero.tone, "error");
});

test("paused: a row says the printer is paused, and without the service's button where to resume", async () => {
  const { view } = await import("../../multiclaude/addon/relay-public/print.js");
  const v = view(state("PAUSE", { jobs: [sliced(7)], status: { gcode_state: "PAUSE", remaining_min: 30, hms: [] } }), NOW);
  assert.equal(v.jobs[0].printBlocked, "Принтер на паузе");
  assert.match(v.hero.line, /продолжить можно на принтере/);
});

test("with the service down a ready row keeps its Печать, greyed with the reason", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0]({ ...state("IDLE", { jobs: [sliced(7)] }), down: "x" });
  const button = find(root, (n) => n.tag === "button" && n.children.includes("Печать"))[0];
  assert.equal(button.props.disabled, true);
  assert.ok(textNodes(root).includes("Сервис не отвечает"));
});

test("a row's thumbnail keeps its place while it loads", async () => {
  const { api, root } = fakeApi();
  api.file = Object.assign(() => new Promise(() => {}), { release() {} });  // never comes
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0]({ ...state("IDLE", { jobs: [sliced(7)] }), thumbs: { "plate:7:1": { key: "t", at: 1 } } });
  const row = find(root, (n) => n.props?.className === "pt-card pt-job")[0];
  assert.equal(find(row, (n) => n.props?.className === "pt-row-thumb pt-placeholder").length, 1);
  assert.ok(!textNodes(row).includes("Загружаю картинку…"));
});

test("a thumbnail that left the state (old, or the job re-sliced) is asked for again", async () => {
  const { api, root } = fakeApi();
  api.file = Object.assign(async (key) => `blob:${key}`, { release() {} });
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const jobs = [sliced(7)];
  api.listeners[0](state("IDLE", { jobs }));
  api.listeners[0]({ ...state("IDLE", { jobs }), thumbs: { "plate:7:1": { key: "t", at: 1 } } });
  api.listeners[0](state("IDLE", { jobs }));  // the router dropped it
  const asked = api.requests.filter(([a]) => a === "thumbs").map(([, v]) => v.names);
  assert.deepEqual(asked, ["plate:7:1", "plate:7:1"]);
});


// -- UX step 3: views and the detail view (design 15.5) -----------------------------------------

function viewerStub(log = []) {
  return {
    bytes: async (url) => new TextEncoder().encode(url).buffer,
    module: async () => ({
      parse: () => ({ plates: [1, 2], bbox: [0, 0, 0, 1, 1, 1], groups: [] }),
      mount: (canvas, model, opts) => {
        log.push(["mount", opts]);
        return { setPlate: (n) => log.push(["plate", n]), destroy: () => log.push(["destroy"]), reset: () => log.push(["reset"]),
          size: () => [120.4, 80, 15.2], setInline: (b) => log.push(["inline", b]) };
      },
    }),
  };
}

function backApi() {
  const made = fakeApi();
  made.api.backs = [];
  made.api.back = (handler) => made.api.backs.push(handler);
  made.api.file = Object.assign(async (key) => `blob:${key}`, { release() {} });
  return made;
}

test("a segmented control switches between the printer and the models", async () => {
  const { api, root } = backApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](flowState());
  const models = find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0];
  await models.props.onclick();
  assert.ok(api.requests.some(([a]) => a === "models"));
  assert.ok(find(root, (n) => n.tag === "input").length);  // the search
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 0);
  find(root, (n) => n.tag === "button" && n.children.includes("Принтер") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 1);
});

test("a job row opens the job's detail, with Back through the Telegram button", async () => {
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  const job = { id: 8, name: "hook", kind: "part", status: "new", model_id: "j-8", plates: [], slot: null, goal: null };
  api.listeners[0](flowState({ jobs: [job] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  assert.equal(typeof api.backs.at(-1), "function");
  assert.ok(find(root, (n) => n.tag === "button" && n.children.includes("Нарезать")).length);
  assert.ok(api.requests.some(([a, v]) => a === "model" && v.id === "j-8"));  // its 3D on top
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 0);
  api.backs.at(-1)();
  assert.equal(api.backs.at(-1), null);
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 1);
});

test("without api.back the detail view has its own Назад", async () => {
  const { api, root } = fakeApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](flowState({ jobs: [{ id: 8, name: "hook", kind: "part", status: "new", plates: [] }] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  const backButton = find(root, (n) => n.tag === "button" && n.children.includes("‹ Назад"));
  assert.equal(backButton.length, 1);
  backButton[0].props.onclick();
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 1);
});

test("a job without a model preview says so where the 3D would be", async () => {
  const { api, root } = backApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](flowState({ jobs: [{ id: 7, name: "drawer", kind: "part", status: "new", plates: [], model_id: null }] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  const box = find(root, (n) => n.props?.className === "pt-viewer")[0];
  assert.ok(textNodes(box).includes("3D-превью для этого задания нет"));
  assert.ok(!api.requests.some(([a]) => a === "model"));
});

test("the detail's viewer shows the size, fades its hint on a touch, resets and goes full screen", async () => {
  const { api, root } = backApi();
  const log = [];
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub(log));
  mount(root, api);
  const s = flowState({}, MODELS);
  api.listeners[0](s);
  find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  await ticks();
  assert.ok(textNodes(root).includes("120 × 80 × 15 мм"));
  const [, opts] = log.find(([what]) => what === "mount");
  assert.equal(opts.inline, true);
  assert.ok(textNodes(root).some((t) => t.startsWith("Крути пальцем")));
  opts.onTouch();
  assert.ok(!textNodes(root).some((t) => t.startsWith("Крути пальцем")));
  find(root, (n) => n.tag === "button" && n.children.includes("⟲"))[0].props.onclick();
  find(root, (n) => n.tag === "button" && n.children.includes("⤢"))[0].props.onclick();
  assert.equal(find(root, (n) => /pt-full/.test(n.props?.className || "")).length, 1);
  assert.deepEqual(log.filter(([w]) => w === "reset" || w === "inline").map(([w, v]) => v === undefined ? w : `${w}:${v}`),
    ["reset", "inline:false"]);
  find(root, (n) => n.tag === "button" && n.children.includes("Свернуть"))[0].props.onclick();
  assert.deepEqual(log.at(-1), ["inline", true]);
});


// -- UX step 3: review fixes ----------------------------------------------------------------------

test("a model opened while another request runs still loads", async () => {
  const { api, root } = backApi();
  let release;
  const slow = new Promise((r) => { release = r; });
  const requests = [];
  api.request = async (action, values) => { requests.push([action, values]); if (action === "camera") await slow; return { text: "ok" }; };
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  api.listeners[0](flowState({ jobs: [{ id: 8, name: "hook", kind: "part", status: "new", model_id: "j-8", plates: [] }] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Снимок"))[0].props.onclick();  // busy now
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  await ticks();
  assert.ok(requests.some(([a, v]) => a === "model" && v.id === "j-8"));
  release();
});

test("Back before a failed model answer leaves nothing broken", async () => {
  const { api, root } = backApi();
  let answer;
  api.request = (action) => (action === "model" ? new Promise((r) => { answer = r; }) : Promise.resolve({ text: "ok" }));
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](flowState({ jobs: [{ id: 8, name: "hook", kind: "part", status: "new", model_id: "j-8", plates: [] }] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  api.backs.at(-1)();  // back to the list
  answer({ error: "нет модели" });
  await ticks();
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 1);
});

test("Back in full screen leaves full screen first", async () => {
  const { api, root } = backApi();
  const log = [];
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub(log));
  mount(root, api);
  const s = flowState({}, MODELS);
  api.listeners[0](s);
  find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  await ticks();
  find(root, (n) => n.tag === "button" && n.children.includes("⤢"))[0].props.onclick();
  api.backs.at(-1)();
  assert.equal(find(root, (n) => /pt-full/.test(n.props?.className || "")).length, 0);
  assert.ok(find(root, (n) => n.tag === "canvas").length);  // still in the detail
});

test("the first touch hides the hint without rebuilding the frame", async () => {
  const { api, root } = backApi();
  const log = [];
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub(log));
  mount(root, api);
  const s = flowState({}, MODELS);
  api.listeners[0](s);
  find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("lamp"))[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "model:s-0000000000000001", key: "k9", at: 1 }] });
  await ticks();
  const frame = find(root, (n) => /pt-frame/.test(n.props?.className || ""))[0];
  const hint = find(frame, (n) => n.props?.className === "pt-hint")[0];
  hint.remove = () => { hint.removed = true; };
  log.find(([w]) => w === "mount")[1].onTouch();
  assert.equal(hint.removed, true);
  assert.equal(find(root, (n) => /pt-frame/.test(n.props?.className || ""))[0], frame);  // the same frame node
});

test("canvases let the page scroll, and a job without a preview gets a short note, once", async () => {
  const { api, root } = backApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  const css = find(root, (n) => n.tag === "style")[0].children.join("");
  assert.match(css, /\.pt-canvas\s*\{[^}]*touch-action:\s*pan-y/);
  assert.match(css, /\.pt-frame\.pt-full\s*\{[^}]*safe/);  // full screen keeps clear of Telegram's controls
  api.listeners[0](flowState({ jobs: [{ id: 7, name: "drawer", kind: "part", status: "new", plates: [], model_id: null }] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  assert.equal(textNodes(root).filter((t) => t === "3D-превью для этого задания нет").length, 1);
  const note = find(root, (n) => n.children?.includes?.("3D-превью для этого задания нет"))[0];
  assert.ok(!/pt-canvas/.test(note.props.className || ""));
});


// -- step 4: the start checklist and feedback (design 15.6) -----------------------------------------

const FACTS = { job_id: 7, name: "bracket", plate: 2, slot: 2, material: "PETG", color: "синий", color_hex: "#0000FF",
  grams: 28, spool_grams: 994, minutes: 85, cost: 30.99, plate_type: "Textured PEI Plate", on_server: true };
const plainText = (o) => JSON.parse(JSON.stringify(o).replace(/\u00a0/g, " "));
const startPending = (facts = FACTS) => [{ message_id: "901", kind: "start", text: "Печатать «bracket»?\nслот 2",
  labels: ["Стол чистый, печатать", "Отмена"], expires_at: 5, facts }];

test("a start's checklist reads from its facts", () => {
  const s = { ...state("IDLE", { pending: startPending() }), files: [{ name: "confirm:901", key: "F".repeat(32), at: 1000 }] };
  const c = plainText(view(s, 1012).confirm.checklist);
  assert.equal(c.title, "Печать bracket, стол 2");
  assert.equal(c.slot, "Слот 2 · PETG синий · нужно 28 г из 994 г");
  assert.equal(c.numbers, "1 ч 25 мин · 30,99 грн · без ПК");
  assert.equal(c.plate, "На столе: Textured PEI Plate");
  assert.equal(c.color, "#0000FF");
  assert.equal(c.low, false);
  assert.deepEqual(c.frame, { key: "F".repeat(32), at: 1000 });
  assert.equal(c.frameAge, "снимок 12 с назад");
  assert.equal(plainText(view(s, 1000 + 125).confirm.checklist).frameAge, "снимок 2 мин назад");
});

test("a start without facts keeps the service's text, a short spool is flagged", () => {
  assert.equal(view(state("IDLE", { pending: startPending(null) })).confirm.checklist, null);
  const low = plainText(view(state("IDLE", { pending: startPending({ ...FACTS, grams: 1200, on_server: false, slot: "external" }) })).confirm.checklist);
  assert.equal(low.low, true);
  assert.equal(low.slot, "Внешняя катушка · PETG синий · нужно 1200 г из 994 г");
  assert.match(low.numbers, /разбудит ПК$/);
  assert.equal(low.frame, null);
});

test("the sheet draws the checklist: frame, lines, the first button primary, the service's text small", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0]({ ...state("IDLE", { pending: startPending({ ...FACTS, grams: 2000 }) }), files: [{ name: "confirm:901", key: "F".repeat(32), at: 1 }] });
  await new Promise((r) => setTimeout(r, 0));
  const sheet = find(root, (n) => n.props?.className === "pt-sheet")[0];
  const text = textNodes(sheet).join("\n");
  assert.match(text, /Печать bracket, стол 2/);
  assert.match(text, /нужно 2000\sг из 994\sг/);
  assert.match(text, /снимок .* назад/u);
  assert.ok(find(sheet, (n) => n.tag === "img").length, "the bed frame is drawn");
  assert.ok(find(sheet, (n) => /pt-warn/.test(n.props?.className || "")).length, "the short spool is in the warning colour");
  const small = find(sheet, (n) => /pt-service-text/.test(n.props?.className || ""));
  assert.equal(small.length, 1);
  const buttons = find(sheet, (n) => n.tag === "button" && (n.children || []).includes("Стол чистый, печатать"));
  assert.match(buttons[0].props.className, /primary/);
});

test("a start whose frame has not come says so", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE", { pending: startPending() }));
  const sheet = find(root, (n) => n.props?.className === "pt-sheet")[0];
  assert.match(textNodes(sheet).join("\n"), /Снимаю стол…/);
});

function heldApi() {
  const made = browserApi();
  const held = [];
  made.api.request = function (action, values) {
    this.requests.push([action, values]);
    return new Promise((resolve) => held.push(() => resolve({ text: "ok" })));
  };
  return { ...made, held };
}

const twoJobs = (extra = {}) => state("IDLE", {
  jobs: [{ id: 7, name: "a", kind: "part", status: "sliced", on_server: false, plates: [{ index: 1, minutes: 5, grams: 1, cost: 2 }] },
    { id: 8, name: "b", kind: "part", status: "new", plates: [] }],
  ...extra,
});
const buttonsNamed = (root, label) => find(root, (n) => n.tag === "button" && textNodes(n).some((t) => t.includes(label)));

test("a pressed Печать shows its own wait, the row says it is preparing, other starts wait too", async () => {
  const { api, root, held } = heldApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](twoJobs());
  const print = buttonsNamed(root, "Печать")[0];
  print.props.onclick();
  assert.equal(buttonsNamed(root, "⏳ Готовлю…").length, 2);  // the row and the hero press the same start
  assert.ok(textNodes(root).some((t) => t === "Готовлю печать… (будит ПК)"));
  for (const b of buttonsNamed(root, "Печат")) assert.equal(b.props.disabled, true);  // the hero's too
  for (const b of buttonsNamed(root, "⏳ Готовлю…")) await b.props.onclick?.();
  assert.equal(api.requests.filter(([a]) => a === "prepare").length, 1, "a second start-like press is never sent");
  held.shift()();
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(buttonsNamed(root, "⏳ Готовлю…").length, 0);
});

test("a confirm waits while a prepare runs, other buttons stay usable", async () => {
  const { api, root } = heldApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](twoJobs({ pending: startPending() }));
  buttonsNamed(root, "Печать")[0]?.props.onclick();
  api.listeners[0](twoJobs({ pending: startPending() }));
  const go = buttonsNamed(root, "Стол чистый, печатать")[0];
  assert.equal(go.props.disabled, true);
  await go.props.onclick();
  assert.equal(api.requests.filter(([a]) => a === "confirm").length, 0);
  const camera = buttonsNamed(root, "Снимок")[0];
  assert.equal(camera.props.disabled, false);
});

test("a tap on the camera frame asks a new one, not twice at once", async () => {
  const { api, root } = heldApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0]({ ...state("RUNNING"), files: [{ name: "camera", key: "C".repeat(32), at: 1 }] });
  await new Promise((r) => setTimeout(r, 0));
  const tap = find(root, (n) => /pt-frame-tap/.test(n.props?.className || ""))[0];
  assert.ok(tap, "the frame is a button");
  tap.props.onclick();
  const again = find(root, (n) => /pt-frame-tap/.test(n.props?.className || ""))[0];
  assert.equal(again.props.disabled, true);
  await again.props.onclick();
  assert.deepEqual(api.requests.filter(([a]) => a === "camera").length, 1);
});

test("the sheet shows the plate's thumbnail when the router has it", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0]({ ...state("IDLE", { pending: startPending() }), thumbs: { "plate:7:2": { key: "T".repeat(32), at: Date.now() / 1000 } } });
  await new Promise((r) => setTimeout(r, 0));
  const sheet = find(root, (n) => n.props?.className === "pt-sheet")[0];
  assert.equal(find(sheet, (n) => /pt-row-thumb/.test(n.props?.className || "")).length, 1);
});


test("the service's prepare in flight keeps the wait after the request answered", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](twoJobs({ preparing: { job_id: 7, plate: 1 } }));
  assert.ok(buttonsNamed(root, "⏳ Готовлю…").length >= 1);
  assert.ok(textNodes(root).some((t) => t === "Готовлю печать… (будит ПК)"));
  for (const b of buttonsNamed(root, "⏳ Готовлю…")) {
    assert.equal(b.props.disabled, true);
    await b.props.onclick();
  }
  assert.equal(api.requests.filter(([a]) => a === "prepare").length, 0);
});

test("a start sheet's Отмена never waits for another start", async () => {
  const { api, root } = heldApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](twoJobs({ pending: startPending(), preparing: { job_id: 7, plate: 1 } }));
  assert.equal(buttonsNamed(root, "Стол чистый, печатать")[0].props.disabled, true);
  assert.equal(buttonsNamed(root, "Отмена")[0].props.disabled, false);
});

test("a request that throws clears its wait and says so", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.request = async () => { throw new Error("offline"); };
  api.listeners[0](state("RUNNING"));
  await buttonsNamed(root, "Снимок")[0].props.onclick();
  assert.equal(buttonsNamed(root, "Снимок")[0].props.disabled, false);
  assert.ok(api.toasts.length === 1);
});

// -- step 5: the models grid, states and icons (design 15.7) ---------------------------------------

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
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE"));
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  api.listeners[0]({ ...state("IDLE"), models });
}

const cells = (root) => find(root, (n) => /(^| )pt-cell( |$)/.test(n.props?.className || ""));
const thumbRequests = (api) => api.requests.filter(([a]) => a === "thumbs").map(([, v]) => v.names.split(","));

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
  api.listeners[0]({ ...state("IDLE"), models, thumbs: { [`model:${models[0].id}`]: { key: "M".repeat(32), at: 1 } } });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(find(cells(root)[0], (n) => n.tag === "img").length, 1);
  assert.equal(find(cells(root)[1], (n) => n.tag === "img").length, 0);
});

test("a model without a picture or from a job asks none", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);  // lamp has one, hook and bracket do not
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(thumbRequests(api), [["model:s-0000000000000001"]]);
});

const skeletons = (root) => find(root, (n) => /pt-skeleton/.test(n.props?.className || ""));

test("loading shows skeleton cards, the models page skeleton cells", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](null);
  assert.equal(skeletons(root).length, 3);
  api.listeners[0](state("IDLE"));
  assert.equal(skeletons(root).length, 0);
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  assert.equal(skeletons(root).length, 6);
  for (const s of skeletons(root)) assert.equal(s.props["aria-hidden"], "true");
});

test("no jobs says how to make one and leads to the models", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0](state("IDLE"));
  assert.ok(textNodes(root).some((t) => t === "Нет заданий. Открой модель и нажми «Создать задание»"));
  await buttonsNamed(root, "К моделям")[0].props.onclick();
  assert.ok(api.requests.some(([a]) => a === "models"));
  assert.equal(skeletons(root).length, 6);
});

test("a catalog that won't load says why and retries", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.request = async function (action, values) { this.requests.push([action, values]); return { error: "Сервис принтера не отвечает." }; };
  api.listeners[0](state("IDLE"));
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  assert.ok(textNodes(root).includes("Сервис принтера не отвечает."));
  assert.equal(skeletons(root).length, 0);
  api.request = async function (action, values) { this.requests.push([action, values]); return { text: "ok" }; };
  await buttonsNamed(root, "Повторить")[0].props.onclick();
  assert.equal(api.requests.filter(([a]) => a === "models").length, 2);
  assert.equal(skeletons(root).length, 6);
});

test("icons are CSS masks, hidden from screen readers, and buttons keep their words", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.listeners[0]({ ...twoJobs(), models: MODELS });
  const css = find(root, (n) => n.tag === "style")[0].children.join("");
  for (const name of ["server", "pc", "job", "camera", "print", "cube"]) {
    const rule = css.split("\n").find((line) => line.startsWith(`.pt-i-${name} {`)) || "";
    assert.ok(rule.includes("mask:") && rule.includes('url("data:image/svg+xml,'), name);
  }
  const icons = find(root, (n) => /(^| )pt-icon( |$)/.test(n.props?.className || ""));
  assert.ok(icons.length >= 3);
  for (const i of icons) assert.equal(i.props["aria-hidden"], "true");
  const camera = buttonsNamed(root, "Снимок")[0];
  assert.ok(find(camera, (n) => /pt-i-camera/.test(n.props?.className || "")).length);
  assert.ok(!textNodes(root).some((t) => /[🖨📷]/u.test(t)), "no decorative emoji left");
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  api.listeners[0]({ ...twoJobs(), models: MODELS });
  assert.ok(find(cells(root)[1], (n) => /pt-i-pc/.test(n.props?.className || "")).length);
});

test("a PC model's view says when it was synced", async () => {
  const { api, root } = browserApi();
  await onModels(api, root, MODELS);
  await cells(root)[1].props.onclick();
  assert.ok(textNodes(root).some((t) => /^с ПК, синхронизировано \d\d:\d\d$/.test(t)));
});

test("a catalog request that throws, or a late older answer, never leaves the page stuck", async () => {
  const { api, root } = browserApi();
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  mount(root, api);
  api.request = async function (action, values) { this.requests.push([action, values]); throw new Error("offline"); };
  api.listeners[0](state("IDLE"));
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  assert.ok(textNodes(root).some((t) => /^Не отправилось/.test(t)));
  assert.equal(buttonsNamed(root, "Повторить").length, 1);
  let releaseOld;
  api.request = function (action, values) {
    this.requests.push([action, values]);
    return this.requests.length === 2 ? new Promise((r) => { releaseOld = () => r({ error: "старая ошибка" }); }) : Promise.resolve({ text: "ok" });
  };
  const older = buttonsNamed(root, "Повторить")[0].props.onclick();  // slow, will fail
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  api.listeners[0]({ ...state("IDLE"), models: MODELS });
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
    api.listeners[0]({ ...state("IDLE"), models: MODELS });  // a picture batch arrives mid-typing
    assert.equal(focused, 1);
    assert.equal(globalThis.document.activeElement, input);
    globalThis.document.activeElement = null;  // not typing: focus is not taken
    api.listeners[0]({ ...state("IDLE"), models: MODELS });
    assert.equal(focused, 1);
  } finally {
    delete globalThis.document;
  }
});

test("source filter chips are 44 px targets and a failed thumbs request can be asked again", async () => {
  const { api, root } = browserApi();
  const css = (await (async () => { const { mount } = await import("../../multiclaude/addon/relay-public/print.js"); mount(root, api); api.listeners[0](state("IDLE")); return find(root, (n) => n.tag === "style")[0].children.join(""); })());
  assert.match(css, /\.pt-filter \{[^}]*min-height: 44px/);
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
  api2.listeners[0]({ ...state("IDLE"), models: MODELS });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(api2.requests.filter(([a]) => a === "thumbs").length, 2);
});


// -- phase 5 part A: toolpaths (spec 18.4) ------------------------------------------------------

const TP_PLATE = (index, layers) => ({ index, layers: Array.from({ length: layers }, (_, i) => ({ z: 0.2 * (i + 1), number: i + 1, counts: [] })) });

function pathsStub(log = [], file = { simplified: false, plates: [TP_PLATE(1, 31), TP_PLATE(2, 5)] }) {
  const viewer = viewerStub(log);
  return {
    ...viewer,
    module: async () => {
      const m = await viewer.module();
      const mount = m.mount;
      return { ...m, mount: (canvas, model, opts) => {
        const h = mount(canvas, model, opts);
        log.push(["model", model.groups.length]);
        return { ...h, setLines: (lines) => log.push(["lines", lines]) };
      } };
    },
    toolpath: async () => ({
      parse: () => file,
      lines: (plate, opts) => ({ plate: plate.index, upTo: opts.upTo, ghost: Boolean(opts.ghost), hidden: [...(opts.hidden || [])].sort() }),
    }),
  };
}

const toolpathJob = (extra = {}) => sliced(8, { model_id: "j-8", toolpath: true, ...extra });

async function openPathsDetail(log, jobExtra = {}, file) {
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(pathsStub(log, file));
  mount(root, api);
  const s = flowState({ jobs: [toolpathJob(jobExtra)] });
  api.listeners[0](s);
  find(root, (n) => n.tag === "button" && n.props?.className === "pt-row-title")[0].props.onclick();
  return { api, root, s };
}

const segButton = (root, label) => find(root, (n) => n.tag === "button" && textNodes(n).includes(label) && /pt-seg/.test(n.props?.className || ""));
const lastLines = (log) => log.filter(([w]) => w === "lines").at(-1)[1];

test("view carries a job's toolpath flag", () => {
  const v = view(flowState({ jobs: [toolpathJob({ toolpath: 1700000000250 }), sliced(9)] }));
  assert.deepEqual(v.jobs.map((j) => j.toolpath), [1700000000250, null]);
});

test("a slice whose toolpaths failed says so, never that they come with a new slice", async () => {
  const { api, root } = await openPathsDetail([]);
  api.listeners[0](flowState({ jobs: [toolpathJob({ toolpath: false, toolpath_failed: true })] }));
  assert.equal(segButton(root, "Траектории").length, 0);
  assert.ok(textNodes(root).includes("Для этой нарезки траекторий нет"));
  assert.ok(!textNodes(root).includes("Траектории появятся после новой нарезки"));
});

test("a thinned file labels the layers with their real numbers", async () => {
  const log = [];
  const plate = { index: 1, layers: [1, 3, 5, 8].map((number) => ({ z: 0.2 * number, number, counts: [] })) };
  const { root, s, api } = await openPathsDetail(log, {}, { simplified: true, plates: [plate] });
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  assert.ok(plainText(textNodes(root)).includes("слой 8 из 8 · 1,6 мм"));
  const slider = find(root, (n) => n.tag === "input" && n.props.type === "range")[0];
  assert.equal(slider.props.max, "3");
  slider.props.oninput({ target: { value: "1" } });
  assert.ok(plainText(textNodes(root)).includes("слой 3 из 8 · 0,6 мм"));
});

test("a kit plate left out of the toolpaths says so, never shows another plate", async () => {
  const log = [];
  const kit = { kind: "kit", plates: [{ index: 1, minutes: 10, grams: 2, cost: 1 }, { index: 2, minutes: 20, grams: 3, cost: 2 }] };
  const { root, s, api } = await openPathsDetail(log, kit, { simplified: false, plates: [TP_PLATE(1, 31)] });
  api.listeners[0]({ ...s, files: [{ name: "model:j-8", key: "m1", at: 1 }] });
  await ticks();
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 2"))[0].props.onclick();
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 2 }, { name: "model:j-8", key: "m1", at: 1 }] });
  await ticks();
  const skipped = "Траектории стола 2 не построены: его G-code слишком большой.";
  assert.ok(textNodes(root).includes(skipped));
  assert.ok(!log.some(([w, l]) => w === "lines" && l?.plate === 1));
  assert.equal(find(root, (n) => n.tag === "input" && n.props.type === "range").length, 0);
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 1"))[0].props.onclick();  // the plate there still shows
  assert.deepEqual(lastLines(log), { plate: 1, upTo: 30, ghost: true, hidden: [] });
  assert.ok(!textNodes(root).includes(skipped));
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 2"))[0].props.onclick();
  assert.equal(lastLines(log), null);  // the lines of plate 1 go
  assert.ok(textNodes(root).includes(skipped));
});

test("a lost 3D context in Траектории offers to open the toolpaths again", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log);
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  log.filter(([w]) => w === "mount").at(-1)[1].onLost();
  assert.ok(textNodes(root).includes("Телефон выгрузил 3D, открой траектории снова."));
  const asked = api.requests.filter(([a]) => a === "toolpath").length;
  await find(root, (n) => n.tag === "button" && textNodes(n).includes("Повторить"))[0].props.onclick();
  assert.equal(api.requests.filter(([a]) => a === "toolpath").length, asked + 1);
});

test("the switch shows only for a sliced job with toolpaths, an older one says when they come", async () => {
  const { api, root } = await openPathsDetail([]);
  assert.equal(segButton(root, "Траектории").length, 1);
  assert.equal(segButton(root, "Модель").length, 1);
  api.listeners[0](flowState({ jobs: [toolpathJob({ toolpath: false })] }));
  assert.equal(segButton(root, "Траектории").length, 0);
  assert.ok(textNodes(root).includes("Траектории появятся после новой нарезки"));
});

test("Траектории asks the router once and draws the plate's layers in an empty model", async () => {
  const log = [];
  const { api, root, s } = await openPathsDetail(log);
  await segButton(root, "Траектории")[0].props.onclick();
  await segButton(root, "Траектории")[0].props.onclick();  // a second press asks nothing more
  assert.equal(api.requests.filter(([a]) => a === "toolpath").length, 1);
  assert.deepEqual(api.requests.find(([a]) => a === "toolpath")[1], { job_id: "8" });
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  assert.ok(log.some(([w, n]) => w === "model" && n === 0));
  assert.deepEqual(lastLines(log), { plate: 1, upTo: 30, ghost: true, hidden: [] });
  assert.ok(plainText(textNodes(root)).includes("слой 31 из 31 · 6,2 мм"));
  assert.ok(!textNodes(root).includes("упрощено"));
});

test("the slider, the toggle and the chips change the drawn lines", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log);
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  const slider = find(root, (n) => n.tag === "input" && n.props.type === "range")[0];
  assert.equal(slider.props.max, "30");
  slider.props.oninput({ target: { value: "12" } });
  await ticks();
  assert.deepEqual(lastLines(log), { plate: 1, upTo: 12, ghost: true, hidden: [] });
  assert.ok(plainText(textNodes(root)).includes("слой 13 из 31 · 2,6 мм"));
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Слои выше"))[0].props.onclick();
  assert.equal(lastLines(log).ghost, false);  // on by default: a tap hides the see-through layers above
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Поддержки"))[0].props.onclick();
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Заполнение"))[0].props.onclick();
  assert.deepEqual(lastLines(log).hidden, ["internal_solid_infill", "sparse_infill", "support"]);
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Поддержки"))[0].props.onclick();
  assert.deepEqual(lastLines(log).hidden, ["internal_solid_infill", "sparse_infill"]);
  assert.equal(lastLines(log).upTo, 12);
});

test("a kit opens the toolpaths of the plate chosen in the detail, and switches plates", async () => {
  const log = [];
  const kit = { kind: "kit", plates: [{ index: 1, minutes: 10, grams: 2, cost: 1 }, { index: 2, minutes: 20, grams: 3, cost: 2 }] };
  const { root, s, api } = await openPathsDetail(log, kit);
  api.listeners[0]({ ...s, files: [{ name: "model:j-8", key: "m1", at: 1 }] });
  await ticks();
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 2"))[0].props.onclick();
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 2 }, { name: "model:j-8", key: "m1", at: 1 }] });
  await ticks();
  assert.equal(lastLines(log).plate, 2);
  assert.equal(find(root, (n) => n.tag === "button" && textNodes(n).includes("Все")).length, 0);
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 1"))[0].props.onclick();
  assert.deepEqual(lastLines(log), { plate: 1, upTo: 30, ghost: true, hidden: [] });
});

test("a thinned file says упрощено, and Модель goes back to the model", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log, {}, { simplified: true, plates: [TP_PLATE(1, 3)] });
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  assert.ok(textNodes(root).includes("упрощено"));
  await segButton(root, "Модель")[0].props.onclick();
  assert.ok(log.some(([w]) => w === "destroy"));
  assert.ok(api.requests.filter(([a, v]) => a === "model" && v.id === "j-8").length >= 2);
  assert.equal(find(root, (n) => n.tag === "input" && n.props.type === "range").length, 0);
});

test("Back from the toolpaths destroys the viewer", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log);
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  log.length = 0;
  api.backs.at(-1)();
  assert.deepEqual(log, [["destroy"]]);
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-hero")).length, 1);
});

test("a refused toolpath answer is shown", async () => {
  const { api, root } = backApi();
  api.request = async (action) => (action === "toolpath" ? { error: "траекторий нет, нарежь заново" } : { text: "ok" });
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(pathsStub([]));
  mount(root, api);
  api.listeners[0](flowState({ jobs: [toolpathJob()] }));
  find(root, (n) => n.tag === "button" && n.props?.className === "pt-row-title")[0].props.onclick();
  await segButton(root, "Траектории")[0].props.onclick();
  assert.ok(textNodes(root).includes("траекторий нет, нарежь заново"));
});


test("a re-slice while the toolpaths are open goes back to the model, never keeps the old paths", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log);
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  const models = api.requests.filter(([a]) => a === "model").length;
  api.listeners[0](flowState({ jobs: [toolpathJob({ status: "slicing", toolpath: false })] }));
  await ticks();
  assert.equal(api.requests.filter(([a]) => a === "model").length, models + 1);
  assert.equal(find(root, (n) => n.tag === "input" && n.props.type === "range").length, 0);
  assert.ok(log.some(([w]) => w === "destroy"));
});


test("the slider draws once per frame, with the last value", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log);
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  const before = log.filter(([w]) => w === "lines").length;
  const slider = find(root, (n) => n.tag === "input" && n.props.type === "range")[0];
  for (const value of ["3", "4", "5"]) slider.props.oninput({ target: { value } });
  assert.ok(plainText(textNodes(root)).some((t) => t.startsWith("слой 6 из 31")));  // the label follows at once
  await ticks();
  const after = log.filter(([w]) => w === "lines");
  assert.equal(after.length, before + 1);
  assert.equal(after.at(-1)[1].upTo, 5);
});

test("new toolpaths of the same job (a re-slice done while away) send the view back to the model", async () => {
  const log = [];
  const { root, s, api } = await openPathsDetail(log, { toolpath: 5 });
  await segButton(root, "Траектории")[0].props.onclick();
  api.listeners[0]({ ...s, files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  const models = api.requests.filter(([a]) => a === "model").length;
  api.listeners[0]({ ...flowState({ jobs: [toolpathJob({ toolpath: 6 })] }), files: [{ name: "toolpath:8", key: "t1", at: 1 }] });
  await ticks();
  assert.equal(api.requests.filter(([a]) => a === "model").length, models + 1);
  assert.equal(find(root, (n) => n.tag === "input" && n.props.type === "range").length, 0);
});

test("mount survives a state handed over at once, as the real api does with a cached state", async () => {
  // The chat shell calls onState's listener inside onState when it already holds a state, so the
  // first draw runs in the middle of mount: helpers it calls must exist by then (no TDZ error).
  const { api, root } = fakeApi();
  const s = state("IDLE", { jobs: [{ id: 7, name: "b", status: "sliced", plates: [{ index: 1, minutes: 5, grams: 1, cost: 2 }] }] });
  api.onState = function (fn) { this.listeners.push(fn); fn(s); };
  const { mount } = await import("../../multiclaude/addon/relay-public/print.js");
  assert.doesNotThrow(() => mount(root, api));
});

test("a sliced kit's detail: a row per plate with icon buttons, and the print bar for the first plate", async () => {
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  const job = { id: 9, name: "flakes", kind: "kit", status: "sliced", plates: [
    { index: 1, minutes: 119, grams: 19, cost: 40 }, { index: 2, minutes: 121, grams: 19, cost: 41 }], slot: null, goal: null };
  api.listeners[0](flowState({ jobs: [job] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  const rows = find(root, (n) => (n.props?.className || "").split(" ").includes("pt-plate-row"));
  assert.equal(rows.length, 2);
  assert.ok(find(rows[1], (n) => n.tag === "button" && n.props["aria-label"] === "Печатать стол 2").length);
  const bar = find(root, (n) => n.tag === "button" && textNodes(n).includes("Печатать стол 1"));
  assert.equal(bar.length, 1);
  await bar[0].props.onclick();
  assert.ok(api.requests.some(([a, v]) => a === "prepare" && v.job_id === "9" && v.plate === "1"));
});

test("a model opened from Модели shows its job the same way as the job itself", async () => {
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  const job = { id: 9, name: "lamp", kind: "kit", status: "sliced", model_id: SRV, slot: null, goal: null,
    plates: [{ index: 1, minutes: 119, grams: 19, cost: 40 }, { index: 2, minutes: 121, grams: 19, cost: 41 }] };
  api.listeners[0](flowState({ jobs: [job] }));
  await find(root, (n) => n.tag === "button" && n.children.includes("Модели") && /pt-seg/.test(n.props.className || ""))[0].props.onclick();
  find(root, (n) => n.tag === "button" && /pt-cell/.test(n.props?.className || "") && textNodes(n).includes("lamp"))[0].props.onclick();
  assert.equal(find(root, (n) => (n.props?.className || "").split(" ").includes("pt-plate-row")).length, 2);
  assert.equal(find(root, (n) => n.tag === "button" && textNodes(n).includes("Печатать стол 1")).length, 1);
});

test("the print bar follows the plate picked in the viewer", async () => {
  const log = [];
  const kit = { kind: "kit", plates: [{ index: 1, minutes: 10, grams: 2, cost: 1 }, { index: 2, minutes: 20, grams: 3, cost: 2 }] };
  const { root, s, api } = await openPathsDetail(log, kit);
  api.listeners[0]({ ...s, files: [{ name: "model:j-8", key: "m1", at: 1 }] });
  await ticks();
  const bar = () => find(root, (n) => n.tag === "button" && /pt-bar-main/.test(n.props?.className || ""))[0];
  assert.ok(textNodes(bar()).includes("Печатать стол 1"));
  find(root, (n) => n.tag === "button" && textNodes(n).includes("Стол 2"))[0].props.onclick();
  assert.ok(textNodes(bar()).includes("Печатать стол 2"));
  await bar().props.onclick();
  assert.deepEqual(api.requests.filter(([a]) => a === "prepare").at(-1), ["prepare", { job_id: "8", plate: "2" }]);
});

test("a blocked print disables the plate row's print button too", async () => {
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  const job = { id: 9, name: "flakes", kind: "kit", status: "sliced", slot: null, goal: null,
    plates: [{ index: 1, minutes: 119, grams: 19, cost: 40 }, { index: 2, minutes: 121, grams: 19, cost: 41 }] };
  api.listeners[0](flowState({ jobs: [job], pending: [{ message_id: "1", kind: "start", text: "t", labels: ["a"] }] }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  const rowPrint = find(root, (n) => n.tag === "button" && n.props["aria-label"] === "Печатать стол 2")[0];
  assert.equal(rowPrint.props.disabled, true);
});

test("after a cancelled print (FAILED) a kit's plate buttons and print bar stay enabled", async () => {
  // The service starts from IDLE, FINISH and FAILED: the tab once allowed only IDLE and FINISH, so
  // after a cancel every print button was dead while the chat's confirmation still worked.
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  const job = { id: 14, name: "hex-spool", kind: "kit", status: "sliced", slot: null, goal: null,
    plates: [{ index: 1, minutes: 232, grams: 85, cost: 102 }, { index: 2, minutes: 257, grams: 87, cost: 108 }] };
  api.listeners[0](flowState({ jobs: [job], status: { gcode_state: "FAILED", job_name: "hex-spool-14-kit", hms: [] } }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  const rowPrint = find(root, (n) => n.tag === "button" && n.props["aria-label"] === "Печатать стол 2")[0];
  assert.equal(rowPrint.props.disabled, false);
  const bar = find(root, (n) => n.tag === "button" && /pt-bar-main/.test(n.props?.className || ""))[0];
  assert.equal(bar.props.disabled, false);
  await rowPrint.props.onclick();
  assert.deepEqual(api.requests.filter(([a]) => a === "prepare").at(-1), ["prepare", { job_id: "14", plate: "2" }]);
});

test("while printing a kit's plate buttons and print bar are disabled", async () => {
  const { api, root } = backApi();
  const { mount, setViewerHooks } = await import("../../multiclaude/addon/relay-public/print.js");
  setViewerHooks(viewerStub());
  mount(root, api);
  const job = { id: 14, name: "hex-spool", kind: "kit", status: "sliced", slot: null, goal: null,
    plates: [{ index: 1, minutes: 232, grams: 85, cost: 102 }, { index: 2, minutes: 257, grams: 87, cost: 108 }] };
  api.listeners[0](flowState({ jobs: [job], status: { gcode_state: "RUNNING", remaining_min: 30, hms: [] } }));
  find(root, (n) => n.tag === "button" && n.children.includes("Открыть"))[0].props.onclick();
  assert.equal(find(root, (n) => n.tag === "button" && n.props["aria-label"] === "Печатать стол 2")[0].props.disabled, true);
  assert.equal(find(root, (n) => n.tag === "button" && /pt-bar-main/.test(n.props?.className || ""))[0].props.disabled, true);
});
