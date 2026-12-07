/* The slots and the AMS drying of «Принтер» (pure, ported from spools.js, design 2026-11-28 sections 16 and 17):
 * what a tapped slot offers, the picker's spools, a dryer's card. The tests check this. */
import { NB } from "../format.js";

export const IDLE = ["IDLE", "FINISH", "FAILED"];  // the service's own, when the snapshot does not say
const HEX = /^#[0-9a-fA-F]{6}$/;

/* The spool badges (print tab v2, step 3), as «Склад» labels them. Unknown keys are left out. */
const BADGES = [["low", "мало"], ["dry_due", "пора сушить"], ["no_calibration", "нет калибровки"], ["no_line", "без линейки"]];
const ACTION_BADGES = ["low", "dry_due"];  // buy or dry: the tile's «!». No calibration or no line stay words only

export function badgeLabels(badges) {
  return Array.isArray(badges) ? BADGES.filter(([key]) => badges.includes(key)).map(([, label]) => label) : [];
}

export function needsAction(badges) {
  return Array.isArray(badges) && ACTION_BADGES.some((key) => badges.includes(key));
}

const fromSlot = (n) => (n === 0 ? "с внешней катушки" : `из слота ${n}`);
const placesOf = (s) => (Array.isArray(s.slots) ? s.slots : s.slot == null ? [] : [s.slot]);
const g = (x) => `${Math.round(Number(x) || 0)}`;

/* Spools to put into a slot: free ones first, the material the printer reports there first among them, then spools
 * from other slots, newest first. The spool already in this slot and retired ones are left out. inv: `view spools`. */
export function pickerView(inv, slot) {
  const type = (slot?.trayType || "").toUpperCase();
  const rows = (inv?.spools || []).filter((s) => s.active !== false && s.id !== slot?.spoolId).map((s) => {
    const places = placesOf(s);
    return {
      id: s.id, number: `№${s.id}`, brand: s.brand || "", color: HEX.test(s.color_hex || "") ? s.color_hex : null,
      title: [s.label || s.material, s.color_name].filter(Boolean).join(" "), left: `${g(s.remaining_g)} из ${g(s.net_g)}${NB}г`,
      from: places.length ? places.map(fromSlot).join(" и ") : null,
      rank: places.length ? 2 : type && (s.material || "").toUpperCase() === type ? 0 : 1,
    };
  });
  return rows.sort((a, b) => a.rank - b.rank || b.id - a.id);
}

/* What the picker shows for its load: {data, error} from `view spools`, asked each time it opens. */
export function pickerState(stock, slot) {
  if (stock.error) return { kind: "error", error: stock.error };
  if (!stock.data) return { kind: "loading" };
  const rows = pickerView(stock.data, slot);
  return rows.length ? { kind: "rows", rows } : { kind: "empty" };
}

/* What a tapped slot offers (design 16.5, 16.5a). */
export function slotView(slot, gcode, idleStates = IDLE) {
  const idle = idleStates.includes(gcode);
  if (slot.inUse) return { question: null, note: "Слот печатает сейчас", actions: [] };
  const actions = [];
  let question = null;
  if (slot.ask) {
    question = slot.spoolId != null ? `Вставили катушку. Это №${slot.spoolId} ${slot.spoolTitle}?` : "Вставили катушку. Какая это?";
    if (slot.spoolId != null) actions.push("same");
  }
  actions.push("put");
  if (slot.spoolId != null || slot.ask) actions.push("empty");
  if (slot.differs && idle && slot.spoolId != null) actions.push("send");
  const note = slot.differs && slot.spoolId != null
    ? (idle ? "Принтер не знает, что здесь" : "«Отправить на принтер» появится после печати") : null;
  return { question, note, actions };
}

/* The first catalogue tip of a put's answer (in data: the chat host passes only text, error and data). */
export function tipOf(answer) {
  const tips = answer?.data?.tips;
  return Array.isArray(tips) ? tips.find((t) => typeof t === "string" && t) || null : null;
}

/* The tips shown under slots: slot number -> {id, tip}, kept while that spool stays in that slot. */
export function keptTips(tips, slots) {
  const out = new Map();
  for (const [number, entry] of tips) {
    if (slots.some((s) => s.number === number && s.spoolId === entry.id)) out.set(number, entry);
  }
  return out;
}

/* ---- AMS drying (design 17.5) ----------------------------------------------------------------- */

function hoursLeft(m) {
  const total = Math.max(0, Math.round(Number(m) || 0));
  return total >= 60 ? `${Math.floor(total / 60)}${NB}ч ${total % 60}${NB}мин` : `${total}${NB}мин`;
}

const DRY_WORDS = { checking: "Проверяет", drying: "Сушит", cooling: "Остывает", stopping: "Останавливается",
  error: "Ошибка сушки", runaway: "Ошибка сушки: перегрев", off: "Не сушит", unknown: "Нет данных" };

/* One AMS unit's dryer as the card shows it, and what it offers. link: the printer's, as the snapshot says. */
export function dryView(a, gcode, idleStates = IDLE, link = null) {
  if (a.starting) return { word: "Запускаю сушку…", line: null, note: null, actions: [] };
  const active = ["checking", "drying", "cooling", "stopping", "error", "runaway"].includes(a.status) || a.minutes_left > 0;
  if (active) {
    const line = [a.filament, a.temp ? `${a.temp}${NB}°C` : null, a.minutes_left > 0 ? `ещё ${hoursLeft(a.minutes_left)}` : null]
      .filter(Boolean).join(" · ") || null;
    return { word: DRY_WORDS[a.status] || "Сушит", line, note: null, actions: a.status === "stopping" ? [] : ["stop"] };
  }
  const base = { word: DRY_WORDS.off, line: null };
  if (link && link !== "connected") return { ...base, note: "Принтер не на связи", actions: [] };
  if (gcode === "UNKNOWN") return { ...base, note: "Нет данных от принтера", actions: [] };
  if (!idleStates.includes(gcode)) return { ...base, note: "Во время печати сушка недоступна", actions: [] };
  if (a.why) return { ...base, note: a.why, actions: [] };
  return { ...base, note: a.ignored || null, actions: ["open"] };
}

/* − / + on the panel: 5 °C or 1 h, within the printer's range. */
export function stepDry(pick, key, by, range) {
  const [low, high] = key === "temp" ? [range.temp_min, range.temp_max] : [1, range.hours_max];
  return { ...pick, [key]: Math.min(high, Math.max(low, pick[key] + by)) };
}

/* «Начать сушку»'s values: the router takes strings. */
export function dryValues(unit, pick) {
  return { unit: String(unit), temp: String(pick.temp), hours: String(pick.hours) };
}

/* ---- the visual step: spool circles and the slot sheet (plan 2026-12-03-print-tab-visual) ------------- */

const SLOTS_PER_UNIT = 4;

/* printerView's slots as AMS cards of four (slot 1 to 4 unit 1, …) and the external holder apart. */
export function amsGroups(slots) {
  const units = new Map();
  let external = null;
  for (const s of slots || []) {
    if (s.number === 0) { external = s; continue; }
    const unit = Math.ceil(s.number / SLOTS_PER_UNIT);
    if (!units.has(unit)) units.set(unit, { unit, label: `AMS ${unit}`, slots: [] });
    units.get(unit).slots.push(s);
  }
  return { units: [...units.values()].sort((a, b) => a.unit - b.unit), external };
}

/* What is left of the spool, 0..1, null when its net weight is unknown. */
export function spoolFill(slot) {
  const net = Number(slot?.net);
  if (slot?.remaining == null || slot?.net == null || !(net > 0)) return null;
  return Math.max(0, Math.min(1, Number(slot.remaining) / net));
}

/* The radius of the remaining disc in the 56 px spool (hub 9, rim 26): full when the fill is unknown. */
export function spoolRadius(fill) {
  return fill == null ? 26 : 9 + 17 * fill;
}

const temps = (v) => (Array.isArray(v) ? v.filter((x) => x != null) : v != null ? [v] : []);

/* The slot sheet's info boxes from the spool's card (`view spool`): the nozzle temperature the preset prints
 * with (else the line's), the last drying. A box without a value is left out. */
export function sheetInfo(card) {
  if (!card || typeof card !== "object") return [];
  const row = (card.print_as?.rows || []).find((r) => r.key === "nozzle_temperature");
  const lineValues = card.line ? (card.line.verified ? card.line.values : card.line.reference) || {} : {};
  const nozzle = temps(row?.value).length ? temps(row.value) : temps(lineValues.nozzle_c);
  const dried = /^\d{4}-(\d{2})-(\d{2})/.exec(card.spool?.last_dried_on || "");
  return [
    nozzle.length ? { label: "Сопло", value: `${nozzle.join("–")}°C` } : null,
    dried ? { label: "Последняя сушка", value: `${dried[2]}.${dried[1]}` } : null,
  ].filter(Boolean);
}
