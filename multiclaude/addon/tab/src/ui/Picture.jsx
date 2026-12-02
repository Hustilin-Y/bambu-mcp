import { useContext } from "preact/hooks";
import { clock } from "../format.js";
import { Tab } from "../tab.js";
import { cls } from "./cls.js";

/* A picture the router put for this page ({key, at}), through the shared store. variant "row": a small
 * thumbnail that keeps its place (a placeholder) while it loads or when it cannot. */
export function Picture({ file, label, variant = "picture", class: className }) {
  const { pictures } = useContext(Tab);
  const got = pictures.get(file.key);
  if (variant === "row" && got.status !== "ready") return <div class={cls("bt-thumb", "bt-placeholder", className)} />;
  if (got.status === "expired") return <p class="bt-note">Картинка устарела, обнови.</p>;
  if (got.status === "failed") return <p class="bt-note">Картинка не загрузилась.</p>;
  if (got.status === "loading") return <p class="bt-note">Загружаю картинку…</p>;
  return (
    <figure class={cls(variant === "row" ? "bt-thumb" : "bt-picture", className)}>
      <img src={got.url} alt={label} />
      <figcaption class="bt-sub">{label}, {clock(file.at)}</figcaption>
    </figure>
  );
}
