import { cls } from "../ui/cls.js";
import { printAsRows } from "./stock.js";

/* «Печатать будет так» (KB item 2): the preset the next slice takes and the resolved values with where each
 * comes from. Read-only. card: GET /v1/spools/{id}. */
export function PrintAs({ card }) {
  const p = printAsRows(card);
  return (
    <section class="bt-card bt-stock-block" aria-label="Печатать будет так">
      <span class="bt-block-title">Печатать будет так</span>
      {p.preset ? <b class="bt-preset">{p.preset}</b> : null}
      {p.lead ? <p class="bt-note">{p.lead}</p> : null}
      {p.rows.length ? (
        <dl class="bt-kv">
          {p.rows.map((r) => (
            <div key={r.key} class="bt-kv-row">
              <dt>{r.label}</dt>
              <dd>
                {r.value ? <span class={cls(r.calibrated && "bt-calibrated")}>{r.value}</span> : null}
                <span class="bt-sub">{r.value ? ` · ${r.source}` : r.source}</span>
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      {p.notes.map((n) => <p key={n} class="bt-note">{n}</p>)}
    </section>
  );
}
