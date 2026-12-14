// Number formats, unit conversions and typed-value parsing (research.md C9/C11). Pure.
import { layout } from "./layout";
import type { Crossover, EqBand } from "./types";

export const GAIN_MIN = -60;
export const GAIN_MAX = 0;
export const MASTER_MIN = -60;
export const MASTER_MAX = 6;
export const DELAY_MAX_MS = 20.01;
/** HPF OFF = 19.6 Hz (the end stop of both filters); LPF OFF = 20600 Hz (research.md section 3). */
export const FILTER_MIN_HZ = 19.6;
export const FILTER_MAX_HZ = 20600;
export const CM_PER_MS = 34.0;
/** One sample at 48 kHz: the step of the delay boxes (research.md section 2). */
export const DELAY_STEP_MS = 1 / 48;
export const EQ_FREQ_MIN_HZ = 19.7;
export const EQ_FREQ_MAX_HZ = 20600;
export const EQ_Q_MIN = 0.4;
export const EQ_Q_MAX = 15;

export const SLOPES = [6, 12, 18, 24, 30, 36, 42, 48] as const;
export const TYPES: ReadonlyArray<Crossover["type"]> = ["lr", "bessel", "butterworth"];
const TYPE_TEXT: Record<Crossover["type"], string> = { lr: "Link", bessel: "Bessel", butterworth: "Butter" };

export const clamp = (v: number, lo: number, hi: number): number => Math.min(hi, Math.max(lo, v));
export const snap01 = (v: number): number => Math.round(v * 10) / 10;

/** `toFixed` without the "-0.0" artefact. */
function fixed(v: number, digits: number): string {
  const s = v.toFixed(digits);
  return Number(s) === 0 ? (0).toFixed(digits) : s;
}

export const fmtOneDecimal = (v: number): string => fixed(v, 1);
export const fmtGain = (db: number): string => (db <= GAIN_MIN ? "OFF" : fixed(db, 1));
export const fmtMaster = (db: number): string => (db <= MASTER_MIN ? "OFF" : `${fixed(db, 1)}dB`);
export const fmtPhase = (inverted: boolean): string => (inverted ? "180°" : "0°");
export const fmtSlope = (db: number): string => `${db}dB`;
export const fmtType = (t: Crossover["type"]): string => TYPE_TEXT[t];

export function fmtFilterFreq(hz: number, kind: "hpf" | "lpf"): string {
  if (kind === "hpf" && hz <= FILTER_MIN_HZ + 0.005) return "OFF";
  if (kind === "lpf" && hz >= FILTER_MAX_HZ - 0.005) return "OFF";
  return `${fixed(hz, 1)}Hz`;
}

/** Table Freq row: one decimal below 1000 Hz, integer above. */
export const fmtEqFreq = (hz: number): string => (hz < 1000 ? fixed(hz, 1) : String(Math.round(hz)));

export function captionText(b: EqBand): string {
  return `F:${fixed(b.freq_hz, 1)}Hz. G:${fixed(b.gain_db, 1)}dB. Q:${fixed(b.q, 1)}`;
}

export const cmToMs = (cm: number): number => cm / CM_PER_MS;
export const msToCm = (ms: number): number => ms * CM_PER_MS;
export const inchPerMs = (): number => layout().car.inch_per_ms;

export function fmtDelay(ms: number, unit: "ms" | "cm" | "inch", inchPerMsValue = inchPerMs()): string {
  if (unit === "ms") return fixed(ms, 3);
  if (unit === "cm") return fixed(msToCm(ms), 2);
  return fixed(ms * inchPerMsValue, 2);
}

function num(text: string): number | null {
  const t = text.trim();
  if (t === "") return null;
  const v = Number(t);
  return Number.isFinite(v) ? v : null;
}

/** Typed delay in the current unit -> ms, clamped to 0..20.01; null when not a number. */
export function parseDelay(text: string, unit: "ms" | "cm" | "inch", inchPerMsValue = inchPerMs()): number | null {
  const v = num(text);
  if (v === null) return null;
  const ms = unit === "ms" ? v : unit === "cm" ? cmToMs(v) : v / inchPerMsValue;
  return clamp(ms, 0, DELAY_MAX_MS);
}

export function parseGain(text: string): number | null {
  if (text.trim().toLowerCase() === "off") return GAIN_MIN;
  const v = num(text);
  return v === null ? null : clamp(snap01(v), GAIN_MIN, GAIN_MAX);
}

export function parseMaster(text: string): number | null {
  if (text.trim().toLowerCase() === "off") return MASTER_MIN;
  const v = num(text.replace(/db$/i, ""));
  return v === null ? null : clamp(snap01(v), MASTER_MIN, MASTER_MAX);
}

export function parseFilterFreq(text: string, kind: "hpf" | "lpf"): number | null {
  if (text.trim().toLowerCase() === "off") return kind === "hpf" ? FILTER_MIN_HZ : FILTER_MAX_HZ;
  const v = num(text.replace(/hz$/i, ""));
  return v === null ? null : clamp(Math.round(v * 100) / 100, FILTER_MIN_HZ, FILTER_MAX_HZ);
}
