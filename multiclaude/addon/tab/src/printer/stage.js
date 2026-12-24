/* The status card's stage without the DOM (plan 2026-12-03-print-tab-visual, "The 3D stage"): what it shows (the
 * running job's toolpaths growing layer by layer, its model cut at the print's height, the last camera frame, an
 * empty plate), and the controller that loads and draws the 3D modes within the phone budget. viewer.js and
 * toolpath.js are the detail's, loaded at runtime, the toolpath file through the parse cache the detail shares. */
import { viewerHooks } from "../detail/opened.js";
import { loadPathsFile } from "../detail/pathsFile.js";

export const FRAME_FRESH_S = 10 * 60;  // idle: a frame older than this gives way to the empty plate
const BUSY = ["RUNNING", "PAUSE", "PREPARE"];
export const STAGE_HIDDEN = new Set(["sparse_infill", "internal_solid_infill"]);  // walls, surfaces, supports only
export const PATHS_AUTO_KB = 2048;  // bigger toolpath files load on a tap
export const REBUILD_MS = 5000;  // at most one new layer (or cut) per 5 s
const POSE = { yaw: (-36 * Math.PI) / 180, pitch: (32 * Math.PI) / 180 };
const MARKER_MM_S = 40;  // the marker's pace along the layer's outer wall (illustrative: the printer sends no XY)
const OUTER_WALL = 0;  // toolpath.js FEATURES[0]

/* The frame or the empty plate (no 3D): while printing the frame shows whatever its age, idle only a fresh one.
 * flipped: the camera button turned the stage to the other one, only when there is a frame. */
export function stageKind(v, now = Date.now() / 1000, flipped = false) {
  const frame = v?.camera || null;
  if (!frame) return "empty";
  const busy = !v.down && BUSY.includes(v.status?.state);
  const auto = busy || now - frame.at < FRAME_FRESH_S ? "frame" : "empty";
  return flipped ? (auto === "frame" ? "empty" : "frame") : auto;
}

/* What the stage would show: "paths" (the running job's toolpaths, or those the service built for a print started
 * elsewhere), "model" (the job's model, cut at the print's height) or stageKind's frame / empty. big: the owner tapped
 * «Траектории N МБ». bigMb: the toolpaths waiting for that tap. printId: the foreign print the toolpaths are of. */
export function stageMode(v, now = Date.now() / 1000, big = false) {
  const base = { kind: stageKind(v, now), jobId: null, printId: null, plate: null, modelId: null, bigMb: null,
    version: null };
  if (!v || v.down || !BUSY.includes(v.status?.state)) return base;
  const jobId = v.running?.jobId;
  const foreign = jobId == null ? v.running?.paths : null;
  if (foreign) {  // no model to fall back on: the frame while big ones wait for the tap
    const out = { ...base, printId: foreign.printId, version: foreign.version ?? null, plate: foreign.plate ?? v.running.plate ?? 1 };
    if (foreign.kb == null || foreign.kb <= PATHS_AUTO_KB || big) return { ...out, kind: "paths" };
    return { ...out, bigMb: Math.round((foreign.kb / 1024) * 10) / 10 };
  }
  const job = jobId == null ? null : (v.jobs || []).find((j) => j.id === jobId);
  if (!job) return base;  // a print started elsewhere without toolpaths, or a job cut from the snapshot
  const out = { ...base, jobId, plate: v.running.plate ?? job.plates?.[0]?.index ?? 1, modelId: job.model_id || null,
    version: job.toolpath || null };
  if (job.toolpath) {
    const kb = job.toolpathKb;
    if (kb == null || kb <= PATHS_AUTO_KB || big) return { ...out, kind: "paths" };
    out.bigMb = Math.round((kb / 1024) * 10) / 10;
  }
  return out.modelId ? { ...out, kind: "model" } : { ...out, kind: base.kind };
}

/* The printer's step over the stage: while it prepares («Нагрев стола», else «Подготовка») or stops mid-print
 * («Смена пластика»). Nothing while it prints, idles or the service is down. */
export function stepChip(v) {
  if (!v || v.down || !BUSY.includes(v.status?.state)) return null;
  const step = v.running?.step;
  if (step && step.code !== 0) return step.text;
  return v.running?.preparing ? "Подготовка" : null;
}

/* What the stage shows now: the 3D view when it is up (the camera button turns it to the frame), else the frame or
 * the empty plate. threeD: the controller's "paths" | "model" | null. */
export function displayKind(v, now, flipped, threeD) {
  if (threeD) return flipped && v?.camera ? "frame" : threeD;
  return stageKind(v, now, flipped);
}

/* The toolpath layer the print is on: the last whose G-code number is at most layer (a thinned file skips some),
 * 0 before it starts, the top once finished. */
export function layerIndex(layers, layer, state) {
  if (!layers?.length) return 0;
  if (state === "FINISH") return layers.length - 1;
  if (state === "PREPARE" || !(layer > 0)) return 0;
  let index = 0;
  layers.forEach((l, i) => { if (l.number <= layer) index = i; });
  return index;
}

/* The layer drawn solid on the stage: -1 (all a ghost) while the printer prepares, else layerIndex's. */
export function shownLayer(plate, running, state) {
  return running?.preparing ? -1 : layerIndex(plate?.layers, running?.layer, state);
}

/* The model's cut: bounds [x0, y0, z0, x1, y1, z1] mm at the share of layers printed. The bed for PREPARE, the top
 * for FINISH, null (the whole model) when the printer has not said. */
export function clipZ(running, state, bounds) {
  if (!bounds) return null;
  const [z0, z1] = [bounds[2], bounds[5]];
  if (state === "FINISH") return z1;
  if (state === "PREPARE" || running?.preparing) return z0;
  if (!(running?.total > 0) || running?.layer == null) return null;
  return z0 + Math.max(0, Math.min(1, running.layer / running.total)) * (z1 - z0);
}

/* The layer's outer wall as the marker's track (any segment of the layer without one): xyz per segment, its start
 * along the track and its length, in mm. null for an empty layer. */
export function markerPath(plate, index) {
  const layer = plate?.layers?.[index];
  if (!layer) return null;
  let first = 0;
  for (let l = 0; l < index; l++) first += plate.layers[l].counts.reduce((a, b) => a + b, 0);
  const all = layer.counts.reduce((a, b) => a + b, 0);
  const n = layer.counts[OUTER_WALL] || all;  // the outer wall comes first in a layer's segments
  if (!n) return null;
  const s = plate.segments;
  const xyz = new Float32Array(n * 6);
  const cum = new Float32Array(n);
  const len = new Float32Array(n);
  let total = 0;
  for (let i = 0; i < n; i++) {
    const w = (first + i) * 4;
    const [x0, y0, x1, y1] = [s[w] / 100, s[w + 1] / 100, s[w + 2] / 100, s[w + 3] / 100];
    xyz.set([x0, y0, layer.z, x1, y1, layer.z], i * 6);
    cum[i] = total;
    len[i] = Math.hypot(x1 - x0, y1 - y0);
    total += len[i];
  }
  return { xyz, cum, len, length: total };
}

/* The point mm along the track, wrapping at its end. */
export function markerAt(path, mm) {
  if (!path) return null;
  const at = (i, k) => [0, 1, 2].map((j) => path.xyz[i * 6 + j] + (path.xyz[i * 6 + 3 + j] - path.xyz[i * 6 + j]) * k);
  if (!(path.length > 0)) return at(0, 0);
  const m = ((mm % path.length) + path.length) % path.length;
  let i = path.cum.length - 1;
  while (i > 0 && path.cum[i] > m) i--;
  return at(i, path.len[i] ? Math.min(1, (m - path.cum[i]) / path.len[i]) : 0);
}

/* The print head's scale for the part's footprint (bounds [x0, y0, z0, x1, y1, z1] mm): the 20 mm head at 80 mm,
 * smaller over a small part so it does not hide it, larger over a big one so it still reads. */ 
export function headScale(bounds) {
  if (!bounds) return 1;
  const span = Math.max(bounds[3] - bounds[0], bounds[4] - bounds[1]);
  return Number.isFinite(span) && span > 0 ? Math.max(0.5, Math.min(1.5, span / 80)) : 1;
}

/* How often the head may move for the lines drawn: 15 fps, 5 fps, or still. */
export function stageFps(segments) {
  return segments <= 150000 ? 15 : segments <= 400000 ? 5 : 0;
}

/* #rrggbb as [r, g, b] in 0..1, else fallback. */
export function rgbOf(hex, fallback) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || "").trim());
  return m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16) / 255) : fallback;
}

/* The stage's 3D view: update(v) on every state, setVisible(on) when the stage scrolls away, the page hides or the
 * camera frame covers it, loadBigPaths() for the tap on «Траектории N МБ», get() -> {threeD, canvas, bigMb, error},
 * destroy() when «Задания» closes. asked: the page's set of what it already asked the router (one toolpath or model
 * request per job per page life). Anything failing leaves threeD null: the stage shows the frame quietly. */
export function createStage({ request, file, changed = () => {}, makeCanvas, hooks = viewerHooks, asked = new Set(),
  now = () => Date.now() / 1000, clock = () => Date.now(), timers = globalThis, reducedMotion = false,
  colors = () => ({ accent: [0.14, 0.5, 0.8], ghost: [0.6, 0.62, 0.66] }) }) {
  let v = null;
  let mode = { kind: "empty" };
  let big = false;
  let load = null;  // {id, key, kind, canvas, handle, error, tp, plate, bounds, index, z, segments}
  let visible = true;
  let destroyed = false;
  let rebuiltAt = -Infinity;
  let rebuildTimer = null;
  let marker = { timer: null, fps: 0, mm: 0, path: null };

  const h = () => (typeof hooks === "function" ? hooks() : hooks);

  function stopMarker() {
    if (marker.timer) timers.clearInterval(marker.timer);
    marker.timer = null;
  }

  function drop() {
    stopMarker();
    if (rebuildTimer) timers.clearTimeout(rebuildTimer);
    rebuildTimer = null;
    load?.handle?.destroy?.();
    load = null;
  }

  /* The head runs while printing (not preparing, paused or stopped mid-print), shown, and the lines leave it frames.
   * Else it stands at the layer's start: preparing, the first layer's, where the print begins. */
  function placeMarker() {
    const x = load;
    if (!x?.handle || x.kind !== "paths" || x.error) { stopMarker(); return; }
    const path = marker.path;
    if (!path) { stopMarker(); x.handle.setHead?.(null); return; }
    const fps = stageFps(x.segments || 0);
    const run = visible && !destroyed && v?.status?.state === "RUNNING" && !v?.running?.still && !reducedMotion && fps > 0;
    if (!run) {
      stopMarker();
      x.handle.setHead?.(markerAt(path, marker.mm), colors().accent, x.scale);
      return;
    }
    if (marker.timer && marker.fps === fps) return;
    stopMarker();
    marker.fps = fps;
    marker.timer = timers.setInterval(() => {
      marker.mm += MARKER_MM_S / fps;
      load?.handle?.setHead?.(markerAt(marker.path, marker.mm), colors().accent, load.scale);
    }, 1000 / fps);
  }

  /* The layer (or the cut) for the state now: at once the first time, then at most every REBUILD_MS, the last
   * value winning. */
  function follow(force = false) {
    const x = load;
    if (!x?.handle || x.error) return;
    const state = v?.status?.state;
    const due = x.kind === "paths" ? shownLayer(x.plate, v?.running, state) !== x.index
      : clipZ(v?.running, state, x.bounds) !== x.z;
    if (!due) { placeMarker(); return; }
    const wait = REBUILD_MS - (clock() - rebuiltAt);
    if (force || wait <= 0) apply();
    else if (!rebuildTimer) rebuildTimer = timers.setTimeout(() => { rebuildTimer = null; apply(); }, wait);
  }

  function apply() {
    const x = load;
    if (!x?.handle || x.error || destroyed) return;
    rebuiltAt = clock();
    const state = v?.status?.state;
    if (x.kind === "paths") {
      x.index = shownLayer(x.plate, v?.running, state);
      const lines = x.tp.lines(x.plate, { upTo: x.index, ghost: true, hidden: STAGE_HIDDEN });
      x.handle.setLines(lines);
      x.segments = lines.count / 2;
      x.scale = headScale(lines.bounds);
      // preparing: the head parked over the first layer's first point, where the print will begin
      marker = { ...marker, path: markerPath(x.plate, Math.max(0, x.index)), mm: 0 };
      stopMarker();
      placeMarker();
    } else {
      x.z = clipZ(v?.running, state, x.bounds);
      x.handle.setClip?.(x.z, colors().ghost);
    }
  }

  function start(want, id, key) {
    drop();
    const mine = { id, key, version: want.version ?? null, kind: want.kind, canvas: makeCanvas(), handle: null, error: null };
    load = mine;
    changed();
    (async () => {
      try {
        const hk = h();
        let viewer;
        let model = { groups: [], plates: [] };
        let loaded = null;
        if (want.kind === "paths") {
          // a foreign print's file is keyed by its print too, so another print's parse never serves it
          const cached = want.printId != null ? `p${want.printId}:${key}` : key;
          [viewer, loaded] = await Promise.all([hk.module(), loadPathsFile(cached, () => file(key), hk)]);
        } else {
          const url = await file(key);
          const [buffer, module] = await Promise.all([hk.bytes(url), hk.module()]);
          viewer = module;
          model = viewer.parse(buffer);
        }
        if (load !== mine || destroyed) return;
        const plate = loaded ? loaded.read.plates.find((p) => p.index === want.plate) || loaded.read.plates[0] : null;
        if (loaded && !plate) throw new Error("no plate");
        const shown = (model.plates || []).includes(want.plate) ? want.plate : 0;
        mine.handle = viewer.mount(mine.canvas, model, { bed: v?.bed || [256, 256], plate: shown, inline: true, spin: false,
          maxDpr: 2, pose: POSE, onLost: () => {
            if (load !== mine) return;
            mine.error = "lost";
            stopMarker();
            changed();
          } });
        Object.assign(mine, { tp: loaded?.tp, plate, bounds: loaded ? null : viewer.boundsOf?.(model.groups, shown) || null,
          index: undefined, z: undefined });
        follow(true);
        changed();
      } catch (error) {
        if (load !== mine) return;
        mine.error = String(error?.message || error);
        changed();
      }
    })();
  }

  function update(next) {
    if (destroyed) return;
    v = next;
    mode = stageMode(v, now(), big);
    if (mode.kind !== "paths" && mode.kind !== "model") {
      if (load) { drop(); changed(); }
      return;
    }
    const paths = mode.kind === "paths";
    const foreign = paths && mode.printId != null;
    const id = foreign ? `tp:p${mode.printId}` : paths ? `tp:${mode.jobId}` : mode.modelId;
    // Toolpaths belong to one slice: a job sliced again has a new version (its file's time, ms).
    const version = paths ? mode.version : null;
    const ask = `${mode.kind}:${id}${version == null ? "" : `:${version}`}`;
    if (!asked.has(ask)) {
      asked.add(ask);
      request(paths ? "toolpath" : "model", foreign ? { print_id: String(mode.printId) }
        : paths ? { job_id: String(mode.jobId) } : { id: mode.modelId });
    }
    if (load && load.id !== id) { drop(); changed(); }
    const f = v.modelFiles?.[id];
    if (!f || (version != null && f.at * 1000 < version)) {  // not put yet, or put before this slice
      if (load && version != null && load.version !== version) { drop(); changed(); }
      return;
    }
    if (!load || load.key !== f.key) start(mode, id, f.key);
    else follow();
  }

  return {
    update,
    setVisible(on) {
      visible = Boolean(on);
      placeMarker();
    },
    loadBigPaths() {
      big = true;
      if (v) update(v);
    },
    get() {
      const up = load?.handle && !load.error ? load.kind : null;
      return { threeD: up, canvas: load?.canvas || null, bigMb: big ? null : mode.bigMb ?? null, error: load?.error || null };
    },
    destroy() {
      destroyed = true;
      drop();
    },
  };
}
