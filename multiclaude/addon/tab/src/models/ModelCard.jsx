import { useContext, useEffect, useRef } from "preact/hooks";
import { Tab } from "../tab.js";
import { Icon } from "../ui/Icon.jsx";
import { SOURCE_WORDS, thumbName } from "./models.js";

/* One model in the grid: its picture on the stage background (an empty plate with a cube until it has one), the
 * name, where it comes from. A tap opens the detail. A card with a picture to ask reports itself once on screen
 * (onSeen(name)), its observer goes with the card. */
export function ModelCard({ m, onSeen }) {
  const { pictures, state, open } = useContext(Tab);
  const card = useRef(null);
  const name = thumbName(m);
  const file = name ? state?.thumbs?.[name] : null;
  const got = file ? pictures.get(file.key) : null;

  useEffect(() => {
    const Observer = globalThis.IntersectionObserver;
    if (!name || !Observer || !card.current) return undefined;
    const watch = new Observer((entries) => { if (entries.some((e) => e.isIntersecting)) onSeen(name); });
    watch.observe(card.current);
    return () => watch.disconnect();
  }, [name]);

  return (
    <button type="button" class="bt-card bt-model" ref={card} onClick={() => open("model", m.id)}>
      <span class="bt-model-pic">
        {got?.status === "ready" ? <img src={got.url} alt={m.name} /> : (
          <span class="bt-model-empty" aria-hidden="true">
            <span class="bt-plate bt-plate-small"><span class="bt-plate-top" /></span>
            <Icon name="cube" />
          </span>
        )}
      </span>
      <span class="bt-model-name">{m.name}</span>
      <span class="bt-model-src">{SOURCE_WORDS[m.source] ? <Icon name={m.source} /> : null}{SOURCE_WORDS[m.source] || m.source}</span>
    </button>
  );
}
