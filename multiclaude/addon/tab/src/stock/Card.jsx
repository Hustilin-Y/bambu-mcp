import { useEffect, useState } from "preact/hooks";
import { Spool } from "../printer/Spool.jsx";
import { Button } from "../ui/Button.jsx";
import { SubTabs } from "../ui/SubTabs.jsx";
import { Twice } from "../ui/Twice.jsx";
import { Badges } from "./Badges.jsx";
import { EditSheet } from "./EditSheet.jsx";
import { LineSummary } from "./LineSummary.jsx";
import { PrintAs } from "./PrintAs.jsx";
import { Calibrations } from "./Calibrations.jsx";
import { Prices } from "./Prices.jsx";
import { WeighSheet } from "./WeighSheet.jsx";
import { Weighings } from "./Weighings.jsx";
import {
  PRICES_HINT, cardSpool, cardTabs, changedValues, dataRows, draftOf, headOf, kbChanges, kbDraftOf, lineTitle,
  retireQuestion, spoolDisc, spoolRow, tareLine,
} from "./stock.js";

/* What a tab that needs the card shows until it is read: the loading line, or the error with «Повторить». */
function Pending({ error, retry }) {
  return error ? (
    <div class="bt-card bt-stock-block">
      <p class="bt-error">{error}</p>
      <Button kind="plain" onClick={retry}>Повторить</Button>
    </div>
  ) : <p class="bt-stock-loading">Загружаю карточку…</p>;
}

/* An existing spool's card (v3, owner 2026-12-04): a header (circle, title, places, tiles), the sub-tabs «Обзор»
 * (remaining, badges, «Взвесить», «Изменить»), «Печать» («Печатать будет так», the line, its calibration history), «Цены» (shop prices of
 * the line, only for a linked spool), «Взвешивания» (the tare, history) and «Данные» (the knowledge base fields,
 * retire or restore). Weighing and editing open sheets. The card's
 * blocks come from `view spool` after the list's fields: a failed read keeps the rest working.
 * run(action, values) sends and answers the router's answer, view(name, params) reads. onDone closes the card. */
export function Card({ spool, inv, symbol, run, view, onDone }) {
  const [draft, setDraft] = useState(() => draftOf(spool));
  const [base, setBase] = useState(spool);  // what the draft is diffed against: the spool, or as weighed since
  const [card, setCard] = useState(null);  // GET /v1/spools/{id}
  const [cardError, setCardError] = useState(null);
  const [kb, setKb] = useState(null);  // the knowledge-base draft, from the card's spool
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("overview");
  const [sheet, setSheet] = useState(null);  // null, "weigh" or "edit"
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const setKbPatch = (patch) => setKb((d) => ({ ...d, ...patch }));

  /* A fresh card: the blocks follow it, the knowledge-base draft starts from it only when asked (a weighing
   * must not wipe what the owner is typing). */
  function takeCard(fresh, resetKb) {
    if (!cardSpool(fresh)) return false;
    setCard(fresh);
    setCardError(null);
    if (resetKb) setKb(kbDraftOf(fresh.spool));
    return true;
  }

  async function loadCard() {
    setCardError(null);
    try {
      const fresh = await view("spool", { id: spool.id });
      if (!takeCard(fresh, true)) setCardError("Карточка не прочиталась.");
    } catch (reason) {
      setCardError(String(reason));
    }
  }

  useEffect(() => { loadCard(); }, []);

  /* Sends a write. Resolves to true when the router took it. */
  async function send(values) {
    if (busy) return false;
    setBusy(true);
    let answer;
    try {
      answer = await run("spool", values);
    } finally {
      setBusy(false);
    }
    if (!answer?.text || answer.error) return false;
    const fresh = answer.data?.spool;
    if (takeCard(fresh, true)) {
      setBase(fresh.spool);
      setDraft(draftOf(fresh.spool));
    } else {
      loadCard();
    }
    return true;
  }

  /* «Изменить» starts from the spool as booked, not from what was typed and closed without saving. */
  function edit() {
    setDraft(draftOf(base));
    if (card) setKb(kbDraftOf(card.spool));
    setSheet("edit");
  }

  /* «Сохранить»: nothing changed closes the sheet, a saved change closes it and the card shows the answer. */
  async function save() {
    const values = { ...changedValues(draft, base), ...kbChanges(kb, cardSpool(card)) };
    if (Object.keys(values).length === 1) return setSheet(null);  // only the id: nothing changed
    if (await send(values)) setSheet(null);
    return undefined;
  }

  async function retire() {
    if (await send({ id: String(spool.id), active: "0" })) onDone();
  }

  async function restore() {
    if (await send({ id: String(spool.id), active: "1" })) onDone();
  }

  const active = spool.active !== false;
  const shown = cardSpool(card) || base;
  const head = headOf(base, cardSpool(card), symbol);
  const row = spoolRow(shown);
  const tabs = cardTabs(shown).map(([id, label]) => ({ id, label }));
  const current = tabs.some((t) => t.id === tab) ? tab : "overview";  // the prices tab goes with an unlinked spool
  const weighButton = active ? <Button onClick={() => setSheet("weigh")}>Взвесить</Button> : null;
  const editButton = <Button kind="plain" onClick={edit}>Изменить</Button>;

  let body;
  if (current === "overview") {
    body = (
      <>
        <section class="bt-card bt-stock-block" aria-label="Обзор">
          <div class="bt-stock-left">
            <span><b class="bt-big">{Math.round(Number(shown.remaining_g) || 0)}</b><span class="bt-sub"> из {Math.round(Number(shown.net_g) || 0)} г</span></span>
            <span class="bt-sub">{row.pct}%</span>
          </div>
          <span class="bt-bar"><span class="bt-bar-fill" style={{ width: `${row.pct}%`, ...(row.color ? { background: row.color } : null) }} /></span>
          <Badges badges={shown.badges} lastDriedOn={shown.last_dried_on} />
        </section>
        <div class="bt-sheet-actions">{weighButton}{editButton}</div>
      </>
    );
  } else if (current === "print") {
    body = card ? (
      <>
        <PrintAs card={card} />
        <LineSummary line={card.line} />
        {card.spool.line_id ? <Calibrations spool={card.spool} view={view} /> : null}
      </>
    ) : <Pending error={cardError} retry={loadCard} />;
  } else if (current === "prices") {
    body = card ? <Prices key={`${card.spool.line_id}/${card.spool.colour_slug || ""}`} spool={card.spool} card={card} run={run} view={view} />
      : <Pending error={cardError} retry={loadCard} />;
  } else if (current === "weighings") {
    body = (
      <>
        {weighButton}
        <p class="bt-note">{tareLine(shown)}</p>
        {card ? <Weighings weighings={card.weighings} /> : <Pending error={cardError} retry={loadCard} />}
      </>
    );
  } else {
    body = (
      <>
        {card ? (
          <section class="bt-card bt-stock-block" aria-label="Данные">
            <dl class="bt-kv bt-kv-split">
              {dataRows(card.spool, lineTitle(card)).map(([k, v]) => <div key={k} class="bt-kv-row"><dt>{k}</dt><dd>{v}</dd></div>)}
            </dl>
            {card.spool.line_id ? null : <p class="bt-note">{PRICES_HINT}</p>}
          </section>
        ) : <Pending error={cardError} retry={loadCard} />}
        <div class="bt-sheet-actions">
          {editButton}
          {active ? <Twice kind="danger" label="Убрать со склада" sure={retireQuestion(spool)} off={busy} run={retire} />
            : <Button kind="plain" disabled={busy} onClick={restore}>Вернуть на склад</Button>}
        </div>
      </>
    );
  }

  return (
    <div class="bt-stock">
      <section class="bt-card bt-stock-head" aria-label="Катушка">
        <div class="bt-stock-head-top">
          <Spool slot={spoolDisc(shown)} />
          <span class="bt-stock-head-text">
            <span class="bt-stock-title">{head.title}</span>
            {head.subtitle ? <span class="bt-sub">{head.subtitle}</span> : null}
          </span>
          {active ? head.pills.map((p) => <span key={p} class="bt-pill bt-pill-place">{p}</span>) : <span class="bt-pill">убрана</span>}
        </div>
        {head.tiles.length ? (
          <div class="bt-stock-tiles">
            {head.tiles.map(([label, value]) => (
              <div key={label} class="bt-stock-tile"><span class="bt-small">{label}</span><b>{value}</b></div>
            ))}
          </div>
        ) : null}
      </section>
      <SubTabs items={tabs} value={current} onChange={setTab} label="Катушка" />
      {body}
      <WeighSheet open={sheet === "weigh"} spool={shown} run={run} onClose={() => setSheet(null)}
        onWeighed={(fresh, answer) => {  // the grams follow the scale, and are no edit to send
          setBase(fresh);
          set({ remaining_g: draftOf(fresh).remaining_g });
          takeCard(answer?.data?.spool, false);  // the new weighing shows in «Взвешивания»
        }} />
      <EditSheet open={sheet === "edit"} title={head.title} draft={draft} set={set} kb={kb} setKb={setKbPatch} card={card}
        cardError={cardError} onRetry={loadCard} materials={inv?.materials} symbol={symbol} view={view} busy={busy}
        onSave={save} onClose={() => setSheet(null)} />
    </div>
  );
}
