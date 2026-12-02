// The slot controls and the drying cards that «Принтер» keeps from spools.js (design 2026-11-28, sections 16, 17).
// The «Склад» list and card moved to the tab (tests/tab/stock.test.mjs). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { dryView, pickerView, slotView, stepDry } from "../../multiclaude/addon/relay-public/spools.js";
import { mountLegacy, view } from "../../multiclaude/addon/relay-public/legacy-print.js";

/* The shell drives one legacy instance: mounted once, its segment switched with show(). */
let legacy = null;
function mount(root, api, options) {
  legacy = mountLegacy(root, api, "printer", options);
  return legacy;
}
const segment = (id) => legacy.show(id);

const spool = (id, extra = {}) => ({ id, brand: "SUNLU", material: "PETG", key: "Generic PETG", label: "PETG",
  color_name: "синий", color_hex: "#1E4FC8", net_g: 1000, remaining_g: 640, price: 700, currency: "UAH",
  active: true, slot: null, ...extra });
const inv = (spools, extra = {}) => ({ spools, materials: [{ key: "Generic PETG", label: "PETG", type: "PETG" },
  { key: "Generic PLA", label: "PLA", type: "PLA" }], defaults: { "Generic PLA": { brand: "Kingroon", price: 500, net_g: 1000 } }, ...extra });


test("picker puts free matching material first", () => {
  const data = inv([spool(1, { material: "PLA", label: "PLA" }), spool(2), spool(3, { slot: 4 }), spool(9, { active: false })]);
  const rows = pickerView(data, { trayType: "PETG", spoolId: null });
  assert.deepEqual(rows.map((r) => r.id), [2, 1, 3]);
  assert.equal(rows[2].from, "из слота 4");
  assert.deepEqual(pickerView(data, { trayType: "PETG", spoolId: 2 }).map((r) => r.id), [1, 3]);
});

const slot = (extra = {}) => ({ number: 2, spoolId: 12, spoolTitle: "PETG синий", trayType: "PETG", present: true,
  ask: false, differs: false, inUse: false, ...extra });

test("slot offers send only when differs and idle", () => {
  assert.ok(slotView(slot({ differs: true }), "IDLE").actions.includes("send"));
  assert.ok(!slotView(slot({ differs: true }), "RUNNING").actions.includes("send"));
  assert.equal(slotView(slot({ differs: true }), "RUNNING").note, "«Отправить на принтер» появится после печати");
  assert.ok(!slotView(slot(), "IDLE").actions.includes("send"));
});

test("slot in use while printing offers nothing", () => {
  const sv = slotView(slot({ inUse: true }), "RUNNING");
  assert.deepEqual(sv.actions, []);
  assert.equal(sv.note, "Слот печатает сейчас");
});

test("question with mapping offers same", () => {
  const sv = slotView(slot({ ask: true }), "IDLE");
  assert.equal(sv.question, "Вставили катушку. Это №12 PETG синий?");
  assert.deepEqual(sv.actions.slice(0, 2), ["same", "put"]);
  const none = slotView(slot({ ask: true, spoolId: null }), "IDLE");
  assert.equal(none.question, "Вставили катушку. Какая это?");
  assert.ok(!none.actions.includes("same") && none.actions.includes("empty"));
});

// -- the host page --------------------------------------------------------------------------------


function fakeApi() {
  const node = (tag, props = {}, ...children) => {
    const n = { tag, props, children: [], hidden: props.hidden, style: {}, value: props.value, remove() {},
      append(...c) { this.children.push(...c.flat().filter((x) => x !== null && x !== undefined && x !== false)); },
      replaceChildren(...c) { this.children = c.flat().map((x) => (x === null ? "null" : x)).filter((x) => x !== undefined && x !== false); } };
    n.append(...children);
    return n;
  };
  // view(): the shell's api.view, answering the stock list (stock) or rejecting with the router's error (refuse)
  const api = { el: node, listeners: [], requests: [], toasts: [], views: [], stock: null, refuse: null,
    onState(fn) { this.listeners.push(fn); },
    async request(action, values) { this.requests.push([action, values]); return { text: "ok" }; },
    async view(name, params = {}) { this.views.push([name, params]); if (this.refuse) throw this.refuse; return this.stock; },
    toast(t) { this.toasts.push(t); } };
  return { api, root: node("div") };
}

function find(n, pred, out = []) {
  if (n && typeof n === "object") {
    if (pred(n)) out.push(n);
    for (const c of n.children || []) find(c, pred, out);
  }
  return out;
}
const button = (root, label) => find(root, (n) => n.tag === "button" && n.children.some((c) => c === label))[0];
const texts = (root) => find(root, () => true).flatMap((n) => n.children.filter((c) => typeof c === "string"));

function state(gcode, slots) {
  return { snapshot: { status: { gcode_state: gcode, hms: [] }, printer: { stoppable_states: ["PAUSE", "PREPARE", "RUNNING"] },
    slots, jobs: [], history: [], pending: [], notes: [], currency: { code: "UAH", symbol: "грн" } },
  updated: 1, down: null };
}
const snapSlot = (n, extra = {}) => ({ slot: n, tray_type: "PETG", color_rgba: "1E4FC8FF", present: true, ask: false, differs: false,
  spool: { id: 12, material: "PETG", color_name: "синий", color_hex: "#1E4FC8", remaining_g: 640 }, ...extra });

test("view gives each slot its question and a removed spool", () => {
  const v = view(state("IDLE", [snapSlot(1, { ask: true }), snapSlot(2, { present: false, tray_type: null })]));
  assert.equal(v.slots[0].ask, true);
  assert.ok(v.slots[0].chip.startsWith("❓"));
  assert.equal(v.slots[1].chip, "пусто · №12 вынута");
  assert.equal(v.slots[0].number, 1);
  assert.deepEqual(v.idleStates, ["IDLE", "FINISH", "FAILED"]);
});

test("a slot with a question answers with the same spool", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { ask: true })]));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  await button(root, "Да, она").props.onclick();
  assert.deepEqual(api.requests.at(-1), ["slot", { slot: "2", spool_id: "12" }]);
});

test("send to the printer only when it differs and the printer is idle", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("RUNNING", [snapSlot(2, { differs: true })]));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  assert.equal(button(root, "Отправить на принтер"), undefined);
  api.listeners[0](state("IDLE", [snapSlot(2, { differs: true })]));
  await button(root, "Отправить на принтер").props.onclick();
  assert.deepEqual(api.requests.at(-1), ["slotsend", { slot: "2" }]);
});

const chip = (root) => find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0];
const pickRows = (root) => find(root, (n) => n.props?.className === "sp-row");

test("putting a spool asks the stock view and puts the picked one", async () => {
  const { api, root } = fakeApi();
  api.stock = inv([spool(7)]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  chip(root).props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  assert.deepEqual(api.views, [["spools", {}]]);
  assert.ok(!api.requests.some(([a]) => a === "spools"), "the old pushed-inventory action is not used");
  await pickRows(root)[0].props.onclick();
  assert.deepEqual(api.requests.at(-1), ["slot", { slot: "2", spool_id: "7" }]);
});

test("the picker shows a loading line, never an empty list, until the stock view answers", async () => {
  const { api, root } = fakeApi();
  let answer;
  api.view = function (name, params) { this.views.push([name, params]); return new Promise((resolve) => { answer = resolve; }); };
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  chip(root).props.onclick();
  const loading = button(root, "Поставить катушку").props.onclick();
  assert.equal(api.views.length, 1);
  assert.ok(texts(root).includes("Загружаю катушки…"));
  assert.ok(!texts(root).some((t) => t.startsWith("На складе нет свободных")));
  assert.equal(pickRows(root).length, 0);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));  // a poll while loading keeps the line
  assert.ok(texts(root).includes("Загружаю катушки…"));
  answer(inv([spool(7), spool(8)]));
  await loading;
  assert.ok(!texts(root).includes("Загружаю катушки…"));
  assert.equal(pickRows(root).length, 2);
});

test("the picker shows the router's error when the stock view fails", async () => {
  const { api, root } = fakeApi();
  api.refuse = "Сервис печати не отвечает.";
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  chip(root).props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  assert.ok(texts(root).includes("Сервис печати не отвечает."));
  assert.equal(pickRows(root).length, 0);
  api.refuse = null;
  api.stock = inv([spool(7)]);
  await button(root, "Повторить").props.onclick();
  assert.equal(pickRows(root).length, 1);
});

test("an empty stock says so once it is loaded", async () => {
  const { api, root } = fakeApi();
  api.stock = inv([spool(9, { active: false })]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  chip(root).props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  assert.ok(texts(root).includes("На складе нет свободных катушек. Добавь на странице «Склад»."));
});

test("closing the picker asks nothing", async () => {
  const { api, root } = fakeApi();
  api.stock = inv([spool(7)]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  chip(root).props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  assert.equal(api.views.length, 1);
  assert.equal(pickRows(root).length, 0);
});

const holds7 = (api) => api.listeners[0](state("IDLE", [snapSlot(2, { spool: { id: 7, material: "PETG", color_name: "синий", color_hex: "#1E4FC8", remaining_g: 640 } })]));

/* Opens slot 2's picker and puts №7. */
async function put7(root) {
  chip(root).props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  await pickRows(root)[0].props.onclick();
}

test("a put that answers with tips shows the first one under the slot", async () => {
  const { api, root } = fakeApi();
  const TIP = "Если открыта дольше 48 часов, посуши 4-6 часов перед печатью.";
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "slot" ? { text: "Слот 2: №7 сохранена.", data: { tips: [TIP, "Второй совет."] } } : { text: "ok" }; };
  api.stock = inv([spool(7)]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  chip(root).props.onclick();
  assert.ok(!texts(root).some((t) => t.startsWith("Совет")));
  await button(root, "Поставить катушку").props.onclick();
  await pickRows(root)[0].props.onclick();
  holds7(api);  // the state refresh that follows a put
  const line = find(root, (n) => n.props?.className === "sp-tip")[0];
  assert.deepEqual(line.children, [`Совет: ${TIP}`]);  // text node, not markup
  assert.ok(!texts(root).includes("Второй совет."));
  assert.ok(!line.children.join("").match(/[;—]/));
});

test("a duplicate tap while a put runs does not wipe the shown tip", async () => {
  const { api, root } = fakeApi();
  let slow = false;
  api.request = async function (action, values) { this.requests.push([action, values]);
    if (slow) await new Promise((r) => setTimeout(r, 20));
    return action === "slot" ? { text: "ok", data: { tips: ["Совет один."] } } : { text: "ok" }; };
  api.stock = inv([spool(7)]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  await put7(root);
  slow = true;
  await button(root, "Поставить катушку").props.onclick();
  const pick = pickRows(root)[0];
  const first = pick.props.onclick();
  await pick.props.onclick();  // the same press again while the first runs: ask answers undefined
  await first;
  holds7(api);
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 1);
});

test("the tip goes away when the slot is emptied by other means", async () => {
  const { api, root } = fakeApi();
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "slot" ? { text: "ok", data: { tips: ["Совет один."] } } : { text: "ok" }; };
  api.stock = inv([spool(7)]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  await put7(root);
  holds7(api);
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 1);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));  // emptied elsewhere
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 0);
});

test("a put without tips shows no tip line", async () => {
  const { api, root } = fakeApi();
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "slot" ? { text: "Слот 2: №7 сохранена." } : { text: "ok" }; };
  api.stock = inv([spool(7)]);
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })]));
  await put7(root);
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 0);
});

test("picker rows at least 44 px, the stock list's code and CSS are gone", () => {
  const source = readFileSync(new URL("../../multiclaude/addon/relay-public/spools.js", import.meta.url), "utf8");
  assert.match(source, /\.sp-row[^{]*\{[^}]*min-height:\s*44px/);
  for (const gone of ["sp-input", "sp-chips", "sp-palette", "sp-number", "inventoryView", "newSpoolDraft", "PALETTE", "state()"]) {
    assert.ok(!source.includes(gone), gone);
  }
});

test("spools.js under 60 KB gzip and 100 KB raw", () => {
  const source = readFileSync(new URL("../../multiclaude/addon/relay-public/spools.js", import.meta.url));
  assert.ok(gzipSync(source).length < 60 * 1024 && source.length < 100 * 1024);
});

test("legacy has no Склад page of its own: the shell's stock screen is shown", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(1)]));
  await segment("spools");
  assert.ok(!api.requests.some(([a]) => a === "spools"));
  assert.ok(!texts(root).includes("Слоты"));
  assert.equal(button(root, "+ Новая катушка"), undefined);
  await segment("printer");
  assert.ok(texts(root).includes("Слоты"));
});

test("the external spool keeps its in-use marker while printing", () => {
  const s = state("RUNNING", [snapSlot("external", { present: false, tray_type: "PLA" })]);
  s.snapshot.status.slot_in_use = "external";
  const [ext] = view(s).slots;
  assert.equal(ext.inUse, true);
  assert.deepEqual(slotView(ext, "RUNNING").actions, []);
});

test("the external holder is never «вынута»: it has no sensor", () => {
  const [ext] = view(state("IDLE", [snapSlot("external", { present: false, tray_type: null, differs: true })])).slots;
  assert.ok(!ext.chip.includes("вынута"));
  assert.ok(slotView(ext, "IDLE").actions.includes("send"));
});

test("a saved slot while printing never promises an automatic send", () => {
  const note = slotView(slot({ differs: true }), "RUNNING").note;
  assert.ok(!note.includes("отправлю"), note);
});


// -- AMS drying (design 17.5) ---------------------------------------------------------------------

const RANGE = { temp_min: 45, temp_max: 65, hours_max: 24 };
const ams = (extra = {}) => ({ unit: 1, status: "off", minutes_left: 0, temp: null, hours: null, filament: null, reasons: [],
  why: null, starting: false, ignored: null, preset: { type: "PETG", temp: 65, hours: 12 }, ...extra });

test("drying card shows time left and target", () => {
  const d = dryView(ams({ status: "drying", minutes_left: 460, temp: 65, hours: 12, filament: "PETG" }), "IDLE");
  assert.equal(d.word, "Сушит");
  assert.equal(d.line, "PETG · 65 °C · ещё 7 ч 40 мин");
  assert.deepEqual(d.actions, ["stop"]);
});

test("start offered only when idle", () => {
  assert.deepEqual(dryView(ams(), "IDLE").actions, ["open"]);
  const busy = dryView(ams(), "RUNNING");
  assert.deepEqual(busy.actions, []);
  assert.equal(busy.note, "Во время печати сушка недоступна");
});

test("printer reason in Russian blocks the start", () => {
  const d = dryView(ams({ reasons: [3], why: "Филамент в выходе AMS: выгрузи его" }), "IDLE");
  assert.deepEqual(d.actions, []);
  assert.equal(d.note, "Филамент в выходе AMS: выгрузи его");
});

test("a start the printer ignored says so and can be tried again", () => {
  const d = dryView(ams({ ignored: "Принтер не принял команду сушки." }), "IDLE");
  assert.equal(d.note, "Принтер не принял команду сушки.");
  assert.deepEqual(d.actions, ["open"]);
  assert.deepEqual(dryView(ams({ starting: true }), "IDLE").actions, []);
  assert.equal(dryView(ams({ starting: true }), "IDLE").word, "Запускаю сушку…");
});

test("cooling can be stopped", () => {
  assert.equal(dryView(ams({ status: "cooling" }), "IDLE").word, "Остывает");
  assert.deepEqual(dryView(ams({ status: "cooling" }), "IDLE").actions, ["stop"]);
});

test("steppers stay in range", () => {
  assert.deepEqual(stepDry({ temp: 65, hours: 12 }, "temp", 5, RANGE), { temp: 65, hours: 12 });
  assert.deepEqual(stepDry({ temp: 50, hours: 12 }, "temp", -5, RANGE), { temp: 45, hours: 12 });
  assert.deepEqual(stepDry({ temp: 45, hours: 12 }, "temp", -5, RANGE), { temp: 45, hours: 12 });
  assert.deepEqual(stepDry({ temp: 45, hours: 24 }, "hours", 1, RANGE), { temp: 45, hours: 24 });
  assert.deepEqual(stepDry({ temp: 45, hours: 1 }, "hours", -1, RANGE), { temp: 45, hours: 1 });
});

function dryState(gcode, entries, range = RANGE) {
  const s = state(gcode, [snapSlot(1)]);
  s.snapshot.ams = entries;
  s.snapshot.printer.ams_drying = range;
  return s;
}

test("the drying card starts with the preset values as strings", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](dryState("IDLE", [ams()]));
  button(root, "Сушка").props.onclick();
  button(root, "−5 °C").props.onclick();
  await button(root, "Начать сушку").props.onclick();
  assert.deepEqual(api.requests.at(-1), ["dry", { unit: "1", temp: "60", hours: "12" }]);
});

test("stop asks once", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](dryState("IDLE", [ams({ status: "drying", minutes_left: 30, temp: 65 })]));
  button(root, "Остановить").props.onclick();
  assert.ok(!api.requests.some(([a]) => a === "drystop"));
  await button(root, "Точно остановить?").props.onclick();
  assert.deepEqual(api.requests.at(-1), ["drystop", { unit: "1" }]);
});

test("no drying card without ams_drying", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](dryState("IDLE", [], null));
  assert.equal(button(root, "Сушка"), undefined);
  assert.ok(!texts(root).includes("Сушка AMS"));
});

// -- deferred review findings ---------------------------------------------------------------------

test("a spool in two places shows both in the picker", () => {
  const data = inv([spool(4, { slot: 0, slots: [3, 0] }), spool(5, { slot: 2, slots: [2] })]);
  assert.equal(pickerView(data, { trayType: "PETG", spoolId: null }).find((r) => r.id === 4).from, "из слота 3 и с внешней катушки");
});

test("stopping reads «Останавливается» and offers no stop", () => {
  const d = dryView(ams({ status: "stopping" }), "IDLE");
  assert.equal(d.word, "Останавливается");
  assert.deepEqual(d.actions, []);
});

test("offline or unknown printer gives its own reason, not the print one", () => {
  const offline = dryView(ams(), "IDLE", undefined, "disconnected");
  assert.equal(offline.note, "Принтер не на связи");
  assert.deepEqual(offline.actions, []);
  const unknown = dryView(ams(), "UNKNOWN", undefined, "connected");
  assert.equal(unknown.note, "Нет данных от принтера");
  assert.deepEqual(unknown.actions, []);
  assert.equal(dryView(ams(), "RUNNING", undefined, "connected").note, "Во время печати сушка недоступна");
});

test("the drying card passes the printer's link", () => {
  const s = dryState("IDLE", [ams()]);
  s.snapshot.status.link = "disconnected";
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](s);
  assert.ok(texts(root).includes("Принтер не на связи"));
  assert.equal(button(root, "Сушка"), undefined);
});

test("the stop button is off while the service is down", () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0]({ ...dryState("IDLE", [ams({ status: "drying", minutes_left: 30 })]), down: "Сервис печати не отвечает" });
  assert.equal(button(root, "Остановить").props.disabled, true);
  api.listeners[0](dryState("IDLE", [ams({ status: "drying", minutes_left: 30 })]));
  assert.equal(Boolean(button(root, "Остановить").props.disabled), false);
});
