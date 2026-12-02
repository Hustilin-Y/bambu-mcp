/* The tab's colours: --bt-* variables on the .bambu-tab element from Telegram.WebApp.themeParams,
 * re-applied on themeChanged. Every colour in styles.css comes from these. As the chat page (app.css) and the
 * legacy views have them: the page on secondary_bg_color, cards on section_bg_color or bg_color. */

const VARS = [
  // [variable, themeParams keys in order of preference, fallback (Telegram's light theme)]
  ["--bt-bg", ["secondary_bg_color"], "#efeff4"],
  ["--bt-text", ["text_color"], "#000000"],
  ["--bt-hint", ["hint_color"], "#999999"],
  ["--bt-accent", ["button_color", "link_color"], "#2481cc"],
  ["--bt-accent-text", ["button_text_color"], "#ffffff"],
  ["--bt-card", ["section_bg_color", "bg_color"], "#ffffff"],
  ["--bt-danger", ["destructive_text_color"], "#e53935"],
  ["--bt-field", ["bg_color"], "#ffffff"],  // inputs: white in the light theme, never grey inside a white card
];

export function themeVars(params) {
  const out = {};
  for (const [name, keys, fallback] of VARS) {
    out[name] = keys.map((k) => params?.[k]).find((v) => typeof v === "string" && v) || fallback;
  }
  return out;
}

/* The CSS color-scheme of Telegram's theme: native controls (date and select icons) draw for it. */
export function colorScheme(webApp) {
  return webApp?.colorScheme === "dark" ? "dark" : "light";
}

/* Sets the variables and the color-scheme on node now and on every theme change; returns the unsubscribe. */
export function applyTheme(node, webApp = globalThis.Telegram?.WebApp) {
  const apply = () => {
    for (const [name, value] of Object.entries(themeVars(webApp?.themeParams))) node.style.setProperty(name, value);
    node.style.setProperty("color-scheme", colorScheme(webApp));
  };
  apply();
  webApp?.onEvent?.("themeChanged", apply);
  return () => webApp?.offEvent?.("themeChanged", apply);
}
