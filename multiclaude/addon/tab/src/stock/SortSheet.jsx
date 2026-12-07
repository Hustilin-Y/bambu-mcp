import { Icon } from "../ui/Icon.jsx";
import { Sheet } from "../ui/Sheet.jsx";
import { cls } from "../ui/cls.js";
import { SORTS } from "./stock.js";

/* The list's order (owner, 2026-12-04): four rows, the chosen one checked. A tap picks and closes. */
export function SortSheet({ open, value, onPick, onClose }) {
  return (
    <Sheet open={open} title="Сортировка" onClose={onClose}>
      <div class="bt-sort" role="radiogroup" aria-label="Сортировка">
        {SORTS.map(([key, name]) => (
          <button type="button" role="radio" key={key} aria-checked={String(key === value)}
            class={cls("bt-sort-row", key === value && "bt-sort-on")} onClick={() => onPick(key)}>
            <span>{name}</span>
            {key === value ? <Icon name="check" /> : null}
          </button>
        ))}
      </div>
    </Sheet>
  );
}
