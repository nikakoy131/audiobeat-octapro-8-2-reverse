// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountEqSliders } from "../src/views/eq-sliders";
import { mountEqTable } from "../src/views/eq-table";
import { eqSliderDbToY } from "../src/scales";
import { element } from "../src/layout";
import { connected, dragThrough, mount, q, typeInto, val } from "./views-helpers";

describe("table edits", () => {
  it("Gain cell: 15 is clamped to 12 and written once as a band write", () => {
    const m = mount(mountEqTable);
    connected(m);
    typeInto(q(m, "gain_5"), "15");
    const s = m.sent.filter((a) => a.type === "set_band");
    expect(s.length).toBe(1);
    expect(s[0]).toMatchObject({ ch: 1, band: 5, gain_db: 12, commit: true });
    expect(val(m, "gain_5")).toBe("12.0");
  });
  it("Freq cell: 2000 on band 20; Q cell clamps to 0.4..20", () => {
    const m = mount(mountEqTable);
    connected(m);
    typeInto(q(m, "freq_20"), "2000");
    expect(m.store.state.channels[0].eq[19].freq_hz).toBe(2000);
    typeInto(q(m, "q_3"), "0.1");
    expect(m.store.state.channels[0].eq[2].q).toBe(0.4);
    typeInto(q(m, "q_3"), "99");
    expect(m.store.state.channels[0].eq[2].q).toBe(20);
  });
  it("invalid text reverts and writes nothing", () => {
    const m = mount(mountEqTable);
    connected(m);
    typeInto(q(m, "gain_7"), "x");
    expect(m.sent.filter((a) => a.type === "set_band").length).toBe(0);
    expect(val(m, "gain_7")).toBe("0.0");
  });
  it("Pass toggles the selected channel's bypass; RST opens the reset choice", () => {
    const m = mount(mountEqTable);
    connected(m, { type: "select_ch", ch: 3 });
    q(m, "pass").click();
    expect(m.store.state.channels[2].eq_bypass).toBe(true);
    expect(m.sent.at(-1)).toEqual({ type: "toggle_pass", ch: 3 });
    q(m, "rst").click();
    expect(m.sent.at(-1)).toEqual({ type: "open_dialog", kind: "eq_reset" });
  });
  it("selecting a column highlights it", () => {
    const m = mount(mountEqTable);
    connected(m);
    q(m, "num_9").click();
    expect(m.store.state.selected_band).toBe(9);
  });
});

describe("sliders", () => {
  it("dragging a slider writes that band's gain (keeping freq and Q) and selects the band", () => {
    const m = mount(mountEqSliders);
    connected(m);
    const x = element("slider_8").x + 8;
    dragThrough(q(m, "slider_8"), [x, eqSliderDbToY(0)], [x, eqSliderDbToY(-3)], [x, eqSliderDbToY(-6)]);
    const b = m.store.state.channels[0].eq[7];
    expect(b.gain_db).toBeCloseTo(-6, 0);
    expect(b.freq_hz).toBe(100);
    expect(m.store.state.selected_band).toBe(8);
    const last = m.sent.filter((a) => a.type === "set_band").at(-1);
    expect(last && last.type === "set_band" && last.commit).toBe(true);
  });
});

describe("freq row fit", () => {
  it("five-digit frequencies use the tight class, others do not", () => {
    const m = mount(mountEqTable);
    connected(m);
    expect(q(m, "freq_28").classList.contains("tight")).toBe(true); // 10000
    expect(q(m, "freq_31").classList.contains("tight")).toBe(true); // 20000
    expect(q(m, "freq_18").classList.contains("tight")).toBe(false); // 1000
    expect(q(m, "freq_8").classList.contains("tight")).toBe(false); // 100.0
  });
});
