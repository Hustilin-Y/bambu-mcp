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
const GOOD = { light: "#18793a", dark: "#5cc97b" };  // the cheaper price green, 4.5:1 on the card in each scheme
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

/* WCAG 2.x relative luminance of #rgb or #rrggbb. */
export function luminance(hex) {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/* WCAG contrast ratio of two colours, 1 to 21. */
export function contrast(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

const READABLE = 4.5;  // WCAG AA for the buttons' 15/600 text (not large text)
const full = (hex) => mix(hex, hex, 0);  // #rgb as #rrggbb

/* An accent button's fill and text: the wanted text (light scheme Telegram's button text, dark scheme the
 * theme's darkest colour), the fill moved away from it 2 % a step (at most 30 %) until 4.5:1, else the fill
 * as given with black or white, whichever reads better. */
export function accentPair(accent, preferred, ink, scheme = "light") {
  const text = full(scheme === "dark" ? ink : preferred);
  const fill = full(accent);
  const away = luminance(text) > luminance(fill) ? "#000000" : "#ffffff";
  for (let step = 0; step <= 15; step++) {
    const moved = mix(fill, away, step * 0.02);
    if (contrast(moved, text) >= READABLE) return { accent: moved, text };
  }
  return { accent: fill, text: contrast(fill, "#000000") >= contrast(fill, "#ffffff") ? "#000000" : "#ffffff" };
}

/* A text colour readable on bg (4.5:1): color moved toward black or white, whichever bg is further from, 4 % a
 * step. The «блокирует проверку» orange on a white card, as is, reads at about 2.9:1. */
export function readableOn(color, bg, min = READABLE) {
  const away = luminance(full(bg)) > 0.18 ? "#000000" : "#ffffff";
  for (let step = 0; step <= 25; step++) {
    const moved = mix(full(color), away, step * 0.04);
    if (contrast(moved, full(bg)) >= min) return moved;
  }
  return away;
}

export function themeVars(params, scheme = "light") {
  const dark = scheme === "dark";
  const out = {};
  for (const [name, keys, light, night] of BASE) {
    out[name] = keys.map((k) => params?.[k]).find((v) => rgb(v)) || (dark ? night : light);
  }
  const line = params?.section_separator_color;
  const { "--bt-card": card, "--bt-text": text, "--bt-bg": bg, "--bt-danger": danger } = out;
  const ink = [bg, card, text].sort((a, b) => luminance(a) - luminance(b))[0];
  const button = accentPair(out["--bt-accent"], out["--bt-accent-text"], ink, scheme);
  const dangerBg = mix(card, danger, 0.12);
  // the red as text on everything it sits on (its own tint, the card, the page): Telegram's dark
  // destructive_text_color #ec3942 on its tint reads at about 3.7:1
  const dangerText = [dangerBg, card, bg].reduce((c, under) => readableOn(c, under), danger);
  // the «!» badge: the orange fill with the theme's darkest colour, the fill lightened only if needed
  // (white on the orange reads at about 2.9:1)
  const alert = accentPair(WARN, ink, ink, scheme);
  // the orange and the green as text, on their own tint (the pills), the card and the page: the orange
  // «мало» pill on its tint in the light scheme read at about 2.6:1
  const warnBg = mix(card, WARN, 0.14);
  const warnText = [warnBg, card, bg].reduce((c, under) => readableOn(c, under), WARN);
  const good = GOOD[dark ? "dark" : "light"];
  const goodBg = mix(card, good, 0.14);
  const goodText = [goodBg, card, bg].reduce((c, under) => readableOn(c, under), good);
  Object.assign(out, {
    "--bt-accent": button.accent,
    "--bt-accent-text": button.text,
    "--bt-line": rgb(line) ? line : mix(card, text, 0.12),
    "--bt-tile": mix(card, text, 0.05),
    "--bt-track": mix(card, text, 0.1),
    "--bt-plate": mix(card, text, 0.14),
    "--bt-grid": alpha(text, 0.05),
    "--bt-stage-in": mix(card, bg, 0.2),
    "--bt-stage-out": mix(bg, text, 0.06),
    "--bt-chip": alpha(card, dark ? 0.8 : 0.9),
    "--bt-danger-bg": dangerBg,
    "--bt-danger-text": dangerText,
    "--bt-warn": WARN,
    "--bt-warn-bg": warnBg,
    "--bt-warn-text": warnText,
    "--bt-warn-fill": alert.accent,
    "--bt-warn-on": alert.text,
    "--bt-good": good,
    "--bt-good-bg": goodBg,
    "--bt-good-text": goodText,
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
