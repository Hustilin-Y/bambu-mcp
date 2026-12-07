/*
 * The Print tab of the chat Mini App (bambu add-in), print tab v2 (design 2026-12-01, section 4). Built by Vite
 * into relay-public/print.js: the chat page imports it and calls mount(root, api). Public like the rest of
 * relay-public: nothing private in here. viewer.js and toolpath.js stay files of their own beside it, loaded at
 * runtime only when a detail or the stage needs them, so this bundle stays small.
 */
import { render } from "preact";
import { createApi } from "./api.js";
import { Shell } from "./shell.jsx";
import css from "./styles.css?inline";
import { ICON_CSS } from "./icons.js";
import { applyTheme } from "./theme.js";

/* The one rule outside .bambu-tab: the chat page's tab box takes the page colour, so no band shows under a short
 * screen (moved from legacy-print.js in step 5). --bg is the chat page's own variable, --bt-* live only inside. */
const HOST_CSS = ".addon-tab:has(> .bambu-tab) { background: var(--bg); }";

export function mount(root, hostApi) {
  const doc = root.ownerDocument || globalThis.document;
  const tab = doc.createElement("div");
  tab.className = "bambu-tab";
  const style = doc.createElement("style");
  style.textContent = `${css}
${ICON_CSS}
${HOST_CSS}`;
  const app = doc.createElement("div");
  tab.append(style, app);
  root.append(tab);
  applyTheme(tab);
  render(<Shell host={hostApi} api={createApi(hostApi)} />, app);
}
