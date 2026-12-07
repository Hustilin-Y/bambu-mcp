/* «Принтер»'s sub-tabs under the status card (step 4, layout variant B) and the owner's last choice, kept in
 * localStorage like the segment (pure: the tests import it). */

export const SUBTABS = [
  { id: "jobs", label: "Задания" },
  { id: "slots", label: "Слоты" },
  { id: "history", label: "История" },
];
export const SUBTAB_KEY = "bambu-tab.printer-tab";
const DEFAULT = "jobs";

export function pickSubtab(stored) {
  return SUBTABS.some((s) => s.id === stored) ? stored : DEFAULT;
}

export function loadSubtab(storage = globalThis.localStorage) {
  try {
    return pickSubtab(storage?.getItem(SUBTAB_KEY));
  } catch {
    return DEFAULT;
  }
}

export function saveSubtab(id, storage = globalThis.localStorage) {
  try {
    storage?.setItem(SUBTAB_KEY, id);
  } catch {
    /* the choice just isn't remembered */
  }
}

/* The row's items for a printerView: «Задания» counts the jobs, «Слоты» carries «!» when a tile asks for an action
 * (low, dry_due) or a slot asks which spool it holds, seen from any other sub-tab. */
export function subtabItems(v) {
  const jobs = v?.jobs?.length || 0;
  const alert = (v?.slots || []).some((s) => s.alert || s.ask);
  return SUBTABS.map((s) => ({
    ...s,
    count: s.id === "jobs" && jobs ? String(jobs) : null,
    alert: s.id === "slots" && alert,
  }));
}
