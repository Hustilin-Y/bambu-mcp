// The slots, the picker and the AMS drying of «Принтер» (ported from spools.test.mjs, design 2026-11-28 sections 16, 17).
import { test } from "node:test";
import assert from "node:assert/strict";
import { amsGroups, dryValues, dryView, keptTips, pickerState, pickerView, sheetInfo, slotView, spoolFill, spoolRadius, stepDry, tipOf } from "../../multiclaude/addon/tab/src/printer/slots.js";
import { printerView } from "../../multiclaude/addon/tab/src/printer/printer.js";

const spool = (id, extra = {}) => ({ id, brand: "SUNLU", material: "PETG", key: "Generic PETG", label: "PETG",
  color_name: "синий", color_hex: "#1E4FC8", net_g: 1000, remaining_g: 640, price: 700, currency: "UAH",
  active: true, slot: null, ...extra });
const inv = (spools) => ({ spools });
const slot = (extra = {}) => ({ number: 2, spoolId: 12, spoolTitle: "PETG синий", trayType: "PETG", present: true,
  ask: false, differs: false, inUse: false, ...extra });
const RANGE = { temp_min: 45, temp_max: 65, hours_max: 24 };
const ams = (extra = {}) => ({ unit: 1, status: "off", minutes_left: 0, temp: null, hours: null, filament: null, reasons: [],
  why: null, starting: false, ignored: null, preset: { type: "PETG", temp: 65, hours: 12 }, ...extra });

test("picker puts free matching material first", () => {
  const data = inv([spool(1, { material: "PLA", label: "PLA" }), spool(2), spool(3, { slot: 4 }), spool(9, { active: false })]);
  const rows = pickerView(data, { trayType: "PETG", spoolId: null });
  assert.deepEqual(rows.map((r) => r.id), [2, 1, 3]);
  assert.equal(rows[2].from, "из слота 4");
  assert.deepEqual(pickerView(data, { trayType: "PETG", spoolId: 2 }).map((r) => r.id), [1, 3]);
});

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

test("a saved slot while printing never promises an automatic send", () => {
  const note = slotView(slot({ differs: true }), "RUNNING").note;
  assert.ok(!note.includes("отправлю"), note);
});

test("drying card shows time left and target", () => {
  const d = dryView(ams({ status: "drying", minutes_left: 460, temp: 65, hours: 12, filament: "PETG" }), "IDLE");
  assert.equal(d.word, "Сушит");
  assert.equal(d.line.replace(/ /g, " "), "PETG · 65 °C · ещё 7 ч 40 мин");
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

test("a picker row: number, title, brand, what is left and where it is", () => {
  const [row] = pickerView(inv([spool(4, { slots: [3] })]), slot({ spoolId: null }));
  assert.deepEqual([row.number, row.title, row.brand, row.left.replace(/ /g, " "), row.from, row.color],
    ["№4", "PETG синий", "SUNLU", "640 из 1000 г", "из слота 3", "#1E4FC8"]);
});

test("the picker shows a loading line, never an empty list, the router's error, then its rows or that the stock is empty", () => {
  assert.deepEqual(pickerState({ data: null, error: null }, slot()), { kind: "loading" });
  assert.deepEqual(pickerState({ data: null, error: "Сервис принтера не отвечает." }, slot()), { kind: "error", error: "Сервис принтера не отвечает." });
  assert.deepEqual(pickerState({ data: inv([spool(12)]), error: null }, slot()), { kind: "empty" });
  assert.deepEqual(pickerState({ data: inv([spool(3)]), error: null }, slot()).rows.map((r) => r.id), [3]);
});

test("a put's first tip shows under its slot while that spool stays there", () => {
  assert.equal(tipOf({ text: "ok", data: { tips: [3, "", "Посуши перед печатью."] } }), "Посуши перед печатью.");
  assert.equal(tipOf({ text: "ok" }), null);
  assert.equal(tipOf(undefined), null);
  const tips = new Map([[2, { id: 12, tip: "a" }], [3, { id: 9, tip: "b" }]]);
  const kept = keptTips(tips, [{ number: 2, spoolId: 12 }, { number: 3, spoolId: null }]);
  assert.deepEqual([...kept.keys()], [2], "an emptied or changed slot drops its tip");
});

test("the drying start sends the unit, temperature and hours as strings", () => {
  assert.deepEqual(dryValues(1, { temp: 60, hours: 12 }), { unit: "1", temp: "60", hours: "12" });
});

// ---- the visual step: spool circles and the slot sheet (plan 2026-12-03-print-tab-visual, Task 7) --------

const tile = (number) => ({ key: number === 0 ? "external" : String(number), number });

test("slots group into AMS units of four, the external holder apart", () => {
  const g = amsGroups([1, 2, 3, 4, 5, 6, 7, 8, 0].map(tile));
  assert.deepEqual(g.units.map((u) => [u.unit, u.label, u.slots.map((s) => s.number)]),
    [[1, "AMS 1", [1, 2, 3, 4]], [2, "AMS 2", [5, 6, 7, 8]]]);
  assert.equal(g.external.number, 0);
  assert.deepEqual(amsGroups([tile(0)]), { units: [], external: tile(0) });
  assert.deepEqual(amsGroups([]), { units: [], external: null });
});

test("a spool's fill is what is left of its net weight, the circle grows with it", () => {
  assert.equal(spoolFill({ remaining: 210, net: 1000 }), 0.21);
  assert.equal(spoolFill({ remaining: 1200, net: 1000 }), 1);
  assert.equal(spoolFill({ remaining: -5, net: 1000 }), 0);
  assert.equal(spoolFill({ remaining: 210, net: null }), null);
  assert.equal(spoolFill({ remaining: 210, net: 0 }), null);
  assert.ok(Math.abs(spoolRadius(0.64) - 19.88) < 1e-9);
  assert.equal(spoolRadius(null), 26);
  assert.equal(spoolRadius(0), 9);
});

test("the view's slots carry the grams the circle needs", () => {
  const v = printerView({ snapshot: { status: { gcode_state: "IDLE" }, printer: {}, jobs: [], history: [], pending: [], notes: [],
    slots: [{ slot: 2, tray_type: "PETG", present: true, spool: { id: 7, material: "PETG", remaining_g: 210, net_g: 1000 } },
      { slot: 3, tray_type: "PLA", present: true, spool: { id: 8, material: "PLA", remaining_g: 300 } }] } });
  assert.deepEqual(v.slots.map((s) => spoolFill(s)), [0.21, null]);
});

test("the slot sheet's boxes: the nozzle from the preset, else the line, and the last drying", () => {
  const card = { spool: { last_dried_on: "2026-11-24" }, print_as: { rows: [{ key: "nozzle_temperature", value: [230, 250] }] }, line: null };
  assert.deepEqual(sheetInfo(card).map((b) => [b.label, b.value.replace(/ /g, " ")]), [["Сопло", "230–250°C"], ["Последняя сушка", "24.11"]]);
  const line = { spool: {}, print_as: { rows: [{ key: "nozzle_temperature" }] }, line: { verified: false, reference: { nozzle_c: [210, 230] } } };
  assert.deepEqual(sheetInfo(line).map((b) => b.value), ["210–230°C"]);
  assert.deepEqual(sheetInfo({ spool: {}, print_as: null, line: null }), []);
  assert.deepEqual(sheetInfo(null), []);
});
