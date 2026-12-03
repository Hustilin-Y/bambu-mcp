/*
 * The Print tab's toolpaths: reads the CWTP file slice-agent writes at slicing (bambu-mcp
 * src/slice_agent/toolpath.py, version 2, and version 1 files kept from before) and builds line geometry
 * for viewer.js's setLines.
 * Lazy: loaded only when the owner opens Траектории. Served publicly: no data in here, the file
 * comes through api.file. Design: bambu-mcp docs/superpowers/specs/2026-11-28-miniapp-print-tab-design.md,
 * section 18.4.
 */

const MAGIC = "CWTP";
const VERSIONS = [1, 2];  // 2 adds each layer's number in the G-code: a thinned file skips some

export const FEATURES = ["outer_wall", "inner_wall", "top_surface", "bottom_surface", "sparse_infill",
  "internal_solid_infill", "support", "other"];

export const FEATURE_LABELS = {
  outer_wall: "Внешние стенки", inner_wall: "Внутренние стенки", top_surface: "Верх", bottom_surface: "Низ",
  sparse_infill: "Заполнение", internal_solid_infill: "Сплошное заполнение", support: "Поддержки", other: "Прочее",
};

/* Close to the slicer's own legend, so the picture reads the same as on the PC. */
const COLOURS = {
  outer_wall: [1, 0.49, 0.22], inner_wall: [1, 0.9, 0.3], top_surface: [0.95, 0.3, 0.3],
  bottom_surface: [0.4, 0.7, 1], sparse_infill: [0.69, 0.19, 0.16], internal_solid_infill: [0.6, 0.33, 0.8],
  support: [0.24, 0.8, 0.43], other: [0.6, 0.6, 0.62],
};
const DIM = 0.55;  // layers other than the current one

/* {simplified, plates: [{index, layers: [{z, number (1-based), counts[8]}], segments: Uint16Array
 * (x0 y0 x1 y1, 0.01 mm)}]}; throws on a bad file. */
export function parse(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 10 || String.fromCharCode(...new Uint8Array(buffer, 0, 4)) !== MAGIC) {
    throw new Error("not a toolpath file");
  }
  const version = view.getUint16(4, true);
  if (!VERSIONS.includes(version)) throw new Error(`toolpath version ${version}, expected ${VERSIONS.join(" or ")}`);
  const head = version === 1 ? 4 : 8;  // z, then the number from version 2 on
  const record = head + 32;
  const simplified = Boolean(view.getUint16(6, true) & 1);
  const count = view.getUint16(8, true);
  const plates = [];
  let o = 10;
  const need = (n) => { if (o + n > buffer.byteLength) throw new Error("toolpath cut short"); };
  for (let p = 0; p < count; p++) {
    need(6);
    const index = view.getUint16(o, true);
    const n = view.getUint32(o + 2, true);
    o += 6;
    need(n * record);
    const layers = [];
    let total = 0;
    for (let l = 0; l < n; l++) {
      const counts = FEATURES.map((_, f) => view.getUint32(o + head + 4 * f, true));
      layers.push({ z: view.getFloat32(o, true), number: version === 1 ? l + 1 : view.getUint32(o + 4, true), counts });
      total += counts.reduce((a, b) => a + b, 0);
      o += record;
    }
    plates.push({ index, layers, total });
  }
  const segments = plates.reduce((n, p) => n + p.total, 0);
  if (o + segments * 8 !== buffer.byteLength) throw new Error("toolpath counts do not match its size");
  for (const plate of plates) {
    const words = new Uint16Array(plate.total * 4);
    for (let i = 0; i < words.length; i++) words[i] = view.getUint16(o + 2 * i, true);
    o += plate.total * 8;
    plate.segments = words;
    delete plate.total;
  }
  return { simplified, plates };
}

/* [x0, y0, z0, x1, y1, z1] in mm of the whole plate, kept on the plate once worked out. */
function boundsOf(plate) {
  if (plate.bounds) return plate.bounds;
  const s = plate.segments;
  const lo = [Infinity, Infinity];
  const hi = [-Infinity, -Infinity];
  for (let i = 0; i < s.length; i++) {
    const k = i % 2;
    if (s[i] < lo[k]) lo[k] = s[i];
    if (s[i] > hi[k]) hi[k] = s[i];
  }
  const zs = plate.layers.map((l) => l.z);
  plate.bounds = lo[0] === Infinity ? [0, 0, 0, 1, 1, 1]
    : [lo[0] / 100, lo[1] / 100, Math.min(...zs), hi[0] / 100, hi[1] / 100, Math.max(...zs)];
  return plate.bounds;
}

/* Line pairs for viewer.setLines: {pos, col (rgb per vertex), count (vertices), bounds, ghost}.
 * upTo: the current layer (default the last), drawn at full colour, the ones below dimmer. above: draw the
 * layers over it too, as solid. ghost: the layers over it as a see-through set of their own ({pos, col,
 * count}, drawn translucent by the viewer), so the current layer shows in place. hidden: features left out. */
// upTo -1: no layer printed yet (the status card's stage while the printer prepares), everything a ghost.
export function lines(plate, { upTo, above = false, ghost = false, hidden = new Set() } = {}) {
  const top = plate.layers.length - 1;
  const current = upTo == null ? top : Math.max(-1, Math.min(top, upTo));
  const last = above || upTo == null ? top : current;
  const out = pack(plate, 0, last, (l) => (l === current ? 1 : DIM), hidden);
  out.bounds = boundsOf(plate);
  out.ghost = ghost && last < top ? pack(plate, last + 1, top, () => 1, hidden) : null;
  return out;
}

function pack(plate, from, to, shade, hidden) {
  let n = 0;
  let seg = 0;
  for (let l = 0; l < from; l++) plate.layers[l].counts.forEach((c) => { seg += c; });
  for (let l = from; l <= to; l++) {
    plate.layers[l].counts.forEach((c, f) => { if (!hidden.has(FEATURES[f])) n += c; });
  }
  const pos = new Float32Array(n * 6);
  const col = new Float32Array(n * 6);
  const s = plate.segments;
  let o = 0;
  for (let l = from; l <= to; l++) {
    const { z, counts } = plate.layers[l];
    const k = shade(l);
    counts.forEach((c, f) => {
      const name = FEATURES[f];
      if (hidden.has(name)) { seg += c; return; }
      const [r, g, b] = COLOURS[name];
      for (let i = 0; i < c; i++, seg++) {
        const w = seg * 4;
        pos.set([s[w] / 100, s[w + 1] / 100, z, s[w + 2] / 100, s[w + 3] / 100, z], o);
        col.set([r * k, g * k, b * k, r * k, g * k, b * k], o);
        o += 6;
      }
    });
  }
  return { pos, col, count: n * 2 };
}
