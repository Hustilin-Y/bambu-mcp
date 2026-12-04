# Print tab, step S: «Склад» in the v3 look Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** «Склад» gets the approved v3 layout: one list of spool cards with spool circles, an AMS border and
slot pill, a sort chip with its sheet, a spool card with a header and four sub-tabs, and bottom sheets for
weighing, editing and a new spool. Every function and owner-facing string of steps 2 and 3 stays, every
change is named in the parity table. The tab-wide dark theme gets dark text on accent buttons, derived from
contrast in `theme.js`.

**Architecture:** Pure logic stays in `src/stock/stock.js` (sorting, the card's header, its «Данные» rows),
tested with `node --test`. The screens reuse the shell's pieces: `Sheet` (`src/ui/Sheet.jsx`), `SubTabs`,
`Chip`, `Button`, `Twice`, the 56 px `Spool` (`src/printer/Spool.jsx`) and the pills of the slot sheet
(`.bt-pill`, `.bt-pill-warn`). Nothing is duplicated. No data change: the router and the service are
untouched.

**Tech Stack:** Preact + Vite, `node --test`. Python only to run the existing suites.

**Spec:** `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md` (KB items 1 to 4, which this step keeps).
Look: `docs/superpowers/plans/2026-12-03-print-tab-visual.md` (tokens, sheet, sub-tabs, spool circle).
Mockups: the design board «Print tab visual mockups», row «Склад v3» (`StockList`, `StockListDark`,
`StockCard` on «Обзор», `StockCardPrint`, `StockNewSheet`) and its decisions note. Format:
`docs/superpowers/plans/2026-12-03-print-tab-v2-step5-models.md`.

**Branch:** `feat/tab-stock-v3` from `origin/feat/tab-step5-models` (PR #68, not merged yet: both touch the
shell and `styles.css`). When #68 merges, rebase onto `origin/dev` and open the PR into `dev`. The branch was
created tracking `origin/feat/tab-step5-models`: the first push is `git push -u origin feat/tab-stock-v3`.

## Global Constraints

- Safety unchanged: «Склад» never starts, resumes or stops a print. Its writes stay the router's `spool`,
  `weigh` (and `view` reads). No new action.
- Router `multiclaude/router/bambu/__init__.py` stdlib only, never imports `bambu_mcp`. This step does not
  touch it.
- Owner-facing text Russian, no em dash, no semicolon (the existing source test in `stock.test.mjs` covers
  every file in `src/stock/`). Every step 2 and 3 string stays word for word unless the parity table names
  the change. Code, docs, commits English.
- Bundle `relay-public/print.js` under 60 KB gzip (hard test). Today 44,518 bytes gzip on step 5's head.
- `relay-public/print.js` committed, equal to a fresh `npm ci && npm run build`.
- Every colour from `--bt-*`, every selector under `.bambu-tab`, touch targets 44 px, reduced motion respected.
- No logo file and no `/_blob/` URL from the board in the repo.
- One changelog fragment: `changes/feat-tab-stock-v3.md`.

## Owner decisions (2026-12-04, on the board)

1. One list, no groups. A spool in the AMS: 2 px `--bt-accent` border and the pill «Слот N».
2. A sort control next to the material chips: «Сначала в AMS» (default), «По номеру», «По остатку»,
   «По материалу».
3. «Убранные ▸» stays. «+ Новая катушка» pinned at the bottom of the screen, not Telegram's MainButton.
4. The card: a header (circle, remaining, slot pill, price and date tiles), then sub-tabs
   «Обзор · Печать · Взвешивания · Данные».
5. Edits in a bottom sheet. The tare stays with the weighing.
6. «Взвесить» opens its own sheet (weight field with the tare), the same sheet from the «Взвешивания» tab.
   The tab keeps the history.
7. Dark theme: dark text on accent buttons, for the whole tab.
8. «Сканировать ярлык» and the price block are future steps (roadmap rows «Скан ярлыка» and «Цены»).

## Parity table (what «Склад» does today)

Every row is a test (pure logic in `stock.test.mjs`, `theme.test.mjs`) or an owner check row (rendering,
Task S6). Sources are `multiclaude/addon/tab/src/stock/*` at step 5's head.

### List (`Stock.jsx`, `List.jsx`, `stock.js`)

| # | Today | New place | Change |
|---|---|---|---|
| L1 | `view spools` on open and after the retired toggle, only the newest answer counts | `Stock.jsx` `load` | none |
| L2 | Never loaded: «Загружаю склад…» | `Stock.jsx` | none |
| L3 | Failed read: the router's error and «Повторить», a later failure keeps the last list under the error | `Stock.jsx` | none |
| L4 | A write's `data.spools` replaces the list, a write without it reads again, «Не отправилось: …» on a send failure, the answer's text or error as a toast | `Stock.jsx` `run` | none |
| L5 | «+ Новая катушка» button at the top of the list | sticky bar at the bottom of the screen (`.bt-stock-bar`) | place (owner 3). Hidden in «Убранные», under a card and while a sheet is open |
| L6 | Search «Поиск: №, бренд, цвет», `aria-label` «Поиск катушки», by number (with or without «№»), brand, colour, material, title | `List.jsx` input with a search icon | look only |
| L7 | Search text and material chip live in `Stock`'s state: lost on a segment switch | `usePageState("stock.query")`, `usePageState("stock.material")` | kept for the page's life, as «Модели» does |
| L8 | Material chips «Все» and the active spools' labels, only when there are two or more | one row: the sort chip, a divider, the material chips (`Chip`) | the row scrolls sideways instead of wrapping |
| L9 | Order: spools in slots first by slot number, the rest newest first | `sortSpools(rows, "ams")` | same order, now the default of four sorts |
| L10 | (new) | sort chip «Сначала в AMS ▾» opens the sort sheet «Сортировка»: «Сначала в AMS», «По номеру», «По остатку», «По материалу» | new strings «Сортировка» and the four names (owner 2) |
| L11 | Row: swatch, «№7 PETG синий · SUNLU», bar, «210 из 1000 г · Слот 2», badges | row card: `Spool` 56 px, «№7 PETG синий» 15/600, «SUNLU · 210 из 1000 г» 13 hint, slot pills right, badges as pills | the swatch and the thin bar become the spool circle (fill = remaining / net), brand moves to the second line |
| L12 | Place text «Слот 2», «Внешняя», «Слот 1, Внешняя», «на складе» | a pill per place («Слот 2», «Внешняя») and the 2 px accent border when in any place | «на складе» is no longer written: no pill and no border say it |
| L13 | Badges: «мало», «пора сушить» (with «, сушили ДД.ММ.ГГГГ»), «нет калибровки», «без линейки», «мало» and «пора сушить» in the danger colour | `Badges.jsx` as `.bt-pill`, `.bt-pill-warn` for `low` and `dry_due` | the warn ones move from red outline to the slot sheet's orange pill (same as «Слоты») |
| L14 | Empty texts «Ничего не нашлось.», «Убранных катушек нет.», «Катушек пока нет. Добавь первую.» | `List.jsx` | none |
| L15 | «Убранные ▸» under the list, then «‹ Склад» and the title «Убранные», retired rows dimmed with «убрана», no chips | `List.jsx` | «убрана» stays as the row's pill (hint colours). No sort chip in «Убранные» (newest first as today) |
| L16 | A row opens the card, the card scrolls to the top | `Stock.jsx` | none |
| L17 | Telegram's back button closes the card, «‹ Назад» without it | `Stock.jsx` | none. A sheet takes the back button while open and gives it back (`Sheet`) |
| L18 | «Катушки больше нет в списке.» when the opened spool left the list | `Stock.jsx` | none |

### Card (`Card.jsx`, `PrintAs.jsx`, `LineSummary.jsx`, `Weighings.jsx`, `LinePicker.jsx`, `Form.jsx`)

| # | Today | New place | Change |
|---|---|---|---|
| C1 | Header: swatch, «Катушка №N», badges | header card: `Spool` 56, «Катушка №N» 20/700, «PLA Matte красный · Elegoo» 14 hint, slot pills right | new subtitle line from the existing title and brand. Badges move to «Обзор» (owner 4) |
| C2 | (grams in the form only) | header tiles «Осталось, г», «Цена, ₴» (`Цена, ${symbol}` as the form), «Куплена» (ДД.ММ.ГГГГ) | read-only tiles with the form's labels. A tile without a value is left out |
| C3 | (one long card) | `SubTabs` «Обзор · Печать · Взвешивания · Данные», always opens on «Обзор» | new strings (owner 4) |
| C4 | `view spool` once per opening, «Загружаю карточку…», «Карточка не прочиталась.», error and «Повторить», the rest of the card works without it | header and «Обзор» draw from the list's spool, the other three tabs show the loading line or the error with «Повторить» | none in behaviour, only where the lines show |
| C5 | (no bar in the card) | «Обзор»: «640 из 1000 г», the percent, a 6 px bar in the spool colour, the badges | bar as the slot sheet |
| C6 | «Вес с катушкой, г» field, «Взвесить», inline in the card | «Обзор» quick action «Взвесить» (primary) opens the weigh sheet, titled «Взвесить» | place (owner 6). Retired spools: no «Взвесить» (as today) |
| C7 | «Введи вес с катушкой в граммах.», a double tap is not a second reading, the answer's line «Осталось N г» or «Осталось N г. <note>» in warn, no tare: «Нет тары: укажи линейку или взвесь пустую катушку» and the field off | weigh sheet | none. The sheet stays open after a weighing with the line under the button, the card behind updates |
| C8 | After a weighing the card's grams follow, the weighing shows in «Взвешивания», the edit draft takes the grams (no stale grams in «Сохранить») | `Card.jsx` `onWeighed` | none |
| C9 | Tare line «Тара 156 г, из линейки» / «Тара 156 г, взвешена» / «Тары нет» under «Линейка» | weigh sheet under the field, and «Взвешивания» above the history | shown in two places (owner 5), the edit sheet keeps it under «Тип катушки» |
| C10 | «Взвешивания»: «ДД.ММ.ГГГГ  осталось N г · расхождение ±N г», «ещё не взвешивали» | tab «Взвешивания»: a «Взвесить» button (same sheet), the tare line, the history card | none in text |
| C11 | «Печатать будет так»: preset, «ручной пресет, без калибровки из базы», rows with value and source, calibrated bold, notes, «калибровок нет: значения из каталога и базового пресета» | tab «Печать», first card | calibrated values in `--bt-accent-ink` and bold (bold alone today). No legend line: the board's «синим: значение из калибровки» is not built (the source text already says «калибровка …») |
| C12 | Line summary: title, «не проверено», «справка, не применяется», сопло, стол, плотность, сушка, гигроскопичность, tips, «Источники (N) ▸» folded, links through `openLink` | tab «Печать», second card: the three facts as tiles, drying and hygroscopic as rows, tips, sources | look only. Unlinked spool: no card, as today |
| C13 | «Линейка» picker: the title or «без линейки» or «линейка X не найдена» (warn), «Отвязать», «Сменить» / «Выбрать», search «Бренд, материал, название» with «Отмена», «Ещё N, уточни поиск.», «Ничего не нашлось.», «Загружаю линейки…», error and «Повторить», «Тип катушки» with «не указан» and «kind, тара N г», the kind auto-pick | edit sheet, section «Линейка» | place only (owner 5) |
| C14 | «Партия», «Цвет в базе» («например jet-black»), «Продавец», «Куплена», «Порог «мало», г» («по умолчанию N» / «0 выключает») | edit sheet, section «Линейка» | none |
| C15 | Spool fields: «Материал» (with «без пресета»), «Цвет» palette of 16 with names, «Свой цвет», «Название цвета», «Бренд», «Осталось, г» with «Полная катушка», «Цена, ₴», «Вес нетто, г» | edit sheet, first section | section order: the spool's own fields first, then «Линейка» (today the line came first) |
| C16 | «Сохранить»: nothing changed closes, a KB change stays on the card with the fresh card, any other change closes the card back to the list | edit sheet «Сохранить» | nothing changed closes the sheet. Any saved change closes the sheet and stays on the card with the answer's card (`data.spool`), a failed card read reads again. The card no longer jumps back to the list |
| C17 | Every field off while a save runs (`fieldset disabled={busy}`) | edit sheet, both fieldsets | none (the source test moves to `EditSheet.jsx`) |
| C18 | «Убрать со склада», second press within 4 s «Убрать №N? Она уйдёт из слота 2 и с внешней катушки» / «Точно убрать?», then back to the list | tab «Данные», bottom, `Twice` (`kind` danger) | place (owner 4). `Twice` gains a `kind` prop (default plain), the 4 s and the texts unchanged |
| C19 | «Вернуть на склад» for a retired spool, then back to the list | tab «Данные», bottom | place |
| C20 | (KB fields only in the form) | tab «Данные»: read-only rows «Линейка», «Тип катушки», «Партия», «Цвет в базе», «Продавец», «Куплена», «Порог «мало», г», «Вес нетто, г». A row without a value is left out, «Линейка» always (its picker title) | the form's labels reused as a read view, no new label. «Изменить» there too |
| C21 | (no edit button) | «Изменить» (plain) on «Обзор» and «Данные», opens the edit sheet titled «Катушка №N» | new string «Изменить» (owner 4) |

### New spool (`NewSpool.jsx`)

| # | Today | New place | Change |
|---|---|---|---|
| N1 | «+ Новая катушка» opens a card «Новая катушка» in place of the list | bottom sheet titled «Новая катушка» over the list | place |
| N2 | Starts on the newest spool's material with its defaults, a material picked later brings its brand, price and weight, colour «белый» | same `newSpoolDefaults` | none |
| N3 | «Добавить», a double tap is one add, then «№N» big, «Напиши №N на катушке.», «Готово» | the sheet's content switches to the number, «Готово» closes the sheet | none in text |
| N4 | A failed add keeps the form (toast with the error) | same | none |

Nothing else in `src/stock/` reaches the owner. `viewParams`, `changedValues`, `kbChanges`, `addedNumber`,
`cardSpool` keep their bodies and tests.

## Layout per screen

Measures are the visual plan's tokens. «r-md» is `--bt-r-md` (18), «r-xl» 24, «r-sm» 14, sheets `--bt-r-sheet`.

### List

```
[logo] [ Принтер | Модели | Склад ]
[ (search icon) Поиск: №, бренд, цвет ]                 bt-input, 48 px, --bt-field, r-sm
( ⇅ Сначала в AMS ▾ ) | ( Все ) ( ABS ) ( PETG ) …      one row, scrolls sideways
┌ ◉ №12 PLA Matte красный        [Слот 1] ┐            AMS: 2 px --bt-accent border
│   Elegoo · 640 из 1000 г                │
└─────────────────────────────────────────┘
┌ ◉ №7 PETG синий                [Слот 2] ┐
│   SUNLU · 210 из 1000 г                 │
│   (мало) (без линейки)                  │
└─────────────────────────────────────────┘
┌ ◉ №15 PETG чёрный                       ┐            not in AMS: transparent 2 px border
…
            Убранные ▸
[ + Новая катушка ]                                     sticky bar
```

- Row: a `<button class="bt-stock-row">`, `--bt-card`, r-md, `--bt-shadow`, padding 12 14, gap 12, border
  `2px solid transparent` (keeps the size), `.bt-stock-row-ams` sets `border-color: var(--bt-accent)`.
  `Spool` gets `{color, remaining, net}` from the row (`spoolDisc(raw)`), so the fill and the empty case follow
  `spoolFill` and `spoolRadius` of the slots.
- Rows in a column with gap 8. The list's bottom padding leaves room for the sticky bar (80 px plus the
  safe area).
- Sort chip: a `Chip` with the sort icon, the current sort's name and a chevron, `aria-haspopup="dialog"`.
  It is not a toggle: `aria-pressed` left out (a `Chip` prop `toggle={false}`).
- **Sort as a sheet**, not a native `<select>`: the sheet matches the slot sheet, the rows are 48 px and can
  show the chosen one with a check mark. The sheet «Сортировка»: four rows (`role="radio"` in a
  `role="radiogroup"`), the chosen one with `aria-checked="true"` and a check icon. A tap picks and closes.
- **Sort kept in `localStorage`** under `bambu-tab.stock.sort` (`loadSort`, `saveSort`, `pickSort` with the
  same shape as `segment.js`): it is the owner's preference and should survive a closed tab. Search and the
  material chip stay page-life (`usePageState`), as in «Модели».
- Sticky bar: `.bt-stock-bar` `position: sticky; bottom: 0`, padding 12 16 plus the safe area, `--bt-bg`
  with a 1 px `--bt-line` top shadow, a full-width primary `Button`. It sits inside the segment, so a toast
  and the confirm sheet (shell level, fixed) stay above it.

### Card

```
[logo] [ Принтер | Модели | Склад ]
┌ ◉  Катушка №12                [Слот 1] ┐
│    PLA Matte красный · Elegoo          │
│ [Осталось, г 640] [Цена, ₴ 520] [Куплена 12.11.2026] │
└────────────────────────────────────────┘
 Обзор   Печать   Взвешивания   Данные                  SubTabs, gap 18
```

- «Обзор»: a card with «640 из 1000 г», the percent right, the bar (6 px, `--bt-track`, fill the spool
  colour or `--bt-accent` without one) and the badges, then a 2-column row «Взвесить» (primary) and
  «Изменить» (plain). Retired: «Изменить» alone, full width.
- «Печать»: two cards, `PrintAs` and `LineSummary`, each with a 16/600 title.
- «Взвешивания»: «Взвесить» (primary, active only), the tare line (13 hint), the history card.
- «Данные»: one card of `.bt-kv` rows (label left in hint, value right), then «Изменить» and
  «Убрать со склада» (danger, two presses) or «Вернуть на склад».
- The chosen tab is the card's own state: a new card starts on «Обзор». A weighing or a save keeps the tab.

### Sheets

- **Weigh sheet** «Взвесить»: the field «Вес с катушкой, г» (`inputmode="decimal"`, 48 px) and «Взвесить»
  in one row, the tare line, the answer's line. The field takes focus when the sheet opens.
- **Edit sheet** «Катушка №N»: the spool's fields (`SpoolFields existing`), a «Линейка» section with the
  `LinePicker` (its search list scrolls inside the sheet, `max-height: 88vh` already set), «Сохранить»
  (primary, full width). Both fieldsets `disabled={busy}`.
- **New spool sheet** «Новая катушка»: `SpoolFields` and «Добавить», then the number view.
- **Sort sheet** «Сортировка».
- All four through `Sheet` (handle, centred title, close button, scrim, back button). One sheet at a time:
  `Stock` holds `sheet: null | "sort" | "new"`, `Card` holds `sheet: null | "weigh" | "edit"`.

### Placeholders «скоро» (recommendation: leave them out of the build)

The board draws «Сканировать ярлык» (new spool and edit sheets) and «Сейчас от … ₴ · магазин» («Обзор»)
as greyed «скоро» blocks. **Recommendation: do not build them in this step.** A control that can never be
pressed is a fake button whatever it looks like, it takes a row on a phone screen and needs its own check
row. The roadmap rows «Скан ярлыка» and «Цены» (below) hold the idea, and their steps add the button and
the block with real behaviour. The layout leaves room for them without code: the new spool and edit sheets
start with their first field, so a scan button goes above it later, and «Обзор» ends after the quick
actions, so the price block goes under them. If the owner still wants them seen now, the fallback is plain
non-interactive text (a `<p class="bt-note">` with «скоро» as a pill, no `<button>`, no `aria-disabled`),
named in the check doc. That is open question 1.

## Dark theme: accent text from contrast

Measured (WCAG relative luminance): Telegram's own light button `#2481cc` with white text is 4.13:1, the
fallback dark accent `#5eb0ef` with white 2.35:1, Telegram's default dark `#5288c1` with white 3.72:1.
Buttons are 15/600, not large text, so the bar is 4.5:1. A fixed colour cannot pass for every theme.

`theme.js` gains:

- `luminance(hex)`, `contrast(a, b)` (WCAG 2.x).
- `accentPair(accent, preferred, ink, scheme) -> {accent, text}`:
  1. The wanted text: light scheme `preferred` (`button_text_color`, else `#ffffff`), dark scheme `ink`, the
     darker of `--bt-bg` and `--bt-text` (owner 7).
  2. If `contrast(accent, text) >= 4.5`: both as they are.
  3. Else nudge the fill away from the text, 2 % per step toward black (light text) or white (dark text),
     at most 30 %, and stop at the first that passes. Measured: `#2481cc` becomes `#2279c0` (6 %) with
     white, `#5288c1` becomes `#558ac2` (2 %) with ink `#17212b`, `#5eb0ef` passes as it is with `#0f1720`.
  4. Else (no step passes): the fill unchanged and the text whichever of black and white has more contrast.
- `themeVars` sets `--bt-accent` and `--bt-accent-text` from `accentPair`. `--bt-accent-ink` (accent as text
  on a card) and every other token are unchanged.

What follows on every screen: `.bt-button-primary`, `.bt-chip-on`, the «ПЕЧАТЬ» slot badge and the stock
row's AMS border take the nudged fill, the text on them the derived colour. The light theme looks the same
to the eye (6 % darker blue), the dark theme gets dark text as on the board.

Pre-existing, not changed here: `.bt-badge-alert` draws `--bt-accent-text` on `--bt-warn` (`#d9822b`), white
on it is 2.9:1. With the dark text in the dark theme it passes, in the light theme it stays as today. A
follow-up for the visual step, named in the check doc.

## Data changes

None.

- Sorting runs in the page on fields the list already carries: `slot` and `slots` (AMS and pills), `id`,
  `remaining_g`, `label` (`spool_entry` in `src/bambu_mcp/spool_card.py`).
- The header and «Данные» read the card's spool (`GET /v1/spools/{id}` through `view spool`), which already
  has `bought_on`, `seller`, `batch`, `colour_slug`, `spool_kind`, `low_stock_g`, `tare_g`, `tare_source`.
- The router's `spools`, `spool`, `lines`, `line` views and the `spool` and `weigh` actions are used as
  today. No service restart for this step.

Sort definitions (`sortSpools(rows, sort)`, stable, ties newest first):

| Key | Name | Order |
|---|---|---|
| `ams` | «Сначала в AMS» | in a place first by its first slot number (external 0 last among them), the rest newest first. Today's order |
| `number` | «По номеру» | by number, smallest first |
| `left` | «По остатку» | by grams left, least first (what runs out first) |
| `material` | «По материалу» | by label (`localeCompare` with `"ru"`), then newest first |

## Component split

```
src/theme.js              + luminance, contrast, accentPair, themeVars uses it
src/stock/stock.js        + SORTS, SORT_KEY, pickSort, loadSort, saveSort, sortSpools, spoolDisc,
                            headOf(spool, card, symbol), dataRows(spool, lineTitle), placePills(spool),
                            CARD_TABS. filterSpools takes {retired, sort} and no longer sorts itself
src/stock/Stock.jsx       list or card, the sticky bar, the sort and new spool sheets, page state
src/stock/List.jsx        search, chip row with the sort chip, rows (StockRow inside), «Убранные»
src/stock/SortSheet.jsx   new: the sort sheet
src/stock/Card.jsx        header, SubTabs, the four tab bodies, the weigh and edit sheets' state
src/stock/WeighSheet.jsx  new: Weigh moved out of Card.jsx into a sheet
src/stock/EditSheet.jsx   new: SpoolFields, LinePicker, «Сохранить», busy
src/stock/NewSpool.jsx    in a Sheet
src/stock/Badges.jsx      pills
src/stock/Form.jsx, LinePicker.jsx, PrintAs.jsx, LineSummary.jsx, Weighings.jsx   classes only
src/ui/Chip.jsx           + toggle prop (default true)
src/ui/Twice.jsx          + kind prop (default "plain")
src/icons.js              + sort, check (stroke paths)
src/styles.css            stock rules replaced (.bt-stock-row, .bt-stock-bar, .bt-stock-head, .bt-sort)
dev.html                  the fake stock gets slots, badges and dates so every state shows
```

## Review Focus

1. A write's fresh list while the sort sheet or the new spool sheet is open: the sheet stays, the list
   behind re-sorts, a just-added spool lands where the sort puts it.
2. A sheet open, then Telegram's back button: the sheet closes, the card stays. A second back closes the
   card. `Sheet` hands the back button back to the card's handler (today it sets `host.back(null)`: the
   card's handler must be set again on the sheet's close, check `Stock.jsx`'s effect order).
3. The edit sheet saves while a weighing answer arrives (two writes): the newest card wins, the draft is not
   overwritten while typing (step 3's `takeCard(fresh, false)` rule).
4. The sticky bar on a short list and with the keyboard up (search focused): it must not cover the last
   row or the search field. On iOS the WebView shrinks with the keyboard, check the owner's phone.
5. `accentPair` with odd Telegram params (`#rgb`, missing `button_text_color`, a custom theme where the
   button text is dark in the light scheme): always a valid `#rrggbb` and 4.5:1 or the step 4 fallback.

---

### Task S1: accent text from contrast

**Files:**
- Modify: `multiclaude/addon/tab/src/theme.js`
- Test: `tests/tab/shell.test.mjs` (where the `themeVars` cases live today)

**Interfaces:**
- Produces: `luminance(hex) -> number`, `contrast(a, b) -> number`,
  `accentPair(accent, preferred, ink, scheme) -> {accent: string, text: string}`.

- [ ] **Step 1: Failing tests**
  - `contrast("#ffffff", "#000000")` is 21, `contrast("#2481cc", "#ffffff")` rounds to 4.13.
  - Both fallback palettes: `themeVars({}, "light")` and `themeVars({}, "dark")` give
    `contrast(--bt-accent, --bt-accent-text) >= 4.5`. Light keeps white text, dark has the darker text.
  - Telegram-like params, each in its scheme, each ≥ 4.5:
    light default `{button_color: "#2481cc", button_text_color: "#ffffff", bg_color: "#ffffff",
    secondary_bg_color: "#efeff3", text_color: "#000000"}`,
    dark default `{button_color: "#5288c1", button_text_color: "#ffffff", bg_color: "#17212b",
    secondary_bg_color: "#232e3c", text_color: "#f5f5f5"}`,
    web light `#3390ec`, night blue `#2ea6ff`, iOS `#007aff`, a purple `#8774e1` dark.
  - Light scheme with a passing `button_text_color` (e.g. `#000000` on `#ffd400`): unchanged pair.
  - `#rgb` params and a missing `button_text_color` give `#rrggbb` values.
  - The nudge is small: light default `--bt-accent` is `#2279c0`.
  - `--bt-accent-ink` unchanged by the derivation.
- [ ] **Step 2: Run** `node --test "tests/tab/*.test.mjs"`, expect FAIL.
- [ ] **Step 3: Implement** as «Dark theme: accent text from contrast».
- [ ] **Step 4: Run** the same, expect PASS.
- [ ] **Step 5: Commit** `feat(tab): accent button text from contrast, dark text in the dark theme`

### Task S2: stock logic (sort, header, data rows)

**Files:**
- Modify: `multiclaude/addon/tab/src/stock/stock.js`
- Test: `tests/tab/stock.test.mjs`

**Interfaces:**
- Produces:
  - `SORTS = [["ams", "Сначала в AMS"], ["number", "По номеру"], ["left", "По остатку"], ["material", "По материалу"]]`
  - `SORT_KEY = "bambu-tab.stock.sort"`, `pickSort(stored) -> key` (unknown → `"ams"`),
    `loadSort(storage)`, `saveSort(key, storage)` (both survive a throwing or missing storage)
  - `sortSpools(rows, sort) -> rows` (new array)
  - `filterSpools(spools, query, material, {retired, sort = "ams"})` sorts through `sortSpools`
  - `spoolDisc(s) -> {color, remaining, net}` for `Spool`
  - `placePills(s) -> string[]` («Слот 2», «Внешняя»), `inAms(s) -> boolean`
  - `headOf(spool, cardSpool, symbol) -> {title, subtitle, pills, tiles: [{label, value}]}`
  - `CARD_TABS = [["overview", "Обзор"], ["print", "Печать"], ["weighings", "Взвешивания"], ["data", "Данные"]]`
  - `dataRows(cardSpool, lineTitle) -> [[label, value]]`
- [ ] **Step 1: Failing tests**
  - `sortSpools`: the existing order test passes for `ams`. `number` smallest first, `left` least first with
    ties newest first, `material` by label in Russian order then newest first. Input not mutated.
  - `pickSort` maps unknown and null to `ams`, `loadSort` with a storage that throws gives `ams`, `saveSort`
    swallows a throwing storage.
  - `placePills`: «Слот 2», «Внешняя», both for a spool in two places, none on the shelf, external last.
  - `spoolDisc`: colour only for a valid `#rrggbb`, remaining and net from `remaining_g`, `net_g`.
  - `headOf`: subtitle «PLA Matte красный · Elegoo» (no brand: the title alone), tiles «Осталось, г» «640»,
    `Цена, ₴` «520» (no symbol: «Цена»), «Куплена» «12.11.2026» only with `bought_on`, a tile without a value
    left out. Header from the list spool when the card is not read yet.
  - `dataRows`: labels and order as C20, a row without a value left out, «Линейка» always.
  - The existing tests for rows, search, chips, retired, badges, weighing, kb changes stay green.
- [ ] **Step 2: Run** `node --test "tests/tab/*.test.mjs"`, expect FAIL.
- [ ] **Step 3: Implement.** `filterSpools` keeps its filter, the sort moves to `sortSpools`.
- [ ] **Step 4: Run** the same, expect PASS.
- [ ] **Step 5: Commit** `feat(tab): stock sorts, card header and data rows`

### Task S3: the list (rows, chip row, sort sheet, sticky bar)

**Files:**
- Modify: `src/stock/Stock.jsx`, `src/stock/List.jsx`, `src/stock/Badges.jsx`, `src/ui/Chip.jsx`,
  `src/icons.js`, `src/styles.css`
- Create: `src/stock/SortSheet.jsx`
- Test: `tests/tab/stock.test.mjs` (source checks)

- [ ] **Step 1: Failing tests** (source checks, as the busy-fieldset test)
  - `List.jsx` renders `<Spool` and no `bt-swatch`, `bt-stock-row-ams` is set from `inAms`.
  - `Stock.jsx` uses `usePageState("stock.query"` and `usePageState("stock.material"`, `loadSort` and
    `saveSort`.
  - `SortSheet.jsx` renders `role="radiogroup"` and every `SORTS` name.
  - `Badges.jsx` uses `bt-pill` and `bt-pill-warn`, no `bt-badge-warn`.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** per «Layout: List». `Chip` gets `toggle` (default true, false drops `aria-pressed`).
  The sticky bar only in the list view, not in «Убранные». Old CSS for `.bt-row` stays where other screens
  use it (the line picker, `.bt-picker .bt-row`), stock-only rules go.
- [ ] **Step 4: Run** the tests, `npm run build`, `npm run dev` with `dev.html` in light and dark: rows,
  AMS border, pills, sort sheet and its order, chips scroll, sticky bar over a long list, «Убранные».
- [ ] **Step 5: Commit** `feat(tab): stock list in the v3 look with sort`

### Task S4: the card (header, sub-tabs, weigh and edit sheets)

**Files:**
- Modify: `src/stock/Card.jsx`, `src/stock/PrintAs.jsx`, `src/stock/LineSummary.jsx`, `src/stock/Weighings.jsx`,
  `src/stock/LinePicker.jsx` (classes only), `src/stock/Form.jsx` (classes only), `src/ui/Twice.jsx`, `src/styles.css`
- Create: `src/stock/WeighSheet.jsx`, `src/stock/EditSheet.jsx`
- Test: `tests/tab/stock.test.mjs`

- [ ] **Step 1: Failing tests**
  - The busy test moves: `EditSheet.jsx` has `<fieldset[^>]*disabled={busy}[^>]*>\s*<SpoolFields` and
    `<LinePicker[^>]*busy={busy}`, `LinePicker.jsx` keeps its fieldset.
  - `Card.jsx` renders `<SubTabs` with `CARD_TABS`, and `<WeighSheet` and `<EditSheet`.
  - `WeighSheet.jsx` keeps the double-tap guard (`if (busy) return`) and `weighLine`.
  - Pure: a save of nothing closes the sheet (`changedValues` + `kbChanges` give only the id), the existing
    «Сохранить» after a weighing test stays green.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** per «Layout: Card» and «Sheets». `send()` no longer calls `onDone` after a save:
  it closes the sheet and takes `answer.data.spool` (else `loadCard()`). Retire and restore still call
  `onDone` (back to the list). `Twice` gets `kind`.
  Back button: `Sheet` sets `host.back(null)` when it closes, which would leave an open card without its
  handler. The card's back effect in `Stock.jsx` re-registers `host.back(close)` when a sheet closes (the
  open sheet joins its dependency list), so back closes the sheet first, then the card (Review Focus 2).
- [ ] **Step 4: Run** the tests, build, `dev.html`: every tab, loading and error per tab, weigh with and
  without tare, a drift warning, edit with a line change (kind auto-pick, tare follows), unlink, save of
  nothing, retire with the question, restore.
- [ ] **Step 5: Commit** `feat(tab): spool card with sub-tabs, weigh and edit sheets`

### Task S5: new spool sheet

**Files:**
- Modify: `src/stock/NewSpool.jsx`, `src/stock/Stock.jsx`, `src/styles.css`
- Test: `tests/tab/stock.test.mjs`

- [ ] **Step 1: Failing test:** `NewSpool.jsx` renders inside `<Sheet` with the title «Новая катушка», keeps
  `if (busy) return` and `addedNumber`.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement:** `Stock` opens the sheet from the sticky bar, the number view in the same sheet,
  «Готово» closes it. The list behind already has the new spool (the write's `data.spools`).
- [ ] **Step 4: Run** the tests, build, `dev.html`: add, the number, a failed add, material defaults.
- [ ] **Step 5: Commit** `feat(tab): new spool in a bottom sheet`

### Task S6: build, docs, roadmap

- [ ] `npm ci && npm run build` in `multiclaude/addon/tab`, gzip size of `print.js` in the commit message,
  `node --test "tests/tab/*.test.mjs"` and `uv run pytest -q` green.
- [ ] `changes/feat-tab-stock-v3.md`:
  - Changed: «Склад» in the v3 look: one list of spool cards with the spool circle, an accent border and
    «Слот N» for spools in the AMS, a sort chip with four orders kept between visits, the material chips in
    one row, «+ Новая катушка» pinned at the bottom. The spool card has a header with tiles and the
    sub-tabs «Обзор · Печать · Взвешивания · Данные». Weighing, editing and a new spool open in bottom
    sheets. Saving an edit keeps the card open. Search and the material chip survive a segment switch.
  - Changed: accent buttons take their text colour from contrast (at least 4.5:1): dark text in the dark
    theme, the fill nudged a few percent where Telegram's own pair falls short.
- [ ] `docs/print-tab-stock-v3-check.md` (Russian, the step 5 check doc's format):
  - Выкатка (below).
  - Checks, each in the light and the dark theme: список (круги, рамка у катушек в AMS, плашки «Слот N»,
    отметки, прокрутка чипов), сортировка (шторка, четыре порядка, выбор держится после закрытия вкладки),
    поиск и чип материала после перехода в «Принтер» и обратно, «+ Новая катушка» внизу не закрывает
    последнюю строку и поле поиска с клавиатурой, «Убранные», шапка карточки и плитки, каждая вкладка
    карточки, загрузка и ошибка карточки (выключенный сервис), шторка «Взвесить» с тарой и без, шторка
    «Катушка №N» (поля, линейка, поиск линейки внутри шторки, «Сохранить» оставляет карточку), «Убрать со
    склада» с вопросом, «Вернуть на склад», шторка «Новая катушка» и крупный номер, кнопка «Назад» Telegram
    закрывает сначала шторку, потом карточку.
  - Тема: синие кнопки во всей вкладке («Принтер», «Модели», «Склад», шторки подтверждения): в тёмной теме
    тёмный текст, в светлой белый на чуть более глубоком синем, всё читается.
  - Known: the «!» on orange in the light theme stays as before (follow-up).
- [ ] `docs/roadmap.md`: row S «planned», `plans/2026-12-04-print-tab-stock-v3.md` (done in this planning
  change), then on merge «done (PR #N, deployed)» with the check doc.
- [ ] **Commit** `docs(tab): stock v3 check list and changelog`

## Bundle estimate

| Piece | gzip |
|---|---|
| sort logic, header and data rows in `stock.js` | +0.5 KB |
| `SortSheet`, `WeighSheet`, `EditSheet`, card tabs and header | +1.6 KB |
| `accentPair` and contrast in `theme.js` | +0.3 KB |
| CSS for rows, header, bar, sort sheet | +0.6 KB |
| two icons | +0.2 KB |
| old card layout and stock CSS removed | −0.6 KB |
| **print.js** | **about +2.6 KB: about 47 KB (45.9 KiB) of 60** |

## Deploy notes (each step on the owner's word)

1. No service code changes: **no bambu-service restart** for this step. If a later rebase brings service
   changes along, restart only while the printer is idle (no print, no preparing).
2. bambu-mcp `dev` to `/srv/bambu/app` on workshop (backup first). The copy by tar does not delete files:
   any file this step deletes (none planned, the Task S4 split only adds files) is deleted by hand under
   `/srv/bambu/app/`, listed in the check doc if one appears during the work.
3. `/srv/bambu/app/multiclaude/install.sh` (installs the router and replaces the add-in's `relay-public/`).
4. `assistant relay deploy` only while the assistant is asleep: it uploads `print.js` and restarts the
   router.
5. Close and reopen the tab, then the check doc.

## PR split

One PR, `feat/tab-stock-v3` into `dev`, after #68 merges (rebased onto `dev`). Six commits as the tasks.
Task S1 (theme) touches every screen and could ship alone, but it is small, the owner checks the dark theme
on «Склад» anyway, and one deploy is one relay restart less. If #68 waits long, S1 can be cherry-picked into
its own PR from `dev`.

## Roadmap changes (this planning change)

- Row S: «planned», this plan.
- New row after it, «Скан ярлыка», idea: a photo of the spool's label goes to Claude vision, which reads
  brand, material, colour, weight, batch, date and the EAN. The EAN becomes a key to the KB line (one scan
  later fills the line). Telegram's built-in scanner reads QR only, so the photo path is the one that works.
- New row after it, «Цены», idea: shop links per KB line, a daily fetch on workshop that reads schema.org
  `Offer` / `product:price:amount` and needs per-site adapters only where those are missing, a price
  history, hints in the card («Сейчас от … ₴») and the list, optional Telegram alerts. The purchase price
  stays the basis of the print cost. The owner names the shops.

## Open questions

1. The «скоро» placeholders: leave them out (recommended) or show them as plain text?
2. «По номеру»: smallest first (planned) or newest first like the rest of the tab?
3. The light theme's primary buttons get a 6 % deeper blue to reach 4.5:1 with white text. Fine, or keep
   Telegram's exact blue and accept 4.13:1 in the light theme only?

## Self-review notes

- Owner decisions 1 to 8: list (L5, L8 to L12), sort (L10, sort table), card (C1 to C5, C20, C21), sheets
  (C6, C7, C13 to C17, N1), weigh sheet from both places (C6, C10), dark theme (Task S1), placeholders
  (recommendation and question 1).
- Nothing dropped: every string of `Stock`, `List`, `Card`, `Form`, `NewSpool`, `LinePicker`, `PrintAs`,
  `LineSummary`, `Weighings`, `Badges` is in a row. Dropped on purpose and named: the written «на складе»
  (L12), the swatch and thin bar (L11), «назад к списку» after a save (C16).
- New strings: «Сортировка», «Сначала в AMS», «По номеру», «По остатку», «По материалу», «Обзор», «Печать»,
  «Взвешивания» (already a section title), «Данные», «Изменить». All approved on the board.
- Reused, not duplicated: `Sheet`, `SubTabs`, `Chip`, `Button`, `Twice`, `Spool` with `spoolFill`,
  `.bt-pill`. `amsGroups` is not needed (the list is not grouped by unit), `inAms` reads `slots`.
- Names consistent across tasks: `sortSpools`, `pickSort`, `loadSort`, `saveSort`, `SORT_KEY`, `spoolDisc`,
  `placePills`, `inAms`, `headOf`, `dataRows`, `CARD_TABS`, `accentPair`, `contrast`.
