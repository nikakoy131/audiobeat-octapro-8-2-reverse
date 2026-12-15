// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, val } from "./views-helpers";

describe("top bar", () => {
  it("shows the red Connect button while not connected and the green Connected button when connected", () => {
    const m = mount(mountTopbar);
    expect(val(m, "connect")).toBe("Connect");
    expect(q(m, "connect").classList.contains("disconnected")).toBe(true);
    expect(q(m, "connect").title).toBe("Connect to the amplifier");
    connected(m);
    expect(val(m, "connect")).toBe("Connected");
    expect(q(m, "connect").classList.contains("connected")).toBe(true);
    expect(q(m, "connect").title).toBe("Click to disconnect");
  });
  it("amber Connecting... and Connecting (N) with a stop action", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "connection", state: "connecting" });
    expect(val(m, "connect")).toBe("Connecting...");
    expect(q(m, "connect").classList.contains("connecting")).toBe(true);
    q(m, "connect").click();
    expect(m.actions).toEqual(["stop"]);
    m.store.dispatch({ type: "connection", state: "disconnected" });
    m.store.dispatch({ type: "reconnecting", attempt: 2 });
    expect(val(m, "connect")).toBe("Connecting (3)");
  });
  it("a quiet USB search keeps the red Connect button", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "conn_error", error: { code: -32002, name: "DEVICE_NOT_FOUND", reason: null, detail: "", at: 1 } });
    m.store.dispatch({ type: "reconnecting", attempt: 1 });
    expect(val(m, "connect")).toBe("Connect");
    expect(q(m, "connect").title).toMatch(/^No amp found\. Looking for a USB amp every 2 s/);
  });
  it("is disabled while the engine version does not match", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "conn_blocked", blocked: true });
    expect(q(m, "connect").classList.contains("disabled")).toBe(true);
    q(m, "connect").click();
    expect(m.actions).toEqual([]);
  });
  it("clicking the button hands its action to the connection manager, nothing is dispatched", () => {
    const m = mount(mountTopbar);
    q(m, "connect").click();
    expect(m.actions).toEqual(["connect"]);
    expect(m.sent).toEqual([]);
    connected(m);
    q(m, "connect").click();
    expect(m.actions).toEqual(["connect", "disconnect"]);
  });
  it("Connect over Bluetooth without a saved amp opens the scan view", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "transport", name: "ble" });
    q(m, "connect").click();
    expect(m.actions).toEqual([]);
    expect(m.sent.at(-1)).toEqual({ type: "open_dialog", kind: "connection", auto_scan: true });
  });
  it("shows the status text with its full sentence as the tooltip", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "conn_error", error: { code: -32002, name: "DEVICE_NOT_FOUND", reason: null, detail: "", at: 1 } });
    m.store.dispatch({ type: "status", text: "No amp found" });
    expect(val(m, "status")).toBe("No amp found");
    expect(q(m, "status").title).toBe("No amplifier found. Is it plugged in and switched on?");
    m.store.dispatch({ type: "status", text: "Stopped" });
    expect(q(m, "status").title).toBe("Stopped");
  });
  it("lists one device entry per amp plus Bluetooth...", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "connection", state: "connected", device_count: 2 });
    expect(val(m, "device")).toBe("USB1");
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    expect([...q(m, "device").querySelectorAll(".dd-item")].map((e) => e.textContent)).toEqual(["USB1", "USB2", "Bluetooth..."]);
  });
  it("No USB head with a disabled none-found entry", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "usb_devices", count: 0, missing: false });
    expect(val(m, "device")).toBe("No USB");
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    const items = [...q(m, "device").querySelectorAll(".dd-item")] as HTMLElement[];
    expect(items.map((e) => e.textContent)).toEqual(["USB (none found)", "Bluetooth..."]);
    expect(items[0].classList.contains("disabled")).toBe(true);
    items[0].click();
    expect(m.picked).toEqual([]);
  });
  it("opening the list refreshes the USB count", () => {
    const m = mount(mountTopbar);
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    expect(m.usbRefreshes).toBe(1);
  });
  it("picking usb:1 asks for that device; Bluetooth... opens the scan view", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "connection", state: "connected", device_count: 2 });
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    (q(m, "device").querySelectorAll(".dd-item")[1] as HTMLElement).click();
    expect(m.picked).toEqual(["usb:1"]);
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    (q(m, "device").querySelectorAll(".dd-item")[2] as HTMLElement).click();
    expect(m.sent.at(-1)).toEqual({ type: "open_dialog", kind: "connection", auto_scan: true });
  });
  it("the combo is disabled while connecting", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "connection", state: "connecting" });
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    expect(q(m, "device").classList.contains("open")).toBe(false);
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

describe("top bar over Bluetooth (feature 007, 009)", () => {
  it("the device head shows BT <name> or BT, and the saved amp is an entry", () => {
    const m = mount(mountTopbar);
    m.store.dispatch({ type: "transport", name: "ble" });
    expect(val(m, "device")).toBe("BT");
    m.store.dispatch({ type: "ble_device", device: { name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" } });
    expect(val(m, "device")).toBe("BT OctaPro");
    (q(m, "device").querySelector(".dd-head") as HTMLElement).click();
    const labels = [...q(m, "device").querySelectorAll(".dd-item")].map((e) => e.textContent);
    expect(labels).toContain("BT OctaPro");
    expect(labels.at(-1)).toBe("Bluetooth...");
    m.store.dispatch({ type: "transport", name: "usb" });
    m.store.dispatch({ type: "usb_devices", count: 1, missing: false });
    expect(val(m, "device")).toBe("USB1");
  });
});
