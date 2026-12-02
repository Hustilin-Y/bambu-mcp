import { useContext } from "preact/hooks";
import { money } from "../format.js";
import { Tab } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { JobThumb, jobReason } from "./JobCard.jsx";
import { jobNumbers, printable } from "./printer.js";

/* A job row (v3): thumbnail, name, «<status> · №id», numbers, then a compact «Печать» for a ready job or a
 * chevron. The whole row opens the detail, the button keeps its own tap. */
export function JobRow({ j, v }) {
  const { actions, open } = useContext(Tab);
  const numbers = jobNumbers(j, v.symbol, money);
  const show = () => open("job", j.id);
  const canPrint = printable(j);
  const reason = jobReason(j, actions, canPrint);
  return (
    <div class="bt-card bt-job" role="button" tabIndex={0} onClick={show}
      onKeyDown={(e) => { if (e.key === "Enter") show(); }}>
      <JobThumb j={j} v={v} />
      <div class="bt-row-text">
        <span class="bt-row-title">{j.name}</span>
        <span class="bt-sub">{j.statusLabel} · №{j.id}</span>
        {numbers ? <span class="bt-sub">{numbers}</span> : null}
        {reason ? <span class="bt-reason">{reason}</span> : null}
      </div>
      {canPrint ? (
        <span class="bt-job-act" onClick={(e) => e.stopPropagation()}>
          <Act action="prepare" values={{ job_id: String(j.id), plate: String(j.plates[0].index) }} kind="primary"
            class="bt-compact" off={Boolean(j.printBlocked)}>Печать</Act>
        </span>
      ) : <span class="bt-chevron" aria-hidden="true">›</span>}
    </div>
  );
}
