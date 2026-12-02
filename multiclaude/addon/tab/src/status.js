/* The header's line from the pushed state: legacy's state labels (legacy-print.js STATES), and the outage. */

const STATES = {
  IDLE: "Свободен", RUNNING: "Печатает", PAUSE: "На паузе", PREPARE: "Готовится", FINISH: "Готово",
  FAILED: "Ошибка", UNKNOWN: "Нет данных",
};

export function headerLine(state) {
  const down = state?.down || null;
  if (!state?.snapshot) return { label: "Загрузка…", down };
  const gcode = state.snapshot.status?.gcode_state || "UNKNOWN";
  return { label: STATES[gcode] || gcode, down };
}
