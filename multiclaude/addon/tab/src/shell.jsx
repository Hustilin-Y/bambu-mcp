import { useEffect, useRef, useState } from "preact/hooks";
import { SEGMENTS, loadSegment, saveSegment } from "./segment.js";
import { headerLine } from "./status.js";
import { Stock } from "./stock/Stock.jsx";
import { Segments } from "./ui/Segments.jsx";
import { Toast } from "./ui/Toast.jsx";

/* The tab: a header with the printer's state, the segments, «Склад» (the shell's own) and the legacy views
 * below. Legacy is one instance for every segment, mounted once into its box and switched with show(); Preact
 * never renders into that box. On «Склад» legacy draws only a start or stop confirmation there. */
export function Shell({ host, api, loadLegacy }) {
  const [segment, setSegment] = useState(loadSegment);
  const [state, setState] = useState(null);
  const [toastText, setToast] = useState("");
  const [legacyError, setLegacyError] = useState(null);
  const box = useRef(null);
  const legacy = useRef(null);
  const chosen = useRef(segment);  // for a legacy that loads after a switch

  function choose(id) {
    chosen.current = id;
    setSegment(id);
    saveSegment(id);
    showLegacy(id);
  }

  /* A switch that fails to send is legacy's own to show (a toast): never an unhandled rejection. */
  function showLegacy(id) {
    Promise.resolve(legacy.current?.show(id)).catch(() => {});
  }

  const toast = (text) => (host.toast ? host.toast(text) : setToast(text));

  useEffect(() => api.onState(setState), []);

  useEffect(() => {
    let live = true;
    const legacyApi = { ...host, request: api.request, onState: api.onState, view: api.view, toast };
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
      {segment === "spools" ? <Stock api={api} host={host} toast={toast} symbol={state?.snapshot?.currency?.symbol || ""} /> : null}
      <div class="bt-legacy" ref={box} />
      <Toast text={toastText} onDone={() => setToast("")} />
    </div>
  );
}
