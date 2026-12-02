import { useContext, useState } from "preact/hooks";
import { Capabilities } from "../Capabilities.jsx";
import { grams, money } from "../format.js";
import { Tab, usePageState } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { SubTabs } from "../ui/SubTabs.jsx";
import { Dry } from "./Dry.jsx";
import { Hero } from "./Hero.jsx";
import { JobCard } from "./JobCard.jsx";
import { JobRow } from "./JobRow.jsx";
import { jobsLayout, printerView } from "./printer.js";
import { Slots } from "./Slots.jsx";
import { StatusStrip } from "./StatusStrip.jsx";
import { loadSubtab, saveSubtab, subtabItems } from "./subtabs.js";
import { Tiles } from "./Tiles.jsx";

/* «Принтер» (print tab v2, step 4, layout variant B, v3 look): the service's notes, the sub-tab row, then on
 * «Задания» the full status card (stage, task, buttons) with the telemetry tiles and the jobs, on «Слоты» and
 * «История» a compact status strip (owner, 2026-12-02). The outage banner is the shell's. */
export function Printer() {
  const { state, go } = useContext(Tab);
  const [tab, setTab] = useState(loadSubtab);
  const [picked, setPicked] = useState(null);
  const [allHistory, setAllHistory] = usePageState("printer.allHistory", false);
  const v = printerView(state);

  function choose(id) {
    setTab(id);
    saveSubtab(id);
    setPicked(null);  // a picked slot and its picker reset with the tab
  }

  if (v.loading) {
    return (
      <div class="bt-printer">
        <div class="bt-card bt-skeleton" aria-hidden="true" />
        <div class="bt-subtabs bt-skeleton-row" aria-hidden="true" />
        <div class="bt-card bt-skeleton" aria-hidden="true" />
      </div>
    );
  }
  return (
    <div class="bt-printer">
      {v.notes.map((n, i) => <p class="bt-card bt-pre" key={i}>{n}</p>)}
      <SubTabs items={subtabItems(v)} value={tab} onChange={choose} label="Принтер" />
      {tab === "jobs" ? (
        <>
          <Hero v={v} />
          <Tiles v={v} />
          <Jobs v={v} go={go} />
        </>
      ) : <StatusStrip v={v} />}
      {tab === "slots" ? (
        <>
          <Slots v={v} picked={picked} setPicked={setPicked} />
          <Dry v={v} />
        </>
      ) : null}
      {tab === "history" ? <History v={v} all={allHistory} onAll={() => setAllHistory(true)} /> : null}
    </div>
  );
}

function Jobs({ v, go }) {
  if (!v.jobs.length) {
    return (
      <div class="bt-group">
        <p class="bt-note">Нет заданий. Открой модель и нажми «Создать задание»</p>
        <Button kind="plain" onClick={() => go("models")}>К моделям</Button>
      </div>
    );
  }
  const { lead, rest } = jobsLayout(v.jobs);
  return (
    <div class="bt-group">
      {lead ? <JobCard j={lead} v={v} /> : null}
      {rest.map((j) => <JobRow key={j.id} j={j} v={v} />)}
    </div>
  );
}

function History({ v, all, onAll }) {
  const shown = all ? v.history : v.history.slice(0, 3);
  return (
    <>
      {v.history.length ? (
        <div class="bt-card">
          {shown.map((h, i) => (
            <div class="bt-hist" key={i}>
              <span>{h.name}</span>
              <span class="bt-sub">{[h.outcome, grams(h.grams) || h.gramsNote, money(h.cost, v.symbol)].filter(Boolean).join(" · ")}</span>
            </div>
          ))}
          {v.history.length > 3 && !all ? <button type="button" class="bt-link" onClick={onAll}>Вся история ▸</button> : null}
        </div>
      ) : <p class="bt-note">Печатей ещё не было.</p>}
      {v.truncated ? <p class="bt-note">Старые задания не поместились.</p> : null}
      <Capabilities />
    </>
  );
}
