import { useContext, useEffect, useRef } from "preact/hooks";
import { Tab } from "../tab.js";

/* Telegram's back button as a stack per host: the newest holder gets it, a release hands it to the holder under
 * it (a sheet over a spool's card: back closes the sheet, the next back the card). */
const stacks = new WeakMap();

export function backStack(host) {
  if (!stacks.has(host)) {
    const held = [];
    const show = () => host.back(held.length ? held.at(-1).run : null);
    stacks.set(host, {
      hold(fn) {
        const entry = { run: () => fn() };
        held.push(entry);
        show();
        return () => {
          const at = held.indexOf(entry);
          if (at < 0) return;
          held.splice(at, 1);
          show();
        };
      },
    });
  }
  return stacks.get(host);
}

/* Holds the back button while active. fn may change between renders: the newest one runs. */
export function useBack(active, fn) {
  const { host } = useContext(Tab) || {};
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => {
    if (!active || !host?.back) return undefined;
    return backStack(host).hold(() => latest.current?.());
  }, [active]);
}
