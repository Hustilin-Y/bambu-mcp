/* The tab's colours: --bt-* variables on the .bambu-tab element from Telegram.WebApp.themeParams, re-applied on
 * themeChanged. Every colour in styles.css comes from these. The base ones are Telegram's (the page on
 * secondary_bg_color, cards on section_bg_color or bg_color, as the chat page has them), the rest are mixed from
 * them here (older WebViews have no color-mix()). Without Telegram the v3 mockup's palette for the scheme. */

const BASE = [
  // [variable, themeParams keys in order of preference, fallback light, fallback dark]
  ["--bt-bg", ["secondary_bg_color"], "#eef1f5", "#0f1720"],
  ["--bt-text", ["text_color"], "#0e141b", "#eef2f6"],
  ["--bt-hint", ["subtitle_text_color", "hint_color"], "#55616e", "#9aa8b6"],
  ["--bt-accent", ["button_color", "link_color"], "#2481cc", "#5eb0ef"],
  ["--bt-accent-text", ["button_text_color"], "#ffffff", "#ffffff"],
  ["--bt-accent-ink", ["accent_text_color", "link_color", "button_color"], "#2481cc", "#5eb0ef"],  // accent as text on a card
  ["--bt-card", ["section_bg_color", "bg_color"], "#ffffff", "#16202a"],
  ["--bt-danger", ["destructive_text_color"], "#c62828", "#ff8f8f"],
  ["--bt-field", ["bg_color"], "#ffffff", "#16202a"],  // inputs: white in the light theme, never grey inside a white card
];
const WARN = "#d9822b";  // the «!» and «мало» orange, the same in both themes
const SHADOW = { light: "0 1px 3px rgba(16,24,40,.07)", dark: "0 0 0 1px rgba(255,255,255,.05)" };
const SCRIM = { light: "rgba(14,20,27,.36)", dark: "rgba(0,0,0,.5)" };
const HEX = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i;

/* #rgb or #rrggbb as [r, g, b], null for anything else. */
function rgb(hex) {
  if (typeof hex !== "string" || !HEX.test(hex)) return null;
  const h = hex.length === 4 ? hex.slice(1).split("").map((c) => c + c).join("") : hex.slice(1);
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}

/* a and b (#rrggbb) mixed, t the share of b. */
export function mix(a, b, t) {
  const [x, y] = [rgb(a), rgb(b)];
  return `#${x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

/* A colour at an opacity, as rgba(). */
export function alpha(hex, a) {
  return `rgba(${rgb(hex).join(",")},${a})`;
}

export function themeVars(params, scheme = "light") {
  const dark = scheme === "dark";
  const out = {};
  for (const [name, keys, light, night] of BASE) {
    out[name] = keys.map((k) => params?.[k]).find((v) => rgb(v)) || (dark ? night : light);
  }
  const line = params?.section_separator_color;
  const { "--bt-card": card, "--bt-text": text, "--bt-bg": bg, "--bt-danger": danger } = out;
  Object.assign(out, {
    "--bt-line": rgb(line) ? line : mix(card, text, 0.12),
    "--bt-tile": mix(card, text, 0.05),
    "--bt-track": mix(card, text, 0.1),
    "--bt-plate": mix(card, text, 0.14),
    "--bt-grid": alpha(text, 0.05),
    "--bt-stage-in": mix(card, bg, 0.2),
    "--bt-stage-out": mix(bg, text, 0.06),
    "--bt-chip": alpha(card, dark ? 0.8 : 0.9),
    "--bt-danger-bg": mix(card, danger, 0.12),
    "--bt-warn": WARN,
    "--bt-warn-bg": mix(card, WARN, 0.14),
    "--bt-shadow": SHADOW[dark ? "dark" : "light"],
    "--bt-sheet-shadow": "0 -8px 30px rgba(14,20,27,.18)",
    "--bt-scrim": SCRIM[dark ? "dark" : "light"],
  });
  return out;
}

/* The CSS color-scheme of Telegram's theme: native controls (date and select icons) draw for it. */
export function colorScheme(webApp) {
  return webApp?.colorScheme === "dark" ? "dark" : "light";
}

/* Sets the variables and the color-scheme on node now and on every theme change; returns the unsubscribe. */
export function applyTheme(node, webApp = globalThis.Telegram?.WebApp) {
  const apply = () => {
    const scheme = colorScheme(webApp);
    for (const [name, value] of Object.entries(themeVars(webApp?.themeParams, scheme))) node.style.setProperty(name, value);
    node.style.setProperty("color-scheme", scheme);
  };
  apply();
  webApp?.onEvent?.("themeChanged", apply);
  return () => webApp?.offEvent?.("themeChanged", apply);
}
