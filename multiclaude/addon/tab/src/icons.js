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
};

export const ICON_NAMES = Object.keys(ICONS);

export const ICON_CSS = Object.entries(ICONS).map(([name, body]) => {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${body}</svg>`;
  const url = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
  return `.bambu-tab .bt-i-${name} { -webkit-mask: ${url} center / contain no-repeat; mask: ${url} center / contain no-repeat; }`;
}).join("\n");
