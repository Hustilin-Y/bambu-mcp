// The spool card's «Цены» and the list's cheaper badge (plan 2026-12-05-prices, Task 7). Run: node --test tests/tab/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  CARD_TABS, POLL_MAX, POLL_MS, PRICES_HINT, ago, cardTabs, cheaperBadge, cheaperLabel, isStale, linkRow, linkValues,
  openShop, pollStalled, pollStep, priceText, priceValues, pricesView, safeUrl, shouldPoll,
} from "../../multiclaude/addon/tab/src/stock/stock.js";
import { contrast, themeVars } from "../../multiclaude/addon/tab/src/theme.js";

// Local times, so the tests hold in any time zone: the tab shows the owner's local clock.
const NOW = new Date(2026, 11, 5, 12, 0);
const at = (day, hour = 9, minute = 0) => new Date(2026, 11, day, hour, minute).toISOString();

const check = (extra = {}) => ({ id: 1, link_id: 1, status: "ok", price: 659, high: null, currency: "UAH", offers: null,
  in_stock: true, checked_at: at(5), reason: null, ...extra });
const link = (id, extra = {}) => ({ id, line_id: "sunlu-petg", colour_slug: null, host: "3dreams.com.ua",
  url: `https://3dreams.com.ua/p/${id}`, manual: false, net_g: null, last: check({ id, link_id: id }),
  current: check({ id, link_id: id }), per_kg: 659, currency: "UAH", trend_30d: null, offers: null,
  offers_checked_at: null, checking: false, ...extra });
const card = (prices = {}) => ({ spool: { id: 7, line_id: "sunlu-petg", colour_slug: "black" },
  prices: { best_per_kg: 640, paid_per_kg: 700, currency: "UAH", best_currency: "UAH", links: 1, ...prices } });

test("«Цены» comes after «Печать», only for a spool linked to a line", () => {
  assert.deepEqual(CARD_TABS.map(([, label]) => label), ["Обзор", "Печать", "Цены", "Взвешивания", "Данные"]);
  assert.deepEqual(cardTabs({ line_id: "sunlu-petg" }).map(([id]) => id), ["overview", "print", "prices", "weighings", "data"]);
  assert.deepEqual(cardTabs({ line_id: null }).map(([id]) => id), ["overview", "print", "weighings", "data"]);
  assert.deepEqual(cardTabs(undefined).map(([id]) => id), ["overview", "print", "weighings", "data"]);
  assert.equal(PRICES_HINT, "Привяжи катушку к линии KB, чтобы следить за ценами");
});

test("prices in hryvnias as «грн», kopecks only when there are some, another currency by its code", () => {
  assert.equal(priceText(659, "UAH"), "659 грн");
  assert.equal(priceText(640.5, "UAH"), "640,50 грн");
  assert.equal(priceText(12.99, "EUR"), "12,99 EUR");
  assert.equal(priceText(700, "UAH", "/кг"), "700 грн/кг");
  assert.equal(priceText(null, "UAH"), null);
});

test("the check time: today and yesterday with the clock, then days ago, then the date", () => {
  assert.equal(ago(at(5, 9, 5), NOW), "сегодня 09:05");
  assert.equal(ago(at(4, 21), NOW), "вчера 21:00");
  assert.equal(ago(at(3, 23), NOW), "2 дня назад");
  assert.equal(ago(at(1), NOW), "4 дня назад");
  assert.equal(ago(new Date(2026, 10, 30, 9).toISOString(), NOW), "5 дней назад");
  assert.equal(ago(new Date(2026, 10, 14, 9).toISOString(), NOW), "21 день назад");
  assert.equal(ago(new Date(2026, 9, 1, 9).toISOString(), NOW), "01.10.2026");
  assert.equal(ago(at(5, 12, 30), NOW), "сегодня 12:30");  // a service clock a little ahead
  assert.equal(ago(null, NOW), null);
  assert.equal(ago("not a date", NOW), null);
});

test("a price is stale after two days", () => {
  assert.equal(isStale(at(4, 12), NOW), false);
  assert.equal(isStale(at(3, 12), NOW), false);
  assert.equal(isStale(at(3, 11), NOW), true);
  assert.equal(isStale(null, NOW), false);
});

test("a shop row: host, price, per kg, in stock, the check time", () => {
  const row = linkRow(link(1), NOW, 1);
  assert.equal(row.host, "3dreams.com.ua");
  assert.equal(row.price, "659 грн");
  assert.equal(row.perKg, "659 грн/кг");
  assert.deepEqual(row.status, { text: "в наличии", kind: "ok" });
  assert.equal(row.checked, "сегодня 09:00");
  assert.equal(row.stale, false);
  assert.equal(row.best, true);
  assert.equal(row.canCheck, true);
  assert.equal(row.canSet, false);  // the page reads itself
  assert.equal(linkRow(link(2), NOW, 1).best, false);
});

test("the statuses: out of stock, blocked, an error with its reason, no price, manual, never checked, checking", () => {
  const status = (extra) => linkRow(link(1, extra), NOW, null).status;
  assert.deepEqual(status({ last: check({ in_stock: false }) }), { text: "нет в наличии", kind: "muted" });
  assert.deepEqual(status({ last: check({ status: "blocked", price: null, reason: "challenge" }) }),
    { text: "блокирует проверку", kind: "warn" });
  assert.deepEqual(status({ last: check({ status: "error", price: null, reason: "timeout" }) }), { text: "ошибка: нет ответа", kind: "bad" });
  assert.deepEqual(status({ last: check({ status: "error", price: null, reason: "http 404" }) }), { text: "ошибка: HTTP 404", kind: "bad" });
  assert.deepEqual(status({ last: check({ status: "error", price: null, reason: "tls: certificate verify failed (expired)" }) }),
    { text: "ошибка: сертификат сайта не прошёл проверку", kind: "bad" });
  assert.deepEqual(status({ last: check({ status: "error", price: null, reason: "odd thing" }) }), { text: "ошибка: odd thing", kind: "bad" });
  assert.deepEqual(status({ last: check({ status: "no_price", price: null, reason: "no price on the page" }) }),
    { text: "цена на странице не найдена", kind: "warn" });
  assert.deepEqual(status({ manual: true, last: check({ status: "manual", in_stock: null }) }), { text: "цена вручную", kind: "muted" });
  assert.deepEqual(status({ manual: true, last: null, current: null }), { text: "введи цену", kind: "muted" });
  assert.deepEqual(status({ last: null, current: null }), { text: "ещё не проверяли", kind: "muted" });
  assert.deepEqual(status({ checking: true }), { text: "проверяю…", kind: "muted" });
});

test("which actions a row offers: a manual price for blocked, failed and manual links, no check for manual ones", () => {
  const blocked = linkRow(link(1, { last: check({ status: "blocked", price: null }), current: null, per_kg: null }), NOW, null);
  assert.equal(blocked.canSet, true);
  assert.equal(blocked.canCheck, true);
  assert.equal(blocked.price, null);
  const manual = linkRow(link(1, { manual: true, last: check({ status: "manual" }), current: check({ status: "manual" }) }), NOW, null);
  assert.equal(manual.canSet, true);
  assert.equal(manual.canCheck, false);
  assert.equal(linkRow(link(1, { checking: true }), NOW, null).canCheck, false);
});

test("the price shown is the current one with its own time, stale after two days", () => {
  const old = check({ checked_at: at(2) });
  const row = linkRow(link(1, { last: check({ status: "error", price: null, reason: "timeout" }), current: old }), NOW, null);
  assert.equal(row.price, "659 грн");
  assert.equal(row.checked, "3 дня назад");
  assert.equal(row.stale, true);
  assert.equal(row.status.text, "ошибка: нет ответа");
  const never = linkRow(link(1, { last: check({ status: "blocked", checked_at: at(4, 8) }), current: null, per_kg: null }), NOW, null);
  assert.equal(never.checked, "вчера 08:00");
  assert.equal(never.stale, false);  // no price to be stale
});

test("a hotline row: the shop count and the top price, its shops cheapest first", () => {
  const offers = [{ shop: "B", website: "b.ua", price: 700, url: "https://hotline.ua/go/price/2/", shipping: "Доставка 1 день" },
    { shop: "A", website: "a.ua", price: 659, url: "https://hotline.ua/go/price/1/", shipping: null },
    { shop: "C", website: "c.ua", price: null, url: "https://hotline.ua/go/price/3/", shipping: null }];
  const hot = link(1, { host: "hotline.ua", url: "https://hotline.ua/ua/computer/x/123/", offers,
    current: check({ offers: 12, high: 900 }), last: check({ offers: 12, high: 900 }), offers_checked_at: at(5) });
  const row = linkRow(hot, NOW, null);
  assert.equal(row.shops, "12 магазинов, до 900 грн");
  assert.deepEqual(row.offers.map((o) => o.shop), ["A", "B", "C"]);
  assert.deepEqual(row.offers[0], { key: "https://hotline.ua/go/price/1/", shop: "A", price: "659 грн", value: 659,
    shipping: "", url: "https://hotline.ua/go/price/1/" });
  assert.equal(row.shopsOpen, true);
  assert.equal(row.offers[1].shipping, "Доставка 1 день");
  assert.equal(row.offersNote, null);
  assert.equal(linkRow({ ...hot, current: check({ offers: 1, high: null }) }, NOW, null).shops, "1 магазин");
  assert.equal(linkRow({ ...hot, current: check({ offers: 3, high: 700 }) }, NOW, null).shops, "3 магазина, до 700 грн");
  assert.equal(linkRow(link(2), NOW, null).shops, null);
  assert.equal(linkRow(link(2), NOW, null).offers, null);
});

test("a failed hotline check keeps the last good shops, with their check time", () => {
  const offers = [{ shop: "A", website: "a.ua", price: 659, url: "https://hotline.ua/go/price/1/", shipping: null }];
  const row = linkRow(link(1, { host: "hotline.ua", offers, offers_checked_at: at(3, 9),
    last: check({ status: "error", price: null, reason: "timeout" }), current: check({ checked_at: at(3, 9), offers: 1 }) }), NOW, null);
  assert.equal(row.offersNote, "магазины по проверке 2 дня назад");
});

test("the head tiles: the best per kg now and what the owner paid, the 30-day range in the row", () => {
  const view = pricesView({ links: [link(1), link(2, { per_kg: 700 })], best: { link_id: 1, per_kg: 659 } }, card(), NOW);
  assert.deepEqual(view.tiles, [["Сейчас от", "659 грн/кг"], ["Ты платил", "700 грн/кг"]]);
  assert.deepEqual(view.rows.map((r) => r.best), [true, false]);
  assert.equal(view.checking, false);
  const bare = pricesView({ links: [], best: null }, card({ best_per_kg: null, paid_per_kg: null }), NOW);
  assert.deepEqual(bare.tiles, [["Сейчас от", "нет цены"], ["Ты платил", "нет данных"]]);
  assert.equal(bare.empty, "Ссылок пока нет. Добавь ссылку на товар в магазине или на hotline.");
  // before the view comes, the card's numbers
  assert.deepEqual(pricesView(null, card(), NOW).tiles, [["Сейчас от", "640 грн/кг"], ["Ты платил", "700 грн/кг"]]);
  assert.deepEqual(pricesView(null, card({ paid_per_kg: 25, currency: "EUR" }), NOW).tiles[1], ["Ты платил", "25 EUR/кг"]);
  const trend = linkRow(link(1, { trend_30d: { min: 600, max: 720 } }), NOW, null);
  assert.equal(trend.trend, "за 30 дней 600–720 грн");
  assert.equal(linkRow(link(1, { trend_30d: { min: 659, max: 659 } }), NOW, null).trend, null);
});

test("polling: every 5 s while a link is being checked, at most 6 times", () => {
  assert.equal(POLL_MS, 5000);
  assert.equal(POLL_MAX, 6);
  const busy = { links: [link(1), link(2, { checking: true })], best: null };
  assert.equal(shouldPoll(busy, 0), true);
  assert.equal(shouldPoll(busy, 5), true);
  assert.equal(shouldPoll(busy, 6), false);
  assert.equal(shouldPoll({ links: [link(1)], best: null }, 0), false);
  assert.equal(shouldPoll(null, 0), false);
  assert.equal(pricesView(busy, card(), NOW).checking, true);
});

test("«Добавить ссылку» sends the trimmed URL, the line, the colour or none, the grams and the manual flag", () => {
  const spool = { id: 7, line_id: "sunlu-petg", colour_slug: "black" };
  assert.deepEqual(linkValues({ url: "  https://a.ua/p/1 ", colour: "black", net_g: "", manual: false }, spool),
    { url: "https://a.ua/p/1", line_id: "sunlu-petg", colour_slug: "black", manual: "0" });
  assert.deepEqual(linkValues({ url: "https://a.ua/p/1", colour: "", net_g: " 750 ", manual: true }, spool),
    { url: "https://a.ua/p/1", line_id: "sunlu-petg", net_g: "750", manual: "1" });
  assert.deepEqual(linkValues({ url: "", colour: "", net_g: "", manual: false }, spool), { error: "Вставь ссылку на товар." });
  assert.deepEqual(linkValues({ url: "http://a.ua/p", colour: "", net_g: "", manual: false }, spool),
    { error: "Нужна ссылка, которая начинается с https://" });
  assert.deepEqual(linkValues({ url: "https://a.ua/p", colour: "", net_g: "0,5", manual: false }, spool),
    { error: "Граммы в упаковке: целое число от 1 до 10000." });
});

test("«Ввести цену» sends the link, the price and the stock flag", () => {
  assert.deepEqual(priceValues(3, " 640,5 ", true), { link_id: "3", price_uah: "640.5", in_stock: "1" });
  assert.deepEqual(priceValues(3, "700", false), { link_id: "3", price_uah: "700", in_stock: "0" });
  assert.deepEqual(priceValues(3, "", true), { error: "Цена в гривнах: число от 1 до 100000." });
  assert.deepEqual(priceValues(3, "0", true), { error: "Цена в гривнах: число от 1 до 100000." });
  assert.deepEqual(priceValues(3, "100001", true), { error: "Цена в гривнах: число от 1 до 100000." });
});

test("the list's badge: «−N %» from cheaper_pct, nothing without it", () => {
  assert.equal(cheaperBadge({ cheaper_pct: 12 }), "−12 %");
  assert.equal(cheaperBadge({ cheaper_pct: null }), null);
  assert.equal(cheaperBadge({}), null);
  assert.equal(cheaperBadge({ cheaper_pct: 0 }), null);
});

// -- the components' source ----------------------------------------------------------------------------------

const STOCK = new URL("../../multiclaude/addon/tab/src/stock/", import.meta.url);
const src = (name) => readFileSync(new URL(name, STOCK), "utf8");

test("the card shows «Цены» through Prices, the hint in «Данные» for an unlinked spool", () => {
  const cardSrc = src("Card.jsx");
  assert.match(cardSrc, /cardTabs\(/);
  assert.match(cardSrc, /<Prices /);
  assert.match(cardSrc, /PRICES_HINT/);
});

test("Prices confirms a removal, adds in a sheet, reads the view with the spool and uses the guarded helpers", () => {
  // The hook wiring (one timer per step, cleared on unmount) needs a DOM renderer the tab tests do not have:
  // the timing rules are tested through pollStep, the link rules through safeUrl and openShop.
  const prices = src("Prices.jsx");
  assert.match(prices, /pollStep\(/);
  assert.match(prices, /openShop\(/);
  assert.ok(!/href=\{(row|o)\.url\}/.test(prices.replace(/<ShopLink[^>]*>/g, "")), "links only through ShopLink");
  assert.match(prices, /spool_id: String\(/);
  assert.match(prices, /<Twice [^>]*kind="danger"/);
  assert.match(prices, /<LinkSheet /);
  assert.match(prices, /"pricecheck"/);
  assert.match(prices, /"priceset"/);
  assert.match(prices, /"pricelinkdel"/);
  const sheet = src("LinkSheet.jsx");
  assert.match(sheet, /<Sheet /);
  assert.match(sheet, /"pricelink"/);
  assert.match(sheet, /if \(sending\.current\) return/);
  assert.match(sheet, /answer\?\.error/);
});

test("the list's row shows the cheaper badge", () => {
  const list = src("List.jsx");
  assert.match(list, /cheaperBadge\(/);
  assert.match(list, /bt-pill-good/);
});

// -- fix round 1 (wave-3-task-review.md) -----------------------------------------------------------------------

test("I1: only absolute http(s) URLs are links, Telegram opens nothing else", () => {
  assert.equal(safeUrl("https://a.ua/p/1"), "https://a.ua/p/1");
  assert.equal(safeUrl("http://a.ua/p"), "http://a.ua/p");
  for (const bad of ["javascript:alert(1)", "", null, undefined, "tg://resolve?domain=x", "/relative", "a.ua/p", "data:text/html,x"]) {
    assert.equal(safeUrl(bad), null, String(bad));
  }
  const opened = [];
  const webApp = { openLink: (url) => opened.push(url) };
  assert.equal(openShop("https://a.ua/p/1", webApp), true);
  assert.equal(openShop("javascript:alert(1)", webApp), false);
  assert.equal(openShop("", webApp), false);
  assert.equal(openShop("https://a.ua/p/1", {}), false);  // outside Telegram: the plain link opens it
  assert.equal(openShop("https://a.ua/p/1", undefined), false);
  assert.deepEqual(opened, ["https://a.ua/p/1"]);
  const row = linkRow(link(1, { url: "javascript:alert(1)", host: "hotline.ua",
    offers: [{ shop: "A", website: "a.ua", price: 600, url: "javascript:x", shipping: null }] }), NOW, null);
  assert.equal(row.url, null);
  assert.equal(row.offers[0].url, null);
  assert.equal(linkRow(link(1, { url: "" }), NOW, null).url, null);
});

test("M1: a spool bought in another currency gets a note that the prices are not compared", () => {
  const view = pricesView({ links: [], best: null }, card({ paid_per_kg: 25, currency: "EUR" }), NOW);
  assert.equal(view.note, "Катушка куплена в EUR, цены магазинов в грн, не сравниваются");
  assert.equal(pricesView({ links: [], best: null }, card(), NOW).note, null);
  assert.equal(pricesView(null, null, NOW).note, null);
});

test("M2 and M11: polling steps every 5 s while checking, then stops and offers «Обновить»", () => {
  const busy = { links: [link(1, { checking: true })], best: null };
  let polled = 0;
  const steps = [];
  for (let step = pollStep(busy, polled); step.wait != null; step = pollStep(busy, polled)) {
    steps.push(step.wait);
    polled += 1;  // what the timer does before the next read
  }
  assert.deepEqual(steps, [5000, 5000, 5000, 5000, 5000, 5000]);
  assert.deepEqual(pollStep(busy, polled), { wait: null, stalled: true });
  assert.equal(pollStalled(busy, polled), true);
  assert.deepEqual(pollStep({ links: [link(1)], best: null }, 6), { wait: null, stalled: false });  // done: nothing to offer
  assert.deepEqual(pollStep(null, 0), { wait: null, stalled: false });
  assert.deepEqual(pollStep(busy, 0), { wait: 5000, stalled: false });  // a press gives a fresh budget
});

test("M5: hotline shops from the last good offers even without a current price, no fold-out without offers", () => {
  const offers = [{ shop: "A", website: "a.ua", price: 700, url: "https://hotline.ua/go/price/1/", shipping: null },
    { shop: "B", website: "b.ua", price: 650, url: "https://hotline.ua/go/price/2/", shipping: null }];
  const old = linkRow(link(1, { host: "hotline.ua", offers, offers_checked_at: new Date(2026, 10, 15, 9).toISOString(),
    current: null, per_kg: null, last: check({ status: "ok", checked_at: new Date(2026, 10, 15, 9).toISOString() }) }), NOW, null);
  assert.equal(old.shops, "2 магазина, до 700 грн");
  assert.equal(old.shopsOpen, true);
  assert.equal(old.offersNote, "магазины по проверке 20 дней назад");
  assert.equal(old.price, null);
  const aggregate = linkRow(link(1, { host: "hotline.ua", offers: [], current: check({ offers: 5, high: 900 }) }), NOW, null);
  assert.equal(aggregate.shops, "5 магазинов, до 900 грн");
  assert.equal(aggregate.shopsOpen, false);
});

test("M9: «дешевле всех» only when two or more links have a price", () => {
  const one = pricesView({ links: [link(1), link(2, { current: null, per_kg: null })], best: { link_id: 1, per_kg: 659 } }, card(), NOW);
  assert.deepEqual(one.rows.map((r) => r.best), [false, false]);
  const two = pricesView({ links: [link(1), link(2)], best: { link_id: 2, per_kg: 659 } }, card(), NOW);
  assert.deepEqual(two.rows.map((r) => r.best), [false, true]);
});

test("M10: the cheaper badge has a spoken name", () => {
  assert.equal(cheaperLabel({ cheaper_pct: 12 }), "дешевле на 12 %");
  assert.equal(cheaperLabel({ cheaper_pct: null }), null);
  assert.match(src("List.jsx"), /aria-label=\{cheaperLabel\(/);
});

test("M12: a typed price is digits with one optional separator and up to two decimals", () => {
  for (const bad of ["1e3", "0x10", "1,000.5", "12,345", " ", "-5", "5.", ".5", "+7", "Infinity"]) {
    assert.ok(priceValues(1, bad, true).error, bad);
  }
  assert.equal(priceValues(1, "640.50", true).price_uah, "640.5");
  assert.equal(priceValues(1, "99", true).price_uah, "99");
});

test("M6: the orange status text reads at 4.5:1 on the card in both schemes", () => {
  for (const [params, scheme] of [[{}, "light"], [{}, "dark"], [{ section_bg_color: "#ffffff", text_color: "#000000" }, "light"],
    [{ bg_color: "#17212b", text_color: "#f5f5f5", secondary_bg_color: "#232e3c" }, "dark"]]) {
    const vars = themeVars(params, scheme);
    assert.ok(contrast(vars["--bt-warn-text"], vars["--bt-card"]) >= 4.5, `${scheme} ${vars["--bt-warn-text"]}`);
    assert.ok(contrast(vars["--bt-good"], vars["--bt-card"]) >= 4.5, `${scheme} good`);
  }
  const css = readFileSync(new URL("../../multiclaude/addon/tab/src/styles.css", import.meta.url), "utf8");
  assert.match(css, /\.bt-price-warn \{ color: var\(--bt-warn-text\)/);
  assert.match(css, /\.bt-price-stale \{ color: var\(--bt-warn-text\)/);
});

test("M8: the sub-tab rules outside the spool card are as before", () => {
  const css = readFileSync(new URL("../../multiclaude/addon/tab/src/styles.css", import.meta.url), "utf8");
  assert.match(css, /\.bambu-tab \.bt-subtabs \{ display: flex; gap: 4px; border-bottom: 1px solid var\(--bt-line\); \}/);
  assert.match(css, /appearance: none; flex: 1; display: inline-flex;[^}]*margin: 0 0 -1px; padding: 0 8px;/);
  assert.match(css, /\.bambu-tab \.bt-stock \.bt-subtabs \{[^}]*overflow-x: auto/);
});

test("a suspicious price (under 50 грн/кг) carries the mark, the row shows «подозрительная цена»", () => {
  assert.equal(linkRow(link(1, { suspicious: true }), NOW, null).suspicious, true);
  assert.equal(linkRow(link(1), NOW, null).suspicious, false);
  const source = readFileSync(new URL("../../multiclaude/addon/tab/src/stock/Prices.jsx", import.meta.url), "utf8");
  assert.match(source, /row\.suspicious \? <span class="bt-pill bt-pill-warn">подозрительная цена<\/span>/);
});

test("the service's own failure reasons are shown in Russian", () => {
  const status = (reason) => linkRow(link(1, { last: check({ status: "error", price: null, reason }) }), NOW, null).status.text;
  assert.equal(status("parse failed"), "ошибка: страницу не удалось разобрать");
  assert.equal(status("fetch failed"), "ошибка: страницу не удалось получить");
  assert.equal(status("bad price data"), "ошибка: цена не подходит");
});
