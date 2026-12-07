// The «Склад» screen's pure helpers (print tab v2, step 2). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import {
  PALETTE, addedNumber, badgeLabels, cardSpool, changedValues, draftOf, filterSpools, firstMaterial, fullSpool, grossValue,
  kbChanges, kbDraftOf, kindChoices, lineSearch, lineSummary, materialChips, newSpoolDefaults, printAsRows, retireQuestion,
  tareLine, viewParams, weighLine, weighNote, weighedSpool, weighingRows,
  calibrationCovers, calibrationHistory, NO_CALIBRATIONS,
  CARD_TABS, SORTS, SORT_KEY, dataRows, headOf, inAms, lineTitle, loadSort, pickSort, placePills, saveSort, sortSpools, spoolDisc,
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

test("retired spools show only when asked, as a list of their own", () => {
  const list = [spool(1), spool(2, { active: false })];
  assert.deepEqual(ids(filterSpools(list, "", "")), [1]);
  assert.deepEqual(ids(filterSpools(list, "", "", { retired: true })), [2]);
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
/* data.spool is the spool's card (GET /v1/spools/{id}) since step 3, null when the card read failed. */
const cardOf = (s) => ({ spool: s, print_as: { preset: null, base: null, manual: true, rows: [], notes: [] }, line: null, weighings: [] });
const weighAnswer = (entry, warn, note, listed = entry) => ({ text: `Катушка №${entry.id} взвешена.`,
  data: { ...(listed ? { spool: cardOf(listed), spools: { spools: [listed] } } : {}), weigh: { spool: entry, warn, note } } });

test("weighNote shows the remaining grams and the drift note from the host-shaped answer", () => {
  const entry = spool(3, { remaining_g: 640.4, tare_g: 250 });
  assert.deepEqual(weighNote(weighAnswer(entry, false, "")), { line: "Осталось 640 г", warn: false });
  const drift = weighNote(weighAnswer(entry, true, "Вес на весах на 60 г меньше, чем в учёте (700 г)."));
  assert.equal(drift.warn, true);
  assert.equal(drift.line, "Осталось 640 г. Вес на весах на 60 г меньше, чем в учёте (700 г).");
  assert.equal(weighNote({ error: "нет" }), null);
  assert.equal(weighNote({ text: "Катушка №3 взвешена.", weigh: { spool: entry, warn: false, note: "" } }), null, "a top-level key never arrives");
  // the card's spool (data.spool) wins over the weigh result's spool, and a failed list read still gives the line
  assert.equal(weighNote(weighAnswer(entry, false, "", { ...entry, remaining_g: 500 })).line, "Осталось 500 г");
  assert.equal(weighNote(weighAnswer(entry, false, "", null)).line, "Осталось 640 г");
  // a card read that failed leaves data.spool null: the weigh result's spool still gives the line
  const failed = weighAnswer(entry, false, "");
  failed.data.spool = null;
  assert.equal(weighNote(failed).line, "Осталось 640 г");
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

// -- step 3: the knowledge base blocks ------------------------------------------------------------

test("cardSpool takes the spool out of a card, null for anything else", () => {
  const s = spool(4);
  assert.deepEqual(cardSpool(cardOf(s)), s);
  for (const bad of [null, undefined, {}, s, { spool: "x" }]) assert.equal(cardSpool(bad), null);
});

test("badgeLabels: the four labels in order, the drying date where known, unknown keys dropped", () => {
  assert.deepEqual(badgeLabels(["low", "dry_due", "no_calibration", "no_line"]),
    ["мало", "пора сушить", "нет калибровки", "без линейки"]);
  assert.deepEqual(badgeLabels(["dry_due"], "2026-11-20"), ["пора сушить, сушили 20.11.2026"]);
  assert.deepEqual(badgeLabels(["dry_due"], null), ["пора сушить"]);
  assert.deepEqual(badgeLabels(["future_badge", "low"]), ["мало"]);
  for (const none of [undefined, null, [], "low"]) assert.deepEqual(badgeLabels(none), []);
});

const ROWS = [
  { key: "filament_flow_ratio", label: "поток", value: 0.97, source: "калибровка 20.11, flow", layer: "line" },
  { key: "pressure_advance", label: "K", source: "базовый пресет SUNLU PETG" },
  { key: "nozzle_temperature", label: "сопло", value: [245], source: "каталог", layer: "catalogue" },
  { key: "textured_plate_temp", label: "стол", value: 70, source: "каталог", layer: "catalogue" },
  { key: "filament_retraction_length", label: "ретракт", value: 0.8, source: "калибровка 21.11, retraction", layer: "colour" },
  { key: "filament_max_volumetric_speed", label: "макс. расход", source: "базовый пресет SUNLU PETG" },
];
const calibrated = { spool: spool(4, { line_id: "sunlu-petg" }), line: null, weighings: [],
  print_as: { preset: "BMCP SUNLU PETG jet-black @P2S 0.4", base: "SUNLU PETG @BBL P2S", nozzle: "0.4", manual: false,
    rows: ROWS, notes: [] } };

test("printAsRows: the preset, each row with its value and source, a base row without a number", () => {
  const out = printAsRows(calibrated);
  assert.equal(out.preset, "BMCP SUNLU PETG jet-black @P2S 0.4");
  assert.equal(out.lead, null);
  assert.deepEqual(out.rows.map((r) => r.label), ["поток", "K", "сопло", "стол", "ретракт", "макс. расход"]);
  assert.deepEqual(out.rows[0], { key: "filament_flow_ratio", label: "поток", value: "0.97", source: "калибровка 20.11, flow", calibrated: true });
  assert.deepEqual(out.rows[1], { key: "pressure_advance", label: "K", value: "", source: "базовый пресет SUNLU PETG", calibrated: false });
  assert.equal(out.rows[2].value, "245 °C");
  assert.equal(out.rows[3].value, "70 °C");
  assert.equal(out.rows[4].value, "0.8 мм");
  assert.equal(out.rows[4].calibrated, true);
  assert.equal(out.rows[5].value, "");
  assert.deepEqual(out.notes, []);
});

test("printAsRows: an unlinked spool says the hand-set preset, a removed line its note, nothing calibrated says so", () => {
  const manual = printAsRows({ spool: spool(4), line: null, weighings: [],
    print_as: { preset: "Generic PETG @BBL P2S", base: null, nozzle: null, manual: true, rows: [], notes: [] } });
  assert.equal(manual.lead, "ручной пресет, без калибровки из базы");
  assert.equal(manual.preset, "Generic PETG @BBL P2S");
  assert.deepEqual(manual.rows, []);
  const gone = printAsRows({ spool: spool(4, { line_id: "old-line" }), line: null, weighings: [],
    print_as: { preset: "Generic PETG @BBL P2S", base: null, nozzle: null, manual: true, rows: [], notes: ["линейка old-line не найдена"] } });
  assert.equal(gone.lead, "ручной пресет, без калибровки из базы");
  assert.deepEqual(gone.notes, ["линейка old-line не найдена"]);
  // the service's own note when the nozzle has no calibration: shown as is, nothing added
  const plain = printAsRows({ ...calibrated, print_as: { ...calibrated.print_as, rows: ROWS.filter((r) => !r.layer || r.layer === "catalogue"),
    notes: ["калибровки для сопла 0.4 нет"] } });
  assert.deepEqual(plain.notes, ["калибровки для сопла 0.4 нет"]);
  assert.ok(plain.rows.every((r) => !r.calibrated));
  // no calibration row and no note from the service: the block says so itself
  const none = printAsRows({ ...calibrated, print_as: { ...calibrated.print_as, rows: ROWS.filter((r) => !r.layer) } });
  assert.deepEqual(none.notes, ["калибровок нет: значения из каталога и базового пресета"]);
  // a nozzle the printer has not reported: no rows, only the note, no "калибровок нет"
  const nozzle = printAsRows({ ...calibrated, print_as: { preset: null, base: null, manual: false, rows: [], notes: ["принтер ещё не сообщил сопло"] } });
  assert.deepEqual(nozzle.notes, ["принтер ещё не сообщил сопло"]);
  assert.deepEqual(printAsRows(null), { preset: null, lead: null, rows: [], notes: [] });
});

const LINES = [
  { id: "sunlu-petg", brand: "SUNLU", name: "PETG", material: "PETG", tags: [], local: false },
  { id: "sunlu-pla-matte", brand: "SUNLU", name: "PLA Matte", material: "PLA", tags: ["matte"], local: false },
  { id: "elegoo-rapid-petg", brand: "Elegoo", name: "Rapid PETG", material: "PETG", tags: ["high-speed"], local: false },
  { id: "my-mix", brand: "Noname", name: "Mix", material: "PLA", tags: [], local: true },
];

test("lineSearch: every word must match brand, name, material, tags or id, empty gives all", () => {
  const found = (q) => lineSearch(LINES, q).map((l) => l.id);
  assert.deepEqual(found(""), LINES.map((l) => l.id));
  assert.deepEqual(found("  "), LINES.map((l) => l.id));
  assert.deepEqual(found("petg"), ["sunlu-petg", "elegoo-rapid-petg"]);
  assert.deepEqual(found("SUNLU petg"), ["sunlu-petg"]);
  assert.deepEqual(found("matte"), ["sunlu-pla-matte"]);
  assert.deepEqual(found("my-mix"), ["my-mix"]);
  assert.deepEqual(found("ничего"), []);
  assert.deepEqual(lineSearch(null, "x"), []);
  assert.equal(lineSearch(LINES, "").at(-1).title, "Noname Mix (своя)");
  assert.equal(lineSearch(LINES, "sunlu")[0].title, "SUNLU PETG");
});

const LINE = { id: "sunlu-petg", brand: "SUNLU", name: "PETG", material: "PETG", tags: [], local: false, verified: false,
  researched: "2026-11", diameter_mm: 1.75, base_preset: "SUNLU PETG @BBL P2S", values: {},
  reference: { nozzle_c: [230, 250], bed_c: [70, 80], density: 1.27 }, reference_label: "справка, не применяется",
  drying: { c: 65, h: 8 }, hygroscopic: "medium",
  spools: [{ kind: "plastic", net_g: 1000, tare_g: 189, tare_source: "community" }, { kind: "cardboard", net_g: 1000, tare_g: 150, tare_source: "maker" }],
  tips: ["Сушить перед печатью."], sources: ["https://example.com/petg"] };

test("lineSummary: unverified values are reference only, drying, hygroscopic, tips and links", () => {
  const out = lineSummary(LINE);
  assert.equal(out.title, "SUNLU PETG");
  assert.equal(out.unverified, "не проверено");
  assert.equal(out.reference, "справка, не применяется");
  assert.deepEqual(out.facts, [["сопло", "230–250 °C"], ["стол", "70–80 °C"], ["плотность", "1.27 г/см³"]]);
  assert.deepEqual(out.more, [["сушка", "65 °C, 8 ч"], ["гигроскопичность", "средняя"]]);
  assert.deepEqual(out.tips, ["Сушить перед печатью."]);
  assert.deepEqual(out.sources, [{ href: "https://example.com/petg", text: "https://example.com/petg" }]);
  const verified = lineSummary({ ...LINE, verified: true, values: { nozzle_c: [235, 245] }, reference: {} });
  assert.equal(verified.unverified, null);
  assert.equal(verified.reference, null);
  assert.deepEqual(verified.facts, [["сопло", "235–245 °C"]]);
  assert.deepEqual(lineSummary({ ...LINE, drying: null, hygroscopic: null }).more, []);
  assert.equal(lineSummary(null), null);
  // only http(s) sources become links, anything else shows as text
  assert.deepEqual(lineSummary({ ...LINE, sources: ["javascript:alert(1)", "книга"] }).sources,
    [{ href: null, text: "javascript:alert(1)" }, { href: null, text: "книга" }]);
});

test("kindChoices and tareLine: the line's kinds with their tare, the spool's tare with its source", () => {
  assert.deepEqual(kindChoices(LINE), [{ value: "plastic", label: "plastic, тара 189 г" }, { value: "cardboard", label: "cardboard, тара 150 г" }]);
  assert.deepEqual(kindChoices(null), []);
  assert.equal(tareLine({ tare_g: 160, tare_source: "measured" }), "Тара 160 г, взвешена");
  assert.equal(tareLine({ tare_g: 189, tare_source: "catalogue" }), "Тара 189 г, из линейки");
  assert.equal(tareLine({ tare_g: 189, tare_source: "community" }), "Тара 189 г, community");
  assert.equal(tareLine({ tare_g: null }), "Тары нет");
});

test("weighingRows: newest first as the service sends, the drift signed, none says so", () => {
  const rows = weighingRows([{ at: "2026-11-30T10:00:00Z", date: "2026-11-30", gross_g: 989, remaining_g: 809.4, drift_g: -10 },
    { at: "2026-11-20T10:00:00Z", date: "2026-11-20", gross_g: 1100, remaining_g: 920, drift_g: 4.2 },
    { at: "2026-11-10T10:00:00Z", date: "2026-11-10", gross_g: 1200, remaining_g: 1000, drift_g: null }]);
  assert.deepEqual(rows.map((r) => [r.date, r.left, r.drift]), [["30.11.2026", "809 г", "−10 г"], ["20.11.2026", "920 г", "+4 г"], ["10.11.2026", "1000 г", ""]]);
  assert.deepEqual(weighingRows([]), []);
  assert.deepEqual(weighingRows(undefined), []);
});

const KB = { line_id: "sunlu-petg", spool_kind: "plastic", batch: "B12", colour_slug: "jet-black", seller: "Rozetka",
  bought_on: "2026-11-01", low_stock_g: 150 };

test("kbDraftOf and kbChanges: only what changed, an emptied field goes to clear as a comma list", () => {
  const s = spool(4, KB);
  const draft = kbDraftOf(s);
  assert.deepEqual(draft, { line_id: "sunlu-petg", spool_kind: "plastic", batch: "B12", colour_slug: "jet-black",
    seller: "Rozetka", bought_on: "2026-11-01", low_stock_g: "150" });
  assert.deepEqual(kbChanges(draft, s), {});
  assert.deepEqual(kbChanges({ ...draft, batch: " B13 ", low_stock_g: "200" }, s), { batch: "B13", low_stock_g: "200" });
  assert.deepEqual(kbChanges({ ...draft, seller: "", bought_on: " " }, s), { clear: "seller,bought_on" });
  // unlinking clears the kind with it: the service does that, the page sends only line_id
  assert.deepEqual(kbChanges({ ...draft, line_id: "", spool_kind: "" }, s), { clear: "line_id" });
  assert.deepEqual(kbChanges({ ...draft, line_id: "elegoo-rapid-petg", spool_kind: "cardboard" }, s),
    { line_id: "elegoo-rapid-petg", spool_kind: "cardboard" });
  const bare = spool(5);
  assert.deepEqual(kbDraftOf(bare), { line_id: "", spool_kind: "", batch: "", colour_slug: "", seller: "", bought_on: "", low_stock_g: "" });
  assert.deepEqual(kbChanges({ ...kbDraftOf(bare), line_id: "sunlu-petg" }, bare), { line_id: "sunlu-petg" });
  assert.deepEqual(kbChanges(null, s), {});
});

test("an edit with every field and clear stays under the host's 20 values, all strings", () => {
  const s = spool(4, KB);
  const values = { ...changedValues({ ...draftOf(s), brand: "X", material: "Generic PLA", color_name: "a", color_hex: "#000000",
    price: "1", net_g: "2", remaining_g: "3" }, s), active: "1", ...kbChanges({ ...kbDraftOf(s), line_id: "x", spool_kind: "y",
    batch: "z", colour_slug: "w", bought_on: "2026-01-01", low_stock_g: "1", seller: "" }, s) };
  assert.ok(Object.keys(values).length <= 20, String(Object.keys(values).length));
  for (const v of Object.values(values)) assert.equal(typeof v, "string");
});

test("the card's fields are off while a save is in flight", () => {
  const source = Object.fromEntries(readdirSync(new URL("../../multiclaude/addon/tab/src/stock/", import.meta.url))
    .map((name) => [name, readFileSync(new URL(`../../multiclaude/addon/tab/src/stock/${name}`, import.meta.url), "utf8")]));
  // a save that stays on the card starts the drafts again from its answer: nothing may be typed meanwhile
  assert.match(source["LinePicker.jsx"], /<fieldset[^>]*disabled=\{busy\}/);
  assert.match(source["EditSheet.jsx"], /<LinePicker[^>]*busy=\{busy\}/);
  assert.match(source["EditSheet.jsx"], /<fieldset[^>]*disabled=\{busy\}[^>]*>\s*<SpoolFields/);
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
  assert.match(css, /background: rgba\(0, 0, 0, 0\.35\);\s*background: var\(--bt-scrim\)/, "the scrim has a fallback before it");
});

// -- step S: the v3 list and card (plan 2026-12-04-print-tab-stock-v3, Task S2) -------------------------

const sortedIds = (list, sort) => ids(filterSpools(list, "", "", { sort }));
const shelf = [spool(1, { remaining_g: 300, label: "PLA" }), spool(2, { slot: 3, slots: [3], remaining_g: 900 }),
  spool(5, { remaining_g: 300, label: "ABS" }), spool(4, { slot: 1, slots: [1], remaining_g: 50, label: "PLA" })];

test("the four sorts: AMS first (today's order, the default), number up, least left first, material", () => {
  assert.deepEqual(SORTS.map(([, name]) => name), ["Сначала в AMS", "По номеру", "По остатку", "По материалу"]);
  assert.deepEqual(sortedIds(shelf, "ams"), [4, 2, 5, 1]);
  assert.deepEqual(sortedIds(shelf, undefined), [4, 2, 5, 1]);
  assert.deepEqual(sortedIds(shelf, "number"), [1, 2, 4, 5]);
  assert.deepEqual(sortedIds(shelf, "left"), [4, 5, 1, 2]);  // 300 g twice: newest first
  assert.deepEqual(sortedIds(shelf, "material"), [5, 2, 4, 1]);  // ABS, PETG, PLA (newest first)
});

test("sortSpools gives a new array and leaves its input alone", () => {
  const rows = filterSpools(shelf, "", "");
  const before = ids(rows);
  const sorted = sortSpools(rows, "number");
  assert.notEqual(sorted, rows);
  assert.deepEqual(ids(rows), before);
});

test("the sort is kept in storage, unknown or broken storage means AMS first", () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  assert.equal(SORT_KEY, "bambu-tab.stock.sort");
  assert.equal(loadSort(storage), "ams");
  saveSort("left", storage);
  assert.equal(loadSort(storage), "left");
  assert.equal(pickSort("nonsense"), "ams");
  assert.equal(pickSort(null), "ams");
  const broken = { getItem: () => { throw new Error("no"); }, setItem: () => { throw new Error("no"); } };
  assert.equal(loadSort(broken), "ams");
  assert.doesNotThrow(() => saveSort("left", broken));
  assert.equal(loadSort(undefined), "ams");
});

test("place pills and the AMS mark: every place, the external one last, none on the shelf", () => {
  assert.deepEqual(placePills(spool(1, { slot: 2, slots: [2] })), ["Слот 2"]);
  assert.deepEqual(placePills(spool(1, { slot: 0, slots: [3, 0] })), ["Слот 3", "Внешняя"]);
  assert.deepEqual(placePills(spool(1)), []);
  assert.deepEqual(placePills(spool(1, { slot: 4 })), ["Слот 4"]);  // an older service sends only slot
  assert.equal(inAms(spool(1, { slots: [0] })), true);
  assert.equal(inAms(spool(1)), false);
});

test("spoolDisc feeds the slots' spool circle", () => {
  assert.deepEqual(spoolDisc(spool(1)), { color: "#1E4FC8", remaining: 640, net: 1000 });
  assert.equal(spoolDisc(spool(1, { color_hex: "red" })).color, null);
});

test("the card's header: title, subtitle, place pills and the tiles with a value", () => {
  const listed = spool(12, { label: "PLA Matte", color_name: "красный", brand: "Elegoo", slot: 1, slots: [1], price: 520 });
  const head = headOf(listed, null, "₴");
  assert.equal(head.title, "Катушка №12");
  assert.equal(head.subtitle, "PLA Matte красный · Elegoo");
  assert.deepEqual(head.pills, ["Слот 1"]);
  assert.deepEqual(head.tiles, [["Осталось, г", "640"], ["Цена, ₴", "520"]]);
  const card = { ...listed, remaining_g: 628.4, bought_on: "2026-11-12", price: 38.4 };
  assert.deepEqual(headOf(listed, card, "").tiles, [["Осталось, г", "628"], ["Цена", "38,40"], ["Куплена", "12.11.2026"]]);
  assert.equal(headOf(spool(3, { brand: "" }), null, "").subtitle, "PETG синий");
  assert.deepEqual(headOf(spool(3, { price: null, remaining_g: null }), null, "₴").tiles, []);
});

test("the card's tabs", () => {
  assert.deepEqual(CARD_TABS.map(([, label]) => label), ["Обзор", "Печать", "Цены", "Взвешивания", "Данные"]);
});

test("the «Данные» rows: the form's labels, a row without a value left out, «Линейка» always", () => {
  const s = spool(12, { spool_kind: "cardboard", batch: "EL2410", colour_slug: "red", seller: "Rozetka",
    bought_on: "2026-11-12", low_stock_g: 150 });
  assert.deepEqual(dataRows(s, "Elegoo PLA Matte"), [
    ["Линейка", "Elegoo PLA Matte"], ["Тип катушки", "cardboard"], ["Партия", "EL2410"], ["Цвет в базе", "red"],
    ["Продавец", "Rozetka"], ["Куплена", "12.11.2026"], ["Порог «мало», г", "150"], ["Вес нетто, г", "1000"]]);
  assert.deepEqual(dataRows(spool(3, { low_stock_default: 100 }), "без линейки"),
    [["Линейка", "без линейки"], ["Порог «мало», г", "по умолчанию 100"], ["Вес нетто, г", "1000"]]);
});

test("lineTitle: the line's name, «без линейки», a line gone from the catalogue", () => {
  assert.equal(lineTitle({ spool: { line_id: "elegoo-pla-matte" }, line: { brand: "Elegoo", name: "PLA Matte" } }), "Elegoo PLA Matte");
  assert.equal(lineTitle({ spool: { line_id: null }, line: null }), "без линейки");
  assert.equal(lineTitle({ spool: { line_id: "x-1" }, line: null }), "линейка x-1 не найдена");
  assert.equal(lineTitle(null), "без линейки");
});

// -- step S: the screens' source (Tasks S3 to S5) ----------------------------------------------------------

const src = (name) => readFileSync(new URL(`../../multiclaude/addon/tab/src/stock/${name}`, import.meta.url), "utf8");

test("the list draws spool circles with the AMS border, the sort chip and pills", () => {
  const list = src("List.jsx");
  assert.match(list, /<Spool /);
  assert.ok(!list.includes("bt-swatch"), "no swatch in the list");
  assert.match(list, /bt-stock-row-ams/);
  assert.match(list, /inAms\(/);
  assert.match(list, /placePills\(/);
  assert.match(list, /aria-haspopup="dialog"/);
});

test("search and the material chip live for the page, the sort in storage", () => {
  const stock = src("Stock.jsx");
  assert.match(stock, /usePageState\("stock\.query"/);
  assert.match(stock, /usePageState\("stock\.material"/);
  assert.match(stock, /loadSort\(/);
  assert.match(stock, /saveSort\(/);
  assert.match(stock, /bt-stock-bar/);
});

test("the sort sheet is a radio group of the four sorts", () => {
  const sheet = src("SortSheet.jsx");
  assert.match(sheet, /<Sheet /);
  assert.match(sheet, /role="radiogroup"/);
  assert.match(sheet, /role="radio"/);
  assert.match(sheet, /SORTS/);
  assert.match(sheet, /"Сортировка"/);
});

test("badges are the slot sheet's pills, the warn ones orange", () => {
  const badges = src("Badges.jsx");
  assert.match(badges, /bt-pill-warn/);
  assert.ok(!badges.includes("bt-badge-warn"));
});

test("the card has the header, its tabs and its two sheets", () => {
  const card = src("Card.jsx");
  assert.match(card, /<SubTabs /);
  assert.match(card, /cardTabs\(/);
  assert.match(card, /<WeighSheet /);
  assert.match(card, /<EditSheet /);
  assert.match(card, /headOf\(/);
  assert.match(card, /dataRows\(/);
  assert.match(card, /<Twice [^>]*kind="danger"/);
});

test("the weigh sheet keeps one reading per press and the tare rule", () => {
  const weigh = src("WeighSheet.jsx");
  assert.match(weigh, /<Sheet /);
  assert.match(weigh, /if \(busy\) return/);
  assert.match(weigh, /weighLine\(/);
  assert.match(weigh, /tareLine\(/);
});

test("a new spool is added in a sheet, one add per press, then its number", () => {
  const added = src("NewSpool.jsx");
  assert.match(added, /<Sheet /);
  assert.match(added, /"Новая катушка"/);
  assert.match(added, /if \(busy\) return/);
  assert.match(added, /addedNumber\(/);
});

test("no «скоро» placeholder ships (owner, 2026-12-04)", () => {
  for (const [name, source] of sources) assert.ok(!/скоро|Сканировать/.test(source), name);
});

test("AMS first puts the external holder after the AMS slots, a spool in two places by its AMS slot", () => {
  const list = [spool(7, { slot: 0, slots: [0] }), spool(3, { slot: 1, slots: [1] }), spool(9, { slot: 0, slots: [4, 0] }), spool(1)];
  assert.deepEqual(sortedIds(list, "ams"), [3, 9, 7, 1]);
});

// -- «Убранные» and Telegram's back button (fix/tab-polish-head) ------------------------------------------

test("«Убранные» holds the back button: back returns to the list, a card opened from it closes first", async () => {
  const stock = src("Stock.jsx");
  assert.match(stock, /useBack\(all, \(\) => setAll\(false\)\)/);
  assert.match(stock, /useBack\(opened, close\)/);
  assert.ok(stock.indexOf("useBack(all,") < stock.indexOf("useBack(opened,"), "the retired view is held under the card");
  // the stack the two hooks build: list → «Убранные» → a card, then back, back
  const { backStack } = await import("../../multiclaude/addon/tab/src/ui/back.js");
  const set = [];
  const host = { back: (fn) => set.push(fn) };
  let all = false;
  let open = null;
  assert.equal(set.length, 0, "the main list holds nothing: back behaves as before");
  all = true;
  const releaseAll = backStack(host).hold(() => { all = false; releaseAll(); });
  open = 7;
  const releaseCard = backStack(host).hold(() => { open = null; releaseCard(); });
  set.at(-1)();
  assert.deepEqual([all, open], [true, null]);
  set.at(-1)();
  assert.deepEqual([all, open], [false, null]);
  assert.equal(set.at(-1), null, "back on the main list is the host's again");
});

// -- «История калибровок» (tab step 7) ---------------------------------------------------------------------

const cal = (id, extra = {}) => ({ id, scope: "line", scope_key: "", scope_label: "вся линейка", nozzle: "0.4 мм, обычное",
  test: "flow rate", measured_on: "2026-12-03", notes: null, active: true, replaced_on: null,
  rows: [{ key: "filament_flow_ratio", label: "поток", value: 0.98 }, { key: "nozzle_temperature", label: "сопло", value: 245 }],
  ...extra });

test("a calibration covers the spool by its scope", () => {
  const s = { id: 7, colour_slug: "jet-black", batch: "B12" };
  assert.ok(calibrationCovers(cal(1), s));
  assert.ok(calibrationCovers(cal(1, { scope: "colour", scope_key: "jet-black" }), s));
  assert.ok(!calibrationCovers(cal(1, { scope: "colour", scope_key: "white" }), s));
  assert.ok(!calibrationCovers(cal(1, { scope: "colour", scope_key: "jet-black" }), { id: 7 }));
  assert.ok(calibrationCovers(cal(1, { scope: "batch", scope_key: "B12" }), s));
  assert.ok(calibrationCovers(cal(1, { scope: "spool", scope_key: "7" }), s));
  assert.ok(!calibrationCovers(cal(1, { scope: "spool", scope_key: "8" }), s));
});

test("the history: state per spool, values with units, dates as the tab writes them", () => {
  const s = { id: 7, colour_slug: "jet-black" };
  const got = calibrationHistory({ calibrations: [
    cal(3),
    cal(2, { scope: "colour", scope_key: "white", scope_label: "цвет white" }),
    cal(1, { active: false, replaced_on: "2026-12-03", measured_on: "2026-12-01" }),
    cal(0, { active: false, scope: "spool", scope_key: "7" }),
  ] }, s);
  assert.deepEqual(got.map((c) => c.state.label), ["действует", "другой цвет", "заменена 03.12.2026", "выключена"]);
  assert.deepEqual(got.map((c) => c.current), [true, false, false, false]);
  assert.equal(got[0].day, "03.12.2026");
  assert.deepEqual(got[0].rows, [["поток", "0.98"], ["сопло", "245 °C"]]);
  assert.equal(got[2].state.tone, "old");
});

test("the history of nothing, or of a broken answer, is empty", () => {
  assert.deepEqual(calibrationHistory({ calibrations: [] }, {}), []);
  assert.deepEqual(calibrationHistory(null, {}), []);
  assert.deepEqual(calibrationHistory({ calibrations: [null, "x"] }, {}), []);
  assert.match(NO_CALIBRATIONS, /пока нет/);
});

test("the print sub-tab reads the history only for a linked spool", () => {
  const card = readFileSync(new URL("../../multiclaude/addon/tab/src/stock/Card.jsx", import.meta.url), "utf8");
  assert.match(card, /card\.spool\.line_id \? <Calibrations spool=\{card\.spool\} view=\{view\} \/> : null/);
  const comp = readFileSync(new URL("../../multiclaude/addon/tab/src/stock/Calibrations.jsx", import.meta.url), "utf8");
  assert.match(comp, /view\("calibrations", \{ id: spool\.line_id \}\)/);
  assert.ok(!/run\(/.test(comp), "read-only: no actions");
});
