# Print tab, visual step: the v3 look (native-app feel) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Print tab looks and feels like a native printer app in the owner's own style (approved v3
mockups): soft cards, a header with the owner's logo beside the segments, a status card with a live 3D
stage of the running job, read-only telemetry chips and tiles, AMS slots as spool circles with a bottom
sheet per slot, and a large card for the next ready job.

**Architecture:** Three PRs. (1) Data: the printer state parser reads nozzle, bed, chamber, fans and
speed from the P2S report, the service snapshot passes them with the running job's id, and the router
serves the private logo from a file outside the repo through the authenticated files path. (2) Look:
design tokens derived from Telegram's `themeParams` in `theme.js`, then the shell header, the status
card, tiles, slots and jobs rebuilt on them, with a camera frame or an empty plate in the stage. (3)
Stage: the running job's toolpaths grown to the current layer with a moving nozzle marker, on the
existing `viewer.js` / `toolpath.js`, lazy and paused when not seen.

**Tech Stack:** Python 3.12 (uv, pytest), stdlib-only router, Preact + Vite, `node --test`, WebGL 1
(`relay-public/viewer.js`).

**Spec:** `docs/superpowers/specs/2026-12-01-print-tab-v2-design.md` (shell, safety, data on request)
plus the owner's decisions of 2026-12-02 recorded in the section "Owner decisions" below. Mockups (private,
outside the repo): `E:\Projects\_private\print-tab-mockups\V3Print.dc.html` (light and dark through its
`dark` prop), `V3Slots.dc.html`, `Confirm.dc.html`. Builds on step 4 (`plans/2026-12-02-print-tab-v2-step4-printer.md`,
PR #62).

## Owner decisions (fixed, 2026-12-02)

1. Look v3: soft cards (light shadows, larger radii), header = logo square 44 px left of the segments
   «Принтер / Модели / Склад» (the «Принтер: …» line goes), status card with a 3D stage on top, nozzle and
   bed chips over the stage, camera button on the stage, task row (thumbnail, big percent, bar, «Слой a/b»,
   time left), Пауза / Снимок / Стоп, read-only tiles 2×3 (Сопло, Стол, Камера, Обдув детали, Боковой
   вентилятор, Скорость), sub-tabs stay, «Слоты» as spool circles with a bottom sheet per slot (centred title,
   close button), jobs: the first ready job as a large card with a full-width picture, the rest as rows.
   Light and dark from Telegram's theme, accent from Telegram.
2. No live video: the stage shows the running job's toolpaths up to the current layer with a moving nozzle
   marker. Fallbacks: no toolpaths, the model. Nothing, the last camera frame. Light on a phone.
3. Read-only telemetry in the snapshot: nozzle temp and target, bed temp and target, chamber temp,
   part / aux / chamber fan percent, speed level.
4. Printer controls (light, fans, temperatures, speed) are not in this step: a backlog item.
5. The logo is private: never in git, never in `relay-public/`. A file on workshop outside the repo, served
   by the router through `api.file` like a camera frame, shown when present, nothing when absent.
6. Safety unchanged: starts, resumes, stops only through the service's own buttons. Router stdlib only,
   never imports `bambu_mcp`.

Bambu Handy screenshots are for feel only: no Bambu green, no Bambu icons or wording.

## Global Constraints

- Safety (as step 4): the tab starts, resumes or stops a print only by `confirm` presses on a `pending`
  entry's buttons, or by the `prepare` / `stop` / `pause` POSTs that make the service send them. This step
  adds no action that moves the printer. The only new router action is `logo` reading (no service call).
- Router `multiclaude/router/bambu/__init__.py`: stdlib only, never imports `bambu_mcp`.
- Owner-facing text Russian, no em dash, no semicolon. Every step 4 string stays word for word unless this
  plan names the change. Code, docs, commits English, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Bundle `relay-public/print.js` under 60 KB gzip (today 39 KB). Target for this step: at most 48 KB.
  `viewer.js` and `toolpath.js` stay out of it, loaded at runtime.
- `relay-public/print.js` committed, equal to a fresh `npm ci && npm run build` (CI checks).
- Every colour from a `--bt-*` variable (theme.js), every selector under `.bambu-tab`, touch targets 44 px.
  No web fonts: the host's font, sizes and weights from the tokens below.
- No image file, logo or `/_blob/` URL from the mockups in the repo. `relay-public/` holds code only.
- Branches from `dev`, PRs into `dev`, one `changes/<branch>.md` fragment per PR.

## Review Focus

1. A P2S delta report that carries only some telemetry keys (or only the packed `device.*` values): the
   tiles keep the last known values, never drop to «нет данных» between pushes. Test in Task 1.
2. A print started elsewhere (no job match) or a job whose toolpaths failed: the stage falls back (model,
   frame, empty plate) without an error text and without asking `toolpath`. Test in Task 11.
3. The phone: the stage never runs a timer or `requestAnimationFrame` while the tab is hidden, the stage is
   off screen, another segment or a detail is open, or the owner asked for reduced motion (marker still).
   Only one WebGL context at a time (the detail's viewer or the stage). Tests in Task 11.
4. The logo: an absent, oversized, non-image or unreadable file shows nothing and never fails a read or the
   state push. A replaced file shows after the next page open without a router restart. Tests in Task 3.
5. Dark theme without `section_bg_color` (older Telegram clients) and the light theme: derived tokens stay
   readable (hint on tile, accent on card, danger on danger-bg). Test of the derivation in Task 5, eyes in
   the owner check.

---

## Design tokens

All tokens are CSS variables set by `theme.js` on `.bambu-tab`, re-applied on `themeChanged`. Base ones come
from `Telegram.WebApp.themeParams`, derived ones are computed in JS (no `color-mix`, older WebViews lack it).
Fallbacks (no Telegram, `dev.html`) are the mockup palette for the current `colorScheme`.

### Colour

| Token | Source (themeParams, first present) | Derived as | Fallback light | Fallback dark |
|---|---|---|---|---|
| `--bt-bg` (page) | `secondary_bg_color` | | `#eef1f5` | `#0f1720` |
| `--bt-card` | `section_bg_color`, `bg_color` | | `#ffffff` | `#16202a` |
| `--bt-text` | `text_color` | | `#0e141b` | `#eef2f6` |
| `--bt-hint` | `subtitle_text_color`, `hint_color` | | `#55616e` | `#9aa8b6` |
| `--bt-accent` | `button_color`, `link_color` | | `#2481cc` | `#5eb0ef` |
| `--bt-accent-text` | `button_text_color` | | `#ffffff` | `#ffffff` |
| `--bt-accent-ink` (accent as text on a card) | `accent_text_color`, `link_color`, `button_color` | | `#2481cc` | `#5eb0ef` |
| `--bt-danger` | `destructive_text_color` | | `#c62828` | `#ff8f8f` |
| `--bt-field` | `bg_color` | | `#ffffff` | `#16202a` |
| `--bt-line` | `section_separator_color` | else `mix(card, text, 0.12)` | `#d6dce3` | `#243140` |
| `--bt-tile` | | `mix(card, text, 0.05)` | | |
| `--bt-track` | | `mix(card, text, 0.10)` | | |
| `--bt-plate` (3D bed, CSS empty plate) | | `mix(card, text, 0.14)` | | |
| `--bt-grid` | | `alpha(text, 0.05)` | | |
| `--bt-stage-in`, `--bt-stage-out` | | `mix(card, bg, 0.2)`, `mix(bg, text, 0.06)` | | |
| `--bt-chip` (over the stage) | | `alpha(card, 0.9)` light, `alpha(card, 0.8)` dark | | |
| `--bt-danger-bg` | | `mix(card, danger, 0.12)` | | |
| `--bt-warn`, `--bt-warn-bg` | fixed `#d9822b`, `mix(card, #d9822b, 0.14)` | | | |
| `--bt-shadow` | | light `0 1px 3px rgba(16,24,40,.07)`, dark `0 0 0 1px rgba(255,255,255,.05)` | | |
| `--bt-sheet-shadow` | | `0 -8px 30px rgba(14,20,27,.18)` both | | |
| `--bt-scrim` | | `rgba(14,20,27,.36)` light, `rgba(0,0,0,.5)` dark | | |

`mix(a, b, t)` is linear sRGB mixing of two `#rrggbb` (t = share of b), `alpha(hex, a)` gives `rgba(...)`.
A themeParams value that is not `#rrggbb` (or `#rgb`) is ignored for derivation: the fallback base is mixed
instead. The stage background is `radial-gradient(120% 90% at 50% 20%, var(--bt-stage-in) 0%, var(--bt-stage-out) 75%)`.
`--bt-warn` stays one orange in both themes (the «!» and «мало» marks), never a brand colour.

### Shape, space, type

| Token | Value | Used by |
|---|---|---|
| `--bt-r-xl` | 24px | status card, slots card, stage-less big cards |
| `--bt-r-lg` | 22px | job cards |
| `--bt-r-md` | 18px | tiles, spool buttons, info boxes in sheets (16px there) |
| `--bt-r-sm` | 14px | buttons, segments track, logo square, thumbnails |
| `--bt-r-xs` | 11px | the chosen segment inside the track |
| `--bt-r-sheet` | 28px | bottom sheets (top corners) |
| pill | 999px | chips, bars, badges |
| page padding | 12px top, 16px sides, 32px bottom room (plus the confirm sheet room of step 4) | shell |
| block gap | 14px | between header, cards, sub-tabs |
| card padding | 14px 16px (task row), 12px 14px (tile), 14px (slots card) | |
| grid gaps | 10px tiles, 8px buttons and spools | |
| button | height 48px (52px in the confirm sheet), weight 600, 15px | `.bt-button` |
| type | 24/700 big percent, 20/600 tile value, 20/700 confirm title, 17/600 sheet name, 16/600 card title, 15/600 sub-tab and button, 14 segment (600 on, 500 off), 13 hint, 12 small, 11 chip unit, 10/700 slot badge | |

## Per screen

### Shell (header, segments, outage)

- `<header class="bt-header">`: the logo square (44 × 44, `--bt-card`, `--bt-r-sm`, `--bt-shadow`, image
  `object-fit: contain` inside 30 × 37) then the segments, one row. No logo in the state: the segments take
  the whole row, nothing in its place.
- Segments: a track (`--bt-track`, padding 4, gap 4, `--bt-r-sm`), the chosen one a raised card
  (`--bt-card`, `--bt-shadow`, `--bt-r-xs`, 600). Height 38 inside a 46 row (touch target counted on the
  track). The accent no longer fills the chosen segment.
- The «Принтер: <state>» line is gone (`status.js` `headerLine` deleted). The outage line (`state.down`)
  becomes one shell-level banner under the header on every segment and over the detail. «Принтер»'s and
  the detail's own outage banners are removed (one place).
- The logo is decorative: `alt=""`, `aria-hidden`.

### «Принтер»: status card

From top to bottom inside one card (`--bt-r-xl`, overflow hidden):

1. Stage, 220 px high, stage background. Content by the stage's mode (3D in PR 3, frame or empty plate in
   PR 2): see "The 3D stage". Over it: nozzle chip top left («<icon> 220 /220°C»), bed chip bottom right
   (same), camera button top right (44 × 44, `--bt-chip`, `aria-label="Снимок с камеры"`). Chips show only
   with a value. While down: chips dimmed, camera button disabled.
2. Task row (padding 14 16): thumbnail 56 (the running job's plate thumbnail when known, else a placeholder
   tile), then a column: the detail line («<job> · стол N», hint 14), a baseline row with the big percent
   (24/700, «%» 13/500) left and the time left right («ещё 1 ч 12 мин», `--bt-accent-ink` 13/600), the bar
   (6 px, `--bt-track`, fill `--bt-accent`), and «Слой a/b · до ЧЧ:ММ» (12, hint).
   States without progress: the big text is the state word (H1 of step 4: «Свободен», «На паузе», «Ошибка
   принтера», …) at 20/700 in the tone colour (error `--bt-danger`, pause `--bt-warn`, rest `--bt-text`), the
   second line is step 4's `line`, the codes small under it. No bar without a percent.
3. Actions row (padding 0 16 16, gap 8): grid `1fr 1fr 64px`. First the primary (Пауза, Продолжить or
   «Печатать <name>»), then «Снимок» (tile button), then Стоп as a 64 px icon button (`--bt-danger-bg`,
   `--bt-danger`, `aria-label="Стоп"`). A missing button gives its column to the rest (step 4's equal grid
   for 1 or 2 buttons). Behaviour, waits and toasts exactly as step 4 (H4, H5).
4. Camera: the stage's camera button flips the stage to the last frame (`v.camera`) and back. «Снимок» asks
   a new frame (`camera`, as today) and flips the stage to it. The tap-to-refresh on the frame itself stays
   (step 4 H2) while the frame is shown.

### «Принтер»: which sub-tab shows what (owner, 2026-12-02)

The full status card (stage, chips, task row, actions) and the tiles show only on «Задания». «Слоты» and
«История» get a compact status strip instead (as `V3Slots.dc.html`): one card (`--bt-r-lg`, padding 12 16),
a row with the state word or «Печатает · <job>» (15/600) left and «42% · ещё 1 ч 12 мин»
(`--bt-accent-ink`, 13/600) right (each part only when known), and the 6 px bar under it when there is a
percent. While a confirmation or the outage banner is up the strip stays as it is. The strip has no
buttons: Пауза, Стоп and the rest live on «Задания». So the stage (and its WebGL context) exists only while
«Задания» is open.

### «Принтер»: tiles

A 2 × 3 grid (gap 10) under the status card, always shown once the snapshot came (also while idle, while
down with the last values dimmed):

| Tile | Value | Unit | From `status.telemetry` |
|---|---|---|---|
| Сопло | nozzle, rounded | «/T°C» (target), «°C» when target is 0 or missing | `nozzle`, `nozzle_target` |
| Стол | bed | as above | `bed`, `bed_target` |
| Камера | chamber | «°C» | `chamber` |
| Обдув детали | part fan | «%» | `fan_part` |
| Боковой вентилятор | aux fan | «%» | `fan_aux` |
| Скорость | «Тихий», «Стандарт», «Спорт», «Турбо» (level 1 to 4) | «N%» | `speed_level`, `speed_percent` |

A missing value shows «нет данных» in hint at 13 px (never `null`, never a dash). The chamber fan
(`fan_chamber`) is in the snapshot but not in a tile (the owner's list has six): it waits for the controls
step (backlog). Tiles are not buttons in this step.

### «Принтер»: sub-tabs

As step 4 (`SubTabs`, underline row), restyled: 44 px, 15 px, chosen 600 with a 2 px `--bt-accent` underline,
the rest hint 500, the row's bottom line `--bt-line`, count 12 px hint, «!» `--bt-warn` 700.

### «Слоты»

- One card per AMS unit (`--bt-r-xl`, padding 14): head «AMS N» (16/600) and the dryer's word right (12,
  hint, from step 4's `dryView` word, e.g. «не сушит»). Slots are grouped by unit from the slot numbers
  (1 to 4 unit 1, 5 to 8 unit 2, …).
- A grid of 4 spool buttons (gap 8). Each: `--bt-tile`, `--bt-r-md`, padding 12 4 10, a 56 px SVG spool:
  the full disc in the spool colour at 0.25 opacity, the remaining disc on top with radius
  `9 + 17 × fill` (fill = remaining_g / net_g, 0..1, clamped), a 1.5 px rim `alpha(text, 0.10)`, the hub
  (r 9 `--bt-card`, r 4 `--bt-line`). Under it the material (13/600) and «640 г» (12 hint). No colour (empty,
  `present` false): a dashed rim circle, «пусто». «!» badge top right (18 px circle `--bt-warn`) for step 4's
  `alert`, «ПЕЧАТЬ» badge top left (10/700 on `--bt-accent`) for `inUse`, «❓» before the material when the
  slot asks. `aria-pressed` while its sheet is open. Fill unknown (no `net_g`): the remaining disc is full.
- External holder: a row inside the last unit's card (no AMS: its own card) with a 28 px dashed spool,
  «Внешняя катушка», material and grams or «пусто» right. A tap opens its sheet like a slot.
- Under the units: the drying cards as today (`Dry.jsx`), restyled as cards with an icon (`--bt-warn`
  drop outline) and the word / line / note, their actions unchanged.
- A tap on a spool opens the **slot sheet** (bottom sheet, `--bt-r-sheet` top corners, scrim, handle 40 × 5,
  padding 10 20 28 plus the safe area): a 3-column head (empty, centred title «Слот N» or «Внешняя катушка»
  16/600, close button 44 × 44 `aria-label="Закрыть"`), the spool row (56 px circle, «№7 PETG синий» 17/600,
  «<brand> <material> · 210 из 1000 г» 13 hint, badge pills: «мало» on `--bt-warn-bg`, others on
  `--bt-tile`), a remaining bar in the spool colour, then up to two info boxes (Сопло «230–250°C» and
  «Последняя сушка» «24.11», from the `spool` view, a box without a value left out), then step 4's
  SlotPanel content without the line it now shows in the head: question, note, tip, actions (two per row,
  first primary), the picker inline in the sheet. The sheet's `view spool` is asked once per opening, the
  head draws from the slot until it answers, an error leaves the boxes out silently.
- The sheet closes on the close button, a tap on the scrim, Telegram's back button, a sub-tab or segment
  change, and when its slot leaves the state. A put or an emptying keeps it open with the new state.
- Step 4 rows S1 to S6 hold, only their place moves into the sheet.

### «Задания»

- The first ready job (`status === "sliced"`, in snapshot order) is a large card (`--bt-r-lg`): a 150 px
  picture strip on the stage background with its first plate's thumbnail centred (`object-fit: contain`),
  placeholder plate while it loads, then a row: name (16/600), «Готово к печати · 2 ч 05 мин · 64 г ·
  38,40 ₴» (13 hint, step 4's `jobNumbers`), the reason line (`--bt-warn`, 12) and the «Печать» button
  (disabled with the block, tile colours when disabled). A tap on the picture or the name opens the detail.
- Every other job is a row card (`--bt-r-lg`, padding 12): thumbnail 64 (or a cube icon tile), name
  (15/600), «<status> · №id» (13 hint), numbers line when present, then a compact «Печать» (other ready
  jobs) or a chevron «›» (the rest). The whole row opens the detail, the button keeps its own tap.
- The section heads «Готово к печати» / «В работе» go (ready jobs first, as today). Empty state as step 4 J1.

### Confirm sheet (start and stop)

Restyled after `Confirm.dc.html`, behaviour and texts of step 4 C1 to C5 unchanged: handle, a head with the
64 px plate thumbnail (or placeholder) and the title 20/700 with «стол N · 2 ч 05 мин · cost» under it, the
bed frame 170 px (`--bt-r-md`) with its age as a chip over it («Стол пуст? Снимок 12 с назад» replaces
«снимок 12 с назад» as the chip text), checklist rows with 1 px `--bt-line` separators (slot row with a
28 px spool dot, «нужно X г из Y г» in `--bt-warn` when short, plate row with a plate icon), the buttons in a
2-column grid, height 52, the first (the service's index 0) primary on the right as in the mockup, and a
new footer line «Кнопки те же, что в Telegram. Старт только по нажатию.» (12, hint, centred). Without facts
(a stop): the service's text as today in the same sheet frame.

### «Склад», detail, capabilities

No layout change. They take the tokens (cards, radii, shadows, buttons, sheets, fields, segments) through
the shared classes. The detail's viewer box gets the stage background. The legacy «Модели» grid keeps its
own CSS until step 5 (it ports that grid): accepted mismatch, listed in the check doc.

## Data changes

### Printer state (`src/bambu_mcp/printer/state.py`)

New `PrinterState` fields, all `= None` by default, kept across reports that lack them (`apply` merges):
`nozzle_temp: float | None`, `nozzle_target: float | None`, `bed_target: float | None`,
`chamber_temp: float | None`, `fan_part: int | None`, `fan_aux: int | None`, `fan_chamber: int | None`,
`speed_level: int | None`, `speed_percent: int | None`. `bed_temp` exists.

Field names, read from the recorded P2S reports in `tests/fixtures/p2s/*.json` (firmware 01.03.00.00):

| Field | Primary key in `print` | Fallback | Seen in fixtures |
|---|---|---|---|
| nozzle_temp, nozzle_target | `nozzle_temper`, `nozzle_target_temper` (floats) | `device.extruder.info[id 0].temp`: packed, low 16 bits current, high 16 bits target (`16711935` = 255 / 255, `9175180` = 140 / 140) | running_mid 255.0 / 255.0, running_layer0 140 / 140 |
| bed_temp, bed_target | `bed_temper`, `bed_target_temper` | `device.bed.info.temp` packed the same way (`4587590` = 70 / 70) | 70 / 70 |
| chamber_temp | `device.ctc.info.temp` | `info.temp` (top-level `info` dict of a push) | 39, 41, 25 |
| fan_part | `cooling_fan_speed` (string 0..15) | `device.airduct.parts[id 16].state` (percent) | "13" and airduct 90 |
| fan_aux | `big_fan1_speed` (string 0..15) | `device.airduct.parts[id 32].state` | "7" and airduct 50 |
| fan_chamber | `big_fan2_speed` (string 0..15) | none | "7" |
| speed_level, speed_percent | `spd_lvl` (1..4), `spd_mag` (percent) | none | 2, 100 |

Rules: a 0..15 fan value becomes `round(v / 15 * 10) * 10` percent (13 → 90, 7 → 50, matching the airduct
percents in the same report). A temperature outside -20..500 or non-finite is ignored (the packed fallback
is used only when the plain key is absent from that report). A target of 0 is kept (0 means "off").
`spd_lvl` outside 1..4 and `spd_mag` outside 1..300 are ignored. Only `push_status` reports count (as today).

Needs a live check on the printer (into the check doc and the backlog until done):

- L1. `device.ctc.info.temp` (and the top-level `info.temp`) is the chamber air temperature the printer's
  screen shows.
- L2. `big_fan1_speed` is the aux (side) fan and `big_fan2_speed` the chamber (exhaust) fan on the P2S,
  and airduct part 32 is the aux fan. Check against the screen's fan page while printing.
- L3. The percent rounding matches the screen (90 % for 13).
- L4. Whether the P2S sends delta reports that carry `device.*` but not the plain keys (then the packed
  fallback matters), and that the packed layout holds while heating (current below target).
- L5. `spd_mag` for levels 1, 3, 4 on the P2S (expected 50, 124, 166) and the screen's names for them.
- L6. `layer_num` against the toolpath layer `number` at a few points of a print (the stage's layer).

### Snapshot (`src/bambu_mcp/app_api.py`)

- `status.telemetry`: `{"nozzle", "nozzle_target", "bed", "bed_target", "chamber", "fan_part", "fan_aux",
  "fan_chamber", "speed_level", "speed_percent"}`, numbers or `null`, from `_telemetry(state) -> dict[str, Any]`.
  Temperatures rounded to whole degrees. Added in `_status_extras`, tab only (the MCP `_status` shape stays).
- `status.job_id: int | None` and `status.job_plate: int | None`: the open print row (`store.open_prints()`)
  whose `identity` equals `identity(state)`, its `job_id` and `plate`. None for a print started elsewhere or
  no open print. `_status_extras(status, state, service, store)` gains the `store` parameter.
- `jobs[].toolpath_kb: int | None`: the toolpath file's size in KB when `toolpath` is set (the stage decides
  to load it from this, see budget).
- `slots[].spool.net_g: int`: the spool's net grams (the circle's fill).
- Size: about 300 bytes more. `SNAPSHOT_MAX` unchanged, `_cut` unchanged.

### Router (`multiclaude/router/bambu/__init__.py`)

- Telemetry, `job_id`, `toolpath_kb`, `net_g` pass through `client.tab_state` untouched: no code change, a
  test pins that `status.telemetry` survives the history/jobs cut.
- The logo, see "Logo delivery".

## The 3D stage

### Modes

`stageMode(v) -> {kind, jobId, plate, modelId}`, pure, in `src/printer/stage.js`:

| Printer | Job known (`status.job_id` in `v.jobs`) | Kind |
|---|---|---|
| RUNNING, PAUSE, PREPARE | toolpaths (`toolpath` set, `toolpath_kb <= 2048`, plate in the file) | `paths` |
| same | toolpaths too big | `model` (growing) plus a chip «Траектории N МБ» that loads them on tap |
| same | no toolpaths, `model_id` set | `model` (growing: cut at the print's height) |
| same | no job, or neither | `frame` (the last camera frame), else `empty` |
| IDLE, FINISH, FAILED, UNKNOWN, down | any | `frame` when the frame is under 10 min old, else `empty` |

`empty` is CSS only: the plate (`--bt-plate` with a 20 px `--bt-grid`) in the mockup's perspective, no
WebGL. WebGL refused, the context lost or a load error: the stage drops to `frame` / `empty` quietly (the
detail keeps its own error texts). The camera button's flip overrides the mode until flipped back or the
mode changes.

### Drawing

- `paths`: the job's plate (`status.job_plate`, else `status.plate`, else the job's first plate) from the
  toolpath file, `toolpath.lines(plate, {upTo, ghost: true, hidden: STAGE_HIDDEN})` with
  `STAGE_HIDDEN = new Set(["sparse_infill", "internal_solid_infill"])` (walls, surfaces and supports only:
  fewer lines, a clearer shape). The layers above show as the existing ghost (the mockup's dashed slabs).
- `upTo = layerIndex(plate.layers, status.layer)`: the last index whose `number <= layer`, 0 for PREPARE or
  a missing layer, the top for FINISH. Rebuilt only when the index changes, at most once per 5 s (the last
  value wins).
- Nozzle marker: a small cross plus a 10 mm vertical stem in `--bt-accent` (passed as RGB) at a point that
  travels along the current layer's `outer_wall` segments (`markerPath(plate, index)`, a polyline with
  cumulative lengths), at 40 mm/s of path, wrapping. Illustrative: the printer does not report XY, the
  check doc says so. PAUSE, reduced motion or the budget's 0 fps: the marker sits still at the layer's
  first wall point. No outer wall on that layer: any segment of the layer, none at all: no marker.
- Marker only in `paths`: `model` has no layer path to walk.
- `model` (owner, 2026-12-02: a growing model, not a static one): `viewer.mount` with the job model
  (`model_id`, the existing `model` request) and no lines, cut at the print's height with
  `handle.setClip(z, rgb)`. `z = clipZ(running, state, bounds)`: `bounds` is the model's own box
  (`viewer.boundsOf`), `z = z0 + clamp(layer / total, 0, 1) × (z1 − z0)`, `z0` for PREPARE, `z1` for FINISH,
  null (no cut) when the layer or the total is missing. Same 5 s throttle as the line rebuild. Above the cut
  the same mesh draws again as a ghost: alpha 0.3, its colour mixed half toward `--bt-text` (darker on the
  light bed, lighter on the dark one: `--bt-plate` vanished on the light bed in the dev check). No parsing,
  no extra request. The cut leaves the top open (the model reads hollow), accepted.
- Pose: fixed (`yaw -36°`, `pitch 32°`, fitted to the bed), no opening spin, inline gestures as the detail
  (turn sideways, the page scrolls vertically), double tap resets. No hint text on the stage.

### `viewer.js` additions (public, hand-written)

`mount(canvas, model, opts)` gains `maxDpr` (default `Infinity`: the detail unchanged), `pose: {yaw, pitch}`
(default the current reset pose), and the handle gains `setMarker(point: [x, y, z] | null, rgb: [r, g, b])`
(6 line vertices, drawn unlit after the lines with the depth test off, so the walls never hide it, one
`redraw()`) and `setClip(z: number | null, rgb = [0.6, 0.6, 0.62])`: the shader gets `varying float vz`,
`uniform vec2 clip` (fragments outside the band are discarded, `[-1e4, 1e4]` is open: mediump holds about
2^14) and `uniform vec4 tint` (a colour mixed in). With a cut the triangles draw twice: below `z` solid, above
`z` as the ghost (blend on, depth writes off). `null` or a non-finite `z` restores the one full draw. The
detail never calls it, so it is unchanged.

### Controller

`createStage({request, file, changed, makeCanvas, hooks, asked, now, clock, timers, reducedMotion, colors})` in
`src/printer/stage.js` (same injection pattern as `createViewer` in `src/detail/opened.js`):
`update(v)` (mode, layer, files), `setVisible(on: boolean)`, `loadBigPaths()`,
`get() -> {threeD, canvas, bigMb, error}`, `destroy()`. As built: the camera flip lives in the page state
(`"printer.stageFrame"`), not in the controller, and `displayKind(v, now, flipped, threeD)` picks what shows,
so flipping never destroys the 3D handle. What the stage asked the router stays in the page
(`"printer.stageAsked"`), so a remount after «Слоты» asks nothing again. The toolpath file goes through a one-entry
parse cache shared with the detail, `src/detail/pathsFile.js`:
`loadPathsFile(key, url | () => Promise<url>, hooks) -> Promise<{tp, read}>` (the same key twice parses once, a new
key drops the old one, a failed load is not kept), so opening the running job's detail after the stage does
not fetch or parse again. The url may be a function: asked only on a miss.

### Performance budget (phone)

| Item | Budget | How |
|---|---|---|
| Load | `viewer.js` (about 7 KB gzip) and `toolpath.js` (about 2.5 KB) only when the stage is on screen in `paths` / `model` | dynamic import on the first visible frame |
| Data | the toolpath file once per job per page life, auto only up to 2048 KB (`toolpath_kb`), bigger on tap | `toolpath` request once, parse cache |
| Memory | at most about 25 MB JS heap for the largest allowed file (4 MB file, line buffers without infill), typically under 5 MB | `STAGE_HIDDEN`, one context |
| GPU | canvas pixels capped at DPR 2 (about 716 × 440) | `maxDpr: 2` |
| CPU idle | 0: no timer and no rAF while the marker is still | viewer draws on demand |
| CPU marker | 15 fps when drawn segments up to 150 000, 5 fps up to 400 000, still above | `stageFps(segments) -> 15 \| 5 \| 0` |
| Rebuild | one `lines()` per layer change, at most every 5 s | throttle in the controller |
| Paused | hidden document (`visibilitychange`), Telegram `deactivated`, stage under 10 % visible (`IntersectionObserver`), another segment, a detail, or the «Слоты» / «История» sub-tab open (unmount destroys) | `setVisible(false)` stops the marker timer |
| Contexts | one WebGL context: the stage is destroyed before the detail's viewer mounts (the Printer page unmounts when a detail opens) | shell renders one of them |

## Logo delivery

- File: `~/.config/bambu/tab-logo.png` on workshop, in the home of the user the multiclaude router runs as
  (the folder that already holds `miniapp.json`). PNG, JPEG or WebP by its first bytes, the name stays
  `.png`. At most 200 KB, square, 176 × 176 px recommended (44 px at DPR 4). Never in the repo, never in
  `relay-public/`.
- Router: `LOGO = client.CONFIG.parent / "tab-logo.png"`, `LOGO_MAX = 200 * 1024`,
  `_logo_type(head: bytes) -> str | None` (`image/png`, `image/jpeg`, `image/webp` or None). In `_read` after a
  good snapshot, `_ensure_logo(user, person)`: when the file's `(mtime, size)` differs from the last put, or
  the put is older than `THUMB_STALE_S`, it reads the file (only when it exists, is a regular file, fits
  `LOGO_MAX` and sniffs as an image), puts it with `put_file(user, ADDON, path, type)` and keeps
  `person.logo = {"key", "at", "stamp"}`. A missing or bad file clears `person.logo` and logs once per stamp.
  `_state` adds `"logo": {"key", "at"}` only when set. The logo never enters `person.files` (its 10 slots are
  for pictures that change), so it is never pushed out.
- Tab: `picturesOf` returns `logo`, `namedKeys` includes its key (never released while named), the header
  draws it through the pictures store, nothing until ready, nothing on `expired` / `failed`.
- Install (owner, written in the check doc and in `multiclaude/addon/README.md`): copy the file to workshop
  (`scp logo.png workshop:~/.config/bambu/tab-logo.png`, then `chmod 600`), close and reopen the tab. No
  restart. To remove: delete the file, reopen.
- Guards: `.gitignore` gets `tab-logo.*`, and `tests/tab/bundle.test.mjs` checks `relay-public/` holds only
  `.js` files.

## PRs

| PR | Branch | Tasks | Deploy |
|---|---|---|---|
| 1 | `feat/tab-visual-data` | 1 to 4 | service restart only while the printer is idle (state, snapshot), router restart through `assistant relay deploy` |
| 2 | `feat/tab-visual-look` | 5 to 9 | `install.sh`, `assistant relay deploy` (tab files) |
| 3 | `feat/tab-visual-stage` | 10 to 12 | same as 2 |
| 4 | `feat/tab-visual-foreign` | 13 | service restart while the printer is idle, `install.sh`, `assistant relay deploy` |

PR 2 can start beside PR 1 (it reads the new fields defensively and shows «нет данных» without them), but
merges after it. PR 3 after PR 2 (it fills PR 2's stage container). Every PR adds its own `changes/` fragment.

---

### Task 1: telemetry in the printer state (PR 1)

**Files:**
- Modify: `src/bambu_mcp/printer/state.py`
- Test: `tests/printer/test_state.py`

**Interfaces:**
- Produces: the nine `PrinterState` fields above. Helpers `_fan_percent(raw: Any) -> int | None`,
  `_packed(raw: Any) -> tuple[float | None, float | None]`, `_temp(value: Any) -> float | None`.

- [ ] **Step 1: Failing tests**

```python
def test_telemetry_from_a_running_report():  # tests/fixtures/p2s/running_mid.json
    s = apply(PrinterState.empty(), load("running_mid"))
    assert (s.nozzle_temp, s.nozzle_target, s.bed_temp, s.bed_target) == (255.0, 255.0, 70.0, 70.0)
    assert s.chamber_temp == 39.0
    assert (s.fan_part, s.fan_aux, s.fan_chamber) == (90, 50, 50)
    assert (s.speed_level, s.speed_percent) == (2, 100)

def test_packed_device_temps_when_plain_keys_are_absent():
    report = {"print": {"device": {"extruder": {"info": [{"id": 0, "temp": 9175180}]}, "bed": {"info": {"temp": 4587590}}}}}
    s = apply(PrinterState.empty(), report)
    assert (s.nozzle_temp, s.nozzle_target, s.bed_temp, s.bed_target) == (140.0, 140.0, 70.0, 70.0)

def test_a_delta_without_telemetry_keeps_the_last_values():
    s = apply(apply(PrinterState.empty(), load("running_mid")), {"print": {"mc_percent": 50}})
    assert (s.nozzle_temp, s.fan_part, s.speed_level) == (255.0, 90, 2)

def test_garbage_telemetry_is_ignored():
    report = {"print": {"nozzle_temper": "hot", "bed_temper": 9999, "cooling_fan_speed": "x", "spd_lvl": 9, "spd_mag": True}}
    s = apply(PrinterState.empty(), report)
    assert (s.nozzle_temp, s.bed_temp, s.fan_part, s.speed_level, s.speed_percent) == (None, None, None, None, None)

def test_idle_and_finish_targets_are_zero_not_none():  # pushall_idle, finish
    assert apply(PrinterState.empty(), load("finish")).nozzle_target == 0.0
```

- [ ] **Step 2: Run** `uv run pytest tests/printer/test_state.py -q`. Expected: FAIL (no attribute).
- [ ] **Step 3: Implement** the fields and the parsing in `apply` per the field table and rules.
- [ ] **Step 4: Run** the same and the full `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(state): read nozzle, bed, chamber, fans and speed from the P2S report`

### Task 2: snapshot fields (PR 1)

**Files:**
- Modify: `src/bambu_mcp/app_api.py` (`_status_extras`, `_telemetry`, `_job`, `_slot`, `build_snapshot`)
- Test: `tests/test_app_api.py`

**Interfaces:**
- Consumes: Task 1 fields, `store.open_prints()`, `identity(state)`.
- Produces: `status.telemetry`, `status.job_id`, `status.job_plate`, `jobs[].toolpath_kb`, `slots[].spool.net_g`
  (names as in "Snapshot" above; Tasks 6, 7, 11 read them).

- [ ] **Step 1: Failing tests**: `status.telemetry` equals `{"nozzle": 255, "nozzle_target": 255, "bed": 70,
  "bed_target": 70, "chamber": 39, "fan_part": 90, "fan_aux": 50, "fan_chamber": 50, "speed_level": 2,
  "speed_percent": 100}` for a state from `running_mid`, all ten keys `None` for `PrinterState.empty()`;
  `status.job_id == 7` and `job_plate == 2` with an open print row for job 7 plate 2 of the same identity,
  `None` with a row of another identity and with none; `toolpath_kb` is `ceil(size / 1024)` of a written
  toolpath file and `None` without one; `net_g == 1000` for a mapped spool; the MCP `printer_status` output
  has no `telemetry` key.
- [ ] **Step 2-4: Run FAIL, implement, run PASS** (`uv run pytest tests/test_app_api.py -q`, then all).
- [ ] **Step 5: Commit** `feat(app-api): telemetry, the running job and spool net weight in the tab snapshot`

### Task 3: router serves the private logo (PR 1)

**Files:**
- Modify: `multiclaude/router/bambu/__init__.py`, `.gitignore`, `multiclaude/addon/README.md` (install lines)
- Test: `tests/router/test_hooks.py` (or a new `tests/router/test_logo.py` using `tests/router/conftest.py`)

**Interfaces:**
- Produces: `state["logo"] = {"key": str, "at": float}` when the file is good, absent otherwise. Constants
  `LOGO`, `LOGO_MAX`. `_logo_type(head: bytes) -> str | None`, `_ensure_logo(user, person) -> None`.

- [ ] **Step 1: Failing tests** (LOGO pointed at a tmp path by monkeypatch, fake `put_file` counting calls):
  a PNG file → one `put_file` with `image/png`, the state has `logo.key`, a second read puts nothing; the file
  rewritten (new mtime or size) → put again at the next read; absent → no `logo` key, no put, the read and the
  state push succeed; 200 KB + 1 byte → no logo; a text file named `.png` → no logo; `put_file` returning None
  or raising → no logo, the read still succeeds; the logo never appears in `state["files"]`; ten new camera
  frames leave `state["logo"]` in place; `_logo_type` for PNG, JPEG, WebP heads and for `b"<svg"` (None).
- [ ] **Step 2-4: Run FAIL, implement, run PASS** (`uv run pytest tests/router -q`). The router module still
  imports nothing from `bambu_mcp` (the existing import test).
- [ ] **Step 5: Commit** `feat(router): the tab's logo from a private file outside the repo`

### Task 4: PR 1 docs

- [ ] `changes/feat-tab-visual-data.md`: Added: read-only telemetry in the tab snapshot (nozzle, bed, chamber,
  fans, speed), the running job's id and plate, `toolpath_kb`, spool `net_g`, the router's private logo.
  Deploy line: service restart and `assistant relay deploy`.
- [ ] `docs/backlog.md`: an owner-check item for L1 to L6 (live telemetry fields) under a new heading
  "Print tab visual (PR …)".
- [ ] **Commit** `docs: tab visual data changelog and live checks`

### Task 5: tokens, shell header, segments, outage banner (PR 2)

**Files:**
- Modify: `multiclaude/addon/tab/src/theme.js`, `src/styles.css`, `src/shell.jsx`, `src/ui/Segments.jsx`,
  `src/ui/Sheet.jsx` (handle, centred title, close button, safe area, back button), `src/pictures.js`
  (`logo`), `src/printer/Printer.jsx` and `src/detail/Detail.jsx` (own outage banner removed)
- Delete: `src/status.js` and its tests
- Test: `tests/tab/shell.test.mjs`

**Interfaces:**
- Produces: `themeVars(params, scheme: "light" | "dark") -> {[name]: string}` with every token of the colour
  table; `mix(a: string, b: string, t: number) -> string`; `alpha(hex: string, a: number) -> string`;
  `picturesOf(files, logo?)` returns `{..., logo: {key, at} | null}` (`printerView` passes `state.logo`);
  `Sheet({open, title, onClose, children})` unchanged props, new look; the classes `.bt-card` (r-xl, shadow),
  `.bt-tile`, `.bt-button` (48 px, r-sm), `.bt-chip-over` (stage chip), `.bt-banner`.

- [ ] **Step 1: Failing tests**: `themeVars({}, "light")["--bt-bg"] === "#eef1f5"` and `"dark"` gives
  `"#0f1720"`; with `{section_bg_color: "#ffffff", text_color: "#000000"}` `--bt-tile === "#f2f2f2"` (5 %)
  and `--bt-track === "#e6e6e6"`; `mix("#000000", "#ffffff", 0.5) === "#808080"`; a non-hex param
  (`"rgb(1,2,3)"`) falls back to the scheme's base; `--bt-shadow` differs per scheme; `--bt-accent-ink`
  prefers `accent_text_color`; `picturesOf([], {key: "k", at: 1}).logo.key === "k"` and `namedKeys` holds
  `"k"`; the shell renders no `bt-state` element.
- [ ] **Step 2-4: Run FAIL, implement, run PASS** (`node --test "tests/tab/*.test.mjs"`), `npm run build`,
  `dev.html` in both schemes with and without a logo key.
- [ ] **Step 5: Commit** `feat(tab): v3 tokens from Telegram's theme, header with the logo, segments`

### Task 6: status card and tiles (PR 2)

**Files:**
- Modify: `src/printer/printer.js` (view additions), `src/printer/Hero.jsx` (new layout), `src/styles.css`
- Modify: `src/printer/Printer.jsx` (full card and tiles on «Задания» only, the strip on «Слоты» and «История»)
- Create: `src/printer/Tiles.jsx`, `src/printer/StatusStrip.jsx`, `src/printer/StageBox.jsx` (PR 2: frame /
  empty plate / flip, the container PR 3 fills)
- Test: `tests/tab/printer.test.mjs`

**Interfaces:**
- Consumes: `status.telemetry`, `status.job_id`, `status.job_plate`.
- Produces: in `printerView(state, now)`: `tiles: [{label, value: string | null, unit}]` (6, table order),
  `chips: {nozzle: {value, unit} | null, bed: {value, unit} | null}`, `task: {thumb: {key, at} | null,
  title, percent: number | null, left: string | null, layer: string | null, word, tone, line, codes}`,
  `running: {jobId: number | null, plate: number | null}`; `tilesOf(t: object | null) -> Tile[]`,
  `speedName(level) -> string | null` («Тихий», «Стандарт», «Спорт», «Турбо»), `strip: {title, right: string |
  null, percent: number | null}`, `stripOf(view) -> Strip`.

- [ ] **Step 1: Failing tests**: `strip.title === "Печатает · bracket"` and `strip.right === "42% · ещё 1 ч
  12 мин"` while running, `"Свободен"` and `right: null` while idle, `"Нет связи с сервисом принтера"` while
  down; tiles for the `running_mid` telemetry read `["255", "/255°C"]`,
  `["70", "/70°C"]`, `["39", "°C"]`, `["90", "%"]`, `["50", "%"]`, `["Стандарт", "100%"]`; a target of 0
  gives unit `"°C"`; a missing telemetry gives six tiles with `value: null`; `task.layer === "Слой 50/120 ·
  до 19:34"` for layer 50 of 120 and 72 min left at a fixed `now`; `task.left === "ещё 1 ч 12 мин"`;
  `task.thumb` is the thumbs entry `plate:7:2` when `job_id` 7 and `job_plate` 2, null otherwise; IDLE gives
  `percent: null, word: "Свободен"`; every step 4 hero case still passes (word, line, codes, actions); no
  field renders `"null"` (`JSON.stringify(view)` checked for the words `null` and `undefined` in strings).
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, build, `dev.html` running / paused / idle / error / down.
- [ ] **Step 5: Commit** `feat(tab): v3 status card with the stage box, chips and telemetry tiles`

### Task 7: slots as spool circles with the slot sheet (PR 2)

**Files:**
- Modify: `src/printer/slots.js`, `src/printer/Slots.jsx` (grid and sheet), `src/printer/Dry.jsx` (card look),
  `src/styles.css`
- Create: `src/printer/Spool.jsx` (the SVG spool, sizes 56 and 28)
- Test: `tests/tab/slots.test.mjs`

**Interfaces:**
- Consumes: `slots[].spool.net_g`, step 4's `slotView`, `pickerState`, `keptTips`, `dryView`.
- Produces: `amsGroups(slots) -> {units: [{unit: number, label: "AMS N", slots: Slot[]}], external: Slot | null}`,
  `spoolFill(slot) -> number | null` (0..1), `spoolRadius(fill: number | null) -> number` (`9 + 17 * fill`,
  26 for null), `sheetInfo(spoolView) -> [{label, value}]` (at most two, «Сопло», «Последняя сушка»).

- [ ] **Step 1: Failing tests**: slots 1..8 give two units of four, «AMS 1», «AMS 2»; the external slot goes to
  `external`; no AMS (only external) gives no units; `spoolFill` 210 of 1000 is 0.21, over net clamps to 1,
  no `net_g` gives null; `spoolRadius(0.64)` is about 19.88, `spoolRadius(null)` 26; `sheetInfo` leaves out a
  box without a value and formats «230–250°C» and «24.11» from the spool view fixture of step 3; step 4's S
  cases still pass with the panel inside the sheet (pure parts).
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, build, `dev.html`: open, put, empty, picker, close by
  scrim and back button, slot leaving the state closes the sheet.
- [ ] **Step 5: Commit** `feat(tab): slots as spool circles, the slot's actions in a bottom sheet`

### Task 8: jobs and the confirm sheet (PR 2)

**Files:**
- Modify: `src/printer/Printer.jsx` (`Jobs`), `src/printer/JobRow.jsx`, `src/ConfirmSheet.jsx`, `src/styles.css`
- Create: `src/printer/JobCard.jsx`
- Test: `tests/tab/printer.test.mjs`, `tests/tab/confirm.test.mjs`

**Interfaces:**
- Produces: `jobsLayout(jobs) -> {lead: Job | null, rest: Job[]}` (lead: the first `sliced`, rest: other
  sliced first, then the others, each in snapshot order); `frameChip(ageText) -> string`.

- [ ] **Step 1: Failing tests**: `jobsLayout` with [new, sliced A, sliced B, slicing] gives lead A and rest
  [B, new, slicing]; no sliced job gives lead null and every job in rest; the confirm checklist cases of
  step 4 still pass and the frame chip reads «Стол пуст? Снимок 12 с назад»; the footer text is
  «Кнопки те же, что в Telegram. Старт только по нажатию.»; the button order puts index 0 last (right) with
  the primary class.
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, build, `dev.html` with jobs and a start confirmation.
- [ ] **Step 5: Commit** `feat(tab): the next ready job as a large card, v3 confirmation sheet`

### Task 9: PR 2 docs and build

- [ ] `npm ci && npm run build`, gzip size in the commit message (expect 43 to 46 KB).
- [ ] `changes/feat-tab-visual-look.md` (Changed: v3 look, header with logo, status card, tiles, spool circles
  and slot sheet, job card, confirm sheet, outage banner on every segment. Removed: the «Принтер: …» line).
- [ ] `docs/print-tab-visual-check.md` (outline below), parts for PR 2.
- [ ] `docs/roadmap.md`: visual step "in progress, PR 2 of 3".
- [ ] **Commit** `docs(tab): visual step check list and changelog`

### Task 10: `viewer.js` marker, pose, DPR cap (PR 3)

**Files:**
- Modify: `multiclaude/addon/relay-public/viewer.js`
- Test: `tests/tab/viewer.test.mjs`

**Interfaces:**
- Produces: `mount(canvas, model, {maxDpr = Infinity, pose = null, ...})`, `handle.setMarker(point | null, rgb)`,
  `handle.setClip(z | null, rgb)`, `markerVertices(point, size = 3, stem = 10) -> Float32Array` (exported, pure:
  a cross along x and y plus a stem up z, 3 line pairs, 18 floats).

- [ ] **Step 1: Failing tests**: `markerVertices([10, 20, 5])` has 18 floats, the stem from z 5 to 15, the cross
  centred on (10, 20, 5); with the fake GL of the existing viewer tests, `maxDpr: 2` and
  `devicePixelRatio = 3` size the canvas at 2 × its client size; `setMarker(null)` deletes its buffer and draws
  no extra `LINES` call; `pose` sets the first view's yaw and pitch; `setClip(4)` sets the `clip` uniform to
  `[-1e4, 4]` then `[4, 1e4]` with two `TRIANGLES` calls and a `tint`, `setClip(null)` one full draw with the
  band open; the detail's existing tests pass unchanged.
- [ ] **Step 2-4: Run FAIL, implement, run PASS**.
- [ ] **Step 5: Commit** `feat(viewer): a nozzle marker, a fixed pose and a pixel ratio cap`

### Task 11: the stage controller and component (PR 3)

**Files:**
- Create: `src/printer/stage.js`, `src/detail/pathsFile.js`
- Modify: `src/printer/StageBox.jsx` (mounts the canvas from the controller), `src/detail/opened.js` (uses
  `loadPathsFile`), `src/printer/Hero.jsx` (big-paths chip)
- Test: `tests/tab/stage.test.mjs`, `tests/tab/detail.test.mjs` (cache)

**Interfaces:**
- Consumes: `printerView` (`running`, `jobs[].toolpath`, `toolpath_kb`, `model_id`, `camera`, `status.state`,
  `modelFiles`), `toolpath.parse` / `toolpath.lines`, Task 10's `mount` options and `setMarker`.
- Produces: `stageMode(v, now) -> {kind: "paths" | "model" | "frame" | "empty", jobId, plate, modelId, bigMb}`,
  `layerIndex(layers, layer, state) -> number`, `clipZ(running, state, bounds) -> number | null`,
  `markerPath(plate, index) -> {xyz: Float32Array, cum:
  Float32Array, length: number} | null`, `markerAt(path, mm) -> [x, y, z]`, `stageFps(segments) -> 15 | 5 | 0`,
  `createStage({...})` as in "Controller", `loadPathsFile(key, url, hooks) -> Promise<parsed>`,
  `STAGE_HIDDEN`, `PATHS_AUTO_KB = 2048`.

- [ ] **Step 1: Failing tests** (fake hooks, fake timers, fake `IntersectionObserver` and `document`):
  - the stage is mounted only on «Задания»: switching to «Слоты» or «История» destroys it (no timer, no
    context), back to «Задания» mounts it again without a second `toolpath` request;
  - modes: the table above row by row, including a foreign print (`job_id` null → `frame`), a job not in
    `v.jobs` (cut from the snapshot) → `frame`, `toolpath_kb` 3000 → `model` with `bigMb: 2.9`, an old frame
    while idle → `empty`;
  - `layerIndex` with numbers [1, 2, 4, 5] (thinned): layer 3 → 1, 5 → 3, 0 or null → 0, FINISH → 3;
  - `markerPath` uses only `outer_wall` segments of the layer, falls back to any segment, null for an empty
    layer; `markerAt` wraps at `length` and interpolates;
  - `stageFps(150000) === 15`, `(150001) === 5`, `(400001) === 0`;
  - `clipZ`: layer 50 of 100 on a box 0 to 10 → 5, PREPARE → 0, FINISH → 10, a missing layer or total → null,
    a layer over the total → the top; the controller sets the clip in `model` and no marker;
  - the controller asks `toolpath` once per job per page life (two `update` calls, one request), never for a
    `frame` / `empty` mode, rebuilds lines once per index change and at most every 5 s, runs no timer while
    `setVisible(false)`, after `destroy()`, in PAUSE, or with `reducedMotion`, falls to `frame` on a
    `mount` throw or `onLost`, and `flip()` toggles `frame` without destroying the 3D handle;
  - `loadPathsFile` parses once for two calls with the same key and again for a new key.
- [ ] **Step 2-4: Run FAIL, implement, run PASS**, build, `dev.html` with a real toolpath fixture from
  `tests/tab/fixtures` and a fake running state stepping the layer; check the Performance panel: no rAF while
  the stage is scrolled away or the tab hidden.
- [ ] **Step 5: Commit** `feat(tab): the running job's toolpaths grow on the status card's stage`

### Task 12: PR 3 docs and build

- [ ] Build, gzip size in the commit message (expect at most 48 KB), `viewer.js` still not bundled
  (`bundle.test.mjs`).
- [ ] `changes/feat-tab-visual-stage.md`, the stage parts of `docs/print-tab-visual-check.md`, `docs/roadmap.md`
  visual step done with PR numbers, `docs/backlog.md` L6 stays until checked.
- [ ] **Commit** `docs(tab): stage check list, roadmap`

### Task 13: toolpaths of a print started elsewhere (PR 4)

A print started from Bambu Studio or the printer's screen has no job, so before PR 4 the stage showed the frame.
`service._read_plan` already fetches that print's `.gcode.3mf` from the USB stick over FTPS once per print
(journal row `source == "external"`), in a background task, for the grams. PR 4 draws the same file.

- Service (`_read_plan`, `_build_foreign_paths`): after the grams are recorded, while the file is still on
  disk, `foreign.foreign_toolpaths(sliced, folder, print_id)` runs in `asyncio.to_thread`, so MQTT handling and
  the tab's requests never wait on it. Then the file is deleted as before. Never fetched twice, never built on a
  tab request (the route and the snapshot only read).
- Once per print: `_paths_for` holds the journal id last built or tried, and the build runs only while the
  printer is PREPARE, RUNNING or PAUSE. A file read again at the end (the start missed by a restart) draws
  nothing.
- On disk: `data_dir/foreign/print-<id>.toolpath.bin`, keyed by the journal id (the print's identity). Every
  other `print-*.toolpath.bin` is removed before a build, so at most the current foreign print's file stays.
- Guards (workshop's `bambu-service` runs with `MemoryMax=200M`, about 84 MB idle, 150 MB at the peak of a
  3-hour print):
  - `foreign.TOOLPATH_SEGMENTS = 1_500_000`: `build_toolpaths(..., max_segments=None)` takes a cap, the slice
    agent keeps `MAX_SEGMENTS = 8_000_000`;
  - `foreign.TOOLPATH_MAX_FILE = 40 MB`: a bigger `.gcode.3mf` is not read for toolpaths;
  - `foreign.TOOLPATH_DEADLINE_S = 180`;
  - `max_bytes` stays `MAX_BYTES` (4 MB, thinned above it);
  - one log line per print on failure (`print N: toolpaths not written (...)` or `print N: toolpaths failed:
    <type>`), the stage stays on the frame.
- Measured 2026-12-03 on the PC (Windows, Python 3.12, peak working set over the process after imports, the
  slice agent's real files):

  | File | Segments read | Cap | Written | Time | Peak |
  |---|---|---|---|---|---|
  | speaker-tensegrity kit, 18.6 MB | 2 882 804 | none | 400 515, thinned | 26 s | +36 MB |
  | same | over 1.5M | 1.5M | refused | 11 s | +13 MB |
  | snowflakes kit, 17.4 MB | 1 096 098 | 1.5M | 422 456, thinned | 13 s | +13 MB |
  | paw-names kit, 16.1 MB | 903 139 | none | 412 515, thinned | 9 s | +13 MB |
  | coupon plate, 5.5 MB | 468 548 | none | 468 548 | 3 s | +5 MB |

  About 12.5 bytes per segment read, so 1.5M peaks near +20 MB at worst. That is about 105 MB idle and about
  170 MB at the long print's peak, under 200M. 8M would be about +100 MB. A kit holds every plate, a file Studio
  sends to the printer holds one, so most foreign prints are well under the cap. The parse is pure Python in a
  thread: it shares the GIL with the event loop (MQTT stays responsive, slower) for up to a minute on the old
  laptop.
- Snapshot (`_status_extras`): for a running print started elsewhere with the file built, `status.toolpath_print`
  (the journal id), `status.toolpath` (mtime in ms), `status.toolpath_kb` and `status.toolpath_plate` (read from
  the file's first plate header). Absent otherwise, and absent for our own jobs (their `jobs[].toolpath`).
- Route: `GET /v1/prints/{print_id}/toolpath.bin`, only for a journal row with no job, 404 «траекторий этой
  печати нет» otherwise. No path on the server is ever sent.
- Router: `toolpath` with `print_id` (a whole number, else «Не понял, какая печать.») gets that route and puts
  the file as `toolpath:p<print_id>`. Still a read, nothing sent to the printer, no import of `bambu_mcp`.
- Tab: `printerView` gives `running.paths = {printId, version, kb, plate}` only when `job_id` is null. `stageMode`
  returns `{kind: "paths", jobId: null, printId, plate}` for it (the file's plate, else the printer's), over
  `PATHS_AUTO_KB` the frame with the «Траектории N МБ» chip (no model to grow). The controller asks
  `toolpath {print_id}` once per print per page life and parses under the key `p<print_id>:<relay key>`.
- Importable: yes. `slice_agent` ships in the same wheel as `bambu_mcp` (`pyproject.toml`
  `[tool.hatch.build.targets.wheel] packages = ["src/bambu_mcp", "src/slice_agent", "src/bambu_profiles"]`),
  workshop installs it with `uv sync --frozen --no-dev` into `/srv/bambu/app/.venv` (`deploy/README.md`), and
  `foreign.py` already imports `slice_agent.output` in the running service. `toolpath.py` needs only the
  standard library and `slice_agent.output`.
- Tests: `tests/slice_agent/test_toolpath.py` (the caller's cap), `tests/test_service.py` (built from the same
  fetch, old file removed, once per print, not at the end, file cap with one log line, segment cap, fetch
  failure leaves no toolpaths), `tests/test_app_api.py` (snapshot fields present and absent, the route reads
  only, never builds), `tests/router/test_hooks.py` (`print_id`), `tests/tab/stage.test.mjs` and
  `printer.test.mjs` (modes, request, parse key).
- Live check (`docs/print-tab-visual-check.md`, F1 to F6): a print started from Bambu Studio, its toolpaths
  within a minute or two of the start, and the service's memory during the build.

## Test list (all PRs)

- Python: `tests/printer/test_state.py` (Task 1), `tests/test_app_api.py` (Task 2), `tests/router/` logo and
  pass-through (Task 3). Full `uv run pytest -q` green after each PR.
- JS (`node --test "tests/tab/*.test.mjs"`): `shell.test.mjs` (tokens, header, logo key), `printer.test.mjs`
  (tiles, chips, task row, jobs layout, step 4 cases), `slots.test.mjs` (groups, fill, radius, sheet info,
  step 4 cases), `confirm.test.mjs` (chip text, footer, order), `viewer.test.mjs` (marker, DPR, pose),
  `stage.test.mjs` (modes, layer, marker path, fps, controller gates), `detail.test.mjs` (paths cache),
  `bundle.test.mjs` (size under 60 KB, viewer and toolpath outside, `relay-public/` only `.js`).

## Bundle budget

Today 39 KB gzip of 60. Estimate: tokens and new CSS +2.5 KB, header and logo +0.3, status card, tiles and
chips +1.5, spool SVG, slot sheet +1.5, job card and confirm restyle +0.8, stage controller and box +2,
total about +8.5 KB, so about 47.5 KB. Hard ceiling stays 60 (test). If PR 2 lands over 46 KB: move
`Capabilities.jsx` and the detail's `Flow.jsx` into a lazily imported chunk beside `print.js` (same pattern as
`viewer.js`), not in this step unless needed. Outside the bundle: `viewer.js` +about 1.5 KB raw.

## Owner check doc outline (`docs/print-tab-visual-check.md`, Russian)

1. Выкатка: PR 1 (перезапуск сервиса только когда принтер свободен, `assistant relay deploy`), PR 2 и PR 3 (`install.sh`,
   `assistant relay deploy`). Логотип: куда положить файл, размер, как убрать.
2. Каждую проверку в светлой и тёмной теме Telegram.
3. Шапка: логотип слева от разделов, без файла только разделы, выбранный раздел приподнят, плашка «нет связи»
   на каждом разделе и в детали.
4. Карточка статуса: печать, пауза, свободен, ошибка, нет связи. Чипы сопла и стола, кнопка камеры
   (снимок и обратно), «Снимок», процент, «ещё …», «Слой a/b · до ЧЧ:ММ», кнопки Пауза / Продолжить / Печатать
   / Стоп как раньше. Карточка и плитки только на «Задания», на «Слоты» и «История» узкая полоса статуса.
5. Плитки: значения сверить с экраном принтера (L1 to L5), «нет данных» без значения, свободный принтер.
6. Сцена: траектории растут по слоям, слой сверить с экраном (L6), маркер двигается и стоит на паузе и при
   «уменьшить движение», задание без траекторий (модель растёт, сверху бледный силуэт), старт чужой печати
   (снимок вместо 3D), большое задание (чип «Траектории N МБ»),
   прокрутить сцену из виду и вернуть, свернуть Telegram: телефон не греется, батарея за 10 минут печати.
7. Слоты: кружки и заполнение, «!», «ПЕЧАТЬ», «❓», внешняя катушка, шторка слота (заголовок по центру,
   крестик, тап мимо, кнопка «Назад»), все действия шага 4 из шторки, сушка.
8. Задания: большая карточка первого готового, остальные строками, «Печать» и причина блокировки, пусто.
9. Подтверждение печати и остановки: новая шторка, реальный старт, пауза, продолжение, стоп.
10. «Склад», деталь, «Что умеет система»: новые карточки и кнопки, ничего не сломалось. «Модели»: старый
    вид до шага 5 (известно).
11. Замечания владельца.

## Owner answers (2026-12-02)

1. The stage's camera button flips between 3D and the last frame, «Снимок» asks a new frame and shows it: yes.
2. Idle: the last frame when under 10 min old, else the empty plate: yes.
3. The confirm sheet's footer «Кнопки те же, что в Telegram. Старт только по нажатию.» stays: yes.
4. «Модели» keeps the legacy look until step 5: yes.
5. Infill hidden on the stage: yes.
6. The full status card with the stage and the tiles only on «Задания», a compact strip on «Слоты» and
   «История» (section "which sub-tab shows what"): owner's change.

## PR 3 as built (2026-12-02)

- The camera fits the model, not the whole bed (the viewer's own fit), so a small part fills the stage.
- The big-paths chip sits in `StageBox.jsx`, not `Hero.jsx`.
- The build is minified (`rolldownOptions.output.minify` in `vite.config.js`: a lib ES build keeps
  whitespace otherwise): 48.9 KB became 43.1 KB gzip. `bundle.test.mjs` accepts any quote in the dynamic
  imports, the minifier writes backticks.
- `stage.js` takes the detail's viewer hooks from `opened.js` (`viewerHooks()`), so the tests' fake hooks
  serve both.

## Self-review notes

- Spec coverage: decisions 1 (Tasks 5 to 8), 2 (Tasks 6, 10, 11), 3 (Tasks 1, 2, 6), 4 (backlog item, done
  with this plan), 5 (Task 3, Task 5 logo key), 6 (Global Constraints, Task 3's import test).
- The chamber fan is parsed and passed but not tiled: the owner's tile list has six tiles. It is ready for
  the controls step.
