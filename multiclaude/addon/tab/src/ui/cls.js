/* Class names joined, the falsy ones left out. */
export const cls = (...names) => names.filter(Boolean).join(" ");
