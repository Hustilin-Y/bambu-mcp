/* Numbers and times as the tab writes them (pure, from legacy-print.js): Russian formats, a no-break space
 * between a number and its unit, an empty string for a missing value (never "null" on the page). */

export const NB = " ";  // a no-break space between a number and its unit
const MONEY = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
const KOPECKS = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const finite = (x) => x != null && Number.isFinite(Number(x));

export function minutes(m) {
  if (!finite(m)) return "";
  const total = Math.round(Number(m));
  return total >= 60 ? `${Math.floor(total / 60)}${NB}ч ${total % 60}${NB}мин` : `${total}${NB}мин`;
}

export function money(value, symbol) {
  if (!finite(value)) return "";
  const n = Number(value);
  return `${(Number.isInteger(n) ? MONEY : KOPECKS).format(n)}${symbol ? NB + symbol : ""}`;
}

export function grams(value) {
  if (!finite(value)) return "";
  return `${Math.round(Number(value))}${NB}г`;
}

/* Unix seconds as ЧЧ:ММ in the phone's time zone. */
export function clock(seconds) {
  return new Date(seconds * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}

/* Seconds as m:ss (a build's running time). */
export function elapsed(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
