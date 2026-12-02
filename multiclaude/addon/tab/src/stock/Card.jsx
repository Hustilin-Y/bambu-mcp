import { useEffect, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Card as Box } from "../ui/Card.jsx";
import { cls } from "../ui/cls.js";
import { SpoolFields } from "./Form.jsx";
import { changedValues, draftOf, grossValue, retireQuestion, weighLine, weighNote, weighedSpool } from "./stock.js";

const ARMED_MS = 4000;  // the second press of «Убрать со склада» counts this long

/* «Вес с катушкой, г» and «Взвесить»: the scale reading goes to the service, the answer's line shows under it.
 * onWeighed(spool) gets the spool as the service now books it. One weighing at a time. */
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
      onWeighed(weighedSpool(answer, spool));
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

/* An existing spool's card: weigh (active ones), edit, retire with one confirm, restore.
 * run(action, values) sends and answers the router's answer. onDone closes the card. */
export function Card({ spool, inv, symbol, run, onDone }) {
  const [draft, setDraft] = useState(() => draftOf(spool));
  const [base, setBase] = useState(spool);  // what the draft is diffed against: the spool, or as weighed since
  const [armed, setArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));

  useEffect(() => {
    if (!armed) return undefined;
    const timer = setTimeout(() => setArmed(false), ARMED_MS);
    return () => clearTimeout(timer);
  }, [armed]);

  async function send(values) {
    if (busy) return;
    setBusy(true);
    let answer;
    try {
      answer = await run("spool", values);
    } finally {
      setBusy(false);
    }
    if (answer?.text && !answer.error) onDone();
  }

  function save() {
    const values = changedValues(draft, base);
    if (Object.keys(values).length === 1) return onDone();  // only the id: nothing changed
    return send(values);
  }

  function retire() {
    if (!armed) return setArmed(true);
    setArmed(false);
    return send({ id: String(spool.id), active: "0" });
  }

  const active = spool.active !== false;
  return (
    <Box class="bt-stock">
      <div class="bt-title">Катушка №{spool.id}</div>
      {active ? (
        <Weigh spool={spool} run={run} onWeighed={(fresh) => {  // the grams follow the scale, and are no edit to send
          setBase(fresh);
          set({ remaining_g: draftOf(fresh).remaining_g });
        }} />
      ) : null}
      <SpoolFields draft={draft} set={set} materials={inv?.materials} existing symbol={symbol} />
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
