import { cls } from "./cls.js";

/* A toggle chip (a filter): on shows it chosen. */
export function Chip({ on = false, class: className, children, ...rest }) {
  return (
    <button type="button" class={cls("bt-chip", on && "bt-chip-on", className)} aria-pressed={String(on)} {...rest}>
      {children}
    </button>
  );
}
