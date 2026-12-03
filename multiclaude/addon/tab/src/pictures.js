/* Pictures the router put for the page (camera, a start's bed frame, plates, thumbnails, a model's PNG): fetched
 * through the host's api.file once per key (a blob URL) and let go when the state no longer names them. This store
 * releases only keys it fetched itself, and is the tab's only fetcher: «Модели» thumbnails go through it too.
 * Pure, no DOM. */

/* The pictures a state names, by what they are. modelFiles: "<id>" a model's preview, "png:<id>" its picture,
 * "tp:<job>" a job's toolpaths. logo: the state's own (the router keeps it apart from the files). */
export function picturesOf(files, logo = null) {
  const camera = (files || []).find((f) => f.name === "camera");
  const plates = {};
  const modelFiles = {};
  for (const f of files || []) {
    const at = { key: f.key, at: f.at };
    if (f.name.startsWith("plate:")) plates[f.name.slice(6)] = at;
    else if (f.name.startsWith("model:")) modelFiles[f.name.slice(6)] = at;
    else if (f.name.startsWith("modelpng:")) modelFiles[`png:${f.name.slice(9)}`] = at;
    else if (f.name.startsWith("toolpath:")) modelFiles[`tp:${f.name.slice(9)}`] = at;
  }
  return { camera: camera ? { key: camera.key, at: camera.at } : null, plates, modelFiles,
    logo: logo?.key ? { key: logo.key, at: logo.at } : null };
}

/* Every key the state names: the files and the thumbnails. */
export function namedKeys(state) {
  return new Set([...(state?.files || []).map((f) => f.key), ...Object.values(state?.thumbs || {}).map((t) => t.key),
    state?.logo?.key].filter(Boolean));
}

/* file(key) -> Promise<url> (rejects with "expired"), release(key), changed() once a picture's state moves. */
export function createPictures({ file, release = () => {}, changed = () => {} }) {
  const loaded = new Map();  // key -> url, "expired" or "failed"
  const loading = new Set();

  function load(key) {
    if (loading.has(key) || !file) return;
    loading.add(key);
    Promise.resolve().then(() => file(key)).then((url) => loaded.set(key, url),
      (error) => loaded.set(key, error?.message === "expired" || error === "expired" ? "expired" : "failed"))
      .finally(() => { loading.delete(key); changed(); });
  }

  /* {status: "loading" | "ready" | "expired" | "failed", url}: a key not asked yet starts loading. */
  function get(key) {
    const got = loaded.get(key);
    if (got === undefined) {
      load(key);
      return { status: "loading", url: null };
    }
    if (got === "expired" || got === "failed") return { status: got, url: null };
    return { status: "ready", url: got };
  }

  /* Lets go of the fetched pictures whose key is not in keep. */
  function keep(keys) {
    for (const key of [...loaded.keys()]) {
      if (keys.has(key)) continue;
      loaded.delete(key);
      release(key);
    }
  }

  return { get, keep };
}
