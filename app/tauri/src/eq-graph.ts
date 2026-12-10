// Interaction rules of the EQ graph (contracts/eq-graph-ui.md): pure functions, no DOM.
import type { Axis } from "./eq-math";

export interface Band {
  band: number; // 1..31
  freq_hz: number;
  gain_db: number;
  q: number;
}

export const GAIN_MIN = -12;
export const GAIN_MAX = 12;
export const FREQ_MIN = 20;
export const FREQ_MAX = 20600;
export const Q_MIN = 0.4;
export const Q_MAX = 20;
export const HIT_RADIUS = 10;
const MOVE_THRESHOLD_PX = 3;

const snap01 = (v: number) => Math.round(v * 10) / 10;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export const clampGain = (g: number) => clamp(g, GAIN_MIN, GAIN_MAX);
export const clampFreq = (f: number) => clamp(f, FREQ_MIN, FREQ_MAX);
export const clampQ = (q: number) => clamp(q, Q_MIN, Q_MAX);

/** Band whose marker is within the hit radius; the highest band number wins (drawn on top). */
export function hitTest(bands: readonly Band[], x: number, y: number, ax: Axis, radius = HIT_RADIUS): number | null {
  let best: number | null = null;
  for (const b of bands) {
    const d = Math.hypot(ax.freqToX(b.freq_hz) - x, ax.gainToY(b.gain_db) - y);
    if (d <= radius && (best === null || b.band > best)) best = b.band;
  }
  return best;
}

/** Gain and frequency for a pointer position: gain snapped to 0.1 dB, freq rounded to 1 Hz. */
export function dragTo(x: number, y: number, ax: Axis): { freq_hz: number; gain_db: number } {
  return {
    freq_hz: clampFreq(Math.round(ax.xToFreq(x))),
    gain_db: clampGain(snap01(ax.yToGain(y))),
  };
}

/** Pointer-down to pointer-up bookkeeping: a click that never moved writes nothing. */
export class Drag {
  moved = false;
  constructor(
    private readonly sx: number,
    private readonly sy: number,
  ) {}
  move(x: number, y: number): void {
    if (Math.hypot(x - this.sx, y - this.sy) >= MOVE_THRESHOLD_PX) this.moved = true;
  }
}

/** direction < 0 = wheel up = narrower (Q x 1.1); > 0 = wheel down (Q / 1.1). */
export function wheelQ(q: number, direction: number): number {
  const next = direction < 0 ? q * 1.1 : q / 1.1;
  return clampQ(snap01(next));
}

export function arrowStep(b: Band, key: string): Band {
  const r = { ...b };
  switch (key) {
    case "ArrowUp": r.gain_db = clampGain(snap01(b.gain_db + 0.1)); break;
    case "ArrowDown": r.gain_db = clampGain(snap01(b.gain_db - 0.1)); break;
    case "ArrowRight": r.freq_hz = clampFreq(Math.round(b.freq_hz * 2 ** (1 / 24))); break;
    case "ArrowLeft": r.freq_hz = clampFreq(Math.round(b.freq_hz / 2 ** (1 / 24))); break;
    case "PageUp": r.q = clampQ(snap01(b.q + 0.1)); break;
    case "PageDown": r.q = clampQ(snap01(b.q - 0.1)); break;
  }
  return r;
}

/** Value typed into a readout field, clamped and quantised; null when it is not a number. */
export function parseField(kind: "gain" | "freq" | "q" | "band", text: string): number | null {
  const t = text.trim();
  if (t === "") return null;
  const v = Number(t);
  if (!Number.isFinite(v)) return null;
  switch (kind) {
    case "gain": return clampGain(snap01(v));
    case "freq": return clampFreq(Math.round(v));
    case "q": return clampQ(snap01(v));
    case "band": return clamp(Math.round(v), 1, 31);
  }
}

export function nextBand(band: number, dir: 1 | -1): number {
  return ((band - 1 + dir + 31) % 31) + 1;
}
