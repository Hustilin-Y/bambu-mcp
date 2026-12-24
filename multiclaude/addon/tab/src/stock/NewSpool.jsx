import { useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Sheet } from "../ui/Sheet.jsx";
import { SpoolFields } from "./Form.jsx";
import { addedNumber, changedValues, firstMaterial, newSpoolDefaults } from "./stock.js";

/* «+ Новая катушка» in a sheet: the form starts on the newest spool's material with that material's defaults, a
 * material picked later brings its own. After «Добавить» the big «№N» to write on the spool, «Готово» closes. */
export function NewSpool({ inv, symbol, run, onDone }) {
  const [draft, setDraft] = useState(() => newSpoolDefaults(inv, firstMaterial(inv)));
  const [number, setNumber] = useState(null);
  const [busy, setBusy] = useState(false);
  // One spool per sheet: «Добавить» again after an answer that came too late is the same request.
  const [key] = useState(() => globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`);
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));

  function pickMaterial(key) {
    const fresh = newSpoolDefaults(inv, key);  // brand, price and weight of the newest spool of that material
    set({ material: key, brand: fresh.brand, price: fresh.price, net_g: fresh.net_g });
  }

  async function add() {
    if (busy) return;
    setBusy(true);
    let answer;
    try {
      answer = await run("spool", { ...changedValues(draft, null), key });
    } finally {
      setBusy(false);
    }
    if (!answer?.text || answer.error) return;
    const made = addedNumber(answer.text);
    if (made) setNumber(made); else onDone();
  }

  return (
    <Sheet open title="Новая катушка" onClose={onDone}>
      {number ? (
        <div class="bt-sheet-body bt-done">
          <div class="bt-number">№{number}</div>
          <p>Напиши №{number} на катушке.</p>
          <Button onClick={onDone}>Готово</Button>
        </div>
      ) : (
        <div class="bt-sheet-body">
          <fieldset class="bt-fieldset bt-stock" disabled={busy} aria-label="Новая катушка">
            <SpoolFields draft={draft} set={set} materials={inv?.materials} symbol={symbol} onMaterial={pickMaterial} />
          </fieldset>
          <Button disabled={busy} onClick={add}>Добавить</Button>
        </div>
      )}
    </Sheet>
  );
}
