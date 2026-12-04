// The start/stop sheet, the capabilities sheet and the picture store (ported from print.test.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { CONFIRM_FOOTER, capabilitiesOf, confirmButtons, confirmOf, frameChip } from "../../multiclaude/addon/tab/src/confirm.js";
import { createPictures, namedKeys, picturesOf } from "../../multiclaude/addon/tab/src/pictures.js";

const plainText = (o) => JSON.parse(JSON.stringify(o).replace(/ /g, " "));
const FACTS = { job_id: 7, name: "bracket", plate: 2, slot: 2, material: "PETG", color: "синий", color_hex: "#0000FF",
  grams: 28, spool_grams: 994, minutes: 85, cost: 30.99, plate_type: "Textured PEI Plate", on_server: true };
const startPending = (facts = FACTS) => [{ message_id: "901", kind: "start", text: "Печатать «bracket»?\nслот 2",
  labels: ["Стол чистый, печатать", "Отмена"], expires_at: 5, facts }];
const state = (pending, extra = {}) => ({ snapshot: { status: { gcode_state: "IDLE" }, pending, currency: { symbol: "грн" } }, ...extra });
const control = { message_id: "9", kind: "control", text: "t", labels: ["▶️ Продолжить"] };

test("a start's checklist reads from its facts", () => {
  const s = state(startPending(), { files: [{ name: "confirm:901", key: "F".repeat(32), at: 1000 }] });
  const c = plainText(confirmOf(s, 1012).checklist);
  assert.equal(c.title, "Печать bracket, стол 2");
  assert.equal(c.thumb, "plate:7:2");
  assert.equal(c.slot, "Слот 2 · PETG синий · нужно 28 г из 994 г");
  assert.equal(c.numbers, "1 ч 25 мин · 30,99 грн · без ПК");
  assert.equal(c.plate, "На столе: Textured PEI Plate");
  assert.equal(c.color, "#0000FF");
  assert.equal(c.low, false);
  assert.deepEqual(c.frame, { key: "F".repeat(32), at: 1000 });
  assert.equal(c.frameAge, "снимок 12 с назад");
  assert.equal(plainText(confirmOf(s, 1125).checklist).frameAge, "снимок 2 мин назад");
});

test("a start without facts keeps the service's text, a short spool is flagged", () => {
  const plain = confirmOf(state(startPending(null)));
  assert.equal(plain.checklist, null);
  assert.equal(plain.text, "Печатать «bracket»?\nслот 2");
  assert.deepEqual(plain.labels, ["Стол чистый, печатать", "Отмена"]);
  const low = plainText(confirmOf(state(startPending({ ...FACTS, grams: 1200, on_server: false, slot: "external" }))).checklist);
  assert.equal(low.low, true);
  assert.equal(low.slot, "Внешняя катушка · PETG синий · нужно 1200 г из 994 г");
  assert.match(low.numbers, /разбудит ПК$/);
  assert.equal(low.frame, null);
  assert.equal(low.frameAge, null);
  assert.equal(plainText(confirmOf(state(startPending({ ...FACTS, slot: null }))).checklist).slot, "Слот не выбран · PETG синий · нужно 28 г из 994 г");
});

test("the newest start or stop opens the sheet, a control message never does", () => {
  assert.equal(confirmOf(state([control])), null);
  assert.equal(confirmOf(null), null);
  const stop = confirmOf(state([control, { message_id: "5", kind: "stop", text: "Остановить?", labels: ["Да", "Нет"] }]));
  assert.equal(stop.kind, "stop");
  assert.equal(stop.checklist, null);
  assert.equal(stop.message_id, "5");
});

test("capabilities read from the JSON answer, a broken one gives nothing", () => {
  const caps = capabilitiesOf(JSON.stringify({
    printer: { model: "P2S", ams_units: 1, ams_slots: 4, camera: "есть", storage: "SD", unverified: ["сушка"] },
    tools: [{ name: "printer_status", class: "read", summary: "статус" }, { name: "pause_print", class: "destructive", summary: "пауза" }],
    buttons: [{ label: "Печать", what: "готовит печать" }],
  }));
  assert.equal(caps.line, "P2S · AMS: 1 × 4 · камера есть · носитель SD");
  assert.equal(caps.unverified, "Не проверено на живом принтере: сушка");
  assert.deepEqual(caps.groups.map((g) => [g.title, g.rows.length]), [["Смотреть", 1], ["Менять", 0], ["Опасное (нужно подтверждение)", 1]]);
  assert.deepEqual(caps.buttons, [["Печать", "готовит печать"]]);
  assert.equal(capabilitiesOf("not json"), null);
  assert.match(capabilitiesOf("{}").line, /без AMS, внешняя катушка/);
});

test("the pictures a state names", () => {
  const files = [{ name: "camera", key: "c", at: 1 }, { name: "plate:7:1", key: "p", at: 2 }, { name: "model:s-1", key: "m", at: 3 },
    { name: "modelpng:s-1", key: "g", at: 4 }, { name: "toolpath:7", key: "t", at: 5 }];
  const p = picturesOf(files);
  assert.deepEqual(p.camera, { key: "c", at: 1 });
  assert.deepEqual(p.plates["7:1"], { key: "p", at: 2 });
  assert.deepEqual(Object.keys(p.modelFiles).sort(), ["png:s-1", "s-1", "tp:7"]);
  assert.deepEqual([...namedKeys({ files, thumbs: { "plate:7:1": { key: "th", at: 1 } } })].sort(), ["c", "g", "m", "p", "t", "th"]);
});

test("a picture loads once per key, an expired one says so, and one the state left is released", async () => {
  const asked = [];
  const released = [];
  let changes = 0;
  const store = createPictures({
    file: async (key) => { asked.push(key); if (key === "old") throw new Error("expired"); if (key === "bad") throw new Error("x"); return `blob:${key}`; },
    release: (key) => released.push(key), changed: () => { changes++; },
  });
  assert.deepEqual(store.get("a"), { status: "loading", url: null });
  store.get("a");
  store.get("old");
  store.get("bad");
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(asked, ["a", "old", "bad"]);
  assert.deepEqual(store.get("a"), { status: "ready", url: "blob:a" });
  assert.equal(store.get("old").status, "expired");
  assert.equal(store.get("bad").status, "failed");
  assert.equal(changes, 3);
  store.keep(new Set(["a"]));
  assert.deepEqual(released.sort(), ["bad", "old"]);
  store.keep(new Set());
  assert.ok(released.includes("a"));
  assert.ok(!released.includes("never"), "only fetched keys are released");
});

// ---- the visual step: the v3 confirmation sheet (plan 2026-12-03-print-tab-visual, Task 8) ---------------

test("the bed frame's chip asks whether the bed is empty and says the frame's age", () => {
  assert.equal(plainText({ x: frameChip("снимок 12 с назад") }).x, "Стол пуст? Снимок 12 с назад");
  assert.equal(frameChip(null), "Стол пуст?");
});

test("the sheet's footer and its button order: the service's first button on the right, primary", () => {
  assert.equal(CONFIRM_FOOTER, "Кнопки те же, что в Telegram. Старт только по нажатию.");
  assert.deepEqual(confirmButtons(["Стол чистый, печатать", "Отмена"]),
    [{ label: "Отмена", index: 1, primary: false }, { label: "Стол чистый, печатать", index: 0, primary: true }]);
  assert.deepEqual(confirmButtons(["Остановить", "Не останавливать", "Ещё"]).map((b) => b.index), [1, 2, 0]);
  assert.deepEqual(confirmButtons(["Одна"]), [{ label: "Одна", index: 0, primary: true }]);
  assert.deepEqual(confirmButtons(undefined), []);
});

// ---- the empty-plate check (plan 2026-12-04-plate-check) ---------------------------------------------------

const judged = (status, extra = {}) => ({ ...FACTS, plate_check: { status, reason: status === "unsure" ? "dark" : null,
  plate_type: "Textured PEI Plate", checked_at: 990, frame: true, ...extra } });

test("an empty verdict: the chip says so and the frame starts closed", () => {
  const s = state(startPending(judged("empty")), { files: [{ name: "confirm:901", key: "K".repeat(32), at: 1000, checked: true }] });
  const c = plainText(confirmOf(s, 1012).checklist);
  assert.deepEqual(c.verdict, { status: "empty", text: "Стол пуст ✓ (по снимку)", plateType: "Textured PEI Plate" });
  assert.equal(c.frameOpen, false);
  assert.equal(c.frameAge, "снимок 22 с назад", "the age of the frame the verdict was made on");
  assert.equal(plainText({ x: frameChip(c.frameAge, c.verdict) }).x, "Стол пуст ✓ (по снимку) · снимок 22 с назад");
});

test("an occupied or unsure verdict opens the frame", () => {
  const occupied = plainText(confirmOf(state(startPending(judged("occupied"))), 1000).checklist);
  assert.equal(occupied.verdict.text, "⚠️ На столе что-то есть");
  assert.equal(occupied.frameOpen, true);
  const unsure = plainText(confirmOf(state(startPending(judged("unsure"))), 1000).checklist);
  assert.equal(unsure.verdict.text, "Проверить стол не удалось");
  assert.equal(unsure.frameOpen, true);
  assert.equal(frameChip(null, unsure.verdict), "Проверить стол не удалось");
});

test("a fresh router frame instead of the verdict's keeps its own age", () => {
  const s = state(startPending(judged("occupied")), { files: [{ name: "confirm:901", key: "F".repeat(32), at: 1000 }] });
  assert.equal(plainText(confirmOf(s, 1012).checklist).frameAge, "снимок 12 с назад");
});

test("no plate_check keeps the old chip and an open frame", () => {
  const c = plainText(confirmOf(state(startPending()), 1000).checklist);
  assert.equal(c.verdict, null);
  assert.equal(c.frameOpen, true);
  assert.equal(frameChip(null, c.verdict), "Стол пуст?");
});

test("a broken plate_check is ignored", () => {
  const c = confirmOf(state(startPending({ ...FACTS, plate_check: { status: "weird" } })), 1000).checklist;
  assert.equal(c.verdict, null);
  assert.equal(confirmOf(state(startPending({ ...FACTS, plate_check: "x" })), 1000).checklist.verdict, null);
});

test("the remember action is offered only when the plate was not judged empty", () => {
  assert.equal(confirmOf(state(startPending(judged("empty"))), 1000).checklist.remember, null);
  assert.deepEqual(confirmOf(state(startPending(judged("occupied"))), 1000).checklist.remember,
    { action: "plateref", values: { plate_type: "Textured PEI Plate" }, label: "Стол пуст, запомнить" });
  assert.equal(confirmOf(state(startPending()), 1000).checklist.remember, null);
});
