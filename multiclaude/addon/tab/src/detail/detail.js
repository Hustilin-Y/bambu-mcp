/* The detail of a job (from «Принтер») or a model (from «Модели») without the DOM (ported from legacy-print.js,
 * design 2026-11-28 sections 14.6, 14.7 and 15.5). The tests check this. */
import { grams, minutes, money } from "../format.js";

/* The catalog's helpers live with «Модели» (print tab v2 step 5), re-exported for the detail and its tests. */
export { buildsDone, DERIVED_NOTES, modelsOf } from "../models/models.js";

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
