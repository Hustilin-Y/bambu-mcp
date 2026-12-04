import { useState } from "preact/hooks";
import { lineSummary } from "./stock.js";

/* A source link: through Telegram's openLink inside the Mini App (a plain link would open in the WebView). */
function open(event, href) {
  const webApp = globalThis.Telegram?.WebApp;
  if (!webApp?.openLink) return;
  event.preventDefault();
  webApp.openLink(href);
}

/* The line summary (KB item 4): the maker's values (unverified ones marked «справка, не применяется»), drying,
 * hygroscopic level, every tip and the sources. «не проверено» when the line is not verified. Nothing for an
 * unlinked spool. */
export function LineSummary({ line }) {
  const [sourcesOpen, setSourcesOpen] = useState(false);  // the links are long: folded until asked
  const s = lineSummary(line);
  if (!s) return null;
  return (
    <section class="bt-card bt-stock-block" aria-label="Линейка в базе">
      <span class="bt-block-title">
        {s.title}{s.unverified ? <span class="bt-pill">{s.unverified}</span> : null}
      </span>
      {s.facts.length ? (
        <>
          {s.reference ? <span class="bt-sub">{s.reference}</span> : null}
          <dl class="bt-kv">
            {s.facts.map(([k, v]) => <div key={k} class="bt-kv-row"><dt>{k}</dt><dd>{v}</dd></div>)}
          </dl>
        </>
      ) : null}
      {s.more.length ? (
        <dl class="bt-kv">
          {s.more.map(([k, v]) => <div key={k} class="bt-kv-row"><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      ) : null}
      {s.tips.length ? <ul class="bt-tips">{s.tips.map((t) => <li key={t}>{t}</li>)}</ul> : null}
      {s.sources.length ? (
        <div class="bt-sources">
          <button type="button" class="bt-link" aria-expanded={sourcesOpen} onClick={() => setSourcesOpen(!sourcesOpen)}>
            Источники ({s.sources.length}) {sourcesOpen ? "▾" : "▸"}
          </button>
          {sourcesOpen && s.sources.map((x) => (x.href
            ? <a key={x.text} class="bt-source" href={x.href} target="_blank" rel="noopener noreferrer" onClick={(e) => open(e, x.href)}>{x.text}</a>
            : <span key={x.text} class="bt-source">{x.text}</span>))}
        </div>
      ) : null}
    </section>
  );
}
