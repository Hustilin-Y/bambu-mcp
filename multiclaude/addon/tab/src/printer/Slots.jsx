import { useContext, useRef, useState } from "preact/hooks";
import { Tab, usePageState } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { cls } from "../ui/cls.js";
import { Twice } from "../ui/Twice.jsx";
import { keptTips, pickerState, slotView, tipOf } from "./slots.js";

/* «Слоты» (design 2026-11-28, 15.4 and 16): a two-column grid of tiles, a tap shows that slot's line, its question
 * and actions under the grid, and the picker. A put's first catalogue tip stays under the slot while that spool is
 * there. picked/setPicked live in the page, so a sub-tab change can reset them. */
export function Slots({ v, picked, setPicked }) {
  const { actions, api } = useContext(Tab);
  const [picking, setPicking] = useState(false);
  const [stock, setStock] = useState({ data: null, error: null });
  const asked = useRef(0);
  const [tips, setTips] = usePageState("printer.tips", () => new Map());  // slot number -> {id, tip}, for the page's life
  const shownTips = keptTips(tips, v.slots);  // an emptied slot, or another spool there, drops its tip

  if (!v.slots.length) return <p class="bt-note">Принтер не прислал слоты.</p>;
  const slot = v.slots.find((s) => s.key === picked) || null;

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

  function toggle(key) {
    setPicked(picked === key ? null : key);
    setPicking(false);
  }

  return (
    <>
      <div class="bt-slot-grid">
        {v.slots.map((s) => (
          <button type="button" key={s.key} class={cls("bt-slot-tile", s.inUse && "bt-in-use", s.key === picked && "bt-picked")}
            title={[`${s.label}: ${s.material}`, s.badges.join(", ")].filter(Boolean).join(". ")} aria-pressed={String(s.key === picked)}
            onClick={() => toggle(s.key)}>
            <span class="bt-swatch" style={s.color ? { background: s.color } : null} />
            {s.inUse ? <span>▶</span> : null}
            <span class="bt-slot-chip">{s.chip}</span>
            {s.alert ? <span class="bt-slot-mark" aria-hidden="true">!</span> : null}
          </button>
        ))}
      </div>
      {slot ? (
        <SlotPanel key={slot.key} slot={slot} v={v} tip={shownTips.get(slot.number)} picking={picking} stock={stock}
          onPicker={() => { const on = !picking; setPicking(on); if (on) loadStock(); }}
          onRetry={loadStock} put={(id) => { setPicking(false); return put(slot.number, id); }}
          dropTip={() => setTips((before) => { const next = new Map(before); next.delete(slot.number); return next; })} />
      ) : null}
    </>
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
    <div class="bt-slot-panel">
      <div class="bt-line bt-wrap">
        <span class="bt-swatch bt-swatch-square" style={slot.color ? { background: slot.color } : null} />
        <span>{slot.label}: {slot.material}</span>
        {slot.grams ? <span class="bt-sub">· {slot.grams}</span> : null}
        {slot.badges.map((label) => <span class="bt-badge bt-badge-warn" key={label}>{label}</span>)}
      </div>
      {sv.question ? <p class="bt-question">❓ {sv.question}</p> : null}
      {sv.note ? <p class="bt-note">{sv.note}</p> : null}
      {tip ? <p class="bt-note">Совет: {tip.tip}</p> : null}
      {sv.actions.length ? <div class="bt-actions">{sv.actions.map((a) => buttons[a])}</div> : null}
      {picking && !slot.inUse ? <Picker slot={slot} stock={stock} onRetry={onRetry} put={put} /> : null}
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
