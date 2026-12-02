import { useState } from "preact/hooks";
import { Act } from "../ui/Act.jsx";
import { cls } from "../ui/cls.js";
import { flowValues, variantLine } from "./detail.js";

/* The owner's slot and goal picks per job, kept while the page lives (across detail visits). */
const choices = new Map();

/* From a model to a print (design 2026-11-28, 14.7): the evaluation's progress, slot and goal, Нарезать and
 * Подобрать, and the variants with Выбрать. */
export function Flow({ j, v }) {
  const [, setTick] = useState(0);
  const parts = [];
  if (j.progress) {
    parts.push(<p class="bt-note" key="progress">Варианты {j.progress.done}/{j.progress.total}</p>,
      ...(j.progress.variants || []).map((x) => <div class="bt-sub" key={`p${x.n}`}>{variantLine(x, v.symbol)}</div>));
  }
  if (!j.canSlice) return parts;
  const touched = choices.get(j.id) || {};
  const { shown, sent } = flowValues(j, touched);
  const off = Boolean(v.down);
  const pick = (key, value) => {
    choices.set(j.id, { ...(choices.get(j.id) || {}), [key]: value });
    setTick((n) => n + 1);
  };
  const select = (key, label, empty, options) => (
    <select class="bt-input" aria-label={label} disabled={off} value={shown[key]} onChange={(event) => pick(key, event.currentTarget.value)}>
      <option value="">{empty}</option>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  parts.push(
    <div class="bt-grid2" key="selects">
      {select("slot", "Слот", "Слот по материалу", v.slotChoices)}
      {select("goal", "Цель", "Цель задания", v.goals.map((g) => ({ value: g.key, label: g.label })))}
    </div>,
    <div class={cls(j.canEvaluate ? "bt-grid2" : "bt-grid1")} key="run">
      <Act action="slice" values={sent} off={off} icon="slice">Нарезать</Act>
      {j.canEvaluate ? <Act action="evaluate" values={sent} off={off} icon="spark">Подобрать</Act> : null}
    </div>,
  );
  for (const x of j.variants || []) {
    parts.push(
      <div class="bt-line bt-wrap" key={`v${x.n}`}>
        <span class="bt-sub">{variantLine(x, v.symbol)}</span>
        {x.ok && !x.chosen ? <Act action="variant" values={{ job_id: String(j.id), n: String(x.n) }} off={off}>Выбрать</Act> : null}
      </div>,
    );
  }
  return parts;
}
