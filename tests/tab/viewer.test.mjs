// The Print tab's 3D viewer (multiclaude/addon/relay-public/viewer.js): reading the preview format v1
// that cad-workshop's cadlib/webpreview.py writes. Fixtures were written by that writer.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { parse } from "../../multiclaude/addon/relay-public/viewer.js";

const here = new URL(".", import.meta.url);
const fixture = (name) => {
  const bytes = readFileSync(new URL(`fixtures/${name}`, here));
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
};

test("a box written by the Python writer reads back in millimetres", () => {
  const model = parse(fixture("box.preview.bin"));
  assert.deepEqual(model.bbox.map((v) => Math.round(v * 1000) / 1000), [0, 0, 0, 40, 20, 10]);
  const [group] = model.groups;
  assert.deepEqual(group.rgba, [200, 200, 200, 255]);
  assert.equal(group.plate, 0);
  assert.equal(group.indices.length, 36);
  assert.ok(group.indices instanceof Uint16Array);
  const xs = [];
  for (let i = 0; i < group.positions.length; i += 3) xs.push(group.positions[i]);
  assert.ok(Math.abs(Math.min(...xs)) < 0.01 && Math.abs(Math.max(...xs) - 40) < 0.01);
});

test("a kit keeps its groups' colours and plates", () => {
  const model = parse(fixture("kit.preview.bin"));
  assert.deepEqual(model.groups.map((g) => [g.rgba[0], g.rgba[2], g.plate]), [[255, 0, 1], [0, 255, 2]]);
  assert.deepEqual(model.plates, [1, 2]);
});

function synthetic({ vertices, magic = "CWPV", version = 1, cut = 0 }) {
  const u32 = vertices > 65535;
  const indices = 3;
  const posBytes = vertices * 6;
  const pad1 = (4 - ((52 + posBytes) % 4)) % 4;
  const idxBytes = indices * (u32 ? 4 : 2);
  const pad2 = (4 - (idxBytes % 4)) % 4;
  const size = 52 + posBytes + pad1 + idxBytes + pad2 - cut;
  const view = new DataView(new ArrayBuffer(size + cut));
  [...magic].forEach((c, i) => view.setUint8(i, c.charCodeAt(0)));
  view.setUint16(4, version, true);
  [0, 0, 0, 1, 1, 1].forEach((v, i) => view.setFloat32(8 + 4 * i, v, true));
  view.setUint32(32, 1, true);
  let o = 36;
  [9, 9, 9, 255].forEach((v) => view.setUint8(o++, v));
  view.setUint16(o, 0, true);
  view.setUint32(o + 4, vertices, true);
  view.setUint32(o + 8, indices, true);
  o += 12 + posBytes + pad1;
  for (const v of [0, 1, vertices - 1]) {
    if (u32) { view.setUint32(o, v, true); o += 4; } else { view.setUint16(o, v, true); o += 2; }
  }
  return view.buffer.slice(0, size);
}

test("more than 65535 vertices read with 32-bit indices", () => {
  const model = parse(synthetic({ vertices: 70000 }));
  assert.ok(model.groups[0].indices instanceof Uint32Array);
  assert.equal(model.groups[0].indices[2], 69999);
  assert.equal(model.triangles, 1);
});

test("a bad file is refused, never drawn", () => {
  assert.throws(() => parse(synthetic({ vertices: 3, magic: "XXXX" })), /preview/);
  assert.throws(() => parse(synthetic({ vertices: 3, version: 2 })), /version/);
  assert.throws(() => parse(synthetic({ vertices: 3, cut: 4 })), /short/);
  assert.throws(() => parse(new ArrayBuffer(10)), /short/);
});

test("the viewer stays small", () => {
  const source = readFileSync(new URL("../../multiclaude/addon/relay-public/viewer.js", here));
  assert.ok(gzipSync(source).length < 20480);
});

test("the camera fits the plate shown, not the whole kit", async () => {
  const { boundsOf } = await import("../../multiclaude/addon/relay-public/viewer.js");
  const model = parse(fixture("kit.preview.bin"));
  const all = boundsOf(model.groups, 0);
  const second = boundsOf(model.groups, 2);
  assert.ok(all[3] - all[0] > 100);
  assert.ok(Math.abs((second[0] + second[3]) / 2 - 100) < 0.01 && second[3] - second[0] < 6);
});


test("the camera distance fits a sphere in both the height and the width of the canvas", async () => {
  const { fitDistance } = await import("../../multiclaude/addon/relay-public/viewer.js");
  const fov = 0.8;
  for (const aspect of [0.6, 1, 1.6]) {
    const d = fitDistance(10, aspect, fov);
    const vertical = Math.asin(10 / d);  // the sphere's half angle seen from d
    const halfH = Math.atan(Math.tan(fov / 2) * aspect);
    assert.ok(vertical < fov / 2 && vertical < halfH, `aspect ${aspect}`);
  }
  assert.ok(fitDistance(10, 0.6, fov) > fitDistance(10, 1.6, fov));  // a portrait canvas stands further back
});


// -- UX step 3 (design 15.5) ---------------------------------------------------------------------

test("a model's size is its plate's bounding box in millimetres", async () => {
  const { sizeOf } = await import("../../multiclaude/addon/relay-public/viewer.js");
  assert.deepEqual(sizeOf(parse(fixture("box.preview.bin")).groups, 0).map((v) => Math.round(v)), [40, 20, 10]);
  const kit = parse(fixture("kit.preview.bin")).groups;
  const second = sizeOf(kit, 2);
  assert.ok(second[0] < 6 && sizeOf(kit, 0)[0] > 100);
});

test("inline, a sideways drag turns the model and a vertical one is the page's scroll", async () => {
  const { gestureOf } = await import("../../multiclaude/addon/relay-public/viewer.js");
  assert.equal(gestureOf(12, 3, true), "yaw");
  assert.equal(gestureOf(2, 14, true), "scroll");
  assert.equal(gestureOf(2, 14, false), "orbit");
  assert.equal(gestureOf(12, 3, false), "orbit");
});

test("the opening spin respects reduced motion", async () => {
  const { spinWanted } = await import("../../multiclaude/addon/relay-public/viewer.js");
  assert.equal(spinWanted({ matchMedia: () => ({ matches: true }) }), false);
  assert.equal(spinWanted({ matchMedia: () => ({ matches: false }) }), true);
  assert.equal(spinWanted({}), true);
});


// -- the status card's stage (plan 2026-12-03-print-tab-visual, Task 10) -------------------------

/* A WebGL stand-in: records every call, attribute and uniform locations by name. */
function fakeGl() {
  const calls = [];
  const known = {
    getAttribLocation: (_, name) => ({ p: 0, n: 1, c: 2 })[name] ?? -1,
    getUniformLocation: (_, name) => name,
    getExtension: () => null,
    createBuffer: () => ({ buffer: calls.length }),
  };
  const gl = new Proxy({}, {
    get(_, prop) {
      if (typeof prop !== "string") return undefined;
      if (/^[A-Z_0-9]+$/.test(prop)) return prop;
      return (...args) => { calls.push([prop, ...args]); return known[prop] ? known[prop](...args) : {}; };
    },
  });
  return { gl, calls };
}

function stageCanvas(gl) {
  return { clientWidth: 100, clientHeight: 50, width: 0, height: 0, style: {}, getContext: () => gl,
    addEventListener() {}, removeEventListener() {} };
}

async function mounted(opts = {}, model = { groups: [], plates: [] }) {
  const frames = [];
  globalThis.window = { devicePixelRatio: 3, addEventListener() {}, removeEventListener() {} };
  globalThis.requestAnimationFrame = (fn) => { frames.push(fn); return frames.length; };
  globalThis.cancelAnimationFrame = () => {};
  const { mount } = await import("../../multiclaude/addon/relay-public/viewer.js");
  const { gl, calls } = fakeGl();
  const canvas = stageCanvas(gl);
  const handle = mount(canvas, model, { spin: false, ...opts });
  const flush = () => { while (frames.length) frames.shift()(0); };
  flush();
  return { handle, calls, canvas, flush };
}

test("the head: an enclosed toolhead over a brass nozzle whose tip is the origin, cheap, with an outline", async () => {
  const { headMesh } = await import("../../multiclaude/addon/relay-public/viewer.js");
  const m = headMesh();
  const triangles = m.tri.length / 9;
  assert.ok(triangles > 100 && triangles <= 2000, `${triangles} triangles`);
  assert.equal(m.normals.length, m.tri.length);
  assert.equal(m.colours.length, m.tri.length);
  const axis = (k) => [...m.tri].filter((_, i) => i % 3 === k);
  const [xs, ys, zs] = [axis(0), axis(1), axis(2)];
  assert.deepEqual([Math.min(...zs), Math.max(...zs)], [0, 26], "the tip on the point, 26 mm tall");
  assert.deepEqual([Math.min(...xs), Math.max(...xs)], [-10, 10], "20 mm wide");
  const tip = [];
  for (let i = 0; i < zs.length; i++) if (zs[i] === 0) tip.push(Math.hypot(xs[i], ys[i]));
  assert.ok(Math.max(...tip) <= 0.5, "the lowest point is the nozzle's small tip, centred on the point");
  assert.ok(m.tinted.length > 0 && m.tinted.every((v) => v < m.tri.length / 3), "the status strip takes the tint");
  const brass = [0.82, 0.63, 0.3];
  const lowest = [...Array(m.tri.length / 3).keys()].filter((v) => m.tri[v * 3 + 2] === 0);
  for (const v of lowest) assert.deepEqual([...m.colours.slice(v * 3, v * 3 + 3)].map((c) => Math.round(c * 100) / 100), brass);
  assert.equal(m.lines.length % 6, 0);
  assert.ok([...m.normals].every(Number.isFinite));
  for (let i = 0; i < m.normals.length; i += 3) assert.ok(Math.abs(Math.hypot(m.normals[i], m.normals[i + 1], m.normals[i + 2]) - 1) < 1e-5);
});

test("maxDpr caps the canvas's pixel ratio, the detail keeps the device's", async () => {
  const capped = await mounted({ maxDpr: 2 });
  assert.deepEqual([capped.canvas.width, capped.canvas.height], [200, 100]);
  const full = await mounted();
  assert.deepEqual([full.canvas.width, full.canvas.height], [300, 150]);
});

test("setHead uploads the mesh once, moves it by the place uniform, null hides it", async () => {
  const s = await mounted();
  const count = (w, mode) => s.calls.filter(([c, m]) => c === w && (mode == null || m === mode)).length;
  const places = () => s.calls.filter(([w, name]) => w === "uniform4f" && name === "place").map((c) => c.slice(2));
  s.calls.length = 0;
  s.handle.setClip(null);  // one plain frame to count against
  s.flush();
  const plainTriangles = count("drawArrays", "TRIANGLES");
  const plainLines = count("drawArrays", "LINES");
  s.calls.length = 0;
  s.handle.setHead([1, 2, 3], [0, 0, 1], 0.5);
  s.flush();
  assert.equal(count("createBuffer"), 5, "positions, normals, outline, two colours");
  assert.deepEqual(places().filter(([, , , w]) => w === 0.5).at(-1), [1, 2, 3, 0.5]);
  assert.equal(count("drawArrays", "TRIANGLES"), plainTriangles + 1);
  assert.equal(count("drawArrays", "LINES"), plainLines + 1);
  assert.ok(s.calls.some(([w, bit]) => w === "clear" && bit === "DEPTH_BUFFER_BIT"), "drawn over the walls");
  assert.ok(plainTriangles >= 1 && plainLines >= 1);
  s.calls.length = 0;
  s.handle.setHead([4, 5, 6], [0, 0, 1], 0.5);
  s.flush();
  assert.equal(count("createBuffer") + count("bufferData"), 0, "a move uploads nothing");
  assert.deepEqual(places().filter(([, , , w]) => w === 0.5).at(-1), [4, 5, 6, 0.5]);
  s.calls.length = 0;
  s.handle.setHead(null);
  s.flush();
  assert.equal(count("drawArrays", "TRIANGLES"), plainTriangles);
  assert.equal(count("drawArrays", "LINES"), plainLines);
  assert.ok(places().every(([x, y, z, w]) => x === 0 && y === 0 && z === 0 && w === 1));
});

test("setHead's rgb tints only the status strip, a new colour re-uploads the colours alone", async () => {
  const { headMesh } = await import("../../multiclaude/addon/relay-public/viewer.js");
  const mesh = headMesh();
  const s = await mounted();
  s.handle.setHead([0, 0, 0], [0.1, 0.2, 0.3]);
  s.flush();
  s.calls.length = 0;
  s.handle.setHead([0, 0, 0], [1, 0, 0]);
  s.flush();
  const uploads = s.calls.filter(([w]) => w === "bufferData");
  assert.equal(uploads.length, 1, "the triangles' colours, the outline stays");
  const colours = uploads[0][2];
  assert.equal(colours.length, mesh.tri.length);
  const tinted = new Set(mesh.tinted);
  for (let v = 0; v < colours.length / 3; v++) {
    const c = [...colours.slice(v * 3, v * 3 + 3)];
    if (tinted.has(v)) assert.deepEqual(c, [1, 0, 0]);
    else assert.deepEqual(c, [...mesh.colours.slice(v * 3, v * 3 + 3)]);
  }
});

test("setClip passes the cut to the shader and draws the ghost, null restores the full draw", async () => {
  const box = parse(fixture("box.preview.bin"));
  const s = await mounted({}, box);
  const clips = () => s.calls.filter(([w, name]) => w === "uniform2f" && name === "clip").map(([, , lo, hi]) => [lo, hi]);
  const triangles = () => s.calls.filter(([w, mode]) => w === "drawArrays" && mode === "TRIANGLES").length;
  s.calls.length = 0;
  s.handle.setClip(4, [0.5, 0.5, 0.5]);
  s.flush();
  assert.deepEqual(clips(), [[-1e4, 4], [4, 1e4], [-1e4, 1e4]]);
  assert.equal(triangles(), 2, "the cut model, then its ghost");
  assert.ok(s.calls.some(([w, name, r, , , a]) => w === "uniform4f" && name === "tint" && r === 0.5 && a === 0.5));
  s.calls.length = 0;
  s.handle.setClip(null);
  s.flush();
  assert.deepEqual(clips(), [[-1e4, 1e4], [-1e4, 1e4]]);
  assert.equal(triangles(), 1);
});

test("pose sets the first view, a fixed one with no opening spin", async () => {
  const box = parse(fixture("box.preview.bin"));
  const turned = await mounted({ pose: { yaw: 0, pitch: 0 } }, box);
  const plain = await mounted({}, box);
  const matrix = (s) => s.calls.find(([w]) => w === "uniformMatrix4fv")[3].join();
  assert.notEqual(matrix(turned), matrix(plain));
});
