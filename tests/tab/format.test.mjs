// Numbers and times as the tab writes them (moved from legacy-print.js). Run: node --test "tests/tab/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { clock, elapsed, grams, minutes, money, NB } from "../../multiclaude/addon/tab/src/format.js";

/* A unit keeps to its number: never a plain space between them. */
const plain = (s) => { assert.ok(!/\d [чмг]/.test(s), s); return s.replaceAll(NB, " "); };

test("numbers read as a person writes them", () => {
  assert.equal(plain(minutes(85.13)), "1 ч 25 мин");
  assert.equal(plain(minutes(5)), "5 мин");
  assert.equal(plain(minutes(60)), "1 ч 0 мин");
  assert.equal(minutes(null), "");
  assert.equal(minutes("x"), "");
  assert.equal(plain(money(30.987, "грн")), "30,99 грн");
  assert.equal(plain(money(30, "грн")), "30 грн");
  assert.equal(money(12, ""), "12");
  assert.equal(money(null, "грн"), "");
  assert.equal(plain(grams(14.6)), "15 г");
  assert.equal(grams(undefined), "");
});

test("a clock is hours and minutes, an elapsed time m:ss", () => {
  assert.match(clock(0), /^\d\d:\d\d$/);
  assert.equal(elapsed(75), "1:15");
  assert.equal(elapsed(-3), "0:00");
  assert.equal(elapsed(null), "0:00");
});
