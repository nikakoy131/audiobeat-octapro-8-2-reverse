// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { layout } from "../src/layout";
import { mountCar } from "../src/views/car";
import { connected, mount, q, typeInto, val } from "./views-helpers";

describe("car panel", () => {
  it("the unit boxes are one exclusive choice and re-render the values", () => {
    const m = mount(mountCar);
    connected(m, { type: "set_delay", ch: 1, ms: 1 });
    q(m, "unit_cm").click();
    expect(m.sent.at(-1)).toEqual({ type: "set_delay_unit", unit: "cm" });
    expect(val(m, "delay_1")).toBe("34.00");
    q(m, "unit_in").click();
    expect(val(m, "delay_1")).toBe(String((layout().car.inch_per_ms).toFixed(2)));
    q(m, "unit_ms").click();
    expect(val(m, "delay_1")).toBe("1.000");
  });
  it("typing a delay converts to ms and clamps to 20.01", () => {
    const m = mount(mountCar);
    connected(m);
    q(m, "unit_cm").click();
    typeInto(q(m, "delay_1"), "51");
    expect(m.store.state.channels[0].delay_ms).toBeCloseTo(1.5, 6);
    q(m, "unit_ms").click();
    typeInto(q(m, "delay_3"), "25");
    expect(m.store.state.channels[2].delay_ms).toBe(20.01);
    expect(m.sent.filter((a) => a.type === "set_delay").at(-1)).toMatchObject({ ch: 3, commit: true });
  });
  it("clicking a marker selects its channel and highlights the marker", () => {
    const m = mount(mountCar);
    connected(m);
    q(m, "marker_4").click();
    expect(m.store.state.selected_ch).toBe(4);
    expect(m.store.state.selected_marker).toBe(4);
    expect(q(m, "delay_4").classList.contains("sel")).toBe(true);
  });
  it("inch values use the measured 13.386 inch/ms", () => {
    const m = mount(mountCar);
    connected(m);
    q(m, "unit_in").click();
    typeInto(q(m, "delay_1"), "1");
    expect(m.store.state.channels[0].delay_ms).toBeCloseTo(1 / 13.386, 3);
  });
});
