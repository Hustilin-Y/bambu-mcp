/* The detail of a job (from «Принтер») or a model (from «Модели») without the DOM (ported from legacy-print.js,
 * design 2026-11-28 sections 14.6, 14.7 and 15.5). The tests check this. */
import { clock, grams, minutes, money } from "../format.js";

const SOURCES = { server: "сервер", pc: "с ПК", job: "задание" };

/* The 3D catalog as the router last listed it (pushed until «Модели» is ported), each with where it comes from and
 * what it takes to print it: a job at once, a build on the PC first, or the assistant. null: not asked yet. */
export function modelsOf(models, tasks = {}) {
  if (!Array.isArray(models)) return null;
  return models.map((m) => ({
    ...m,
    badge: m.source === "pc" && m.synced_at ? `с ПК, синхронизировано ${clock(m.synced_at)}` : SOURCES[m.source] || m.source,
    next: m.source === "job" ? null : m.printable ? "job" : m.source === "pc" ? "build" : "assistant",
    task: tasks[m.id] || null,
  }));
}

/* The job a detail shows: the job itself, or for a model its newest job, so a model opened from «Модели» looks the
 * same as its job opened from «Принтер». detail: {kind: "job" | "model", id}. jobs: printerView's. */
export function detailJob(jobs, detail) {
  if (detail?.kind === "job") return jobs.find((j) => j.id === detail.id) || null;
  if (detail?.kind === "model") return jobs.filter((j) => j.model_id === detail.id).sort((a, b) => b.id - a.id)[0] || null;
  return null;
}

/* The job's plates print from the detail: sliced (or a variant chosen) while the service answers. */
export function canPrint(j, v) {
  return ["sliced", "chosen"].includes(j.status) && v.buttons.length > 0 && !v.down;
}

/* A plate row's numbers. */
export function plateNumbers(p, symbol) {
  return [minutes(p.minutes), grams(p.grams), money(p.cost, symbol)].filter(Boolean).join(" · ");
}

/* The print bar's plate: the one the viewer shows when the job has it, else the first. */
export function barPlate(j, shownPlate) {
  return shownPlate && j.plates.some((p) => p.index === shownPlate) ? shownPlate : j.plates[0].index;
}

/* Slot and goal: shown is the stored value under the owner's picks, sent is only what the owner changed in the tab,
 * so a stored goal never comes back as a new one (that would drop the evaluation's winner, design 14.6). */
export function flowValues(j, touched = {}) {
  const stored = { slot: j.slot == null ? "" : String(j.slot), goal: j.goal || "" };
  return {
    shown: { ...stored, ...touched },
    sent: { job_id: String(j.id), slot: touched.slot ?? "", goal: touched.goal ?? "" },
  };
}

/* An evaluation's variant line. */
export function variantLine(x, symbol) {
  if (!x.ok) return `${x.n}. не нарезался`;
  return [`${x.n}.`, minutes(x.minutes), grams(x.grams), money(x.cost, symbol), x.chosen ? "✓" : ""].filter(Boolean).join(" · ");
}

/* The viewer's plate choices: «Все» and each plate for a model, the plates alone for toolpaths, none for one plate. */
export function plateChoices(plates, paths) {
  if (plates.length <= 1) return [];
  return paths ? plates : [0, ...plates];
}

/* A finished build makes its model printable: the catalog is asked again once per build (key: model and start). */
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
