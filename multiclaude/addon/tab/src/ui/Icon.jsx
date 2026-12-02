/* An icon from icons.js, hidden from screen readers: the button keeps its words or its aria-label. */
export function Icon({ name }) {
  return <span class={`bt-icon bt-i-${name}`} aria-hidden="true" />;
}
