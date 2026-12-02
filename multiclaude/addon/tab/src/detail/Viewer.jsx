import { useContext, useLayoutEffect, useRef } from "preact/hooks";
import { minutes } from "../format.js";
import { Tab } from "../tab.js";
import { Act } from "../ui/Act.jsx";
import { Button } from "../ui/Button.jsx";
import { cls } from "../ui/cls.js";
import { Icon } from "../ui/Icon.jsx";
import { Picture } from "../ui/Picture.jsx";
import { plateChoices } from "./detail.js";
import { layerCount, layerText, sizeText, skippedPlate } from "./opened.js";

/* The detail's 3D box (design 2026-11-28, 8 and 18.4): the model or the toolpaths on a canvas the controller owns
 * (kept across renders: Preact never rebuilds it), the hint until the first touch, reset and full screen, the
 * plates, the size, the errors with a retry, and the toolpaths' slider and toggles. */
export function Viewer({ viewer, job, model, v, children }) {
  const o = viewer.get();
  const box = useRef(null);

  useLayoutEffect(() => {
    const node = box.current;
    if (node && o?.canvas && node.firstChild !== o.canvas) node.replaceChildren(o.canvas);
  });

  const switcher = <PathsSwitch viewer={viewer} job={job} v={v} />;
  if (!o) {
    return (
      <div class="bt-card bt-viewer">
        {switcher}
        <p class="bt-note">3D-превью для этого задания нет</p>
        {children}
      </div>
    );
  }
  const paths = o.mode === "paths";
  const ready = o.canvas && !o.error && o.handle;
  const choices = plateChoices(o.plates, paths);
  const size = sizeText(o);
  const retry = () => (paths ? viewer.openPaths(o.job, v.modelFiles) : viewer.openModel(o.id, o.name, o.hasPng, v.modelFiles));
  const png = o.error && v.modelFiles[`png:${o.id}`];
  return (
    <div class="bt-card bt-viewer">
      {model && !job ? <div class="bt-title">{o.name}</div> : null}
      {model && !job ? <div class="bt-sub">{model.badge || ""}</div> : null}
      {switcher}
      <div class={cls("bt-frame", o.full && "bt-full")}>
        {!o.error && !o.canvas ? <div class="bt-canvas bt-loading">{paths ? "Загружаю траектории…" : "Загружаю модель…"}</div> : null}
        <div class="bt-canvas-box" ref={box} hidden={!o.canvas || Boolean(o.error)} />
        {ready && !o.touched ? <div class="bt-hint">Крути пальцем · щипок: зум · двойной тап: сброс</div> : null}
        {ready ? (
          <div class="bt-tools">
            <button type="button" class="bt-tool" aria-label="Сбросить вид" onClick={viewer.reset}>⟲</button>
            {o.full ? <button type="button" class="bt-tool" onClick={() => viewer.fullScreen(false)}>Свернуть</button>
              : <button type="button" class="bt-tool" aria-label="Во весь экран" onClick={() => viewer.fullScreen(true)}>⤢</button>}
          </div>
        ) : null}
      </div>
      {o.error ? <p class="bt-note">{o.error}</p> : null}
      {o.error ? <Button kind="plain" onClick={retry}>Повторить</Button> : null}
      {paths && skippedPlate(o) ? <p class="bt-note">{skippedPlate(o)}</p> : null}
      {paths ? <PathsTools viewer={viewer} o={o} /> : null}
      {o.error && o.hasPng ? <Act action="modelpng" values={{ id: o.id }}>Показать картинку</Act> : null}
      {choices.length ? (
        <div class="bt-plates-pick" style={{ gridTemplateColumns: `repeat(${Math.min(choices.length, 4)}, minmax(0, 1fr))` }}>
          {choices.map((n) => {
            const meta = n ? minutes(job?.plates?.find((p) => p.index === n)?.minutes) : "";
            return (
              <button type="button" key={n} class={cls("bt-plate-pick", o.plate === n && "bt-plate-pick-on")} aria-pressed={String(o.plate === n)}
                onClick={() => viewer.pickPlate(n)}>
                <span>{n ? `Стол ${n}` : "Все"}</span>
                {meta ? <span class="bt-sub">{meta}</span> : null}
              </button>
            );
          })}
        </div>
      ) : null}
      {size ? <div class="bt-sub">{size}</div> : null}
      {children}
      {png ? <Picture file={png} label={o.name} /> : null}
    </div>
  );
}

/* Модель · Траектории for a sliced job with toolpaths, or when they come. */
function PathsSwitch({ viewer, job, v }) {
  if (job?.status !== "sliced") return null;
  if (!job.toolpath) {
    return <p class="bt-note">{job.toolpathFailed ? "Для этой нарезки траекторий нет" : "Траектории появятся после новой нарезки"}</p>;
  }
  const on = viewer.get()?.mode === "paths";
  const seg = (label, paths, go) => (
    <button type="button" class={cls("bt-seg", on === paths && "bt-seg-on")} aria-pressed={String(on === paths)}
      onClick={() => (on === paths ? null : go())}>{label}</button>
  );
  return (
    <div class="bt-segs">
      {job.model_id ? seg("Модель", false, () => viewer.openModel(job.model_id, job.name, false, v.modelFiles)) : null}
      {seg("Траектории", true, () => viewer.openPaths(job, v.modelFiles))}
    </div>
  );
}

/* Under the toolpaths: the layer slider, all layers or up to it, supports and infill, a thinned file. */
function PathsTools({ viewer, o }) {
  if (!o.file || o.error || o.upTo == null) return null;
  const chip = (text, on, go, name) => (
    <button type="button" class={cls("bt-tile", on && "bt-tile-on")} aria-pressed={String(on)} onClick={go}>
      <Icon name={name} /><span>{text}</span>
    </button>
  );
  return (
    <div class="bt-group">
      <input type="range" class="bt-range" min="0" max={String(layerCount(o) - 1)} value={String(o.upTo)} aria-label="Слой"
        onInput={(event) => viewer.setUpTo(Number(event.currentTarget.value))} />
      <div class="bt-sub">{layerText(o)}</div>
      <div class="bt-tiles">
        {chip("Слои выше", o.ghost, viewer.toggleGhost, "layers")}
        {chip("Поддержки", !o.hidden.has("support"), () => viewer.flip(["support"]), "support")}
        {chip("Заполнение", !o.hidden.has("sparse_infill"), () => viewer.flip(["sparse_infill", "internal_solid_infill"]), "infill")}
      </div>
      {o.file.simplified ? <div class="bt-sub">упрощено</div> : null}
    </div>
  );
}
