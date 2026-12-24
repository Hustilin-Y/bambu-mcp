/* «Модели» without the DOM (print tab v2 step 5, ported from legacy-print.js): the catalog as the tab reads it
 * through `view models` (never pushed), the grid's search and source filter, and the thumbnail queue. Pure: the
 * tests import it. */
import { clock } from "../format.js";

export const SOURCE_CHIPS = [["all", "Все"], ["server", "Сервер"], ["pc", "ПК"]];
export const SOURCE_WORDS = { server: "сервер", pc: "с ПК", job: "задание" };
const THUMBS_ASKED = 12;  // names in one thumbs request (the router's limit)

/* What a derived preview is (the service's `derived`): `cad.py build` of its folder never makes it printable. */
export const DERIVED_NOTES = {
  piece: "Это кусок модели. Собрать и напечатать можно всю модель, её карточка рядом.",
  assembly: "Это вид сборки, его не печатают.",
  names: "Это список имён, его собирает ассистент.",
  probe: "Это проба, её собирает ассистент.",
};

/* The catalog with where each model comes from and what it takes to print it: a job at once, a build on the PC
 * first, the assistant, or nothing here (a derived preview). tasks: the snapshot's running builds and job creations
 * by model id. null: not read yet. */
export function modelsOf(models, tasks = {}) {
  if (!Array.isArray(models)) return null;
  return models.map((m) => ({
    ...m,
    badge: m.source === "pc" && m.synced_at ? `с ПК, синхронизировано ${clock(m.synced_at)}` : SOURCE_WORDS[m.source] || m.source,
    next: m.source === "job" ? null : m.printable ? "job" : DERIVED_NOTES[m.derived] ? "derived"
      : m.source === "pc" ? "build" : "assistant",
    task: tasks?.[m.id] || null,
  }));
}

/* The grid's models: name or folder holds the typed words (any case), a job's model only under «Все». */
export function filterModels(models, query, source) {
  const words = String(query || "").trim().toLowerCase();
  return (models || []).filter((m) => (source === "all" || m.source === source)
    && (!words || String(m.name || "").toLowerCase().includes(words) || (m.folder || "").toLowerCase().includes(words)));
}

export function emptyText(query, source) {
  return String(query || "").trim() || source !== "all" ? "Ничего не нашлось." : "Моделей нет.";
}

/* The service sends the newest models only: say so when it left some out. */
export function cutNote(shown, total) {
  return typeof total === "number" && total > shown ? `Показаны ${shown} самых новых из ${total}.` : null;
}

/* The thumbs name of a model's picture: server and PC models with a PNG only. */
export function thumbName(m) {
  return m?.has_png && /^[sp]-/.test(m.id) ? `model:${m.id}` : null;
}

/* Thumbnails asked for cards on screen: names wanted in one draw go in as few requests as can be (after it), each
 * name once, never one the state already has. A request that fails or is refused lets its names be asked again, and so
 * does a picture that was there and is gone: the router drops it when the model is built again.
 * request(names) -> {text} | {error} (or a promise of one). */
export function createModelThumbs(request) {
  const asked = new Set();
  const seen = new Set();
  const queue = new Set();
  let flush = null;

  function send(names) {
    names.forEach((name) => asked.add(name));
    const forget = () => names.forEach((name) => asked.delete(name));
    let sent;
    try {
      sent = request(names);
    } catch {
      forget();
      return;
    }
    Promise.resolve(sent).then((answer) => { if (answer?.error) forget(); }, forget);
  }

  /* have: the state's thumbs. */
  function want(names, have = {}) {
    for (const name of asked) {
      if (have?.[name]) seen.add(name);
      else if (seen.delete(name)) asked.delete(name);
    }
    for (const name of names) if (name && !asked.has(name) && !have?.[name]) queue.add(name);
    if (!queue.size || flush) return;
    flush = setTimeout(() => {
      flush = null;
      const all = [...queue].filter((name) => !asked.has(name));
      queue.clear();
      for (let i = 0; i < all.length; i += THUMBS_ASKED) send(all.slice(i, i + THUMBS_ASKED));
    }, 0);
  }

  return { want };
}

/* The catalog for the page's life, shared by «Модели» and the detail. view(name) -> Promise<data> (the shell's
 * api.view: rejects with the router's Russian error). A load keeps the last list on screen, only the newest
 * load's answer counts. changed() once anything moved. */
export function createCatalog({ view, changed = () => {} }) {
  let current = { list: null, total: null, error: null, loading: false };
  let asked = 0;
  let ever = false;
  const set = (next) => {
    current = { ...current, ...next };
    changed();
  };

  async function load() {
    const mine = ++asked;
    set({ loading: true, error: null });
    try {
      const data = await view("models");
      if (mine !== asked) return;
      if (Array.isArray(data?.models)) {
        ever = true;
        set({ list: data.models, total: typeof data.total === "number" ? data.total : null, loading: false });
      } else {
        set({ loading: false });
      }
    } catch (reason) {
      if (mine === asked) set({ error: String(reason?.message || reason), loading: false });
    }
  }

  return { get: () => current, load, loaded: () => ever };
}

/* A finished build makes its model printable: the catalog is read again once per build (key: model and start). */
export function buildsDone(tasks, seen) {
  const fresh = [];
  for (const [id, task] of Object.entries(tasks || {})) {
    const key = `${id}:${task.started_at}`;
    if (task.kind !== "build" || task.state !== "done" || seen.has(key)) continue;
    seen.add(key);
    fresh.push(id);
  }
  return fresh;
}

/* After a push: a build that finished makes its model printable, so a catalog read before is read again, once per
 * build. A build seen before the segment was ever opened is only marked: the segment reads on mount anyway. */
export function catalogAfterPush(state, seenBuilds, catalog) {
  const fresh = buildsDone(state?.snapshot?.tasks, seenBuilds);
  if (!fresh.length || !catalog.loaded()) return false;
  catalog.load();
  return true;
}
