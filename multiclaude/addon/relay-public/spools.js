/*
 * The Склад page of the Print tab and the slot controls (bambu-mcp design 2026-11-28, section 16).
 * Imported by print.js. Pure view functions first (the tests check them), then the drawing, which
 * gets the host's el, ask and draw. Nothing private here: the inventory comes through the signed
 * feed, every change is an api.request the router checks.
 */

export const PALETTE = [
  { hex: "#FFFFFF", name: "белый" }, { hex: "#161616", name: "чёрный" }, { hex: "#8E8E8E", name: "серый" },
  { hex: "#C0C0C0", name: "серебристый" }, { hex: "#D32F2F", name: "красный" }, { hex: "#F57C00", name: "оранжевый" },
  { hex: "#FBC02D", name: "жёлтый" }, { hex: "#388E3C", name: "зелёный" }, { hex: "#8BC34A", name: "салатовый" },
  { hex: "#1E4FC8", name: "синий" }, { hex: "#4FC3F7", name: "голубой" }, { hex: "#7B1FA2", name: "фиолетовый" },
  { hex: "#F330F9", name: "розовый" }, { hex: "#6D4C41", name: "коричневый" }, { hex: "#E8D5B0", name: "бежевый" },
  { hex: "#F2F2F2", name: "прозрачный" },
];
export const IDLE = ["IDLE", "FINISH", "FAILED"];  // the service's own, when the snapshot does not say
const NB = " ";
const HEX = /^#[0-9a-fA-F]{6}$/;

const fromSlot = (n) => (n === 0 ? "с внешней катушки" : `из слота ${n}`);
const fromPlaces = (places) => places.map(fromSlot).join(" и ");
/* Every place a spool is in, the external one last; an older service sends only "slot". */
const placesOf = (s) => (Array.isArray(s.slots) ? s.slots : s.slot == null ? [] : [s.slot]);
const g = (x) => `${Math.round(Number(x) || 0)}`;

/* The list as the page shows it: slotted first by slot, the rest newest first; search and filter. */
export function inventoryView(inv, { search = "", material = "" } = {}) {
  if (!inv || !Array.isArray(inv.spools)) return { loading: true, rows: [], chips: [], materials: [], defaults: {}, all: false };
  const words = search.trim().toLowerCase().replace(/^№/, "");
  const rows = inv.spools.map((s) => ({
    id: s.id, number: `№${s.id}`, key: s.key || "", label: s.label || s.material || "", brand: s.brand || "",
    colorName: s.color_name || "", color: HEX.test(s.color_hex || "") ? s.color_hex : null, active: s.active !== false,
    title: [s.label || s.material, s.color_name].filter(Boolean).join(" "),
    left: `${g(s.remaining_g)} из ${g(s.net_g)}${NB}г`,
    pct: s.net_g > 0 ? Math.max(0, Math.min(100, Math.round((100 * s.remaining_g) / s.net_g))) : 0,
    slotNumber: s.slot ?? null,
    places: placesOf(s),
    slot: placesOf(s).length ? placesOf(s).map((n) => (n === 0 ? "Внешняя" : `Слот ${n}`)).join(", ") : "на складе",
    raw: s,
  }));
  const shown = rows.filter((r) => (r.active || inv.all) && (!material || r.label === material)
    && (!words || String(r.id) === words || [r.brand, r.colorName, r.label, r.title].some((t) => t.toLowerCase().includes(words))));
  shown.sort((a, b) => (a.slotNumber == null) - (b.slotNumber == null) || (a.slotNumber ?? 0) - (b.slotNumber ?? 0) || b.id - a.id);
  const chips = [...new Set(rows.filter((r) => r.active).map((r) => r.label))].sort();
  const hidden = Math.max(0, (inv.total || 0) - inv.spools.length);  // the router left the oldest out to fit
  return { loading: false, rows: shown, chips, materials: inv.materials || [], defaults: inv.defaults || {}, all: Boolean(inv.all), hidden };
}

/* Spools to put into a slot: free ones first, the material the printer reports there first among them,
 * then spools from other slots. The spool already in this slot and retired ones are left out. */
export function pickerView(inv, slot) {
  const rows = inventoryView(inv).rows.filter((r) => r.active && r.id !== slot?.spoolId);
  const type = (slot?.trayType || "").toUpperCase();
  const rank = (r) => (r.slotNumber != null ? 2 : type && (r.raw.material || "").toUpperCase() === type ? 0 : 1);
  return rows.map((r) => ({ ...r, from: r.places.length ? fromPlaces(r.places) : null }))
    .sort((a, b) => rank(a) - rank(b) || b.id - a.id);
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

/* A new spool's form, prefilled from the newest spool of that material. */
export function newSpoolDraft(inv, key) {
  const d = (inv?.defaults || {})[key] || {};
  return { material: key || "", brand: d.brand || "", price: d.price != null ? String(d.price) : "",
    net_g: d.net_g != null ? String(Math.round(d.net_g)) : "1000", color_hex: "#FFFFFF", color_name: "белый" };
}

/* «Полная катушка»: remaining becomes the net weight. */
export function fullSpool(draft) {
  return { ...draft, remaining_g: draft.net_g };
}

/* The fields of the draft that differ from the spool (all of them for a new one), as tab strings. */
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

export function draftOf(s) {
  return { material: s.key || "", brand: s.brand || "", color_name: s.color_name || "", color_hex: s.color_hex || "#FFFFFF",
    price: s.price != null ? String(s.price) : "", net_g: s.net_g != null ? String(Math.round(s.net_g)) : "",
    remaining_g: s.remaining_g != null ? String(Math.round(s.remaining_g)) : "" };
}

/* The weighing line of a spool's card. result: the service's {warn, note} after a weighing, else null.
 * A spool without a tare cannot be weighed: the field is off and the line says what to do. */
export function weighView(spool, result) {
  if (spool?.tare_g == null) return { line: "Нет тары: укажи линейку или взвесь пустую катушку", warn: false, disabled: true };
  if (!result) return { line: "", warn: false, disabled: false };
  const left = `Осталось ${g(spool.remaining_g)} г`;
  return { line: result.warn && result.note ? `${left}. ${result.note}` : left, warn: Boolean(result.warn), disabled: false };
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

/* ---- drawing ------------------------------------------------------------------------------------- */

/* The page and its card. host: {el, put, ask, draw, open(id), back(), symbol, state()} */
export function spoolsUi(host) {
  const { el } = host;
  let search = "";
  let material = "";
  let form = null;  // {id: number | "new", draft, node, actions, number}
  const armed = new Map();  // a press that asks once: key -> until
  const placedTips = new Map();  // slot number -> {id, tip}: the first tip of the spool just put there
  const searchInput = el("input", { type: "search", className: "sp-input", placeholder: "Поиск: №, бренд, цвет",
    oninput: (e) => { search = e.target.value; host.draw(); } });

  function inv() {
    return host.state()?.spools || null;
  }

  function twice(key, label, sure, run, off = false) {
    const on = (armed.get(key) || 0) > Date.now();
    return el("button", { className: `pt-button${on ? " sp-armed" : ""}`, disabled: off, onclick: () => {
      if (on) { armed.delete(key); run(); return; }
      armed.set(key, Date.now() + 4000);
      host.draw();
      setTimeout(host.draw, 4100);
    } }, on ? sure : label);
  }

  function page() {
    const v = inventoryView(inv(), { search, material });
    if (v.loading) return [el("p", { className: "sub" }, "Загружаю склад…")];
    const chip = (label, value) => el("button", { className: `sp-chip${material === value ? " sp-on" : ""}`,
      "aria-pressed": String(material === value), onclick: () => { material = value; host.draw(); } }, label);
    const rows = v.rows.map((r) => el("button", { className: `sp-row${r.active ? "" : " sp-retired"}`, onclick: () => host.open(r.id) },
      el("span", { className: "pt-swatch", style: r.color ? `background:${r.color}` : "" }),
      el("span", { className: "sp-text" },
        el("span", { className: "sp-line" }, el("b", {}, r.number), ` ${r.title}`, r.brand ? el("span", { className: "sub" }, ` · ${r.brand}`) : null),
        el("span", { className: "sp-bar" }, el("span", { className: "sp-fill", style: `width:${r.pct}%` })),
        el("span", { className: "sub" }, `${r.left} · ${r.active ? r.slot : "убрана"}`))));
    return [
      el("div", { className: "pt-row" }, el("button", { className: "pt-button primary", onclick: () => host.open("new") }, "+ Новая катушка")),
      searchInput,
      v.chips.length > 1 ? el("div", { className: "sp-chips" }, chip("Все", ""), ...v.chips.map((c) => chip(c, c))) : null,
      ...(rows.length ? rows : [el("p", { className: "sub" }, search || material ? "Ничего не нашлось." : "Катушек пока нет. Добавь первую.")]),
      v.hidden ? el("p", { className: "sub" }, `Самые старые катушки не поместились: ${v.hidden}.`) : null,
      el("button", { className: "pt-link", onclick: () => host.ask("spools", v.all ? {} : { all: "1" }) },
        v.all ? "Скрыть убранные" : "Показать убранные ▸"),
    ];
  }

  function openCard(id) {
    const v = inventoryView(inv());
    const spool = id === "new" ? null : v.rows.find((r) => r.id === id)?.raw || null;
    const newest = (inv()?.spools || []).filter((x) => x.key).sort((x, y) => y.id - x.id)[0];
    const first = newest?.key || v.materials[0]?.key || "";  // most likely the same material again
    const draft = spool ? draftOf(spool) : newSpoolDraft(inv(), first);
    form = { id, draft, spool, number: null };
    form.node = buildForm(v);
    form.actions = el("div", { className: "pt-row" });
  }

  function buildForm(v) {
    const d = form.draft;
    const input = (key, props = {}) => el("input", { className: "sp-input", value: d[key] ?? "",
      oninput: (e) => { d[key] = e.target.value; }, ...props });
    const name = input("color_name", { placeholder: "Название цвета", maxLength: 40 });
    const custom = input("color_hex", { type: "color", className: "sp-color", "aria-label": "Свой цвет",
      oninput: (e) => { d.color_hex = e.target.value.toUpperCase(); mark(); } });
    const net = input("net_g", { inputMode: "numeric", placeholder: "1000" });
    const left = input("remaining_g", { inputMode: "numeric" });
    const brand = input("brand", { placeholder: "Бренд", maxLength: 40 });
    const price = input("price", { inputMode: "decimal", placeholder: "0" });
    const palette = PALETTE.map((p) => el("button", { className: "sp-pick", style: `background:${p.hex}`, "aria-label": p.name, title: p.name,
      onclick: () => { d.color_hex = p.hex; d.color_name = p.name; name.value = p.name; custom.value = p.hex.toLowerCase(); mark(); } }));
    const mark = () => palette.forEach((b, i) => b.classList?.toggle("sp-chosen", PALETTE[i].hex === d.color_hex.toUpperCase()));
    mark();
    const select = el("select", { className: "pt-select", onchange: (e) => {
      d.material = e.target.value;
      if (!form.spool) {  // a new spool takes the newest one's brand, price and weight of that material
        const fresh = newSpoolDraft(inv(), d.material);
        for (const [k, node] of [["brand", brand], ["price", price], ["net_g", net]]) { d[k] = fresh[k]; node.value = fresh[k]; }
      }
    } },
    form.spool && !d.material ? el("option", { value: "", selected: true }, "без пресета") : null,
    ...v.materials.map((m) => el("option", { value: m.key, selected: m.key === d.material }, m.label)));
    const field = (label, ...nodes) => el("label", { className: "sp-field" }, el("span", { className: "sub" }, label), ...nodes);
    return el("div", { className: "pt-card" },
      el("div", { className: "pt-title" }, form.spool ? `Катушка №${form.spool.id}` : "Новая катушка"),
      form.spool?.active ? weighBlock() : null,
      field("Материал", select),
      field("Цвет", el("div", { className: "sp-palette" }, ...palette), el("div", { className: "pt-row sp-fill-row" }, custom, name)),
      field("Бренд", brand),
      form.spool ? field("Осталось, г", el("div", { className: "pt-row sp-fill-row" }, left,
        el("button", { className: "pt-button", onclick: () => { Object.assign(d, fullSpool(d)); left.value = d.remaining_g; } }, "Полная катушка"))) : null,
      field(`Цена${host.symbol ? `, ${host.symbol}` : ""}`, price),
      field("Вес нетто, г", net));
  }

  /* «Вес с катушкой, г» and «Взвесить»: the scale reading goes to the service, the answer's line shows under it. */
  function weighBlock() {
    const mine = form;
    const v = weighView(mine.spool, mine.weighed || null);
    const gross = el("input", { className: "sp-input", inputMode: "decimal", placeholder: "0", disabled: v.disabled,
      oninput: (e) => { mine.gross = e.target.value; } });
    const line = el("div", { className: `sub${v.warn ? " pt-reason" : ""}` }, v.line);
    let send = null;
    const press = async () => {
      if (mine.weighing) return;  // one weighing at a time: a double tap is not a second reading
      const value = Number(String(mine.gross ?? "").replace(",", "."));
      if (!(value > 0)) { line.textContent = "Введи вес с катушкой в граммах."; return; }
      mine.weighing = true;
      send.disabled = true;
      let answer;
      try {
        answer = await host.ask("weigh", { id: String(mine.spool.id), gross_g: String(value) });
      } finally {
        mine.weighing = false;
        send.disabled = false;
      }
      if (form !== mine) return;
      if (answer?.weigh) {
        mine.spool = { ...mine.spool, ...(answer.weigh.spool || {}) };
        mine.weighed = answer.weigh;
        mine.draft.remaining_g = draftOf(mine.spool).remaining_g;  // the field above follows the new book
        form.node = buildForm(inventoryView(inv()));
        host.draw();
      } else if (answer?.error) line.textContent = answer.error;
    };
    return el("div", { className: "sp-field" },
      el("span", { className: "sub" }, "Вес с катушкой, г"),
      el("div", { className: "pt-row sp-fill-row" }, gross,
        send = el("button", { className: "pt-button", disabled: v.disabled || Boolean(mine.weighing), onclick: press }, "Взвесить")),
      line);
  }

  async function save() {
    const values = changedValues(form.draft, form.spool);
    if (form.spool && Object.keys(values).length === 1) return host.back();
    const mine = form;
    const answer = await host.ask("spool", values);
    if (!answer?.text || form !== mine) return;
    const made = /№(\d+) добавлена/.exec(answer.text);
    if (made) { mine.number = Number(made[1]); host.draw(); } else host.back();
  }

  function card() {
    if (!form) return [];
    if (form.number) {
      return [el("div", { className: "pt-card sp-done" }, el("div", { className: "sp-number" }, `№${form.number}`),
        el("p", {}, `Напиши №${form.number} на катушке.`), el("button", { className: "pt-button primary", onclick: host.back }, "Готово"))];
    }
    const s = form.spool;
    host.put(form.actions,
      el("button", { className: "pt-button primary", onclick: save }, form.spool ? "Сохранить" : "Добавить"),
      s?.active ? twice(`retire:${s.id}`, "Убрать со склада",
        placesOf(s).length ? `Убрать №${s.id}? Она уйдёт ${fromPlaces(placesOf(s))}` : "Точно убрать?",
        async () => { if ((await host.ask("spool", { id: String(s.id), active: "0" }))?.text) host.back(); }) : null,
      s && !s.active ? el("button", { className: "pt-button", onclick: async () => {
        if ((await host.ask("spool", { id: String(s.id), active: "1" }))?.text) host.back();
      } }, "Вернуть на склад") : null);
    return [form.node, form.actions];
  }

  /* The tapped slot's question and actions, and the picker under it. */
  function slotPanel(slot, v, picking, setPicking) {
    const sv = slotView(slot, v.status.state, v.idleStates);
    const num = String(slot.number);
    const parts = [];
    if (sv.question) parts.push(el("p", { className: "sp-question" }, `❓ ${sv.question}`));
    if (sv.note) parts.push(el("p", { className: "sub" }, sv.note));
    const placed = placedTips.get(slot.number);
    if (placed && (slot.spoolId == null || placed.id === slot.spoolId)) parts.push(el("p", { className: "sp-tip" }, `Совет: ${placed.tip}`));
    const off = Boolean(v.down);
    const buttons = {
      same: () => el("button", { className: "pt-button primary", disabled: off,
        onclick: () => putSpool(num, slot.spoolId) }, "Да, она"),
      put: () => el("button", { className: `pt-button${sv.question && slot.spoolId == null ? " primary" : ""}`, disabled: off,
        onclick: () => { setPicking(!picking); if (!picking) host.ask("spools", {}); } },
      sv.question && slot.spoolId != null ? "Другая катушка" : "Поставить катушку"),
      empty: () => twice(`empty:${num}`, "Слот пуст", "Точно пуст?", () => { placedTips.delete(slot.number); host.ask("slot", { slot: num, spool_id: "" }); }),
      send: () => el("button", { className: "pt-button", disabled: off, onclick: () => host.ask("slotsend", { slot: num }) }, "Отправить на принтер"),
    };
    parts.push(el("div", { className: "pt-row" }, ...sv.actions.map((a) => buttons[a]())));
    if (picking && !sv.note?.startsWith("Слот печатает")) parts.push(picker(slot, num, () => setPicking(false)));
    return parts;
  }

  /* Puts a spool into a slot. The answer's first tip shows under the slot while that spool stays there. */
  async function putSpool(num, id) {
    const answer = await host.ask("slot", { slot: num, spool_id: String(id) });
    if (answer === undefined) return;  // a duplicate tap while the action runs: the first one's answer decides
    const tip = Array.isArray(answer?.tips) ? answer.tips.find((t) => typeof t === "string" && t) : null;
    if (tip) placedTips.set(Number(num), { id, tip }); else placedTips.delete(Number(num));
    host.draw();
  }

  function picker(slot, num, done) {
    const data = inv();
    if (!data) return el("p", { className: "sub" }, "Загружаю склад…");
    const rows = pickerView(data, slot);
    if (!rows.length) return el("p", { className: "sub" }, "На складе нет свободных катушек. Добавь на странице «Склад».");
    return el("div", { className: "sp-picker" }, ...rows.map((r) => el("button", { className: "sp-row",
      onclick: async () => { done(); await putSpool(num, r.id); } },
    el("span", { className: "pt-swatch", style: r.color ? `background:${r.color}` : "" }),
    el("span", { className: "sp-text" }, el("span", { className: "sp-line" }, el("b", {}, r.number), ` ${r.title}`),
      el("span", { className: "sub" }, [r.brand, r.left, r.from].filter(Boolean).join(" · "))))));
  }

  /* A card per AMS unit under the slots (design 17.5). The panel's values live across redraws. */
  const dryPicks = new Map();  // unit -> {temp, hours} while its panel is open
  function dryCards(v) {
    const range = v.dryRange;
    if (!range || !v.ams.length) return [];
    return v.ams.map((a) => {
      const d = dryView(a, v.status.state, v.idleStates, v.status.link);
      const unit = String(a.unit);
      const pick = dryPicks.get(a.unit);
      const off = Boolean(v.down);
      const set = (key, by) => { dryPicks.set(a.unit, stepDry(dryPicks.get(a.unit), key, by, range)); host.draw(); };
      const step = (label, key, by) => el("button", { className: "pt-button", disabled: off, onclick: () => set(key, by) }, label);
      const panel = pick && d.actions.includes("open") ? el("div", { className: "sp-dry" },
        el("div", {}, `${a.preset.type} · ${pick.temp}${NB}°C · ${pick.hours}${NB}ч`),
        el("div", { className: "pt-row" }, step("−5 °C", "temp", -5), step("+5 °C", "temp", 5), step("−1 ч", "hours", -1), step("+1 ч", "hours", 1)),
        el("div", { className: "pt-row" }, el("button", { className: "pt-button primary", disabled: off, onclick: async () => {
          dryPicks.delete(a.unit);
          await host.ask("dry", { unit, temp: String(pick.temp), hours: String(pick.hours) });
        } }, "Начать сушку"), el("button", { className: "pt-button", onclick: () => { dryPicks.delete(a.unit); host.draw(); } }, "Отмена")))
        : null;
      return el("div", { className: "pt-card" },
        el("div", { className: "pt-title" }, `Сушка AMS ${a.unit}`),
        el("div", {}, d.word), d.line ? el("div", { className: "sub" }, d.line) : null,
        d.note ? el("div", { className: "sub pt-reason" }, d.note) : null,
        d.actions.includes("open") && !pick ? el("button", { className: "pt-button", disabled: off,
          onclick: () => { dryPicks.set(a.unit, { temp: a.preset.temp, hours: a.preset.hours }); host.draw(); } }, "Сушка") : null,
        d.actions.includes("stop") ? twice(`drystop:${unit}`, "Остановить", "Точно остановить?", () => host.ask("drystop", { unit }), off) : null,
        panel);
    });
  }

  return { page, card, openCard, closeCard: () => { form = null; }, slotPanel, dryCards };
}

export const SPOOL_CSS = `
.sp-input { width: 100%; min-height: 44px; margin: 4px 0; padding: 6px 10px; border: 1px solid var(--separator);
  border-radius: 10px; background: var(--card); color: var(--text); font: inherit; box-sizing: border-box; }
.sp-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 8px; }
.sp-chip { min-height: 44px; padding: 0 12px; border-radius: 22px; border: 1px solid var(--separator); background: transparent;
  color: var(--text); font: inherit; }
.sp-on { background: var(--accent); color: var(--accent-text); border-color: transparent; }
.sp-row { display: flex; gap: 10px; align-items: center; width: 100%; min-height: 44px; margin: 6px 0; padding: 8px 10px;
  border: 0; border-radius: 12px; background: var(--card); color: var(--text); font: inherit; text-align: left; }
.sp-retired { opacity: 0.6; }
.sp-text { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 0; }
.sp-line { overflow-wrap: anywhere; }
.sp-bar { height: 6px; border-radius: 3px; background: var(--separator); overflow: hidden; }
.sp-fill { display: block; height: 100%; background: var(--accent); }
.sp-field { display: block; margin: 10px 0; }
.sp-field > .sub { display: block; margin-bottom: 2px; }
.sp-fill-row { flex-wrap: nowrap; }
.sp-fill-row .sp-input { flex: 1; width: auto; min-width: 0; }
.sp-pick.sp-chosen { box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--accent); }
.sp-palette { display: grid; grid-template-columns: repeat(8, 1fr); gap: 6px; margin: 4px 0; }
.sp-pick { min-height: 44px; border-radius: 10px; border: 0; box-shadow: inset 0 0 0 1px var(--separator); }
.sp-color { width: 52px; min-height: 44px; padding: 2px; flex: none; }
.sp-armed { border-color: #e5484d; color: #e5484d; }
.sp-question { font-weight: 600; margin: 6px 0; }
.sp-tip { margin: 6px 0; font-size: 13px; color: var(--hint, var(--text)); }
.sp-dry { margin-top: 8px; border-top: 1px solid var(--separator); padding-top: 8px; }
.sp-picker { margin-top: 6px; }
.sp-number { font-size: 48px; font-weight: 700; text-align: center; }
.sp-done { text-align: center; }
.pt-chip .sp-ask { font-weight: 700; }
`;
