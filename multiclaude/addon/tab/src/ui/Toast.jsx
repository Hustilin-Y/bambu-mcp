import { useEffect } from "preact/hooks";

/* A short message at the bottom of the tab, gone after ms. The shell uses it only when the host has no toast. */
export function Toast({ text, onDone, ms = 2500 }) {
  useEffect(() => {
    if (!text) return undefined;
    const timer = setTimeout(() => onDone?.(), ms);
    return () => clearTimeout(timer);
  }, [text]);
  return text ? <div class="bt-toast" role="status">{text}</div> : null;
}
