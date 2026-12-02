// The status card's stage (plan 2026-12-03-print-tab-visual): frame or empty plate in PR 2, the 3D modes in PR 3.
import { test } from "node:test";
import assert from "node:assert/strict";
import { FRAME_FRESH_S, stageKind } from "../../multiclaude/addon/tab/src/printer/stage.js";

const NOW = 1_700_000_000;
const v = (state, at, extra = {}) => ({ status: { state }, camera: at == null ? null : { key: "c", at }, down: null, ...extra });

test("printing shows the last frame whatever its age, nothing without one", () => {
  assert.equal(stageKind(v("RUNNING", NOW - 3600), NOW), "frame");
  assert.equal(stageKind(v("PAUSE", NOW - 10), NOW), "frame");
  assert.equal(stageKind(v("RUNNING", null), NOW), "empty");
});

test("idle shows a frame under ten minutes old, else the empty plate", () => {
  assert.equal(stageKind(v("IDLE", NOW - FRAME_FRESH_S + 1), NOW), "frame");
  assert.equal(stageKind(v("IDLE", NOW - FRAME_FRESH_S - 1), NOW), "empty");
  assert.equal(stageKind(v("RUNNING", NOW - FRAME_FRESH_S - 1, { down: "x" }), NOW), "empty");
});

test("the camera button turns the stage to the other one, only with a frame", () => {
  assert.equal(stageKind(v("IDLE", NOW - 86400), NOW, true), "frame");
  assert.equal(stageKind(v("RUNNING", NOW - 10), NOW, true), "empty");
  assert.equal(stageKind(v("IDLE", null), NOW, true), "empty");
  assert.equal(stageKind(null, NOW), "empty");
});
