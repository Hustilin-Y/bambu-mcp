// The «Склад» screen's pure helpers (print tab v2, step 2). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import {
  PALETTE, addedNumber, changedValues, draftOf, filterSpools, firstMaterial, fullSpool, grossValue, materialChips,
  newSpoolDefaults, retireQuestion, viewParams, weighLine, weighNote, weighedSpool,
} from "../../multiclaude/addon/tab/src/stock/stock.js";

const spool = (id, extra = {}) => ({ id, brand: "SUNLU", material: "PETG", key: "Generic PETG", label: "PETG",
  color_name: "синий", color_hex: "#1E4FC8", net_g: 1000, remaining_g: 640, price: 700, currency: "UAH",
  active: true, slot: null, ...extra });
const inv = (spools, extra = {}) => ({ spools, materials: [{ key: "Generic PETG", label: "PETG", type: "PETG" },
  { key: "Generic PLA", label: "PLA", type: "PLA" }], defaults: { "Generic PLA": { brand: "Kingroon", price: 500, net_g: 1000 } }, ...extra });
const ids = (rows) => rows.map((r) => r.id);

test("rows sort slotted first by slot, the rest newest first", () => {
  const rows = filterSpools([spool(1), spool(2, { slot: 3 }), spool(5), spool(4, { slot: 1 })], "", "");
  assert.deepEqual(ids(rows), [4, 2, 5, 1]);
  assert.equal(rows[0].slot, "Слот 1");
  assert.equal(rows[2].slot, "на складе");
});

test("search matches number, brand and colour, the material chip filters", () => {
  const all = [spool(12), spool(7, { brand: "Elegoo", color_name: "белый" })];
  assert.deepEqual(ids(filterSpools(all, "№12", "")), [12]);
  assert.deepEqual(ids(filterSpools(all, " 12 ", "")), [12]);
  assert.deepEqual(ids(filterSpools(all, "elegoo", "")), [7]);
  assert.deepEqual(ids(filterSpools(all, "БЕЛ", "")), [7]);
  assert.deepEqual(ids(filterSpools(all, "", "PLA")), []);
  assert.deepEqual(ids(filterSpools([...all, spool(3, { label: "PLA", key: "Generic PLA" })], "", "PLA")), [3]);
});

test("a row's number, title, left text and percent", () => {
  const [row] = filterSpools([spool(1)], "", "");
  assert.equal(row.number, "№1");
  assert.equal(row.title, "PETG синий");
  assert.equal(row.left, "640 из 1000 г");
  assert.equal(row.pct, 64);
  assert.equal(row.color, "#1E4FC8");
  assert.equal(filterSpools([spool(2, { color_hex: "red" })], "", "")[0].color, null);
});

test("retired spools show only when asked, a write's list has them too", () => {
  const list = [spool(1), spool(2, { active: false })];
  assert.deepEqual(ids(filterSpools(list, "", "")), [1]);
  assert.deepEqual(ids(filterSpools(list, "", "", { retired: true })), [2, 1]);
  assert.equal(filterSpools(list, "", "", { retired: true })[0].active, false);
});

test("a spool in two places shows both", () => {
  const rows = filterSpools([spool(4, { slot: 0, slots: [3, 0] }), spool(5, { slot: 2, slots: [2] })], "", "");
  assert.equal(rows.find((r) => r.id === 4).slot, "Слот 3, Внешняя");
  assert.equal(rows.find((r) => r.id === 5).slot, "Слот 2");
});

test("chips are the active spools' materials", () => {
  assert.deepEqual(materialChips([spool(1, { label: "PLA" }), spool(2), spool(3, { label: "ABS", active: false })]), ["PETG", "PLA"]);
  assert.deepEqual(materialChips(undefined), []);
});

test("a new spool prefills from the defaults of its material", () => {
  assert.deepEqual(newSpoolDefaults(inv([]), "Generic PLA"),
    { material: "Generic PLA", brand: "Kingroon", price: "500", net_g: "1000", color_hex: "#FFFFFF", color_name: "белый" });
  assert.equal(newSpoolDefaults(inv([]), "Generic PETG").brand, "");
  assert.equal(newSpoolDefaults(null, "").net_g, "1000");
});

test("a new spool starts on the newest spool's material", () => {
  assert.equal(firstMaterial(inv([spool(3), spool(9, { key: "Generic PLA" })])), "Generic PLA");
  assert.equal(firstMaterial(inv([])), "Generic PETG");
  assert.equal(firstMaterial(null), "");
});

test("«Полная катушка» sets remaining to net", () => {
  assert.equal(fullSpool({ net_g: "750", remaining_g: "10" }).remaining_g, "750");
});

test("an edit sends only what changed, a new spool everything but the remaining", () => {
  const s = spool(4);
  assert.deepEqual(changedValues({ ...draftOf(s), remaining_g: "500" }, s), { id: "4", remaining_g: "500" });
  assert.deepEqual(changedValues(draftOf(s), s), { id: "4" });
  const fresh = changedValues(newSpoolDefaults(inv([]), "Generic PLA"), null);
  assert.equal(fresh.material, "Generic PLA");
  assert.ok(!("remaining_g" in fresh) && !("id" in fresh));
  for (const values of [fresh, changedValues({ ...draftOf(s), brand: "X", price: "1" }, s)]) {
    assert.ok(Object.keys(values).length <= 20);
    for (const v of Object.values(values)) assert.equal(typeof v, "string");
  }
});

test("the palette has 16 named colours", () => {
  assert.equal(PALETTE.length, 16);
  for (const p of PALETTE) assert.match(p.hex, /^#[0-9A-F]{6}$/);
});

test("weighLine: no tare disables the field and says what to do", () => {
  assert.deepEqual(weighLine(spool(4, { tare_g: null })), { line: "Нет тары: укажи линейку или взвесь пустую катушку", disabled: true });
  assert.equal(weighLine(spool(5)).disabled, true);
  assert.deepEqual(weighLine(spool(6, { tare_g: 250 })), { line: "", disabled: false });
});

/* The weigh answer as the chat host passes it on: only text, error and data reach the page. */
const weighAnswer = (entry, warn, note, listed = entry) => ({ text: `Катушка №${entry.id} взвешена.`,
  data: { ...(listed ? { spool: listed, spools: { spools: [listed] } } : {}), weigh: { spool: entry, warn, note } } });

test("weighNote shows the remaining grams and the drift note from the host-shaped answer", () => {
  const entry = spool(3, { remaining_g: 640.4, tare_g: 250 });
  assert.deepEqual(weighNote(weighAnswer(entry, false, "")), { line: "Осталось 640 г", warn: false });
  const drift = weighNote(weighAnswer(entry, true, "Вес на весах на 60 г меньше, чем в учёте (700 г)."));
  assert.equal(drift.warn, true);
  assert.equal(drift.line, "Осталось 640 г. Вес на весах на 60 г меньше, чем в учёте (700 г).");
  assert.equal(weighNote({ error: "нет" }), null);
  assert.equal(weighNote({ text: "Катушка №3 взвешена.", weigh: { spool: entry, warn: false, note: "" } }), null, "a top-level key never arrives");
  // the fresh list's entry wins over the weigh result's spool, and a failed list read still gives the line
  assert.equal(weighNote(weighAnswer(entry, false, "", { ...entry, remaining_g: 500 })).line, "Осталось 500 г");
  assert.equal(weighNote(weighAnswer(entry, false, "", null)).line, "Осталось 640 г");
});

test("«Сохранить» after a weighing sends no stale remaining grams", () => {
  const before = spool(3, { remaining_g: 640, tare_g: 250 });
  const draft = draftOf(before);
  const fresh = weighedSpool(weighAnswer({ ...before, remaining_g: 540 }, false, ""), before);
  assert.equal(fresh.remaining_g, 540);
  // the card's draft follows the weighing and diffs against the weighed spool: nothing about remaining is sent
  assert.deepEqual(changedValues({ ...draft, remaining_g: draftOf(fresh).remaining_g }, fresh), { id: "3" });
  // the old way (draft unchanged against the fresh list's spool) would send the old 640 back
  assert.deepEqual(changedValues(draft, fresh), { id: "3", remaining_g: "640" });
  assert.equal(weighedSpool({ error: "нет" }, before), null);
});

test("the scale reading takes a comma and refuses nonsense", () => {
  assert.equal(grossValue("890,5"), 890.5);
  assert.equal(grossValue(" 900 "), 900);
  for (const bad of ["", "0", "-3", "много", undefined]) assert.equal(grossValue(bad), null, String(bad));
});

test("retiring asks in the spec's form", () => {
  assert.equal(retireQuestion(spool(4, { slot: 2 })), "Убрать №4? Она уйдёт из слота 2");
  assert.equal(retireQuestion(spool(12, { slot: 0, slots: [0] })), "Убрать №12? Она уйдёт с внешней катушки");
  assert.equal(retireQuestion(spool(5, { slots: [3, 0] })), "Убрать №5? Она уйдёт из слота 3 и с внешней катушки");
  assert.equal(retireQuestion(spool(6)), "Точно убрать?");
});

test("the added spool's number comes from the answer", () => {
  assert.equal(addedNumber("Катушка №13 добавлена. Напиши №13 на катушке."), 13);
  assert.equal(addedNumber("Катушка №13 сохранена."), null);
  assert.equal(addedNumber(undefined), null);
});

test("the view asks all only when the toggle is on", () => {
  assert.deepEqual(viewParams(true), { all: true });
  assert.deepEqual(viewParams(false), {});
});

// -- the screen's source: Russian text and colours ------------------------------------------------

const STOCK = new URL("../../multiclaude/addon/tab/src/stock/", import.meta.url);
const sources = readdirSync(STOCK).map((name) => [name, readFileSync(new URL(name, STOCK), "utf8")]);

test("the screen's Russian text has no em dash and no semicolon", () => {
  for (const [name, source] of sources) {
    const strings = [...source.matchAll(/(["'`])((?:(?!\1)[^\\\n]|\\.)*)\1/g)].map((m) => m[2])
      .concat([...source.matchAll(/>([^<>{}]*)</g)].map((m) => m[1]))
      .filter((s) => /[А-Яа-яЁё]/.test(s));
    assert.ok(strings.length, `${name} has Russian text`);
    for (const s of strings) assert.ok(!/[;—]/.test(s), `${name}: ${s}`);
  }
});

test("the tab's CSS is scoped and takes its colours from the theme", () => {
  const css = readFileSync(new URL("../../multiclaude/addon/tab/src/styles.css", import.meta.url), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "");
  for (const rule of css.matchAll(/([^{}]+)\{([^}]*)\}/g)) {
    for (const selector of rule[1].split(",")) assert.match(selector.trim(), /^\.bambu-tab\b/, selector);
    for (const decl of rule[2].split(";")) {
      const [prop, value = ""] = decl.split(":").map((s) => s.trim());
      if (!/color|background|border|shadow|outline/.test(prop || "")) continue;
      // a backdrop's rgba fallback for WebViews without color-mix() is the one literal colour
      const literal = value.replace(/var\(--bt-[a-z-]+\)/g, "").match(/#[0-9a-f]{3,8}\b|\b(black|white)\b|rgba?\(/i);
      if (literal) assert.ok(prop === "background" && /^rgba\(0, 0, 0, 0\.\d+\)$/.test(value), `${prop}: ${value}`);
    }
  }
  assert.ok(!/^\s*\.bambu-tab\s*\{[^}]*\bfont\s*:/m.test(css), "the tab root keeps the host's font for legacy");
  assert.match(css, /background: rgba\(0, 0, 0, 0\.35\);\s*background: color-mix\(/, "color-mix has a fallback before it");
});
