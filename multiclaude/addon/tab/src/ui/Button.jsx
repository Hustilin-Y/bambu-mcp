import { cls } from "./cls.js";

/* kind: "primary" (filled), "plain" (outlined) or "danger". */
export function Button({ kind = "primary", class: className, children, ...rest }) {
  return <button type="button" class={cls("bt-button", `bt-button-${kind}`, className)} {...rest}>{children}</button>;
}
