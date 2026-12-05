// The Preact shell's pure logic (print tab v2, design 4). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { SEGMENTS, SEGMENT_KEY, loadSegment, pickSegment, saveSegment } from "../../multiclaude/addon/tab/src/segment.js";
import { accentPair, alpha, applyTheme, colorScheme, contrast, mix, themeVars } from "../../multiclaude/addon/tab/src/theme.js";
import { namedKeys, picturesOf } from "../../multiclaude/addon/tab/src/pictures.js";
import { createApi } from "../../multiclaude/addon/tab/src/api.js";

const memory = (init = {}) => {
  const data = { ...init };
  return { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); }, data };
};

test("the segments are Принтер, Модели, Склад", () => {
  assert.deepEqual(SEGMENTS.map((s) => [s.id, s.label]), [["printer", "Принтер"], ["models", "Модели"], ["spools", "Склад"]]);
});

test("the shell picks the stored segment and defaults to Принтер", () => {
  assert.equal(pickSegment("models"), "models");
  assert.equal(pickSegment("spools"), "spools");
  for (const stored of [null, undefined, "", "odd", "__proto__"]) assert.equal(pickSegment(stored), "printer");
});

test("the segment choice is kept in storage, and missing or broken storage is no error", () => {
  const storage = memory();
  assert.equal(loadSegment(storage), "printer");
  saveSegment("models", storage);
  assert.equal(storage.data[SEGMENT_KEY], "models");
  assert.equal(loadSegment(storage), "models");
  const broken = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  assert.equal(loadSegment(broken), "printer");
  assert.doesNotThrow(() => saveSegment("models", broken));
  assert.equal(loadSegment(undefined), "printer");
  assert.doesNotThrow(() => saveSegment("models", undefined));
});

test("theme maps a dark themeParams to the tab's variables as the chat page does", () => {
  // the chat page (app.css): the page on secondary_bg_color, cards on section_bg_color, else bg_color
  const vars = themeVars({ bg_color: "#17212b", text_color: "#f5f5f5", hint_color: "#708499", button_color: "#5288c1",
    button_text_color: "#ffffff", secondary_bg_color: "#232e3c", destructive_text_color: "#ec3942" });
  const base = { "--bt-bg": "#232e3c", "--bt-text": "#f5f5f5", "--bt-hint": "#708499",
    "--bt-card": "#17212b", "--bt-danger": "#ec3942", "--bt-field": "#17212b" };
  for (const [name, value] of Object.entries(base)) assert.equal(vars[name], value, name);
  assert.equal(themeVars({ bg_color: "#17212b", section_bg_color: "#1d2733" })["--bt-card"], "#1d2733");
});

test("the tab's color-scheme follows Telegram's, so native date and select icons read on dark", () => {
  assert.equal(colorScheme({ colorScheme: "dark" }), "dark");
  assert.equal(colorScheme({ colorScheme: "light" }), "light");
  assert.equal(colorScheme(undefined), "light");
  const handlers = {};
  const webApp = { colorScheme: "dark", themeParams: {}, onEvent: (name, fn) => { handlers[name] = fn; }, offEvent: () => {} };
  const set = {};
  const node = { style: { setProperty: (name, value) => { set[name] = value; } } };
  applyTheme(node, webApp);
  assert.equal(set["color-scheme"], "dark");
  webApp.colorScheme = "light";
  handlers.themeChanged();
  assert.equal(set["color-scheme"], "light");
});

test("theme falls back to readable colours when Telegram gives none", () => {
  const vars = themeVars(undefined);
  for (const name of ["--bt-bg", "--bt-text", "--bt-hint", "--bt-accent", "--bt-accent-text", "--bt-card", "--bt-danger"]) {
    assert.match(vars[name], /^#[0-9a-f]{6}$/i, name);
  }
  assert.notEqual(vars["--bt-bg"], vars["--bt-text"]);
  assert.equal(themeVars({ secondary_bg_color: "#000000" })["--bt-bg"], "#000000");
  assert.notEqual(vars["--bt-bg"], vars["--bt-card"]);
  assert.equal(themeVars({ section_bg_color: "#111111" })["--bt-card"], "#111111");
});

function host(answer) {
  const calls = [];
  const listeners = [];
  return { calls, listeners, request: async (action, values) => { calls.push([action, values]); return typeof answer === "function" ? answer() : answer; },
    onState: (cb) => listeners.push(cb), toast() {}, el() {} };
}

test("view() sends the name with its params as strings and resolves to the data", async () => {
  const h = host({ text: "ok", data: { spools: [1] } });
  const api = createApi(h);
  assert.deepEqual(await api.view("spools", { all: true, id: 4, skip: null }), { spools: [1] });
  assert.deepEqual(h.calls, [["view", { name: "spools", all: true, id: "4" }]]);
});

test("view() rejects with the router's Russian error", async () => {
  const api = createApi(host({ error: "Сервис не отвечает" }));
  await assert.rejects(api.view("spools"), (e) => e === "Сервис не отвечает");
});

test("view() rejects in Russian when the request could not be sent", async () => {
  const api = createApi(host(() => { throw new Error("offline"); }));
  await assert.rejects(api.view("spools"), (e) => e === "Не отправилось: offline");
});

test("the chat host's English errors reach the page in Russian", async () => {
  const cases = {
    "too many requests": "Слишком много запросов сразу. Повтори через пару секунд.",
    "answer too large": "Ответ слишком большой для вкладки.",
    "answer not JSON": "Ответ не прочитался.",
    "nothing came back": "Ответа нет.",
    "that add-in can't do it now": "Дополнение сейчас не может это сделать.",
    "the relay answered 502": "Релей ответил 502.",
    "Сервис печати не отвечает.": "Сервис печати не отвечает.",
  };
  for (const [english, russian] of Object.entries(cases)) {
    assert.deepEqual(await createApi(host({ error: english })).request("spool", {}), { error: russian }, english);
    await assert.rejects(createApi(host({ error: english })).view("spools"), (e) => e === russian, english);
    for (const text of Object.values(cases)) assert.ok(!/[;—]/.test(text));
  }
  await assert.rejects(createApi(host(() => { throw new Error("the relay answered 503"); })).view("spools"),
    (e) => e === "Не отправилось: Релей ответил 503.");
});

test("request() and onState() pass through to the host", async () => {
  const h = host({ text: "ok" });
  const api = createApi(h);
  assert.deepEqual(await api.request("camera", {}), { text: "ok" });
  const seen = [];
  api.onState((s) => seen.push(s));
  h.listeners[0]({ updated: 1 });
  assert.deepEqual(seen, [{ updated: 1 }]);
});

test("onState hooks the host once, fans out and replays the last state to a late listener", () => {
  const h = host({ text: "ok" });
  const api = createApi(h);
  const first = [];
  const late = [];
  api.onState((s) => first.push(s));
  h.listeners[0]({ updated: 1 });
  const off = api.onState((s) => late.push(s));
  assert.equal(h.listeners.length, 1);
  assert.deepEqual(late, [{ updated: 1 }]);
  off();
  h.listeners[0]({ updated: 2 });
  assert.deepEqual(first, [{ updated: 1 }, { updated: 2 }]);
  assert.deepEqual(late, [{ updated: 1 }]);
});

test("request() never rejects: a send failure answers in Russian, for the shell and legacy alike", async () => {
  const api = createApi(host(() => { throw new Error("the relay answered 502"); }));
  assert.deepEqual(await api.request("models", {}), { error: "Не отправилось: Релей ответил 502." });
  assert.deepEqual(await createApi(host(() => { throw "offline"; })).request("camera"), { error: "Не отправилось: offline" });
});

test("inputs sit on Telegram's bg_color (white in the light theme), not the grey page colour", () => {
  assert.equal(themeVars({ bg_color: "#ffffff", secondary_bg_color: "#efeff4" })["--bt-field"], "#ffffff");
  assert.equal(themeVars({ bg_color: "#17212b", secondary_bg_color: "#232e3c" })["--bt-field"], "#17212b");
  assert.equal(themeVars(undefined)["--bt-field"], "#ffffff");
});

test("the v3 tokens: the mockup's palette per scheme when Telegram gives nothing", () => {
  assert.equal(themeVars({}, "light")["--bt-bg"], "#eef1f5");
  assert.equal(themeVars({}, "dark")["--bt-bg"], "#0f1720");
  assert.equal(themeVars({}, "dark")["--bt-card"], "#16202a");
  assert.notEqual(themeVars({}, "light")["--bt-shadow"], themeVars({}, "dark")["--bt-shadow"]);
});

test("the v3 tokens are mixed from Telegram's colours", () => {
  const vars = themeVars({ section_bg_color: "#ffffff", text_color: "#000000" });
  assert.equal(vars["--bt-tile"], "#f2f2f2");
  assert.equal(vars["--bt-track"], "#e6e6e6");
  assert.equal(vars["--bt-line"], "#e0e0e0");
  assert.equal(themeVars({ section_separator_color: "#123456" })["--bt-line"], "#123456");
  assert.equal(mix("#000000", "#ffffff", 0.5), "#808080");
  assert.equal(alpha("#fff", 0.5), "rgba(255,255,255,0.5)");
});

test("a themeParams value that is not a hex colour falls back to the scheme's", () => {
  const vars = themeVars({ section_bg_color: "rgb(1,2,3)", bg_color: "#fafafa" }, "light");
  assert.equal(vars["--bt-card"], "#fafafa");
  assert.equal(themeVars({ text_color: "red" }, "dark")["--bt-text"], "#eef2f6");
  for (const value of Object.values(themeVars({ text_color: "oops" }))) assert.ok(!/NaN|undefined/.test(value), value);
});

test("the accent as text prefers Telegram's accent_text_color", () => {
  assert.equal(themeVars({ accent_text_color: "#aa0000", link_color: "#00aa00" })["--bt-accent-ink"], "#aa0000");
  assert.equal(themeVars({ link_color: "#00aa00" })["--bt-accent-ink"], "#00aa00");
});

test("the logo is a picture of the state's own, kept while named", () => {
  assert.equal(picturesOf([], { key: "k", at: 1 }).logo.key, "k");
  assert.equal(picturesOf([]).logo, null);
  assert.ok(namedKeys({ files: [], logo: { key: "k", at: 1 } }).has("k"));
});

test("the shell owns every segment: no legacy loader, «Модели» is its own (step 5)", async () => {
  const src = (name) => readFileSync(new URL(`../../multiclaude/addon/tab/src/${name}`, import.meta.url), "utf8");
  const main = src("main.jsx");
  const shell = src("shell.jsx");
  assert.ok(!/loadLegacy|__LEGACY_URL__/.test(main), "main.jsx still loads legacy");
  assert.ok(!/mountLegacy|loadLegacy|bt-legacy/.test(shell), "shell.jsx still mounts legacy");
  assert.match(shell, /<Models \/>/);
  assert.ok(!/state\?\.models|next\?\.models/.test(shell + src("detail/Detail.jsx")), "the catalog is no longer pushed");
});

// -- accent buttons: text from contrast (plan 2026-12-04-print-tab-stock-v3, Task S1) --------------------

const DARK_TG = { bg_color: "#17212b", text_color: "#f5f5f5", hint_color: "#708499", button_color: "#5288c1",
  button_text_color: "#ffffff", secondary_bg_color: "#232e3c" };
const LIGHT_TG = { button_color: "#2481cc", button_text_color: "#ffffff", bg_color: "#ffffff",
  secondary_bg_color: "#efeff3", text_color: "#000000" };
const pair = (vars) => contrast(vars["--bt-accent"], vars["--bt-accent-text"]);
const lum = (hex) => contrast(hex, "#000000");  // higher is lighter

test("contrast is WCAG's ratio", () => {
  assert.equal(contrast("#ffffff", "#000000"), 21);
  assert.equal(Math.round(contrast("#2481cc", "#ffffff") * 100) / 100, 4.13);
  assert.equal(contrast("#2481cc", "#ffffff"), contrast("#ffffff", "#2481cc"));
});

test("accent buttons read at 4.5:1 in both fallback palettes: white text in light, dark text in dark", () => {
  const light = themeVars({}, "light");
  const dark = themeVars({}, "dark");
  assert.ok(pair(light) >= 4.5, String(pair(light)));
  assert.ok(pair(dark) >= 4.5, String(pair(dark)));
  assert.equal(light["--bt-accent-text"], "#ffffff");
  assert.ok(lum(dark["--bt-accent-text"]) < lum(dark["--bt-accent"]), "dark theme: the text is darker than the fill");
});

test("Telegram-like themes all reach 4.5:1 on accent buttons", () => {
  const themes = [
    [LIGHT_TG, "light"], [DARK_TG, "dark"],
    [{ ...LIGHT_TG, button_color: "#3390ec" }, "light"],
    [{ ...LIGHT_TG, button_color: "#007aff" }, "light"],
    [{ ...DARK_TG, button_color: "#2ea6ff", bg_color: "#18222d" }, "dark"],
    [{ ...DARK_TG, button_color: "#8774e1", bg_color: "#212121", secondary_bg_color: "#0f0f0f" }, "dark"],
  ];
  for (const [params, scheme] of themes) {
    const vars = themeVars(params, scheme);
    assert.ok(pair(vars) >= 4.5, `${params.button_color} ${scheme}: ${pair(vars)}`);
    assert.match(vars["--bt-accent"], /^#[0-9a-f]{6}$/);
    assert.match(vars["--bt-accent-text"], /^#[0-9a-f]{6}$/);
  }
});

test("the fill moves only as far as needed", () => {
  assert.equal(themeVars(LIGHT_TG, "light")["--bt-accent"], "#2279c0");
  assert.equal(themeVars(LIGHT_TG, "light")["--bt-accent-text"], "#ffffff");
  assert.equal(themeVars({}, "dark")["--bt-accent"], "#5eb0ef");
  const dark = themeVars(DARK_TG, "dark");
  assert.equal(dark["--bt-accent-text"], "#17212b");
  assert.ok(contrast(dark["--bt-accent"], "#5288c1") < 1.1, dark["--bt-accent"]);
});

test("a passing pair stays as Telegram gives it, odd values still give #rrggbb", () => {
  assert.deepEqual(accentPair("#ffd400", "#000000", "#0e141b", "light"), { accent: "#ffd400", text: "#000000" });
  const vars = themeVars({ button_color: "#28c", text_color: "#000" }, "light");
  assert.match(vars["--bt-accent"], /^#[0-9a-f]{6}$/);
  assert.ok(pair(vars) >= 4.5);
});

test("the accent as text on a card is not moved", () => {
  assert.equal(themeVars(LIGHT_TG, "light")["--bt-accent-ink"], "#2481cc");
  assert.equal(themeVars({}, "dark")["--bt-accent-ink"], "#5eb0ef");
});

// -- Telegram's back button as a stack: a sheet over a card gives the button back to the card ------------

test("the back stack: the newest holder gets the button, a release hands it to the one under it", async () => {
  const { backStack } = await import("../../multiclaude/addon/tab/src/ui/back.js");
  const set = [];
  const host = { back: (fn) => set.push(fn) };
  const card = () => "card";
  const sheet = () => "sheet";
  const releaseCard = backStack(host).hold(card);
  assert.equal(set.at(-1)(), "card");
  const releaseSheet = backStack(host).hold(sheet);
  assert.equal(set.at(-1)(), "sheet");
  releaseSheet();
  assert.equal(set.at(-1)(), "card");
  releaseCard();
  assert.equal(set.at(-1), null);
  releaseCard();  // twice is no error and changes nothing
  assert.equal(set.at(-1), null);
  assert.equal(backStack(host), backStack(host));
});

test("the back stack releases out of order without losing the top", async () => {
  const { backStack } = await import("../../multiclaude/addon/tab/src/ui/back.js");
  const set = [];
  const host = { back: (fn) => set.push(fn) };
  const a = backStack(host).hold(() => "a");
  backStack(host).hold(() => "b");
  a();
  assert.equal(set.at(-1)(), "b");
});

// -- danger text and the «!» badge: derived for 4.5:1 (fix/tab-polish-head) -------------------------------

const THEMES = [
  [{}, "light"], [{}, "dark"], [LIGHT_TG, "light"], [DARK_TG, "dark"],
  [{ ...LIGHT_TG, destructive_text_color: "#ff3b30" }, "light"],
  [{ ...DARK_TG, destructive_text_color: "#ec3942" }, "dark"],
  [{ ...DARK_TG, destructive_text_color: "#ec3942", bg_color: "#212121", secondary_bg_color: "#0f0f0f" }, "dark"],
];

const DARK_TG_RED = { ...DARK_TG, destructive_text_color: "#ec3942" };

test("the danger text reads at 4.5:1 on its tint, the card and the page in every theme", () => {
  for (const [params, scheme] of THEMES) {
    const v = themeVars(params, scheme);
    for (const under of ["--bt-danger-bg", "--bt-card", "--bt-bg"]) {
      const ratio = contrast(v["--bt-danger-text"], v[under]);
      assert.ok(ratio >= 4.5, `${params.destructive_text_color} ${scheme} on ${under}: ${ratio}`);
    }
    assert.match(v["--bt-danger-text"], /^#[0-9a-f]{6}$/);
  }
  // Telegram's dark red was 3.7:1 on its tint, and a red that passes stays as given
  assert.ok(contrast("#ec3942", themeVars(DARK_TG_RED, "dark")["--bt-danger-bg"]) < 4.5);
  assert.equal(themeVars({}, "light")["--bt-danger-text"], "#c62828");
  assert.equal(themeVars({}, "dark")["--bt-danger-text"], "#ff8f8f");
});

test("the «!» badge reads at 4.5:1 in every theme, the orange kept where it passes", () => {
  for (const [params, scheme] of THEMES) {
    const v = themeVars(params, scheme);
    const ratio = contrast(v["--bt-warn-fill"], v["--bt-warn-on"]);
    assert.ok(ratio >= 4.5, `${scheme}: ${ratio}`);
  }
  assert.equal(themeVars({}, "light")["--bt-warn-fill"], "#d9822b");
  const css = readFileSync(new URL("../../multiclaude/addon/tab/src/styles.css", import.meta.url), "utf8");
  assert.match(css, /\.bt-badge-alert \{[^}]*background: var\(--bt-warn-fill\); color: var\(--bt-warn-on\)/);
  assert.ok(!/color: var\(--bt-danger\)/.test(css), "red text uses --bt-danger-text");
});

// -- orange and green text: derived for 4.5:1 on their pills, the card and the page (fix/pill-warn-contrast) --

test("the orange and the green text read at 4.5:1 on their tint, the card and the page in every theme", () => {
  for (const [params, scheme] of THEMES) {
    const v = themeVars(params, scheme);
    for (const [text, tint] of [["--bt-warn-text", "--bt-warn-bg"], ["--bt-good-text", "--bt-good-bg"]]) {
      for (const under of [tint, "--bt-card", "--bt-bg"]) {
        const ratio = contrast(v[text], v[under]);
        assert.ok(ratio >= 4.5, `${scheme} ${text} on ${under}: ${ratio}`);
      }
    }
  }
  // the «мало» pill was the raw orange on its tint, about 2.6:1 in the light scheme
  const light = themeVars({}, "light");
  assert.ok(contrast("#d9822b", light["--bt-warn-bg"]) < 3);
  const css = readFileSync(new URL("../../multiclaude/addon/tab/src/styles.css", import.meta.url), "utf8");
  assert.ok(!/(^|[;{]\s*)color: var\(--bt-warn\);[^\n]*$/m.test(css.replace(/\.bt-dry-icon \{[^}]*\}/, "")),
    "orange text uses --bt-warn-text");
  assert.ok(!/color: var\(--bt-good\)/.test(css), "green text uses --bt-good-text");
});
