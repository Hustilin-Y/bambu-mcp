import { useEffect, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Card as Box } from "../ui/Card.jsx";
import { cls } from "../ui/cls.js";
import { Badges } from "./Badges.jsx";
import { SpoolFields } from "./Form.jsx";
import { LinePicker } from "./LinePicker.jsx";
import { LineSummary } from "./LineSummary.jsx";
import { PrintAs } from "./PrintAs.jsx";
import { Weighings } from "./Weighings.jsx";
import {
  cardSpool, changedValues, draftOf, grossValue, kbChanges, kbDraftOf, retireQuestion, weighLine, weighNote, weighedSpool,
} from "./stock.js";

const ARMED_MS = 4000;  // the second press of «Убрать со склада» counts this long

/* «Вес с катушкой, г» and «Взвесить»: the scale reading goes to the service, the answer's line shows under it.
 * onWeighed(spool, answer) gets the spool as the service now books it and the router's answer (its data.spool
 * is the fresh card). One weighing at a time. */
function Weigh({ spool, run, onWeighed }) {
  const [gross, setGross] = useState("");
  const [note, setNote] = useState(null);  // {line, warn} after a press
  const [busy, setBusy] = useState(false);
  const before = weighLine(spool);

  async function press() {
    if (busy) return;  // a double tap is not a second reading
    const value = grossValue(gross);
    if (value == null) {
      setNote({ line: "Введи вес с катушкой в граммах.", warn: false });
      return;
    }
    setBusy(true);
    let answer;
    try {
      answer = await run("weigh", { id: String(spool.id), gross_g: String(value) });
    } finally {
      setBusy(false);
    }
    const weighed = weighNote(answer);
    if (weighed) {
      setNote(weighed);
      onWeighed(weighedSpool(answer, spool), answer);
    } else if (answer?.error) {
      setNote({ line: answer.error, warn: true });
    }
  }

  const shown = note || before;
  return (
    <div class="bt-group" role="group" aria-label="Вес с катушкой, г">
      <span class="bt-field-label">Вес с катушкой, г</span>
      <div class="bt-line">
        <input class="bt-input" inputMode="decimal" placeholder="0" aria-label="Вес с катушкой, г" value={gross}
          disabled={before.disabled} onInput={(e) => setGross(e.currentTarget.value)} />
        <Button kind="plain" disabled={before.disabled || busy} onClick={press}>Взвесить</Button>
      </div>
      {shown.line ? <p class={cls("bt-note", shown.warn && "bt-note-warn")}>{shown.line}</p> : null}
    </div>
  );
}

/* An existing spool's card (print tab v2, design 4): the header with the badges, the knowledge-base blocks
 * from `view spool` (line and the spool's own fields, «Печатать будет так», the line summary, weighings), then
 * weigh (active ones), edit, retire with one confirm, restore. The card's blocks load after the list's fields:
 * a failed read keeps the rest of the card working.
 * run(action, values) sends and answers the router's answer, view(name, params) reads. onDone closes the card. */
export function Card({ spool, inv, symbol, run, view, onDone }) {
  const [draft, setDraft] = useState(() => draftOf(spool));
  const [base, setBase] = useState(spool);  // what the draft is diffed against: the spool, or as weighed since
  const [card, setCard] = useState(null);  // GET /v1/spools/{id}
  const [cardError, setCardError] = useState(null);
  const [kb, setKb] = useState(null);  // the knowledge-base draft, from the card's spool
  const [armed, setArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const setKbPatch = (patch) => setKb((d) => ({ ...d, ...patch }));

  /* A fresh card: the blocks follow it, the knowledge-base draft starts from it only when asked (a weighing
   * must not wipe what the owner is typing). */
  function takeCard(fresh, resetKb) {
    if (!cardSpool(fresh)) return false;
    setCard(fresh);
    setCardError(null);
    if (resetKb) setKb(kbDraftOf(fresh.spool));
    return true;
  }

  async function loadCard() {
    setCardError(null);
    try {
      const fresh = await view("spool", { id: spool.id });
      if (!takeCard(fresh, true)) setCardError("Карточка не прочиталась.");
    } catch (reason) {
      setCardError(String(reason));
    }
  }

  useEffect(() => { loadCard(); }, []);

  useEffect(() => {
    if (!armed) return undefined;
    const timer = setTimeout(() => setArmed(false), ARMED_MS);
    return () => clearTimeout(timer);
  }, [armed]);

  /* Sends an edit. A save that touched the knowledge-base fields stays on the card to show what the spool
   * prints with now (the answer carries the fresh card), anything else closes it as before. */
  async function send(values, stay = false) {
    if (busy) return;
    setBusy(true);
    let answer;
    try {
      answer = await run("spool", values);
    } finally {
      setBusy(false);
    }
    if (!answer?.text || answer.error) return;
    const fresh = answer.data?.spool;
    if (stay && takeCard(fresh, true)) {
      setBase(fresh.spool);
      setDraft(draftOf(fresh.spool));
    } else {
      onDone();
    }
  }

  function save() {
    const linked = kbChanges(kb, cardSpool(card));
    const values = { ...changedValues(draft, base), ...linked };
    if (Object.keys(values).length === 1) return onDone();  // only the id: nothing changed
    return send(values, Object.keys(linked).length > 0);
  }

  function retire() {
    if (!armed) return setArmed(true);
    setArmed(false);
    return send({ id: String(spool.id), active: "0" });
  }

  const active = spool.active !== false;
  const shown = cardSpool(card) || spool;
  return (
    <Box class="bt-stock">
      <div class="bt-card-head">
        <span class="bt-swatch" style={/^#[0-9a-fA-F]{6}$/.test(shown.color_hex || "") ? { background: shown.color_hex } : null} />
        <span class="bt-title">Катушка №{spool.id}</span>
        <Badges badges={shown.badges} lastDriedOn={shown.last_dried_on} />
      </div>
      {card && kb ? (
        <>
          <LinePicker kb={kb} set={setKbPatch} card={card} view={view} busy={busy} />
          <PrintAs card={card} />
          <LineSummary line={card.line} />
          <Weighings weighings={card.weighings} />
        </>
      ) : cardError ? (
        <div class="bt-group">
          <p class="bt-error">{cardError}</p>
          <Button kind="plain" onClick={loadCard}>Повторить</Button>
        </div>
      ) : <p class="bt-stock-loading">Загружаю карточку…</p>}
      {active ? (
        <Weigh spool={spool} run={run} onWeighed={(fresh, answer) => {  // the grams follow the scale, and are no edit to send
          setBase(fresh);
          set({ remaining_g: draftOf(fresh).remaining_g });
          takeCard(answer?.data?.spool, false);  // the new weighing shows in «Взвешивания»
        }} />
      ) : null}
      <fieldset class="bt-fieldset bt-stock" disabled={busy} aria-label="Катушка">
        <SpoolFields draft={draft} set={set} materials={inv?.materials} existing symbol={symbol} />
      </fieldset>
      <div class="bt-actions">
        <Button disabled={busy} onClick={save}>Сохранить</Button>
        {active ? (
          <Button kind="danger" disabled={busy} onClick={retire}>{armed ? retireQuestion(spool) : "Убрать со склада"}</Button>
        ) : (
          <Button kind="plain" disabled={busy} onClick={() => send({ id: String(spool.id), active: "1" })}>Вернуть на склад</Button>
        )}
      </div>
    </Box>
  );
}
