import { cls } from "./cls.js";

/* A segmented control: items [{id, label}], the chosen value, onChange(id). Pressing the chosen one again
 * still calls onChange (a refresh, as the legacy control did). */
export function Segments({ items, value, onChange, label }) {
  return (
    <div class="bt-segs" role="tablist" aria-label={label}>
      {items.map((item) => (
        <button type="button" role="tab" key={item.id} aria-selected={String(item.id === value)}
          class={cls("bt-seg", item.id === value && "bt-seg-on")} onClick={() => onChange(item.id)}>
          {item.label}
        </button>
      ))}
    </div>
  );
}
