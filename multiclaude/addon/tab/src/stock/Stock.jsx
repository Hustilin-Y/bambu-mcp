import { useEffect, useRef, useState } from "preact/hooks";
import { usePageState } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { useBack } from "../ui/back.js";
import { Card } from "./Card.jsx";
import { List } from "./List.jsx";
import { NewSpool } from "./NewSpool.jsx";
import { SortSheet } from "./SortSheet.jsx";
import { hostError } from "../api.js";
import { loadSort, saveSort, viewParams } from "./stock.js";

/* «Склад» (print tab v2, steps 2 and 3, v3 look in step S): the list from the stock view, a spool's card with the
 * knowledge base blocks (it reads `view spool` itself), a new spool and the sort in bottom sheets. The list
 * comes from `view spools` when the screen opens and after the retired toggle, and from a write's
 * `data.spools` after a change. A failed read shows the router's error and keeps the last list. Search and the
 * material chip live for the page, the sort in storage (it survives a closed tab).
 * api: the shell's (view, request), host: the chat page's (back), toast(text), symbol: the currency's. */
export function Stock({ api, host, toast, symbol }) {
  const [inv, setInv] = useState(null);
  const [all, setAll] = useState(false);
  const [error, setError] = useState(null);
  const [query, setQuery] = usePageState("stock.query", "");
  const [material, setMaterial] = usePageState("stock.material", "");
  const [sort, setSort] = useState(() => loadSort());
  const [sheet, setSheet] = useState(null);  // null, "sort" or "new"
  const [open, setOpen] = useState(null);  // null or a spool's id
  const asked = useRef(0);  // only the newest read's answer counts
  const top = useRef(null);

  async function load(withAll) {
    const mine = ++asked.current;
    try {
      const data = await api.view("spools", viewParams(withAll));
      if (mine !== asked.current) return;
      if (data) setInv(data);
      setError(null);
    } catch (reason) {
      if (mine === asked.current) setError(String(reason));
    }
  }

  useEffect(() => { load(all); }, [all]);

  /* Sends a write, toasts its answer, and takes the fresh list it carries (or reads it again when the
   * answer came without one). Resolves to the router's answer. */
  async function run(action, values) {
    let answer;
    try {
      answer = await api.request(action, values);
    } catch (reason) {
      answer = { error: `Не отправилось: ${hostError(reason?.message || reason)}` };
    }
    if (answer?.error) toast(answer.error);
    else if (answer?.text) toast(answer.text);
    if (answer?.data?.spools) {
      asked.current++;  // an older read must not overwrite the fresher list
      setInv(answer.data.spools);
      setError(null);
    } else if (answer?.text && !answer.error) {
      load(all);
    }
    return answer;
  }

  const close = () => setOpen(null);
  const opened = open !== null;
  function pickSort(key) {
    setSort(key);
    saveSort(key);
    setSheet(null);
  }

  // «Убранные» holds Telegram's back button while shown: back returns to the list. The card takes it while it is
  // open (over «Убранные» too); a sheet over it takes it from the card and gives it back.
  useBack(all, () => setAll(false));
  useBack(opened, close);
  useEffect(() => {
    if (opened) top.current?.scrollIntoView?.({ block: "start" });
  }, [opened]);

  let body;
  if (!inv) {
    body = error ? (
      <>
        <p class="bt-error">{error}</p>
        <Button kind="plain" onClick={() => load(all)}>Повторить</Button>
      </>
    ) : <p class="bt-stock-loading">Загружаю склад…</p>;
  } else if (opened) {
    const spool = (inv.spools || []).find((s) => s.id === open);
    body = spool ? <Card key={spool.id} spool={spool} inv={inv} symbol={symbol} run={run} view={api.view} onDone={close} />
      : <p class="bt-note">Катушки больше нет в списке.</p>;
  } else {
    body = (
      <List inv={inv} all={all} query={query} material={material} sort={sort} onQuery={setQuery} onMaterial={setMaterial}
        onSort={() => setSheet("sort")} onToggle={() => setAll(!all)} onOpen={setOpen} />
    );
  }
  const bar = inv && !opened && !all;
  return (
    <div class="bt-stock" ref={top}>
      {opened && !host?.back ? <button type="button" class="bt-link" onClick={close}>‹ Назад</button> : null}
      {inv && error ? <p class="bt-error">{error}</p> : null}
      {body}
      {bar ? (
        <div class="bt-stock-bar">
          <Button onClick={() => setSheet("new")}>+ Новая катушка</Button>
        </div>
      ) : null}
      <SortSheet open={sheet === "sort" && !opened} value={sort} onPick={pickSort} onClose={() => setSheet(null)} />
      {sheet === "new" ? <NewSpool inv={inv} symbol={symbol} run={run} onDone={() => setSheet(null)} /> : null}
    </div>
  );
}
