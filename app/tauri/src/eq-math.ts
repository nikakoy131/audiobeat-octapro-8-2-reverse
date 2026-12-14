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

// HPF/LPF: the ORIGINAL app's drawing model (octapro.protocol.response documents it): one RBJ
// biquad at a fixed corner w0 = pi/2 with a Q by type, dB scaled by slope/12, a linear
// template-to-frequency map (w/w0 = 1 + log10(f/fc)/0.7785) on a 512-point 10.6 Hz..28.5 kHz
// grid, OFF drawn flat. It is how the original draws a crossover, not the amp's DSP response.
export const PLOT_F_MIN = 10.6;
export const PLOT_F_MAX = 28500;
const PLOT_POINTS = 512;
export const HPF_OFF_MAX_HZ = 19.7;
export const LPF_OFF_MIN_HZ = 20600;
const TYPE_Q = [0.64, 0.72, 0.67]; // Linkwitz-Riley, Bessel, Butterworth
const CENTRE = 256;
const PHI_DC = 3.764943479771468e-5;
const PHI_NYQUIST = 3.9999623505652027;

const PLOT_GRID: number[] = Array.from(
  { length: PLOT_POINTS },
  (_, i) => PLOT_F_MIN * (PLOT_F_MAX / PLOT_F_MIN) ** (i / (PLOT_POINTS - 1)),
);
const LOG_GRID = PLOT_GRID.map(Math.log);
const templates = new Map<number, number[]>();

function template(kind: number, highPass: boolean): number[] {
  const key = kind * 2 + (highPass ? 1 : 0);
  let out = templates.get(key);
  if (!out) {
    const al = 1 / (2 * (TYPE_Q[kind] ?? TYPE_Q[BUTTERWORTH]));
    const b = highPass ? [0.5, -1, 0.5] : [0.5, 1, 0.5];
    const a = [1 + al, 0, 1 - al];
    const mag = (c: number[], phi: number) =>
      (c[0] + c[1] + c[2]) ** 2 - (c[0] * c[1] + 4 * c[0] * c[2] + c[1] * c[2]) * phi + c[0] * c[2] * phi * phi;
    out = [];
    for (let i = 0; i <= 2 * CENTRE; i++) {
      const k = i <= CENTRE ? ((i - 140) / 116) * 256 : 256 + ((i - CENTRE) / 116) * 256;
      const phi = k < 0 ? PHI_DC : k > 512 ? PHI_NYQUIST : 4 * Math.sin((Math.PI * k) / 1024) ** 2;
      out.push(10 * Math.log10(Math.max(mag(b, phi), 1e-30)) - 10 * Math.log10(mag(a, phi)));
    }
    templates.set(key, out);
  }
  return out;
}

/** First index of PLOT_GRID with value >= f (PLOT_POINTS when none). */
function firstAtOrAbove(f: number): number {
  let lo = 0;
  let hi = PLOT_POINTS;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (PLOT_GRID[mid] < f) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function crossoverResponseDb(xo: CrossoverParams, highPass: boolean, freqs: readonly number[]): number[] {
  if (highPass ? xo.freq_hz <= HPF_OFF_MAX_HZ : xo.freq_hz >= LPF_OFF_MIN_HZ) return freqs.map(() => 0);
  const tmpl = template(xo.kind, highPass);
  const edi = firstAtOrAbove(xo.freq_hz);
  const scale = xo.slope_db_oct / 12;
  const plot: number[] = [];
  for (let j = 0; j < PLOT_POINTS; j++) {
    plot.push(tmpl[Math.min(Math.max(CENTRE + j - edi, 0), 2 * CENTRE - 1)] * scale);
  }
  return freqs.map((f) => {
    if (f <= PLOT_GRID[0]) return plot[0];
    if (f >= PLOT_GRID[PLOT_POINTS - 1]) return plot[PLOT_POINTS - 1];
    const lf = Math.log(f);
    let lo = 0;
    let hi = PLOT_POINTS - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (LOG_GRID[mid] <= lf) lo = mid;
      else hi = mid;
    }
    const t = (lf - LOG_GRID[lo]) / (LOG_GRID[lo + 1] - LOG_GRID[lo]);
    return plot[lo] + (plot[lo + 1] - plot[lo]) * t;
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
