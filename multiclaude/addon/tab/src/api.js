/* The tab's api over the host's (the chat page's mount api): requests, data views and the pushed state. */

/* The chat host's own errors for a tab request (multiclaude chat add-in and relay page) are English: the known
 * ones in Russian, anything else (the router's, already Russian) as is. */
const HOST_ERRORS = {
  "too many requests": "Слишком много запросов сразу. Повтори через пару секунд.",
  "answer too large": "Ответ слишком большой для вкладки.",
  "answer not JSON": "Ответ не прочитался.",
  "nothing came back": "Ответа нет.",
  "that add-in can't do it now": "Дополнение сейчас не может это сделать.",
};

export function hostError(error) {
  const text = String(error ?? "");
  const relay = /^the relay answered (\d+)$/.exec(text);
  if (relay) return `Релей ответил ${relay[1]}.`;
  return Object.hasOwn(HOST_ERRORS, text) ? HOST_ERRORS[text] : text;
}

export const sendError = (error) => `Не отправилось: ${hostError(error?.message || error)}`;
const translated = (answer) => (answer?.error ? { ...answer, error: hostError(answer.error) } : answer);

export function createApi(host) {
  const listeners = new Set();
  let hooked = false;
  let last = null;  // {state}: the newest push, for a listener that comes later (a screen that mounts after the first)

  /* Never rejects: a request the host could not send answers {error: "Не отправилось: …"} in Russian, for the
   * shell and every screen. */
  async function request(action, values = {}) {
    try {
      return translated(await host.request(action, values));
    } catch (error) {
      return { error: sendError(error) };
    }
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
    if (answer?.error) throw hostError(answer.error);
    return answer?.data;
  }

  /* One subscription to the host, fanned out: the shell and its screens listen. Returns the unsubscribe. */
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
