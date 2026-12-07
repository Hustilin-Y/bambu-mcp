import { cls } from "../ui/cls.js";

/* The compact status on «Слоты» and «История» (owner, 2026-12-02): what prints or the state's word, percent and
 * time left, the bar. No buttons: they live on «Задания». */
export function StatusStrip({ v }) {
  const s = v.strip;
  return (
    <div class={cls("bt-card", "bt-strip", `bt-tone-${v.hero.tone}`)} role="status">
      <div class="bt-strip-row">
        <span class="bt-strip-title">{s.title}</span>
        {s.right ? <span class="bt-strip-right">{s.right}</span> : null}
      </div>
      {s.percent != null ? <Bar percent={s.percent} /> : null}
    </div>
  );
}

export function Bar({ percent, color }) {
  const width = `${Math.max(0, Math.min(100, percent))}%`;
  return <div class="bt-bar"><span class="bt-bar-fill" style={color ? { width, background: color } : { width }} /></div>;
}
