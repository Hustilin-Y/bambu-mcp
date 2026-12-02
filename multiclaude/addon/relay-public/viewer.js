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

const VERTEX = `attribute vec3 p; attribute vec3 n; attribute vec3 c; uniform mat4 m; varying vec3 vn; varying vec3 vc;
varying float vz;
void main() { vn = n; vc = c; vz = p.z; gl_Position = m * vec4(p, 1.0); }`;
// clip: the band of z drawn (the growing model of the status card's stage), tint: a colour mixed in (its ghost)
const FRAGMENT = `precision mediump float; varying vec3 vn; varying vec3 vc; varying float vz; uniform vec3 light; uniform float lit;
uniform float alpha; uniform vec2 clip; uniform vec4 tint;
void main() { if (vz < clip.x || vz > clip.y) discard; float d = abs(dot(normalize(vn), light));
gl_FragColor = vec4(mix(vc, tint.rgb, tint.a) * mix(1.0, 0.3 + 0.7 * d, lit), alpha); }`;
const GHOST_ALPHA = 0.14;  // the toolpath layers above the current one: see-through
const MODEL_GHOST_ALPHA = 0.3;  // the model above the clip: faint, so the shape reads
const MODEL_GHOST_TINT = 0.5;  // half its own colour, so it shows on a light bed and a dark one
const OPEN = [-1e4, 1e4];  // no clip (mediump holds 2^14)

/* The nozzle marker as line pairs: a cross of size mm along x and y and a stem of stem mm up z, at point. */
export function markerVertices([x, y, z], size = 3, stem = 10) {
  return new Float32Array([x - size, y, z, x + size, y, z, x, y - size, z, x, y + size, z, x, y, z, x, y, z + stem]);
}

/* Draw model on canvas: {setPlate(n), setLines(lines), setMarker(point, rgb), setClip(z, rgb), destroy()}. bed: [x, y]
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
    alpha: gl.getUniformLocation(program, "alpha"), clip: gl.getUniformLocation(program, "clip"), tint: gl.getUniformLocation(program, "tint") };
  const buffers = { p: gl.createBuffer(), n: gl.createBuffer(), c: gl.createBuffer() };
  let centre = [0, 0, 0];
  let radius = 1;
  let floor = 0;
  let home = { yaw: -0.7, pitch: 0.6, distance: 3, pan: [0, 0, 0] };
  let view = { ...home, pan: [...home.pan] };
  let lost = false;
  let extra = null;  // the line layer: {p, c, count, bounds}
  let marker = null;  // the nozzle marker: {p, c, count}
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
    if (marker) {  // over everything: the nozzle never hides behind the walls it prints
      gl.disable(gl.DEPTH_TEST);
      attribute(loc.p, marker.p);
      attribute(loc.c, marker.c);
      gl.drawArrays(gl.LINES, 0, marker.count);
      gl.enable(gl.DEPTH_TEST);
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
  const drop = (set) => { if (set) { gl.deleteBuffer(set.p); gl.deleteBuffer(set.c); } };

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
    /* The nozzle marker at point [x, y, z] mm in rgb (0..1), null: none. Drawn unlit after the lines. */
    setMarker(point, rgb = [0.2, 0.5, 0.8]) {
      drop(marker);
      marker = null;
      if (point) {
        const pos = markerVertices(point);
        marker = { p: gl.createBuffer(), c: gl.createBuffer(), count: pos.length / 3 };
        gl.bindBuffer(gl.ARRAY_BUFFER, marker.p);
        gl.bufferData(gl.ARRAY_BUFFER, pos, gl.STATIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, marker.c);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(Array.from({ length: marker.count }, () => rgb).flat()), gl.STATIC_DRAW);
      }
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
