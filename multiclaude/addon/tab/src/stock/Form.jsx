import { cls } from "../ui/cls.js";
import { PALETTE, fullSpool } from "./stock.js";

/* A titled group of controls. A <div>, not a <label>: a label would pass a tap on its title to the first
 * palette button. */
function Group({ title, children }) {
  return (
    <div class="bt-group" role="group" aria-label={title}>
      <span class="bt-field-label">{title}</span>
      {children}
    </div>
  );
}

function Input({ draft, name, set, ...rest }) {
  return <input class="bt-input" value={draft[name] ?? ""} onInput={(e) => set({ [name]: e.currentTarget.value })} {...rest} />;
}

/* A spool's fields, new or existing: material, colour (palette, own colour, name), brand, the grams left
 * (existing only, with «Полная катушка»), price, net weight. draft is the caller's, set(patch) changes it.
 * onMaterial(key) lets a new spool take that material's defaults. */
export function SpoolFields({ draft, set, materials, existing, symbol, onMaterial }) {
  const hex = (draft.color_hex || "").toUpperCase();
  return (
    <>
      <Group title="Материал">
        <select class="bt-input" aria-label="Материал" value={draft.material}
          onChange={(e) => (onMaterial ? onMaterial(e.currentTarget.value) : set({ material: e.currentTarget.value }))}>
          {existing && !draft.material ? <option value="">без пресета</option> : null}
          {(materials || []).map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
        </select>
      </Group>
      <Group title="Цвет">
        <div class="bt-palette">
          {PALETTE.map((p) => (
            <button type="button" key={p.hex} class={cls("bt-pick", hex === p.hex && "bt-pick-on")} style={{ background: p.hex }}
              aria-label={p.name} title={p.name} aria-pressed={String(hex === p.hex)}
              onClick={() => set({ color_hex: p.hex, color_name: p.name })} />
          ))}
        </div>
        <div class="bt-line">
          <input type="color" class="bt-color" aria-label="Свой цвет" value={(draft.color_hex || "#FFFFFF").toLowerCase()}
            onInput={(e) => set({ color_hex: e.currentTarget.value.toUpperCase() })} />
          <Input draft={draft} name="color_name" set={set} placeholder="Название цвета" maxLength={40} aria-label="Название цвета" />
        </div>
      </Group>
      <Group title="Бренд">
        <Input draft={draft} name="brand" set={set} placeholder="Бренд" maxLength={40} aria-label="Бренд" />
      </Group>
      {existing ? (
        <Group title="Осталось, г">
          <div class="bt-line">
            <Input draft={draft} name="remaining_g" set={set} inputMode="numeric" aria-label="Осталось, г" />
            <button type="button" class="bt-button bt-button-plain" onClick={() => set(fullSpool(draft))}>Полная катушка</button>
          </div>
        </Group>
      ) : null}
      <Group title={`Цена${symbol ? `, ${symbol}` : ""}`}>
        <Input draft={draft} name="price" set={set} inputMode="decimal" placeholder="0" aria-label="Цена" />
      </Group>
      <Group title="Вес нетто, г">
        <Input draft={draft} name="net_g" set={set} inputMode="numeric" placeholder="1000" aria-label="Вес нетто, г" />
      </Group>
    </>
  );
}
