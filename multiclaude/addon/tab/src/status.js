/* The header's line from the pushed state: «Принтер»'s state labels (printer.js STATES), and the outage. */

import { STATES } from "./printer/printer.js";

export function headerLine(state) {
  const down = state?.down || null;
  if (!state?.snapshot) return { label: "Загрузка…", down };
  const gcode = state.snapshot.status?.gcode_state || "UNKNOWN";
  return { label: STATES[gcode] || gcode, down };
}
