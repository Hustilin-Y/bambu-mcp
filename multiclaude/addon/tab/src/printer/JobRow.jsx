import { useContext } from "preact/hooks";
import { money } from "../format.js";
import { Tab } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { Button } from "../ui/Button.jsx";
import { Picture } from "../ui/Picture.jsx";
import { jobNumbers, printable } from "./printer.js";

/* A slim job row (design 2026-11-28, 15.4): thumbnail, name (opens the job's detail), status, numbers, one primary
 * button: Печать (the first plate) or Открыть, and why it waits or cannot print. */
export function JobRow({ j, v }) {
  const { actions, open } = useContext(Tab);
  const thumb = v.thumbs[`plate:${j.id}:${j.plates[0]?.index}`];
  const numbers = jobNumbers(j, v.symbol, money);
  const show = () => open("job", j.id);
  const canPrint = printable(j);
  const reason = actions.preparing(j.id) ? (j.onServer ? "Готовлю печать…" : "Готовлю печать… (будит ПК)")
    : canPrint && j.printBlocked ? j.printBlocked : null;
  return (
    <div class="bt-card bt-job">
      <div class="bt-line">
        {thumb ? <Picture file={thumb} label={j.name} variant="row" /> : <div class="bt-thumb bt-placeholder" />}
        <div class="bt-row-text">
          <button type="button" class="bt-row-title" onClick={show}>{j.name}</button>
          <span class="bt-sub">{j.statusLabel} · №{j.id}</span>
          {numbers ? <span class="bt-sub">{numbers}</span> : null}
        </div>
        {canPrint ? (
          <Act action="prepare" values={{ job_id: String(j.id), plate: String(j.plates[0].index) }} kind="primary" icon="print"
            off={Boolean(j.printBlocked)}>Печать</Act>
        ) : <Button kind="primary" onClick={show}>Открыть</Button>}
      </div>
      {reason ? <div class="bt-note">{reason}</div> : null}
    </div>
  );
}
