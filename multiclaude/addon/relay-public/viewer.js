/*
 * The Print tab's 3D viewer: reads the light preview cad-workshop writes at build time
 * (out/<name>.preview.bin, format v1, see cadlib/webpreview.py there) and draws it with WebGL 1.
 * One finger turns, a pinch zooms, two fingers pan, a double tap resets. Served publicly: no data
 * in here, the file comes through api.file. Design: bambu-mcp docs/superpowers/specs/
 * 2026-11-28-miniapp-print-tab-design.md, section 8.3.
 */

const MAGIC = "CWPV";
const VERSION = 1;
const QUANT = 65535;

/* {bbox, groups: [{rgba, plate, positions (mm), indices}], plates, triangles}; throws on a bad file. */
export function parse(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 36) throw new Error("preview too short");
  const magic = String.fromCharCode(...new Uint8Array(buffer, 0, 4));
  if (magic !== MAGIC) throw new Error("not a preview file");
  const version = view.getUint16(4, true);
  if (version !== VERSION) throw new Error(`preview version ${version}, expected ${VERSION}`);
  const bbox = [0, 1, 2, 3, 4, 5].map((i) => view.getFloat32(8 + 4 * i, true));
  const count = view.getUint32(32, true);
  const lo = bbox.slice(0, 3);
  const span = [0, 1, 2].map((i) => (bbox[i + 3] - bbox[i] > 0 ? bbox[i + 3] - bbox[i] : 1));
  const groups = [];
  let offset = 36;
  let triangles = 0;
  for (let g = 0; g < count; g++) {
    if (offset + 16 > buffer.byteLength) throw new Error("preview cut short");
    const rgba = [0, 1, 2, 3].map((i) => view.getUint8(offset + i));
    const plate = view.getUint16(offset + 4, true);
    const vertices = view.getUint32(offset + 8, true);
    const count3 = view.getUint32(offset + 12, true);
    offset += 16;
    const wide = vertices > 0xffff;
    const posEnd = offset + vertices * 6;
    const idxStart = posEnd + ((4 - (posEnd % 4)) % 4);
    const idxEnd = idxStart + count3 * (wide ? 4 : 2);
    if (idxEnd > buffer.byteLength || count3 % 3) throw new Error("preview cut short");
    const positions = new Float32Array(vertices * 3);
    for (let i = 0; i < vertices * 3; i++) {
      positions[i] = lo[i % 3] + (view.getUint16(offset + 2 * i, true) / QUANT) * span[i % 3];
    }
    const indices = wide ? new Uint32Array(count3) : new Uint16Array(count3);
    for (let i = 0; i < count3; i++) {
      const v = wide ? view.getUint32(idxStart + 4 * i, true) : view.getUint16(idxStart + 2 * i, true);
      if (v >= vertices) throw new Error("preview index out of range");
      indices[i] = v;
    }
    groups.push({ rgba, plate, positions, indices });
    triangles += count3 / 3;
    offset = idxEnd + ((4 - (idxEnd % 4)) % 4);
  }
  const plates = [...new Set(groups.map((g) => g.plate).filter((p) => p > 0))].sort((a, b) => a - b);
  return { bbox, groups, plates, triangles };
}

/* [min xyz, max xyz] of the groups on plate (0: all), so the camera fits what is shown. */
export function boundsOf(groups, plate) {
  const lo = [Infinity, Infinity, Infinity];
  const hi = [-Infinity, -Infinity, -Infinity];
  for (const g of groups) {
    if (plate && g.plate !== plate) continue;
    for (let i = 0; i < g.positions.length; i++) {
      const v = g.positions[i];
      if (v < lo[i % 3]) lo[i % 3] = v;
      if (v > hi[i % 3]) hi[i % 3] = v;
    }
  }
  return lo[0] === Infinity ? [0, 0, 0, 1, 1, 1] : [...lo, ...hi];
}

/* Flat-shaded triangles of the groups on plate (0: all): positions, normals, colours, one vertex each. */
function flat(groups, plate) {
  const shown = groups.filter((g) => !plate || g.plate === plate);
  const n = shown.reduce((sum, g) => sum + g.indices.length, 0);
  const pos = new Float32Array(n * 3);
  const nor = new Float32Array(n * 3);
  const col = new Float32Array(n * 3);
  let o = 0;
  for (const g of shown) {
    const p = g.positions;
    const c = [g.rgba[0] / 255, g.rgba[1] / 255, g.rgba[2] / 255];
    for (let t = 0; t < g.indices.length; t += 3) {
      const [a, b, d] = [g.indices[t] * 3, g.indices[t + 1] * 3, g.indices[t + 2] * 3];
      const u = [p[b] - p[a], p[b + 1] - p[a + 1], p[b + 2] - p[a + 2]];
      const v = [p[d] - p[a], p[d + 1] - p[a + 1], p[d + 2] - p[a + 2]];
      const nx = u[1] * v[2] - u[2] * v[1];
      const ny = u[2] * v[0] - u[0] * v[2];
      const nz = u[0] * v[1] - u[1] * v[0];
      const len = Math.hypot(nx, ny, nz) || 1;
      for (const k of [a, b, d]) {
        pos.set([p[k], p[k + 1], p[k + 2]], o);
        nor.set([nx / len, ny / len, nz / len], o);
        col.set(c, o);
        o += 3;
      }
    }
  }
  return { pos, nor, col, count: n };
}

/* --- matrices (column-major, as WebGL takes them) --- */
const FOV = 0.8;  // the vertical field of view, radians
const FIT_MARGIN = 1.15;

/* How far the camera stands so that a sphere of radius fits both the canvas's height (fov) and its
 * width (the horizontal field at that aspect), with a little margin. */
export function fitDistance(radius, aspect, fov = FOV) {
  const half = Math.min(fov / 2, Math.atan(Math.tan(fov / 2) * Math.max(aspect, 0.01)));
  return (radius / Math.sin(half)) * FIT_MARGIN;
}

/* The size of what a plate shows, [x, y, z] in mm (plate 0: everything). */
export function sizeOf(groups, plate) {
  const [x0, y0, z0, x1, y1, z1] = boundsOf(groups, plate);
  return [x1 - x0, y1 - y0, z1 - z0];
}

/* What a one-finger drag means. Inline the page must still scroll: a mostly vertical drag is the page's,
 * a mostly sideways one turns the model. Full screen, every drag orbits. */
export function gestureOf(dx, dy, inline) {
  if (!inline) return "orbit";
  return Math.abs(dx) >= Math.abs(dy) ? "yaw" : "scroll";
}

/* The short turn on opening, unless the person asked their system for less motion. */
export function spinWanted(win) {
  return !win?.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
}

const SPIN_MS = 2500;
const SPIN_TURN = 1.05;  // radians the model turns into its home view
const GRID_MM = 10;

function perspective(fov, aspect, near, far) {
  const f = 1 / Math.tan(fov / 2);
  const r = 1 / (near - far);
  return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * r, -1, 0, 0, 2 * far * near * r, 0];
}
function multiply(a, b) {
  const out = new Array(16).fill(0);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) out[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return out;
}
function lookAt(eye, at, up) {
  const z = norm(sub(eye, at));
  const x = norm(cross(up, z));
  const y = cross(z, x);
  return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1];
}
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

// place: the print head's spot (xyz) and scale (w), (0, 0, 0, 1) for everything else
const VERTEX = `attribute vec3 p; attribute vec3 n; attribute vec3 c; uniform mat4 m; uniform vec4 place; varying vec3 vn;
varying vec3 vc; varying float vz;
void main() { vec3 q = p * place.w + place.xyz; vn = n; vc = c; vz = q.z; gl_Position = m * vec4(q, 1.0); }`;
// clip: the band of z drawn (the growing model of the status card's stage), tint: a colour mixed in (its ghost)
const FRAGMENT = `precision mediump float; varying vec3 vn; varying vec3 vc; varying float vz; uniform vec3 light; uniform float lit;
uniform float alpha; uniform vec2 clip; uniform vec4 tint;
void main() { if (vz < clip.x || vz > clip.y) discard; float d = abs(dot(normalize(vn), light));
gl_FragColor = vec4(mix(vc, tint.rgb, tint.a) * mix(1.0, 0.3 + 0.7 * d, lit), alpha); }`;
const GHOST_ALPHA = 0.14;  // the toolpath layers above the current one: see-through
const MODEL_GHOST_ALPHA = 0.3;  // the model above the clip: faint, so the shape reads
const MODEL_GHOST_TINT = 0.5;  // half its own colour, so it shows on a light bed and a dark one
const OPEN = [-1e4, 1e4];  // no clip (mediump holds 2^14)

/* The print head's colours (0..1): neutral greys, brass for the nozzle. TINT marks the status strip, drawn in setHead's rgb. */
const HEAD_COLOURS = {
  cover: [0.68, 0.7, 0.73],  // the front cover
  back: [0.27, 0.29, 0.32],  // the heatsink section behind it
  fin: [0.2, 0.21, 0.23],  // its fins on top
  slat: [0.52, 0.54, 0.57],  // the side vents' slats
  grille: [0.14, 0.15, 0.17],  // the fan opening and the duct
  ring: [0.5, 0.52, 0.55],  // the fan grille's rings
  collar: [0.18, 0.19, 0.2],  // the recess around the nozzle
  throat: [0.6, 0.61, 0.63],
  sock: [0.34, 0.33, 0.33],  // the silicone sock
  brass: [0.82, 0.63, 0.3],
};
const TINT = null;
const HEAD_LINE = [0.1, 0.11, 0.12];  // the outline: dark, so the light cover reads on a light stage

/* A rounded rectangle x0..x1, y0..y1 as a counter-clockwise outline: the front corners (y0) of radius rf, the back
 * ones of rb, seg segments each (a zero radius repeats its corner point, so every outline has the same count). */
function roundRect(x0, x1, y0, y1, rf, rb, seg = 4) {
  const out = [];
  const corners = [[x1 - rf, y0 + rf, rf, -0.5], [x1 - rb, y1 - rb, rb, 0], [x0 + rb, y1 - rb, rb, 0.5], [x0 + rf, y0 + rf, rf, 1]];
  for (const [cx, cy, r, start] of corners) {
    for (let i = 0; i <= seg; i++) {
      const a = Math.PI * (start + i / (2 * seg));
      out.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
    }
  }
  return out;
}

/* A regular polygon of n sides, radius r, around (cx, cy). */
const polygon = (n, r, cx = 0, cy = 0, turn = 0) =>
  Array.from({ length: n }, (_, i) => [cx + r * Math.cos(turn + (2 * Math.PI * i) / n), cy + r * Math.sin(turn + (2 * Math.PI * i) / n)]);

/* A modern enclosed CoreXY print head (no maker's shape or mark), nozzle tip at the origin, in mm, front to -y: a light
 * front cover with a fan grille and a status strip, a darker finned heatsink section behind it with side vents, a
 * duct and a dark recess under it, then the throat, a silicone sock and a hexagonal brass nozzle. 20 mm wide, 26 tall.
 * {tri, normals, colours, tinted (vertex indices of the strip), lines: the outline as pairs}, built once per mount and
 * moved by the place uniform. Flat faces: each triangle's normal is its own (the shader lights both sides alike). */
export function headMesh() {
  const tri = [];
  const normals = [];
  const colours = [];
  const tinted = [];
  const lines = [];
  const face = (a, b, c, colour) => {
    const n = cross(sub(b, a), sub(c, a));
    if (Math.hypot(...n) < 1e-9) return;  // a repeated corner point
    if (colour === TINT) for (let k = 0; k < 3; k++) tinted.push(tri.length / 3 + k);
    tri.push(...a, ...b, ...c);
    const nv = norm(n);
    for (let k = 0; k < 3; k++) { normals.push(...nv); colours.push(...(colour || [0, 0, 0])); }
  };
  const quad = (a, b, c, d, colour) => { face(a, b, c, colour); face(a, c, d, colour); };
  const at = (outline, z) => outline.map(([x, y]) => [x, y, z]);
  /* The side between two outlines of one count (a prism, a frustum, a chamfer). */
  const band = (lo, zlo, hi, zhi, colour) => {
    const [a, b] = [at(lo, zlo), at(hi, zhi)];
    for (let i = 0; i < a.length; i++) {
      const j = (i + 1) % a.length;
      quad(a[i], a[j], b[j], b[i], colour);
    }
  };
  /* A convex outline's cap at z: a fan. */
  const cap = (outline, z, colour) => {
    const p = at(outline, z);
    for (let i = 1; i < p.length - 1; i++) face(p[0], p[i], p[i + 1], colour);
  };
  const loop = (outline, z) => {
    const p = at(outline, z);
    for (let i = 0; i < p.length; i++) lines.push(...p[i], ...p[(i + 1) % p.length]);
  };
  /* An axis-aligned box from [x0, y0, z0] to [x1, y1, z1]: its five faces but the one at skip ("-z", "+x" and so on). */
  const box = ([x0, y0, z0], [x1, y1, z1], colour, skip) => {
    const v = (x, y, z) => [[x0, x1][x], [y0, y1][y], [z0, z1][z]];
    const sides = {
      "-z": [v(0, 0, 0), v(1, 0, 0), v(1, 1, 0), v(0, 1, 0)], "+z": [v(0, 0, 1), v(1, 0, 1), v(1, 1, 1), v(0, 1, 1)],
      "-y": [v(0, 0, 0), v(1, 0, 0), v(1, 0, 1), v(0, 0, 1)], "+y": [v(0, 1, 0), v(1, 1, 0), v(1, 1, 1), v(0, 1, 1)],
      "-x": [v(0, 0, 0), v(0, 1, 0), v(0, 1, 1), v(0, 0, 1)], "+x": [v(1, 0, 0), v(1, 1, 0), v(1, 1, 1), v(1, 0, 1)],
    };
    for (const [name, q] of Object.entries(sides)) if (name !== skip) quad(...q, colour);
  };
  /* A flat disc or ring on the front face (normal -y) at depth y, around (0, z): radius r0 (0: a disc) to r1. */
  const frontRing = (r0, r1, y, z, colour, n = 20) => {
    for (let i = 0; i < n; i++) {
      const [a, b] = [(2 * Math.PI * i) / n, (2 * Math.PI * (i + 1)) / n];
      const p = (r, t) => [r * Math.cos(t), y, z + r * Math.sin(t)];
      if (r0 > 0) quad(p(r0, a), p(r1, a), p(r1, b), p(r0, b), colour);
      else face([0, y, z], p(r1, a), p(r1, b), colour);
    }
  };
  const C = HEAD_COLOURS;
  // y: the cover's front, its joint with the heatsink, the back. z: the body's bottom, the cover's top. The nozzle
  // sits near the front, as on such printers, so it shows under the cover from the stage's camera (34° above).
  const [F, J, B] = [-6.5, 0.5, 11.5];
  const [Z0, Z1] = [10.2, 26];

  // the nozzle: a hexagonal brass cone with its tip on the point, the hex flats, then the sock and the throat
  const hexTip = polygon(6, 0.5, 0, 0, Math.PI / 6);
  const hexFlat = polygon(6, 2.2, 0, 0, Math.PI / 6);
  cap(hexTip, 0, C.brass);
  band(hexTip, 0, hexFlat, 2.8, C.brass);
  band(hexFlat, 2.8, hexFlat, 4.4, C.brass);
  const sockLow = polygon(12, 3.3);
  const sock = polygon(12, 4.2);
  const hexRim = hexFlat.flatMap((p, i) => { const q = hexFlat[(i + 1) % 6]; return [p, [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]]; });
  band(hexRim, 4.4, sockLow, 4.4, C.sock);  // the hex as 12 points (its edges' midpoints added), to meet the sock
  band(sockLow, 4.4, sock, 5.1, C.sock);
  band(sock, 5.1, sock, 7.6, C.sock);
  const throat = polygon(12, 1.3);
  band(sock, 7.6, throat, 7.6, C.sock);
  band(throat, 7.6, throat, 8.8, C.throat);
  // the dark recess the nozzle comes out of, under the body
  const collar = polygon(12, 3.6);
  cap(collar, 8.8, C.collar);
  band(collar, 8.8, collar, Z0, C.collar);
  // the part-cooling duct on the right side, sloping down toward the nozzle
  const ductTop = roundRect(5, 10, -4.5, 2.5, 0.8, 0.8, 2);
  const ductLow = roundRect(4.2, 7.2, -2.6, 0.6, 0.5, 0.5, 2);
  band(ductLow, 7, ductTop, Z0, C.grille);
  cap(ductLow, 7, C.grille);

  // the heatsink section: a darker block behind the cover, fins on top, a vent of slats on each side
  const back = roundRect(-9.3, 9.3, J, B, 0, 2.5);
  band(back, Z0 + 1, back, Z1 - 1.4, C.back);
  cap(back, Z0 + 1, C.back);
  cap(back, Z1 - 1.4, C.back);
  for (const y of [J + 2.6, J + 4.8, J + 7, J + 9.2]) box([-8, y - 0.45, Z1 - 1.4], [8, y + 0.45, Z1 - 0.2], C.fin, "-z");
  for (const side of [-1, 1]) {
    const x = side * 9.3;
    for (const z of [14, 16.5, 19, 21.5]) box([Math.min(x, x + side * 0.6), J + 1.5, z], [Math.max(x, x + side * 0.6), B - 2.5, z + 1], C.slat, side > 0 ? "-x" : "+x");
  }
  loop(back, Z1 - 1.4);

  // the front cover: rounded at the front, its top chamfered, a fan grille and the status strip on its face
  const cover = roundRect(-10, 10, F, J, 3, 0);
  const coverTop = roundRect(-9, 9, F + 1, J, 2, 0);
  const [gz, gy] = [Z0 + 7.2, F - 0.5];  // the grille: its centre height, the face (y) its rings stand on
  band(cover, Z0, cover, Z1 - 1, C.cover);
  band(cover, Z1 - 1, coverTop, Z1, C.cover);
  cap(cover, Z0, C.cover);
  cap(coverTop, Z1, C.cover);
  frontRing(0, 5, gy, gz, C.grille);
  frontRing(3.3, 4, gy - 0.5, gz, C.ring);
  frontRing(1.4, 2.1, gy - 0.5, gz, C.ring);
  frontRing(0, 0.8, gy - 0.5, gz, C.ring, 8);
  box([-4.2, gy - 0.4, gz - 0.3], [4.2, gy, gz + 0.3], C.ring, "+y");  // the grille's cross bars
  box([-0.3, gy - 0.4, gz - 4.2], [0.3, gy, gz + 4.2], C.ring, "+y");
  box([-5.5, F - 0.6, Z1 - 3.4], [5.5, F + 0.1, Z1 - 2.3], TINT, "+y");  // the status strip
  loop(cover, Z0);
  loop(coverTop, Z1);
  for (const [x, y] of [cover[0], cover.at(-1)]) lines.push(x, y, Z0, x, y, Z1 - 1);
  for (let i = 0; i < 24; i++) {
    const [a, b] = [(2 * Math.PI * i) / 24, (2 * Math.PI * (i + 1)) / 24];
    lines.push(5 * Math.cos(a), gy, gz + 5 * Math.sin(a), 5 * Math.cos(b), gy, gz + 5 * Math.sin(b));
  }
  return { tri: new Float32Array(tri), normals: new Float32Array(normals), colours: new Float32Array(colours),
    tinted: Uint32Array.from(tinted), lines: new Float32Array(lines) };
}

/* Draw model on canvas: {setPlate(n), setLines(lines), setHead(point, rgb, scale), setClip(z, rgb), destroy()}. bed: [x, y]
 * mm, drawn as an outline under the model. setLines takes toolpath.js's {pos, col, count, bounds} (null: none), drawn
 * unlit after the model. maxDpr caps the canvas's pixel ratio, pose {yaw, pitch} (radians) the first view. */
export function mount(canvas, model, { bed = [256, 256], onLost, plate: first = 0, inline: startInline = true, spin = true, onTouch,
  maxDpr = Infinity, pose = null } = {}) {
  let inline = startInline;
  const gl = canvas.getContext("webgl", { antialias: true });
  if (!gl) throw new Error("WebGL is off");
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  gl.useProgram(program);
  const loc = { p: gl.getAttribLocation(program, "p"), n: gl.getAttribLocation(program, "n"), c: gl.getAttribLocation(program, "c"),
    m: gl.getUniformLocation(program, "m"), light: gl.getUniformLocation(program, "light"), lit: gl.getUniformLocation(program, "lit"),
    alpha: gl.getUniformLocation(program, "alpha"), clip: gl.getUniformLocation(program, "clip"), tint: gl.getUniformLocation(program, "tint"),
    place: gl.getUniformLocation(program, "place") };
  const buffers = { p: gl.createBuffer(), n: gl.createBuffer(), c: gl.createBuffer() };
  let centre = [0, 0, 0];
  let radius = 1;
  let floor = 0;
  let home = { yaw: -0.7, pitch: 0.6, distance: 3, pan: [0, 0, 0] };
  let view = { ...home, pan: [...home.pan] };
  let lost = false;
  let extra = null;  // the line layer: {p, c, count, bounds}
  let head = null;  // the print head: {mesh buffers, at: [x, y, z], scale, rgb} once set, at null while hidden
  let clip = null;  // {z, rgb}: the model drawn up to z, the rest as a ghost in rgb
  const look = { yaw: pose?.yaw ?? -0.7, pitch: pose?.pitch ?? 0.6 };

  /* The bounds of what is shown: the model's, or the line layer's when the model is empty. */
  const shown = (plate) => (!model.groups.length && extra ? extra.bounds : boundsOf(model.groups, plate));

  /* The camera and the bed outline around what is shown (one plate of a kit, or all). */
  function fit(plate) {
    const [x0, y0, z0, x1, y1, z1] = shown(plate);
    centre = [(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2];
    radius = Math.max(Math.hypot(x1 - x0, y1 - y0, z1 - z0) / 2, 1);
    floor = z0;
    home = { ...look, distance: null, pan: [0, 0, 0] };  // null: fitted to the canvas at each draw
    view = { ...home, pan: [...home.pan] };
  }
  /* The distance now: the owner's zoom, else the fit to the canvas. */
  const current = () => view.distance ?? view.fitted ?? fitDistance(radius, 1);
  let mesh = null;
  let outline = null;
  let frame = 0;

  function upload(plate) {
    fit(plate);
    mesh = flat(model.groups, plate);
    for (const [key, data] of [["p", mesh.pos], ["n", mesh.nor], ["c", mesh.col]]) {
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers[key]);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    }
    const [hx, hy] = [bed[0] / 2, bed[1] / 2];
    const at = ([x, y]) => [centre[0] + x, centre[1] + y, floor];
    const lines = [];  // segment pairs: the outline, then a faint grid every GRID_MM for scale
    // All plates of a kit at once lie side by side, not on one bed: no bed is drawn under them.
    const bedShown = !(plate === 0 && (model.plates || []).length > 1);
    const corners = [[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]];
    if (bedShown) for (let i = 0; i < 4; i++) lines.push(at(corners[i]), at(corners[(i + 1) % 4]));
    const edge = lines.length;
    if (bedShown) {
      for (let x = -hx + GRID_MM; x < hx; x += GRID_MM) lines.push(at([x, -hy]), at([x, hy]));
      for (let y = -hy + GRID_MM; y < hy; y += GRID_MM) lines.push(at([-hx, y]), at([hx, y]));
    }
    if (outline) { gl.deleteBuffer(outline.p); gl.deleteBuffer(outline.c); }
    outline = { p: gl.createBuffer(), c: gl.createBuffer(), count: lines.length };
    gl.bindBuffer(gl.ARRAY_BUFFER, outline.p);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines.flat()), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, outline.c);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines.flatMap((_, i) => (i < edge ? [0.55, 0.55, 0.6] : [0.3, 0.32, 0.36]))), gl.STATIC_DRAW);
    redraw();
  }

  function attribute(index, buffer) {
    if (index < 0) return;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.enableVertexAttribArray(index);
    gl.vertexAttribPointer(index, 3, gl.FLOAT, false, 0, 0);
  }

  function draw() {
    frame = 0;
    if (lost) return;
    const ratio = Math.min(window.devicePixelRatio || 1, maxDpr);
    const width = Math.round(canvas.clientWidth * ratio);
    const height = Math.round(canvas.clientHeight * ratio);
    if (!width || !height) return;  // hidden (another tab): no fit from a 0 x 0 canvas, the resize draws again
    if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height });
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    const aspect = canvas.width / Math.max(canvas.height, 1);
    if (view.distance == null) view.fitted = fitDistance(radius, aspect);
    const distance = view.distance ?? view.fitted;
    const target = [centre[0] + view.pan[0], centre[1] + view.pan[1], centre[2] + view.pan[2]];
    const eye = [target[0] + distance * Math.cos(view.pitch) * Math.cos(view.yaw),
      target[1] + distance * Math.cos(view.pitch) * Math.sin(view.yaw), target[2] + distance * Math.sin(view.pitch)];
    const matrix = multiply(perspective(FOV, aspect, radius / 50, radius * 50),
      lookAt(eye, target, [0, 0, 1]));
    gl.uniformMatrix4fv(loc.m, false, new Float32Array(matrix));
    // A key light from the viewer's upper left, so faces of one colour read apart.
    const toEye = norm(sub(eye, target));
    const right = norm([-Math.sin(view.yaw), Math.cos(view.yaw), 0]);
    const key = norm([toEye[0] - right[0] * 0.6, toEye[1] - right[1] * 0.6, toEye[2] + 0.8]);
    gl.uniform3fv(loc.light, new Float32Array(key));
    gl.uniform1f(loc.lit, 1);
    gl.uniform1f(loc.alpha, 1);
    gl.uniform4f(loc.tint, 0, 0, 0, 0);
    gl.uniform4f(loc.place, 0, 0, 0, 1);
    gl.uniform2f(loc.clip, OPEN[0], clip ? clip.z : OPEN[1]);
    attribute(loc.p, buffers.p);
    attribute(loc.n, buffers.n);
    attribute(loc.c, buffers.c);
    gl.drawArrays(gl.TRIANGLES, 0, mesh.count);
    if (clip && mesh.count) {  // the rest of the model over the cut, see-through, half in the ghost colour
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.depthMask(false);
      gl.uniform1f(loc.alpha, MODEL_GHOST_ALPHA);
      gl.uniform4f(loc.tint, clip.rgb[0], clip.rgb[1], clip.rgb[2], MODEL_GHOST_TINT);
      gl.uniform2f(loc.clip, clip.z, OPEN[1]);
      gl.drawArrays(gl.TRIANGLES, 0, mesh.count);
      gl.depthMask(true);
      gl.disable(gl.BLEND);
      gl.uniform1f(loc.alpha, 1);
      gl.uniform4f(loc.tint, 0, 0, 0, 0);
    }
    gl.uniform2f(loc.clip, OPEN[0], OPEN[1]);
    gl.uniform1f(loc.lit, 0);
    if (loc.n >= 0) {
      gl.disableVertexAttribArray(loc.n);
      gl.vertexAttrib3f(loc.n, 0, 0, 1);  // a disabled normal of (0,0,0) normalizes to NaN on some GPUs
    }
    for (const layer of [outline, extra]) {
      if (!layer) continue;
      attribute(loc.p, layer.p);
      attribute(loc.c, layer.c);
      gl.drawArrays(gl.LINES, 0, layer.count);
    }
    if (extra?.ghost) {  // last, blended over everything and writing no depth, so it hides nothing
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.depthMask(false);
      gl.uniform1f(loc.alpha, GHOST_ALPHA);
      attribute(loc.p, extra.ghost.p);
      attribute(loc.c, extra.ghost.c);
      gl.drawArrays(gl.LINES, 0, extra.ghost.count);
      gl.depthMask(true);
      gl.disable(gl.BLEND);
      gl.uniform1f(loc.alpha, 1);
    }
    if (head?.at) {  // over everything (the depth cleared): the head never hides behind the walls it prints
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.uniform4f(loc.place, head.at[0], head.at[1], head.at[2], head.scale);
      gl.uniform1f(loc.lit, 1);
      attribute(loc.p, head.p);
      attribute(loc.n, head.n);
      attribute(loc.c, head.c);
      gl.drawArrays(gl.TRIANGLES, 0, head.count);
      gl.uniform1f(loc.lit, 0);
      if (loc.n >= 0) {
        gl.disableVertexAttribArray(loc.n);
        gl.vertexAttrib3f(loc.n, 0, 0, 1);
      }
      gl.depthFunc(gl.LEQUAL);  // the outline on the head's own edges
      attribute(loc.p, head.lp);
      attribute(loc.c, head.lc);
      gl.drawArrays(gl.LINES, 0, head.lines);
      gl.depthFunc(gl.LESS);
      gl.uniform4f(loc.place, 0, 0, 0, 1);
    }
  }

  function redraw() {
    if (!frame) frame = requestAnimationFrame(draw);
  }

  /* --- gestures: pointer events, so touch and mouse go the same way --- */
  const pointers = new Map();
  let last = null;
  let lastTap = 0;
  const spread = () => { const [a, b] = [...pointers.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
  const middle = () => { const [a, b] = [...pointers.values()]; return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
  let touched = false;
  let moved = false;
  function took() {  // the owner turned or zoomed the model: the spin and the hint go
    if (!touched) { touched = true; spinning = null; onTouch?.(); }
  }
  function down(event) {
    moved = false;
    canvas.setPointerCapture?.(event.pointerId);
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    last = pointers.size === 2 ? { spread: spread(), middle: middle() } : { x: event.clientX, y: event.clientY };

  }
  function move(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size === 1 && last?.x !== undefined) {
      const [dx, dy] = [event.clientX - last.x, event.clientY - last.y];
      const kind = gestureOf(dx, dy, inline);
      if (Math.hypot(dx, dy) > 3) moved = true;
      if (kind !== "scroll") { view.yaw -= dx * 0.01; took(); }
      if (kind === "orbit") view.pitch = Math.max(-1.5, Math.min(1.5, view.pitch + dy * 0.01));
      last = { x: event.clientX, y: event.clientY };
    } else if (pointers.size === 2 && last?.spread && inline) {
      // inline: pinch zooms, two fingers up or down tilt the view
      moved = true;
      took();
      const now = { spread: spread(), middle: middle() };
      view.distance = Math.max(radius * 0.3, Math.min(radius * 20, current() * (last.spread / Math.max(now.spread, 1))));
      view.pitch = Math.max(-1.5, Math.min(1.5, view.pitch + (now.middle.y - last.middle.y) * 0.01));
      last = now;
    } else if (pointers.size === 2 && last?.spread) {
      moved = true;
      took();
      const now = { spread: spread(), middle: middle() };
      view.distance = Math.max(radius * 0.3, Math.min(radius * 20, current() * (last.spread / Math.max(now.spread, 1))));
      const scale = current() / Math.max(canvas.clientHeight, 1);
      const right = [-Math.sin(view.yaw), Math.cos(view.yaw), 0];
      const dx = (now.middle.x - last.middle.x) * scale;
      const dy = (now.middle.y - last.middle.y) * scale;
      view.pan = [view.pan[0] - right[0] * dx, view.pan[1] - right[1] * dx, view.pan[2] + dy];
      last = now;
    }
    redraw();
  }
  function up(event) {
    if (event.type === "pointerup" && pointers.size === 1 && !moved) {  // a tap: two of them reset the view
      if (event.timeStamp - lastTap < 300) reset();
      lastTap = event.timeStamp;
    }
    pointers.delete(event.pointerId);
    const [rest] = [...pointers.values()];
    last = rest ? { x: rest.x, y: rest.y } : null;
  }
  function wheel(event) {
    event.preventDefault();
    view.distance = Math.max(radius * 0.3, Math.min(radius * 20, current() * (event.deltaY > 0 ? 1.1 : 0.9)));
    redraw();
  }
  function reset() {
    view = { ...home, pan: [...home.pan] };
    redraw();
  }
  /* Android often drops a backgrounded WebView's context: say so, the tab offers to reopen. */
  function contextLost(event) {
    event.preventDefault();
    lost = true;
    onLost?.();
  }
  canvas.addEventListener("webglcontextlost", contextLost);
  canvas.style.touchAction = inline ? "pan-y" : "none";
  const listeners = [["pointerdown", down], ["pointermove", move], ["pointerup", up], ["pointercancel", up], ["wheel", wheel]];
  for (const [name, fn] of listeners) canvas.addEventListener(name, fn, { passive: name !== "wheel" });
  window.addEventListener("resize", redraw);
  // A canvas shown again (back from another tab) changes size without a window resize.
  const sized = typeof ResizeObserver === "function" ? new ResizeObserver(() => redraw()) : null;
  sized?.observe(canvas);
  upload(first);
  let spinning = spin && spinWanted(typeof window === "undefined" ? null : window) ? { start: null } : null;
  if (spinning) {
    const goal = view.yaw;
    view.yaw = goal - SPIN_TURN;
    const step = (t) => {
      if (!spinning || lost) return;
      spinning.start ??= t;
      const k = Math.min(1, (t - spinning.start) / SPIN_MS);
      view.yaw = goal - SPIN_TURN * (1 - k) ** 3;  // ease out
      redraw();
      if (k < 1) requestAnimationFrame(step); else spinning = null;
    };
    requestAnimationFrame(step);
  }
  let shownPlate = first;

  return {
    setPlate(plate) { spinning = null; shownPlate = plate; upload(plate); },
    reset() { spinning = null; reset(); },
    /* Inline: the page scrolls past the canvas. Full screen: every gesture is the model's. */
    setInline(value) { inline = Boolean(value); canvas.style.touchAction = inline ? "pan-y" : "none"; },
    size() { const [x0, y0, z0, x1, y1, z1] = shown(shownPlate); return [x1 - x0, y1 - y0, z1 - z0]; },
    /* A new layer keeps the camera, new bounds (another plate) fit it again. */
    setLines(next) {
      const before = extra?.bounds.join();
      for (const set of [extra, extra?.ghost]) if (set) { gl.deleteBuffer(set.p); gl.deleteBuffer(set.c); }
      extra = null;
      const buffered = (src) => {
        const set = { p: gl.createBuffer(), c: gl.createBuffer(), count: src.count };
        for (const [key, data] of [["p", src.pos], ["c", src.col]]) {
          gl.bindBuffer(gl.ARRAY_BUFFER, set[key]);
          gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
        }
        return set;
      };
      if (next) {
        extra = { ...buffered(next), bounds: next.bounds, ghost: next.ghost?.count ? buffered(next.ghost) : null };
      }
      if (!model.groups.length && extra && extra.bounds.join() !== before) { spinning = null; upload(shownPlate); }
      else redraw();
    },
    /* The print head with its nozzle tip at point [x, y, z] mm, its status strip in rgb (0..1), scale times headMesh's
     * size. null: hidden. The mesh is uploaded once, a new point only moves it, a new colour recolours the strip. */
    setHead(point, rgb = [0.2, 0.5, 0.8], scale = 1) {
      if (!point) {
        if (head) head.at = null;
        redraw();
        return;
      }
      if (!head) {
        const mesh = headMesh();
        const upload = (data) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); return b; };
        const lineColours = new Float32Array(mesh.lines.length);
        for (let i = 0; i < lineColours.length; i++) lineColours[i] = HEAD_LINE[i % 3];
        head = { p: upload(mesh.tri), n: upload(mesh.normals), lp: upload(mesh.lines), c: gl.createBuffer(), lc: upload(lineColours),
          count: mesh.tri.length / 3, lines: mesh.lines.length / 3, colours: mesh.colours, tinted: mesh.tinted, rgb: null };
      }
      if (head.rgb?.join() !== rgb.join()) {  // the strip in rgb, the rest as built
        const colours = head.colours.slice();
        for (const v of head.tinted) colours.set(rgb, v * 3);
        gl.bindBuffer(gl.ARRAY_BUFFER, head.c);
        gl.bufferData(gl.ARRAY_BUFFER, colours, gl.STATIC_DRAW);
        head.rgb = [...rgb];
      }
      head.at = [point[0], point[1], point[2]];
      head.scale = scale > 0 ? scale : 1;
      redraw();
    },
    /* The model drawn up to z mm, the rest as a faint ghost in rgb (0..1). null: the whole model. */
    setClip(z, rgb = [0.6, 0.6, 0.62]) {
      clip = z == null || !Number.isFinite(z) ? null : { z, rgb };
      redraw();
    },
    destroy() {
      spinning = null;
      for (const [name, fn] of listeners) canvas.removeEventListener(name, fn);
      canvas.removeEventListener("webglcontextlost", contextLost);
      window.removeEventListener("resize", redraw);
      sized?.disconnect();
      if (frame) cancelAnimationFrame(frame);
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    },
  };
}
