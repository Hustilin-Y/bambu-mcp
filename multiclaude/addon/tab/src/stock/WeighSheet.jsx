import { useEffect, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Sheet } from "../ui/Sheet.jsx";
import { cls } from "../ui/cls.js";
import { grossValue, tareLine, weighLine, weighNote, weighedSpool } from "./stock.js";

/* «Взвесить» (owner, 2026-12-04): the scale reading with the tare, in a sheet opened from «Обзор» or
 * «Взвешивания». The reading goes to the service, the answer's line shows under it and the sheet stays open.
 * onWeighed(spool, answer) gets the spool as the service now books it and the router's answer (its data.spool
 * is the fresh card). One weighing at a time. spool: the card's spool (its tare), else the list's. */
export function WeighSheet({ open, spool, run, onWeighed, onClose }) {
  const [gross, setGross] = useState("");
  const [note, setNote] = useState(null);  // {line, warn} after a press
  const [busy, setBusy] = useState(false);
  const before = weighLine(spool);

  useEffect(() => {
    if (!open) return;
    setGross("");
    setNote(null);
  }, [open]);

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
    <Sheet open={open} title="Взвесить" onClose={onClose}>
      <div class="bt-sheet-body" role="group" aria-label="Вес с катушкой, г">
        <span class="bt-field-label">Вес с катушкой, г</span>
        <div class="bt-line">
          <input class="bt-input" inputMode="decimal" placeholder="0" aria-label="Вес с катушкой, г" value={gross} autoFocus
            disabled={before.disabled} onInput={(e) => setGross(e.currentTarget.value)} />
          <Button disabled={before.disabled || busy} onClick={press}>Взвесить</Button>
        </div>
        {spool?.tare_g != null ? <p class="bt-note">{tareLine(spool)}</p> : null}
        {shown.line ? <p class={cls("bt-note", shown.warn && "bt-note-warn")}>{shown.line}</p> : null}
      </div>
    </Sheet>
  );
}
