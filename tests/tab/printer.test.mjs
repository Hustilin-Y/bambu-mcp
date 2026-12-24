// «Принтер» in the shell (print tab v2, step 4): the page's view logic, ported from print.test.mjs, and the sub-tabs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { money } from "../../multiclaude/addon/tab/src/format.js";
import { createThumbs, jobNumbers, jobsLayout, printable, printerView as view, speedName, stepOf, tilesOf } from "../../multiclaude/addon/tab/src/printer/printer.js";
import { SUBTAB_KEY, loadSubtab, pickSubtab, saveSubtab, subtabItems } from "../../multiclaude/addon/tab/src/printer/subtabs.js";

const NOW = 1_700_000_000;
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
const sliced = (id, extra = {}) => ({ id, name: `job${id}`, kind: "part", status: "sliced", on_server: true,
  plates: [{ index: 1, minutes: 5, grams: 1, cost: 2, picture: true }], ...extra });
const ready = { id: 7, name: "drawer", kind: "part", status: "sliced", plates: [{ index: 1, minutes: 10 }] };
const STRIP = [
  { slot: 1, tray_type: "PETG", color_rgba: "FFFFFFFF", spool: { material: "PETG", color_name: "белый", color_hex: "#FFFFFF", remaining_g: 994 } },
  { slot: 2, tray_type: "PLA", color_rgba: "0000FFFF", spool: { material: "PLA", color_name: "синий", color_hex: "#0000FF", remaining_g: 120 } },
  { slot: "external", tray_type: null, color_rgba: null, spool: null },
];
const plain = (s) => String(s).replace(/\u00a0/g, " ");

test("pause only while running, resume needs a control pending, stop follows the stoppable states", () => {
  assert.ok(view(state("RUNNING")).buttons.includes("pause"));
  assert.ok(!view(state("PAUSE")).buttons.includes("pause"));
  assert.ok(!view(state("PAUSE")).buttons.includes("resume"));
  const v = view(state("PAUSE", { pending: [control(["▶️ Продолжить", "Остановить…"])] }));
  assert.ok(v.buttons.includes("resume"));
  assert.deepEqual(v.resume, { message_id: "9", index: 0, label: "▶️ Продолжить" });
  assert.ok(view(state("PREPARE")).buttons.includes("stop"));
  assert.ok(!view(state("FINISH")).buttons.includes("stop"));
  const a1 = state("PREPARE");
  a1.snapshot.printer = { ...printer, stoppable_states: ["RUNNING"] };
  assert.ok(!view(a1).buttons.includes("stop"));
  assert.ok(view(state("IDLE")).buttons.includes("snapshot"));
});

test("down keeps the data and offers no button, no state yet is loading", () => {
  const s = state("RUNNING");
  s.down = "Сервис принтера не отвечает";
  const v = view(s);
  assert.equal(v.down, s.down);
  assert.equal(v.status.state, "RUNNING");
  assert.deepEqual(v.buttons, []);
  assert.equal(v.hero.tone, "down");
  const none = view(null);
  assert.equal(none.loading, true);
  assert.deepEqual(none.buttons, []);
  assert.deepEqual(view({ down: "x" }).down, "x");
});

test("a note is shown until its time is over, also from a state the router kept while the tab was closed", () => {
  const s = state("FINISH", { notes: [{ at: NOW - 200, until: NOW, text: "Печать началась" },
    { at: NOW - 200, until: NOW + 3400, text: "Старт не подтвердился, проверь принтер" }] });
  assert.deepEqual(view(s, NOW).notes, ["Старт не подтвердился, проверь принтер"]);
});

test("a1 state shows one external slot, notes and the confirmation flag", () => {
  const v = view(state("IDLE", { slots: [{ slot: "external", tray_type: "PLA", color_rgba: "FFFFFFFF", spool: null }],
    notes: [{ at: 1, text: "Печать не подготовлена: принтер занят" }], pending: [control(["a"])] }));
  assert.equal(v.slots.length, 1);
  assert.equal(v.slots[0].label, "Внешняя катушка");
  assert.equal(v.slots[0].number, 0);
  assert.deepEqual(v.notes, ["Печать не подготовлена: принтер занят"]);
  assert.equal(v.confirmOpen, false);
  assert.equal(view(state("IDLE", { pending: [{ message_id: "1", kind: "stop", labels: [] }] })).confirmOpen, true);
});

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

test("finished, failed after a stop, an error, paused, idle and down read as before", () => {
  const done = view(state("FINISH"), NOW).hero;
  assert.deepEqual([done.tone, done.word, done.progress, done.line], ["done", "Готово", null, "сними деталь со стола"]);
  const failed = view(state("FAILED", { jobs: [sliced(7)], status: { gcode_state: "FAILED", hms: [] } }), NOW);
  assert.equal(failed.hero.word, "Печать прервана");
  assert.equal(failed.hero.line, "сними деталь со стола, если она там");
  assert.equal(failed.jobs[0].printBlocked, null);
  assert.equal(view(state("UNKNOWN", { jobs: [sliced(7)] }), NOW).jobs[0].printBlocked, null);
  const error = view(state("FAILED", { status: { gcode_state: "FAILED", hms: [{ code: "0300_0100_0001_0007", severity: "fatal", text: null }] } }), NOW).hero;
  assert.deepEqual([error.tone, error.word, error.line, error.codes], ["error", "Ошибка принтера", "принтер сообщил об ошибке", ["0300_0100_0001_0007"]]);
  const paused = view(state("PAUSE", { pending: [control(["▶️ Продолжить"])],
    status: { gcode_state: "PAUSE", percent: 50, hms: [{ code: "1", severity: "serious", text: "Filament runout" }] } }), NOW).hero;
  assert.deepEqual([paused.tone, paused.word, paused.line, paused.actions], ["pause", "На паузе", "Filament runout", ["resume"]]);
  const bare = view(state("PAUSE", { jobs: [sliced(7)], status: { gcode_state: "PAUSE", remaining_min: 30, hms: [] } }), NOW);
  assert.equal(bare.jobs[0].printBlocked, "Принтер на паузе");
  assert.equal(bare.hero.line, "на паузе. продолжить можно на принтере");
  const idle = view(state("IDLE", { jobs: [{ id: 3, name: "new one", status: "new", plates: [] }, ready] }), NOW).hero;
  assert.deepEqual([idle.tone, idle.word, idle.print], ["idle", "Свободен", { job_id: 7, plate: 1, name: "drawer" }]);
  const down = view({ ...state("RUNNING"), down: "x", updated: NOW - 300 }, NOW).hero;
  assert.equal(down.word, "Нет связи с сервисом принтера");
  assert.match(down.line, /^Данные на \d\d:\d\d\.$/);
  assert.equal(down.stop, false);
});

test("a print is blocked with the reason: down, a confirmation waits, busy until the end time", () => {
  assert.equal(view({ ...state("IDLE", { jobs: [sliced(7)] }), down: "x" }).jobs[0].printBlocked, "Сервис не отвечает");
  assert.equal(view(state("IDLE", { jobs: [sliced(7)], pending: [{ message_id: "1", kind: "start", labels: [] }] })).jobs[0].printBlocked,
    "Подтверждение уже ждёт");
  assert.match(view(state("RUNNING", { jobs: [sliced(7)] }), NOW).jobs[0].printBlocked, /^Принтер занят до \d\d:\d\d$/);
  const s = state("RUNNING", { jobs: [sliced(7)] });
  s.snapshot.status.remaining_min = null;
  assert.equal(view(s).jobs[0].printBlocked, "Принтер занят");
});

test("job statuses read in Russian, rows know their numbers and whether they print at once", () => {
  const jobs = ["new", "slicing", "sliced", "slice_failed", "odd"].map((status, i) => ({ id: i + 1, name: `p${i}`, status, plates: [] }));
  assert.deepEqual(view(state("IDLE", { jobs })).jobs.map((j) => j.statusLabel), ["Новое", "Нарезается…", "Готово к печати", "Не нарезалось", "odd"]);
  const kit = view(state("IDLE", { jobs: [{ id: 7, name: "b", kind: "kit", status: "sliced",
    plates: [{ index: 1, minutes: 60, grams: 12.5, cost: 9.1 }, { index: 2, minutes: 5, grams: 1, cost: null }] }] })).jobs[0];
  assert.equal(plain(jobNumbers(kit, "грн", money)), "2 стола · 1 ч 5 мин · 14 г · 9,10 грн");
  assert.equal(printable(kit), false);
  const part = view(state("IDLE", { jobs: [sliced(8, { plates: [{ index: 1, minutes: 5, grams: 1, cost: null }] })] })).jobs[0];
  assert.equal(plain(jobNumbers(part, "грн", money)), "5 мин · 1 г");
  assert.equal(printable(part), true);
  assert.equal(jobNumbers({ plates: [] }, "", money), "");
});

test("slots are chips with material and grams, the one in use marked only while printing", () => {
  const printing = view(state("RUNNING", { slots: STRIP, status: { gcode_state: "RUNNING", slot_in_use: 2, hms: [] } }), NOW);
  assert.deepEqual(printing.slots.map((s) => [plain(s.chip), s.inUse]), [["PETG 994 г", false], ["PLA 120 г", true], ["Внешняя", false]]);
  const idle = view(state("IDLE", { slots: STRIP, status: { gcode_state: "IDLE", slot_in_use: 2, hms: [] } }), NOW);
  assert.ok(idle.slots.every((s) => !s.inUse));
  const ext = view(state("RUNNING", { slots: [{ slot: "external", tray_type: "PLA", spool: { id: 3, material: "PLA", remaining_g: 5 } }],
    status: { gcode_state: "RUNNING", slot_in_use: "external", hms: [] } }));
  assert.equal(ext.slots[0].inUse, true);
});

test("a slot names its spool's colour, an absent spool is «вынута» except on the external holder", () => {
  const v = view(state("IDLE", { slots: [{ slot: 2, tray_type: "PETG", color_rgba: "0000FFFF",
    spool: { id: 5, material: "PETG", color_name: "синий", color_hex: "#0000FF", remaining_g: 994.4 } },
  { slot: 3, present: false, tray_type: null, color_rgba: "FF0000FF", spool: { id: 9, material: "PLA", remaining_g: 5 } },
  { slot: "external", present: false, tray_type: "PLA", spool: { id: 4, material: "PLA", remaining_g: 50 } },
  { slot: 4, ask: true, tray_type: "PLA", color_rgba: "00FF00FF", spool: null }] }));
  assert.equal(`${v.slots[0].label}: ${v.slots[0].material}`, "Слот 2: PETG синий");
  assert.equal(plain(v.slots[0].grams), "994 г");
  assert.equal(v.slots[0].color, "#0000FF");
  assert.equal(v.slots[1].chip, "пусто · №9 вынута");
  assert.equal(v.slots[1].color, null);
  assert.ok(!/вынута/.test(v.slots[2].chip));
  assert.equal(v.slots[3].chip, "❓ PLA");
  assert.equal(v.slots[3].color, "#00FF00");
});

test("a slot's badges are words, the «!» only for low or dry_due", () => {
  const withBadges = (badges) => [{ ...STRIP[0], spool: { ...STRIP[0].spool, id: 4, badges } }];
  const slot = (badges) => view(state("IDLE", { slots: withBadges(badges) }), NOW).slots[0];
  assert.deepEqual(slot(["low", "dry_due", "no_calibration", "no_line", "new_one"]).badges, ["мало", "пора сушить", "нет калибровки", "без линейки"]);
  assert.equal(plain(slot(["low"]).chip), "PETG 994 г");
  assert.equal(slot(["no_calibration"]).alert, false);
  assert.equal(slot(["no_line", "no_calibration"]).alert, false);
  assert.equal(slot(["low"]).alert, true);
  assert.equal(slot(["dry_due", "no_calibration"]).alert, true);
  const away = view(state("IDLE", { slots: [{ slot: 3, present: false, spool: { id: 9, material: "PLA", badges: ["low"] } }] })).slots[0];
  assert.deepEqual([away.badges, away.alert], [[], false]);
});

test("history: outcomes in Russian, why grams are unknown", () => {
  const history = [{ name: "ring", outcome: "finished", grams: null, grams_note: "файла печати нет на флешке принтера", cost: 1 },
    { name: "a", outcome: "cancelled", grams: 3 }, { name: "b", outcome: null }, { name: "c", outcome: "failed" }];
  const v = view(state("IDLE", { history }));
  assert.deepEqual(v.history.map((h) => h.outcome), ["готово", "остановлено", "идёт", "ошибка"]);
  assert.equal(v.history[0].gramsNote, "граммы неизвестны: файла печати нет на флешке принтера");
  assert.equal(v.history[1].gramsNote, null);
});

test("view lists the pictures and the service's prepare", () => {
  const s = { ...state("IDLE", { preparing: { job_id: 7, plate: 1 } }), files: [{ name: "camera", key: "c", at: 1 }, { name: "plate:7:1", key: "p", at: 2 }] };
  const v = view(s);
  assert.deepEqual(v.camera, { key: "c", at: 1 });
  assert.deepEqual(v.plates["7:1"], { key: "p", at: 2 });
  assert.deepEqual(v.preparing, { job_id: 7, plate: 1 });
});

test("rows ask for their thumbnails once, at most 12 at a time", () => {
  const sent = [];
  const thumbs = createThumbs((names) => { sent.push(names); return Promise.resolve({ text: "ok" }); });
  const jobs = Array.from({ length: 15 }, (_, i) => sliced(i + 1));
  thumbs.ask(view(state("IDLE", { jobs })));
  thumbs.ask(view(state("IDLE", { jobs })));
  assert.equal(sent[0].length, 12);
  assert.equal(sent[0][0], "plate:1:1");
  const asked = sent.flat();
  assert.equal(new Set(asked).size, asked.length);
  assert.equal(asked.length, 15);
  const before = sent.length;
  thumbs.ask(view(state("IDLE", { jobs: [sliced(20, { plates: [{ index: 1 }] }), { ...sliced(21), status: "new" }] })));
  assert.equal(sent.length, before, "no picture, not sliced: nothing asked");
});

test("a thumbnail that left the state is asked again, a failed request lets its names be asked again", async () => {
  const sent = [];
  let answer = { text: "ok" };
  const thumbs = createThumbs((names) => { sent.push(names.join(",")); return Promise.resolve(answer); });
  const jobs = [sliced(7)];
  thumbs.ask(view(state("IDLE", { jobs })));
  thumbs.ask(view({ ...state("IDLE", { jobs }), thumbs: { "plate:7:1": { key: "t", at: 1 } } }));
  thumbs.ask(view(state("IDLE", { jobs })));
  assert.deepEqual(sent, ["plate:7:1", "plate:7:1"]);
  answer = { error: "Слишком много запросов сразу. Повтори через пару секунд." };
  const other = createThumbs((names) => { sent.push(names.join(",")); return Promise.resolve(answer); });
  other.ask(view(state("IDLE", { jobs: [sliced(8)] })));
  await new Promise((r) => setTimeout(r, 0));
  other.ask(view(state("IDLE", { jobs: [sliced(8)] })));
  assert.deepEqual(sent.slice(2), ["plate:8:1", "plate:8:1"]);
});

const memory = (init = {}) => {
  const data = { ...init };
  return { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); }, data };
};

test("the sub-tabs are Задания, Слоты, История, the choice is kept, a broken one falls back to Задания", () => {
  assert.deepEqual(subtabItems(null).map((s) => [s.id, s.label]), [["jobs", "Задания"], ["slots", "Слоты"], ["history", "История"]]);
  for (const stored of [null, "", "odd", "__proto__"]) assert.equal(pickSubtab(stored), "jobs");
  const storage = memory();
  assert.equal(loadSubtab(storage), "jobs");
  saveSubtab("slots", storage);
  assert.equal(storage.data[SUBTAB_KEY], "slots");
  assert.equal(loadSubtab(storage), "slots");
  const broken = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  assert.equal(loadSubtab(broken), "jobs");
  assert.doesNotThrow(() => saveSubtab("slots", broken));
});

test("Задания counts the jobs, Слоты carries «!» for low, dry_due or an asking slot, never for the word-only badges", () => {
  const items = (extra) => Object.fromEntries(subtabItems(view(state("IDLE", extra))).map((s) => [s.id, s]));
  assert.equal(items({ jobs: [sliced(1), sliced(2), sliced(3)] }).jobs.count, "3");
  assert.equal(items({}).jobs.count, null);
  const slot = (badges, more = {}) => [{ ...STRIP[0], ...more, spool: { ...STRIP[0].spool, id: 4, badges } }];
  assert.equal(items({ slots: slot(["no_calibration", "no_line"]) }).slots.alert, false);
  assert.equal(items({ slots: slot(["low"]) }).slots.alert, true);
  assert.equal(items({ slots: slot(["dry_due"]) }).slots.alert, true);
  assert.equal(items({ slots: slot([], { ask: true }) }).slots.alert, true);
  assert.equal(items({ slots: slot(["low"]) }).history.alert, false);
});

// ---- the visual step (plan 2026-12-03-print-tab-visual, Tasks 6 and 8) -----------------------------------

const MID = { nozzle: 255, nozzle_target: 255, bed: 70, bed_target: 70, chamber: 39, fan_part: 90, fan_aux: 50,
  fan_chamber: 50, speed_level: 2, speed_percent: 100 };
const withStatus = (gcode, status, extra = {}) => {
  const s = state(gcode, extra);
  Object.assign(s.snapshot.status, status);
  return s;
};

test("tiles read the telemetry in the owner's order, a target of 0 drops the slash", () => {
  const v = view(withStatus("RUNNING", { telemetry: MID }));
  assert.deepEqual(v.tiles.map((t) => [t.label, t.value, t.unit]), [
    ["Сопло", "255", "/255°C"], ["Стол", "70", "/70°C"], ["Камера", "39", "°C"], ["Обдув детали", "90", "%"],
    ["Боковой вентилятор", "50", "%"], ["Скорость", "Стандарт", "100%"]]);
  assert.deepEqual(tilesOf({ ...MID, nozzle_target: 0, bed_target: null }).slice(0, 2).map((t) => t.unit), ["°C", "°C"]);
  assert.deepEqual([1, 2, 3, 4, 5, null].map(speedName), ["Тихий", "Стандарт", "Спорт", "Турбо", null, null]);
});

test("without telemetry (an older service) the six tiles say nothing, the chips are gone", () => {
  for (const t of [undefined, null, {}, { nozzle: "hot" }]) {
    const v = view(withStatus("IDLE", { telemetry: t }));
    assert.equal(v.tiles.length, 6);
    assert.ok(v.tiles.every((x) => x.value === null), JSON.stringify(t));
    assert.deepEqual(v.chips, { nozzle: null, bed: null });
  }
  assert.deepEqual(view(withStatus("RUNNING", { telemetry: MID })).chips.nozzle, { value: "255", unit: "/255°C" });
});

test("the task row: percent, time left, layer and the end time, the running job's thumbnail", () => {
  const thumb = { key: "tk", at: 1 };
  const s = withStatus("RUNNING", { layer: 50, total_layers: 120, job_id: 7, job_plate: 2, plate: 2 });
  s.thumbs = { "plate:7:2": thumb };
  const v = view(s, NOW);
  const until = new Date((NOW + 72 * 60) * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  assert.equal(v.task.percent, 42);
  assert.equal(plain(v.task.left), "ещё 1 ч 12 мин");
  assert.equal(plain(v.task.layer), `Слой 50/120 · до ${until}`);
  assert.equal(v.task.title, "bracket · стол 2");
  assert.deepEqual(v.task.thumb, thumb);
  assert.deepEqual(v.running, { jobId: 7, plate: 2, layer: 50, total: 120, paths: null, step: null, preparing: false, still: false });
  assert.equal(view(withStatus("RUNNING", { job_id: null })).task.thumb, null);
});

test("the task row without progress says the state's word and line", () => {
  const idle = view(state("IDLE"), NOW).task;
  assert.equal(idle.percent, null);
  assert.equal(idle.word, "Свободен");
  const paused = view(withStatus("PAUSE", { hms: [{ code: "0300", severity: "common", text: "Кончился пластик" }] }), NOW).task;
  assert.equal(paused.percent, 42);
  assert.equal(paused.word, "На паузе");
  assert.match(paused.line, /Кончился пластик/);
  const down = view({ ...state("RUNNING"), down: "Сервис принтера не отвечает" }, NOW).task;
  assert.equal(down.word, "Нет связи с сервисом принтера");
});

test("the compact strip on «Слоты» and «История»: the state or what prints, percent and time left", () => {
  assert.deepEqual({ ...view(state("RUNNING"), NOW).strip, right: plain(view(state("RUNNING"), NOW).strip.right) },
    { title: "Печатает · bracket", right: "42% · ещё 1 ч 12 мин", percent: 42 });
  assert.deepEqual(view(state("IDLE"), NOW).strip, { title: "Свободен", right: null, percent: null });
  assert.equal(view({ ...state("RUNNING"), down: "x" }, NOW).strip.title, "Нет связи с сервисом принтера");
  assert.equal(view({ ...state("RUNNING"), down: "x" }, NOW).strip.percent, null);
});

test("no view field renders null or undefined as text", () => {
  for (const gcode of ["IDLE", "RUNNING", "PAUSE", "FINISH", "FAILED", "UNKNOWN"]) {
    const v = view(withStatus(gcode, { job_name: null, layer: null, telemetry: { nozzle: 20 } }), NOW);
    const strings = [];
    const walk = (x) => (typeof x === "string" ? strings.push(x) : x && typeof x === "object" ? Object.values(x).forEach(walk) : null);
    walk([v.tiles, v.chips, v.task, v.strip]);
    for (const text of strings) assert.ok(!/null|undefined|NaN/.test(text), `${gcode}: ${text}`);
  }
});

test("the first ready job leads, other ready jobs follow, then the rest, each in snapshot order", () => {
  const job = (id, status) => ({ id, status });
  const { lead, rest } = jobsLayout([job(1, "new"), job(2, "sliced"), job(3, "sliced"), job(4, "slicing")]);
  assert.equal(lead.id, 2);
  assert.deepEqual(rest.map((j) => j.id), [3, 1, 4]);
  assert.deepEqual(jobsLayout([job(1, "new")]), { lead: null, rest: [job(1, "new")] });
  assert.deepEqual(jobsLayout([]), { lead: null, rest: [] });
});

test("the task row does not repeat «на паузе» under the word, a reason stays", () => {
  const bare = view(state("PAUSE", { pending: [control(["▶️ Продолжить"])], status: { gcode_state: "PAUSE", percent: 50, hms: [] } }), NOW);
  assert.equal(bare.hero.line, "на паузе");
  assert.equal(bare.task.line, null);
  const why = view(state("PAUSE", { pending: [control(["▶️ Продолжить"])],
    status: { gcode_state: "PAUSE", percent: 50, hms: [{ code: "1", severity: "serious", text: "Filament runout" }] } }), NOW);
  assert.equal(why.task.line, "Filament runout");
});

test("a print started elsewhere carries the service's toolpaths, only without a job", () => {
  const paths = { toolpath_print: 12, toolpath: 1700000000123, toolpath_kb: 640, toolpath_plate: 2 };
  assert.deepEqual(view(withStatus("RUNNING", { job_id: null, ...paths })).running.paths,
    { printId: 12, version: 1700000000123, kb: 640, plate: 2 });
  assert.equal(view(withStatus("RUNNING", { job_id: 7, ...paths })).running.paths, null);
  assert.equal(view(withStatus("RUNNING", { job_id: null })).running.paths, null);
  assert.equal(view(withStatus("RUNNING", { job_id: null, ...paths, toolpath: null })).running.paths, null);
});

test("the printer's step: preparing before the first layer, the head still on any step but printing", () => {
  const step = (code, text) => ({ stage: { code, text } });
  const prep = view(withStatus("RUNNING", { layer: 0, total_layers: 120, ...step(11, "Определение пластины") }), NOW);
  assert.deepEqual([prep.running.preparing, prep.running.still], [true, true]);
  assert.equal(plain(prep.task.layer).startsWith("Подготовка: Определение пластины"), true);
  assert.ok(!plain(prep.task.layer).includes("Слой"));
  const unknown = view(withStatus("RUNNING", { layer: 0, total_layers: 120, ...step(99, "Подготовка") }), NOW);
  assert.ok(plain(unknown.task.layer).startsWith("Подготовка") && !plain(unknown.task.layer).includes("Подготовка:"));
  const printing = view(withStatus("RUNNING", { layer: 50, total_layers: 120, ...step(0, "Печать") }), NOW);
  assert.deepEqual([printing.running.preparing, printing.running.still], [false, false]);
  assert.ok(plain(printing.task.layer).startsWith("Слой 50/120"));
  const change = view(withStatus("RUNNING", { layer: 50, total_layers: 120, ...step(4, "Смена пластика") }), NOW);
  assert.deepEqual([change.running.preparing, change.running.still], [false, true]);  // a stop mid-print
  assert.deepEqual([view(withStatus("PREPARE", {}), NOW).running.preparing, view(withStatus("PAUSE", {}), NOW).running.still], [true, true]);
  const old = view(withStatus("RUNNING", { layer: 0, total_layers: 120 }), NOW);  // an older service: no step
  assert.deepEqual([old.running.step, old.running.preparing, old.running.still], [null, false, false]);
  assert.equal(stepOf({ stage: { code: "x" } }, "RUNNING").step, null);
});
