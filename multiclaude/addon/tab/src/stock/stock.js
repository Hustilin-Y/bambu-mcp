/* «Склад», pure helpers (the tests import them): the list's rows, search and chips, a spool's form draft and
 * what an edit sends, the weighing line. Ported from the legacy spools.js (design 2026-11-28, section 16). */

export const PALETTE = [
  { hex: "#FFFFFF", name: "белый" }, { hex: "#161616", name: "чёрный" }, { hex: "#8E8E8E", name: "серый" },
  { hex: "#C0C0C0", name: "серебристый" }, { hex: "#D32F2F", name: "красный" }, { hex: "#F57C00", name: "оранжевый" },
  { hex: "#FBC02D", name: "жёлтый" }, { hex: "#388E3C", name: "зелёный" }, { hex: "#8BC34A", name: "салатовый" },
  { hex: "#1E4FC8", name: "синий" }, { hex: "#4FC3F7", name: "голубой" }, { hex: "#7B1FA2", name: "фиолетовый" },
  { hex: "#F330F9", name: "розовый" }, { hex: "#6D4C41", name: "коричневый" }, { hex: "#E8D5B0", name: "бежевый" },
  { hex: "#F2F2F2", name: "прозрачный" },
];
const NB = " ";
const HEX = /^#[0-9a-fA-F]{6}$/;
export const NO_TARE = "Нет тары: укажи линейку или взвесь пустую катушку";

const g = (x) => `${Math.round(Number(x) || 0)}`;
/* Every place a spool is in, the external one last; an older service sends only "slot". */
const placesOf = (s) => (Array.isArray(s.slots) ? s.slots : s.slot == null ? [] : [s.slot]);
const fromSlot = (n) => (n === 0 ? "с внешней катушки" : `из слота ${n}`);

/* One list row from a spool entry of GET /v1/spools. */
export function spoolRow(s) {
  const places = placesOf(s);
  return {
    id: s.id, number: `№${s.id}`, label: s.label || s.material || "", brand: s.brand || "", colorName: s.color_name || "",
    color: HEX.test(s.color_hex || "") ? s.color_hex : null, active: s.active !== false,
    title: [s.label || s.material, s.color_name].filter(Boolean).join(" "),
    left: `${g(s.remaining_g)} из ${g(s.net_g)}${NB}г`,
    pct: s.net_g > 0 ? Math.max(0, Math.min(100, Math.round((100 * s.remaining_g) / s.net_g))) : 0,
    slotNumber: s.slot ?? null,
    slot: places.length ? places.map((n) => (n === 0 ? "Внешняя" : `Слот ${n}`)).join(", ") : "на складе",
    raw: s,
  };
}

/* The rows the list shows: search by number, brand, colour or material, the material chip, retired ones only
 * when asked (a write answers with them all). Slotted first by slot, the rest newest first. */
export function filterSpools(spools, query = "", material = "", { retired = false } = {}) {
  const words = String(query || "").trim().toLowerCase().replace(/^№/, "");
  return (spools || []).map(spoolRow)
    .filter((r) => (r.active || retired) && (!material || r.label === material)
      && (!words || String(r.id) === words || [r.brand, r.colorName, r.label, r.title].some((t) => t.toLowerCase().includes(words))))
    .sort((a, b) => (a.slotNumber == null) - (b.slotNumber == null) || (a.slotNumber ?? 0) - (b.slotNumber ?? 0) || b.id - a.id);
}

/* The material chips: the labels of the active spools. */
export function materialChips(spools) {
  return [...new Set((spools || []).map(spoolRow).filter((r) => r.active && r.label).map((r) => r.label))].sort();
}

/* The material a new spool starts on: the newest spool's (most likely the same again), else the first preset. */
export function firstMaterial(inv) {
  const newest = (inv?.spools || []).filter((s) => s.key).sort((a, b) => b.id - a.id)[0];
  return newest?.key || inv?.materials?.[0]?.key || "";
}

/* A new spool's form, prefilled from the newest spool of that material. */
export function newSpoolDefaults(inv, key) {
  const d = (inv?.defaults || {})[key] || {};
  return { material: key || "", brand: d.brand || "", price: d.price != null ? String(d.price) : "",
    net_g: d.net_g != null ? String(Math.round(d.net_g)) : "1000", color_hex: "#FFFFFF", color_name: "белый" };
}

/* An existing spool's form. */
export function draftOf(s) {
  return { material: s.key || "", brand: s.brand || "", color_name: s.color_name || "", color_hex: s.color_hex || "#FFFFFF",
    price: s.price != null ? String(s.price) : "", net_g: s.net_g != null ? String(Math.round(s.net_g)) : "",
    remaining_g: s.remaining_g != null ? String(Math.round(s.remaining_g)) : "" };
}

/* «Полная катушка»: remaining becomes the net weight. */
export function fullSpool(draft) {
  return { ...draft, remaining_g: draft.net_g };
}

/* The fields of the draft that differ from the spool (all of them but remaining for a new one), as strings:
 * the router takes strings and booleans only. An edit's values always carry the id. */
export function changedValues(draft, spool) {
  const now = { brand: draft.brand, material: draft.material, color_name: draft.color_name, color_hex: draft.color_hex,
    price: draft.price, net_g: draft.net_g, remaining_g: draft.remaining_g };
  if (!spool) {
    delete now.remaining_g;
    return Object.fromEntries(Object.entries(now).map(([k, v]) => [k, String(v ?? "")]));
  }
  const was = draftOf(spool);
  const out = { id: String(spool.id) };
  for (const [k, v] of Object.entries(now)) if (v != null && String(v) !== String(was[k] ?? "")) out[k] = String(v);
  return out;
}

/* The weighing field before any weighing: a spool without a tare cannot be weighed, the line says what to do. */
export function weighLine(spool) {
  return spool?.tare_g == null ? { line: NO_TARE, disabled: true } : { line: "", disabled: false };
}

/* The line under «Взвесить» from the weigh action's answer: the grams left, and the drift note when the
 * service warns. null for an answer without a weighing (an error). The result rides in data.weigh: the chat
 * host passes only text, error and data to the page. */
export function weighNote(answer) {
  const w = answer?.data?.weigh;
  if (!w) return null;
  const spool = answer.data.spool || w.spool || {};
  const left = `Осталось ${g(spool.remaining_g)}${NB}г`;
  return { line: w.warn && w.note ? `${left}. ${w.note}` : left, warn: Boolean(w.warn) };
}

/* The spool as the service books it after a weighing (the fresh list's entry over the weigh result's), null
 * without one. The card's draft takes its grams and diffs against it, so «Сохранить» sends no stale grams. */
export function weighedSpool(answer, spool) {
  const w = answer?.data?.weigh;
  return w ? { ...spool, ...(w.spool || {}), ...(answer.data.spool || {}) } : null;
}

/* The scale reading in grams ("890,5" too), null when it is not a positive number. */
export function grossValue(text) {
  const value = Number(String(text ?? "").trim().replace(",", "."));
  return String(text ?? "").trim() && value > 0 ? value : null;
}

/* The second press of «Убрать со склада» names where the spool goes from. */
export function retireQuestion(s) {
  const places = placesOf(s);
  return places.length ? `Убрать №${s.id}? Она уйдёт ${places.map(fromSlot).join(" и ")}` : "Точно убрать?";
}

/* The number of a spool just added, from the router's text. */
export function addedNumber(text) {
  const made = /№(\d+) добавлена/.exec(text || "");
  return made ? Number(made[1]) : null;
}

/* The view's values: all only when retired spools are shown. */
export function viewParams(all) {
  return all ? { all: true } : {};
}
