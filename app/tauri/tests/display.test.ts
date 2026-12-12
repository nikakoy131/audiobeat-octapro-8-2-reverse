// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountCar } from "../src/views/car";
import { mountEqSliders } from "../src/views/eq-sliders";
import { mountEqTable } from "../src/views/eq-table";
import { mountLinkRow } from "../src/views/link-row";
import { mountMainStrip } from "../src/views/main-strip";
import { mountStrips } from "../src/views/strips";
import { mountXover } from "../src/views/xover";
import { makeChannel, loaded } from "./helpers";
import { connected, mount, q, val } from "./views-helpers";

const seeded = (m: ReturnType<typeof mount>): void => {
  const s = loaded({ volume_db: 6 });
  s.channels[4] = { ...s.channels[4], gain_db: -4 };
  s.channels[6] = { ...s.channels[6], phase_inverted: true, speaker_type: 3 };
  s.channels[0] = {
    ...s.channels[0],
    hpf: { freq_hz: 4000, slope_db_oct: 24, type: "lr" },
    lpf: { freq_hz: 20600, slope_db_oct: 24, type: "bessel" },
    eq: s.channels[0].eq.map((b) => (b.band === 1 ? { ...b, q: 4.3 } : b)),
  };
  m.store.state = s;
  m.store.dispatch({ type: "status", text: "" });
};

describe("channel strips", () => {
  it("show gain, phase, speaker type of every channel with the dump ids", () => {
    const m = mount(mountStrips);
    seeded(m);
    expect(val(m, "gain_box_1")).toBe("-7.0");
    expect(val(m, "gain_box_5")).toBe("-4.0");
    expect(val(m, "phase_1")).toBe("0°");
    expect(val(m, "phase_7")).toBe("180°");
    expect(val(m, "spk_7")).toBe("LF");
    expect(val(m, "spk_10")).toBe("FF");
  });
  it("the selected channel's button is highlighted and the soloed S is lit", () => {
    const m = mount(mountStrips);
    seeded(m);
    m.store.dispatch({ type: "select_ch", ch: 3 });
    m.store.dispatch({ type: "toggle_solo", ch: 2 });
    expect(q(m, "ch_btn_3").classList.contains("on")).toBe(true);
    expect(q(m, "ch_btn_1").classList.contains("on")).toBe(false);
    expect(q(m, "solo_2").classList.contains("on")).toBe(true);
  });
  it("places the elements at the layout rectangles", () => {
    const m = mount(mountStrips);
    expect(q(m, "fader_10").style.left).toBe(`${119 + 9 * 88}px`);
    expect(q(m, "ch_btn_1").style.top).toBe("470px");
  });
});

describe("main strip", () => {
  it("shows the master value and follows the knob", () => {
    const m = mount(mountMainStrip);
    seeded(m);
    expect(val(m, "main_box")).toBe("6.0dB");
    m.store.dispatch({ type: "knob", volume_db: -12.5, source_name: "optical" });
    expect(val(m, "main_box")).toBe("-12.5dB");
  });
  it("shows OFF at the bottom stop", () => {
    const m = mount(mountMainStrip);
    connected(m, { type: "set_master", db: -60 });
    expect(val(m, "main_box")).toBe("OFF");
  });
});

describe("EQ table and sliders", () => {
  it("show the selected channel's bands: Num, Q, Gain, Freq", () => {
    const m = mount(mountEqTable, mountEqSliders);
    seeded(m);
    expect(val(m, "num_1")).toBe("01");
    expect(val(m, "num_31")).toBe("31");
    expect(val(m, "q_1")).toBe("4.3");
    expect(val(m, "gain_1")).toBe("0.0");
    expect(val(m, "freq_1")).toBe("20.0");
    expect(val(m, "freq_18")).toBe("1000");
  });
  it("Pass is lit while the selected channel is bypassed", () => {
    const m = mount(mountEqTable);
    connected(m, { type: "toggle_pass", ch: 1 });
    expect(q(m, "pass").classList.contains("on")).toBe(true);
    m.store.dispatch({ type: "select_ch", ch: 2 });
    expect(q(m, "pass").classList.contains("on")).toBe(false);
  });
  it("PEQ sends nothing; the selected band is highlighted in table and slider", () => {
    const m = mount(mountEqTable, mountEqSliders);
    connected(m);
    q(m, "peq").click();
    expect(m.sent.length).toBe(0);
    m.store.dispatch({ type: "select_band", band: 5 });
    expect(q(m, "num_5").classList.contains("sel")).toBe(true);
    expect(q(m, "num_1").classList.contains("sel")).toBe(false);
  });
});

describe("HPF / LPF panels", () => {
  it("show type, slope and frequency (OFF at the end stops)", () => {
    const m = mount(mountXover);
    seeded(m);
    expect(val(m, "hpf_type")).toBe("Link");
    expect(val(m, "hpf_slope")).toBe("24dB");
    expect(val(m, "hpf_freq_box")).toBe("4000.0Hz");
    expect(val(m, "lpf_type")).toBe("Bessel");
    expect(val(m, "lpf_freq_box")).toBe("OFF");
  });
});

describe("link row and car panel", () => {
  it("link row: only the selected channel is ticked at first; Link>> is inert", () => {
    const m = mount(mountLinkRow);
    seeded(m);
    expect(q(m, "link_1").classList.contains("on")).toBe(true);
    expect(q(m, "link_2").classList.contains("on")).toBe(false);
    q(m, "link_label").click();
    expect(m.sent.length).toBe(0);
  });
  it("car panel shows ten delays in the chosen unit with exactly one unit ticked", () => {
    const m = mount(mountCar);
    seeded(m);
    m.store.dispatch({ type: "channel_loaded", state: makeChannel(3, { delay_ms: 1.5 }) });
    expect(val(m, "delay_3")).toBe("1.500");
    expect(val(m, "delay_1")).toBe("0.000");
    m.store.dispatch({ type: "set_delay_unit", unit: "cm" });
    expect(val(m, "delay_3")).toBe("51.00");
    expect(["unit_ms", "unit_cm", "unit_in"].filter((id) => q(m, id).classList.contains("on"))).toEqual(["unit_cm"]);
    m.store.dispatch({ type: "select_marker", k: 4 });
    expect(q(m, "delay_4").classList.contains("sel")).toBe(true);
  });
});
