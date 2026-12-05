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

export const CARD_TABS = [["overview", "Обзор"], ["print", "Печать"], ["prices", "Цены"], ["weighings", "Взвешивания"], ["data", "Данные"]];

/* The card's sub-tabs for a spool: «Цены» only when it is linked to a line (prices are kept per line). */
export function cardTabs(spool) {
  return CARD_TABS.filter(([id]) => id !== "prices" || Boolean(spool?.line_id));
}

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

/* -- Shop prices (plan 2026-12-05-prices, Task 7): «Цены» in the card, the list's cheaper badge ----------------- */

export const PRICES_HINT = "Привяжи катушку к линии KB, чтобы следить за ценами";
export const POLL_MS = 5000;  // while a link is being checked, the view is read again this often
export const POLL_MAX = 6;  // and at most this many times after the last press: no endless polling
const STALE_MS = 2 * 24 * 3600 * 1000;
const DAY_MS = 24 * 3600 * 1000;
const DAYS_AS_DATE = 30;  // older checks show their date
const PRICE_MAX = 100000;
const NET_G_MAX = 10000;
const DECIMAL = /^\d+([.,]\d{1,2})?$/;  // «640», «640,5», «640.50»: no exponent, no hex, one separator

const currencyName = (code) => (!code || code === "UAH" ? "грн" : code);

/* «659 грн», «640,50 грн», «12,99 EUR», with a unit after the currency («/кг»). null without a price. */
export function priceText(value, currency, unit = "") {
  if (value == null || !Number.isFinite(Number(value))) return null;
  return `${money(value)}${NB}${currencyName(currency)}${unit}`;
}

/* Russian plural: plural(5, ["день", "дня", "дней"]) is «дней». */
function plural(n, [one, few, many]) {
  const ten = n % 10;
  const hundred = n % 100;
  if (ten === 1 && hundred !== 11) return one;
  if (ten >= 2 && ten <= 4 && (hundred < 12 || hundred > 14)) return few;
  return many;
}

const two = (n) => String(n).padStart(2, "0");
const parsed = (iso) => {
  const t = iso ? new Date(iso) : null;
  return t && Number.isFinite(t.getTime()) ? t : null;
};

/* When a check was, in the owner's local time: «сегодня 09:00», «вчера 21:00», «3 дня назад», after a month the
 * date. null for no time. A time a little ahead of the device's clock is today. */
export function ago(iso, now = new Date()) {
  const t = parsed(iso);
  if (!t) return null;
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.max(0, Math.round((midnight(now) - midnight(t)) / DAY_MS));
  const clock = `${two(t.getHours())}:${two(t.getMinutes())}`;
  if (days === 0) return `сегодня ${clock}`;
  if (days === 1) return `вчера ${clock}`;
  if (days <= DAYS_AS_DATE) return `${days} ${plural(days, ["день", "дня", "дней"])} назад`;
  return `${two(t.getDate())}.${two(t.getMonth() + 1)}.${t.getFullYear()}`;
}

/* A price checked more than two days ago is stale. */
export function isStale(iso, now = new Date()) {
  const t = parsed(iso);
  return Boolean(t) && now.getTime() - t.getTime() > STALE_MS;
}

/* The service's short English reasons of a failed check, in Russian. Unknown ones as they come. */
const REASONS = [
  [/^timeout$/, () => "нет ответа"],
  [/^http (\d+)/, (m) => `HTTP ${m[1]}`],
  [/^tls/, () => "сертификат сайта не прошёл проверку"],
  [/^dns/, () => "адрес сайта не найден"],
  [/^address not public/, () => "адрес сайта не публичный"],
  [/^too large$/, () => "страница слишком большая"],
  [/^too many redirects$/, () => "слишком много переадресаций"],
  [/^bad url$/, () => "ссылка не читается"],
  [/^parse failed$/, () => "страницу не удалось разобрать"],
  [/^fetch failed$/, () => "страницу не удалось получить"],
  [/^bad price data$/, () => "цена не подходит"],
];
function reasonText(reason) {
  const text = String(reason || "").trim();
  for (const [re, say] of REASONS) {
    const m = re.exec(text);
    if (m) return say(m);
  }
  return text || "неизвестная";
}

/* A link's state line: {text, kind} with kind ok (green), muted, warn or bad. */
function linkStatus(link) {
  if (link.checking) return { text: "проверяю…", kind: "muted" };
  const last = link.last;
  if (!last) return { text: link.manual ? "введи цену" : "ещё не проверяли", kind: "muted" };
  if (last.status === "blocked") return { text: "блокирует проверку", kind: "warn" };
  if (last.status === "error") return { text: `ошибка: ${reasonText(last.reason)}`, kind: "bad" };
  if (last.status === "no_price") return { text: "цена на странице не найдена", kind: "warn" };
  if (last.in_stock === true) return { text: "в наличии", kind: "ok" };
  if (last.in_stock === false) return { text: "нет в наличии", kind: "muted" };
  return { text: last.status === "manual" ? "цена вручную" : "наличие не указано", kind: "muted" };
}

/* A hotline link's shops, cheapest first (a shop without a price last). */
function offerRows(offers, currency) {
  if (!Array.isArray(offers)) return null;
  const price = (o) => (o.price == null ? Infinity : Number(o.price));
  return [...offers].sort((a, b) => price(a) - price(b)).map((o) => ({
    key: o.url || o.shop, shop: o.shop || o.website || "магазин", price: priceText(o.price, currency || "UAH"),
    value: o.price == null ? null : Number(o.price), shipping: o.shipping || "", url: safeUrl(o.url) }));
}

/* One link of GET /v1/prices as the «Цены» row shows it. bestId: the view's best link. */
export function linkRow(link, now = new Date(), bestId = null) {
  const current = link.current || null;
  const last = link.last || null;
  const currency = link.currency || current?.currency || "UAH";
  const shown = current || last;
  const offers = offerRows(link.offers, currency);  // hotline only: the shops of the newest good check (30 days)
  // The shop count and top price of the current check, else of the last good shops (older than the current window).
  const count = Number(current?.offers) || offers?.length || 0;
  const prices = (offers || []).map((o) => o.value).filter((v) => v != null);
  const high = current ? current.high : prices.length ? Math.max(...prices) : null;
  const trend = link.trend_30d;
  return {
    id: link.id, host: link.host || "", url: safeUrl(link.url), manual: Boolean(link.manual),
    hasPrice: current?.price != null,
    price: priceText(current?.price, currency), perKg: priceText(link.per_kg, currency, "/кг"),
    status: linkStatus(link),
    checked: ago(shown?.checked_at, now),
    stale: Boolean(current) && isStale(current.checked_at, now),
    best: bestId != null && link.id === bestId,
    suspicious: Boolean(link.suspicious),  // under 50 грн/кг: the service never counts it as the best price
    shops: offers && count ? [`${count} ${plural(count, ["магазин", "магазина", "магазинов"])}`,
      high != null ? `до ${priceText(high, currency)}` : null].filter(Boolean).join(", ") : null,
    offers,
    shopsOpen: Boolean(offers?.length),  // only the aggregate came: the count is plain text, nothing to fold out
    offersNote: offers?.length && link.offers_checked_at && (!current || !last || last.status !== "ok")
      ? `магазины по проверке ${ago(link.offers_checked_at, now)}` : null,
    trend: trend && trend.min != null && trend.max != null && trend.min !== trend.max
      ? `за 30 дней ${money(trend.min)}–${priceText(trend.max, currency)}` : null,
    checking: Boolean(link.checking),
    canCheck: !link.manual && !link.checking,
    canSet: Boolean(link.manual) || !last || last.status !== "ok",
  };
}

/* «Цены»: the head tiles («Сейчас от» the best per kg, «Ты платил» the spool's), the rows, whether a check
 * is running. data: GET /v1/prices (null before it comes: the card's numbers), card: the spool's card. */
export function pricesView(data, card, now = new Date()) {
  const prices = card?.prices || {};
  const best = data ? data.best?.per_kg ?? null : prices.best_per_kg ?? null;
  const paid = priceText(prices.paid_per_kg, prices.currency, "/кг");
  const links = Array.isArray(data?.links) ? data.links : [];
  // «дешевле всех» says something only when there is more than one price to compare
  const priced = links.filter((l) => l.current?.price != null).length;
  const bestId = priced >= 2 ? data?.best?.link_id ?? null : null;
  return {
    tiles: [["Сейчас от", priceText(best, "UAH", "/кг") || "нет цены"], ["Ты платил", paid || "нет данных"]],
    note: prices.currency && prices.currency !== "UAH"
      ? `Катушка куплена в ${prices.currency}, цены магазинов в грн, не сравниваются` : null,
    rows: links.map((l) => linkRow(l, now, bestId)),
    checking: links.some((l) => l.checking),
    empty: "Ссылок пока нет. Добавь ссылку на товар в магазине или на hotline.",
  };
}

/* Read the view again: a link is being checked and the budget since the last press is not spent. */
export function shouldPoll(data, polled) {
  return polled < POLL_MAX && Array.isArray(data?.links) && data.links.some((l) => l.checking);
}

/* Polling gave up while a link still says it is being checked: the tab offers «Обновить». */
export function pollStalled(data, polled) {
  return polled >= POLL_MAX && Array.isArray(data?.links) && data.links.some((l) => l.checking);
}

/* The next step of the view's polling after a read: {wait: ms} for one more read, or {wait: null, stalled}.
 * The card runs it in an effect with one timer, cleared on unmount. */
export function pollStep(data, polled) {
  return shouldPoll(data, polled) ? { wait: POLL_MS, stalled: false } : { wait: null, stalled: pollStalled(data, polled) };
}

/* What «Добавить ссылку» sends (strings, as the chat host passes them), or {error}. form: {url, colour, net_g,
 * manual}, colour "" for any colour. */
export function linkValues(form, spool) {
  const url = String(form?.url ?? "").trim();
  if (!url) return { error: "Вставь ссылку на товар." };
  if (!/^https:\/\/\S+$/i.test(url)) return { error: "Нужна ссылка, которая начинается с https://" };
  const out = { url, line_id: String(spool?.line_id || "") };
  if (form.colour) out.colour_slug = String(form.colour);
  const grams = String(form.net_g ?? "").trim();
  if (grams) {
    if (!/^\d+$/.test(grams) || Number(grams) < 1 || Number(grams) > NET_G_MAX) {
      return { error: `Граммы в упаковке: целое число от 1 до ${NET_G_MAX}.` };
    }
    out.net_g = String(Number(grams));
  }
  out.manual = form.manual ? "1" : "0";
  return out;
}

/* What «Ввести цену» sends, or {error}. */
export function priceValues(linkId, text, inStock) {
  const typed = String(text ?? "").trim();
  const value = Number(typed.replace(",", "."));
  if (!DECIMAL.test(typed) || value < 1 || value > PRICE_MAX) {
    return { error: `Цена в гривнах: число от 1 до ${PRICE_MAX}.` };
  }
  return { link_id: String(linkId), price_uah: String(value), in_stock: inStock ? "1" : "0" };
}

/* The list's green badge: «−12 %» when a shop sells the line that much under what the spool cost per kg. */
export function cheaperBadge(spool) {
  const pct = Number(spool?.cheaper_pct);
  return Number.isFinite(pct) && pct > 0 ? `−${Math.round(pct)}${NB}%` : null;
}

/* The badge's accessible name: «дешевле на 12 %». */
export function cheaperLabel(spool) {
  const pct = Number(spool?.cheaper_pct);
  return Number.isFinite(pct) && pct > 0 ? `дешевле на ${Math.round(pct)}${NB}%` : null;
}

/* A shop URL the tab may open: absolute http(s) only, else null (nothing is rendered as a link). */
export function safeUrl(href) {
  if (typeof href !== "string" || !href) return null;
  try {
    const url = new URL(href);
    return url.protocol === "https:" || url.protocol === "http:" ? href : null;
  } catch {
    return null;
  }
}

/* Opens a shop link through Telegram's openLink (a plain link would open inside the WebView). Returns true when
 * Telegram took it: the caller's click then must not follow the link. An unsafe URL is never opened. */
export function openShop(href, webApp = globalThis.Telegram?.WebApp) {
  const url = safeUrl(href);
  if (!url || typeof webApp?.openLink !== "function") return false;
  webApp.openLink(url);
  return true;
}

/* «История калибровок» (tab step 7, read-only): a line's calibrations from `view calibrations`, newest first, each
 * with what it covers, the nozzle, the values and its state for this spool: «действует» (in force and covers it),
 * «другой цвет / партия / катушка» (in force for another one), «заменена <date>» or «выключена» (history). */
const OTHER_SCOPE = { colour: "другой цвет", batch: "другая партия", spool: "другая катушка" };
export const NO_CALIBRATIONS = "Калибровок этой линейки пока нет.";
export const CALIBRATIONS_SHOWN = 5;

export function calibrationCovers(c, spool) {
  if (c.scope === "line") return true;
  if (c.scope === "colour") return Boolean(spool?.colour_slug) && c.scope_key === spool.colour_slug;
  if (c.scope === "batch") return Boolean(spool?.batch) && c.scope_key === spool.batch;
  if (c.scope === "spool") return spool?.id != null && c.scope_key === String(spool.id);
  return false;
}

export function calibrationHistory(data, spool) {
  const list = Array.isArray(data?.calibrations) ? data.calibrations : [];
  return list.filter((c) => c && typeof c === "object").map((c) => {
    const covers = calibrationCovers(c, spool);
    let state;
    if (c.active) state = covers ? { label: "действует", tone: "good" } : { label: OTHER_SCOPE[c.scope] || "не для этой катушки", tone: "" };
    else state = { label: c.replaced_on ? `заменена ${day(c.replaced_on)}` : "выключена", tone: "old" };
    const rows = (Array.isArray(c.rows) ? c.rows : []).map((r) => [r.label || r.key, valueText(r.key, r.value)]);
    return {
      id: c.id, day: day(c.measured_on), test: c.test || "", scope: c.scope_label || c.scope || "",
      nozzle: c.nozzle || "", notes: c.notes || "", rows, state, current: Boolean(c.active && covers),
    };
  });
}
