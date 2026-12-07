import { useContext } from "preact/hooks";
import { NB } from "../format.js";
import { Tab, usePageState } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { Icon } from "../ui/Icon.jsx";
import { Twice } from "../ui/Twice.jsx";
import { dryValues, dryView, stepDry } from "./slots.js";

/* A card per AMS unit (design 2026-11-28, 17.5), only when the printer can dry and the snapshot lists its units.
 * The panel's values live across state pushes and screen switches. */
export function Dry({ v }) {
  const [picks, setPicks] = usePageState("printer.dryPicks", {});  // unit -> {temp, hours} while its panel is open
  if (!v.dryRange || !v.ams.length) return null;
  const setPick = (unit, pick) => setPicks((before) => ({ ...before, [unit]: pick }));
  return v.ams.map((a) => <DryCard key={a.unit} a={a} v={v} pick={picks[a.unit] || null} setPick={(pick) => setPick(a.unit, pick)} />);
}

function DryCard({ a, v, pick, setPick }) {
  const { actions } = useContext(Tab);
  const d = dryView(a, v.status.state, v.idleStates, v.status.link);
  const off = Boolean(v.down);
  const step = (label, key, by) => (
    <Button kind="plain" disabled={off} onClick={() => setPick(stepDry(pick, key, by, v.dryRange))}>{label}</Button>
  );
  const open = pick && d.actions.includes("open");
  return (
    <div class="bt-card bt-group bt-dry">
      <div class="bt-dry-head">
        <span class="bt-dry-icon"><Icon name="drop" /></span>
        <span class="bt-row-text"><span class="bt-title">Сушка AMS {a.unit}</span><span class="bt-sub">{d.word}</span></span>
      </div>
      {d.line ? <div class="bt-sub">{d.line}</div> : null}
      {d.note ? <div class="bt-note">{d.note}</div> : null}
      {d.actions.includes("open") && !pick ? (
        <Button kind="plain" disabled={off} onClick={() => setPick({ temp: a.preset.temp, hours: a.preset.hours })}>Сушка</Button>
      ) : null}
      {d.actions.includes("stop") ? (
        <Twice label="Остановить" sure="Точно остановить?" off={off} run={() => actions.ask("drystop", { unit: String(a.unit) })} />
      ) : null}
      {open ? (
        <div class="bt-section">
          <div>{a.preset.type} · {pick.temp}{NB}°C · {pick.hours}{NB}ч</div>
          <div class="bt-actions">{step("−5 °C", "temp", -5)}{step("+5 °C", "temp", 5)}{step("−1 ч", "hours", -1)}{step("+1 ч", "hours", 1)}</div>
          <div class="bt-actions">
            <Button kind="primary" disabled={off || actions.waits("dry", dryValues(a.unit, pick))} onClick={() => {
              const values = dryValues(a.unit, pick);
              setPick(null);
              actions.ask("dry", values);
            }}>Начать сушку</Button>
            <Button kind="plain" onClick={() => setPick(null)}>Отмена</Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
