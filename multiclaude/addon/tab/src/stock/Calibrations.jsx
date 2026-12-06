import { useEffect, useRef, useState } from "preact/hooks";
import { cls } from "../ui/cls.js";
import { CALIBRATIONS_SHOWN, NO_CALIBRATIONS, calibrationHistory } from "./stock.js";

/* «История калибровок» of the spool's line (print tab v2 step 7): read-only, newest first, the first
 * CALIBRATIONS_SHOWN until «Показать все». Values are entered by Claude (calibration_add), never here.
 * spool: the card's spool (linked), view(name, params) reads. */
export function Calibrations({ spool, view }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [all, setAll] = useState(false);
  const asked = useRef(0);

  async function load() {
    const mine = ++asked.current;
    setError(null);
    try {
      const fresh = await view("calibrations", { id: spool.line_id });
      if (mine === asked.current) setData(fresh || { calibrations: [] });
    } catch (reason) {
      if (mine === asked.current) setError(String(reason));
    }
  }

  useEffect(() => { load(); }, [spool.line_id]);

  const items = data ? calibrationHistory(data, spool) : [];
  const shown = all ? items : items.slice(0, CALIBRATIONS_SHOWN);
  return (
    <section class="bt-card bt-stock-block" aria-label="История калибровок">
      <span class="bt-block-title">История калибровок</span>
      {error ? (
        <p class="bt-note bt-note-warn">
          {error} <button type="button" class="bt-link" onClick={load}>Повторить</button>
        </p>
      ) : !data ? <p class="bt-note">Загружаю…</p>
        : !items.length ? <p class="bt-note">{NO_CALIBRATIONS}</p> : (
          <ul class="bt-cal-list">
            {shown.map((c) => (
              <li key={c.id} class={cls("bt-cal", c.state.tone === "old" && "bt-dim")}>
                <div class="bt-cal-head">
                  <b>{c.day}</b>
                  <span class={cls("bt-pill", c.state.tone === "good" && "bt-pill-good")}>{c.state.label}</span>
                </div>
                <span class="bt-sub">{[c.test, c.scope, c.nozzle].filter(Boolean).join(" · ")}</span>
                {c.rows.length ? (
                  <dl class="bt-kv">
                    {c.rows.map(([k, v]) => (
                      <div key={k} class="bt-kv-row"><dt>{k}</dt><dd class={cls(c.current && "bt-calibrated")}>{v}</dd></div>
                    ))}
                  </dl>
                ) : null}
                {c.notes ? <p class="bt-note">{c.notes}</p> : null}
              </li>
            ))}
          </ul>
        )}
      {items.length > CALIBRATIONS_SHOWN ? (
        <button type="button" class="bt-link" onClick={() => setAll(!all)}>
          {all ? "Свернуть" : `Показать все (${items.length})`}
        </button>
      ) : null}
    </section>
  );
}
