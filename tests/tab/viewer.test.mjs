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
