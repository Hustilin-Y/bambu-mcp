import { useEffect, useRef, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Chip } from "../ui/Chip.jsx";
import { Field } from "../ui/Field.jsx";
import { Sheet } from "../ui/Sheet.jsx";
import { Twice } from "../ui/Twice.jsx";
import { cls } from "../ui/cls.js";
import { LinkSheet } from "./LinkSheet.jsx";
import { openShop, pollStep, priceValues, pricesView } from "./stock.js";

/* A shop link: a tap opens it through Telegram's openLink (a plain link would open inside the WebView). href is
 * already checked (safeUrl): without one the content is plain, never an empty or non-http(s) link. */
function ShopLink({ href, class: className, children }) {
  if (!href) return <div class={className}>{children}</div>;
  return (
    <a class={className} href={href} target="_blank" rel="noopener noreferrer"
      onClick={(event) => { if (openShop(href)) event.preventDefault(); }}>
      {children}
    </a>
  );
}

/* «Ввести цену» for a link that cannot be read (blocked, failed, manual): the price in hryvnias and the stock.
 * onSave(values) resolves to the router's answer, the card closes the sheet when it took it. */
function PriceSheet({ row, busy, onSave, onClose }) {
  const [text, setText] = useState("");
  const [inStock, setInStock] = useState(true);
  const [note, setNote] = useState(null);

  useEffect(() => {
    if (!row) return;
    setText("");
    setInStock(true);
    setNote(null);
  }, [row?.id]);

  async function save() {
    if (busy) return;
    const values = priceValues(row.id, text, inStock);
    if (values.error) {
      setNote(values.error);
      return;
    }
    const answer = await onSave(values);
    if (answer?.error) setNote(answer.error);
  }

  return (
    <Sheet open={Boolean(row)} title="Ввести цену" onClose={onClose}>
      <div class="bt-sheet-body">
        <p class="bt-note">{row?.host}</p>
        <Field label="Цена, грн" inputMode="decimal" placeholder="0" value={text} autoFocus
          onInput={(e) => setText(e.currentTarget.value)} />
        <div class="bt-chips" role="group" aria-label="Наличие">
          <Chip on={inStock} onClick={() => setInStock(true)}>В наличии</Chip>
          <Chip on={!inStock} onClick={() => setInStock(false)}>Нет в наличии</Chip>
        </div>
        {note ? <p class="bt-note bt-note-warn">{note}</p> : null}
        <Button disabled={busy} onClick={save}>Записать</Button>
      </div>
    </Sheet>
  );
}

/* One link: a tap on its head opens the shop. A hotline link folds out its shops, cheapest first. */
function PriceRow({ row, busy, onCheck, onPrice, onRemove }) {
  const [shopsOpen, setShopsOpen] = useState(false);
  return (
    <li class={cls("bt-price", row.best && "bt-price-best")}>
      <ShopLink class="bt-price-head" href={row.url}>
        <span class="bt-price-top">
          <span class="bt-price-host">{row.host}</span>
          {row.best ? <span class="bt-pill bt-pill-good">дешевле всех</span> : null}
          {row.suspicious ? <span class="bt-pill bt-pill-warn">подозрительная цена</span> : null}
          <b class="bt-price-value">{row.price || "нет цены"}</b>
        </span>
        <span class="bt-price-top">
          <span class={`bt-price-status bt-price-${row.status.kind}`}>{row.status.text}</span>
          {row.perKg ? <span class="bt-sub bt-nowrap">{row.perKg}</span> : null}
        </span>
        {row.checked ? (
          <span class={cls("bt-sub", row.stale && "bt-price-stale")}>
            {`${row.hasPrice ? "цена проверена" : "проверено"} ${row.checked}${row.stale ? ", устарела" : ""}`}
          </span>
        ) : null}
        {row.trend ? <span class="bt-sub">{row.trend}</span> : null}
      </ShopLink>
      {row.shops && row.shopsOpen ? (
        <button type="button" class="bt-link" aria-expanded={shopsOpen} onClick={() => setShopsOpen(!shopsOpen)}>
          {row.shops} {shopsOpen ? "▾" : "▸"}
        </button>
      ) : row.shops ? <span class="bt-sub">{row.shops}</span> : null}
      {shopsOpen && row.offers?.length ? (
        <ul class="bt-offers">
          {row.offersNote ? <li class="bt-sub">{row.offersNote}</li> : null}
          {row.offers.map((o) => (
            <li key={o.key}>
              <ShopLink class="bt-offer" href={o.url}>
                <span class="bt-offer-shop">{o.shop}</span>
                <b class="bt-nowrap">{o.price || "нет цены"}</b>
                {o.shipping ? <span class="bt-sub bt-offer-ship">{o.shipping}</span> : null}
              </ShopLink>
            </li>
          ))}
        </ul>
      ) : null}
      <div class="bt-price-actions">
        {row.canCheck ? <Button kind="plain" disabled={busy} onClick={() => onCheck(row)}>Проверить сейчас</Button> : null}
        {row.canSet ? <Button kind="plain" disabled={busy} onClick={() => onPrice(row)}>Ввести цену</Button> : null}
        <Twice kind="danger" label="Удалить" sure="Точно удалить ссылку?" off={busy} run={() => onRemove(row)} />
      </div>
    </li>
  );
}

/* «Цены» (plan 2026-12-05-prices, Task 7): «Сейчас от» and «Ты платил» per kg, then a row per shop link of the
 * spool's line (its colour or any colour) from `view prices`, per kg for this spool's kind. «Добавить ссылку»
 * and «Ввести цену» open sheets. While a link is being checked (the 202 path of «Проверить сейчас», a new link)
 * the view is read again every POLL_MS, at most POLL_MAX times after the last press (pollStep). When it gives up
 * with a link still checking, «Обновить» reads it again with a fresh budget.
 * spool: the card's spool (line_id, colour_slug), card: the spool's card, run/view: the card's. */
export function Prices({ spool, card, run, view }) {
  const [data, setData] = useState(null);  // GET /v1/prices
  const [error, setError] = useState(null);
  const [polled, setPolled] = useState(0);  // reads since the last press
  const [busy, setBusy] = useState(false);
  const [sheet, setSheet] = useState(null);  // null, "link", or the row whose price is typed
  const asked = useRef(0);  // only the newest read's answer counts
  const sending = useRef(false);  // a double tap in one frame sees the state before the re-render: the ref does not

  async function load() {
    const mine = ++asked.current;
    try {
      const fresh = await view("prices", { line_id: spool.line_id, colour_slug: spool.colour_slug || null, spool_id: String(spool.id) });
      if (mine !== asked.current) return;
      setData(fresh || { links: [], best: null });
      setError(null);
    } catch (reason) {
      if (mine === asked.current) setError(String(reason));
    }
  }

  useEffect(() => { load(); }, []);

  const step = pollStep(data, polled);
  useEffect(() => {
    if (step.wait == null) return undefined;
    const timer = setTimeout(() => {
      setPolled((n) => n + 1);
      load();
    }, step.wait);
    return () => clearTimeout(timer);
  }, [data, polled]);

  /* Reads the view again with a fresh polling budget. */
  function refresh() {
    setPolled(0);
    load();
  }

  /* Sends a price action, one at a time. Any answer reads the view again: a taken one with a fresh polling
   * budget, a refusal too (a link removed elsewhere, a check the daily run holds). */
  async function act(action, values) {
    if (sending.current) return null;
    sending.current = true;
    setBusy(true);
    let answer;
    try {
      answer = await run(action, values);
    } finally {
      sending.current = false;
      setBusy(false);
    }
    if (answer?.text && !answer.error) refresh();
    else load();
    return answer;
  }

  async function savePrice(values) {
    const answer = await act("priceset", values);
    if (answer?.text && !answer.error) setSheet(null);
    return answer;
  }

  const shown = pricesView(data, card);
  return (
    <>
      <section class="bt-card bt-stock-block" aria-label="Цены">
        <div class="bt-stock-tiles">
          {shown.tiles.map(([label, value]) => (
            <div key={label} class="bt-stock-tile"><span class="bt-small">{label}</span><b>{value}</b></div>
          ))}
        </div>
        {shown.note ? <p class="bt-note">{shown.note}</p> : null}
        {error ? <p class="bt-error">{error}</p> : null}
        {!data && !error ? <p class="bt-stock-loading">Загружаю цены…</p> : null}
        {data && !shown.rows.length ? <p class="bt-note">{shown.empty}</p> : null}
        {shown.rows.length ? (
          <ul class="bt-prices">
            {shown.rows.map((row) => (
              <PriceRow key={row.id} row={row} busy={busy}
                onCheck={(r) => act("pricecheck", { link_id: String(r.id) })}
                onPrice={(r) => setSheet(r)}
                onRemove={(r) => act("pricelinkdel", { link_id: String(r.id) })} />
            ))}
          </ul>
        ) : null}
        {error ? <Button kind="plain" onClick={load}>Повторить</Button> : null}
        {!error && step.stalled ? (
          <>
            <p class="bt-note">Проверка идёт дольше обычного.</p>
            <Button kind="plain" onClick={refresh}>Обновить</Button>
          </>
        ) : null}
      </section>
      <div class="bt-sheet-actions">
        <Button onClick={() => setSheet("link")}>Добавить ссылку</Button>
      </div>
      <LinkSheet open={sheet === "link"} spool={spool} run={run} onClose={() => setSheet(null)}
        onAdded={() => {
          setSheet(null);
          refresh();
        }} />
      <PriceSheet row={sheet && sheet !== "link" ? sheet : null} busy={busy} onSave={savePrice} onClose={() => setSheet(null)} />
    </>
  );
}
