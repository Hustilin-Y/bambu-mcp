import { cls } from "./cls.js";

/* A quiet tab row under a screen's header (an underline, not a fill): items [{id, label, count, alert}], the chosen
 * value, onChange(id). The «!» of an item shows from any other tab. */
export function SubTabs({ items, value, onChange, label }) {
  return (
    <div class="bt-subtabs" role="tablist" aria-label={label}>
      {items.map((item) => (
        <button type="button" role="tab" key={item.id} aria-selected={String(item.id === value)}
          class={cls("bt-subtab", item.id === value && "bt-subtab-on")} onClick={() => onChange(item.id)}>
          {item.label}
          {item.count ? <span class="bt-subtab-count">{item.count}</span> : null}
          {item.alert ? <span class="bt-subtab-mark" aria-label="требует внимания">!</span> : null}
        </button>
      ))}
    </div>
  );
}
