/* What every screen of the tab shares, through one Preact context: api (the shell's: request, view, onState),
 * host (the chat page's: file, back), actions (presses and their waits), pictures (the picture store), state
 * (the newest pushed state), toast(text), go(segment) and open(kind, id) (the detail). */
import { createContext } from "preact";
import { useContext, useState } from "preact/hooks";

export const Tab = createContext(null);

/* A value that lives as long as the page, not the component: a sub-tab, segment or detail switch unmounts the
 * component, the value stays (a put's tip, an open drying panel, the whole history shown). The shell owns the Map. */
export function usePageState(key, init) {
  const { page } = useContext(Tab);
  const [, redraw] = useState(0);
  if (!page.has(key)) page.set(key, typeof init === "function" ? init() : init);
  const set = (next) => {
    page.set(key, typeof next === "function" ? next(page.get(key)) : next);
    redraw((n) => n + 1);
  };
  return [page.get(key), set];
}
