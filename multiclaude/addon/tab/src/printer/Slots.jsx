import { useContext, useEffect, useRef, useState } from "preact/hooks";
import { Tab, usePageState } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { cls } from "../ui/cls.js";
import { Sheet } from "../ui/Sheet.jsx";
import { Twice } from "../ui/Twice.jsx";
import { Spool } from "./Spool.jsx";
import { Bar } from "./StatusStrip.jsx";
import { amsGroups, dryView, keptTips, pickerState, sheetInfo, slotView, spoolFill, tipOf } from "./slots.js";

/* «Слоты» (plan 2026-12-03-print-tab-visual): a card per AMS unit with its four spools, the external holder as a
 * row, a tap opens the slot's sheet with its line, question, actions and the picker (step 4's panel). A put's
 * first catalogue tip stays under the slot while that spool is there. picked/setPicked live in the page, so a
 * sub-tab change closes the sheet. */
export function Slots({ v, picked, setPicked }) {
  const { actions, api } = useContext(Tab);
  const [picking, setPicking] = useState(false);
  const [stock, setStock] = useState({ data: null, error: null });
  const asked = useRef(0);
  const [tips, setTips] = usePageState("printer.tips", () => new Map());  // slot number -> {id, tip}, for the page's life
  const shownTips = keptTips(tips, v.slots);  // an emptied slot, or another spool there, drops its tip
  const slot = v.slots.find((s) => s.key === picked) || null;
  useEffect(() => {
    if (picked != null && !slot) setPicked(null);  // the slot left the state: its sheet closes
  }, [picked, slot]);

  if (!v.slots.length) return <p class="bt-note">Принтер не прислал слоты.</p>;

  /* The picker's spools: a fresh stock view each time it opens, the loading line until it answers. */
  async function loadStock() {
    const mine = ++asked.current;
    setStock({ data: null, error: null });
    let next;
    try {
      next = { data: await api.view("spools", {}), error: null };
    } catch (error) {
      next = { data: null, error: String(error) };
    }
    if (mine === asked.current) setStock(next);
  }

  async function put(number, id) {
    const answer = await actions.ask("slot", { slot: String(number), spool_id: String(id) });
    if (answer === undefined) return;  // a duplicate tap while the put runs: the first one's answer decides
    const tip = tipOf(answer);
    setTips((before) => {
      const next = new Map(before);
      if (tip) next.set(number, { id, tip }); else next.delete(number);
      return next;
    });
  }

  function openSlot(key) {
    setPicked(picked === key ? null : key);
    setPicking(false);
  }

  const { units, external } = amsGroups(v.slots);
  const dryer = (unit) => {
    const a = v.ams.find((x) => x.unit === unit);
    return a ? dryView(a, v.status.state, v.idleStates, v.status.link).word : null;
  };
  const ext = external ? <ExternalRow slot={external} on={external.key === picked} onOpen={() => openSlot(external.key)} /> : null;
  return (
    <>
      {units.map((u, i) => (
        <div class="bt-card bt-ams" key={u.unit}>
          <div class="bt-ams-head">
            <span class="bt-title">{u.label}</span>
            {dryer(u.unit) ? <span class="bt-small">{dryer(u.unit)}</span> : null}
          </div>
          <div class="bt-spools">
            {u.slots.map((s) => <SpoolButton key={s.key} s={s} on={s.key === picked} onOpen={() => openSlot(s.key)} />)}
          </div>
          {i === units.length - 1 ? ext : null}
        </div>
      ))}
      {!units.length && ext ? <div class="bt-card bt-ams">{ext}</div> : null}
      <Sheet open={Boolean(slot)} title={slot ? slot.label : ""} onClose={() => { setPicked(null); setPicking(false); }}>
        {slot ? (
          <SlotPanel key={slot.key} slot={slot} v={v} tip={shownTips.get(slot.number)} picking={picking} stock={stock}
            onPicker={() => { const on = !picking; setPicking(on); if (on) loadStock(); }}
            onRetry={loadStock} put={(id) => { setPicking(false); return put(slot.number, id); }}
            dropTip={() => setTips((before) => { const next = new Map(before); next.delete(slot.number); return next; })} />
        ) : null}
      </Sheet>
    </>
  );
}

function SpoolButton({ s, on, onOpen }) {
  const kind = s.material.split(" ")[0];
  return (
    <button type="button" class={cls("bt-spool-button", on && "bt-picked")} aria-pressed={String(on)}
      title={[`${s.label}: ${s.material}`, s.badges.join(", ")].filter(Boolean).join(". ")} onClick={onOpen}>
      {s.inUse ? <span class="bt-badge-print">ПЕЧАТЬ</span> : null}
      {s.alert ? <span class="bt-badge-alert" aria-hidden="true">!</span> : null}
      <Spool slot={s} />
      <span class="bt-spool-kind">{s.ask ? "❓ " : ""}{s.color ? kind : "пусто"}</span>
      {s.grams ? <span class="bt-small">{s.grams}</span> : null}
    </button>
  );
}

function ExternalRow({ slot, on, onOpen }) {
  return (
    <button type="button" class={cls("bt-external", on && "bt-picked")} aria-pressed={String(on)} onClick={onOpen}>
      <Spool slot={slot.color ? slot : null} size={28} />
      <span class="bt-external-name">Внешняя катушка</span>
      <span class="bt-small">{slot.ask ? "❓ " : ""}{slot.color ? [slot.material, slot.grams].filter(Boolean).join(" · ") : "пусто"}</span>
    </button>
  );
}

function SlotPanel({ slot, v, tip, picking, stock, onPicker, onRetry, put, dropTip }) {
  const { actions } = useContext(Tab);
  const sv = slotView(slot, v.status.state, v.idleStates);
  const num = String(slot.number);
  const off = Boolean(v.down);
  const buttons = {
    same: <Button key="same" kind="primary" disabled={off} onClick={() => put(slot.spoolId)}>Да, она</Button>,
    put: (
      <Button key="put" kind={sv.question && slot.spoolId == null ? "primary" : "plain"} disabled={off} onClick={onPicker}>
        {sv.question && slot.spoolId != null ? "Другая катушка" : "Поставить катушку"}
      </Button>
    ),
    empty: <Twice key="empty" label="Слот пуст" sure="Точно пуст?" off={off} run={() => { dropTip(); actions.ask("slot", { slot: num, spool_id: "" }); }} />,
    send: <Button key="send" kind="plain" disabled={off || actions.waits("slotsend", { slot: num })}
      onClick={() => actions.ask("slotsend", { slot: num })}>Отправить на принтер</Button>,
  };
  return (
    <div class="bt-slot-sheet">
      <SpoolHead slot={slot} />
      {sv.question ? <p class="bt-question">❓ {sv.question}</p> : null}
      {sv.note ? <p class="bt-note">{sv.note}</p> : null}
      {tip ? <p class="bt-note">Совет: {tip.tip}</p> : null}
      {sv.actions.length ? <div class="bt-sheet-actions">{sv.actions.map((a) => buttons[a])}</div> : null}
      {picking && !slot.inUse ? <Picker slot={slot} stock={stock} onRetry={onRetry} put={put} /> : null}
    </div>
  );
}

/* The sheet's head: the spool, its number and colour, grams, badges, the remaining bar, and the nozzle and drying
 * boxes from the spool's card, asked once per opening (an error leaves the boxes out). */
function SpoolHead({ slot }) {
  const { api } = useContext(Tab);
  const [info, setInfo] = useState([]);
  useEffect(() => {
    setInfo([]);
    if (slot.spoolId == null) return undefined;
    let live = true;
    api.view("spool", { id: String(slot.spoolId) }).then((card) => { if (live) setInfo(sheetInfo(card)); }, () => {});
    return () => { live = false; };
  }, [slot.spoolId]);
  const fill = spoolFill(slot);
  const name = slot.spoolId != null ? `№${slot.spoolId} ${slot.spoolTitle || slot.material}` : slot.material;
  const amount = slot.remaining != null && slot.net ? `${Math.round(slot.remaining)} из ${Math.round(slot.net)} г` : slot.grams;
  return (
    <div class="bt-spool-head">
      <div class="bt-line">
        <Spool slot={slot} />
        <div class="bt-row-text">
          <span class="bt-spool-name">{name}</span>
          {amount ? <span class="bt-sub">{amount}</span> : null}
          {slot.badges.length ? (
            <span class="bt-pills">{slot.badges.map((label) => <span class={cls("bt-pill", label === "мало" && "bt-pill-warn")} key={label}>{label}</span>)}</span>
          ) : null}
        </div>
      </div>
      {fill != null && slot.color ? <Bar percent={fill * 100} color={slot.color} /> : null}
      {info.length ? (
        <div class="bt-info">
          {info.map((b) => <div class="bt-info-box" key={b.label}><span class="bt-small">{b.label}</span><b>{b.value}</b></div>)}
        </div>
      ) : null}
    </div>
  );
}

function Picker({ slot, stock, onRetry, put }) {
  const p = pickerState(stock, slot);
  if (p.kind === "error") {
    return (
      <div class="bt-group">
        <p class="bt-error">{p.error}</p>
        <Button kind="plain" onClick={onRetry}>Повторить</Button>
      </div>
    );
  }
  if (p.kind === "loading") return <p class="bt-note">Загружаю катушки…</p>;
  if (p.kind === "empty") return <p class="bt-note">На складе нет свободных катушек. Добавь на странице «Склад».</p>;
  return (
    <div class="bt-picker">
      {p.rows.map((r) => (
        <button type="button" class="bt-row" key={r.id} onClick={() => put(r.id)}>
          <span class="bt-swatch" style={r.color ? { background: r.color } : null} />
          <span class="bt-row-text">
            <span><b>{r.number}</b> {r.title}</span>
            <span class="bt-sub">{[r.brand, r.left, r.from].filter(Boolean).join(" · ")}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
