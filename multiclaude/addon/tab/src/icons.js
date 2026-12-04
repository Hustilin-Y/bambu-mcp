/* A small icon set (design 2026-11-28, 15.7): inline SVG as CSS masks, so no markup is ever injected. Each icon
 * is a .bt-i-<name> class on an empty span, coloured by currentColor. */
const ICONS = {
  camera: "<path d='M4 8h3l2-3h6l2 3h3v11H4z'/><circle cx='12' cy='13' r='3.5'/>",
  print: "<path d='M7 9V3h10v6M7 17H4v-7h16v7h-3'/><rect x='7' y='14' width='10' height='7'/>",
  image: "<rect x='3' y='5' width='18' height='14' rx='2'/><path d='M3 16l5-5 4 4 3-3 6 6'/>",
  layers: "<path d='M12 3l9 5-9 5-9-5z'/><path d='M3 13l9 5 9-5'/>",
  support: "<path d='M4 20V10M10 20V4M16 20v-8M21 20H3'/>",
  infill: "<rect x='3' y='3' width='18' height='18' rx='2'/><path d='M3 9h18M3 15h18M9 3v18M15 3v18'/>",
  slice: "<circle cx='6' cy='6' r='3'/><circle cx='6' cy='18' r='3'/><path d='M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12'/>",
  pause: "<rect x='6' y='5' width='4' height='14' rx='1'/><rect x='14' y='5' width='4' height='14' rx='1'/>",
  play: "<path d='M7 5l12 7-12 7z'/>",
  stop: "<rect x='6' y='6' width='12' height='12' rx='2'/>",
  spark: "<path d='M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6'/>",
  nozzle: "<path d='M7 3h10v6H7zM9 9h6l-2 6h-2zM12 15v3'/><path d='M8 21h8'/>",
  bed: "<rect x='3' y='12' width='18' height='4' rx='1'/><path d='M7 8c0-2 2-2 2-4M12 8c0-2 2-2 2-4M17 8c0-2 2-2 2-4'/>",
  cube: "<path d='M12 3l8 4.5v9L12 21l-8-4.5v-9z'/><path d='M4 7.5l8 4.5 8-4.5M12 12v9'/>",
  // a model's source in «Модели» (from legacy-print.js)
  server: "<rect x='4' y='4' width='16' height='6' rx='1'/><rect x='4' y='14' width='16' height='6' rx='1'/><path d='M8 7h.01M8 17h.01'/>",
  pc: "<rect x='3' y='4' width='18' height='12' rx='1'/><path d='M8 20h8M12 16v4'/>",
  job: "<path d='M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01'/>",
  drop: "<path d='M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z'/>",
  // «Склад» v3: the search field, the sort chip and the chosen sort
  search: "<circle cx='11' cy='11' r='6.5'/><path d='M16 16l4.5 4.5'/>",
  sort: "<path d='M7 4v16M3.5 16.5L7 20l3.5-3.5M17 20V4M13.5 7.5L17 4l3.5 3.5'/>",
  check: "<path d='M5 12.5l4.5 4.5L19 7.5'/>",
};

export const ICON_NAMES = Object.keys(ICONS);

export const ICON_CSS = Object.entries(ICONS).map(([name, body]) => {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${body}</svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  return `.bambu-tab .bt-i-${name} { -webkit-mask: ${url} center / contain no-repeat; mask: ${url} center / contain no-repeat; }`;
}).join("\n");
