import { useEffect, useRef, useState } from "preact/hooks";
import { Button } from "../ui/Button.jsx";
import { Card } from "./Card.jsx";
import { List } from "./List.jsx";
import { NewSpool } from "./NewSpool.jsx";
import { hostError } from "../api.js";
import { viewParams } from "./stock.js";

/* «Склад» (print tab v2, steps 2 and 3): the list from the stock view, a spool's card with the knowledge base
 * blocks (it reads `view spool` itself), a new spool. The list comes
 * from `view spools` when the screen opens and after the retired toggle, and from a write's `data.spools`
 * after a change. A failed read shows the router's error and keeps the last list.
 * api: the shell's (view, request), host: the chat page's (back), toast(text), symbol: the currency's. */
export function Stock({ api, host, toast, symbol }) {
  const [inv, setInv] = useState(null);
  const [all, setAll] = useState(false);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [material, setMaterial] = useState("");
  const [open, setOpen] = useState(null);  // null, "new" or a spool's id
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

  // The card takes Telegram's back button while it is open (and gives it back when the screen goes).
  useEffect(() => {
    if (!opened) return undefined;
    top.current?.scrollIntoView?.({ block: "start" });
    if (!host?.back) return undefined;
    host.back(close);
    return () => host.back(null);
  }, [opened]);

  let body;
  if (!inv) {
    body = error ? (
      <>
        <p class="bt-error">{error}</p>
        <Button kind="plain" onClick={() => load(all)}>Повторить</Button>
      </>
    ) : <p class="bt-stock-loading">Загружаю склад…</p>;
  } else if (open === "new") {
    body = <NewSpool inv={inv} symbol={symbol} run={run} onDone={close} />;
  } else if (opened) {
    const spool = (inv.spools || []).find((s) => s.id === open);
    body = spool ? <Card key={spool.id} spool={spool} inv={inv} symbol={symbol} run={run} view={api.view} onDone={close} />
      : <p class="bt-note">Катушки больше нет в списке.</p>;
  } else {
    body = (
      <List inv={inv} all={all} query={query} material={material} onQuery={setQuery} onMaterial={setMaterial}
        onToggle={() => setAll(!all)} onOpen={setOpen} onNew={() => setOpen("new")} />
    );
  }
  return (
    <div class="bt-stock" ref={top}>
      {opened && !host?.back ? <button type="button" class="bt-link" onClick={close}>‹ Назад</button> : null}
      {inv && error ? <p class="bt-error">{error}</p> : null}
      {body}
    </div>
  );
}
