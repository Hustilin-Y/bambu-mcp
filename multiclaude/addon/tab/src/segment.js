/* The shell's segments and the owner's last choice, kept in localStorage (pure: the tests import it). */

export const SEGMENTS = [
  { id: "printer", label: "Принтер" },
  { id: "models", label: "Модели" },
  { id: "spools", label: "Склад" },
];
export const SEGMENT_KEY = "bambu-tab.segment";
const DEFAULT = "printer";

export function pickSegment(stored) {
  return SEGMENTS.some((s) => s.id === stored) ? stored : DEFAULT;
}

/* Storage can be missing or refuse (a private window, a WebView with storage off): never an error. */
export function loadSegment(storage = globalThis.localStorage) {
  try {
    return pickSegment(storage?.getItem(SEGMENT_KEY));
  } catch {
    return DEFAULT;
  }
}

export function saveSegment(id, storage = globalThis.localStorage) {
  try {
    storage?.setItem(SEGMENT_KEY, id);
  } catch {
    /* the choice just isn't remembered */
  }
}
