import { spoolFill, spoolRadius } from "./slots.js";

/* A spool from above (plan 2026-12-03-print-tab-visual, «Слоты»): the whole disc in the spool's colour, faint, the
 * remaining disc over it, the rim and the hub. No colour: a dashed rim. size 56 or 28, the drawing scales. */
export function Spool({ slot, size = 56 }) {
  const color = slot?.color;
  return (
    <svg class="bt-spool" width={size} height={size} viewBox="0 0 56 56" aria-hidden="true">
      {color ? (
        <>
          <circle cx="28" cy="28" r="26" fill={color} opacity="0.25" />
          <circle cx="28" cy="28" r={spoolRadius(spoolFill(slot))} fill={color} />
          <circle class="bt-spool-rim" cx="28" cy="28" r="26" fill="none" stroke-width="1.5" />
          <circle class="bt-spool-hub" cx="28" cy="28" r="9" />
          <circle class="bt-spool-axle" cx="28" cy="28" r="4" />
        </>
      ) : <circle class="bt-spool-empty" cx="28" cy="28" r="25" fill="none" stroke-width="1.5" stroke-dasharray="4 4" />}
    </svg>
  );
}
