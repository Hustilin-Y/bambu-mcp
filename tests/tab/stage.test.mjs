// The status card's stage (plan 2026-12-03-print-tab-visual): frame or empty plate in PR 2, the 3D modes in PR 3.
import { test } from "node:test";
import assert from "node:assert/strict";
import { FRAME_FRESH_S, stageKind } from "../../multiclaude/addon/tab/src/printer/stage.js";

const NOW = 1_700_000_000;
const v = (state, at, extra = {}) => ({ status: { state }, camera: at == null ? null : { key: "c", at }, down: null, ...extra });

test("printing shows the last frame whatever its age, nothing without one", () => {
  assert.equal(stageKind(v("RUNNING", NOW - 3600), NOW), "frame");
  assert.equal(stageKind(v("PAUSE", NOW - 10), NOW), "frame");
  assert.equal(stageKind(v("RUNNING", null), NOW), "empty");
});

test("idle shows a frame under ten minutes old, else the empty plate", () => {
  assert.equal(stageKind(v("IDLE", NOW - FRAME_FRESH_S + 1), NOW), "frame");
  assert.equal(stageKind(v("IDLE", NOW - FRAME_FRESH_S - 1), NOW), "empty");
  assert.equal(stageKind(v("RUNNING", NOW - FRAME_FRESH_S - 1, { down: "x" }), NOW), "empty");
});

test("the camera button turns the stage to the other one, only with a frame", () => {
  assert.equal(stageKind(v("IDLE", NOW - 86400), NOW, true), "frame");
  assert.equal(stageKind(v("RUNNING", NOW - 10), NOW, true), "empty");
  assert.equal(stageKind(v("IDLE", null), NOW, true), "empty");
  assert.equal(stageKind(null, NOW), "empty");
});

// -- PR 3: the 3D modes and the controller ------------------------------------------------------
import { readFileSync } from "node:fs";
import { clearPathsFile, loadPathsFile } from "../../multiclaude/addon/tab/src/detail/pathsFile.js";
import { clipZ, createStage, displayKind, headScale, layerIndex, markerAt, markerPath, shownLayer, stageFps, stageMode, stepChip }
  from "../../multiclaude/addon/tab/src/printer/stage.js";
import * as toolpath from "../../multiclaude/addon/relay-public/toolpath.js";

const job = (id, extra = {}) => ({ id, name: `job${id}`, status: "printing", plates: [{ index: 1 }], model_id: null,
  toolpath: null, toolpathKb: null, ...extra });
const busy = (state, extra = {}) => ({ status: { state }, down: null, camera: { key: "c", at: NOW - 5 },
  running: { jobId: 7, plate: 1, layer: 1, total: 2 }, jobs: [job(7, { toolpath: 2, toolpathKb: 100, model_id: "m-1" })],
  modelFiles: {}, bed: [256, 256], ...extra });

test("modes: toolpaths, too big ones, the model, a foreign print, a job cut from the snapshot, idle", () => {
  assert.equal(stageMode(busy("RUNNING"), NOW).kind, "paths");
  assert.equal(stageMode(busy("PAUSE"), NOW).kind, "paths");
  assert.equal(stageMode(busy("PREPARE"), NOW).kind, "paths");
  const huge = busy("RUNNING", { jobs: [job(7, { toolpath: 2, toolpathKb: 3000, model_id: "m-1" })] });
  assert.deepEqual([stageMode(huge, NOW).kind, stageMode(huge, NOW).bigMb], ["model", 2.9]);
  assert.equal(stageMode(huge, NOW, true).kind, "paths");
  assert.equal(stageMode(busy("RUNNING", { jobs: [job(7, { model_id: "m-1" })] }), NOW).kind, "model");
  assert.equal(stageMode(busy("RUNNING", { jobs: [job(7)] }), NOW).kind, "frame");
  assert.equal(stageMode(busy("RUNNING", { running: { jobId: null } }), NOW).kind, "frame");
  assert.equal(stageMode(busy("RUNNING", { jobs: [] }), NOW).kind, "frame");
  assert.equal(stageMode(busy("RUNNING", { camera: null, jobs: [] }), NOW).kind, "empty");
  assert.equal(stageMode(busy("IDLE", { camera: { key: "c", at: NOW - 3600 } }), NOW).kind, "empty");
  assert.equal(stageMode(busy("RUNNING", { down: "x" }), NOW).kind, "frame");
});

test("the camera button turns a 3D stage to the frame", () => {
  assert.equal(displayKind(busy("RUNNING"), NOW, false, "paths"), "paths");
  assert.equal(displayKind(busy("RUNNING"), NOW, true, "paths"), "frame");
  assert.equal(displayKind(busy("RUNNING", { camera: null }), NOW, true, "model"), "model");
  assert.equal(displayKind(busy("RUNNING"), NOW, true, null), "empty");
});

test("the layer index follows thinned layer numbers", () => {
  const layers = [1, 2, 4, 5].map((number) => ({ number }));
  assert.equal(layerIndex(layers, 3, "RUNNING"), 1);
  assert.equal(layerIndex(layers, 5, "RUNNING"), 3);
  assert.equal(layerIndex(layers, 0, "RUNNING"), 0);
  assert.equal(layerIndex(layers, null, "RUNNING"), 0);
  assert.equal(layerIndex(layers, 4, "PREPARE"), 0);
  assert.equal(layerIndex(layers, null, "FINISH"), 3);
  assert.equal(layerIndex([], 3, "RUNNING"), 0);
});

test("the model's cut: the share of layers of its height, the bed before, the top after, none unknown", () => {
  const bounds = [0, 0, 2, 10, 10, 12];
  assert.equal(clipZ({ layer: 30, total: 120 }, "RUNNING", bounds), 4.5);
  assert.equal(clipZ({ layer: 30, total: 120 }, "PREPARE", bounds), 2);
  assert.equal(clipZ({ layer: 30, total: 120 }, "FINISH", bounds), 12);
  assert.equal(clipZ({ layer: 500, total: 120 }, "RUNNING", bounds), 12);
  assert.equal(clipZ({ layer: null, total: 120 }, "RUNNING", bounds), null);
  assert.equal(clipZ({ layer: 3, total: 0 }, "RUNNING", bounds), null);
  assert.equal(clipZ(undefined, "RUNNING", bounds), null);
  assert.equal(clipZ({ layer: 3, total: 10 }, "RUNNING", null), null);
});

/* A plate of two layers: layer 0 has 1 outer wall and 1 infill segment, layer 1 only 2 infill ones. */
const PLATE = {
  layers: [{ z: 0.2, number: 1, counts: [1, 0, 0, 0, 1, 0, 0, 0] }, { z: 0.4, number: 2, counts: [0, 0, 0, 0, 2, 0, 0, 0] }],
  segments: new Uint16Array([0, 0, 1000, 0, 5000, 5000, 5100, 5000, 0, 0, 0, 300, 0, 300, 400, 300]),
};
const round = (p) => p.map((x) => Math.round(x * 100) / 100);

test("the marker walks the layer's outer wall, any segment without one, wrapping", () => {
  const wall = markerPath(PLATE, 0);
  assert.equal(wall.length, 10);
  assert.deepEqual(round(markerAt(wall, 2.5)), [2.5, 0, 0.2]);
  assert.deepEqual(round(markerAt(wall, 12.5)), [2.5, 0, 0.2]);
  const other = markerPath(PLATE, 1);
  assert.equal(other.length, 7);
  assert.deepEqual(round(markerAt(other, 4)), [1, 3, 0.4]);
  assert.equal(markerPath(PLATE, 5), null);
  assert.equal(markerPath({ layers: [{ z: 0, counts: [0, 0, 0, 0, 0, 0, 0, 0] }], segments: new Uint16Array() }, 0), null);
});

test("the marker's frame rate for the lines drawn", () => {
  assert.equal(stageFps(150000), 15);
  assert.equal(stageFps(150001), 5);
  assert.equal(stageFps(400000), 5);
  assert.equal(stageFps(400001), 0);
});

const fixture = (name) => {
  const bytes = readFileSync(new URL(`fixtures/${name}`, import.meta.url));
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
};
const ticks = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };

function rig({ reducedMotion = false, mountThrows = false } = {}) {
  clearPathsFile();
  const log = [];
  const timers = { next: 1, live: new Map(),
    setTimeout(fn, ms) { const id = this.next++; this.live.set(id, { fn, ms, kind: "timeout" }); return id; },
    clearTimeout(id) { this.live.delete(id); },
    setInterval(fn, ms) { const id = this.next++; this.live.set(id, { fn, ms, kind: "interval" }); return id; },
    clearInterval(id) { this.live.delete(id); },
    count(kind) { return [...this.live.values()].filter((t) => t.kind === kind).length; },
    fire(kind) { for (const [id, t] of [...this.live]) if (t.kind === kind) { if (kind === "timeout") this.live.delete(id); t.fn(); } } };
  let clock = 0;
  const handles = [];
  const hooks = {
    bytes: async (url) => { log.push(["bytes", url]); return fixture("kit.toolpath.bin"); },
    toolpath: async () => ({ ...toolpath, lines: (plate, o) => { log.push(["lines", o.upTo]); return toolpath.lines(plate, o); } }),
    module: async () => ({
      parse: () => ({ groups: [{ plate: 0 }], plates: [] }),
      boundsOf: () => [0, 0, 0, 1, 1, 10],
      mount: (canvas, model, opts) => {
        if (mountThrows) throw new Error("WebGL is off");
        const handle = { opts, lost: opts.onLost, destroyed: false,
          setLines: (l) => log.push(["setLines", l?.count]), setHead: (p, rgb, scale) => log.push(["marker", p, scale]),
          setClip: (z) => log.push(["clip", z]), destroy() { this.destroyed = true; log.push(["destroy"]); } };
        handles.push(handle);
        return handle;
      },
    }),
  };
  const requests = [];
  const asked = new Set();
  const make = () => createStage({ request: async (a, v) => { requests.push([a, v]); return { text: "ok" }; },
    file: async (key) => `blob:${key}`, makeCanvas: () => ({ tag: "canvas" }), hooks, asked, now: () => NOW,
    clock: () => clock, timers, reducedMotion });
  return { make, log, timers, handles, requests, tick: (ms) => { clock += ms; } };
}
const withFile = (v, files) => ({ ...v, modelFiles: files });

test("the controller asks the toolpaths once per job, never for a frame, and draws the layer", async () => {
  const r = rig();
  const stage = r.make();
  stage.update(busy("RUNNING", { jobs: [job(7)] }));
  assert.deepEqual(r.requests, [], "a frame needs nothing");
  stage.update(busy("RUNNING"));
  stage.update(busy("RUNNING"));
  assert.deepEqual(r.requests, [["toolpath", { job_id: "7" }]]);
  stage.update(withFile(busy("RUNNING"), { "tp:7": { key: "k1", at: 1 } }));
  await ticks();
  assert.equal(stage.get().threeD, "paths");
  assert.equal(r.handles[0].opts.maxDpr, 2);
  assert.equal(r.handles[0].opts.spin, false);
  assert.deepEqual(r.log.filter(([w]) => w === "lines").map(([, i]) => i), [0]);
  assert.equal(r.timers.count("interval"), 1, "the marker runs while printing");
  stage.destroy();
  assert.equal(r.timers.count("interval"), 0);
  assert.ok(r.handles[0].destroyed);
  // «Задания» opened again: the page's asked set and the parse cache keep the request and the fetch from repeating
  const again = r.make();
  again.update(withFile(busy("RUNNING"), { "tp:7": { key: "k1", at: 1 } }));
  await ticks();
  assert.equal(r.requests.length, 1);
  assert.equal(r.log.filter(([w]) => w === "bytes").length, 1);
  assert.equal(again.get().threeD, "paths");
});

test("a new layer rebuilds once per index change, at most every 5 s, the last value winning", async () => {
  const r = rig();
  const stage = r.make();
  const at = (layer) => withFile(busy("RUNNING", { running: { jobId: 7, plate: 1, layer, total: 2 } }), { "tp:7": { key: "k1", at: 1 } });
  stage.update(at(1));
  await ticks();
  const built = () => r.log.filter(([w]) => w === "lines").length;
  assert.equal(built(), 1);
  stage.update(at(1));
  assert.equal(built(), 1, "the same layer draws nothing new");
  r.tick(1000);
  stage.update(at(2));
  assert.equal(built(), 1, "too soon: waits");
  assert.equal(r.timers.count("timeout"), 1);
  stage.update(at(2));
  assert.equal(r.timers.count("timeout"), 1, "one wait at a time");
  r.tick(4000);
  r.timers.fire("timeout");
  assert.deepEqual(r.log.filter(([w]) => w === "lines").map(([, i]) => i), [0, 1]);
  r.tick(6000);
  stage.update(at(1));
  assert.equal(built(), 3, "5 s later: at once");
});

test("the marker stops while hidden, paused, with reduced motion, and stands at the layer's start", async () => {
  const r = rig();
  const stage = r.make();
  const v = withFile(busy("RUNNING"), { "tp:7": { key: "k1", at: 1 } });
  stage.update(v);
  await ticks();
  assert.equal(r.timers.count("interval"), 1);
  r.timers.fire("interval");
  stage.setVisible(false);
  assert.equal(r.timers.count("interval"), 0);
  stage.setVisible(true);
  assert.equal(r.timers.count("interval"), 1);
  stage.update({ ...v, status: { state: "PAUSE" } });
  assert.equal(r.timers.count("interval"), 0);
  assert.ok(r.log.filter(([w]) => w === "marker").at(-1)[1], "a still marker, not none");
  const calm = rig({ reducedMotion: true });
  const still = calm.make();
  still.update(v);
  await ticks();
  assert.equal(calm.timers.count("interval"), 0);
});

test("the model mode cuts the model at the print's height", async () => {
  const r = rig();
  const stage = r.make();
  const v = (layer, state = "RUNNING") => withFile(busy(state, { running: { jobId: 7, plate: 1, layer, total: 4 },
    jobs: [job(7, { model_id: "m-1" })] }), { "m-1": { key: "box", at: 1 } });
  stage.update(v(1));
  assert.deepEqual(r.requests, [["model", { id: "m-1" }]]);
  await ticks();
  assert.equal(stage.get().threeD, "model");
  assert.deepEqual(r.log.filter(([w]) => w === "clip").map(([, z]) => z), [2.5]);
  assert.equal(r.log.filter(([w]) => w === "marker").length, 0, "no marker on the model");
  r.tick(6000);
  stage.update(v(2, "PREPARE"));
  assert.deepEqual(r.log.filter(([w]) => w === "clip").map(([, z]) => z), [2.5, 0]);
});

test("a too big file waits for the tap, a mount failure or a lost context falls to the frame", async () => {
  const r = rig();
  const stage = r.make();
  const huge = withFile(busy("RUNNING", { jobs: [job(7, { toolpath: 2, toolpathKb: 3000 })] }), { "tp:7": { key: "k1", at: 1 } });
  stage.update(huge);
  assert.deepEqual([stage.get().threeD, stage.get().bigMb, r.requests.length], [null, 2.9, 0]);
  stage.loadBigPaths();
  await ticks();
  assert.deepEqual([stage.get().threeD, stage.get().bigMb], ["paths", null]);
  r.handles[0].lost();
  assert.equal(stage.get().threeD, null);
  assert.equal(r.timers.count("interval"), 0);
  const broken = rig({ mountThrows: true });
  const s2 = broken.make();
  s2.update(withFile(busy("RUNNING"), { "tp:7": { key: "k2", at: 1 } }));
  await ticks();
  assert.equal(s2.get().threeD, null);
});

test("the parse cache reads a key once and again for a new one", async () => {
  clearPathsFile();
  let reads = 0;
  const hooks = { bytes: async () => { reads++; return fixture("kit.toolpath.bin"); }, toolpath: async () => toolpath };
  const a = await loadPathsFile("k", "u", hooks);
  const b = await loadPathsFile("k", "u", hooks);
  assert.equal(a, b);
  assert.equal(reads, 1);
  await loadPathsFile("other", () => "u2", hooks);
  assert.equal(reads, 2);
});

/* A print started elsewhere (plan Task 13): the service's toolpaths of its file, by the journal's print id. */
const foreign = (extra = {}, paths = {}) => busy("RUNNING", { jobs: [],
  running: { jobId: null, plate: 1, layer: 1, total: 2, paths: { printId: 12, version: 5, kb: 100, plate: 1, ...paths } },
  ...extra });

test("modes: a print started elsewhere with toolpaths, too big ones, without them", () => {
  assert.deepEqual(stageMode(foreign(), NOW), { kind: "paths", jobId: null, printId: 12, plate: 1, modelId: null, bigMb: null, version: 5 });
  assert.equal(stageMode(foreign({}, { plate: 3 }), NOW).plate, 3);
  const huge = foreign({}, { kb: 3000 });
  assert.deepEqual([stageMode(huge, NOW).kind, stageMode(huge, NOW).bigMb], ["frame", 2.9]);  // no model to show
  assert.equal(stageMode(huge, NOW, true).kind, "paths");
  assert.equal(stageMode(foreign({ running: { jobId: null, plate: 1, paths: null } }), NOW).kind, "frame");
  assert.equal(stageMode(foreign({ status: { state: "FINISH" } }), NOW).kind, "frame");
  assert.equal(stageMode(foreign({ down: "x" }), NOW).kind, "frame");
});

test("a print started elsewhere asks its toolpaths by print id once, parsed under its own key", async () => {
  const r = rig();
  const stage = r.make();
  stage.update(foreign());
  stage.update(foreign());
  assert.deepEqual(r.requests, [["toolpath", { print_id: "12" }]]);
  stage.update(withFile(foreign(), { "tp:p12": { key: "k9", at: 1 } }));
  await ticks();
  assert.equal(stage.get().threeD, "paths");
  assert.equal(r.timers.count("interval"), 1);
  // the same relay key under another print (never in practice) is fetched and parsed again
  const other = { running: { jobId: null, plate: 1, layer: 1, total: 2, paths: { printId: 13, version: 6, kb: 100, plate: 1 } } };
  stage.update(withFile(foreign(other), { "tp:p13": { key: "k9", at: 1 } }));
  await ticks();
  assert.deepEqual(r.requests.at(-1), ["toolpath", { print_id: "13" }]);
  assert.equal(r.log.filter(([w]) => w === "bytes").length, 2);
  stage.destroy();
});

test("a print started elsewhere without its toolpaths stays on the frame and asks nothing", () => {
  const r = rig();
  const stage = r.make();
  stage.update(foreign({ running: { jobId: null, plate: 1, layer: 1, total: 2, paths: null } }));
  assert.deepEqual([stage.get().threeD, r.requests.length], [null, 0]);
});

/* The printer prepares (heating, levelling, the plate check) before the first layer: nothing grows, the head waits. */
const prep = (extra = {}) => ({ jobId: 7, plate: 1, layer: 0, total: 2, step: { code: 11, text: "Определение пластины" },
  preparing: true, still: true, ...extra });

test("preparing: every layer a ghost, the model's cut at the bed, the head's scale for the part", () => {
  assert.equal(shownLayer({ layers: [{ number: 1 }, { number: 2 }] }, prep(), "RUNNING"), -1);
  assert.equal(shownLayer({ layers: [{ number: 1 }, { number: 2 }] }, { layer: 2 }, "RUNNING"), 1);
  assert.equal(clipZ(prep({ layer: 1 }), "RUNNING", [0, 0, 2, 10, 10, 12]), 2);
  assert.equal(toolpath.lines(PLATE, { upTo: -1, ghost: true }).count, 0, "nothing solid");
  assert.equal(toolpath.lines(PLATE, { upTo: -1, ghost: true }).ghost.count, 8, "all four segments as the ghost");
  assert.equal(headScale([0, 0, 0, 80, 40, 10]), 1);
  assert.equal(headScale([0, 0, 0, 10, 10, 10]), 0.5);
  assert.equal(headScale([0, 0, 0, 250, 250, 10]), 1.5);
  assert.equal(headScale(null), 1);
});

test("preparing: no growth and no motion until the step is printing and the layer at least 1", async () => {
  const r = rig();
  const stage = r.make();
  const at = (running) => withFile(busy("RUNNING", { running }), { "tp:7": { key: "k1", at: 1 } });
  stage.update(at(prep()));
  await ticks();
  assert.deepEqual(r.log.filter(([w]) => w === "lines").map(([, i]) => i), [-1]);
  assert.equal(r.timers.count("interval"), 0, "the head waits");
  const parked = r.log.filter(([w]) => w === "marker").at(-1)[1];
  const plate = toolpath.parse(fixture("kit.toolpath.bin")).plates[0];
  assert.deepEqual(parked, markerAt(markerPath(plate, 0), 0), "over the first layer's first point");
  r.tick(6000);
  stage.update(at({ jobId: 7, plate: 1, layer: 1, total: 2, step: { code: 0, text: "Печать" }, preparing: false, still: false }));
  assert.deepEqual(r.log.filter(([w]) => w === "lines").map(([, i]) => i), [-1, 0]);
  assert.equal(r.timers.count("interval"), 1, "printing: the head runs");
  stage.update(at({ jobId: 7, plate: 1, layer: 1, total: 2, step: { code: 4, text: "Смена пластика" }, preparing: false, still: true }));
  assert.equal(r.timers.count("interval"), 0, "a filament change mid-print: the head stands");
  stage.destroy();
});

test("the step chip: while preparing or stopped mid-print, never while printing or down", () => {
  assert.equal(stepChip(busy("RUNNING", { running: prep() })), "Определение пластины");
  assert.equal(stepChip(busy("PREPARE", { running: prep({ step: null }) })), "Подготовка");
  assert.equal(stepChip(busy("RUNNING", { running: prep({ step: { code: 4, text: "Смена пластика" }, preparing: false }) })), "Смена пластика");
  assert.equal(stepChip(busy("RUNNING", { running: prep({ step: { code: 0, text: "Печать" }, preparing: false }) })), null);
  assert.equal(stepChip(busy("RUNNING", { running: { jobId: 7, layer: 5 } })), null, "an older service: as before");
  assert.equal(stepChip(busy("RUNNING", { running: prep(), down: "x" })), null);
  assert.equal(stepChip(busy("IDLE", { running: prep() })), null);
});

test("a job sliced again asks its new toolpaths and never draws the old ones", async () => {
  const r = rig();
  const stage = r.make();
  const sliced = (version, at) => withFile(busy("RUNNING", { jobs: [job(7, { toolpath: version, toolpathKb: 100 })] }),
    { "tp:7": { key: `k${at}`, at } });
  stage.update(sliced(1_000_000, 1001));
  await ticks();
  assert.equal(stage.get().threeD, "paths");
  stage.update(sliced(2_000_000, 1001));  // sliced again, the router still has the old file
  await ticks();
  assert.equal(r.requests.length, 2);
  assert.equal(stage.get().threeD, null);
  stage.update(sliced(2_000_000, 2001));
  await ticks();
  assert.equal(stage.get().threeD, "paths");
  assert.deepEqual(r.log.filter(([w]) => w === "bytes").map(([, u]) => u), ["blob:k1001", "blob:k2001"]);
  assert.equal(r.requests.length, 2);
  stage.destroy();
});
