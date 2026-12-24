// «Модели» in the Preact shell (print tab v2 step 5): the pure grid logic, the catalog store and the thumbnail
// queue. Ported from the legacy grid's tests (print.test.mjs), parity table M1-M29 of the step 5 plan.
// Run: node --test "tests/tab/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  SOURCE_CHIPS, SOURCE_WORDS, catalogAfterPush, createCatalog, createModelThumbs, cutNote, emptyText, filterModels,
  DERIVED_NOTES, modelsOf, thumbName,
} from "../../multiclaude/addon/tab/src/models/models.js";
import { modelsOf as detailModelsOf } from "../../multiclaude/addon/tab/src/detail/detail.js";
import { ICON_NAMES } from "../../multiclaude/addon/tab/src/icons.js";

const MODELS = [
  { id: "s-0000000000000001", name: "Lamp", folder: "parts/lamp", source: "server", built_at: 100, has_png: true, synced_at: null },
  { id: "p-00000000000000aa", name: "hook", folder: "Parts/Hook", source: "pc", built_at: 90, has_png: false, synced_at: 1764320400 },
  { id: "j-7", name: "bracket", folder: null, source: "job", built_at: 80, has_png: false, synced_at: null },
];
const ticks = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); };

test("chips and source words are legacy's, word for word", () => {
  assert.deepEqual(SOURCE_CHIPS, [["all", "Все"], ["server", "Сервер"], ["pc", "ПК"]]);
  assert.deepEqual(SOURCE_WORDS, { server: "сервер", pc: "с ПК", job: "задание" });
  for (const name of ["server", "pc", "job", "cube"]) assert.ok(ICON_NAMES.includes(name), name);
});

test("modelsOf is one function, the detail's is the same", () => {
  assert.equal(detailModelsOf, modelsOf);
  assert.equal(modelsOf(null), null);
  assert.equal(modelsOf(MODELS)[1].badge.startsWith("с ПК, синхронизировано "), true);
});

test("a derived preview offers no build: it says what it is instead (piece, assembly, names, probe)", () => {
  const derived = (kind, extra = {}) => ({ ...MODELS[1], id: `p-${kind}`, derived: kind, printable: false, ...extra });
  const models = modelsOf([derived("piece"), derived("assembly"), derived("names"), derived("probe"),
    derived("odd"), derived("piece", { printable: true }), { ...MODELS[0], derived: "assembly" }]);
  assert.deepEqual(models.map((m) => m.next), ["derived", "derived", "derived", "derived", "build", "job", "derived"]);
  for (const kind of ["piece", "assembly", "names", "probe"]) assert.ok(DERIVED_NOTES[kind], kind);
  assert.ok(!Object.values(DERIVED_NOTES).some((t) => /[—;]/.test(t)));
});

test("filterModels matches name or folder, any case, trimmed, in catalog order", () => {
  assert.deepEqual(filterModels(MODELS, "", "all").map((m) => m.id), MODELS.map((m) => m.id));
  assert.deepEqual(filterModels(MODELS, "  LAMP ", "all").map((m) => m.name), ["Lamp"]);
  assert.deepEqual(filterModels(MODELS, "parts/", "all").map((m) => m.name), ["Lamp", "hook"]);
  assert.deepEqual(filterModels(MODELS, "brack", "all").map((m) => m.name), ["bracket"]);  // a null folder
  assert.deepEqual(filterModels(MODELS, "", "server").map((m) => m.name), ["Lamp"]);
  assert.deepEqual(filterModels(MODELS, "", "pc").map((m) => m.name), ["hook"]);
  assert.deepEqual(filterModels(MODELS, "bracket", "pc"), []);  // a job's model only under «Все»
  assert.deepEqual(filterModels(null, "", "all"), []);
});

test("an empty grid says why", () => {
  assert.equal(emptyText("", "all"), "Моделей нет.");
  assert.equal(emptyText("  ", "all"), "Моделей нет.");
  assert.equal(emptyText("x", "all"), "Ничего не нашлось.");
  assert.equal(emptyText("", "pc"), "Ничего не нашлось.");
});

test("the cut note shows only when the service left models out", () => {
  assert.equal(cutNote(300, 412), "Показаны 300 самых новых из 412.");
  assert.equal(cutNote(80, 80), null);
  assert.equal(cutNote(80, null), null);
  assert.equal(cutNote(80, undefined), null);
});

test("only server and PC models with a picture ask a thumbnail", () => {
  assert.equal(thumbName(MODELS[0]), "model:s-0000000000000001");
  assert.equal(thumbName(MODELS[1]), null);  // no PNG
  assert.equal(thumbName({ ...MODELS[2], has_png: true }), null);  // never a job's
  assert.equal(thumbName({ ...MODELS[1], has_png: true }), "model:p-00000000000000aa");
});

test("thumbnails seen together go in requests of 12 at most, once each, never one the state has", async () => {
  const sent = [];
  const thumbs = createModelThumbs(async (names) => { sent.push(names); return { text: "ok" }; });
  const names = Array.from({ length: 30 }, (_, i) => `model:s-${String(i).padStart(16, "0")}`);
  thumbs.want(names.slice(0, 10), {});
  thumbs.want(names.slice(10), { [names[29]]: { key: "K", at: 1 } });
  assert.equal(sent.length, 0);  // after the draw
  await ticks();
  assert.deepEqual(sent.map((s) => s.length), [12, 12, 5]);
  assert.ok(!sent.flat().includes(names[29]));
  thumbs.want(names.slice(0, 29), {});  // all asked already
  await ticks();
  assert.equal(sent.length, 3);
});

test("a failed, refused or throwing thumbs request lets its names be asked again", async () => {
  for (const answer of [
    async () => ({ error: "Сервис принтера не отвечает." }),
    async () => { throw new Error("relay"); },
    () => { throw new Error("sync"); },
  ]) {
    const sent = [];
    const thumbs = createModelThumbs((names) => { sent.push(names); return answer(); });
    thumbs.want(["model:s-0000000000000001"], {});
    await ticks();
    thumbs.want(["model:s-0000000000000001"], {});
    await ticks();
    assert.equal(sent.length, 2);
  }
});

test("the catalog store loads, keeps the last list through a reload and an error", async () => {
  let answer;
  const changed = [];
  const catalog = createCatalog({ view: () => answer, changed: () => changed.push(1) });
  assert.deepEqual(catalog.get(), { list: null, total: null, error: null, loading: false });
  assert.equal(catalog.loaded(), false);
  answer = Promise.resolve({ models: MODELS, total: 3 });
  const done = catalog.load();
  assert.equal(catalog.get().loading, true);
  await done;
  assert.deepEqual(catalog.get(), { list: MODELS, total: 3, error: null, loading: false });
  assert.equal(catalog.loaded(), true);
  answer = Promise.reject("Сервис принтера не отвечает.");
  const again = catalog.load();
  assert.equal(catalog.get().list, MODELS);  // the last list stays while loading
  await again;
  assert.deepEqual(catalog.get(), { list: MODELS, total: 3, error: "Сервис принтера не отвечает.", loading: false });
  assert.ok(changed.length >= 4);
});

test("only the newest load's answer counts", async () => {
  const pending = [];
  const catalog = createCatalog({ view: () => new Promise((resolve) => pending.push(resolve)), changed: () => {} });
  const first = catalog.load();
  const second = catalog.load();
  pending[1]({ models: [MODELS[1]], total: 1 });
  await second;
  pending[0]({ models: MODELS, total: 3 });
  await first;
  assert.deepEqual(catalog.get().list, [MODELS[1]]);
  assert.equal(catalog.get().loading, false);
});

test("a load answering no list keeps the old one, an error clears on the next success", async () => {
  let answer = Promise.reject("x");
  const catalog = createCatalog({ view: () => answer, changed: () => {} });
  await catalog.load();
  assert.deepEqual(catalog.get(), { list: null, total: null, error: "x", loading: false });
  answer = Promise.resolve({ models: MODELS, total: 3 });
  await catalog.load();
  assert.equal(catalog.get().error, null);
  answer = Promise.resolve(null);
  await catalog.load();
  assert.equal(catalog.get().list, MODELS);
});

test("a finished build reloads the catalog once, only when it was loaded", async () => {
  const loads = [];
  const catalog = { loaded: () => true, load: () => loads.push(1) };
  const seen = new Set();
  const state = { snapshot: { tasks: { "p-1": { kind: "build", state: "done", started_at: 5 } } } };
  assert.equal(catalogAfterPush(state, seen, catalog), true);
  assert.equal(catalogAfterPush(state, seen, catalog), false);
  assert.equal(loads.length, 1);
  const never = { loaded: () => false, load: () => loads.push(2) };
  const seen2 = new Set();
  assert.equal(catalogAfterPush(state, seen2, never), false);
  assert.equal(seen2.size, 1);  // marked seen: opening the segment later loads once, on mount
  assert.equal(catalogAfterPush(null, new Set(), catalog), false);
  assert.equal(loads.length, 1);
});

test("a picture the router dropped (the model was built again) is asked again, once", async () => {
  const sent = [];
  const thumbs = createModelThumbs(async (names) => { sent.push(names); return { text: "ok" }; });
  const name = "model:s-0000000000000001";
  for (const have of [{}, { [name]: { key: "K", at: 1 } }, {}, {}]) {
    thumbs.want([name], have);
    await ticks();
  }
  assert.equal(sent.length, 2);
});
