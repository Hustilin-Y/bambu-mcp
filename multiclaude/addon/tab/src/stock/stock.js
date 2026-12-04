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
/* The rows to show: the active spools, or with retired only the retired ones (their own list). */
export function filterSpools(spools, query = "", material = "", { retired = false, sort = "ams" } = {}) {
  const words = String(query || "").trim().toLowerCase().replace(/^№/, "");
  return sortSpools((spools || []).map(spoolRow)
    .filter((r) => r.active !== retired && (!material || r.label === material)
      && (!words || String(r.id) === words || [r.brand, r.colorName, r.label, r.title].some((t) => t.toLowerCase().includes(words)))), sort);
}

/* The list's orders (owner, 2026-12-04): AMS first is today's order and the default. Ties newest first. */
export const SORTS = [["ams", "Сначала в AMS"], ["number", "По номеру"], ["left", "По остатку"], ["material", "По материалу"]];
export const SORT_KEY = "bambu-tab.stock.sort";
const BY = {
  ams: (a, b) => (place(a) == null) - (place(b) == null) || (place(a) ?? 0) - (place(b) ?? 0),
  number: (a, b) => a.id - b.id,
  left: (a, b) => (Number(a.raw.remaining_g) || 0) - (Number(b.raw.remaining_g) || 0),
  material: (a, b) => a.label.localeCompare(b.label, "ru"),
};

/* A row's place for «Сначала в AMS»: its first AMS slot, the external holder after every slot, null on the shelf. */
const EXTERNAL_LAST = 1000;
function place(row) {
  const places = placesOf(row.raw || {}).map((n) => (n === 0 ? EXTERNAL_LAST : n));
  return places.length ? Math.min(...places) : null;
}

/* Rows (spoolRow) in a sort's order, as a new array. */
export function sortSpools(rows, sort) {
  const by = BY[pickSort(sort)];
  return [...(rows || [])].sort((a, b) => by(a, b) || b.id - a.id);
}

/* A stored sort's key, "ams" for anything unknown. */
export function pickSort(stored) {
  return SORTS.some(([key]) => key === stored) ? stored : "ams";
}

/* The owner's sort survives a closed tab (as the segment). Missing or broken storage is no error. */
export function loadSort(storage = globalThis.localStorage) {
  try {
    return pickSort(storage?.getItem(SORT_KEY));
  } catch {
    return "ams";
  }
}

export function saveSort(key, storage = globalThis.localStorage) {
  try {
    storage?.setItem(SORT_KEY, pickSort(key));
  } catch {
    // a private window or a full storage: the sort lasts for this page only
  }
}

/* «Слот 2», «Внешняя»: every place the spool is in, the external one last. */
export function placePills(s) {
  return placesOf(s || {}).slice().sort((a, b) => (a === 0) - (b === 0) || a - b).map((n) => (n === 0 ? "Внешняя" : `Слот ${n}`));
}

/* In the AMS or on the external holder: the list's accent border. */
export function inAms(s) {
  return placesOf(s || {}).length > 0;
}

/* What the slots' spool circle draws (Spool.jsx): the colour, the grams left and the net weight. */
export function spoolDisc(s) {
  return { color: HEX.test(s?.color_hex || "") ? s.color_hex : null, remaining: s?.remaining_g ?? null, net: s?.net_g ?? null };
}

const money = (x) => (Number.isInteger(Number(x)) ? `${Number(x)}` : Number(x).toFixed(2).replace(".", ","));

/* The card's header (owner, 2026-12-04): «Катушка №N», the title and brand, the places, and the tiles
 * «Осталось, г», «Цена, ₴», «Куплена» that have a value. card: the card's spool once read, else null. */
export function headOf(spool, card, symbol = "") {
  const s = card || spool || {};
  const name = [s.label || s.material, s.color_name].filter(Boolean).join(" ");
  const tiles = [];
  if (s.remaining_g != null) tiles.push(["Осталось, г", g(s.remaining_g)]);
  if (s.price != null) tiles.push([`Цена${symbol ? `, ${symbol}` : ""}`, money(s.price)]);
  if (s.bought_on) tiles.push(["Куплена", day(s.bought_on)]);
  return { title: `Катушка №${s.id}`, subtitle: [name, s.brand].filter(Boolean).join(" · "), pills: placePills(s), tiles };
}

export const CARD_TABS = [["overview", "Обзор"], ["print", "Печать"], ["weighings", "Взвешивания"], ["data", "Данные"]];

/* The line's name for «Данные», as the picker titles it: «без линейки», a line gone from the catalogue. */
export function lineTitle(card) {
  const id = card?.spool?.line_id;
  if (!id) return "без линейки";
  if (!card.line) return `линейка ${id} не найдена`;
  return [card.line.brand, card.line.name].filter(Boolean).join(" ") || id;
}

/* «Данные»: the edit form's labels as a read view. A row without a value is left out, «Линейка» always. */
export function dataRows(s, line) {
  const low = s?.low_stock_g != null ? g(s.low_stock_g)
    : s?.low_stock_default != null ? `по умолчанию ${g(s.low_stock_default)}` : "";
  return [["Линейка", line], ["Тип катушки", s?.spool_kind], ["Партия", s?.batch], ["Цвет в базе", s?.colour_slug],
    ["Продавец", s?.seller], ["Куплена", s?.bought_on ? day(s.bought_on) : ""], ["Порог «мало», г", low],
    ["Вес нетто, г", s?.net_g != null ? g(s.net_g) : ""]]
    .filter(([label, v]) => label === "Линейка" || (v != null && String(v) !== ""));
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

/* The line under «Взвесить» from the weigh action's answer: the grams left (the card's spool in data.spool,
 * else the weigh result's), and the drift note when the service warns. null for an answer without a weighing
 * (an error). The result rides in data.weigh: the chat host passes only text, error and data to the page. */
export function weighNote(answer) {
  const w = answer?.data?.weigh;
  if (!w) return null;
  const spool = cardSpool(answer.data.spool) || w.spool || {};
  const left = `Осталось ${g(spool.remaining_g)}${NB}г`;
  return { line: w.warn && w.note ? `${left}. ${w.note}` : left, warn: Boolean(w.warn) };
}

/* The spool as the service books it after a weighing (the card's spool over the weigh result's), null
 * without one. The card's draft takes its grams and diffs against it, so «Сохранить» sends no stale grams. */
export function weighedSpool(answer, spool) {
  const w = answer?.data?.weigh;
  return w ? { ...spool, ...(w.spool || {}), ...(cardSpool(answer.data.spool) || {}) } : null;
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

/* -- Step 3: the knowledge base blocks of the card (design 2026-12-01, KB items 1-4) ------------------------- */

/* The spool of a card (GET /v1/spools/{id}, a write's data.spool), null for anything else: a failed card read
 * leaves data.spool null. */
export function cardSpool(card) {
  return card && typeof card === "object" && card.spool && typeof card.spool === "object" ? card.spool : null;
}

const BADGES = { low: "мало", dry_due: "пора сушить", no_calibration: "нет калибровки", no_line: "без линейки" };
const ORDER = Object.keys(BADGES);

/* "2026-11-20" as "20.11.2026", anything else as is. */
const day = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  return m ? `${m[3]}.${m[2]}.${m[1]}` : String(iso || "");
};

/* The badges in the service's order as {key, label}, «пора сушить» with the last drying date when known.
 * Unknown keys (a newer service) are left out. */
export function badgeItems(badges, lastDriedOn = null) {
  if (!Array.isArray(badges)) return [];
  return ORDER.filter((key) => badges.includes(key)).map((key) => ({
    key, label: key === "dry_due" && lastDriedOn ? `${BADGES[key]}, сушили ${day(lastDriedOn)}` : BADGES[key] }));
}

/* The badges' labels: «мало», «пора сушить», «нет калибровки», «без линейки». */
export function badgeLabels(badges, lastDriedOn = null) {
  return badgeItems(badges, lastDriedOn).map((b) => b.label);
}

const CALIBRATED = new Set(["line", "colour", "batch", "spool"]);
const UNIT = (key) => (/temp|temperature/.test(key) ? " °C" : key === "filament_retraction_length" ? " мм"
  : key === "filament_max_volumetric_speed" ? " мм³/с" : "");
const valueText = (key, value) => {
  if (value === null || value === undefined || value === "") return "";
  const text = Array.isArray(value) ? value.join(", ") : String(value);
  return text ? `${text}${UNIT(key)}` : "";
};
export const MANUAL = "ручной пресет, без калибровки из базы";
export const NO_CALIBRATION = "калибровок нет: значения из каталога и базового пресета";

/* «Печатать будет так»: the preset name, a lead line for a hand-set preset, the rows with value and source (a
 * row without a value shows only its source, "базовый пресет …"), the service's notes. A linked spool with no
 * calibrated row and no note of the service's says so itself. */
export function printAsRows(card) {
  const p = card?.print_as;
  if (!p || typeof p !== "object") return { preset: null, lead: null, rows: [], notes: [] };
  const rows = (Array.isArray(p.rows) ? p.rows : []).map((r) => ({
    key: r.key, label: r.label || r.key, value: valueText(r.key, r.value), source: r.source || "",
    calibrated: CALIBRATED.has(r.layer),
  }));
  const notes = (Array.isArray(p.notes) ? p.notes : []).filter((n) => typeof n === "string" && n);
  if (!p.manual && rows.length && !notes.length && !rows.some((r) => r.calibrated)) notes.push(NO_CALIBRATION);
  return { preset: p.preset || null, lead: p.manual ? MANUAL : null, rows, notes };
}

/* The «Линейка» picker's choices: every word of the query in the brand, name, material, tags or id. */
export function lineSearch(lines, query = "") {
  const words = String(query || "").toLowerCase().split(/\s+/).filter(Boolean);
  return (Array.isArray(lines) ? lines : []).map((l) => ({
    ...l, title: `${[l.brand, l.name].filter(Boolean).join(" ")}${l.local ? " (своя)" : ""}`,
    hay: [l.brand, l.name, l.material, l.id, ...(l.tags || [])].join(" ").toLowerCase(),
  })).filter((l) => words.every((w) => l.hay.includes(w)));
}

const HYGRO = { low: "низкая", medium: "средняя", high: "высокая" };
const range = (v, unit) => (Array.isArray(v) ? `${v.filter((x) => x != null).join("–")}${unit}` : v != null ? `${v}${unit}` : "");
const LINK = /^https?:\/\/\S+$/i;

/* The line summary: maker values (verified ones, else the unverified reference marked as such), drying,
 * hygroscopic level, tips and sources (http(s) ones as links). */
export function lineSummary(line) {
  if (!line || typeof line !== "object") return null;
  const values = line.verified ? line.values || {} : line.reference || {};
  const facts = [["сопло", range(values.nozzle_c, " °C")], ["стол", range(values.bed_c, " °C")],
    ["плотность", values.density != null ? `${values.density} г/см³` : ""]].filter(([, v]) => v);
  const more = [];
  if (line.drying?.c != null) more.push(["сушка", `${line.drying.c} °C${line.drying.h != null ? `, ${line.drying.h} ч` : ""}`]);
  if (line.hygroscopic) more.push(["гигроскопичность", HYGRO[line.hygroscopic] || line.hygroscopic]);
  return {
    title: [line.brand, line.name].filter(Boolean).join(" ") || line.id,
    unverified: line.verified ? null : "не проверено",
    reference: !line.verified && facts.length ? line.reference_label || "справка, не применяется" : null,
    facts, more,
    tips: (line.tips || []).filter((t) => typeof t === "string" && t),
    sources: (line.sources || []).filter((t) => typeof t === "string" && t)
      .map((text) => ({ href: LINK.test(text) ? text : null, text })),
  };
}

/* The kinds a line sells, with their tare. */
export function kindChoices(line) {
  return (line?.spools || []).map((k) => ({ value: k.kind, label: k.tare_g != null ? `${k.kind}, тара ${g(k.tare_g)}${NB}г` : k.kind }));
}

const TARE_SOURCES = { measured: "взвешена", catalogue: "из линейки" };

/* The spool's tare with where it comes from. */
export function tareLine(spool) {
  if (spool?.tare_g == null) return "Тары нет";
  const source = TARE_SOURCES[spool.tare_source] || spool.tare_source;
  return `Тара ${g(spool.tare_g)}${NB}г${source ? `, ${source}` : ""}`;
}

/* The last weighings (newest first, as the service sends): date, grams left, the drift signed. */
export function weighingRows(weighings) {
  return (Array.isArray(weighings) ? weighings : []).map((w) => {
    const drift = Number(w.drift_g);
    return { at: w.at, date: day(w.date || w.at), left: `${g(w.remaining_g)}${NB}г`,
      drift: w.drift_g == null || !Number.isFinite(drift) ? "" : `${drift < 0 ? "−" : "+"}${g(Math.abs(drift))}${NB}г` };
  });
}

export const KB_FIELDS = ["line_id", "spool_kind", "batch", "colour_slug", "seller", "bought_on", "low_stock_g"];

/* The knowledge-base part of a card's form, from the card's spool. */
export function kbDraftOf(s) {
  return Object.fromEntries(KB_FIELDS.map((k) => [k, s?.[k] == null ? "" : String(s[k])]));
}

/* What the knowledge-base part of an edit sends: changed fields as strings, emptied ones in "clear" as a comma
 * list (the chat host passes strings only, the router splits it). Unlinking clears the kind with it. */
export function kbChanges(kb, s) {
  if (!kb) return {};
  const was = kbDraftOf(s);
  const out = {};
  const clear = [];
  for (const key of KB_FIELDS) {
    const now = String(kb[key] ?? "").trim();
    if (now === was[key]) continue;
    if (now) out[key] = now;
    else clear.push(key);
  }
  if (clear.includes("line_id")) {
    delete out.spool_kind;
    clear.splice(0, clear.length, ...clear.filter((k) => k !== "spool_kind"));
  }
  if (clear.length) out.clear = clear.join(",");
  return out;
}
