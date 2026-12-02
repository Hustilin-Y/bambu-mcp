import { useContext, useLayoutEffect, useRef, useState } from "preact/hooks";
import { confirmOf } from "./confirm.js";
import { Tab } from "./tab.js";
import { Act } from "./ui/Act.jsx";
import { cls } from "./ui/cls.js";
import { Picture } from "./ui/Picture.jsx";

/* The service's start or stop confirmation (design 2026-11-28, 15.6) on every screen of the tab: it floats at
 * the bottom of the screen, and the room under the content follows its height (and the viewport), so the last
 * rows scroll above it. Its buttons press the service's own Telegram buttons ("confirm"), nothing else. */
export function ConfirmSheet() {
  const { state } = useContext(Tab);
  const confirm = confirmOf(state);
  const sheet = useRef(null);
  const [room, setRoom] = useState(0);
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
  return (
    <>
      <div class="bt-confirm-room" style={{ height: `${room}px` }} />
      <div class="bt-confirm" ref={sheet} role="region" aria-label="Подтверждение">
        {c ? (
          <>
            <div class="bt-line">
              {thumb ? <Picture file={thumb} label="Стол" variant="row" /> : null}
              <div class="bt-title">{c.title}</div>
            </div>
            {c.frame ? <Picture file={c.frame} label="Стол" class="bt-confirm-frame" /> : <p class="bt-note">Снимаю стол…</p>}
            {c.frameAge ? <div class="bt-sub">{c.frameAge}</div> : null}
            <div class={cls("bt-line", c.low && "bt-note-warn")}>
              <span class="bt-swatch bt-swatch-square" style={c.color ? { background: c.color } : null} />
              <span>{c.slot}</span>
            </div>
            <div>{c.numbers}</div>
            {c.plate ? <div class="bt-sub">{c.plate}</div> : null}
          </>
        ) : <div class="bt-pre">{confirm.text}</div>}
        <div class="bt-actions">
          {confirm.labels.map((label, index) => (
            <Act key={index} action="confirm" values={{ message_id: String(confirm.message_id), index: String(index) }}
              kind={index === 0 ? "primary" : "plain"}>{label}</Act>
          ))}
        </div>
        {c ? <div class="bt-sub bt-pre">{confirm.text}</div> : null}
      </div>
    </>
  );
}
