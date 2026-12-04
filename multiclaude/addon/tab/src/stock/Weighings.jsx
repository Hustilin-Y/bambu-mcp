import { weighingRows } from "./stock.js";

/* The last weighings (KB item 4): date, grams left after it and the drift from the book. */
export function Weighings({ weighings }) {
  const rows = weighingRows(weighings);
  return (
    <section class="bt-card bt-stock-block" aria-label="Взвешивания">
      <span class="bt-block-title">Взвешивания</span>
      {rows.length ? (
        <dl class="bt-kv">
          {rows.map((r) => (
            <div key={r.at || r.date} class="bt-kv-row">
              <dt>{r.date}</dt>
              <dd>
                <span class="bt-nowrap">осталось {r.left}</span>
                {r.drift ? <span class="bt-sub"> · <span class="bt-nowrap">расхождение {r.drift}</span></span> : null}
              </dd>
            </div>
          ))}
        </dl>
      ) : <p class="bt-note">ещё не взвешивали</p>}
    </section>
  );
}
