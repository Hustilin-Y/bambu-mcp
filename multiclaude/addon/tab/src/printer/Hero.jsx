import { usePageState } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { cls } from "../ui/cls.js";
import { Icon } from "../ui/Icon.jsx";
import { Picture } from "../ui/Picture.jsx";
import { displayKind } from "./stage.js";
import { StageBox, useStage } from "./StageBox.jsx";
import { Bar } from "./StatusStrip.jsx";

/* The status card (plan 2026-12-03-print-tab-visual): the stage, the running job's row (thumbnail, percent, time
 * left, layer) or the state's word, and the buttons in one row: the primary, «Снимок», Стоп as an icon apart.
 * Pause is a POST, Продолжить presses the service's own button, Печатать asks the service to prepare (its buttons
 * follow), as step 4 had them. The label goes along: the same button is Пауза once the print runs again. «Снимок» asks a new frame and turns the stage to it. */
export function Hero({ v }) {
  const [flipped, setFlipped] = usePageState("printer.stageFrame", false);
  const stage = useStage(v);
  const h = v.hero;
  const t = v.task;
  const resume = v.resume ? { message_id: String(v.resume.message_id), index: String(v.resume.index), label: v.resume.label } : {};
  const buttons = [
    ...h.actions.map((b) => (b === "pause"
      ? { col: "1fr", el: <Act key="pause" action="pause" kind="primary" icon="pause">Пауза</Act> }
      : { col: "1fr", el: <Act key="resume" action="confirm" values={resume} kind="primary" icon="play">Продолжить</Act> })),
    h.print ? {
      col: "1fr",
      el: <Act key="print" action="prepare" values={{ job_id: String(h.print.job_id), plate: String(h.print.plate) }} kind="primary"
        icon="print" off={v.confirmOpen}>Печатать {h.print.name}</Act>,
    } : null,
    v.down ? null : { col: "1fr", el: <Act key="camera" action="camera" icon="camera" then={() => setFlipped(displayKind(v, Date.now() / 1000, false, stage.get().threeD) !== "frame")}>Снимок</Act> },
    h.stop ? { col: "64px", el: <Act key="stop" action="stop" kind="danger" icon="stop" aria="Стоп" class="bt-stop" /> } : null,
  ].filter(Boolean);
  const cols = buttons.length === 1 ? "1fr" : buttons.map((b) => b.col).join(" ");
  return (
    <div class={cls("bt-card", "bt-status", `bt-tone-${h.tone}`)}>
      <StageBox v={v} stage={stage} flipped={flipped} onFlip={() => setFlipped(!flipped)} />
      <div class="bt-task">
        {t.thumb ? <Picture file={t.thumb} label={t.title || "Задание"} variant="row" />
          : <div class="bt-thumb bt-placeholder"><Icon name="cube" /></div>}
        <div class="bt-task-text">
          {t.title ? <span class="bt-task-title">{t.title}</span> : null}
          {t.percent != null ? (
            <>
              <div class="bt-task-line">
                <span class="bt-percent">{t.percent}<small>%</small></span>
                {t.left ? <span class="bt-left">{t.left}</span> : null}
              </div>
              <Bar percent={t.percent} />
            </>
          ) : <span class="bt-word">{t.word}</span>}
          {t.percent != null && t.word && h.tone !== "run" ? <span class="bt-word-small">{t.word}</span> : null}
          {t.layer ? <span class="bt-small">{t.layer}</span> : null}
          {t.line ? <span class="bt-sub">{t.line}</span> : null}
          {h.detail && !t.title ? <span class="bt-sub">{h.detail}</span> : null}
          {t.codes.length ? <span class="bt-small bt-codes">{t.codes.join(", ")}</span> : null}
        </div>
      </div>
      {buttons.length ? <div class="bt-actions" style={{ gridTemplateColumns: cols }}>{buttons.map((b) => b.el)}</div> : null}
    </div>
  );
}
