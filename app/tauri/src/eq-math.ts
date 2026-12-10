// Response-curve maths and axis mapping. Port of octapro.protocol.response (golden-tested)
// and of the mapping in app/shared/layout.json.
import type { Layout } from "./layout";

export const FS_DEFAULT = 48000;
export const LINKWITZ_RILEY = 0;
export const BESSEL = 1;
export const BUTTERWORTH = 2;

export interface BandParams {
  freq_hz: number;
  gain_db: number;
  q: number;
}

export interface CrossoverParams {
  freq_hz: number;
  slope_db_oct: number;
  kind: number;
}

export function peakingResponseDb(b: BandParams, freqs: readonly number[], fs = FS_DEFAULT): number[] {
  const a = 10 ** (b.gain_db / 40);
  const w0 = (2 * Math.PI * b.freq_hz) / fs;
  const alpha = Math.sin(w0) / (2 * b.q);
  const cw = Math.cos(w0);
  const bb = [1 + alpha * a, -2 * cw, 1 - alpha * a];
  const dd = [1 + alpha / a, -2 * cw, 1 - alpha / a];
  return freqs.map((f) => {
    const w = (2 * Math.PI * f) / fs;
    const c1 = Math.cos(w);
    const s1 = -Math.sin(w);
    const c2 = Math.cos(2 * w);
    const s2 = -Math.sin(2 * w);
    const mag = (k: number[]) => Math.hypot(k[0] + k[1] * c1 + k[2] * c2, k[1] * s1 + k[2] * s2);
    return 20 * Math.log10(mag(bb) / mag(dd));
  });
}

function factorial(n: number): number {
  let r = 1;
  for (let i = 2; i <= n; i++) r *= i;
  return r;
}

function besselCoeffs(n: number): number[] {
  const c: number[] = [];
  for (let k = 0; k <= n; k++) {
    c.push(factorial(2 * n - k) / (2 ** (n - k) * factorial(k) * factorial(n - k)));
  }
  return c;
}

function besselMag2(n: number, x: number, c: number[]): number {
  let re = 0;
  let im = 0;
  for (let k = 0; k <= n; k++) {
    const t = c[k] * x ** k;
    switch (k % 4) {
      case 0: re += t; break;
      case 1: im += t; break;
      case 2: re -= t; break;
      default: im -= t;
    }
  }
  return re * re + im * im;
}

const x3dbCache = new Map<number, number>();
function besselX3db(n: number): number {
  let v = x3dbCache.get(n);
  if (v === undefined) {
    const c = besselCoeffs(n);
    const target = 2 * c[0] * c[0];
    let lo = 0;
    let hi = 1;
    while (besselMag2(n, hi, c) < target) hi *= 2;
    for (let i = 0; i < 80; i++) {
      const mid = (lo + hi) / 2;
      if (besselMag2(n, mid, c) < target) lo = mid;
      else hi = mid;
    }
    v = (lo + hi) / 2;
    x3dbCache.set(n, v);
  }
  return v;
}

function lowpassRatioDb(ratio: number, order: number, kind: number): number {
  if (kind === BESSEL) {
    const c = besselCoeffs(order);
    return 10 * Math.log10((c[0] * c[0]) / besselMag2(order, ratio * besselX3db(order), c));
  }
  if (kind === LINKWITZ_RILEY && order % 2 === 0) return -10 * Math.log10((1 + ratio ** order) ** 2);
  return -10 * Math.log10(1 + ratio ** (2 * order));
}

export function crossoverResponseDb(xo: CrossoverParams, highPass: boolean, freqs: readonly number[]): number[] {
  const order = Math.max(1, Math.round(xo.slope_db_oct / 6));
  return freqs.map((f) => {
    const r = f / xo.freq_hz;
    return lowpassRatioDb(highPass ? 1 / r : r, order, xo.kind);
  });
}

export function channelResponseDb(
  bands: readonly BandParams[],
  hpf: CrossoverParams | null,
  lpf: CrossoverParams | null,
  freqs: readonly number[],
  fs = FS_DEFAULT,
): number[] {
  const total = new Array<number>(freqs.length).fill(0);
  for (const b of bands) {
    if (b.gain_db === 0) continue;
    peakingResponseDb(b, freqs, fs).forEach((v, i) => (total[i] += v));
  }
  const apply = (xo: CrossoverParams | null, high: boolean) => {
    if (xo) crossoverResponseDb(xo, high, freqs).forEach((v, i) => (total[i] += v));
  };
  apply(hpf, true);
  apply(lpf, false);
  return total;
}

export interface Axis {
  x0: number;
  y0: number;
  w: number;
  h: number;
  freqToX(f: number): number;
  xToFreq(x: number): number;
  gainToY(g: number): number;
  yToGain(y: number): number;
}

export function makeAxis(l: Layout): Axis {
  const p = l.plot;
  const a = l.axis;
  const span = Math.log10(a.freq_max_hz / a.freq_min_hz);
  const gspan = a.gain_max_db - a.gain_min_db;
  return {
    x0: p.x0,
    y0: p.y0,
    w: p.w,
    h: p.h,
    freqToX: (f) => p.x0 + (p.w * Math.log10(f / a.freq_min_hz)) / span,
    xToFreq: (x) => a.freq_min_hz * (a.freq_max_hz / a.freq_min_hz) ** ((x - p.x0) / p.w),
    gainToY: (g) => p.y0 + (p.h * (a.gain_max_db - g)) / gspan,
    yToGain: (y) => a.gain_max_db - (gspan * (y - p.y0)) / p.h,
  };
}
