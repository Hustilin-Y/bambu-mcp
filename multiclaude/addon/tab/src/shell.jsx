import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { createActions } from "./actions.js";
import { ConfirmSheet } from "./ConfirmSheet.jsx";
import { confirmOf } from "./confirm.js";
import { Detail } from "./detail/Detail.jsx";
import { Models } from "./models/Models.jsx";
import { catalogAfterPush, createCatalog } from "./models/models.js";
import { createPictures, namedKeys, picturesOf } from "./pictures.js";
import { Printer } from "./printer/Printer.jsx";
import { createThumbs, printerView } from "./printer/printer.js";
import { SEGMENTS, loadSegment, saveSegment } from "./segment.js";
import { Stock } from "./stock/Stock.jsx";
import { Tab } from "./tab.js";
import { Segments } from "./ui/Segments.jsx";
import { Toast } from "./ui/Toast.jsx";

/* The tab: a header with the owner's logo (when the router has one) and the segments, the outage banner on every
 * screen, «Принтер», «Модели» and «Склад». A job or a model opens the shell's detail (from «Принтер» or from a
 * «Модели» card). The catalog is read on request and kept for the page's life (catalog), never pushed. The start or
 * stop confirmation is the shell's, on every segment. */
export function Shell({ host, api }) {
  const [segment, setSegment] = useState(loadSegment);
  const [state, setState] = useState(null);
  const [toastText, setToast] = useState("");
  const [detail, setDetail] = useState(null);  // {kind: "job" | "model", id}: a screen of its own
  const [, setTick] = useState(0);
  const latest = useRef(null);  // the newest state, for the actions' waits between renders
  const builds = useRef(new Set());  // finished builds the catalog was read again for
  const page = useMemo(() => new Map(), []);  // usePageState's values, for the page's life

  const toast = (text) => (host.toast ? host.toast(text) : setToast(text));
  const redraw = () => setTick((n) => n + 1);

  const actions = useMemo(() => createActions({
    request: api.request,
    toast,
    facts: () => ({ preparing: preparingOf(latest.current), confirmId: confirmOf(latest.current)?.message_id ?? null }),
    changed: redraw,
  }), []);
  const pictures = useMemo(() => createPictures({ file: host.file, release: (key) => host.file?.release?.(key), changed: redraw }), []);
  const catalog = useMemo(() => createCatalog({ view: api.view, changed: redraw }), []);
  // plate thumbnails, asked once per page life on every push whatever screen is open (the sheet over a detail needs them)
  const thumbs = useMemo(() => createThumbs((names) => api.request("thumbs", { names: names.join(",") })), []);

  function choose(id) {
    setDetail(null);  // a segment switch leaves an open detail
    setSegment(id);
    saveSegment(id);
  }

  const open = (kind, id) => setDetail({ kind, id });

  useEffect(() => api.onState((next) => {
    latest.current = next;
    pictures.keep(namedKeys(next));
    setState(next);
    if (next?.snapshot) thumbs.ask(printerView(next));
    // a finished build makes its model printable: a catalog read before is read again, once per build
    catalogAfterPush(next, builds.current, catalog);
  }), []);

  const logo = picturesOf(null, state?.logo).logo;
  const down = state?.down || null;
  const context = { api, host, actions, pictures, catalog, state, toast, go: choose, open, page };
  return (
    <Tab.Provider value={context}>
      <div class="bt-shell">
        <header class="bt-header">
          {logo ? <Logo pictures={pictures} file={logo} /> : null}
          <Segments items={SEGMENTS} value={segment} onChange={choose} label="Разделы" />
        </header>
        {down ? <p class="bt-banner" role="status">{down}</p> : null}
        {detail ? <Detail key={`${detail.kind}:${detail.id}`} detail={detail} onClose={() => setDetail(null)} /> : null}
        {!detail && segment === "printer" ? <Printer /> : null}
        {!detail && segment === "spools" ? <Stock api={api} host={host} toast={toast} symbol={state?.snapshot?.currency?.symbol || ""} /> : null}
        {!detail && segment === "models" ? <Models /> : null}
        <ConfirmSheet />
        <Toast text={toastText} onDone={() => setToast("")} />
      </div>
    </Tab.Provider>
  );
}

/* The owner's logo in a square, decorative: nothing until its picture is ready, nothing when it fails. */
function Logo({ pictures, file }) {
  const got = pictures.get(file.key);
  if (got.status !== "ready") return null;
  return <div class="bt-logo" aria-hidden="true"><img src={got.url} alt="" /></div>;
}

/* The service's prepare in flight (up to 120 s), as the snapshot says. */
function preparingOf(state) {
  const p = state?.snapshot?.preparing;
  return p && typeof p === "object" ? p : null;
}
