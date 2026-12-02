// The job/model detail and its 3D viewer in the shell (print tab v2, step 4), ported from print.test.mjs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  barPlate, buildsDone, canPrint, detailJob, flowValues, modelsOf, plateChoices, plateNumbers, variantLine,
} from "../../multiclaude/addon/tab/src/detail/detail.js";
import { createViewer, layerCount, layerText, setViewerHooks, sizeText, skippedPlate } from "../../multiclaude/addon/tab/src/detail/opened.js";
import { parse as parseToolpath, lines as toolpathLines } from "../../multiclaude/addon/relay-public/toolpath.js";

const plain = (s) => String(s).replace(/\u00a0/g, " ");
const ticks = async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0)); };

test("models say where they come from and what they need before they print", () => {
  const models = modelsOf([{ id: "s-1", source: "server", printable: false }, { id: "p-1", source: "pc", printable: false, synced_at: 1 },
    { id: "p-2", source: "pc", printable: true }, { id: "j-7", source: "job" }], { "p-1": { kind: "build", state: "running", elapsed_s: 42 } });
  assert.deepEqual(models.map((m) => m.next), ["assistant", "build", "job", null]);
  assert.equal(models[0].badge, "сервер");
  assert.match(models[1].badge, /^с ПК, синхронизировано \d\d:\d\d$/);
  assert.equal(models[2].badge, "с ПК");
  assert.equal(models[3].badge, "задание");
  assert.deepEqual(models[1].task, { kind: "build", state: "running", elapsed_s: 42 });
  assert.equal(modelsOf(null), null);
});

test("a model opened from Модели shows its newest job, a job itself, a gone job nothing", () => {
  const jobs = [{ id: 7, model_id: "s-1" }, { id: 9, model_id: "s-1" }, { id: 8, model_id: null }];
  assert.equal(detailJob(jobs, { kind: "model", id: "s-1" }).id, 9);
  assert.equal(detailJob(jobs, { kind: "job", id: 8 }).id, 8);
  assert.equal(detailJob(jobs, { kind: "job", id: 99 }), null);
  assert.equal(detailJob(jobs, { kind: "model", id: "s-2" }), null);
  assert.equal(detailJob(jobs, null), null);
});

test("plates print from the detail only while the service answers, and the bar prints the plate shown", () => {
  const j = { status: "sliced", plates: [{ index: 1 }, { index: 2 }] };
  assert.equal(canPrint(j, { buttons: ["snapshot"], down: null }), true);
  assert.equal(canPrint({ ...j, status: "chosen" }, { buttons: ["snapshot"], down: null }), true);
  assert.equal(canPrint(j, { buttons: [], down: "x" }), false);
  assert.equal(canPrint({ ...j, status: "new" }, { buttons: ["snapshot"], down: null }), false);
  assert.equal(barPlate(j, 2), 2);
  assert.equal(barPlate(j, 5), 1);
  assert.equal(barPlate(j, 0), 1);
  assert.equal(plain(plateNumbers({ minutes: 85.13, grams: 14.2, cost: 30.987 }, "грн")), "1 ч 25 мин · 14 г · 30,99 грн");
});

test("slicing after an evaluation keeps its winner: only what the owner changed is sent", () => {
  const j = { id: 7, slot: 2, goal: "fast" };
  assert.deepEqual(flowValues(j), { shown: { slot: "2", goal: "fast" }, sent: { job_id: "7", slot: "", goal: "" } });
  assert.deepEqual(flowValues(j, { slot: "0" }).sent, { job_id: "7", slot: "0", goal: "" });
  assert.deepEqual(flowValues(j, { slot: "0" }).shown, { slot: "0", goal: "fast" });
  assert.deepEqual(flowValues({ id: 8, slot: null, goal: null }).shown, { slot: "", goal: "" });
});

test("variant lines and plate choices", () => {
  assert.equal(plain(variantLine({ n: 1, ok: true, minutes: 30, grams: 5, cost: 2, chosen: true }, "грн")), "1. · 30 мин · 5 г · 2 грн · ✓");
  assert.equal(variantLine({ n: 2, ok: false }), "2. не нарезался");
  assert.deepEqual(plateChoices([1, 2], false), [0, 1, 2]);
  assert.deepEqual(plateChoices([1, 2], true), [1, 2]);
  assert.deepEqual(plateChoices([1], false), []);
});

test("a finished build asks the catalog again once", () => {
  const seen = new Set();
  const tasks = { "p-1": { kind: "build", state: "done", started_at: 5 }, "p-2": { kind: "build", state: "running", started_at: 6 },
    "p-3": { kind: "job", state: "done", started_at: 7 } };
  assert.deepEqual(buildsDone(tasks, seen), ["p-1"]);
  assert.deepEqual(buildsDone(tasks, seen), []);
  assert.deepEqual(buildsDone({ "p-1": { kind: "build", state: "done", started_at: 9 } }, seen), ["p-1"]);
});

// -- the viewer controller -------------------------------------------------------------------------

const TP_PLATE = (index, layers) => ({ index, layers: Array.from({ length: layers }, (_, i) => ({ z: 0.2 * (i + 1), number: i + 1, counts: [] })) });

function stub(log, { parse, file = { simplified: false, plates: [TP_PLATE(1, 31), TP_PLATE(2, 5)] } } = {}) {
  return {
    bytes: async (url) => new TextEncoder().encode(url).buffer,
    module: async () => ({
      parse: parse || (() => ({ plates: [1, 2], bbox: [0, 0, 0, 1, 1, 1], groups: [] })),
      mount: (canvas, model, opts) => {
        log.push(["mount", opts, model.groups.length]);
        return { setPlate: (n) => log.push(["plate", n]), destroy: () => log.push(["destroy"]), reset: () => log.push(["reset"]),
          size: () => [120.4, 80, 15.2], setInline: (b) => log.push(["inline", b]), setLines: (l) => log.push(["lines", l]) };
      },
    }),
    toolpath: async () => ({ parse: () => file, lines: (plate, o) => ({ plate: plate.index, upTo: o.upTo, ghost: o.ghost, hidden: [...o.hidden].sort() }) }),
  };
}

function setup(answer = () => ({ text: "ok" }), fileFn = async (key) => `blob:${key}`) {
  const log = [];
  const requests = [];
  const released = [];
  const frames = [];
  let changes = 0;
  const viewer = createViewer({
    request: async (action, values) => { requests.push([action, values]); return answer(action, values); },
    file: fileFn, release: (key) => released.push(key), changed: () => { changes++; },
    makeCanvas: () => ({ tag: "canvas" }), nextFrame: (fn) => { frames.push(fn); return frames.length; },
  });
  return { viewer, log, requests, released, frames, changes: () => changes };
}

const lastLines = (log) => log.filter(([w]) => w === "lines").at(-1)?.[1];

test("an opened model waits for its file, then the viewer mounts on a kit's first plate and switches plates", async () => {
  const s = setup();
  const log = s.log;
  setViewerHooks(stub(log));
  await s.viewer.openModel("s-1", "lamp", true, { "s-1": { key: "old", at: 1 } });
  assert.deepEqual(s.requests, [["model", { id: "s-1" }]]);
  s.viewer.sync({ "s-1": { key: "old", at: 1 } }, [256, 256]);
  assert.equal(s.viewer.get().canvas, null, "the last opening's file is not this one's");
  s.viewer.sync({ "s-1": { key: "k9", at: 2 } }, [250, 250]);
  assert.ok(s.viewer.get().canvas);
  await ticks();
  const [, opts] = log.find(([w]) => w === "mount");
  assert.deepEqual([opts.bed, opts.plate, opts.inline], [[250, 250], 1, true]);
  assert.deepEqual(s.viewer.get().plates, [1, 2]);
  assert.equal(plain(sizeText(s.viewer.get())), "120 × 80 × 15 мм");
  s.viewer.pickPlate(2);
  assert.deepEqual(log.at(-1), ["plate", 2]);
  s.viewer.sync({ "s-1": { key: "k9", at: 2 } });
  assert.equal(log.filter(([w]) => w === "mount").length, 1, "the same file never mounts twice");
});

test("a newer file of the open model wins even when the older load answers last", async () => {
  const gates = {};
  const s = setup(undefined, (key) => new Promise((resolve) => { gates[key] = () => resolve(`blob:${key}`); }));
  const mounts = [];
  const base = stub(s.log);
  setViewerHooks({ ...base, module: async () => ({ ...(await base.module()), mount: (canvas) => { mounts.push(canvas); return { destroy() {}, size: () => null }; } }) });
  await s.viewer.openModel("s-1", "lamp", true, {});
  s.viewer.sync({ "s-1": { key: "a", at: 1 } });
  s.viewer.sync({ "s-1": { key: "b", at: 2 } });
  const shown = s.viewer.get().canvas;
  gates.b();
  await ticks();
  gates.a();
  await ticks();
  assert.equal(mounts.length, 1, "the older file never mounts");
  assert.equal(mounts[0], shown, "the newer file mounts on the canvas shown");
});

test("a preview that won't read, an expired one, a lost context and a refusal each say so", async () => {
  const bad = setup();
  setViewerHooks(stub(bad.log, { parse: () => { throw new Error("bad"); } }));
  await bad.viewer.openModel("s-1", "lamp", true);
  bad.viewer.sync({ "s-1": { key: "k", at: 1 } });
  await ticks();
  assert.equal(bad.viewer.get().error, "Не удалось прочитать модель.");
  const old = setup(undefined, async () => { throw new Error("expired"); });
  setViewerHooks(stub(old.log));
  await old.viewer.openModel("s-1", "lamp");
  old.viewer.sync({ "s-1": { key: "k", at: 1 } });
  await ticks();
  assert.equal(old.viewer.get().error, "Модель устарела, открой её снова.");
  const lost = setup();
  setViewerHooks(stub(lost.log));
  await lost.viewer.openModel("s-1", "lamp");
  lost.viewer.sync({ "s-1": { key: "k", at: 1 } });
  await ticks();
  lost.log.find(([w]) => w === "mount")[1].onLost();
  assert.equal(lost.viewer.get().error, "Телефон выгрузил 3D, открой модель снова.");
  const refused = setup(() => ({ error: "Модели нет." }));
  await refused.viewer.openModel("s-1", "lamp");
  assert.equal(refused.viewer.get().error, "Модели нет.");
});

test("reopening a model lets the old viewer and its file go, Back before an answer leaves nothing", async () => {
  const s = setup();
  setViewerHooks(stub(s.log));
  await s.viewer.openModel("s-1", "lamp");
  s.viewer.sync({ "s-1": { key: "k1", at: 1 } });
  await ticks();
  await s.viewer.openModel("s-2", "hook", false, { "s-1": { key: "k1", at: 1 } });
  assert.deepEqual(s.log.at(-1), ["destroy"]);
  assert.deepEqual(s.released, ["k1"]);
  let release;
  const slow = setup(() => new Promise((r) => { release = r; }));
  const opening = slow.viewer.openModel("s-1", "lamp");
  slow.viewer.close();
  release({ error: "late" });
  await opening;
  assert.equal(slow.viewer.get(), null);
});

test("the first touch is told once, full screen turns the viewer's inline off and back", async () => {
  const s = setup();
  setViewerHooks(stub(s.log));
  await s.viewer.openModel("s-1", "lamp");
  s.viewer.sync({ "s-1": { key: "k", at: 1 } });
  await ticks();
  const { onTouch } = s.log.find(([w]) => w === "mount")[1];
  const before = s.changes();
  onTouch();
  onTouch();
  assert.equal(s.viewer.get().touched, true);
  assert.equal(s.changes(), before + 1);
  s.viewer.fullScreen(true);
  s.viewer.fullScreen(false);
  assert.deepEqual(s.log.filter(([w]) => w === "inline").map(([, b]) => b), [false, true]);
  s.viewer.reset();
  assert.deepEqual(s.log.at(-1), ["reset"]);
});

const pathsJob = (extra = {}) => ({ id: 8, name: "hook", status: "sliced", model_id: "j-8", toolpath: 4,
  plates: [{ index: 1, minutes: 10 }], ...extra });

async function openPaths(file, job = pathsJob()) {
  const s = setup();
  setViewerHooks(stub(s.log, { file }));
  await s.viewer.openPaths(job);
  s.viewer.sync({ "tp:8": { key: "t1", at: 1 } });
  await ticks();
  return s;
}

test("Траектории asks the router and draws the plate's top layer in an empty model", async () => {
  const s = await openPaths();
  assert.deepEqual(s.requests, [["toolpath", { job_id: "8" }]]);
  assert.equal(s.log.find(([w]) => w === "mount")[2], 0);
  assert.equal(s.log.find(([w]) => w === "mount")[1].plate, 0);
  assert.deepEqual(lastLines(s.log), { plate: 1, upTo: 30, ghost: true, hidden: [] });
  assert.equal(plain(layerText(s.viewer.get())), "слой 31 из 31 · 6,2 мм");
  assert.equal(layerCount(s.viewer.get()), 31);
});

test("the slider draws once per frame with the last value, the toggles change the lines", async () => {
  const s = await openPaths();
  for (const n of [3, 4, 12]) s.viewer.setUpTo(n);
  assert.equal(plain(layerText(s.viewer.get())), "слой 13 из 31 · 2,6 мм", "the label follows at once");
  assert.equal(s.frames.length, 1);
  s.frames[0]();
  assert.equal(lastLines(s.log).upTo, 12);
  s.viewer.toggleGhost();
  assert.equal(lastLines(s.log).ghost, false);
  s.viewer.flip(["support"]);
  s.viewer.flip(["sparse_infill", "internal_solid_infill"]);
  assert.deepEqual(lastLines(s.log).hidden, ["internal_solid_infill", "sparse_infill", "support"]);
  s.viewer.flip(["support"]);
  assert.deepEqual(lastLines(s.log).hidden, ["internal_solid_infill", "sparse_infill"]);
  assert.equal(lastLines(s.log).upTo, 12);
});

test("a kit's toolpaths open on the plate shown, list every plate, and say which one was left out", async () => {
  const kit = pathsJob({ kind: "kit", plates: [{ index: 1 }, { index: 2 }, { index: 3 }] });
  const s = setup();
  setViewerHooks(stub(s.log, { file: { simplified: true, plates: [TP_PLATE(1, 3), TP_PLATE(2, 5)] } }));
  await s.viewer.openModel("j-8", "hook");
  s.viewer.sync({ "j-8": { key: "m1", at: 1 } });
  await ticks();
  s.viewer.pickPlate(2);
  await s.viewer.openPaths(kit, { "j-8": { key: "m1", at: 1 } });
  s.viewer.sync({ "tp:8": { key: "t1", at: 2 } });
  await ticks();
  assert.deepEqual(s.viewer.get().plates, [1, 2, 3]);
  assert.equal(lastLines(s.log).plate, 2);
  assert.equal(s.viewer.get().file.simplified, true);
  s.viewer.pickPlate(3);
  assert.equal(lastLines(s.log), null, "none of another plate's lines stay");
  assert.equal(skippedPlate(s.viewer.get()), "Траектории стола 3 не построены: его G-code слишком большой.");
  s.viewer.pickPlate(1);
  assert.deepEqual(lastLines(s.log), { plate: 1, upTo: 2, ghost: true, hidden: [] });
  assert.equal(skippedPlate(s.viewer.get()), null);
});

test("a re-slice while the toolpaths are open goes back to the model, new toolpaths too, a job without a model closes", async () => {
  const s = await openPaths();
  s.viewer.follow(pathsJob());
  assert.equal(s.viewer.get().mode, "paths", "the same toolpaths stay");
  s.viewer.follow(pathsJob({ status: "slicing", toolpath: null }));
  await ticks();
  assert.equal(s.viewer.get().mode, "model");
  assert.ok(s.log.some(([w]) => w === "destroy"));
  assert.deepEqual(s.requests.at(-1), ["model", { id: "j-8" }]);
  const again = await openPaths();
  again.viewer.follow(pathsJob({ toolpath: 5 }));
  assert.equal(again.viewer.get().mode, "model");
  const alone = await openPaths(undefined, pathsJob({ model_id: null }));
  alone.viewer.follow(pathsJob({ model_id: null, toolpath: 9 }));
  assert.equal(alone.viewer.get(), null);
});

test("toolpaths' own errors: refused, expired, unreadable, lost", async () => {
  const refused = setup(() => ({ error: "траекторий нет, нарежь заново" }));
  await refused.viewer.openPaths(pathsJob());
  assert.equal(refused.viewer.get().error, "траекторий нет, нарежь заново");
  const old = setup(undefined, async () => { throw new Error("expired"); });
  setViewerHooks(stub(old.log));
  await old.viewer.openPaths(pathsJob());
  old.viewer.sync({ "tp:8": { key: "t", at: 1 } });
  await ticks();
  assert.equal(old.viewer.get().error, "Траектории устарели, открой их снова.");
  const empty = setup();
  setViewerHooks(stub(empty.log, { file: { simplified: false, plates: [] } }));
  await empty.viewer.openPaths(pathsJob({ plates: [] }));
  empty.viewer.sync({ "tp:8": { key: "t", at: 1 } });
  await ticks();
  assert.equal(empty.viewer.get().error, "Не удалось прочитать траектории.");
  const lost = await openPaths();
  lost.log.find(([w]) => w === "mount")[1].onLost();
  assert.equal(lost.viewer.get().error, "Телефон выгрузил 3D, открой траектории снова.");
});

test("the real toolpath parser reads a kit fixture through the controller", async () => {
  const bytes = readFileSync(new URL("./fixtures/kit.toolpath.bin", import.meta.url));
  const s = setup();
  setViewerHooks({ ...stub(s.log), bytes: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength),
    toolpath: async () => ({ parse: parseToolpath, lines: toolpathLines }) });
  await s.viewer.openPaths(pathsJob({ kind: "kit", plates: [{ index: 1 }, { index: 2 }] }));
  s.viewer.sync({ "tp:8": { key: "t", at: 1 } });
  await ticks();
  assert.equal(s.viewer.get().error, null);
  assert.ok(s.viewer.get().plates.length >= 1);
  assert.ok(lastLines(s.log) !== undefined);
});
