// Pixel <-> value scales of the faders and sliders (research.md C11, layout.json "scales").
import { clamp, snap01 } from "./format";
import { layout } from "./layout";

type Track = { y_top: number; y_bottom: number; db_top: number; db_bottom: number };

function dbToY(t: Track, db: number): number {
  const d = clamp(db, t.db_bottom, t.db_top);
  return t.y_top + ((t.y_bottom - t.y_top) * (t.db_top - d)) / (t.db_top - t.db_bottom);
}

function yToDb(t: Track, y: number): number {
  const yy = clamp(y, t.y_top, t.y_bottom);
  return snap01(t.db_top - ((t.db_top - t.db_bottom) * (yy - t.y_top)) / (t.y_bottom - t.y_top));
}

export const faderDbToY = (db: number): number => dbToY(layout().scales.fader, db);
export const faderYToDb = (y: number): number => yToDb(layout().scales.fader, y);
export const mainDbToY = (db: number): number => dbToY(layout().scales.main_fader, db);
export const mainYToDb = (y: number): number => yToDb(layout().scales.main_fader, y);
export const eqSliderDbToY = (db: number): number => dbToY(layout().scales.eq_slider, db);
export const eqSliderYToDb = (y: number): number => yToDb(layout().scales.eq_slider, y);

/** Filter sliders are LINEAR in Hz from 19.6 to 20600 (research.md section 3), not logarithmic. */
export function xoverHzToX(kind: "hpf" | "lpf", hz: number): number {
  const sc = layout().scales.xover_slider;
  const s = sc[kind];
  const f = clamp(hz, sc.hz_min, sc.hz_max);
  return s.x0 + ((s.x1 - s.x0) * (f - sc.hz_min)) / (sc.hz_max - sc.hz_min);
}

/** Slider position to Hz; not rounded (the original sends the raw value while dragging). */
export function xoverXToHz(kind: "hpf" | "lpf", x: number): number {
  const sc = layout().scales.xover_slider;
  const s = sc[kind];
  const frac = clamp((x - s.x0) / (s.x1 - s.x0), 0, 1);
  return sc.hz_min + (sc.hz_max - sc.hz_min) * frac;
}
