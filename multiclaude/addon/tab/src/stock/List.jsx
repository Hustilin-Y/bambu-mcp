import { Spool } from "../printer/Spool.jsx";
import { Chip } from "../ui/Chip.jsx";
import { Icon } from "../ui/Icon.jsx";
import { cls } from "../ui/cls.js";
import { Badges } from "./Badges.jsx";
import { SORTS, cheaperBadge, cheaperLabel, filterSpools, inAms, materialChips, placePills, spoolDisc } from "./stock.js";

/* One spool as a card (v3): the spool circle, «№7 PETG синий», brand and grams, a pill per place, the badges,
 * the green «−N %» when a shop sells its line cheaper now. In the AMS or on the external holder: the accent border. */
function Row({ row, onOpen }) {
  const s = row.raw;
  const pills = row.active ? placePills(s) : [];
  const cheaper = row.active ? cheaperBadge(s) : null;
  return (
    <button type="button" class={cls("bt-stock-row", row.active && inAms(s) && "bt-stock-row-ams", !row.active && "bt-row-retired")}
      onClick={() => onOpen(row.id)}>
      <Spool slot={spoolDisc(s)} />
      <span class="bt-stock-row-text">
        <span class="bt-stock-row-top">
          <span class="bt-stock-row-name">{row.number} {row.title}</span>
          {pills.map((p) => <span key={p} class="bt-pill bt-pill-place">{p}</span>)}
          {cheaper ? <span class="bt-pill bt-pill-good" role="img" aria-label={cheaperLabel(s)}>{cheaper}</span> : null}
          {row.active ? null : <span class="bt-pill">убрана</span>}
        </span>
        <span class="bt-sub">{[row.brand, row.left].filter(Boolean).join(" · ")}</span>
        <Badges badges={s.badges} lastDriedOn={s.last_dried_on} />
      </span>
    </button>
  );
}

/* The stock list: search, the sort chip and the material chips in one row, the rows, «Убранные ▸».
 * inv: the last stock view or write answer (null before the first), all: retired ones shown, sort: SORTS key. */
export function List({ inv, all, query, material, sort, onQuery, onMaterial, onSort, onToggle, onOpen }) {
  const spools = inv?.spools || [];
  const rows = filterSpools(spools, query, all ? "" : material, { retired: all, sort: all ? "ams" : sort });
  const chips = all ? [] : materialChips(spools);
  const empty = query || (material && !all) ? "Ничего не нашлось." : all ? "Убранных катушек нет." : "Катушек пока нет. Добавь первую.";
  const sortName = (SORTS.find(([key]) => key === sort) || SORTS[0])[1];
  return (
    <>
      {all ? (
        <>
          <button type="button" class="bt-link" onClick={onToggle}>‹ Склад</button>
          <span class="bt-section-title">Убранные</span>
        </>
      ) : null}
      <div class="bt-search">
        <Icon name="search" />
        <input type="search" class="bt-input" placeholder="Поиск: №, бренд, цвет" aria-label="Поиск катушки" value={query}
          onInput={(e) => onQuery(e.currentTarget.value)} />
      </div>
      {all ? null : (
        <div class="bt-chip-row">
          <Chip toggle={false} class="bt-sort-chip" aria-haspopup="dialog" onClick={onSort}>
            <Icon name="sort" />{sortName}<span class="bt-chevron" aria-hidden="true">▾</span>
          </Chip>
          {chips.length > 1 ? (
            <>
              <span class="bt-chip-divider" aria-hidden="true" />
              <div class="bt-chip-group" role="group" aria-label="Материал">
                <Chip on={material === ""} onClick={() => onMaterial("")}>Все</Chip>
                {chips.map((c) => <Chip key={c} on={material === c} onClick={() => onMaterial(c)}>{c}</Chip>)}
              </div>
            </>
          ) : null}
        </div>
      )}
      {rows.length ? <div class="bt-stock-rows">{rows.map((r) => <Row key={r.id} row={r} onOpen={onOpen} />)}</div>
        : <p class="bt-note">{empty}</p>}
      {all ? null : <button type="button" class="bt-link bt-link-centre" onClick={onToggle}>Убранные ▸</button>}
    </>
  );
}
