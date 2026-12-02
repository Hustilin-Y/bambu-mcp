import { useContext } from "preact/hooks";
import { Tab } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { cls } from "../ui/cls.js";
import { Picture } from "../ui/Picture.jsx";

/* The status card (design 2026-11-28, 15.4): the last camera frame (a tap asks a new one), the state's word,
 * progress, what next, the codes small, and the buttons in one equal row with Стоп apart in red. Pause is a POST,
 * Продолжить presses the service's own button, Печатать asks the service to prepare (its buttons follow). */
export function Hero({ v }) {
  const { actions } = useContext(Tab);
  const h = v.hero;
  const resume = v.resume ? { message_id: String(v.resume.message_id), index: String(v.resume.index) } : {};
  const buttons = [
    ...h.actions.map((b) => (b === "pause"
      ? <Act key="pause" action="pause" kind="primary" icon="pause">Пауза</Act>
      : <Act key="resume" action="confirm" values={resume} kind="primary" icon="play">Продолжить</Act>)),
    h.print ? (
      <Act key="print" action="prepare" values={{ job_id: String(h.print.job_id), plate: String(h.print.plate) }} kind="primary"
        icon="print" off={v.confirmOpen}>Печатать {h.print.name}</Act>
    ) : null,
    v.down ? null : <Act key="camera" action="camera" icon="camera">Снимок</Act>,
    h.stop ? <Act key="stop" action="stop" kind="danger" icon="stop">Стоп</Act> : null,
  ].filter(Boolean);
  return (
    <div class={cls("bt-card", "bt-hero", `bt-tone-${h.tone}`)}>
      {v.camera ? (
        <button type="button" class="bt-frame-tap" aria-label="Новый снимок" disabled={Boolean(v.down) || actions.waits("camera")}
          onClick={() => actions.ask("camera")}>
          <Picture file={v.camera} label="Снимок" />
        </button>
      ) : null}
      <div class="bt-hero-head">
        <span class="bt-dot" />
        <span class="bt-word">{h.word}</span>
        {h.progress != null ? <span class="bt-percent">{h.progress}%</span> : null}
      </div>
      {h.progress != null ? <div class="bt-bar"><span class="bt-bar-fill" style={{ width: `${Math.max(0, Math.min(100, h.progress))}%` }} /></div> : null}
      {h.line ? <div class="bt-hero-line">{h.line}</div> : null}
      {h.detail ? <div class="bt-sub">{h.detail}</div> : null}
      {h.codes.length ? <div class="bt-sub bt-codes">{h.codes.join(", ")}</div> : null}
      {buttons.length ? <div class="bt-hero-actions" style={{ gridTemplateColumns: `repeat(${buttons.length}, minmax(0, 1fr))` }}>{buttons}</div> : null}
    </div>
  );
}
