// The Склад page and the slot controls (design 2026-11-28, section 16). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { changedValues, draftOf, dryView, fullSpool, inventoryView, newSpoolDraft, pickerView, slotView, stepDry, weighView, PALETTE }
  from "../../multiclaude/addon/relay-public/spools.js";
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

test("inventory rows sort slotted first", () => {
  const v = inventoryView(inv([spool(1), spool(2, { slot: 3 }), spool(5), spool(4, { slot: 1 })]));
  assert.deepEqual(v.rows.map((r) => r.id), [4, 2, 5, 1]);
  assert.equal(v.rows[0].slot, "Слот 1");
  assert.equal(v.rows[2].slot, "на складе");
});

test("search matches number brand colour", () => {
  const all = inv([spool(12), spool(7, { brand: "Elegoo", color_name: "белый" })]);
  assert.deepEqual(inventoryView(all, { search: "№12" }).rows.map((r) => r.id), [12]);
  assert.deepEqual(inventoryView(all, { search: "12" }).rows.map((r) => r.id), [12]);
  assert.deepEqual(inventoryView(all, { search: "elegoo" }).rows.map((r) => r.id), [7]);
  assert.deepEqual(inventoryView(all, { search: "БЕЛ" }).rows.map((r) => r.id), [7]);
  assert.deepEqual(inventoryView(all, { material: "PLA" }).rows, []);
});

test("left text and percent", () => {
  const [row] = inventoryView(inv([spool(1)])).rows;
  assert.equal(row.left, "640 из 1000 г");
  assert.equal(row.pct, 64);
  assert.equal(row.number, "№1");
});

test("no inventory yet means loading", () => {
  assert.equal(inventoryView(null).loading, true);
});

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

test("new spool prefills from defaults of the material", () => {
  assert.deepEqual(newSpoolDraft(inv([]), "Generic PLA"),
    { material: "Generic PLA", brand: "Kingroon", price: "500", net_g: "1000", color_hex: "#FFFFFF", color_name: "белый" });
  assert.equal(newSpoolDraft(inv([]), "Generic PETG").brand, "");
});

test("full spool sets remaining to net", () => {
  assert.equal(fullSpool({ net_g: "750", remaining_g: "10" }).remaining_g, "750");
});

test("an edit sends only what changed, a new spool everything but the remaining", () => {
  const s = spool(4);
  const d = { ...draftOf(s), remaining_g: "500" };
  assert.deepEqual(changedValues(d, s), { id: "4", remaining_g: "500" });
  const fresh = changedValues(newSpoolDraft(inv([]), "Generic PLA"), null);
  assert.equal(fresh.material, "Generic PLA");
  assert.ok(!("remaining_g" in fresh) && !("id" in fresh));
  for (const v of Object.values(fresh)) assert.equal(typeof v, "string");
});

test("the palette has 16 named colours", () => {
  assert.equal(PALETTE.length, 16);
  for (const p of PALETTE) assert.match(p.hex, /^#[0-9A-F]{6}$/);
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
  const api = { el: node, listeners: [], requests: [], toasts: [],
    onState(fn) { this.listeners.push(fn); },
    async request(action, values) { this.requests.push([action, values]); return { text: "ok" }; },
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

function state(gcode, slots, spools = null) {
  return { snapshot: { status: { gcode_state: gcode, hms: [] }, printer: { stoppable_states: ["PAUSE", "PREPARE", "RUNNING"] },
    slots, jobs: [], history: [], pending: [], notes: [], currency: { code: "UAH", symbol: "грн" } },
  updated: 1, down: null, ...(spools ? { spools } : {}) };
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

test("the Склад segment asks for the inventory and draws it", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(1)], inv([spool(12, { slot: 1 })])));
  await segment("spools");
  assert.deepEqual(api.requests.at(-1), ["spools", {}]);
  assert.ok(texts(root).includes("№12"));
  assert.ok(!texts(root).includes("null"));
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

test("putting a spool asks for the inventory and puts the picked one", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })], inv([spool(7)])));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  assert.deepEqual(api.requests.at(-1), ["spools", {}]);
  const pick = find(root, (n) => n.props?.className === "sp-row")[0];
  await pick.props.onclick();
  assert.deepEqual(api.requests.at(-1), ["slot", { slot: "2", spool_id: "7" }]);
});

const holds7 = (api) => api.listeners[0](state("IDLE", [snapSlot(2, { spool: { id: 7, material: "PETG", color_name: "синий", color_hex: "#1E4FC8", remaining_g: 640 } })], inv([spool(7)])));

test("a put that answers with tips shows the first one under the slot", async () => {
  const { api, root } = fakeApi();
  const TIP = "Если открыта дольше 48 часов, посуши 4-6 часов перед печатью.";
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "slot" ? { text: "Слот 2: №7 сохранена.", tips: [TIP, "Второй совет."] } : { text: "ok" }; };
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })], inv([spool(7)])));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  assert.ok(!texts(root).some((t) => t.startsWith("Совет")));
  await button(root, "Поставить катушку").props.onclick();
  await find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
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
    return action === "slot" ? { text: "ok", tips: ["Совет один."] } : { text: "ok" }; };
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })], inv([spool(7)])));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  await find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  slow = true;
  const again = button(root, "Поставить катушку");
  await again.props.onclick();
  const pick = find(root, (n) => n.props?.className === "sp-row")[0];
  const first = pick.props.onclick();
  await pick.props.onclick();  // the same press again while the first runs: ask answers undefined
  await first;
  holds7(api);
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 1);
});

test("the tip goes away when the slot is emptied by other means", async () => {
  const { api, root } = fakeApi();
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "slot" ? { text: "ok", tips: ["Совет один."] } : { text: "ok" }; };
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })], inv([spool(7)])));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  await find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  holds7(api);
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 1);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })], inv([spool(7)])));  // emptied elsewhere
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 0);
});

test("a put without tips shows no tip line", async () => {
  const { api, root } = fakeApi();
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "slot" ? { text: "Слот 2: №7 сохранена.", tips: [] } : { text: "ok" }; };
  mount(root, api);
  api.listeners[0](state("IDLE", [snapSlot(2, { spool: null })], inv([spool(7)])));
  find(root, (n) => n.props?.className?.startsWith?.("pt-chip"))[0].props.onclick();
  await button(root, "Поставить катушку").props.onclick();
  await find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  assert.equal(find(root, (n) => n.props?.className === "sp-tip").length, 0);
});

test("a new spool is sent as strings and shows its number", async () => {
  const { api, root } = fakeApi();
  api.request = async function (action, values) { this.requests.push([action, values]);
    return action === "spool" ? { text: "Катушка №13 добавлена. Напиши №13 на катушке." } : { text: "ok" }; };
  mount(root, api);
  api.listeners[0](state("IDLE", [], inv([])));
  await segment("spools");
  button(root, "+ Новая катушка").props.onclick();
  await button(root, "Добавить").props.onclick();
  const [action, values] = api.requests.at(-1);
  assert.equal(action, "spool");
  for (const v of Object.values(values)) assert.equal(typeof v, "string");
  assert.ok(texts(root).includes("№13"));
});

test("retiring asks once before it sends", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [], inv([spool(4, { slot: 2 })])));
  await segment("spools");
  find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  button(root, "Убрать со склада").props.onclick();
  assert.ok(!api.requests.some(([a]) => a === "spool"));
  await button(root, "Убрать №4? Она уйдёт из слота 2").props.onclick();
  assert.deepEqual(api.requests.at(-1), ["spool", { id: "4", active: "0" }]);
});

test("buttons and rows at least 44 px", () => {
  const css = readFileSync(new URL("../../multiclaude/addon/relay-public/spools.js", import.meta.url), "utf8");
  for (const cls of ["sp-input", "sp-chip", "sp-row", "sp-pick", "sp-color"]) {
    assert.match(css, new RegExp(String.raw`\.${cls}[^{]*\{[^}]*min-height:\s*44px`), cls);
  }
});

test("spools.js under 60 KB gzip and 100 KB raw", () => {
  const source = readFileSync(new URL("../../multiclaude/addon/relay-public/spools.js", import.meta.url));
  assert.ok(gzipSync(source).length < 60 * 1024 && source.length < 100 * 1024);
});

test("retired spools show only with «Показать убранные»", () => {
  const data = inv([spool(1), spool(2, { active: false })]);
  assert.deepEqual(inventoryView(data).rows.map((r) => r.id), [1]);
  assert.deepEqual(inventoryView({ ...data, all: true }).rows.map((r) => r.id), [2, 1]);
});

test("a new spool starts on the newest spool's material", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [], inv([spool(3), spool(9, { key: "Generic PLA", label: "PLA" })])));
  await segment("spools");
  button(root, "+ Новая катушка").props.onclick();
  await button(root, "Добавить").props.onclick();
  assert.equal(api.requests.at(-1)[1].material, "Generic PLA");
  assert.equal(api.requests.at(-1)[1].brand, "Kingroon");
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

test("a trimmed inventory says how many it shows", () => {
  const v = inventoryView({ ...inv([spool(3), spool(4)]), total: 300 });
  assert.equal(v.hidden, 298);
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

test("a spool in two places shows both", () => {
  const data = inv([spool(4, { slot: 0, slots: [3, 0] }), spool(5, { slot: 2, slots: [2] })]);
  const rows = inventoryView(data).rows;
  assert.equal(rows.find((r) => r.id === 4).slot, "Слот 3, Внешняя");
  assert.equal(rows.find((r) => r.id === 5).slot, "Слот 2");
  assert.equal(pickerView(data, { trayType: "PETG", spoolId: null }).find((r) => r.id === 4).from, "из слота 3 и с внешней катушки");
});

test("retiring the external spool names it in the spec's form", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  api.listeners[0](state("IDLE", [], inv([spool(12, { slot: 0, slots: [0] })])));
  await segment("spools");
  find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  button(root, "Убрать со склада").props.onclick();
  assert.ok(button(root, "Убрать №12? Она уйдёт с внешней катушки"));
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

/* A put on the redrawn body detaches its children, as a browser blurs a re-attached field. */
function focusHarness(root, input) {
  const bodies = find(root, (n) => n.tag === "div" && (n.children || []).length > 0);
  for (const b of bodies) {
    const put = b.replaceChildren.bind(b);
    b.replaceChildren = (...c) => { if (globalThis.document) globalThis.document.activeElement = null; put(...c); };
  }
  const calls = { focus: 0, range: null };
  input.focus = () => { calls.focus++; globalThis.document.activeElement = input; };
  input.setSelectionRange = (a, b) => { calls.range = [a, b]; };
  return calls;
}

test("typing in the Склад search survives a poll redraw with its caret", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  const data = state("IDLE", [], inv([spool(12)]));
  api.listeners[0](data);
  await segment("spools");
  const input = find(root, (n) => n.tag === "input" && n.props.type === "search")[0];
  const calls = focusHarness(root, input);
  Object.assign(input, { value: "sun", selectionStart: 1, selectionEnd: 2 });
  globalThis.document = { activeElement: input };
  try {
    api.listeners[0](data);  // a poll
    assert.equal(calls.focus, 1);
    assert.deepEqual(calls.range, [1, 2]);
    assert.equal(globalThis.document.activeElement, input);
    globalThis.document.activeElement = null;  // not typing: focus is not taken
    api.listeners[0](data);
    assert.equal(calls.focus, 1);
  } finally {
    delete globalThis.document;
  }
});

test("typing in a spool card's field survives a poll redraw", async () => {
  const { api, root } = fakeApi();
  mount(root, api);
  const data = state("IDLE", [], inv([spool(12)]));
  api.listeners[0](data);
  await segment("spools");
  find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  const input = find(root, (n) => n.tag === "input" && n.props.placeholder === "Бренд")[0];
  const calls = focusHarness(root, input);
  Object.assign(input, { value: "SUNL", selectionStart: 4, selectionEnd: 4 });
  globalThis.document = { activeElement: input };
  try {
    api.listeners[0](data);
    assert.equal(calls.focus, 1);
    assert.deepEqual(calls.range, [4, 4]);
  } finally {
    delete globalThis.document;
  }
});

test("weighView shows the remaining grams and the drift note", () => {
  const withTare = spool(3, { tare_g: 250, tare_source: "measured" });
  assert.deepEqual(weighView(withTare, { warn: false, note: "" }), { line: "Осталось 640 г", warn: false, disabled: false });
  const drift = weighView(withTare, { warn: true, note: "Вес на весах на 60 г меньше, чем в учёте (700 г)." });
  assert.equal(drift.warn, true);
  assert.ok(drift.line.startsWith("Осталось 640 г"));
  assert.ok(drift.line.includes("Вес на весах на 60 г меньше"));
});

test("weighView without a tare disables the field", () => {
  const v = weighView(spool(4, { tare_g: null }), null);
  assert.equal(v.disabled, true);
  assert.equal(v.line, "Нет тары: укажи линейку или взвесь пустую катушку");
  assert.equal(weighView(spool(5), null).disabled, true);
});

test("weighView before any weighing shows the tare", () => {
  const v = weighView(spool(6, { tare_g: 250, tare_source: "catalogue" }), null);
  assert.equal(v.disabled, false);
  assert.equal(v.line, "");
});

test("«Взвесить» is off while its weighing runs, a second tap sends nothing", async () => {
  const { api, root } = fakeApi();
  let answer;
  api.request = function (action, values) {
    this.requests.push([action, values]);
    return action === "weigh" ? new Promise((resolve) => { answer = resolve; }) : Promise.resolve({ text: "ok" });
  };
  mount(root, api);
  api.listeners[0](state("IDLE", [], inv([spool(3, { tare_g: 250, tare_source: "measured" })])));
  await segment("spools");
  find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  const gross = find(root, (n) => n.tag === "input" && n.props.placeholder === "0")[0];
  const weighButton = button(root, "Взвесить");
  gross.props.oninput({ target: { value: "890" } });
  const first = weighButton.props.onclick();
  assert.equal(weighButton.disabled, true);
  gross.props.oninput({ target: { value: "900" } });  // a changed reading is not a new weighing either
  await weighButton.props.onclick();
  assert.equal(api.requests.filter(([a]) => a === "weigh").length, 1);
  answer({ weigh: { spool: { id: 3, remaining_g: 640, tare_g: 250 }, warn: false, note: "" } });
  await first;
  assert.equal(Boolean(button(root, "Взвесить").disabled), false);
});

test("a refused weighing turns «Взвесить» back on", async () => {
  const { api, root } = fakeApi();
  api.request = async function (action, values) {
    this.requests.push([action, values]);
    return action === "weigh" ? { error: "Вес 100 г меньше тары катушки 250 г. Проверь вес и тару." } : { text: "ok" };
  };
  mount(root, api);
  api.listeners[0](state("IDLE", [], inv([spool(3, { tare_g: 250, tare_source: "measured" })])));
  await segment("spools");
  find(root, (n) => n.props?.className === "sp-row")[0].props.onclick();
  find(root, (n) => n.tag === "input" && n.props.placeholder === "0")[0].props.oninput({ target: { value: "100" } });
  const weighButton = button(root, "Взвесить");
  await weighButton.props.onclick();
  assert.equal(weighButton.disabled, false);
  assert.ok(texts(root).includes("Вес 100 г меньше тары катушки 250 г. Проверь вес и тару.") ||
    find(root, (n) => n.textContent === "Вес 100 г меньше тары катушки 250 г. Проверь вес и тару.").length === 1);
});
