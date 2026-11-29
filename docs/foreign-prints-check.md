# Live check: prints started elsewhere, mid-print progress

Design `docs/superpowers/specs/2026-11-29-foreign-prints-design.md`. After the deploy, with a USB
stick in the printer. About 40 minutes, most of it waiting.

## 1. A print from Bambu Studio (LAN)

1. Slice any single-colour model of at least 40 minutes in Bambu Studio and send it to the printer.
2. Telegram, "▶️ Печать началась": the buttons are "⏸ Пауза", "Остановить…" and "📷 Снимок сейчас".
3. Press "📷 Снимок сейчас": a frame comes with the print's name and percent, and the start message
   gets its three buttons back.
4. "🧱 Первый слой готов" has "📷 Снимок сейчас". Press it twice within a minute: one frame only.
   A minute later the button still works.
5. At 50%: "🕐 Половина печати" with a frame, the percent and the time left.
6. "Остановить…" asks "Остановить печать …?". Press "Отмена" (unless you want to stop it).
7. When it finishes: the "✅" message shows "пластик N грн (X г × …)". `print_history` (or the tab's
   history) has the grams, and the slot's spool lost them (`spools`, or the tab's spool list).
8. Compare the grams with what Bambu Studio showed for the plate. They should match.

## 2. A print from the printer screen

1. Start a file from the USB stick on the printer's screen.
2. The start message has the same three buttons. In the tab, pause it and press "▶️ Продолжить":
   it resumes.
3. "Остановить…" then "Да, остановить" stops it. The "❌"/"🛑" message comes, and the history books
   the share printed (grams x percent).

## 3. When the grams can't be known

1. Take the USB stick out and start a print that the printer keeps in internal storage (if Studio
   allows it), or send a two-colour print.
2. The finished message says "пластик: граммы неизвестны, …" with the reason, and `print_history`
   has `grams_note`. No spool lost grams.

## 4. Settings

- `halfway_message = false` in `/srv/bambu/config.toml` turns the 50% message off,
  `halfway_min_left = 30` skips it for prints with less than 30 minutes left at 50%. Restart needed.

## What to send back if something is off

The time of the print and which step failed. The service log has one line per file lookup
("print N: file grams read" or the reason) and never the access code.
