import { Button } from "../ui/Button.jsx";
import { Sheet } from "../ui/Sheet.jsx";
import { SpoolFields } from "./Form.jsx";
import { LinePicker } from "./LinePicker.jsx";

/* «Изменить» (owner, 2026-12-04): the spool's own fields, then its line in the knowledge base, then «Сохранить».
 * The drafts are the card's (draft, set, kb, setKb). Every control is off while a save is in flight: a save
 * starts the drafts again from its answer, typing meanwhile would be lost. Without the card (still loading
 * or failed) the line part shows that, the spool's fields still save. */
export function EditSheet({ open, title, draft, set, kb, setKb, card, cardError, onRetry, materials, symbol, view, busy, onSave, onClose }) {
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <div class="bt-sheet-body">
        <fieldset class="bt-fieldset bt-stock" disabled={busy} aria-label="Катушка">
          <SpoolFields draft={draft} set={set} materials={materials} existing symbol={symbol} />
        </fieldset>
        {card && kb ? <LinePicker kb={kb} set={setKb} card={card} view={view} busy={busy} />
          : cardError ? (
            <div class="bt-group">
              <p class="bt-error">{cardError}</p>
              <Button kind="plain" onClick={onRetry}>Повторить</Button>
            </div>
          ) : <p class="bt-stock-loading">Загружаю карточку…</p>}
        <Button disabled={busy} onClick={onSave}>Сохранить</Button>
      </div>
    </Sheet>
  );
}
