import { useEffect, useRef, useState } from "preact/hooks";
import { SEGMENTS, loadSegment, saveSegment } from "./segment.js";
import { headerLine } from "./status.js";
import { Segments } from "./ui/Segments.jsx";
import { Toast } from "./ui/Toast.jsx";

/* The tab: a header with the printer's state, the segments, and the legacy views below. Legacy is one
 * instance for every segment, mounted once into its box and switched with show(); Preact never renders
 * into that box. */
export function Shell({ host, api, loadLegacy }) {
  const [segment, setSegment] = useState(loadSegment);
  const [state, setState] = useState(null);
  const [toast, setToast] = useState("");
  const [legacyError, setLegacyError] = useState(null);
  const box = useRef(null);
  const legacy = useRef(null);
  const chosen = useRef(segment);  // for a legacy that loads after a switch

  function choose(id) {
    chosen.current = id;
    setSegment(id);
    saveSegment(id);
    legacy.current?.show(id);
  }

  useEffect(() => api.onState(setState), []);

  useEffect(() => {
    let live = true;
    const legacyApi = { ...host, onState: api.onState, toast: (text) => (host.toast ? host.toast(text) : setToast(text)) };
    loadLegacy().then((mod) => {
      if (live) legacy.current = mod.mountLegacy(box.current, legacyApi, chosen.current, { go: choose });
    }, (error) => {
      if (live) setLegacyError(`Вкладка не загрузилась: ${error?.message || error}`);
    });
    return () => { live = false; };
  }, []);

  const head = headerLine(state);
  return (
    <div class="bt-shell">
      <header class="bt-header">
        <span class="bt-state">Принтер: {head.label}</span>
        {head.down ? <span class="bt-down">{head.down}</span> : null}
      </header>
      <Segments items={SEGMENTS} value={segment} onChange={choose} label="Разделы" />
      {legacyError ? <p class="bt-error">{legacyError}</p> : null}
      <div class="bt-legacy" ref={box} />
      <Toast text={toast} onDone={() => setToast("")} />
    </div>
  );
}
