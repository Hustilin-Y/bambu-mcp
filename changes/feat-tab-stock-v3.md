### Changed
- «Склад» in the v3 look: one list of spool cards with the spool circle, an accent border and «Слот N» / «Внешняя» pills for spools in the AMS, a sort chip with four orders («Сначала в AMS», «По номеру», «По остатку», «По материалу») kept between visits, the material chips in one row, «+ Новая катушка» pinned at the bottom.
- The spool card has a header with tiles («Осталось, г», «Цена, ₴», «Куплена») and the sub-tabs «Обзор · Печать · Взвешивания · Данные». Weighing, editing and a new spool open in bottom sheets. Saving an edit keeps the card open. Search and the material chip survive a segment switch.
- Accent buttons take their text colour from contrast (at least 4.5:1): dark text in the dark theme, the fill nudged a few percent where Telegram's own pair falls short.
- Telegram's back button closes a sheet first, then the card under it.

Deploy: `install.sh` and `assistant relay deploy` (tab files only, `relay-public/print.js` 47.6 KB gzip). No service restart.
