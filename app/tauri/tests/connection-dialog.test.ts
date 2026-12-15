// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { connStatsText, errorSentence, shortAddress } from "../src/views/dialogs/connection";
import { mountDialogs } from "../src/views/dialogs/host";
import type { ConnApi } from "../src/views/ctx";
import { connected, mountApi, q, val } from "./views-helpers";

const DEVICES = [
  { address: "00:00:5E:00:53:01", name: "AB OctaPro BLE", rssi: -58, is_octapro: true },
  { address: "00:00:5E:00:53:02", name: "AB OctaPro BLE", rssi: -81, is_octapro: true },
  { address: "00:00:5E:00:53:10", name: "Other device", rssi: -70, is_octapro: false },
];

function rig(over: Partial<Record<string, unknown>> = {}, kind = "ble-sim") {
  const calls: Array<{ method: string; params?: Record<string, unknown> }> = [];
  const connects: Array<{ transport: string; address?: string; device_index?: number }> = [];
  const copied: string[] = [];
  const api: ConnApi = {
    call: vi.fn(async (method: string, params?: Record<string, unknown>) => {
      calls.push({ method, params });
      const r = over[method];
      if (typeof r === "function") return (r as () => unknown)();
      if (r !== undefined) return r;
      if (method === "ble.scan") return { devices: DEVICES };
      if (method === "settings.get") return { transport: "ble", ble: { address: "00:00:5E:00:53:02", name: "AB OctaPro BLE" } };
      if (method === "link.log") return { lines: ["a", "b", "c"] };
      return {};
    }),
    connectTo: vi.fn(async (t) => {
      connects.push(t);
      if (over.connectError) throw over.connectError;
    }),
    disconnect: vi.fn(async () => undefined),
    copy: async (t) => { copied.push(t); },
    kind: (tick) => (tick === "ble" ? kind : "usb"),
  };
  const m = mountApi(api, mountDialogs);
  connected(m);
  m.store.dispatch({ type: "open_dialog", kind: "connection" });
  return { m, api, calls, connects, copied };
}
const tick = () => new Promise((r) => setTimeout(r, 0));
const scan = async (m: ReturnType<typeof rig>["m"]) => { q(m, "conn_ble").click(); q(m, "conn_scan").click(); await tick(); };

describe("connection dialog", () => {
  it("opens with the transport tick boxes, USB ticked when the link is USB", () => {
    const { m } = rig();
    expect(q(m, "conn_usb").classList.contains("on")).toBe(true);
    expect(q(m, "conn_ble").classList.contains("on")).toBe(false);
    expect(m.root.textContent).toContain("Bluetooth");
    q(m, "conn_ble").click();
    expect(q(m, "conn_ble").classList.contains("on")).toBe(true);
    expect(q(m, "conn_usb").classList.contains("on")).toBe(false);
    expect(m.store.state.dialog).toMatchObject({ kind: "connection", transport: "ble" });
  });
  it("Scan shows the busy state, then the amplifiers sorted by signal, with last used", async () => {
    const { m, calls } = rig();
    q(m, "conn_ble").click();
    q(m, "conn_scan").click();
    expect(q(m, "conn_scan").textContent).toBe("Scanning...");
    expect(q(m, "conn_scan").classList.contains("disabled")).toBe(true);
    await tick();
    expect(calls.find((c) => c.method === "ble.scan")?.params).toEqual({ seconds: 6, transport: "ble-sim" });
    expect(q(m, "conn_scan").textContent).toBe("Scan");
    expect(q(m, "conn_row_1").textContent).toBe("AB OctaPro BLE-58 dBm");
    expect(q(m, "conn_row_1").classList.contains("amp")).toBe(true);
    expect(q(m, "conn_row_2").textContent).toBe("AB OctaPro BLE-81 dBm  last used");
    expect(q(m, "conn_row_3").style.visibility).toBe("hidden"); // the other device needs Show all
    expect(val(m, "conn_msg")).toBe("Found 2 amplifiers, 1 other device nearby");
    expect(m.store.state.dialog).toMatchObject({ selected: 1 }); // the remembered one is preselected
    expect(q(m, "conn_help").style.display).toBe("none");
  });
  it("Show all lists the other devices dimmed and keeps the selection", async () => {
    const { m } = rig();
    await scan(m);
    q(m, "conn_show_all").click();
    expect(q(m, "conn_row_3").textContent).toBe("Other device-70 dBm");
    expect(q(m, "conn_row_3").classList.contains("other")).toBe(true);
    expect(m.store.state.dialog).toMatchObject({ show_all: true, selected: 1 });
    expect(val(m, "conn_msg")).toBe("Found 2 amplifiers, 1 other device nearby");
    q(m, "conn_show_all").click();
    expect(q(m, "conn_row_3").style.visibility).toBe("hidden");
  });
  it("the row tooltip shows only the last two octets, the full address appears nowhere", async () => {
    const { m } = rig();
    await scan(m);
    expect(q(m, "conn_row_1").title).toBe("...:53:01");
    expect(shortAddress("00:00:5E:00:53:01")).toBe("...:53:01");
    expect(m.root.innerHTML).not.toContain("00:00:5E:00:53:01");
  });
  it("only other devices: help with Show all hint, no rows; the owner report fixture", async () => {
    const owner = [{ address: "H1", name: "Headphones", rssi: -60, is_octapro: false },
      ...[53, 54, 70, 80, 90].map((r, i) => ({ address: `0${i}:AA:BB:CC:53:2${i}`, name: "", rssi: -r, is_octapro: false }))];
    const { m } = rig({ "ble.scan": { devices: owner } });
    await scan(m);
    expect(val(m, "conn_msg")).toBe("No OctaPro found, 6 other devices nearby");
    expect(q(m, "conn_row_1").style.visibility).toBe("hidden");
    expect(q(m, "conn_help").style.display).toBe("block");
    expect(val(m, "conn_help")).toBe("No OctaPro found. Is the amp powered and in range? Tick Show all to list the other devices.");
    q(m, "conn_show_all").click();
    expect(q(m, "conn_row_1").textContent).toBe("Headphones-60 dBm");
    expect(q(m, "conn_row_2").textContent).toBe("Unnamed device 5320-53 dBm");
    expect(q(m, "conn_help").style.display).toBe("none");
  });
  it("beyond six rows the wheel and the arrow keys scroll, with the range in the message", async () => {
    const many = Array.from({ length: 10 }, (_, i) => ({ address: `A${i}`, name: `Dev ${i}`, rssi: -50 - i, is_octapro: true }));
    const { m } = rig({ "ble.scan": { devices: many }, "settings.get": {} });
    await scan(m);
    expect(val(m, "conn_msg")).toBe("Found 10 amplifiers (1-6 of 10)");
    q(m, "conn_row_1").dispatchEvent(new WheelEvent("wheel", { deltaY: 100, bubbles: true, cancelable: true }));
    expect(val(m, "conn_msg")).toBe("Found 10 amplifiers (2-7 of 10)");
    expect(q(m, "conn_row_1").textContent).toBe("Dev 1-51 dBm");
    for (let i = 0; i < 12; i++) document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown" }));
    expect(val(m, "conn_msg")).toBe("Found 10 amplifiers (5-10 of 10)");
    expect(m.store.state.dialog).toMatchObject({ selected: 9 });
  });
  it("a rescan keeps the selection by address", async () => {
    const { m } = rig();
    await scan(m);
    q(m, "conn_row_1").click();
    q(m, "conn_scan").click();
    await tick();
    expect(m.store.state.dialog).toMatchObject({ selected: 0 });
  });
  it("clicking a row selects it; arrow keys move the selection", async () => {
    const { m } = rig();
    await scan(m);
    q(m, "conn_show_all").click();
    q(m, "conn_row_3").click();
    expect(m.store.state.dialog).toMatchObject({ selected: 2 });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
    expect(m.store.state.dialog).toMatchObject({ selected: 1 });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
    expect(m.store.state.dialog).toMatchObject({ selected: 0 });
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown" }));
    expect(m.store.state.dialog).toMatchObject({ selected: 1 });
    expect(q(m, "conn_row_2").classList.contains("sel")).toBe(true);
  });
  it("Connect connects to the selected address and then saves the settings", async () => {
    const { m, connects, calls } = rig();
    await scan(m);
    q(m, "conn_row_1").click();
    q(m, "conn_connect").click();
    await tick();
    expect(connects).toEqual([{ transport: "ble-sim", address: "00:00:5E:00:53:01" }]);
    expect(m.store.state.ble_device).toEqual({ name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" });
    expect(calls.at(-1)).toEqual({ method: "settings.set", params: { transport: "ble", ble: { address: "00:00:5E:00:53:01", name: "AB OctaPro BLE" } } });
    expect(val(m, "conn_msg")).toBe("Connected to AB OctaPro BLE");
  });
  it("Enter connects like the button", async () => {
    const { m, connects } = rig();
    await scan(m);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    await tick();
    expect(connects).toHaveLength(1);
  });
  it("USB Connect uses the usb kind and saves the transport only", async () => {
    const { m, connects, calls } = rig();
    q(m, "conn_connect").click();
    await tick();
    expect(connects).toEqual([{ transport: "usb" }]);
    expect(calls.at(-1)).toEqual({ method: "settings.set", params: { transport: "usb" } });
  });
  it("Bluetooth Connect without a row asks to select an amplifier first", async () => {
    const { m, connects } = rig({ "settings.get": { ble: { address: null } } });
    q(m, "conn_ble").click();
    q(m, "conn_connect").click();
    await tick();
    expect(connects).toEqual([]);
    expect(val(m, "conn_msg")).toBe("Select an amplifier first.");
  });
  it("Forget clears the remembered address", async () => {
    const { m, calls } = rig();
    await scan(m);
    q(m, "conn_forget").click();
    await tick();
    expect(calls.at(-1)).toEqual({ method: "settings.set", params: { ble: { address: null } } });
    expect(m.store.state.dialog).toMatchObject({ remembered: null });
    expect(q(m, "conn_row_2").textContent).not.toContain("last used");
  });
  it("Copy log puts link.log on the clipboard and reports the line count", async () => {
    const { m, copied } = rig();
    q(m, "conn_copy_log").click();
    await tick();
    expect(copied).toEqual(["a\nb\nc"]);
    expect(val(m, "conn_msg")).toBe("Log copied (3 lines)");
  });
  it("Copy log starts with the connection summary (counters) when the engine sends one", async () => {
    const { m, copied } = rig({
      "link.log": { lines: ["a", "b"], summary: ["connection summary:", "  disconnects 2, reconnects 2"] },
    });
    q(m, "conn_copy_log").click();
    await tick();
    expect(copied).toEqual(["connection summary:\n  disconnects 2, reconnects 2\na\nb"]);
    expect(val(m, "conn_msg")).toBe("Log copied (2 lines)");
  });
  it("shows the outage counters next to Copy log", () => {
    const { m } = rig();
    expect(val(m, "conn_stats")).toBe("");
    m.store.dispatch({ type: "link", at: 1, stats: { transport: "ble-sim", level: "good", rtt_ms: 300,
      conn: { disconnects: 3, reconnects: 3, avg_reconnect_s: 1.25, longest_outage_s: 4, uptime_s: 12, last: null } } as never });
    expect(val(m, "conn_stats")).toBe("Drops 3  Reconnects 3  Avg 1.3 s  Longest 4.0 s");
  });
  it("formats the counters", () => {
    const base = { disconnects: 0, reconnects: 0, avg_reconnect_s: null, longest_outage_s: null, uptime_s: 5, last: null };
    expect(connStatsText(base)).toBe("Drops 0  Reconnects 0  Avg -  Longest -");
    expect(connStatsText({ ...base, disconnects: 1, longest_outage_s: 0.04 })).toBe("Drops 1  Reconnects 0  Avg -  Longest 0.0 s");
    expect(connStatsText(undefined)).toBe("");
  });
  it("Disconnect calls the connection manager", () => {
    const { m, api } = rig();
    q(m, "conn_disconnect").click();
    expect(api.disconnect).toHaveBeenCalled();
  });
  it("Escape and the close box close the dialog", () => {
    const { m } = rig();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(m.store.state.dialog).toBeNull();
    const r = rig();
    q(r.m, "dlg_connection_close").click();
    expect(r.m.store.state.dialog).toBeNull();
  });
  it.each([
    [-32010, "Bluetooth support is not available in this build."],
    [-32011, "Bluetooth is off."],
    [-32012, "Bluetooth access is not allowed."],
    [-32002, "Amplifier not found. Is it switched on and in range?"],
    [-32003, "The amplifier did not answer in time."],
  ])("error code %i shows its sentence", async (code, sentence) => {
    expect(errorSentence({ code, message: "X" })).toBe(sentence);
    const { m } = rig({ connectError: { code, message: "X" } });
    q(m, "conn_connect").click();
    await tick();
    expect(val(m, "conn_msg")).toBe(sentence);
  });
  it("a scan error shows its sentence and leaves the list empty", async () => {
    const { m } = rig({ "ble.scan": () => { throw { code: -32011, message: "ADAPTER_OFF" }; } });
    await scan(m);
    expect(val(m, "conn_msg")).toBe("Bluetooth is off.");
    expect(q(m, "conn_row_1").textContent).toBe("");
  });
});

describe("errorSentence (feature 008)", () => {
  it("explains a missing USB library", async () => {
    const { errorSentence } = await import("../src/views/dialogs/connection");
    expect(errorSentence({ code: -32014, message: "USB_LIBRARY_MISSING" })).toMatch(/^USB library missing/);
    expect(errorSentence({ code: -32002, message: "DEVICE_NOT_FOUND" })).toMatch(/^Amplifier not found/);
  });
});

describe("connection dialog scan view (feature 009)", () => {
  const openAuto = (over: Partial<Record<string, unknown>> = {}, platform = "linux") => {
    const r = rig(over);
    r.m.store.dispatch({ type: "platform", name: platform });
    r.m.store.dispatch({ type: "close_dialog" });
    r.m.store.dispatch({ type: "open_dialog", kind: "connection", auto_scan: true });
    return r;
  };
  it("opening from the device box scans at once, exactly one ble.scan call", async () => {
    const { m, calls } = openAuto();
    await tick();
    expect(calls.filter((c) => c.method === "ble.scan")).toHaveLength(1);
    expect(q(m, "conn_ble").classList.contains("on")).toBe(true);
    expect(val(m, "conn_msg")).toBe("Found 2 amplifiers, 1 other device nearby");
  });
  it("Option > Connection... does not scan", async () => {
    const { calls } = rig();
    await tick();
    expect(calls.filter((c) => c.method === "ble.scan")).toHaveLength(0);
  });
  it("connected over Bluetooth: no scan, a message instead", async () => {
    const r = rig();
    r.m.store.dispatch({ type: "close_dialog" });
    r.m.store.dispatch({ type: "transport", name: "ble-sim" });
    r.m.store.dispatch({ type: "ble_device", device: { name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" } });
    r.m.store.dispatch({ type: "open_dialog", kind: "connection", auto_scan: true });
    await tick();
    expect(r.calls.filter((c) => c.method === "ble.scan")).toHaveLength(0);
    expect(val(r.m, "conn_msg")).toBe("Connected to AB OctaPro BLE. Disconnect to scan again.");
  });
  it("shows elapsed seconds once a second, then the permission wait text on macOS", async () => {
    vi.useFakeTimers();
    let release: (v: unknown) => void = () => undefined;
    const pending = new Promise((r) => { release = r; });
    const { m } = openAuto({ "ble.scan": () => pending }, "darwin");
    await vi.advanceTimersByTimeAsync(10);
    expect(val(m, "conn_help")).toBe("Scanning for Bluetooth devices... 0 s");
    expect(q(m, "conn_scan").textContent).toBe("Scanning...");
    await vi.advanceTimersByTimeAsync(2000);
    expect(val(m, "conn_help")).toBe("Scanning for Bluetooth devices... 2 s");
    await vi.advanceTimersByTimeAsync(7000);
    expect(val(m, "conn_help")).toMatch(/^Waiting for Bluetooth permission\. If macOS asks/);
    release({ devices: DEVICES });
    await vi.advanceTimersByTimeAsync(10);
    expect(q(m, "conn_scan").textContent).toBe("Scan");
    vi.useRealTimers();
  });
  it("other platforms show the generic long-wait text", async () => {
    vi.useFakeTimers();
    const { m } = openAuto({ "ble.scan": () => new Promise(() => undefined) }, "linux");
    await vi.advanceTimersByTimeAsync(9500);
    expect(val(m, "conn_help")).toBe("The scan is taking longer than expected...");
    m.store.dispatch({ type: "close_dialog" });
    vi.useRealTimers();
  });
  it("a scan answer after the dialog closed is dropped", async () => {
    let release: (v: unknown) => void = () => undefined;
    const pending = new Promise((r) => { release = r; });
    const { m } = openAuto({ "ble.scan": () => pending });
    await tick();
    m.store.dispatch({ type: "close_dialog" });
    const before = m.sent.length;
    release({ devices: DEVICES });
    await tick();
    expect(m.sent.slice(before).filter((a) => a.type === "dialog_update")).toEqual([]);
  });
  it.each([
    ["darwin", /^Open System Settings > Privacy & Security > Bluetooth/],
    ["linux", /^BlueZ refused access/],
    ["win32", /^Open Settings > Privacy & security > Radios/],
  ])("a denied scan on %s shows the sentence and the platform help", async (platform, help) => {
    const { m } = openAuto({ "ble.scan": () => { throw { code: -32012, message: "PERMISSION_DENIED", data: { reason: "denied", detail: "no access" } }; } }, platform);
    await tick();
    expect(val(m, "conn_msg")).toBe("Bluetooth access is not allowed.");
    expect(val(m, "conn_help")).toMatch(help);
    expect(q(m, "conn_msg").title).toBe("PERMISSION_DENIED (-32012): no access");
  });
  it("no devices at all shows its help", async () => {
    const { m } = openAuto({ "ble.scan": { devices: [] } });
    await tick();
    expect(val(m, "conn_msg")).toBe("No devices found");
    expect(val(m, "conn_help")).toBe("No Bluetooth devices found. Is the amp powered and in range?");
  });
  it("Connect is disabled and reads Connecting... while busy, then Connected to <name>", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => { release = r; });
    const r = rig();
    (r.api.connectTo as ReturnType<typeof vi.fn>).mockImplementation(async () => { await gate; });
    await scan(r.m);
    q(r.m, "conn_row_1").click();
    q(r.m, "conn_connect").click();
    await tick();
    expect(q(r.m, "conn_connect").textContent).toBe("Connecting...");
    expect(q(r.m, "conn_connect").classList.contains("disabled")).toBe(true);
    expect(val(r.m, "conn_msg")).toBe("Connecting to AB OctaPro BLE...");
    release();
    await tick();
    await tick();
    expect(val(r.m, "conn_msg")).toBe("Connected to AB OctaPro BLE");
    expect(q(r.m, "conn_connect").textContent).toBe("Connect");
  });
  it("Copy log puts the app connection lines first", async () => {
    const { m, copied } = rig();
    m.store.dispatch({ type: "conn_log", line: { at: Date.UTC(2026, 11, 15, 12, 0, 0), kind: "ble", name: "ADAPTER_OFF", detail: "powered off" } });
    q(m, "conn_copy_log").click();
    await tick();
    expect(copied[0].split("\n")[0]).toBe("app 2026-12-15T12:00:00.000Z ble ADAPTER_OFF: powered off");
    expect(copied[0].endsWith("a\nb\nc")).toBe(true);
  });
  it("the counters line is empty before any link event", () => {
    const { m } = rig();
    expect(val(m, "conn_stats")).toBe("");
  });
});
