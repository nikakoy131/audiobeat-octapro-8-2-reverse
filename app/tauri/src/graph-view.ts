// Canvas EQ graph + readout (contracts/eq-graph-ui.md). Interaction rules live in eq-graph.ts,
// maths in eq-math.ts; this file only draws and wires pointer/keyboard events to the engine.
import { call, eqFlush, eqSetBandCoalesced } from "./engine";
import {
  arrowStep, Drag, dragTo, hitTest, nextBand, parseField, wheelQ, type Band,
} from "./eq-graph";
import { channelResponseDb, makeAxis, type CrossoverParams } from "./eq-math";
import { layout, type Rect } from "./layout";
import { metrics } from "./metrics";

interface Crossover { freq_hz: number; slope_db_oct: number | string; type: string | number }
interface ChannelState {
  ch: number;
  eq: Band[];
  hpf: Crossover;
  lpf: Crossover;
  eq_bypass: boolean | null;
}
interface WriteResult { applied: { freq_hz: number; gain_db: number; q: number } }

const L = layout();
const AX = makeAxis(L);
const C = L.colors;
const TYPE_CODES: Record<string, number> = { lr: 0, bessel: 1, butterworth: 2 };
const FREQS: number[] = Array.from({ length: 400 }, (_, i) =>
  L.axis.freq_min_hz * (L.axis.freq_max_hz / L.axis.freq_min_hz) ** (i / 399));

function xo(c: Crossover): CrossoverParams | null {
  const slope = Number(c.slope_db_oct);
  const kind = typeof c.type === "number" ? c.type : TYPE_CODES[c.type];
  if (!Number.isFinite(slope) || kind === undefined) return null; // "unknown:<hex>" stays undrawn
  return { freq_hz: c.freq_hz, slope_db_oct: slope, kind };
}

export interface GraphDeps {
  setStatus(text: string): void;
}

export class GraphView {
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly inputs: Record<"band" | "freq" | "gain" | "q", HTMLInputElement>;
  private state: ChannelState | null = null;
  private selected: number | null = null;
  private drag: { band: number; session: Drag } | null = null;
  private channel = 1;

  constructor(parent: HTMLElement, private readonly deps: GraphDeps) {
    const g = L.regions.graph;
    this.canvas = document.createElement("canvas");
    this.canvas.id = "graph-canvas";
    place(this.canvas, g);
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.round(g.w * dpr);
    this.canvas.height = Math.round(g.h * dpr);
    parent.appendChild(this.canvas);
    this.ctx = this.canvas.getContext("2d")!;
    this.ctx.scale(dpr, dpr);
    this.ctx.translate(-g.x, -g.y); // draw in window coordinates (layout.json)
    this.inputs = this.buildReadout(parent);
    this.canvas.addEventListener("mousedown", (e) => this.onDown(e));
    window.addEventListener("mousemove", (e) => this.onMove(e));
    window.addEventListener("mouseup", () => void this.onUp());
    this.canvas.addEventListener("wheel", (e) => this.onWheel(e), { passive: false });
    window.addEventListener("keydown", (e) => this.onKey(e));
    this.draw();
  }

  async loadChannel(ch: number): Promise<void> {
    this.channel = ch;
    this.selected = null;
    try {
      this.state = await call<ChannelState>("channel.read", { ch });
      this.deps.setStatus(`channel ${ch} read`);
      metrics.ready();
    } catch (e) {
      this.deps.setStatus(`channel.read failed: ${(e as { message?: string }).message ?? e}`);
    }
    this.updateReadout();
    this.draw();
  }

  /** Re-read the current channel (after a reconnect); never replays writes. */
  reload(): Promise<void> {
    return this.loadChannel(this.channel);
  }

  clear(): void {
    this.state = null;
    this.selected = null;
    this.draw();
  }

  // --- readout ------------------------------------------------------------------------------

  private buildReadout(parent: HTMLElement) {
    const f = L.readout_fields;
    const mk = (tag: string, r: Rect, cls: string): HTMLElement => {
      const el = document.createElement(tag);
      el.className = cls;
      place(el, r);
      parent.appendChild(el);
      return el;
    };
    const btn = (r: Rect, text: string, dir: 1 | -1) => {
      const b = mk("button", r, "ro-btn") as HTMLButtonElement;
      b.textContent = text;
      b.addEventListener("click", () => this.selectBand(nextBand(this.selected ?? (dir === 1 ? 31 : 1), dir)));
    };
    btn(f.band_prev, "◀", -1);
    btn(f.band_next, "▶", 1);
    const input = (r: Rect, kind: "band" | "freq" | "gain" | "q", label: string) => {
      if (kind !== "band") {
        const lab = mk("div", { x: r.x, y: r.y - 18, w: r.w, h: 16 }, "ro-label");
        lab.textContent = label;
      }
      const el = mk("input", r, "ro-input") as HTMLInputElement;
      el.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") el.blur();
      });
      el.addEventListener("change", () => void this.onField(kind, el));
      return el;
    };
    return {
      band: input(f.band_field, "band", ""),
      freq: input(f.freq_field, "freq", "Freq (Hz)"),
      gain: input(f.gain_field, "gain", "Gain (dB)"),
      q: input(f.q_field, "q", "Q"),
    };
  }

  private updateReadout(): void {
    const b = this.band();
    this.inputs.band.value = b ? String(b.band) : "";
    this.inputs.freq.value = b ? String(b.freq_hz) : "";
    this.inputs.gain.value = b ? b.gain_db.toFixed(1) : "";
    this.inputs.q.value = b ? b.q.toFixed(1) : "";
  }

  private async onField(kind: "band" | "freq" | "gain" | "q", el: HTMLInputElement): Promise<void> {
    const v = parseField(kind, el.value);
    if (v === null) {
      this.updateReadout();
      return;
    }
    if (kind === "band") {
      this.selectBand(v);
      return;
    }
    const b = this.band();
    if (!b) return;
    const next = { ...b, [kind === "freq" ? "freq_hz" : kind === "gain" ? "gain_db" : "q"]: v };
    await this.write(next);
  }

  // --- model --------------------------------------------------------------------------------

  private band(): Band | null {
    if (!this.state || this.selected === null) return null;
    return this.state.eq.find((b) => b.band === this.selected) ?? null;
  }

  private selectBand(n: number): void {
    this.selected = n;
    this.updateReadout();
    this.draw();
  }

  private setBand(next: Band): void {
    if (!this.state) return;
    const i = this.state.eq.findIndex((b) => b.band === next.band);
    if (i >= 0) this.state.eq[i] = next;
  }

  /** Write one band now (typed values, wheel, keys) and adopt the quantised values. */
  private async write(next: Band): Promise<void> {
    this.setBand(next);
    this.updateReadout();
    this.draw();
    try {
      const r = await call<WriteResult>("eq.set_band", {
        ch: this.channel, band: next.band, freq_hz: next.freq_hz, gain_db: next.gain_db, q: next.q,
      });
      this.adopt(next.band, r);
    } catch (e) {
      this.deps.setStatus(`write failed: ${(e as { message?: string }).message ?? e}`);
    }
  }

  private adopt(band: number, r: WriteResult): void {
    this.setBand({ band, ...r.applied });
    this.updateReadout();
    this.draw();
  }

  // --- pointer / keyboard -------------------------------------------------------------------

  private pos(e: MouseEvent): [number, number] {
    const r = this.canvas.getBoundingClientRect();
    return [e.clientX - r.left + L.regions.graph.x, e.clientY - r.top + L.regions.graph.y];
  }

  private onDown(e: MouseEvent): void {
    if (!this.state) return;
    const [x, y] = this.pos(e);
    const hit = hitTest(this.state.eq, x, y, AX);
    if (hit === null) return;
    this.selected = hit;
    this.drag = { band: hit, session: new Drag(x, y) };
    metrics.dragStart();
    this.updateReadout();
    this.draw();
  }

  private onMove(e: MouseEvent): void {
    const d = this.drag;
    if (!d || !this.state) return;
    const [x, y] = this.pos(e);
    d.session.move(x, y);
    if (!d.session.moved) return;
    const cur = this.state.eq.find((b) => b.band === d.band)!;
    const p = dragTo(x, y, AX);
    this.setBand({ ...cur, ...p });
    this.updateReadout();
    this.draw();
    metrics.frame();
    void eqSetBandCoalesced(this.channel, d.band, p.freq_hz, p.gain_db, cur.q);
  }

  private async onUp(): Promise<void> {
    const d = this.drag;
    this.drag = null;
    if (!d) return;
    metrics.dragEnd();
    if (!d.session.moved) return; // a click only selects
    metrics.release();
    try {
      const r = (await eqFlush(this.channel, d.band)) as WriteResult | null;
      if (r) this.adopt(d.band, r);
    } catch (e) {
      this.deps.setStatus(`write failed: ${(e as { message?: string }).message ?? e}`);
    }
  }

  private onWheel(e: WheelEvent): void {
    const b = this.band();
    if (!b) return;
    e.preventDefault();
    void this.write({ ...b, q: wheelQ(b.q, Math.sign(e.deltaY)) });
  }

  private onKey(e: KeyboardEvent): void {
    const b = this.band();
    if (!b || !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown"].includes(e.key)) return;
    e.preventDefault();
    void this.write(arrowStep(b, e.key));
  }

  // --- drawing ------------------------------------------------------------------------------

  draw(): void {
    const c = this.ctx;
    const g = L.regions.graph;
    c.clearRect(g.x, g.y, g.w, g.h);
    c.fillStyle = C.panel;
    c.fillRect(g.x, g.y, g.w, g.h);
    this.drawPlot(c);
    if (!this.state) return;
    const bypass = this.state.eq_bypass === true;
    this.drawCurve(c, bypass);
    this.drawMarkers(c);
    if (bypass) {
      c.fillStyle = "rgba(255,255,255,0.18)";
      c.font = "bold 64px system-ui, sans-serif";
      c.textAlign = "center";
      c.fillText("EQ Pass", AX.x0 + AX.w / 2, AX.y0 + AX.h / 2 + 22);
    }
  }

  private drawPlot(c: CanvasRenderingContext2D): void {
    c.fillStyle = C.data;
    c.fillRect(AX.x0, AX.y0, AX.w, AX.h);
    c.strokeStyle = C.grid;
    c.fillStyle = C.label;
    c.font = "12px system-ui, sans-serif";
    c.lineWidth = 1;
    c.textAlign = "center";
    L.axis.grid_freqs_hz.forEach((f, i) => {
      const x = Math.round(AX.freqToX(f)) + 0.5;
      c.beginPath();
      c.moveTo(x, AX.y0);
      c.lineTo(x, AX.y0 + AX.h);
      c.stroke();
      c.fillText(L.axis.grid_labels[i], x, AX.y0 + AX.h + 16);
    });
    c.textAlign = "right";
    for (let g = L.axis.gain_max_db; g >= L.axis.gain_min_db; g -= L.axis.grid_gain_step_db) {
      const y = Math.round(AX.gainToY(g)) + 0.5;
      c.strokeStyle = g === 0 ? C.zero_line : C.grid;
      c.beginPath();
      c.moveTo(AX.x0, y);
      c.lineTo(AX.x0 + AX.w, y);
      c.stroke();
      c.fillText(`${g}dB`, AX.x0 - 6, y + 4);
    }
  }

  private drawCurve(c: CanvasRenderingContext2D, dim: boolean): void {
    const s = this.state!;
    const resp = channelResponseDb(s.eq, xo(s.hpf), xo(s.lpf), FREQS);
    c.save();
    c.beginPath();
    c.rect(AX.x0, AX.y0, AX.w, AX.h);
    c.clip();
    c.strokeStyle = C.curve;
    c.globalAlpha = dim ? 0.35 : 1;
    c.lineWidth = L.curve.line_width;
    c.beginPath();
    FREQS.forEach((f, i) => {
      const x = AX.freqToX(f);
      const y = AX.gainToY(resp[i]);
      if (i === 0) c.moveTo(x, y);
      else c.lineTo(x, y);
    });
    c.stroke();
    c.restore();
  }

  private drawMarkers(c: CanvasRenderingContext2D): void {
    const s = this.state!;
    c.font = "bold 12px system-ui, sans-serif";
    c.textAlign = "center";
    for (const b of s.eq) {
      c.fillStyle = b.band === this.selected ? C.point_selected : C.point;
      c.fillText(String(b.band), AX.freqToX(b.freq_hz), AX.gainToY(b.gain_db) + 4);
    }
    const sel = this.band();
    if (!sel) return;
    const x = AX.freqToX(sel.freq_hz);
    const y = AX.gainToY(sel.gain_db);
    const o = L.q_handle.offset;
    c.fillStyle = C.q_handle;
    for (const dir of [-1, 1]) {
      c.beginPath();
      c.moveTo(x + dir * (o + 6), y);
      c.lineTo(x + dir * (o - 2), y - 6);
      c.lineTo(x + dir * (o - 2), y + 6);
      c.closePath();
      c.fill();
    }
    c.fillStyle = C.label;
    c.textAlign = "left";
    c.fillText(`F:${sel.freq_hz}Hz. G:${sel.gain_db.toFixed(1)}dB. Q:${sel.q.toFixed(1)}`, AX.x0 + 8, AX.y0 + 16);
  }
}

function place(el: HTMLElement, r: Rect): void {
  el.style.position = "absolute";
  el.style.left = `${r.x}px`;
  el.style.top = `${r.y}px`;
  el.style.width = `${r.w}px`;
  el.style.height = `${r.h}px`;
}
