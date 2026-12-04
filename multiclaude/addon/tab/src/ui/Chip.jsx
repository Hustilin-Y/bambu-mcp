import { cls } from "./cls.js";

/* A toggle chip (a filter): on shows it chosen. toggle false: a chip that opens something (no aria-pressed). */
export function Chip({ on = false, toggle = true, class: className, children, ...rest }) {
  return (
    <button type="button" class={cls("bt-chip", on && "bt-chip-on", className)} aria-pressed={toggle ? String(on) : undefined} {...rest}>
      {children}
    </button>
  );
}
