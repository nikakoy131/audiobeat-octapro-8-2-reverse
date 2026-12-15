// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, val } from "./views-helpers";

const pick = (m: ReturnType<typeof mount>, id: string, i: number): void => {
  (q(m, id).querySelector(".dd-head") as HTMLElement).click();
  (q(m, id).querySelectorAll(".dd-item")[i] as HTMLElement).click();
};

describe("source and device selectors", () => {
  it("low source entries are High Level, Low Level, Opt, USB with the enumeration names", () => {
    const m = mount(mountTopbar);
    connected(m);
    (q(m, "lo_select").querySelector(".dd-head") as HTMLElement).click();
    expect([...q(m, "lo_select").querySelectorAll(".dd-item")].map((e) => e.textContent)).toEqual(
      ["High Level", "Low Level", "Opt", "USB"]);
    for (const [i, name] of ["high_level", "low_level", "optical", "usb_audio"].entries()) {
      pick(m, "lo_select", i);
      expect(m.sent.at(-1)).toEqual({ type: "set_low_source", source: name });
    }
  });
  it("the low selector follows the amp's knob event even after a write", () => {
    const m = mount(mountTopbar);
    connected(m);
    pick(m, "lo_select", 1);
    expect(val(m, "lo_select")).toBe("Low Level");
    m.store.dispatch({ type: "knob", volume_db: -3, source_name: "usb_audio" });
    expect(val(m, "lo_select")).toBe("USB");
  });
  it("the device pick connects to that device, also while disconnected (feature 009)", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "usb_devices", count: 2, missing: false });
    pick(m, "device", 1);
    expect(m.picked).toEqual(["usb:1"]);
    m.store.dispatch({ type: "set_device", index: 1 });
    expect(val(m, "device")).toBe("USB2");
  });
  it("source drop-downs are disabled while disconnected", () => {
    const m = mount(mountTopbar);
    (q(m, "hi_select").querySelector(".dd-head") as HTMLElement).click();
    expect(q(m, "hi_select").querySelectorAll(".dd-item").length).toBe(0);
  });
});
