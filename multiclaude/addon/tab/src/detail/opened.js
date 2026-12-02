/* The detail's 3D viewer without the DOM (ported from legacy-print.js openModel/openPaths/syncViewer, design
 * 2026-11-28 sections 8, 15.5 and 18.4): what is open (a model's preview or a job's toolpaths), which file it waits
 * for, the viewer's handle, plates, the toolpaths' slider and toggles, and the errors. viewer.js and toolpath.js stay
 * files of their own beside print.js, loaded at runtime (toolpath.js only when Траектории opens). */
import { NB } from "../format.js";
import { clearPathsFile, loadPathsFile } from "./pathsFile.js";

/* global __VIEWER_URL__, __TOOLPATH_URL__ */
const VIEWER_URL = typeof __VIEWER_URL__ !== "undefined" ? __VIEWER_URL__ : "../../../relay-public/viewer.js";
const TOOLPATH_URL = typeof __TOOLPATH_URL__ !== "undefined" ? __TOOLPATH_URL__ : "../../../relay-public/toolpath.js";

/* How the tab fetches a model's bytes and loads the viewer: replaced in the tests. */
let hooks = {
  bytes: (url) => fetch(url).then((r) => r.arrayBuffer()),
  module: () => import(/* @vite-ignore */ VIEWER_URL),
  toolpath: () => import(/* @vite-ignore */ TOOLPATH_URL),
};
export function setViewerHooks(next) {
  hooks = { ...hooks, ...next };
  clearPathsFile();
}

/* The hooks now, for the status card's stage: the same viewer and toolpath modules and the same fetch. */
export function viewerHooks() {
  return hooks;
}

const TEXTS = {
  model: { expired: "Модель устарела, открой её снова.", bad: "Не удалось прочитать модель.", lost: "Телефон выгрузил 3D, открой модель снова." },
  paths: { expired: "Траектории устарели, открой их снова.", bad: "Не удалось прочитать траектории.", lost: "Телефон выгрузил 3D, открой траектории снова." },
};

/* request(action, values) -> answer (never rejects), file(key) -> Promise<url>, release(key), changed() after any
 * change the screen shows, makeCanvas() -> a canvas the viewer draws on, nextFrame(fn) for the slider. */
export function createViewer({ request, file, release = () => {}, changed = () => {}, makeCanvas, nextFrame }) {
  const frame = nextFrame || ((fn) => (globalThis.requestAnimationFrame || ((f) => setTimeout(f, 0)))(fn));
  const canvas = makeCanvas || (() => globalThis.document.createElement("canvas"));
  let o = null;

  function drop() {
    o?.handle?.destroy?.();
    if (o?.key) release(o.key);
  }

  const base = { key: null, handle: null, canvas: null, plates: [], error: null, touched: false, full: false, size: null };

  /* A model's preview ("model" asks the router to put it). modelFiles: the state's, so the file the state names
   * now (the last opening's) is not taken for this one. */
  async function openModel(id, name, hasPng = false, modelFiles = {}) {
    drop();
    o = { ...base, id, name, hasPng, mode: "model", stale: modelFiles[id]?.key || null, plate: 0 };
    changed();
    const mine = o;
    const answer = await request("model", { id });
    if (o !== mine || !answer?.error) return;
    mine.error = answer.error;
    changed();
  }

  /* A sliced job's toolpaths, on the plate the owner looks at. */
  async function openPaths(job, modelFiles = {}) {
    const plate = o?.plate || job.plates[0]?.index || 1;
    drop();
    const id = `tp:${job.id}`;
    o = { ...base, id, job, version: job.toolpath, name: job.name, mode: "paths", stale: modelFiles[id]?.key || null,
      plate, upTo: null, ghost: true, hidden: new Set(), frame: 0 };
    changed();
    const mine = o;
    const answer = await request("toolpath", { job_id: String(job.id) });
    if (o !== mine || !answer?.error) return;
    mine.error = answer.error;
    changed();
  }

  function close() {
    drop();
    o = null;
    changed();
  }

  /* Loads the open file once the state names it, and mounts the viewer on its canvas. bed: the printer's [x, y]. */
  function sync(modelFiles = {}, bed = null) {
    if (!o) return;
    const f = modelFiles[o.id];
    if (!f || f.key === o.key || f.key === o.stale) return;
    o.key = f.key;
    const target = o.canvas = canvas();  // this load's own canvas: a newer load gets a new one
    changed();
    const mine = o;
    const key = f.key;
    const paths = mine.mode === "paths";
    (async () => {
      try {
        const url = await file(f.key);
        // toolpaths through the parse cache the stage shares: the running job's file is read once
        const [buffer, viewer, loaded] = await Promise.all([paths ? null : hooks.bytes(url), hooks.module(),
          paths ? loadPathsFile(key, url, hooks) : null]);
        const model = paths ? { groups: [], plates: [] } : viewer.parse(buffer);
        const { tp, read } = loaded || {};
        if (o !== mine || mine.key !== key) return;  // closed, or a newer file of the same model is loading
        mine.handle?.destroy?.();
        if (paths) {
          // a kit lists all its plates, the ones the file left out too (they say so, never show another)
          const listed = (mine.job?.plates || []).map((p) => p.index).filter((n) => n != null);
          const all = [...new Set([...listed, ...read.plates.map((p) => p.index)])].sort((a, b) => a - b);
          Object.assign(mine, { tp, file: read, plates: all });
          if (!mine.plates.includes(mine.plate)) mine.plate = mine.plates[0];
          if (mine.plate == null) throw new Error("empty");
        } else {
          mine.plates = model.plates || [];
          mine.plate = mine.plates[0] || 0;  // a kit opens on its first plate (design 8.1)
        }
        mine.error = null;
        mine.handle = viewer.mount(target, model, { bed: bed || [256, 256], plate: paths ? 0 : mine.plate, inline: !mine.full,
          onTouch: () => {
            if (mine.touched) return;
            mine.touched = true;
            changed();
          },
          onLost: () => {
            if (o !== mine) return;
            mine.error = TEXTS[mine.mode].lost;
            changed();
          } });
        mine.size = mine.handle.size?.() || null;
        if (paths) drawLines(mine);
        changed();
      } catch (error) {
        if (o !== mine || mine.key !== key) return;
        mine.error = error?.message === "expired" ? TEXTS[mine.mode].expired : TEXTS[mine.mode].bad;
        changed();
      }
    })();
  }

  /* A re-slice while the toolpaths are open: back to the model (or nothing), never the old paths. job: the
   * detail's job now. */
  function follow(job, modelFiles = {}) {
    if (o?.mode !== "paths") return;
    if (job?.toolpath && job.status === "sliced" && job.toolpath === o.version) return;
    if (job?.model_id) openModel(job.model_id, job.name, false, modelFiles);
    else close();
  }

  function drawLines(x) {
    const plate = x.file?.plates.find((p) => p.index === x.plate);
    if (!plate) {  // a kit plate the agent left out: none of another plate's lines stay
      x.upTo = null;
      x.handle?.setLines?.(null);
      return;
    }
    if (x.upTo == null) x.upTo = plate.layers.length - 1;
    x.handle?.setLines?.(x.tp.lines(plate, { upTo: x.upTo, ghost: x.ghost, hidden: x.hidden }));
    x.size = x.handle?.size?.() || x.size;
  }

  function pickPlate(n) {
    if (!o) return;
    o.plate = n;
    if (o.mode === "paths") {
      o.upTo = null;
      drawLines(o);
    } else {
      o.handle?.setPlate?.(n);
      o.size = o.handle?.size?.() || o.size;
    }
    changed();
  }

  function fullScreen(on) {
    if (!o) return;
    o.full = on;
    o.handle?.setInline?.(!on);
    changed();
  }

  /* The slider: the label follows at once, the lines are rebuilt once per frame with the last value. */
  function setUpTo(n) {
    if (!o || o.mode !== "paths") return;
    const mine = o;
    mine.upTo = n;
    changed();
    if (!mine.frame) {
      mine.frame = frame(() => {
        mine.frame = 0;
        if (o === mine) drawLines(mine);
      }) || 1;
    }
  }

  function toggleGhost() {
    if (o?.mode !== "paths") return;
    o.ghost = !o.ghost;
    drawLines(o);
    changed();
  }

  function flip(names) {
    if (o?.mode !== "paths") return;
    for (const n of names) if (o.hidden.has(n)) o.hidden.delete(n); else o.hidden.add(n);
    drawLines(o);
    changed();
  }

  return { get: () => o, openModel, openPaths, close, sync, follow, pickPlate, fullScreen, setUpTo, toggleGhost, flip,
    reset: () => o?.handle?.reset?.() };
}

/* The layer's number in the G-code, of the plate's last one: a thinned file skips layers, keeps the top one. */
export function layerText(o) {
  const layers = o.file.plates.find((p) => p.index === o.plate)?.layers || [];
  const z = layers[o.upTo]?.z ?? 0;
  return `слой ${layers[o.upTo]?.number ?? o.upTo + 1} из ${layers.at(-1)?.number ?? layers.length} · ${String(Math.round(z * 100) / 100).replace(".", ",")}${NB}мм`;
}

/* How many layers the slider runs over for the plate shown. */
export function layerCount(o) {
  return o.file?.plates.find((p) => p.index === o.plate)?.layers.length || 1;
}

/* A kit plate missing from the toolpaths: slice-agent leaves out a plate whose G-code is over its cap. */
export function skippedPlate(o) {
  if (!o?.file || o.error || o.file.plates.some((p) => p.index === o.plate)) return null;
  return `Траектории стола ${o.plate} не построены: его G-code слишком большой.`;
}

/* The model's size, X × Y × Z mm. */
export function sizeText(o) {
  return o?.size ? o.size.map((x) => Math.round(x)).join(`${NB}×${NB}`) + `${NB}мм` : null;
}
