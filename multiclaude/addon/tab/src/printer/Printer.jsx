import { useContext, useEffect, useMemo, useState } from "preact/hooks";
import { Capabilities } from "../Capabilities.jsx";
import { grams, money } from "../format.js";
import { Tab } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { SubTabs } from "../ui/SubTabs.jsx";
import { Dry } from "./Dry.jsx";
import { Hero } from "./Hero.jsx";
import { JobRow } from "./JobRow.jsx";
import { createThumbs, printerView } from "./printer.js";
import { Slots } from "./Slots.jsx";
import { loadSubtab, saveSubtab, subtabItems } from "./subtabs.js";

/* «Принтер» (print tab v2, step 4, layout variant B): the outage and the service's notes, the status card always on
 * top, then «Задания», «Слоты» or «История» under a quiet tab row. Texts and actions as the legacy page had them. */
export function Printer() {
  const { api, state, go } = useContext(Tab);
  const [tab, setTab] = useState(loadSubtab);
  const [picked, setPicked] = useState(null);
  const [allHistory, setAllHistory] = useState(false);
  const thumbs = useMemo(() => createThumbs((names) => api.request("thumbs", { names: names.join(",") })), []);
  const v = printerView(state);

  useEffect(() => { if (!v.loading) thumbs.ask(v); }, [state]);

  function choose(id) {
    setTab(id);
    saveSubtab(id);
    setPicked(null);  // a picked slot and its picker reset with the tab
  }

  const head = [
    v.down ? <p class="bt-banner" key="down">{v.down}</p> : null,
  ];
  if (v.loading) {
    return (
      <div class="bt-printer">
        {head}
        <div class="bt-card bt-skeleton" aria-hidden="true" />
        <div class="bt-subtabs bt-skeleton-row" aria-hidden="true" />
        <div class="bt-card bt-skeleton" aria-hidden="true" />
      </div>
    );
  }
  return (
    <div class="bt-printer">
      {head}
      <Hero v={v} />
      {v.notes.map((n, i) => <p class="bt-card bt-pre" key={i}>{n}</p>)}
      <SubTabs items={subtabItems(v)} value={tab} onChange={choose} label="Принтер" />
      {tab === "jobs" ? <Jobs v={v} go={go} /> : null}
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
  const ready = v.jobs.filter((j) => j.status === "sliced");
  const working = v.jobs.filter((j) => j.status !== "sliced");
  return (
    <>
      {ready.length ? <Section title="Готово к печати">{ready.map((j) => <JobRow key={j.id} j={j} v={v} />)}</Section> : null}
      {working.length ? <Section title="В работе">{working.map((j) => <JobRow key={j.id} j={j} v={v} />)}</Section> : null}
    </>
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

function Section({ title, children }) {
  return (
    <div class="bt-group">
      <div class="bt-section-head">{title}</div>
      {children}
    </div>
  );
}
