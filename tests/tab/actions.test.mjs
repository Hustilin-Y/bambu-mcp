// The tab's presses and their waits (ported from print.test.mjs, design 2026-11-28 15.6). Safety: two start-like
// requests are never in flight at once, and a sheet's cancel never waits.
import { test } from "node:test";
import assert from "node:assert/strict";
import { busyLabel, createActions, keyOf, startLike } from "../../multiclaude/addon/tab/src/actions.js";

function setup({ preparing = null, confirmId = null, hold = true } = {}) {
  const facts = { preparing, confirmId };
  const requests = [];
  const held = [];
  const toasts = [];
  let changes = 0;
  const actions = createActions({
    request: (action, values) => {
      requests.push([action, values]);
      return hold ? new Promise((resolve) => held.push(resolve)) : Promise.resolve({ text: "ok" });
    },
    toast: (t) => toasts.push(t),
    facts: () => facts,
    changed: () => { changes++; },
  });
  return { actions, requests, held, toasts, facts, changes: () => changes };
}

const flush = () => new Promise((r) => setTimeout(r, 0));
const PRINT = { job_id: "7", plate: "1" };

test("a key is the action and its values in key order", () => {
  assert.equal(keyOf("prepare", { plate: "1", job_id: "7" }), "prepare|7|1");
  assert.equal(keyOf("camera"), "camera");
});

test("prepare and a confirm are start-like, the open sheet's cancel is not", () => {
  assert.ok(startLike("prepare", PRINT));
  assert.ok(startLike("confirm", { message_id: "901", index: "0" }, "901"));
  assert.ok(!startLike("confirm", { message_id: "901", index: "1" }, "901"));
  assert.ok(startLike("confirm", { message_id: "9", index: "1" }, "901"), "another message's button is a press like any");
  assert.ok(!startLike("camera"));
});

test("a pressed Печать waits, the row says it is preparing, other starts wait too, a second start is never sent", async () => {
  const { actions, requests, held } = setup();
  actions.ask("prepare", PRINT);
  assert.ok(actions.mine("prepare", PRINT));
  assert.ok(actions.preparing(7));
  assert.ok(actions.waits("prepare", { job_id: "8", plate: "1" }));
  assert.ok(actions.waits("confirm", { message_id: "9", index: "0" }));
  assert.equal(await actions.ask("prepare", PRINT), undefined);
  assert.equal(await actions.ask("prepare", { job_id: "8", plate: "1" }), undefined);
  assert.equal(requests.length, 1);
  held[0]({ text: "Готовлю печать." });
  await flush();
  assert.ok(!actions.mine("prepare", PRINT));
  assert.ok(!actions.waits("prepare", { job_id: "8", plate: "1" }));
});

test("a confirm waits while a prepare runs, other buttons stay usable", () => {
  const { actions } = setup({ confirmId: "901" });
  actions.ask("prepare", PRINT);
  assert.ok(actions.waits("confirm", { message_id: "901", index: "0" }));
  assert.ok(!actions.waits("camera"));
  assert.ok(!actions.waits("pause"));
});

test("a start sheet's Отмена never waits for another start", () => {
  const { actions } = setup({ confirmId: "901", preparing: { job_id: 7, plate: 1 } });
  assert.ok(actions.waits("confirm", { message_id: "901", index: "0" }));
  assert.ok(!actions.waits("confirm", { message_id: "901", index: "1" }));
});

test("the service's prepare in flight keeps the wait after the request answered", async () => {
  const { actions, requests } = setup({ preparing: { job_id: 7, plate: 1 } });
  assert.ok(actions.mine("prepare", PRINT));
  assert.ok(!actions.mine("prepare", { job_id: "7", plate: "2" }));
  assert.ok(actions.preparing(7));
  assert.ok(!actions.preparing(8));
  assert.equal(await actions.ask("prepare", PRINT), undefined);
  assert.equal(requests.length, 0);
});

test("the same press is not sent twice at once", async () => {
  const { actions, requests, held } = setup();
  actions.ask("camera");
  assert.ok(actions.waits("camera"));
  await actions.ask("camera");
  assert.equal(requests.length, 1);
  held[0]({ text: "ok" });
  await flush();
  assert.ok(!actions.waits("camera"));
});

test("a request that throws clears its wait and says so in Russian", async () => {
  const toasts = [];
  const actions = createActions({ request: async () => { throw new Error("the relay answered 502"); },
    toast: (t) => toasts.push(t), facts: () => ({ preparing: null, confirmId: null }) });
  const answer = await actions.ask("camera");
  assert.equal(answer.error, "Не отправилось: Релей ответил 502.");
  assert.deepEqual(toasts, ["Не отправилось: Релей ответил 502."]);
  assert.ok(!actions.waits("camera"));
});

test("an answer's text or error is a toast, and every change is told", async () => {
  const { actions, toasts, changes } = setup({ hold: false });
  await actions.ask("pause");
  assert.deepEqual(toasts, ["ok"]);
  assert.equal(changes(), 2);
});

test("a waiting label keeps an icon button its size", () => {
  assert.equal(busyLabel("prepare"), "⏳ Готовлю…");
  assert.equal(busyLabel("camera"), "⏳ …");
  assert.equal(busyLabel("prepare", true), "⏳");
});
