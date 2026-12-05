import { useEffect, useRef, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Chip } from "../ui/Chip.jsx";
import { Field } from "../ui/Field.jsx";
import { Sheet } from "../ui/Sheet.jsx";
import { linkValues } from "./stock.js";

const blank = (spool) => ({ url: "", colour: spool?.colour_slug || "", net_g: "", manual: false });

/* «Добавить ссылку» (plan 2026-12-05-prices, Task 7): the product page's URL (pasted), the colour (the spool's,
 * or «любой»), the grams in the pack when the line's own do not fit, and «Только вручную» for a shop that blocks
 * checks. The service's refusal (a hotline group page, a duplicate, a private address) shows under the form and
 * the sheet stays open. onAdded(answer) after the service took the link: its first check runs in the background.
 * One add per press. */
export function LinkSheet({ open, spool, run, onAdded, onClose }) {
  const [form, setForm] = useState(() => blank(spool));
  const [note, setNote] = useState(null);
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);  // the double-tap guard: state is stale for a second tap in the same frame
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  useEffect(() => {
    if (!open) return;
    setForm(blank(spool));
    setNote(null);
  }, [open]);

  async function add() {
    if (sending.current) return;  // a double tap is not a second link
    const values = linkValues(form, spool);
    if (values.error) {
      setNote(values.error);
      return;
    }
    sending.current = true;
    setBusy(true);
    let answer;
    try {
      answer = await run("pricelink", values);
    } finally {
      sending.current = false;
      setBusy(false);
    }
    if (answer?.error) setNote(answer.error);
    else if (answer?.text) onAdded(answer);
  }

  const colour = spool?.colour_slug || "";
  return (
    <Sheet open={open} title="Добавить ссылку" onClose={onClose}>
      <fieldset class="bt-fieldset bt-sheet-body" disabled={busy} aria-label="Ссылка на товар">
        <Field label="Ссылка на товар" type="url" inputMode="url" placeholder="https://" value={form.url} autoFocus
          hint="Страница конкретного товара в магазине или на hotline, не группа цветов"
          onInput={(e) => set({ url: e.currentTarget.value })} />
        <div class="bt-group">
          <span class="bt-field-label">Цвет</span>
          <div class="bt-chips" role="group" aria-label="Цвет">
            {colour ? <Chip on={form.colour === colour} onClick={() => set({ colour })}>{colour}</Chip> : null}
            <Chip on={form.colour === ""} onClick={() => set({ colour: "" })}>любой</Chip>
          </div>
        </div>
        <Field label="Граммы в упаковке" inputMode="numeric" placeholder="как в линейке" value={form.net_g}
          hint="Только если в магазине другая упаковка" onInput={(e) => set({ net_g: e.currentTarget.value })} />
        <div class="bt-group">
          <div class="bt-chips">
            <Chip on={form.manual} onClick={() => set({ manual: !form.manual })}>Только вручную</Chip>
          </div>
          <span class="bt-field-hint">Сервис не будет открывать страницу, цену вводишь сам</span>
        </div>
        {note ? <p class="bt-note bt-note-warn">{note}</p> : null}
        <Button disabled={busy} onClick={add}>Добавить</Button>
      </fieldset>
    </Sheet>
  );
}
