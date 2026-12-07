import { useContext, useState } from "preact/hooks";
import { capabilitiesOf } from "./confirm.js";
import { Tab } from "./tab.js";
import { Button } from "./ui/Button.jsx";
import { Sheet } from "./ui/Sheet.jsx";

/* «Что умеет система ▸»: asks "capabilities" and lists the printer, the tools by class and the buttons. */
export function Capabilities() {
  const { actions } = useContext(Tab);
  const [caps, setCaps] = useState(null);
  async function open() {
    const answer = await actions.ask("capabilities");
    const read = answer?.text ? capabilitiesOf(answer.text) : null;
    if (read) setCaps(read);
  }
  return (
    <>
      <Button kind="plain" disabled={actions.waits("capabilities")} onClick={open}>Что умеет система ▸</Button>
      <Sheet open={Boolean(caps)} title="Что умеет система" onClose={() => setCaps(null)}>
        {caps ? (
          <div class="bt-stock">
            <p class="bt-note">{caps.line}</p>
            {caps.unverified ? <p class="bt-note">{caps.unverified}</p> : null}
            {caps.groups.map((g) => (
              <div class="bt-group" key={g.title}>
                <div class="bt-title">{g.title}</div>
                {g.rows.map(([name, summary]) => <div class="bt-hist" key={name}><code>{name}</code><span class="bt-sub">{summary}</span></div>)}
              </div>
            ))}
            <div class="bt-group">
              <div class="bt-title">Кнопки</div>
              {caps.buttons.map(([label, what]) => <div class="bt-hist" key={label}><span>{label}</span><span class="bt-sub">{what}</span></div>)}
            </div>
            <Button kind="plain" onClick={() => setCaps(null)}>Закрыть</Button>
          </div>
        ) : null}
      </Sheet>
    </>
  );
}
