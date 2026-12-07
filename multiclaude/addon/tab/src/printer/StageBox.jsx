import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { NB } from "../format.js";
import { Tab, usePageState } from "../tab.js";
import { cls } from "../ui/cls.js";
import { Icon } from "../ui/Icon.jsx";
import { createStage, displayKind, rgbOf, stepChip } from "./stage.js";

/* The stage's 3D controller for the status card: made when «Задания» opens, destroyed when it closes (another
 * sub-tab, segment or a detail), so only one WebGL context ever lives. What it asked the router stays in the page. */
export function useStage(v) {
  const { api, host } = useContext(Tab);
  const [asked] = usePageState("printer.stageAsked", () => new Set());
  const [, redraw] = useState(0);
  const stage = useMemo(() => createStage({
    request: api.request, file: host.file, asked, changed: () => redraw((n) => n + 1),
    makeCanvas: () => {
      const canvas = globalThis.document.createElement("canvas");
      canvas.className = "bt-stage-canvas";
      return canvas;
    },
    reducedMotion: Boolean(globalThis.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches),
    colors: themeColors,
  }), []);
  useEffect(() => () => stage.destroy(), []);
  useEffect(() => { stage.update(v); });
  return stage;
}

/* The marker in the accent, the model's ghost toward the text colour (dark on a light bed, light on a dark one), read
 * from the tab's theme variables. */
function themeColors() {
  const root = globalThis.document?.querySelector(".bambu-tab");
  const style = root ? globalThis.getComputedStyle(root) : null;
  return {
    accent: rgbOf(style?.getPropertyValue("--bt-accent"), [0.14, 0.5, 0.8]),
    ghost: rgbOf(style?.getPropertyValue("--bt-text"), [0.5, 0.5, 0.5]),
  };
}

/* The status card's stage (plan 2026-12-03-print-tab-visual): the running job's toolpaths or its model cut at the
 * print's height in 3D, else the last camera frame (a tap asks a new one) or an empty plate. The nozzle and bed
 * chips over it, the camera button that turns it to the frame and back, «Траектории N МБ» for a big file. The 3D
 * view stops its marker while scrolled away, hidden or covered by the frame. */
export function StageBox({ v, stage, flipped, onFlip }) {
  const { actions, pictures } = useContext(Tab);
  const s = stage.get();
  const kind = displayKind(v, Date.now() / 1000, flipped, s.threeD);
  const threeD = kind === "paths" || kind === "model";
  const got = kind === "frame" ? pictures.get(v.camera.key) : null;
  const down = Boolean(v.down);
  const step = stepChip(v);
  const root = useRef(null);
  const box = useRef(null);
  const seen = useRef({ near: true, page: true, threeD });
  seen.current.threeD = threeD;

  useLayoutEffect(() => {
    if (threeD && box.current && s.canvas && box.current.firstChild !== s.canvas) box.current.replaceChildren(s.canvas);
  });

  /* Visible: the stage at least 10 % on screen, the page shown, Telegram active, the 3D view not covered. */
  const show = () => stage.setVisible(seen.current.threeD && seen.current.near && seen.current.page);
  useEffect(show, [threeD]);
  useEffect(() => {
    const doc = globalThis.document;
    const webApp = globalThis.Telegram?.WebApp;
    const page = (on) => { seen.current.page = on; show(); };
    const hidden = () => page(!doc?.hidden);
    const away = () => page(false);
    const back = () => page(!doc?.hidden);
    doc?.addEventListener?.("visibilitychange", hidden);
    webApp?.onEvent?.("deactivated", away);
    webApp?.onEvent?.("activated", back);
    const Observer = globalThis.IntersectionObserver;
    const watch = Observer && root.current ? new Observer(([entry]) => {
      seen.current.near = entry.intersectionRatio >= 0.1;
      show();
    }, { threshold: [0, 0.1, 0.5, 1] }) : null;
    if (watch) watch.observe(root.current);
    return () => {
      doc?.removeEventListener?.("visibilitychange", hidden);
      webApp?.offEvent?.("deactivated", away);
      webApp?.offEvent?.("activated", back);
      watch?.disconnect();
    };
  }, []);

  return (
    <div class="bt-stage" ref={root}>
      {threeD ? <div class="bt-stage-3d" ref={box} /> : null}
      {kind === "frame" && got?.status === "ready" ? (
        <button type="button" class="bt-stage-frame" aria-label="Новый снимок" disabled={down || actions.waits("camera")}
          onClick={() => actions.ask("camera")}>
          <img src={got.url} alt="Снимок с камеры" />
        </button>
      ) : null}
      {kind === "empty" || (kind === "frame" && got?.status !== "ready")
        ? <div class="bt-plate" aria-hidden="true"><div class="bt-plate-top" /></div> : null}
      {kind === "frame" && got && got.status !== "ready" ? <span class="bt-stage-note">{got.status === "loading" ? "Загружаю снимок…" : "Снимок не загрузился"}</span> : null}
      <Chip where="bt-chip-nozzle" icon="nozzle" value={v.chips?.nozzle} dim={down} />
      <Chip where="bt-chip-bed" icon="bed" value={v.chips?.bed} dim={down} />
      {step ? <span class="bt-chip-over bt-chip-step">{step}</span> : null}
      {s.bigMb && !flipped ? (
        <button type="button" class="bt-chip-over bt-chip-big" onClick={() => stage.loadBigPaths()}>
          Траектории {String(s.bigMb).replace(".", ",")}{NB}МБ
        </button>
      ) : null}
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
