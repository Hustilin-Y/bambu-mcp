import { cls } from "../ui/cls.js";
import { badgeItems } from "./stock.js";

const WARN = new Set(["low", "dry_due"]);

/* A spool's badges («мало», «пора сушить», «нет калибровки», «без линейки») as the slot sheet's pills, the warn
 * ones orange: nothing when it has none. lastDriedOn adds the drying date to «пора сушить». */
export function Badges({ badges, lastDriedOn = null }) {
  const items = badgeItems(badges, lastDriedOn);
  if (!items.length) return null;
  return (
    <span class="bt-pills" aria-label="Отметки">
      {items.map((b) => <span key={b.key} class={cls("bt-pill", WARN.has(b.key) && "bt-pill-warn")}>{b.label}</span>)}
    </span>
  );
}
