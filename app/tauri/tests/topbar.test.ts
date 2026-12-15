// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, val } from "./views-helpers";

describe("top bar", () => {
  it("shows the red Disconnect button while not connected and the green Connected button when connected", () => {
    const m = mount(mountTopbar);
    expect(val(m, "connect")).toBe("Disconnect");
    expect(q(m, "connect").classList.contains("disconnected")).toBe(true);
    connected(m);
    expect(val(m, "connect")).toBe("Connected");
    expect(q(m, "connect").classList.contains("connected")).toBe(true);
  });
  it("clicking the button asks the connection manager to toggle, nothing is dispatched", () => {
    const m = mount(mountTopbar);
    q(m, "connect").click();
    expect(m.toggled).toBe(1);
    expect(m.sent).toEqual([]);
  });
  it("shows the status text and lists one device entry per amp", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "connection", state: "connected", device_count: 2 });
    m.store.dispatch({ type: "status", text: "engine API mismatch (2)" });
    expect(val(m, "status")).toBe("engine API mismatch (2)");
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    expect([...q(m, "device").querySelectorAll(".dd-item")].map((e) => e.textContent)).toEqual(["USB1", "USB2"]);
  });
  it("shows the source selectors and lights the low-source indicator while connected", () => {
    const m = mount(mountTopbar);
    connected(m, { type: "knob", volume_db: 0, source_name: "optical" });
    expect(val(m, "lo_select")).toBe("Opt");
    expect(val(m, "hi_select")).toBe("Bluetooth");
    expect(q(m, "lo_ind").classList.contains("on")).toBe(true);
    expect(q(m, "hi_ind").classList.contains("on")).toBe(false);
  });
  it("picking a source dispatches the matching action", () => {
    const m = mount(mountTopbar);
    connected(m);
    (q(m, "lo_select").querySelector(".dd-head") as HTMLElement).click();
    (q(m, "lo_select").querySelectorAll(".dd-item")[1] as HTMLElement).click();
    expect(m.sent.at(-1)).toEqual({ type: "set_low_source", source: "low_level" });
    (q(m, "hi_select").querySelector(".dd-head") as HTMLElement).click();
    (q(m, "hi_select").querySelectorAll(".dd-item")[1] as HTMLElement).click();
    expect(m.sent.at(-1)).toEqual({ type: "set_high_source", source: "usb_disk" });
  });
});

describe("top bar over Bluetooth (feature 007)", () => {
  it("the device selector shows BT instead of USB1", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "transport", name: "ble" });
    m.store.dispatch({ type: "connection", state: "connected", device_count: 1 });
    expect(val(m, "device")).toBe("BT");
    m.store.dispatch({ type: "transport", name: "usb" });
    expect(val(m, "device")).toBe("USB1");
  });
});
