# Print outcomes: owner check

Why a print failed, and the fit question only for parts with fits (cad-workshop order readiness,
"improvements to what exists", 2026-12-09). After the deploy (store migration 26 runs on start).

| # | Do | Expect |
|---|---|---|
| 1 | Cancel a print from the printer screen or with «Стоп» | After «🛑 Печать отменена» a message «Почему «name» отменена?» with nine buttons |
| 2 | Press «✋ Отменил сам» | The message becomes «Причина: ✋ Отменил сам», `print_history` shows `failure: owner` |
| 3 | On the next failed print press «❓ Другое», then tell the assistant what happened | The assistant records it with `update_print(failure_note=...)`, `print_history` shows the note |
| 4 | Print a part from cad-workshop with a mating or thread face (a cap, an adapter, anything with `cadlib.fasteners` holes) | After «✅ Печать завершена» comes «Как села деталь» with the fit buttons |
| 5 | Print a coupon, a decor part or something started in Bambu Studio | No fit question |

If the fit question comes too often or too rarely, `ask_fit` in `/srv/bambu/config.toml` takes
`true` (always) or `false` (never) as before.
