import { useContext } from "preact/hooks";
import { busyLabel } from "../actions.js";
import { Tab } from "../tab.js";
import { cls } from "./cls.js";
import { Icon } from "./Icon.jsx";

/* A button for a router action: disabled while it waits (or when off), a wait sign while its own request runs.
 * kind as Button's, aria: an icon-only button's label, then: called after the press. Values travel as strings. */
export function Act({ action, values = {}, off = false, kind = "plain", icon, aria, then, class: className, children }) {
  const { actions } = useContext(Tab);
  const mine = actions.mine(action, values);
  return (
    <button type="button" class={cls("bt-button", `bt-button-${kind}`, aria && "bt-icon-button", className)}
      disabled={off || actions.waits(action, values)} onClick={() => { actions.ask(action, values); then?.(); }}
      aria-label={aria || undefined} title={aria || undefined}>
      {mine ? busyLabel(action, Boolean(aria)) : <>{icon ? <Icon name={icon} /> : null}{children}</>}
    </button>
  );
}
