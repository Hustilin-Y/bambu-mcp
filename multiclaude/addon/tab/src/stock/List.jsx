import { Button } from "../ui/Button.jsx";
import { Chip } from "../ui/Chip.jsx";
import { cls } from "../ui/cls.js";
import { Badges } from "./Badges.jsx";
import { filterSpools, materialChips } from "./stock.js";

function Row({ row, onOpen }) {
  return (
    <button type="button" class={cls("bt-row", !row.active && "bt-row-retired")} onClick={() => onOpen(row.id)}>
      <span class="bt-swatch" style={row.color ? { background: row.color } : null} />
      <span class="bt-row-text">
        <span><b>{row.number}</b> {row.title}{row.brand ? <span class="bt-sub"> · {row.brand}</span> : null}</span>
        <span class="bt-bar"><span class="bt-bar-fill" style={{ width: `${row.pct}%` }} /></span>
        <span class="bt-sub">{row.left} · {row.active ? row.slot : "убрана"}</span>
        <Badges badges={row.raw.badges} lastDriedOn={row.raw.last_dried_on} />
      </span>
    </button>
  );
}

/* The stock list: «+ Новая катушка», search, material chips, the rows, the retired toggle.
 * inv: the last stock view or write answer (null before the first), all: retired ones shown. */
export function List({ inv, all, query, material, onQuery, onMaterial, onToggle, onOpen, onNew }) {
  const spools = inv?.spools || [];
  const rows = filterSpools(spools, query, material, { retired: all });
  const chips = materialChips(spools);
  return (
    <>
      <Button onClick={onNew}>+ Новая катушка</Button>
      <input type="search" class="bt-input" placeholder="Поиск: №, бренд, цвет" aria-label="Поиск катушки" value={query}
        onInput={(e) => onQuery(e.currentTarget.value)} />
      {chips.length > 1 ? (
        <div class="bt-chips">
          <Chip on={material === ""} onClick={() => onMaterial("")}>Все</Chip>
          {chips.map((c) => <Chip key={c} on={material === c} onClick={() => onMaterial(c)}>{c}</Chip>)}
        </div>
      ) : null}
      {rows.length ? rows.map((r) => <Row key={r.id} row={r} onOpen={onOpen} />)
        : <p class="bt-note">{query || material ? "Ничего не нашлось." : "Катушек пока нет. Добавь первую."}</p>}
      <button type="button" class="bt-link" onClick={onToggle}>{all ? "Скрыть убранные" : "Показать убранные ▸"}</button>
    </>
  );
}
