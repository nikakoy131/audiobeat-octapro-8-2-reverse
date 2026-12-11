// Interaction rules of the EQ graph (contracts/eq-graph-ui.md): pure functions, no DOM.
import { BESSEL, BUTTERWORTH, channelResponseDb, LINKWITZ_RILEY, makeAxis, type Axis, type CrossoverParams } from "../eq-math";
import { el } from "../dom";
import { captionText, FILTER_MAX_HZ, FILTER_MIN_HZ, snap01 } from "../format";
import { channelColor, element, layout } from "../layout";
import { metrics } from "../metrics";
import type { Crossover, MixerState } from "../types";
import type { Ctx, View } from "./ctx";
import { localPoint } from "./widgets";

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

// ---------------------------------------------------------------------------------------------
// The view: canvas drawing plus pointer / wheel / keyboard interaction (contracts/mixer-ui.md).

const KIND = { lr: LINKWITZ_RILEY, bessel: BESSEL, butterworth: BUTTERWORTH } as const;
const LABEL_FREQS: Array<[number, string]> = [
  [20, "20Hz"], [50, "50Hz"], [100, "100Hz"], [200, "200Hz"], [300, "300Hz"], [500, "500Hz"],
  [1000, "1KHz"], [2000, "2KHz"], [3000, "3KHz"], [5000, "5KHz"], [10000, "10KHz"], [20000, "20KHz"],
];
const ARROW_HIT = 9;
/** Size of the H/L corner-frequency badge and its distance from the plot's bottom edge. */
export const BADGE = 14;
const BADGE_GAP = 3;

/** Top of the H/L badge: in the bottom strip of the plot, clear of the numerals at the 0 dB line
 *  (deliberate difference from the original, which prints the letter just below that line). */
export const badgeTop = (y0: number, h: number): number => y0 + h - BADGE - BADGE_GAP;
const MIN_ARROW_PX = 12;

/** Bandwidth in octaves of a peaking band with quality factor q. */
export const bandwidthOctaves = (q: number): number => (2 / Math.LN2) * Math.asinh(1 / (2 * q));

/** Pixel x of the left and right arrow handles of a band (-3 dB ends, at least 12 px out). */
export function arrowXs(b: Band, ax: Axis): [number, number] {
  const half = bandwidthOctaves(b.q) / 2;
  const cx = ax.freqToX(b.freq_hz);
  const l = ax.freqToX(b.freq_hz / 2 ** half);
  const r = ax.freqToX(b.freq_hz * 2 ** half);
  return [Math.min(l, cx - MIN_ARROW_PX), Math.max(r, cx + MIN_ARROW_PX)];
}

const xo = (c: Crossover, kind: "hpf" | "lpf"): CrossoverParams | null =>
  (kind === "hpf" ? c.freq_hz <= FILTER_MIN_HZ : c.freq_hz >= FILTER_MAX_HZ)
    ? null
    : { freq_hz: c.freq_hz, slope_db_oct: c.slope_db_oct, kind: KIND[c.type] };

export function mountEqGraph(ctx: Ctx): View & { draw(s: MixerState): void } {
  const L = layout();
  const ax = makeAxis(L);
  const area = { x: 8, y: 60, w: 1018, h: 190 };
  const dpr = Math.max(1, Math.round(window.devicePixelRatio || 1));
  const canvas = el("canvas", { rect: area });
  canvas.width = area.w * dpr;
  canvas.height = area.h * dpr;
  const plot = el("div", { id: "plot", cls: "plot", rect: element("plot") });
  plot.tabIndex = 0;
  const lists: HTMLElement[] = [];
  for (let n = 1; n <= 10; n++) {
    const ch = n;
    const b = el("div", { id: `ch_list_${n}`, cls: "chlist", rect: element(`ch_list_${n}`), text: `CH${n}` });
    b.addEventListener("click", () => ctx.dispatch({ type: "toggle_overlay", ch }));
    lists.push(b);
  }
  ctx.root.append(canvas, plot, ...lists);

  let state: MixerState | null = null;
  const sel = (): { s: MixerState; bands: Band[]; b: Band } | null => {
    if (!state) return null;
    const bands = state.channels[state.selected_ch - 1].eq;
    const b = bands.find((x) => x.band === state!.selected_band);
    return b ? { s: state, bands, b } : null;
  };
  const setBand = (b: Band, commit: boolean): void => {
    if (!state) return;
    ctx.dispatch({ type: "set_band", ch: state.selected_ch, band: b.band, freq_hz: b.freq_hz, gain_db: b.gain_db, q: b.q, commit });
  };

  // --- interaction ---
  let dragging: { band: number; moved: Drag } | null = null;
  plot.addEventListener("pointerdown", (e) => {
    const cur = sel();
    if (!cur || e.button !== 0) return;
    const p = localPoint(e, ctx.root);
    e.preventDefault();
    plot.focus();
    const [lx, rx] = arrowXs(cur.b, ax);
    const by = ax.gainToY(cur.b.gain_db);
    if (Math.abs(p.y - by) <= ARROW_HIT && Math.abs(p.x - lx) <= ARROW_HIT) {
      setBand({ ...cur.b, q: clampQ(snap01(cur.b.q - 0.1)) }, true); // wider
      return;
    }
    if (Math.abs(p.y - by) <= ARROW_HIT && Math.abs(p.x - rx) <= ARROW_HIT) {
      setBand({ ...cur.b, q: clampQ(snap01(cur.b.q + 0.1)) }, true); // narrower
      return;
    }
    const hit = hitTest(cur.bands, p.x, p.y, ax);
    if (hit === null) return;
    ctx.dispatch({ type: "select_band", band: hit });
    dragging = { band: hit, moved: new Drag(p.x, p.y) };
    metrics.dragStart();
    const move = (ev: PointerEvent): void => {
      const d = dragging;
      const c = sel();
      if (!d || !c) return;
      const q = localPoint(ev, ctx.root);
      d.moved.move(q.x, q.y);
      if (!d.moved.moved) return;
      const t = dragTo(q.x, q.y, ax);
      const base = c.bands.find((x) => x.band === d.band) as Band;
      setBand({ ...base, ...t }, false);
    };
    const up = (ev: PointerEvent): void => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      const d = dragging;
      dragging = null;
      metrics.dragEnd();
      const c = sel();
      if (!d || !c || !d.moved.moved) return;
      const q = localPoint(ev, ctx.root);
      const base = c.bands.find((x) => x.band === d.band) as Band;
      setBand({ ...base, ...dragTo(q.x, q.y, ax) }, true);
      metrics.release();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
  plot.addEventListener("wheel", (e) => {
    const cur = sel();
    if (!cur) return;
    e.preventDefault();
    setBand({ ...cur.b, q: wheelQ(cur.b.q, e.deltaY) }, true);
  }, { passive: false });
  plot.addEventListener("keydown", (e) => {
    const cur = sel();
    if (!cur) return;
    if (e.key === "Tab") return;
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown"].includes(e.key)) {
      e.preventDefault();
      setBand(arrowStep(cur.b, e.key), true);
    }
  });

  // --- drawing ---
  function draw(s: MixerState): void {
    const g = canvas.getContext?.("2d") ?? null;
    if (!g) return;
    g.setTransform(dpr, 0, 0, dpr, -area.x * dpr, -area.y * dpr);
    const C = L.colors;
    const { x0, y0, w, h } = ax;
    g.clearRect(area.x, area.y, area.w, area.h);
    g.fillStyle = C.data;
    g.fillRect(x0, y0, w, h);
    g.font = "10px system-ui, sans-serif";
    // grid
    g.lineWidth = 1;
    for (let db = 12; db >= -12; db -= L.axis.grid_db_step) {
      const y = Math.round(ax.gainToY(db)) + 0.5;
      g.strokeStyle = "#6f7780";
      g.beginPath(); g.moveTo(x0, y); g.lineTo(x0 + w, y); g.stroke();
      g.fillStyle = C.label; g.textAlign = "right"; g.textBaseline = "middle";
      g.fillText(`${db}dB`, x0 - 4, y);
    }
    const labelled = new Set(LABEL_FREQS.map(([f]) => f));
    for (const dec of [10, 100, 1000, 10000]) {
      for (let m = 1; m <= 9; m++) {
        const f = m * dec;
        if (f < L.axis.freq_min_hz || f > L.axis.freq_max_hz) continue;
        const x = Math.round(ax.freqToX(f)) + 0.5;
        g.strokeStyle = labelled.has(f) ? "#7d858e" : "#5a626b";
        g.beginPath(); g.moveTo(x, y0); g.lineTo(x, y0 + h); g.stroke();
      }
    }
    g.fillStyle = C.label; g.textAlign = "center"; g.textBaseline = "top";
    for (const [f, t] of LABEL_FREQS) g.fillText(t, ax.freqToX(f), y0 + h + 3);
    // 0 dB line, under the curves
    g.strokeStyle = C.zero_line; g.globalAlpha = 0.7;
    const zy = Math.round(ax.gainToY(0)) + 0.5;
    g.beginPath(); g.moveTo(x0, zy); g.lineTo(x0 + w, zy); g.stroke();
    g.globalAlpha = 1;
    // curves
    const freqs: number[] = [];
    for (let x = 0; x <= w; x += 2) freqs.push(ax.xToFreq(x0 + x));
    const shown = [...new Set([...s.overlay, s.selected_ch])].sort((a, b) => a - b);
    const cur = s.channels[s.selected_ch - 1];
    g.save();
    g.beginPath(); g.rect(x0, y0, w, h); g.clip();
    for (const n of shown) {
      const c = s.channels[n - 1];
      if (c.eq.length === 0) continue;
      const bands = c.eq_bypass ? [] : c.eq;
      const resp = channelResponseDb(bands, xo(c.hpf, "hpf"), xo(c.lpf, "lpf"), freqs);
      g.strokeStyle = channelColor(n);
      g.globalAlpha = c.eq_bypass ? 0.45 : 1;
      g.lineWidth = 1.5;
      g.beginPath();
      resp.forEach((db, i) => {
        const y = ax.gainToY(Math.max(-14, Math.min(14, db)));
        i === 0 ? g.moveTo(x0, y) : g.lineTo(x0 + i * 2, y);
      });
      g.stroke();
    }
    g.restore();
    g.globalAlpha = 1;
    // numerals, arrows, caption of the selected channel
    if (cur.eq.length > 0) {
      g.textAlign = "center"; g.textBaseline = "middle"; g.font = "bold 10px system-ui, sans-serif";
      for (const b of cur.eq) {
        if (b.band === s.selected_band) continue;
        g.fillStyle = "#ffffff";
        g.fillText(String(b.band), ax.freqToX(b.freq_hz), ax.gainToY(b.gain_db));
      }
      const b = cur.eq.find((x) => x.band === s.selected_band);
      if (b) {
        const bx = ax.freqToX(b.freq_hz), by = ax.gainToY(b.gain_db);
        const [lx, rx] = arrowXs(b, ax);
        g.fillStyle = C.arrow;
        g.beginPath(); g.moveTo(lx - 6, by); g.lineTo(lx + 2, by - 5); g.lineTo(lx + 2, by + 5); g.fill();
        g.beginPath(); g.moveTo(rx + 6, by); g.lineTo(rx - 2, by - 5); g.lineTo(rx - 2, by + 5); g.fill();
        g.fillStyle = C.select; g.fillText(String(b.band), bx, by);
        g.textAlign = "left"; g.textBaseline = "top"; g.font = "11px system-ui, sans-serif";
        g.fillStyle = C.label;
        g.fillText(captionText(b), x0 + 6, y0 + 4);
      }
      const bt = badgeTop(y0, h);
      const badge = (letter: string, hz: number): void => {
        const bx = ax.freqToX(hz);
        g.save();
        g.strokeStyle = C.zero_line; g.globalAlpha = 0.35; g.setLineDash([2, 3]);
        g.beginPath(); g.moveTo(Math.round(bx) + 0.5, zy + 4); g.lineTo(Math.round(bx) + 0.5, bt); g.stroke();
        g.restore();
        g.fillStyle = "rgba(0,12,26,0.9)";
        g.fillRect(bx - BADGE / 2, bt, BADGE, BADGE);
        g.strokeStyle = C.zero_line; g.lineWidth = 1;
        g.strokeRect(bx - BADGE / 2 + 0.5, bt + 0.5, BADGE - 1, BADGE - 1);
        g.fillStyle = C.zero_line;
        g.font = "bold 10px system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
        g.fillText(letter, bx, bt + BADGE / 2 + 0.5);
      };
      if (xo(cur.hpf, "hpf")) badge("H", cur.hpf.freq_hz);
      if (xo(cur.lpf, "lpf")) badge("L", cur.lpf.freq_hz);
    }
    if (cur.eq_bypass) {
      g.font = "bold 64px system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
      g.fillStyle = "rgba(120,150,190,0.35)";
      g.fillText("EQ Pass", x0 + w / 2, y0 + h / 2);
    }
  }

  return {
    draw,
    update(s: MixerState): void {
      state = s;
      lists.forEach((b, i) => {
        const on = s.overlay.includes(i + 1) || s.selected_ch === i + 1;
        b.style.background = on ? channelColor(i + 1) : "";
        b.style.color = on ? "#001018" : "";
      });
      draw(s);
    },
  };
}

