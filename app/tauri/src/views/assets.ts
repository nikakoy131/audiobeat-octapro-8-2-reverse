// Our own artwork as inline SVG strings (research.md C16): nothing is traced from or copied out of
// the vendor app. All colours are literal so the strings are self-contained.
const svg = (w: number, h: number, body: string): string =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${body}</svg>`;

/** Neutral round "OP" mark. */
export const logo = (): string =>
  svg(30, 30, `<circle cx="15" cy="15" r="13" fill="none" stroke="#7fb8e8" stroke-width="2"/>` +
    `<text x="15" y="20" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="700" fill="#cfe6fa">OP</text>`);

/** Top-view car: rounded body, windscreen, four wheels. */
export const car = (): string =>
  svg(75, 150, `<rect x="6" y="10" width="63" height="130" rx="24" fill="#5b6f82" stroke="#8aa0b4" stroke-width="2"/>` +
    `<rect x="16" y="38" width="43" height="22" rx="8" fill="#2a3a4a"/>` +
    `<rect x="16" y="96" width="43" height="18" rx="8" fill="#2a3a4a"/>` +
    `<rect x="0" y="26" width="8" height="22" rx="3" fill="#1d2a36"/><rect x="67" y="26" width="8" height="22" rx="3" fill="#1d2a36"/>` +
    `<rect x="0" y="104" width="8" height="22" rx="3" fill="#1d2a36"/><rect x="67" y="104" width="8" height="22" rx="3" fill="#1d2a36"/>`);

const cone = `<path d="M2 6h4l5-4v12l-5-4H2z" fill="#c8d0d8"/>`;
export const speaker = (): string =>
  svg(16, 16, cone + `<path d="M12.5 5.5a3.5 3.5 0 0 1 0 5M14 3.5a6 6 0 0 1 0 9" fill="none" stroke="#c8d0d8" stroke-width="1.2"/>`);
export const speakerMuted = (): string =>
  svg(16, 16, cone.replace("#c8d0d8", "#1997ff") + `<path d="M12 5l4 6M16 5l-4 6" stroke="#1997ff" stroke-width="1.6"/>`);

export const triangleLeft = (): string => svg(10, 12, `<path d="M9 1L1 6l8 5z" fill="#d6dde4"/>`);
export const triangleRight = (): string => svg(10, 12, `<path d="M1 1l8 5-8 5z" fill="#d6dde4"/>`);
export const triangleDown = (): string => svg(10, 6, `<path d="M0 0h10L5 6z" fill="#d6dde4"/>`);

/** Round marker for the car panel; blue when selected. */
export const marker = (selected = false): string =>
  svg(16, 16, `<circle cx="8" cy="8" r="7" fill="${selected ? "#1997ff" : "#b8b0a0"}" stroke="#e8e4da" stroke-width="1"/>` +
    `<circle cx="6" cy="6" r="2.2" fill="#ffffff" opacity="0.6"/>`);

export const check = (): string =>
  svg(14, 14, `<path d="M2 7.5l3.5 3.5L12 3" fill="none" stroke="#1997ff" stroke-width="2"/>`);

/** Dark "x" for the dialog close button (light square behind it comes from the CSS). */
export const closeX = (): string =>
  svg(12, 12, `<path d="M2 2l8 8M10 2l-8 8" stroke="#243447" stroke-width="2.2" stroke-linecap="round"/>`);
export const arrowDown = (): string => svg(12, 16, `<path d="M6 1v11M2 8l4 5 4-5" fill="none" stroke="#ffffff" stroke-width="2"/>`);
export const arrowRight = (): string => svg(16, 12, `<path d="M1 6h11M8 2l5 4-5 4" fill="none" stroke="#ffffff" stroke-width="2"/>`);
export const submenuArrow = (): string => svg(6, 10, `<path d="M1 1l4 4-4 4z" fill="#dfe3e8"/>`);
/** Light tick for menus and boxes on dark backgrounds. */
export const tick = (): string =>
  svg(12, 12, `<path d="M1.5 6.5l3 3L10.5 2.5" fill="none" stroke="#ffffff" stroke-width="2"/>`);

const BAR_H = [4, 7, 10, 13];

/** Four-bar signal glyph with `lit` bars drawn solid (link indicator and Bluetooth scan rows). */
export function barsSvg(lit: number): string {
  const rects = BAR_H.map((h, i) => `<rect x="${i * 4}" y="${14 - h}" width="3" height="${h}" fill="currentColor" opacity="${i < lit ? 1 : 0.28}"/>`);
  return `<svg width="15" height="14" viewBox="0 0 15 14" aria-hidden="true">${rects.join("")}</svg>`;
}
