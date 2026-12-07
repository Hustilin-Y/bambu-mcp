import { useEffect, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { kindChoices, lineSearch, tareLine } from "./stock.js";

const SHOWN = 30;  // matches listed at once: the search narrows the rest

/* The catalogue's lines and each line in full, read once per session: the catalogue changes only through the
 * assistant, a reopened tab reads it again. */
let lines = null;
const details = new Map();

async function readLines(view) {
  if (!lines) lines = (await view("lines"))?.lines || [];
  return lines;
}

async function readLine(view, id) {
  if (!details.has(id)) details.set(id, await view("line", { id }));
  return details.get(id);
}

function Text({ kb, set, name, title, ...rest }) {
  return (
    <div class="bt-group" role="group" aria-label={title}>
      <span class="bt-field-label">{title}</span>
      <input class="bt-input" aria-label={title} value={kb[name] ?? ""} onInput={(e) => set({ [name]: e.currentTarget.value })} {...rest} />
    </div>
  );
}

/* The search over the catalogue's lines: a tap picks one. */
function Search({ view, onPick, onClose }) {
  const [all, setAll] = useState(lines);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");

  async function load() {
    setError(null);
    try {
      setAll(await readLines(view));
    } catch (reason) {
      setError(String(reason));
    }
  }
  useEffect(() => { if (!all) load(); }, []);

  if (error) {
    return (
      <>
        <p class="bt-error">{error}</p>
        <Button kind="plain" onClick={load}>Повторить</Button>
      </>
    );
  }
  if (!all) return <p class="bt-note">Загружаю линейки…</p>;
  const found = lineSearch(all, query);
  return (
    <div class="bt-picker">
      <div class="bt-line">
        <input type="search" class="bt-input" placeholder="Бренд, материал, название" aria-label="Поиск линейки" value={query} autoFocus
          onInput={(e) => setQuery(e.currentTarget.value)} />
        <Button kind="plain" onClick={onClose}>Отмена</Button>
      </div>
      {found.slice(0, SHOWN).map((l) => (
        <button type="button" key={l.id} class="bt-row" onClick={() => onPick(l.id)}>
          <span class="bt-row-text"><span>{l.title}</span><span class="bt-sub">{l.material} · {l.id}</span></span>
        </button>
      ))}
      {found.length > SHOWN ? <p class="bt-note">Ещё {found.length - SHOWN}, уточни поиск.</p> : null}
      {found.length ? null : <p class="bt-note">Ничего не нашлось.</p>}
    </div>
  );
}

/* The knowledge-base fields of a spool's card (KB item 1): «Линейка» (search over the catalogue, «отвязать»),
 * the spool kind from the line's kinds, the tare with its source, batch, colour slug, seller, purchase date and
 * the «мало» threshold. kb is the caller's draft (strings), set(patch) changes it. card: GET /v1/spools/{id}.
 * view(name, params): the shell's data view. busy: a save is in flight, every control is off until it answers
 * (a save that stays on the card starts the draft again from the answer, typing meanwhile would be lost). */
export function LinePicker({ kb, set, card, view, busy = false }) {
  const spool = card.spool;
  const [picking, setPicking] = useState(false);
  const [line, setLine] = useState(null);  // the picked line in full, for its kinds
  const [lineError, setLineError] = useState(null);
  // The spool's own line comes with the card. A line no longer in the catalogue comes as null with the
  // service's note «линейка <id> не найдена»: there is nothing to read, the owner can unlink or relink.
  const own = kb.line_id && kb.line_id === spool.line_id;
  const gone = own && !card.line;

  useEffect(() => {
    setLineError(null);
    if (!kb.line_id || own) {
      setLine(own ? card.line : null);
      // back on the spool's own line after trying another: its own kind again
      const sold = kindChoices(card.line).map((k) => k.value);
      if (own && card.line && kb.spool_kind && !sold.includes(kb.spool_kind)) set({ spool_kind: spool.spool_kind || "" });
      return undefined;
    }
    let live = true;
    readLine(view, kb.line_id).then((full) => {
      if (!live) return;
      setLine(full);
      const kinds = kindChoices(full).map((k) => k.value);
      // the line sells one kind: it is that one, else the owner picks (a kind of the old line can't stay)
      if (!kinds.includes(kb.spool_kind)) set({ spool_kind: kinds.length === 1 ? kinds[0] : "" });
    }, (reason) => live && setLineError(String(reason)));
    return () => { live = false; };
  }, [kb.line_id, card]);

  const title = !kb.line_id ? "без линейки"
    : gone ? `линейка ${kb.line_id} не найдена`
      : (line && line.id === kb.line_id ? [line.brand, line.name].filter(Boolean).join(" ") : null)
        || lineSearch(lines, "").find((l) => l.id === kb.line_id)?.title || kb.line_id;
  const kinds = kindChoices(line && line.id === kb.line_id ? line : null);
  const fallback = spool.low_stock_default != null ? `${Math.round(spool.low_stock_default)}` : "";

  return (
    <fieldset class="bt-fieldset bt-stock bt-stock-line" disabled={busy} aria-label="Линейка">
      <div class="bt-group" role="group" aria-label="Линейка">
        <span class="bt-field-label">Линейка</span>
        <div class="bt-line">
          <span class={gone ? "bt-line-name bt-note-warn" : "bt-line-name"}>{title}</span>
          {kb.line_id ? <Button kind="plain" onClick={() => set({ line_id: "", spool_kind: "" })}>Отвязать</Button> : null}
          {picking ? null : <Button kind="plain" onClick={() => setPicking(true)}>{kb.line_id ? "Сменить" : "Выбрать"}</Button>}
        </div>
        {lineError ? <p class="bt-error">{lineError}</p> : null}
      </div>
      {picking ? (
        <Search view={view} onClose={() => setPicking(false)} onPick={(id) => {
          setPicking(false);
          if (id !== kb.line_id) set({ line_id: id });
        }} />
      ) : null}
      {kb.line_id && !gone ? (
        <div class="bt-group" role="group" aria-label="Тип катушки">
          <span class="bt-field-label">Тип катушки</span>
          <select class="bt-input" aria-label="Тип катушки" value={kb.spool_kind}
            onChange={(e) => set({ spool_kind: e.currentTarget.value })}>
            <option value="">не указан</option>
            {kb.spool_kind && !kinds.some((k) => k.value === kb.spool_kind)
              ? <option value={kb.spool_kind}>{kb.spool_kind}</option> : null}
            {kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
          </select>
        </div>
      ) : null}
      <p class="bt-note">{tareLine(spool)}</p>
      <Text kb={kb} set={set} name="batch" title="Партия" maxLength={40} />
      <Text kb={kb} set={set} name="colour_slug" title="Цвет в базе" placeholder="например jet-black" maxLength={40}
        autocapitalize="off" spellcheck={false} />
      <Text kb={kb} set={set} name="seller" title="Продавец" maxLength={60} />
      <Text kb={kb} set={set} name="bought_on" title="Куплена" type="date" />
      <Text kb={kb} set={set} name="low_stock_g" title="Порог «мало», г" inputMode="numeric"
        placeholder={fallback ? `по умолчанию ${fallback}` : "0 выключает"} />
    </fieldset>
  );
}
