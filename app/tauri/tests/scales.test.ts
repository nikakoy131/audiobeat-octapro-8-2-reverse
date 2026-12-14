import { describe, expect, it } from "vitest";
import { layout } from "../src/layout";
import {
  eqSliderDbToY, eqSliderYToDb, faderDbToY, faderYToDb, mainDbToY, mainYToDb, xoverHzToX,
  xoverXToHz,
} from "../src/scales";

const S = layout().scales;

describe("fader scales (research C11)", () => {
  it("channel fader: 0 dB at the top, -60 (OFF) at the bottom, linear in dB", () => {
    expect(faderDbToY(0)).toBe(S.fader.y_top);
    expect(faderDbToY(-60)).toBe(S.fader.y_bottom);
    expect(faderDbToY(-30)).toBe((S.fader.y_top + S.fader.y_bottom) / 2);
    expect(faderDbToY(5)).toBe(S.fader.y_top); // clamped
  });
  it("channel fader: y to dB snaps to 0.1 and clamps", () => {
    expect(faderYToDb(S.fader.y_top)).toBe(0);
    expect(faderYToDb(S.fader.y_bottom)).toBe(-60);
    expect(faderYToDb(S.fader.y_top - 50)).toBe(0);
    expect(faderYToDb(S.fader.y_bottom + 50)).toBe(-60);
    const y = faderDbToY(-20);
    expect(faderYToDb(y)).toBeCloseTo(-20, 1);
  });
  it("main fader: +6 at the top, -60 at the bottom", () => {
    expect(mainDbToY(6)).toBe(S.main_fader.y_top);
    expect(mainDbToY(-60)).toBe(S.main_fader.y_bottom);
    expect(mainYToDb(S.main_fader.y_top)).toBe(6);
    expect(mainYToDb(S.main_fader.y_bottom + 10)).toBe(-60);
    expect(mainYToDb(mainDbToY(0))).toBeCloseTo(0, 1);
  });
  it("EQ sliders: +12 top, -12 bottom, 0 in the middle", () => {
    expect(eqSliderDbToY(12)).toBe(S.eq_slider.y_top);
    expect(eqSliderDbToY(-12)).toBe(S.eq_slider.y_bottom);
    expect(eqSliderYToDb((S.eq_slider.y_top + S.eq_slider.y_bottom) / 2)).toBe(0);
    expect(eqSliderYToDb(0)).toBe(12);
  });
  it("filter sliders are LINEAR 19.6..20600 Hz", () => {
    const s = S.xover_slider.hpf;
    expect(xoverHzToX("hpf", 19.6)).toBe(s.x0);
    expect(xoverHzToX("hpf", 20600)).toBe(s.x1);
    const mid = xoverHzToX("hpf", (19.6 + 20600) / 2);
    expect(mid).toBeCloseTo((s.x0 + s.x1) / 2, 6);
    expect(xoverXToHz("hpf", s.x0 - 10)).toBeCloseTo(19.6, 6);
    expect(xoverXToHz("hpf", s.x0 + 5)).toBeCloseTo(19.6 + (20580.4 * 5) / (s.x1 - s.x0), 3); // not rounded
    expect(xoverXToHz("lpf", S.xover_slider.lpf.x1 + 10)).toBe(20600);
    expect(xoverXToHz("lpf", xoverHzToX("lpf", 1000))).toBeGreaterThan(900);
  });
});
