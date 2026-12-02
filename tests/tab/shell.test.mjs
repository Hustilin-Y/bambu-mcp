// The Preact shell's pure logic (print tab v2, design 4). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { SEGMENTS, SEGMENT_KEY, loadSegment, pickSegment, saveSegment } from "../../multiclaude/addon/tab/src/segment.js";
import { applyTheme, colorScheme, themeVars } from "../../multiclaude/addon/tab/src/theme.js";
import { createApi } from "../../multiclaude/addon/tab/src/api.js";
import { headerLine } from "../../multiclaude/addon/tab/src/status.js";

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
  assert.deepEqual(vars, { "--bt-bg": "#232e3c", "--bt-text": "#f5f5f5", "--bt-hint": "#708499", "--bt-accent": "#5288c1",
    "--bt-accent-text": "#ffffff", "--bt-card": "#17212b", "--bt-danger": "#ec3942", "--bt-field": "#17212b" });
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

test("the header says the printer's state, and the outage when there is one", () => {
  assert.deepEqual(headerLine(null), { label: "Загрузка…", down: null });
  assert.deepEqual(headerLine({ snapshot: { status: { gcode_state: "RUNNING" } } }), { label: "Печатает", down: null });
  assert.deepEqual(headerLine({ snapshot: { status: {} }, down: "Сервис недоступен" }), { label: "Нет данных", down: "Сервис недоступен" });
  assert.equal(headerLine({ snapshot: { status: { gcode_state: "ODD" } } }).label, "ODD");
});

test("the header's labels are «Принтер»'s", async () => {
  const { printerView } = await import("../../multiclaude/addon/tab/src/printer/printer.js");
  for (const gcode of ["IDLE", "RUNNING", "PAUSE", "PREPARE", "FINISH", "FAILED", "UNKNOWN"]) {
    const state = { snapshot: { status: { gcode_state: gcode } } };
    assert.equal(headerLine(state).label, printerView(state).status.label, gcode);
  }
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
