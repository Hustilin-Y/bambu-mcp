import { useContext, useLayoutEffect, useRef, useState } from "preact/hooks";
import { CONFIRM_FOOTER, confirmButtons, confirmOf, frameChip } from "./confirm.js";
import { Tab } from "./tab.js";
import { Act } from "./ui/Act.jsx";
import { cls } from "./ui/cls.js";
import { Icon } from "./ui/Icon.jsx";
import { Picture } from "./ui/Picture.jsx";

/* The service's start or stop confirmation (design 2026-11-28, 15.6) on every screen of the tab: it floats at
 * the bottom of the screen, and the room under the content follows its height (and the viewport), so the last
 * rows scroll above it. Its buttons press the service's own Telegram buttons ("confirm"), nothing else. */
export function ConfirmSheet() {
  const { state } = useContext(Tab);
  const confirm = confirmOf(state);
  const sheet = useRef(null);
  const [room, setRoom] = useState(0);
  const [shown, setShown] = useState(null);  // the message id whose closed frame the owner opened
  const open = Boolean(confirm);

  useLayoutEffect(() => {
    const node = sheet.current;
    if (!open || !node) {
      setRoom(0);
      return undefined;
    }
    const measure = () => setRoom(node.offsetHeight ? node.offsetHeight + 16 : 0);
    measure();
    const Observer = globalThis.ResizeObserver;
    const observer = Observer ? new Observer(measure) : null;
    observer?.observe(node);
    const webApp = globalThis.Telegram?.WebApp;
    globalThis.addEventListener?.("resize", measure);
    webApp?.onEvent?.("viewportChanged", measure);
    return () => {
      observer?.disconnect();
      globalThis.removeEventListener?.("resize", measure);
      webApp?.offEvent?.("viewportChanged", measure);
    };
  }, [open]);

  if (!confirm) return null;
  const c = confirm.checklist;
  const thumb = c && state?.thumbs?.[c.thumb];
  const frameOpen = c && (c.frameOpen || shown === confirm.message_id);
  return (
    <>
      <div class="bt-confirm-room" style={{ height: `${room}px` }} />
      <div class="bt-confirm" ref={sheet} role="region" aria-label="Подтверждение">
        <div class="bt-handle" aria-hidden="true" />
        {c ? (
          <>
            <div class="bt-confirm-head">
              {thumb ? <Picture file={thumb} label="Стол" variant="row" class="bt-thumb-64" />
                : <div class="bt-thumb bt-thumb-64 bt-placeholder"><Icon name="cube" /></div>}
              <div class="bt-row-text">
                <span class="bt-confirm-title">{c.title}</span>
                <span class="bt-sub">{c.numbers}</span>
              </div>
            </div>
            {frameOpen ? (
              <div class="bt-confirm-frame">
                {c.frame ? <FrameImage file={c.frame} /> : <span class="bt-stage-note">Снимаю стол…</span>}
                <span class="bt-chip-over bt-frame-chip">{frameChip(c.frameAge, c.verdict)}</span>
              </div>
            ) : null}
            <div class="bt-checks">
              {c.verdict && !frameOpen ? (
                <div class="bt-check">
                  <span class="bt-check-icon"><Icon name="camera" /></span>
                  <span>{frameChip(c.frameAge, c.verdict)}</span>
                  <button type="button" class="bt-button bt-button-plain" onClick={() => setShown(confirm.message_id)}>
                    Снимок
                  </button>
                </div>
              ) : null}
              {c.remember ? (
                <div class="bt-check">
                  <span>Если стол на самом деле пуст, запомни этот вид как эталон.</span>
                  <Act action={c.remember.action} values={c.remember.values}>{c.remember.label}</Act>
                </div>
              ) : null}
              <div class={cls("bt-check", c.low && "bt-check-warn")}>
                <span class="bt-dot-28" style={c.color ? { background: c.color } : null} />
                <span>{c.slot}</span>
              </div>
              {c.plate ? (
                <div class="bt-check">
                  <span class="bt-check-icon"><Icon name="bed" /></span>
                  <span>{c.plate}</span>
                </div>
              ) : null}
            </div>
          </>
        ) : <div class="bt-pre">{confirm.text}</div>}
        <div class="bt-confirm-actions">
          {confirmButtons(confirm.labels).map((b) => (
            <Act key={b.index} action="confirm" values={{ message_id: String(confirm.message_id), index: String(b.index) }}
              kind={b.primary ? "primary" : "plain"}>{b.label}</Act>
          ))}
        </div>
        {confirm.kind === "start" ? <div class="bt-confirm-foot">{CONFIRM_FOOTER}</div> : null}
        {c ? <div class="bt-small bt-pre">{confirm.text}</div> : null}
      </div>
    </>
  );
}

/* The bed's frame for the sheet: the picture alone, the chip over it says the plate verdict and the frame's age. */
function FrameImage({ file }) {
  const { pictures } = useContext(Tab);
  const got = pictures.get(file.key);
  if (got.status === "ready") return <img src={got.url} alt="Стол" />;
  return <span class="bt-stage-note">{got.status === "loading" ? "Загружаю снимок…" : "Снимок не загрузился"}</span>;
}
