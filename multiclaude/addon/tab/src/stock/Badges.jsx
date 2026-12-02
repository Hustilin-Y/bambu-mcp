import { cls } from "../ui/cls.js";
import { badgeItems } from "./stock.js";

const WARN = new Set(["low", "dry_due"]);

/* A spool's badges («мало», «пора сушить», «нет калибровки», «без линейки»): nothing when it has none.
 * lastDriedOn adds the drying date to «пора сушить». */
export function Badges({ badges, lastDriedOn = null }) {
  const items = badgeItems(badges, lastDriedOn);
  if (!items.length) return null;
  return (
    <span class="bt-badges" aria-label="Отметки">
      {items.map((b) => <span key={b.key} class={cls("bt-badge", WARN.has(b.key) && "bt-badge-warn")}>{b.label}</span>)}
    </span>
  );
}
