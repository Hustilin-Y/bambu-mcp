import { useContext } from "preact/hooks";
import { money } from "../format.js";
import { Tab } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { Button } from "../ui/Button.jsx";
import { Icon } from "../ui/Icon.jsx";
import { jobNumbers, printable } from "./printer.js";

/* The first ready job as a large card (plan 2026-12-03-print-tab-visual, «Задания»): its first plate's picture on
 * the stage background, the name and numbers, why it waits, and «Печать». The picture and the name open the
 * detail. */
export function JobCard({ j, v }) {
  const { actions, open, pictures } = useContext(Tab);
  const thumb = v.thumbs[`plate:${j.id}:${j.plates[0]?.index}`];
  const got = thumb ? pictures.get(thumb.key) : null;
  const numbers = jobNumbers(j, v.symbol, money);
  const show = () => open("job", j.id);
  const canPrint = printable(j);
  const reason = jobReason(j, actions, canPrint);
  return (
    <div class="bt-card bt-job-card">
      <button type="button" class="bt-job-picture" onClick={show} aria-label={`Открыть ${j.name}`}>
        {got?.status === "ready" ? <img src={got.url} alt="" /> : <div class="bt-plate bt-plate-small" aria-hidden="true"><div class="bt-plate-top" /></div>}
      </button>
      <div class="bt-job-body">
        <div class="bt-row-text">
          <button type="button" class="bt-row-title bt-job-name" onClick={show}>{j.name}</button>
          <span class="bt-sub">{[j.statusLabel, numbers].filter(Boolean).join(" · ")}</span>
          {reason ? <span class="bt-reason">{reason}</span> : null}
        </div>
        {canPrint ? (
          <Act action="prepare" values={{ job_id: String(j.id), plate: String(j.plates[0].index) }} kind="primary" icon="print"
            off={Boolean(j.printBlocked)}>Печать</Act>
        ) : <Button kind="primary" onClick={show}>Открыть</Button>}
      </div>
    </div>
  );
}

/* Why a job waits or cannot print, as step 4's row had it. */
export function jobReason(j, actions, canPrint) {
  if (actions.preparing(j.id)) return j.onServer ? "Готовлю печать…" : "Готовлю печать… (будит ПК)";
  return canPrint && j.printBlocked ? j.printBlocked : null;
}

export function JobThumb({ j, v }) {
  const { pictures } = useContext(Tab);
  const thumb = v.thumbs[`plate:${j.id}:${j.plates[0]?.index}`];
  const got = thumb ? pictures.get(thumb.key) : null;
  return got?.status === "ready"
    ? <div class="bt-thumb bt-thumb-64"><img src={got.url} alt="" /></div>
    : <div class="bt-thumb bt-thumb-64 bt-placeholder"><Icon name="cube" /></div>;
}
