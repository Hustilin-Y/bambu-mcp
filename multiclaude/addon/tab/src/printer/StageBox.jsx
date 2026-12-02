import { useContext } from "preact/hooks";
import { Tab } from "../tab.js";
import { cls } from "../ui/cls.js";
import { Icon } from "../ui/Icon.jsx";
import { stageKind } from "./stage.js";

/* The status card's stage (plan 2026-12-03-print-tab-visual): the last camera frame (a tap asks a new one) or an
 * empty plate, the nozzle and bed chips over it, the camera button that flips to the frame and back. PR 3 puts
 * the 3D modes in the same box. */
export function StageBox({ v, flipped, onFlip }) {
  const { actions, pictures } = useContext(Tab);
  const kind = stageKind(v, Date.now() / 1000, flipped);
  const got = kind === "frame" ? pictures.get(v.camera.key) : null;
  const down = Boolean(v.down);
  return (
    <div class="bt-stage">
      {kind === "frame" && got?.status === "ready" ? (
        <button type="button" class="bt-stage-frame" aria-label="Новый снимок" disabled={down || actions.waits("camera")}
          onClick={() => actions.ask("camera")}>
          <img src={got.url} alt="Снимок с камеры" />
        </button>
      ) : <div class="bt-plate" aria-hidden="true"><div class="bt-plate-top" /></div>}
      {kind === "frame" && got && got.status !== "ready" ? <span class="bt-stage-note">{got.status === "loading" ? "Загружаю снимок…" : "Снимок не загрузился"}</span> : null}
      <Chip where="bt-chip-nozzle" icon="nozzle" value={v.chips?.nozzle} dim={down} />
      <Chip where="bt-chip-bed" icon="bed" value={v.chips?.bed} dim={down} />
      <button type="button" class={cls("bt-stage-cam", kind === "frame" && "bt-on")} aria-label="Снимок с камеры"
        aria-pressed={String(kind === "frame")} disabled={down || !v.camera} onClick={onFlip}>
        <Icon name="camera" />
      </button>
    </div>
  );
}

function Chip({ where, icon, value, dim }) {
  if (!value) return null;
  return (
    <span class={cls("bt-chip-over", where, dim && "bt-dim")}>
      <Icon name={icon} />
      <b>{value.value}</b>
      <small>{value.unit}</small>
    </span>
  );
}
