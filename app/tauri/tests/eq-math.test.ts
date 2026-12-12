import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { channelResponseDb, makeAxis } from "../src/eq-math";
import { layout } from "../src/layout";

const golden = JSON.parse(
  readFileSync(new URL("../../shared/golden/eq_curve.json", import.meta.url), "utf8"),
);

describe("response curve", () => {
  it("matches the python reference within 0.01 dB for every golden case", () => {
    expect(golden.cases.length).toBeGreaterThanOrEqual(6);
    for (const c of golden.cases) {
      const bands = c.bands.map((b: number[]) => ({ freq_hz: b[0], gain_db: b[1], q: b[2] }));
      const xo = (a: number[] | null) =>
        a ? { freq_hz: a[0], slope_db_oct: a[1], kind: a[2] } : null;
      const got = channelResponseDb(bands, xo(c.hpf), xo(c.lpf), golden.freqs, golden.fs);
      expect(got.length).toBe(c.response_db.length);
      got.forEach((v, i) => {
        expect(Math.abs(v - c.response_db[i]), `${c.name} @ ${golden.freqs[i]} Hz`).toBeLessThan(0.01);
      });
    }
  });
});

describe("axis", () => {
  const a = makeAxis(layout());
  it("maps the plot edges", () => {
    const p = layout().plot;
    expect(a.freqToX(10.6)).toBeCloseTo(p.x0, 9);
    expect(a.freqToX(28500)).toBeCloseTo(p.x0 + p.w, 9);
    expect(a.gainToY(12)).toBeCloseTo(p.y0, 9);
    expect(a.gainToY(-12)).toBeCloseTo(p.y0 + p.h, 9);
  });
  it("round-trips", () => {
    for (const f of [20, 100, 1000, 12345]) expect(a.xToFreq(a.freqToX(f)) / f).toBeCloseTo(1, 9);
    for (const g of [-12, -4.5, 0, 7.3]) expect(a.yToGain(a.gainToY(g))).toBeCloseTo(g, 9);
  });
});
