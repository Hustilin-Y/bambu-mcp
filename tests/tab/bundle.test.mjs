// The built tab module (print tab v2, design 4): it exists, fits the budget, loads the 3D files beside it, no legacy.
// Build it with `npm run build` in multiclaude/addon/tab; these tests never run the build.
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";

const BUNDLE = new URL("../../multiclaude/addon/relay-public/print.js", import.meta.url);

test("the built print.js exists and is under 60 KB gzip", () => {
  assert.ok(existsSync(BUNDLE), "run npm run build in multiclaude/addon/tab");
  const size = gzipSync(readFileSync(BUNDLE)).length;
  assert.ok(size < 60 * 1024, `${size} bytes gzip`);
});

test("the built print.js exports mount", async () => {
  const mod = await import(BUNDLE.href);
  assert.equal(typeof mod.mount, "function");
});

test("the built print.js owns every segment: no legacy-print.js, loaded or beside it (step 5)", () => {
  const source = readFileSync(BUNDLE, "utf8");
  assert.ok(!source.includes("legacy-print"), "print.js still loads legacy-print.js");
  assert.ok(!source.includes("pt-root"), "legacy code must stay out of the bundle");
  assert.ok(!existsSync(new URL("../../multiclaude/addon/relay-public/legacy-print.js", import.meta.url)), "legacy-print.js is gone");
});

test("the built print.js loads viewer.js and toolpath.js beside itself, not bundled", () => {
  const source = readFileSync(BUNDLE, "utf8");
  // A dynamic import resolves against the importing module: "./viewer.js" is the one beside print.js.
  // The build is minified: any quote, backticks included. Both load only when a detail or the stage needs them.
  assert.match(source, /["'`]\.\/viewer\.js["'`]/);
  assert.match(source, /["'`]\.\/toolpath\.js["'`]/);
  assert.ok(!source.includes("/@fs/") && !/[A-Z]:[\\/]/.test(source), "no local paths in the output");
});

test("relay-public holds only code: no picture, no logo (the owner's logo stays on the server)", async () => {
  const { readdirSync } = await import("node:fs");
  const names = readdirSync(new URL("../../multiclaude/addon/relay-public/", import.meta.url));
  assert.deepEqual(names.filter((n) => !n.endsWith(".js")), []);
});
