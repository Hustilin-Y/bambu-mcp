/*
 * The slot controls and the AMS drying cards of the Print tab's «Принтер» (bambu-mcp design 2026-11-28, sections
 * 16 and 17). Imported by legacy-print.js until «Принтер» is ported to the shell. «Склад» itself is the shell's
 * (multiclaude/addon/tab/src/stock). Pure view functions first (the tests check them), then the drawing, which gets
 * the host's el, ask, draw and view. Nothing private here: every change is an api.request the router checks.
 */
export const IDLE = ["IDLE", "FINISH", "FAILED"];  // the service's own, when the snapshot does not say
const NB = " ";
const HEX = /^#[0-9a-fA-F]{6}$/;

const fromSlot = (n) => (n === 0 ? "с внешней катушки" : `из слота ${n}`);
const fromPlaces = (places) => places.map(fromSlot).join(" и ");
/* Every place a spool is in, the external one last; an older service sends only "slot". */
const placesOf = (s) => (Array.isArray(s.slots) ? s.slots : s.slot == null ? [] : [s.slot]);
const g = (x) => `${Math.round(Number(x) || 0)}`;

/* The stock list as the picker needs it: active spools, slotted first by slot, the rest newest first. */
function spoolRows(inv) {
  const rows = (inv?.spools || []).map((s) => ({
    id: s.id, number: `№${s.id}`, brand: s.brand || "", color: HEX.test(s.color_hex || "") ? s.color_hex : null,
    active: s.active !== false, title: [s.label || s.material, s.color_name].filter(Boolean).join(" "),
    left: `${g(s.remaining_g)} из ${g(s.net_g)}${NB}г`, slotNumber: s.slot ?? null, places: placesOf(s), raw: s,
  }));
  return rows.sort((a, b) => (a.slotNumber == null) - (b.slotNumber == null) || (a.slotNumber ?? 0) - (b.slotNumber ?? 0) || b.id - a.id);
}

/* Spools to put into a slot: free ones first, the material the printer reports there first among them,
 * then spools from other slots. The spool already in this slot and retired ones are left out. */
export function pickerView(inv, slot) {
  const rows = spoolRows(inv).filter((r) => r.active && r.id !== slot?.spoolId);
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

/* The slot controls and the drying cards of «Принтер». host: {el, ask, draw, view(name, params)}: view is the
 * shell's data view (resolves to the data, rejects with the router's Russian error). */
export function spoolsUi(host) {
  const { el } = host;
  const armed = new Map();  // a press that asks once: key -> until
  const placedTips = new Map();  // slot number -> {id, tip}: the first tip of the spool just put there
  let stock = { data: null, error: null };  // the picker's list, asked from the stock view each time it opens
  let stockAsked = 0;

  function twice(key, label, sure, run, off = false) {
    const on = (armed.get(key) || 0) > Date.now();
    return el("button", { className: `pt-button${on ? " sp-armed" : ""}`, disabled: off, onclick: () => {
      if (on) { armed.delete(key); run(); return; }
      armed.set(key, Date.now() + 4000);
      host.draw();
      setTimeout(host.draw, 4100);
    } }, on ? sure : label);
  }

  /* The picker's spools: a fresh stock view, the loading line until it answers, the router's error if it fails. */
  async function loadStock() {
    const mine = ++stockAsked;
    stock = { data: null, error: null };
    host.draw();
    let next;
    try {
      next = { data: await host.view("spools", {}), error: null };
    } catch (error) {
      next = { data: null, error: typeof error === "string" ? error : `Не отправилось: ${error?.message || error}` };
    }
    if (mine !== stockAsked) return;
    stock = next;
    host.draw();
  }

  /* The tapped slot's question and actions, and the picker under it. */
  function slotPanel(slot, v, picking, setPicking) {
    const sv = slotView(slot, v.status.state, v.idleStates);
    const num = String(slot.number);
    const parts = [];
    if (sv.question) parts.push(el("p", { className: "sp-question" }, `❓ ${sv.question}`));
    if (sv.note) parts.push(el("p", { className: "sub" }, sv.note));
    const placed = placedTips.get(slot.number);
    if (placed && placed.id === slot.spoolId) parts.push(el("p", { className: "sp-tip" }, `Совет: ${placed.tip}`));
    const off = Boolean(v.down);
    const buttons = {
      same: () => el("button", { className: "pt-button primary", disabled: off,
        onclick: () => putSpool(num, slot.spoolId) }, "Да, она"),
      put: () => el("button", { className: `pt-button${sv.question && slot.spoolId == null ? " primary" : ""}`, disabled: off,
        onclick: () => { setPicking(!picking); return picking ? undefined : loadStock(); } },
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
    const tips = answer?.data?.tips;  // in data: the chat host passes only text, error and data to the page
    const tip = Array.isArray(tips) ? tips.find((t) => typeof t === "string" && t) : null;
    if (tip) placedTips.set(Number(num), { id, tip }); else placedTips.delete(Number(num));
    host.draw();
  }

  function picker(slot, num, done) {
    if (stock.error) {
      return el("div", {}, el("p", { className: "sub pt-reason" }, stock.error),
        el("button", { className: "pt-button", onclick: loadStock }, "Повторить"));
    }
    if (!stock.data) return el("p", { className: "sub" }, "Загружаю катушки…");
    const rows = pickerView(stock.data, slot);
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

  return { slotPanel, dryCards };
}

export const SPOOL_CSS = `
.sp-row { display: flex; gap: 10px; align-items: center; width: 100%; min-height: 44px; margin: 6px 0; padding: 8px 10px;
  border: 0; border-radius: 12px; background: var(--card); color: var(--text); font: inherit; text-align: left; }
.sp-text { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 0; }
.sp-line { overflow-wrap: anywhere; }
.sp-armed { border-color: #e5484d; color: #e5484d; }
.sp-question { font-weight: 600; margin: 6px 0; }
.sp-tip { margin: 6px 0; font-size: 13px; color: var(--hint, var(--text)); }
.sp-dry { margin-top: 8px; border-top: 1px solid var(--separator); padding-top: 8px; }
.sp-picker { margin-top: 6px; }
.pt-chip .sp-ask { font-weight: 700; }
`;
