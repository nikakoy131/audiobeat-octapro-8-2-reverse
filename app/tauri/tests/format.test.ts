import { describe, expect, it } from "vitest";
import {
  captionText, cmToMs, fmtDelay, fmtEqFreq, fmtFilterFreq, fmtGain, fmtMaster, fmtOneDecimal,
  fmtPhase, fmtSlope, fmtType, msToCm, parseDelay, parseFilterFreq, parseGain, parseMaster,
  SLOPES, TYPES,
} from "../src/format";

describe("value formats (research C11)", () => {
  it("channel gain: one decimal, OFF at -60", () => {
    expect(fmtGain(-7)).toBe("-7.0");
    expect(fmtGain(0)).toBe("0.0");
    expect(fmtGain(-12.34)).toBe("-12.3");
    expect(fmtGain(-60)).toBe("OFF");
  });
  it("main volume: dB suffix, OFF at -60", () => {
    expect(fmtMaster(6)).toBe("6.0dB");
    expect(fmtMaster(-3.25)).toBe("-3.3dB");
    expect(fmtMaster(-60)).toBe("OFF");
  });
  it("filter frequency box: one decimal Hz, OFF at the end stop", () => {
    expect(fmtFilterFreq(4000, "hpf")).toBe("4000.0Hz");
    expect(fmtFilterFreq(80, "lpf")).toBe("80.0Hz");
    expect(fmtFilterFreq(19.6, "hpf")).toBe("OFF");
    expect(fmtFilterFreq(19.7, "hpf")).toBe("19.7Hz"); // OFF only at exactly the end stop
    expect(fmtFilterFreq(20, "hpf")).toBe("20.0Hz");
    expect(fmtFilterFreq(20599, "lpf")).toBe("20599.0Hz");
    expect(fmtFilterFreq(20600, "lpf")).toBe("OFF");
    expect(fmtFilterFreq(20600, "hpf")).toBe("20600.0Hz");
    expect(fmtFilterFreq(19.6, "lpf")).toBe("19.6Hz"); // the LPF minimum is not OFF
  });
  it("EQ table cells", () => {
    expect(fmtOneDecimal(1)).toBe("1.0");
    expect(fmtOneDecimal(-0.6)).toBe("-0.6");
    expect(fmtEqFreq(20)).toBe("20.0");
    expect(fmtEqFreq(31.5)).toBe("31.5");
    expect(fmtEqFreq(999.9)).toBe("999.9");
    expect(fmtEqFreq(1000)).toBe("1000");
    expect(fmtEqFreq(20600)).toBe("20600");
  });
  it("phase, slope, type", () => {
    expect(fmtPhase(false)).toBe("0°");
    expect(fmtPhase(true)).toBe("180°");
    expect(fmtSlope(24)).toBe("24dB");
    expect(SLOPES).toEqual([6, 12, 18, 24, 30, 36, 42, 48]);
    expect(TYPES.map(fmtType)).toEqual(["Link", "Bessel", "Butter"]);
  });
  it("graph caption", () => {
    expect(captionText({ band: 1, freq_hz: 20, gain_db: 0, q: 4.3 })).toBe("F:20.0Hz. G:0.0dB. Q:4.3");
  });
});

describe("delay units (research C9/C11)", () => {
  const inch = 34.0 / 2.54;
  it("ms 3 decimals, cm and inch 2 decimals", () => {
    expect(fmtDelay(1.512, "ms", inch)).toBe("1.512");
    expect(fmtDelay(0.0441, "cm", inch)).toBe("1.50");
    expect(fmtDelay(1, "inch", inch)).toBe("13.39");
    expect(fmtDelay(0, "ms", inch)).toBe("0.000");
  });
  it("conversions use 34.0 cm per ms", () => {
    expect(cmToMs(1.5)).toBeCloseTo(0.04412, 5);
    expect(msToCm(1)).toBe(34);
  });
  it("typed values convert to ms and clamp to 0..20.01", () => {
    expect(parseDelay("1.5", "cm", inch)).toBeCloseTo(1.5 / 34, 9);
    expect(parseDelay("0.5", "inch", inch)).toBeCloseTo(0.5 / inch, 9);
    expect(parseDelay("25", "ms", inch)).toBe(20.01);
    expect(parseDelay("-3", "ms", inch)).toBe(0);
    expect(parseDelay("abc", "ms", inch)).toBeNull();
    expect(parseDelay("", "ms", inch)).toBeNull();
  });
});

describe("typed values", () => {
  it("gain: clamp -60..0, snap 0.1, OFF = -60", () => {
    expect(parseGain("-7.5")).toBe(-7.5);
    expect(parseGain("-7.46")).toBe(-7.5);
    expect(parseGain("5")).toBe(0);
    expect(parseGain("-80")).toBe(-60);
    expect(parseGain("off")).toBe(-60);
    expect(parseGain("x")).toBeNull();
  });
  it("master: clamp -60..6, accepts the dB suffix", () => {
    expect(parseMaster("3")).toBe(3);
    expect(parseMaster("6.0dB")).toBe(6);
    expect(parseMaster("9")).toBe(6);
    expect(parseMaster("-99")).toBe(-60);
    expect(parseMaster("nope")).toBeNull();
  });
  it("filter frequency: 19.6..20600, accepts Hz suffix and OFF", () => {
    expect(parseFilterFreq("80", "hpf")).toBe(80);
    expect(parseFilterFreq("4000.0Hz", "lpf")).toBe(4000);
    expect(parseFilterFreq("5", "hpf")).toBe(19.6);
    expect(parseFilterFreq("20", "hpf")).toBe(20);
    expect(parseFilterFreq("12345.67", "lpf")).toBe(12345.67);
    expect(parseFilterFreq("99999", "lpf")).toBe(20600);
    expect(parseFilterFreq("off", "hpf")).toBe(19.6);
    expect(parseFilterFreq("off", "lpf")).toBe(20600);
    expect(parseFilterFreq("", "lpf")).toBeNull();
  });
});
