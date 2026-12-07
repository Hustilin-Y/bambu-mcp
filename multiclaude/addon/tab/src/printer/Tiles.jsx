import { cls } from "../ui/cls.js";

/* The six read-only telemetry tiles under the status card, «нет данных» where the printer has not said. While
 * down the last values stay, dimmed. */
export function Tiles({ v }) {
  return (
    <div class={cls("bt-stats", v.down && "bt-dim")}>
      {v.tiles.map((t) => (
        <div class="bt-stat" key={t.label}>
          <span class="bt-stat-label">{t.label}</span>
          {t.value == null ? <span class="bt-stat-none">нет данных</span> : (
            <span class="bt-stat-value">{t.value}{t.unit ? <small>{t.unit}</small> : null}</span>
          )}
        </div>
      ))}
    </div>
  );
}
