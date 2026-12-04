import { useContext, useEffect, useMemo, useRef } from "preact/hooks";
import { Tab, usePageState } from "../tab.js";
import { Button } from "../ui/Button.jsx";
import { Chip } from "../ui/Chip.jsx";
import { ModelCard } from "./ModelCard.jsx";
import { SOURCE_CHIPS, createModelThumbs, cutNote, emptyText, filterModels, thumbName } from "./models.js";

const SKELETONS = [0, 1, 2, 3, 4, 5];
const FIRST_THUMBS = 12;  // without an IntersectionObserver: the first cards' pictures only

/* «Модели» (print tab v2 step 5): the catalog read through `view models` on every visit (the last list stays on
 * screen meanwhile), search and the source filter (kept for the page's life), a two-column grid of cards. A card
 * opens the shell's detail. The pictures of cards on screen are asked in batches through `thumbs`. */
export function Models() {
  const { api, state, catalog } = useContext(Tab);
  const [query, setQuery] = usePageState("models.query", "");
  const [source, setSource] = usePageState("models.source", "all");
  const [thumbs] = usePageState("models.thumbs", () => createModelThumbs((names) => api.request("thumbs", { names: names.join(",") })));
  const have = useRef(null);
  have.current = state?.thumbs || {};
  const onSeen = useMemo(() => (name) => thumbs.want([name], have.current), []);

  useEffect(() => { catalog.load(); }, []);

  const { list, total, error } = catalog.get();
  const shown = useMemo(() => filterModels(list, query, source), [list, query, source]);

  useEffect(() => {
    if (globalThis.IntersectionObserver || !list) return;
    thumbs.want(shown.slice(0, FIRST_THUMBS).map(thumbName).filter(Boolean), have.current);
  }, [shown]);

  if (error) {
    return (
      <div class="bt-group bt-models-page">
        <p class="bt-note bt-note-warn">{error}</p>
        <Button kind="plain" onClick={() => catalog.load()}>Повторить</Button>
      </div>
    );
  }
  if (!list) {
    return (
      <div class="bt-models" aria-hidden="true">
        {SKELETONS.map((i) => (
          <div key={i} class="bt-card bt-model bt-model-skeleton">
            <div class="bt-model-pic" />
            <span class="bt-skeleton-bar" />
            <span class="bt-skeleton-bar bt-skeleton-short" />
          </div>
        ))}
      </div>
    );
  }
  const note = cutNote(list.length, total);
  return (
    <div class="bt-group bt-models-page">
      <input type="search" class="bt-input" placeholder="Поиск модели" aria-label="Поиск модели" value={query}
        onInput={(e) => setQuery(e.currentTarget.value)} />
      <div class="bt-chips">
        {SOURCE_CHIPS.map(([key, label]) => <Chip key={key} on={source === key} onClick={() => setSource(key)}>{label}</Chip>)}
      </div>
      {shown.length ? (
        <div class="bt-models">
          {shown.map((m) => <ModelCard key={m.id} m={m} onSeen={onSeen} />)}
        </div>
      ) : <p class="bt-note">{emptyText(query, source)}</p>}
      {note ? <p class="bt-note">{note}</p> : null}
    </div>
  );
}
