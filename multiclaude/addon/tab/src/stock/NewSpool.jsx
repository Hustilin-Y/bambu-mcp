import { useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Card } from "../ui/Card.jsx";
import { SpoolFields } from "./Form.jsx";
import { addedNumber, changedValues, firstMaterial, newSpoolDefaults } from "./stock.js";

/* «+ Новая катушка»: the form starts on the newest spool's material with that material's defaults, a material
 * picked later brings its own. After «Добавить» the big «№N» to write on the spool. */
export function NewSpool({ inv, symbol, run, onDone }) {
  const [draft, setDraft] = useState(() => newSpoolDefaults(inv, firstMaterial(inv)));
  const [number, setNumber] = useState(null);
  const [busy, setBusy] = useState(false);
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
      answer = await run("spool", changedValues(draft, null));
    } finally {
      setBusy(false);
    }
    if (!answer?.text || answer.error) return;
    const made = addedNumber(answer.text);
    if (made) setNumber(made); else onDone();
  }

  if (number) {
    return (
      <Card class="bt-done">
        <div class="bt-number">№{number}</div>
        <p>Напиши №{number} на катушке.</p>
        <Button onClick={onDone}>Готово</Button>
      </Card>
    );
  }
  return (
    <Card class="bt-stock">
      <div class="bt-title">Новая катушка</div>
      <SpoolFields draft={draft} set={set} materials={inv?.materials} symbol={symbol} onMaterial={pickMaterial} />
      <div class="bt-actions">
        <Button disabled={busy} onClick={add}>Добавить</Button>
      </div>
    </Card>
  );
}
