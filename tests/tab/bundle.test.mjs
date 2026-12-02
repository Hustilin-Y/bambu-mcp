// The built tab module (print tab v2, design 4): it exists, fits the budget and loads legacy beside it.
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

test("the built print.js loads legacy-print.js beside itself, not bundled", () => {
  const source = readFileSync(BUNDLE, "utf8");
  // A dynamic import resolves against the importing module: "./legacy-print.js" is the one beside print.js.
  // the build is minified: any quote, backticks included
  assert.match(source, /\bimport\(\s*["'`]\.\/legacy-print\.js["'`]\s*\)/);
  assert.ok(!source.includes("pt-root"), "legacy code must stay out of the bundle");
  // The 3D viewer and the toolpath reader load the same way, only when a detail opens.
  assert.match(source, /["'`]\.\/viewer\.js["'`]/);
  assert.match(source, /["'`]\.\/toolpath\.js["'`]/);
  assert.ok(!source.includes("/@fs/") && !/[A-Z]:[\\/]/.test(source), "no local paths in the output");
});

test("relay-public holds only code: no picture, no logo (the owner's logo stays on the server)", async () => {
  const { readdirSync } = await import("node:fs");
  const names = readdirSync(new URL("../../multiclaude/addon/relay-public/", import.meta.url));
  assert.deepEqual(names.filter((n) => !n.endsWith(".js")), []);
});
