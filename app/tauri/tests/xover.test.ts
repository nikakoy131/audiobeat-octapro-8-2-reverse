// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { element } from "../src/layout";
import { xoverHzToX } from "../src/scales";
import { mountXover } from "../src/views/xover";
import { connected, dragThrough, mount, q, typeInto, val } from "./views-helpers";

const pick = (m: ReturnType<typeof mount>, id: string, i: number): void => {
  (q(m, id).querySelector(".dd-head") as HTMLElement).click();
  (q(m, id).querySelectorAll(".dd-item")[i] as HTMLElement).click();
};

describe("filter panels", () => {
  it("type drop-down and arrows send one filter write with all three values", () => {
    const m = mount(mountXover);
    connected(m);
    pick(m, "hpf_type", 1);
    expect(m.sent.at(-1)).toEqual({ type: "set_hpf", ch: 1, change: { type: "bessel" }, commit: true });
    expect(val(m, "hpf_type")).toBe("Bessel");
    q(m, "hpf_type_next").click();
    expect(val(m, "hpf_type")).toBe("Butter");
    q(m, "hpf_type_next").click();
    expect(val(m, "hpf_type")).toBe("Butter"); // stops at the last entry
    q(m, "lpf_type_prev").click();
    expect(val(m, "lpf_type")).toBe("Link"); // Bessel -> Link, one more press stays
    q(m, "lpf_type_prev").click();
    expect(val(m, "lpf_type")).toBe("Link");
  });
  it("slope drop-down and arrows (6 dB steps, clamped at the ends)", () => {
    const m = mount(mountXover);
    connected(m);
    pick(m, "hpf_slope", 5);
    expect(val(m, "hpf_slope")).toBe("36dB");
    for (let i = 0; i < 4; i++) q(m, "hpf_slope_next").click();
    expect(val(m, "hpf_slope")).toBe("48dB");
    for (let i = 0; i < 9; i++) q(m, "lpf_slope_prev").click();
    expect(val(m, "lpf_slope")).toBe("6dB");
  });
  it("slider drag and box edit; OFF at the end stops", () => {
    const m = mount(mountXover);
    connected(m);
    const y = element("hpf_freq_slider").y + 5;
    dragThrough(q(m, "hpf_freq_slider"), [xoverHzToX("hpf", 19.6), y], [xoverHzToX("hpf", 2500), y], [xoverHzToX("hpf", 5000), y]);
    expect(m.store.state.channels[0].hpf.freq_hz).toBeGreaterThan(4800); // linear scale
    expect(m.store.state.channels[0].hpf.freq_hz).toBeLessThan(5200);
    typeInto(q(m, "hpf_freq_box"), "80");
    expect(m.store.state.channels[0].hpf.freq_hz).toBe(80);
    expect(val(m, "hpf_freq_box")).toBe("80.0Hz");
    typeInto(q(m, "hpf_freq_box"), "off");
    expect(val(m, "hpf_freq_box")).toBe("OFF");
    const ly = element("lpf_freq_slider").y + 5;
    dragThrough(q(m, "lpf_freq_slider"), [xoverHzToX("lpf", 20600), ly], [xoverHzToX("lpf", 10000), ly], [element("lpf_freq_slider").x + 200, ly]);
    expect(val(m, "lpf_freq_box")).toBe("OFF");
    expect(m.store.state.channels[0].lpf.freq_hz).toBe(20600);
  });
  it("acts on the selected channel", () => {
    const m = mount(mountXover);
    connected(m, { type: "select_ch", ch: 4 });
    typeInto(q(m, "lpf_freq_box"), "3500");
    expect(m.sent.at(-1)).toMatchObject({ type: "set_lpf", ch: 4 });
    expect(m.store.state.channels[3].lpf.freq_hz).toBe(3500);
  });
});
