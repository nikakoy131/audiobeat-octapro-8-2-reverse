import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { BESSEL, BUTTERWORTH, channelResponseDb, crossoverResponseDb, LINKWITZ_RILEY, makeAxis } from "../src/eq-math";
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

describe("crossover curve = the original app's drawing model", () => {
  const xo = (freq_hz: number, slope_db_oct: number, kind: number) => ({ freq_hz, slope_db_oct, kind });
  // reference values of the model found in the original EXE (pixel fit rms 0.06-0.14 dB)
  const pinned: [boolean, number, number, number, number][] = [
    [true, LINKWITZ_RILEY, 6, 500, -6.1197],
    [true, LINKWITZ_RILEY, 48, 1000, -15.8725],
    [true, LINKWITZ_RILEY, 48, 500, -48.958],
    [true, BESSEL, 48, 1000, -11.7814],
    [true, BUTTERWORTH, 48, 500, -48.1051],
    [false, LINKWITZ_RILEY, 6, 2000, -5.9236],
    [false, LINKWITZ_RILEY, 48, 1000, -15.1467],
    [false, BESSEL, 48, 2000, -45.1785],
    [false, BUTTERWORTH, 48, 4000, -117.2891],
  ];
  it("matches the pinned reference values", () => {
    for (const [hp, kind, slope, f, db] of pinned) {
      const [v] = crossoverResponseDb(xo(1000, slope, kind), hp, [f]);
      expect(Math.abs(v - db), `${hp ? "HPF" : "LPF"} t${kind} ${slope} @ ${f}`).toBeLessThan(0.01);
    }
  });
  it("scales linearly with the slope (no special case above 24 dB, no odd-order change)", () => {
    const f = [150, 400, 1000, 3000];
    for (const kind of [LINKWITZ_RILEY, BESSEL, BUTTERWORTH]) {
      const base = crossoverResponseDb(xo(1000, 6, kind), true, f);
      const got = crossoverResponseDb(xo(1000, 30, kind), true, f);
      got.forEach((v, i) => expect(Math.abs(v - base[i] * 5)).toBeLessThan(1e-9));
    }
  });
  it("is flat beyond 0.1665 fc (HPF) and 6 fc (LPF), and flat when OFF", () => {
    const hp = crossoverResponseDb(xo(1000, 24, LINKWITZ_RILEY), true, [10.6, 50, 150]);
    expect(hp[0]).toBeCloseTo(hp[1], 6);
    expect(hp[1]).toBeCloseTo(hp[2], 6);
    const lp = crossoverResponseDb(xo(1000, 24, LINKWITZ_RILEY), false, [7000, 15000, 28500]);
    expect(lp[0]).toBeCloseTo(lp[2], 6);
    expect(crossoverResponseDb(xo(19.7, 48, LINKWITZ_RILEY), true, [20, 1000])).toEqual([0, 0]);
    expect(crossoverResponseDb(xo(20600, 48, LINKWITZ_RILEY), false, [20, 1000])).toEqual([0, 0]);
    expect(crossoverResponseDb(xo(20, 48, LINKWITZ_RILEY), true, [20])[0]).toBeLessThan(-1);
  });
  it("orders the types at the corner by Q", () => {
    const at = (k: number) => crossoverResponseDb(xo(1000, 48, k), false, [1000])[0];
    expect(at(BESSEL)).toBeGreaterThan(at(BUTTERWORTH));
    expect(at(BUTTERWORTH)).toBeGreaterThan(at(LINKWITZ_RILEY));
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
