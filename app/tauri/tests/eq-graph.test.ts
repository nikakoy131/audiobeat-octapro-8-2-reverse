import { describe, expect, it } from "vitest";
import { makeAxis } from "../src/eq-math";
import {
  arrowStep,
  clampFreq,
  clampGain,
  clampQ,
  Drag,
  dragTo,
  hitTest,
  nextBand,
  parseField,
  wheelQ,
  type Band,
} from "../src/views/eq-graph";
import { layout } from "../src/layout";

const ax = makeAxis(layout());
const band = (n: number, f: number, g: number, q = 1): Band => ({ band: n, freq_hz: f, gain_db: g, q });

describe("hit test", () => {
  const bands = [band(3, 1000, 0), band(7, 1000, 0), band(9, 5000, 6)];
  it("hits within the 10 px radius and misses outside", () => {
    const x = ax.freqToX(5000);
    const y = ax.gainToY(6);
    expect(hitTest(bands, x + 6, y + 6, ax)).toBe(9); // 8.5 px
    expect(hitTest(bands, x + 8, y + 8, ax)).toBeNull(); // 11.3 px
  });
  it("the highest band number wins when markers overlap", () => {
    expect(hitTest(bands, ax.freqToX(1000), ax.gainToY(0), ax)).toBe(7);
  });
});

describe("drag", () => {
  it("vertical drag sets gain snapped to 0.1 dB", () => {
    const r = dragTo(ax.freqToX(1000), ax.gainToY(3.04), ax);
    expect(r.gain_db).toBe(3.0);
    expect(dragTo(500, ax.gainToY(-4.46), ax).gain_db).toBe(-4.5);
  });
  it("gain is clamped to +-12", () => {
    expect(dragTo(500, -100, ax).gain_db).toBe(12);
    expect(dragTo(500, 5000, ax).gain_db).toBe(-12);
  });
  it("horizontal drag sets freq rounded to 1 Hz and clamped to 20..20600", () => {
    const f = dragTo(ax.freqToX(1500), 100, ax).freq_hz;
    expect(Number.isInteger(f)).toBe(true);
    expect(Math.abs(f - 1500)).toBeLessThanOrEqual(1);
    expect(dragTo(-500, 100, ax).freq_hz).toBe(20);
    expect(dragTo(5000, 100, ax).freq_hz).toBe(20600);
  });
  it("a click without movement writes nothing", () => {
    const d = new Drag(100, 100);
    expect(d.moved).toBe(false);
    d.move(101, 101);
    expect(d.moved).toBe(false);
    d.move(110, 100);
    expect(d.moved).toBe(true);
  });
});

describe("wheel", () => {
  it("multiplies / divides Q by 1.1 per notch, snapped to 0.1", () => {
    expect(wheelQ(1.0, -1)).toBe(1.1);
    expect(wheelQ(1.1, -1)).toBe(1.2);
    expect(wheelQ(1.0, 1)).toBe(0.9);
    expect(wheelQ(5.0, -1)).toBe(5.5);
  });
  it("clamps to 0.4..20", () => {
    expect(wheelQ(0.4, 1)).toBe(0.4);
    expect(wheelQ(19.5, -1)).toBe(20);
  });
});

describe("keyboard", () => {
  it("up/down change gain by 0.1 dB", () => {
    expect(arrowStep(band(1, 1000, 1.0), "ArrowUp").gain_db).toBe(1.1);
    expect(arrowStep(band(1, 1000, 1.0), "ArrowDown").gain_db).toBe(0.9);
    expect(arrowStep(band(1, 1000, 12), "ArrowUp").gain_db).toBe(12);
  });
  it("left/right change frequency by 1/24 octave", () => {
    const up = arrowStep(band(1, 1000, 0), "ArrowRight").freq_hz;
    expect(up).toBe(Math.round(1000 * 2 ** (1 / 24)));
    const dn = arrowStep(band(1, 1000, 0), "ArrowLeft").freq_hz;
    expect(dn).toBe(Math.round(1000 / 2 ** (1 / 24)));
  });
  it("page up/down change Q by 0.1", () => {
    expect(arrowStep(band(1, 1000, 0, 1.0), "PageUp").q).toBe(1.1);
    expect(arrowStep(band(1, 1000, 0, 1.0), "PageDown").q).toBe(0.9);
  });
});

describe("typed values", () => {
  it("clamps out-of-range numbers", () => {
    expect(parseField("gain", "15")).toBe(12);
    expect(parseField("gain", "-99")).toBe(-12);
    expect(parseField("freq", "5")).toBe(20);
    expect(parseField("freq", "99999")).toBe(20600);
    expect(parseField("q", "100")).toBe(20);
    expect(parseField("q", "0.1")).toBe(0.4);
  });
  it("quantises and rejects junk", () => {
    expect(parseField("gain", "-4.54")).toBe(-4.5);
    expect(parseField("freq", "1000.4")).toBe(1000);
    expect(parseField("gain", "abc")).toBeNull();
    expect(parseField("gain", "")).toBeNull();
  });
  it("clamp helpers", () => {
    expect(clampGain(13)).toBe(12);
    expect(clampFreq(19)).toBe(20);
    expect(clampQ(0.2)).toBe(0.4);
  });
});

describe("band selection", () => {
  it("wraps 31 -> 1 and 1 -> 31", () => {
    expect(nextBand(31, 1)).toBe(1);
    expect(nextBand(1, -1)).toBe(31);
    expect(nextBand(12, 1)).toBe(13);
    expect(nextBand(12, -1)).toBe(11);
  });
  it("a typed band number is clamped to 1..31", () => {
    expect(parseField("band", "0")).toBe(1);
    expect(parseField("band", "40")).toBe(31);
    expect(parseField("band", "12")).toBe(12);
  });
});
