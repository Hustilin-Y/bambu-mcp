import { cls } from "./cls.js";

export function Card({ class: className, children, ...rest }) {
  return <div class={cls("bt-card", className)} {...rest}>{children}</div>;
}
