/* The start or stop confirmation the service sent to Telegram, as the tab's sheet shows it (pure, from
 * legacy-print.js view/checklistOf, design 2026-11-28 15.6). The sheet's buttons press the service's own buttons
 * (action "confirm" with the message and the button's index): the tab never starts or stops a print itself. */
import { grams, minutes, money, NB } from "./format.js";

const HEX = /^#[0-9a-fA-F]{6}$/;

/* The newest start or stop pending, else null. A control message (pause/resume) never opens the sheet. */
export function confirmOf(state, now = Date.now() / 1000) {
  const snap = state?.snapshot;
  if (!snap) return null;
  const sheet = (snap.pending || []).find((p) => p.kind === "start" || p.kind === "stop");
  if (!sheet) return null;
  return {
    message_id: sheet.message_id, kind: sheet.kind, text: sheet.text || "", labels: sheet.labels || [],
    checklist: sheet.kind === "start" ? checklistOf(sheet, state.files, snap.currency?.symbol || "", now) : null,
  };
}

/* A start as a checklist: the plate verdict and the bed's frame, the slot and what it needs, time, cost. null without the service's
 * facts: the sheet then shows the service's own text. */
export function checklistOf(sheet, files, symbol, now) {
  const f = sheet.facts;
  if (!f || typeof f !== "object") return null;
  const frameFile = (files || []).find((x) => x.name === `confirm:${sheet.message_id}`);
  const verdict = verdictOf(f.plate_check);
  // The frame the verdict was made on is as old as the check, a fresh router frame as old as its fetch.
  const at = frameFile?.checked && Number.isFinite(f.plate_check?.checked_at) ? f.plate_check.checked_at : frameFile?.at;
  const age = frameFile ? Math.max(0, Math.round(now - at)) : null;
  const need = [`нужно ${grams(f.grams)}`, f.spool_grams != null ? `из ${grams(f.spool_grams)}` : ""].filter(Boolean).join(" ");
  return {
    title: `Печать ${f.name}, стол ${f.plate}`,
    thumb: `plate:${f.job_id}:${f.plate}`,
    slot: [f.slot === "external" ? "Внешняя катушка" : f.slot != null ? `Слот ${f.slot}` : "Слот не выбран",
      [f.material, f.color].filter(Boolean).join(" "), need].filter(Boolean).join(" · "),
    color: HEX.test(f.color_hex || "") ? f.color_hex : null,
    low: f.spool_grams != null && Number(f.grams) > Number(f.spool_grams),
    numbers: [minutes(f.minutes), money(f.cost, symbol), f.on_server ? "без ПК" : "разбудит ПК"].filter(Boolean).join(" · "),
    plate: f.plate_type ? `На столе: ${f.plate_type}` : null,
    frame: frameFile ? { key: frameFile.key, at: frameFile.at } : null,
    frameAge: age == null ? null : age < 60 ? `снимок ${age}${NB}с назад` : `снимок ${Math.round(age / 60)}${NB}мин назад`,
    verdict,
    frameOpen: verdict?.status !== "empty",  // an empty verdict keeps the frame a tap away
    remember: verdict && verdict.status !== "empty" && verdict.plateType
      ? { action: "plateref", values: { plate_type: verdict.plateType }, label: REMEMBER_LABEL } : null,
  };
}

/* The empty-plate check's verdict (plan 2026-12-04-plate-check), the same words as the Telegram question.
 * Advisory: the start is still only the press on the service's button. */
const VERDICT_TEXT = { empty: "Стол пуст ✓ (по снимку)", occupied: "⚠️ На столе что-то есть", unsure: "Проверить стол не удалось" };
export const REMEMBER_LABEL = "Стол пуст, запомнить";

function verdictOf(check) {
  if (!check || typeof check !== "object" || !VERDICT_TEXT[check.status]) return null;
  return { status: check.status, text: VERDICT_TEXT[check.status],
    plateType: typeof check.plate_type === "string" && check.plate_type ? check.plate_type : null };
}

/* The v3 sheet: the line under its buttons, the chip over the bed frame, and the buttons with the service's first
 * one (the start or the stop itself) last, on the right, primary. Each keeps its own index for the press. */
export const CONFIRM_FOOTER = "Кнопки те же, что в Telegram. Старт только по нажатию.";

export function frameChip(age, verdict = null) {
  if (verdict) return age ? `${verdict.text} · ${age}` : verdict.text;
  return age ? `Стол пуст? ${age.charAt(0).toUpperCase()}${age.slice(1)}` : "Стол пуст?";
}

export function confirmButtons(labels) {
  const all = (labels || []).map((label, index) => ({ label, index, primary: index === 0 }));
  return [...all.slice(1), ...all.slice(0, 1)];
}

/* The answer of "capabilities" (JSON text) as the sheet lists it, else null. */
export function capabilitiesOf(text) {
  let caps;
  try {
    caps = JSON.parse(text);
  } catch {
    return null;
  }
  if (!caps || typeof caps !== "object") return null;
  const p = caps.printer || {};
  const groups = [["read", "Смотреть"], ["change", "Менять"], ["destructive", "Опасное (нужно подтверждение)"]];
  return {
    line: [p.model, p.ams_units ? `AMS: ${p.ams_units} × ${p.ams_slots}` : "без AMS, внешняя катушка",
      `камера ${p.camera}`, `носитель ${p.storage}`].filter(Boolean).join(" · "),
    unverified: p.unverified?.length ? `Не проверено на живом принтере: ${p.unverified.join(", ")}` : null,
    groups: groups.map(([key, title]) => ({ title, rows: (caps.tools || []).filter((t) => t.class === key).map((t) => [t.name, t.summary]) })),
    buttons: (caps.buttons || []).map((b) => [b.label, b.what]),
  };
}
