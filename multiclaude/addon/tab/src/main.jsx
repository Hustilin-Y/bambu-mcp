/*
 * The Print tab of the chat Mini App (bambu add-in), print tab v2 (design 2026-12-01, section 4). Built by Vite
 * into relay-public/print.js: the chat page imports it and calls mount(root, api). Public like the rest of
 * relay-public: nothing private in here. The legacy views stay a file of their own beside it, loaded at
 * runtime, so this bundle stays small and legacy keeps its own imports (spools.js, viewer.js, toolpath.js).
 */
import { render } from "preact";
import { createApi } from "./api.js";
import { Shell } from "./shell.jsx";
import css from "./styles.css?inline";
import { applyTheme } from "./theme.js";

/* global __LEGACY_URL__ */
// "./legacy-print.js" once built: a dynamic import resolves against this module, so relay-public's own file.
const loadLegacy = () => import(/* @vite-ignore */ __LEGACY_URL__);

export function mount(root, hostApi) {
  const doc = root.ownerDocument || globalThis.document;
  const tab = doc.createElement("div");
  tab.className = "bambu-tab";
  const style = doc.createElement("style");
  style.textContent = css;
  const app = doc.createElement("div");
  tab.append(style, app);
  root.append(tab);
  applyTheme(tab);
  render(<Shell host={hostApi} api={createApi(hostApi)} loadLegacy={loadLegacy} />, app);
}
