import { useEffect, useState } from "preact/hooks";
import { cls } from "./cls.js";

const ARMED_MS = 4000;

/* A press that asks once: the first tap turns the label into the question for 4 s, the second runs.
 * kind: the button's look, "plain" or "danger". */
export function Twice({ label, sure, run, off = false, kind = "plain" }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return undefined;
    const timer = setTimeout(() => setArmed(false), ARMED_MS);
    return () => clearTimeout(timer);
  }, [armed]);
  return (
    <button type="button" class={cls("bt-button", `bt-button-${kind}`, armed && "bt-armed")} disabled={off}
      onClick={() => { if (armed) { setArmed(false); run(); } else setArmed(true); }}>
      {armed ? sure : label}
    </button>
  );
}
