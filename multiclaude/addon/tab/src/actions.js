/* The tab's actions (pure, from legacy-print.js ask/waits/act): every press is an api.request the router checks,
 * its answer a toast. A button waits only while its own action runs, and a start-like one (prepare, a confirm press
 * other than the open sheet's cancel) also while any other start-like runs or the service reports a prepare in
 * flight: two starts are never sent at once (design 2026-11-28, 15.6). Nothing here starts a print by itself:
 * a start is a prepare (the service then sends its buttons) and a press on one of those buttons (confirm). */
import { sendError } from "./api.js";

const START_LIKE = ["prepare", "confirm"];

/* An action's key: the action and its values in key order, so two jobs' buttons wait apart. */
export function keyOf(action, values = {}) {
  return [action, ...Object.keys(values).sort().map((k) => values[k])].join("|");
}

/* prepare, and a confirm press other than the open sheet's cancel (index ≠ 0 of that sheet): a cancel never waits. */
export function startLike(action, values = {}, confirmId = null) {
  return action === "prepare" || (action === "confirm" && !(values.index !== "0" && confirmId != null && confirmId === values.message_id));
}

/* A waiting button's label: an icon-only button stays its size. */
export function busyLabel(action, iconOnly = false) {
  return iconOnly ? "⏳" : action === "prepare" ? "⏳ Готовлю…" : "⏳ …";
}

/* request(action, values) -> answer, toast(text), facts() -> {preparing, confirmId} from the newest state,
 * changed() after the running set changes (the shell redraws). */
export function createActions({ request, toast, facts, changed = () => {} }) {
  const running = new Set();

  function inFlight(jobId, plate = null) {
    const p = facts().preparing;
    return Boolean(p) && String(p.job_id) === String(jobId) && (plate == null || String(p.plate) === String(plate));
  }

  function waits(action, values = {}) {
    if (running.has(keyOf(action, values))) return true;
    const { preparing, confirmId } = facts();
    if (!startLike(action, values, confirmId)) return false;
    return Boolean(preparing) || [...running].some((k) => START_LIKE.includes(k.split("|")[0]));
  }

  /* This button's own wait: its request runs, or (prepare) the service prepares that job and plate. */
  function mine(action, values = {}) {
    return running.has(keyOf(action, values)) || (action === "prepare" && inFlight(values.job_id, values.plate));
  }

  /* A job's start is being prepared: by this tab's request or by the service. */
  function preparing(jobId) {
    return inFlight(jobId) || [...running].some((k) => k.startsWith(`prepare|${jobId}|`));
  }

  /* Sends the press unless it waits. Resolves to the answer, or undefined for a press that waited. */
  async function ask(action, values = {}) {
    if (waits(action, values)) return undefined;
    const key = keyOf(action, values);
    running.add(key);
    changed();
    let answer;
    try {
      answer = await request(action, values);
    } catch (error) {
      answer = { error: sendError(error) };
    } finally {
      running.delete(key);
    }
    if (answer?.error) toast(answer.error);
    else if (answer?.text) toast(answer.text);
    changed();
    return answer;
  }

  return { ask, waits, mine, preparing, inFlight };
}
