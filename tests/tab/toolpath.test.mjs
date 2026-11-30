// The Print tab's toolpaths (multiclaude/addon/relay-public/toolpath.js): reading CWTP v2, which
// slice-agent's src/slice_agent/toolpath.py writes (spec 18.4), and v1 files kept from before.
// kit.toolpath.bin was written by it, kit-v1.toolpath.bin by its version 1 from the same G-code.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { FEATURES, FEATURE_LABELS, lines, parse } from "../../multiclaude/addon/relay-public/toolpath.js";

const here = new URL(".", import.meta.url);
const fixture = (name) => {
  const bytes = readFileSync(new URL(`fixtures/${name}`, here));
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
};

/* A CWTP file from [{index, layers: [{z, number, segs: {feature: [[x0, y0, x1, y1] mm]}}]}]. */
function cwtp(plates, flags = 0, version = 2) {
  const head = [];
  const segs = [];
  for (const plate of plates) {
    head.push(["u16", plate.index], ["u32", plate.layers.length]);
    for (const layer of plate.layers) {
      head.push(["f32", layer.z]);
      if (version >= 2) head.push(["u32", layer.number]);
      for (const f of FEATURES) {
        const list = layer.segs[f] || [];
        head.push(["u32", list.length]);
        for (const s of list) segs.push(...s.map((v) => Math.round(v * 100)));
      }
    }
  }
  const size = 10 + head.reduce((n, [t]) => n + (t === "u16" ? 2 : 4), 0) + segs.length * 2;
  const buf = new ArrayBuffer(size);
  const v = new DataView(buf);
  [..."CWTP"].forEach((c, i) => v.setUint8(i, c.charCodeAt(0)));
  v.setUint16(4, version, true);
  v.setUint16(6, flags, true);
  v.setUint16(8, plates.length, true);
  let o = 10;
  for (const [t, value] of head) {
    if (t === "u16") { v.setUint16(o, value, true); o += 2; }
    else if (t === "u32") { v.setUint32(o, value, true); o += 4; }
    else { v.setFloat32(o, value, true); o += 4; }
  }
  for (const s of segs) { v.setUint16(o, s, true); o += 2; }
  return buf;
}

const THREE = cwtp([{ index: 1, layers: [
  { z: 0.2, number: 1, segs: { outer_wall: [[10, 10, 20, 10]], sparse_infill: [[0, 0, 5, 5], [5, 5, 9, 0]] } },
  { z: 0.4, number: 3, segs: { outer_wall: [[10, 10, 20, 12]], support: [[30, 30, 40, 30]] } },
  { z: 0.6, number: 5, segs: { inner_wall: [[11, 11, 19, 11]] } },
] }], 1);

test("the file slice-agent wrote reads back with its layers, z and counts", () => {
  const file = parse(fixture("kit.toolpath.bin"));
  assert.equal(file.simplified, false);
  assert.deepEqual(file.plates.map((p) => p.index), [1, 2]);
  const [p1, p2] = file.plates;
  assert.deepEqual(p1.layers.map((l) => Math.round(l.z * 100)), [20, 40]);
  const at = (layer, f) => layer.counts[FEATURES.indexOf(f)];
  assert.equal(at(p1.layers[0], "outer_wall"), 2);
  assert.equal(at(p1.layers[0], "sparse_infill"), 1);
  assert.equal(at(p1.layers[1], "inner_wall"), 1);
  assert.equal(at(p1.layers[1], "support"), 1);
  assert.equal(p1.segments.length, 5 * 4);
  assert.deepEqual([...p1.segments.slice(0, 4)], [1000, 1000, 2000, 1000]);
  assert.equal(p2.layers.length, 1);
  assert.equal(at(p2.layers[0], "top_surface"), 1);
  assert.deepEqual([...p2.segments], [10000, 10000, 11000, 10000]);
  assert.deepEqual(file.plates.map((p) => p.layers.map((l) => l.number)), [[1, 2], [1]]);
});

test("a version 1 file kept from before reads the same, its layers numbered in order", () => {
  const old = parse(fixture("kit-v1.toolpath.bin"));
  const now = parse(fixture("kit.toolpath.bin"));
  assert.deepEqual(old, now);
});

test("a thinned file keeps the layers' real numbers", () => {
  assert.deepEqual(parse(THREE).plates[0].layers.map((l) => l.number), [1, 3, 5]);
});

test("the thinned flag reads back", () => {
  assert.equal(parse(THREE).simplified, true);
});

test("a bad file is refused, never drawn", () => {
  const good = new Uint8Array(THREE);
  const bad = (edit) => { const b = good.slice(); edit(b); return b.buffer; };
  assert.throws(() => parse(bad((b) => { b[0] = 88; })), /toolpath/);
  assert.throws(() => parse(bad((b) => { b[4] = 3; })), /version/);
  assert.throws(() => parse(good.slice(0, good.length - 2).buffer), /cut short|counts/);
  assert.throws(() => parse(new Uint8Array([...good, 0, 0]).buffer), /counts/);
  assert.throws(() => parse(new ArrayBuffer(4)), /toolpath/);
});

test("lines up to a layer: lower layers dimmer, the layer itself full, upper ones left out", () => {
  const [plate] = parse(THREE).plates;
  const out = lines(plate, { upTo: 1 });
  assert.equal(out.count, (3 + 2) * 2);
  assert.equal(out.pos.length, out.count * 3);
  assert.equal(out.col.length, out.count * 3);
  // the first vertex: layer 0's outer wall at z 0.2, dimmed
  assert.deepEqual([...out.pos.slice(0, 3)].map((v) => Math.round(v * 100) / 100), [10, 10, 0.2]);
  const bright = (i) => Math.max(...out.col.slice(i * 3, i * 3 + 3));
  const last = out.count - 1;  // layer 1's support, full brightness
  assert.ok(bright(0) < bright(last));
  assert.ok(Math.abs(out.pos[last * 3 + 2] - 0.4) < 1e-6);
});

test("all layers: the ones above the current layer are drawn too", () => {
  const [plate] = parse(THREE).plates;
  assert.equal(lines(plate, { upTo: 1, above: true }).count, 6 * 2);
  assert.equal(lines(plate, {}).count, 6 * 2);  // no upTo: the whole plate
});

test("hidden features are left out", () => {
  const [plate] = parse(THREE).plates;
  const out = lines(plate, { upTo: 2, hidden: new Set(["sparse_infill", "support"]) });
  assert.equal(out.count, 3 * 2);
});

test("the bounds are the whole plate's, whatever is shown", () => {
  const [plate] = parse(THREE).plates;
  const want = [0, 0, 0.2, 40, 30, 0.6];
  for (const opts of [{ upTo: 0 }, { upTo: 2, hidden: new Set(["support"]) }]) {
    assert.deepEqual(lines(plate, opts).bounds.map((v) => Math.round(v * 100) / 100), want);
  }
});

test("each feature has a colour and a Russian label", () => {
  const [plate] = parse(THREE).plates;
  const out = lines(plate, { upTo: 0 });
  const wall = [...out.col.slice(0, 3)];
  const infill = [...out.col.slice(2 * 3 * 1, 2 * 3 * 1 + 3)];
  assert.notDeepEqual(wall, infill);
  assert.equal(FEATURE_LABELS.support, "Поддержки");
  assert.equal(FEATURE_LABELS.sparse_infill, "Заполнение");
  assert.equal(FEATURES.length, 8);
});

test("toolpath.js stays small", () => {
  const source = readFileSync(new URL("../../multiclaude/addon/relay-public/toolpath.js", here));
  assert.ok(gzipSync(source).length < 15360);
});

/* --- the viewer's line layer --- */

function fakeGl(calls) {
  return new Proxy({}, {
    get(_, name) {
      if (typeof name === "string" && /^[A-Z_0-9]+$/.test(name)) return name;
      return (...args) => {
        calls.push([name, ...args]);
        if (name === "getAttribLocation") return { p: 0, n: 1, c: 2 }[args[1]];
        if (name.startsWith("create") || name === "getUniformLocation") return { name };
        return undefined;
      };
    },
  });
}

async function mounted() {
  const frames = [];
  globalThis.window = { devicePixelRatio: 1, addEventListener() {}, removeEventListener() {} };
  globalThis.requestAnimationFrame = (fn) => { frames.push(fn); return frames.length; };
  globalThis.cancelAnimationFrame = () => {};
  const calls = [];
  const canvas = { clientWidth: 300, clientHeight: 200, width: 0, height: 0, style: {},
    getContext: () => fakeGl(calls), addEventListener() {}, removeEventListener() {} };
  const { mount } = await import("../../multiclaude/addon/relay-public/viewer.js");
  const handle = mount(canvas, { groups: [], plates: [] }, { spin: false });
  const flush = () => { while (frames.length) frames.shift()(0); };
  flush();
  return { handle, calls, flush };
}

test("the viewer draws a line layer after the model and fits it", async () => {
  const { handle, calls, flush } = await mounted();
  const [plate] = parse(THREE).plates;
  calls.length = 0;
  handle.setLines(lines(plate, { upTo: 2 }));
  flush();
  const draws = calls.filter((c) => c[0] === "drawArrays");
  assert.deepEqual(draws.at(-1), ["drawArrays", "LINES", 0, 12]);
  assert.deepEqual(handle.size().map((v) => Math.round(v * 100) / 100), [40, 30, 0.4]);
  calls.length = 0;
  handle.setLines(null);
  flush();
  assert.equal(calls.filter((c) => c[0] === "drawArrays").length, 2);  // the model and the bed outline
  handle.destroy();
});

test("a new layer keeps the camera, a new plate fits it again", async () => {
  const { handle, calls, flush } = await mounted();
  const [plate] = parse(THREE).plates;
  const matrix = () => calls.filter((c) => c[0] === "uniformMatrix4fv").at(-1)[3].join();
  handle.setLines(lines(plate, { upTo: 2 }));
  flush();
  const first = matrix();
  handle.setLines(lines(plate, { upTo: 0 }));
  flush();
  assert.equal(matrix(), first);
  const [other] = parse(fixture("kit.toolpath.bin")).plates.slice(1);
  handle.setLines(lines(other, {}));
  flush();
  assert.notEqual(matrix(), first);
  handle.destroy();
});

test("ghost: the layers above the current one come as a set of their own, at full colour", () => {
  const [plate] = parse(THREE).plates;
  const out = lines(plate, { upTo: 0, ghost: true });
  assert.ok(out.ghost && out.ghost.count > 0);
  assert.equal(out.count + out.ghost.count, lines(plate, {}).count);
  assert.equal(lines(plate, { upTo: 0 }).ghost, null);                 // off unless asked
  assert.equal(lines(plate, { ghost: true }).ghost, null);             // the last layer: nothing above
});

test("the viewer draws the ghost layers last, blended and without writing depth", async () => {
  const { handle, calls, flush } = await mounted();
  const [plate] = parse(THREE).plates;
  calls.length = 0;
  handle.setLines(lines(plate, { upTo: 0, ghost: true }));
  flush();
  const names = calls.map((c) => c[0]);
  const lastDraw = names.lastIndexOf("drawArrays");
  assert.ok(names.indexOf("enable", names.indexOf("blendFunc") - 1) >= 0);
  assert.ok(names.lastIndexOf("depthMask") > lastDraw);                       // depth writes back on after it
  assert.ok(calls.some((c) => c[0] === "depthMask" && c[1] === false));
  assert.ok(calls.some((c) => c[0] === "uniform1f" && c[2] < 1));             // a see-through alpha
  handle.destroy();
});
