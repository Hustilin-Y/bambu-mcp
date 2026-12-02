/* One parsed toolpath file, shared by the status card's stage and the detail (plan 2026-12-03-print-tab-visual,
 * "Controller"): opening the running job's detail after the stage neither fetches nor parses it again. One entry:
 * a new key drops the old one, a failed load is not kept. */

let entry = null;  // {key, promise}

/* key: the file's key in the state, url: its url or a function giving it (asked only on a miss), hooks: {bytes(url),
 * toolpath()}. Resolves to {tp: the toolpath module, read: its parse of the file}. */
export function loadPathsFile(key, url, hooks) {
  if (entry?.key === key) return entry.promise;
  const promise = (async () => {
    const where = typeof url === "function" ? await url() : url;
    const [buffer, tp] = await Promise.all([hooks.bytes(where), hooks.toolpath()]);
    return { tp, read: tp.parse(buffer) };
  })();
  const mine = { key, promise };
  entry = mine;
  promise.catch(() => { if (entry === mine) entry = null; });
  return promise;
}

/* Forget the entry (new hooks in the tests, so one test's parse never serves another's). */
export function clearPathsFile() {
  entry = null;
}
