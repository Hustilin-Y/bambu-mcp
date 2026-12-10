import { useContext, useEffect, useMemo, useRef, useState } from "preact/hooks";
import { elapsed } from "../format.js";
import { printerView } from "../printer/printer.js";
import { Tab } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { Picture } from "../ui/Picture.jsx";
import { DERIVED_NOTES, barPlate, canPrint, detailJob, modelsOf, plateNumbers } from "./detail.js";
import { Flow } from "./Flow.jsx";
import { createViewer } from "./opened.js";
import { Viewer } from "./Viewer.jsx";

/* A job (from «Принтер») or a model (from «Модели») in a screen of its own, the 3D viewer on top (design 2026-11-28,
 * 15.5): Telegram's back button closes it (from full screen it leaves full screen first), «‹ Назад» without one.
 * detail: {kind: "job" | "model", id}. */
export function Detail({ detail, onClose }) {
  const { api, host, state, catalog } = useContext(Tab);
  const [, setTick] = useState(0);
  const top = useRef(null);
  const viewer = useMemo(() => createViewer({
    request: api.request, file: host.file, release: (key) => host.file?.release?.(key), changed: () => setTick((n) => n + 1),
    makeCanvas: () => {
      const canvas = globalThis.document.createElement("canvas");
      canvas.className = "bt-canvas";
      return canvas;
    },
  }), []);
  const v = printerView(state);
  const models = modelsOf(catalog.get().list, v.tasks);  // the catalog as «Модели» last read it
  const job = detailJob(v.jobs, detail);
  const model = detail.kind === "model" ? (models || []).find((m) => m.id === detail.id) || null : null;

  useEffect(() => {
    if (detail.kind === "job") {
      if (job?.model_id) viewer.openModel(job.model_id, job.name, false, v.modelFiles);
    } else {
      viewer.openModel(detail.id, model?.name || "", Boolean(model?.has_png), v.modelFiles);
    }
    top.current?.scrollIntoView?.({ block: "start" });
    host.back?.(() => (viewer.get()?.full ? viewer.fullScreen(false) : onClose()));
    return () => {
      viewer.close();
      host.back?.(null);
    };
  }, [detail.kind, detail.id]);

  useEffect(() => {
    viewer.sync(v.modelFiles, v.bed);
    viewer.follow(job, v.modelFiles);
  }, [state]);

  const opened = viewer.get();
  const listed = opened?.mode === "model" ? (models || []).find((m) => m.id === opened.id) || null : null;
  return (
    <div class="bt-detail" ref={top}>
      {!host.back ? <button type="button" class="bt-link" onClick={onClose}>‹ Назад</button> : null}
      <Viewer viewer={viewer} job={job} model={model} v={v}>
        {listed ? <ModelActions m={listed} v={v} /> : null}
      </Viewer>
      {job ? <JobCard j={job} v={v} shownPlate={opened?.plate} /> : detail.kind === "job" ? <p class="bt-note">Задания больше нет в списке.</p> : null}
    </div>
  );
}

/* The job's card: status, why it cannot print, plates with their buttons and slicer pictures, the flow, the bar. */
function JobCard({ j, v, shownPlate }) {
  const printing = canPrint(j, v);
  return (
    <div class="bt-card bt-group">
      <div class="bt-title">{j.name}</div>
      <div class="bt-sub">{j.statusLabel} · №{j.id}</div>
      {j.status === "sliced" && j.printBlocked ? <div class="bt-note">{j.printBlocked}</div> : null}
      {j.status === "sliced" ? <div class="bt-sub">{j.onServer ? "печать без ПК" : "печать разбудит ПК"}</div> : null}
      {j.plates.length ? (
        <div class="bt-plates">
          {j.plates.map((p) => {
            const values = { job_id: String(j.id), plate: String(p.index) };
            const picture = v.plates[`${j.id}:${p.index}`];
            return (
              <div key={p.index}>
                <div class="bt-plate-row">
                  <div class="bt-plate-num">{p.index}</div>
                  <div class="bt-row-text">
                    <span class="bt-title">Стол {p.index}</span>
                    <span class="bt-sub">{plateNumbers(p, v.symbol)}</span>
                  </div>
                  {p.picture ? <Act action="plate" values={values} off={Boolean(v.down)} icon="image" aria={`Превью слайсера, стол ${p.index}`} /> : null}
                  {printing ? <Act action="prepare" values={values} kind="primary" off={Boolean(j.printBlocked)} icon="print" aria={`Печатать стол ${p.index}`} /> : null}
                </div>
                {picture ? <Picture file={picture} label="Превью слайсера" class="bt-plate-picture" /> : null}
              </div>
            );
          })}
        </div>
      ) : null}
      <Flow j={j} v={v} />
      {printing && j.plates.length ? <PrintBar j={j} v={v} shownPlate={shownPlate} /> : null}
    </div>
  );
}

/* The job's main action at the bottom of its card (design: variant C): print the plate the viewer shows. */
function PrintBar({ j, v, shownPlate }) {
  const shown = barPlate(j, shownPlate);
  const p = j.plates.find((x) => x.index === shown);
  const values = { job_id: String(j.id), plate: String(shown) };
  return (
    <div class="bt-actionbar">
      {p.picture ? <Act action="plate" values={values} off={Boolean(v.down)} icon="image" aria="Превью слайсера" /> : null}
      <Act action="prepare" values={values} kind="primary" class="bt-bar-main" off={Boolean(j.printBlocked)} icon="print">
        {j.plates.length > 1 ? `Печатать стол ${shown}` : "Печатать"}
      </Act>
    </div>
  );
}

/* Under an opened model: build it on the PC, make a job, or say who builds it, and the task's state. */
function ModelActions({ m, v }) {
  if (!m.next) return null;
  const t = m.task;
  const building = t?.state === "running";
  const off = building || Boolean(v.down);
  return (
    <div class="bt-group">
      {building ? <p class="bt-note">{t.kind === "build" ? `Сборка… ${elapsed(t.elapsed_s)}` : "Создаю задание…"}</p> : null}
      {t?.state === "failed" ? <p class="bt-note bt-note-warn">{t.error || "не получилось"}</p> : null}
      {t?.state === "failed" && t.log_tail ? <details><summary>Подробнее</summary><pre class="bt-log">{t.log_tail}</pre></details> : null}
      {t?.state === "done" && t.job_id ? <p class="bt-note">Задание j{t.job_id} создано, оно в списке заданий.</p> : null}
      {m.next === "assistant" ? <p class="bt-note">Нет файла для печати. Собрать для печати можно через ассистента.</p> : null}
      {m.next === "derived" ? <p class="bt-note">Нет файла для печати. {DERIVED_NOTES[m.derived]}</p> : null}
      {m.next === "build" ? <p class="bt-note">Нет файла для печати.</p> : null}
      {m.next === "build" ? <Act action="build" values={{ model: m.id }} off={off}>🛠 Собрать на ПК</Act> : null}
      {m.next === "job" ? <Act action="job" values={{ model: m.id }} kind="primary" off={off}>➕ Создать задание</Act> : null}
    </div>
  );
}
