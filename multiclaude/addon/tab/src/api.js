/* The tab's api over the host's (the chat page's mount api): requests, data views and the pushed state. */

const sendError = (error) => `Не отправилось: ${error?.message || error}`;

export function createApi(host) {
  const listeners = new Set();
  let hooked = false;
  let last = null;  // {state}: the newest push, for a listener that comes later (legacy loads after the first)

  async function request(action, values = {}) {
    return host.request(action, values);
  }

  /* A data view (router action "view"): resolves to its data, rejects with the router's Russian error.
   * Values travel as strings or booleans only (the host's limit); empty ones are left out. */
  async function view(name, params = {}) {
    const values = { name };
    for (const [key, value] of Object.entries(params)) {
      if (value === null || value === undefined) continue;
      values[key] = typeof value === "boolean" ? value : String(value);
    }
    let answer;
    try {
      answer = await host.request("view", values);
    } catch (error) {
      throw sendError(error);
    }
    if (answer?.error) throw answer.error;
    return answer?.data;
  }

  /* One subscription to the host, fanned out: the shell and legacy both listen. Returns the unsubscribe. */
  function onState(cb) {
    listeners.add(cb);
    if (!hooked) {
      hooked = true;
      host.onState((state) => {
        last = { state };
        for (const listener of [...listeners]) listener(state);
      });
    } else if (last) {
      cb(last.state);
    }
    return () => listeners.delete(cb);
  }

  return { request, view, onState };
}
