// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { connStatsText, errorSentence, rowText, shortAddress } from "../src/views/dialogs/connection";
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
  const connects: Array<{ transport: string; address?: string }> = [];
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
  it("Scan shows the busy state, then rows sorted as the engine returned them, with last used", async () => {
    const { m, calls } = rig();
    q(m, "conn_ble").click();
    q(m, "conn_scan").click();
    expect(q(m, "conn_scan").textContent).toBe("Scanning...");
    expect(q(m, "conn_scan").classList.contains("disabled")).toBe(true);
    await tick();
    expect(calls.find((c) => c.method === "ble.scan")?.params).toEqual({ seconds: 6, transport: "ble-sim" });
    expect(q(m, "conn_scan").textContent).toBe("Scan");
    expect(q(m, "conn_row_1").textContent).toBe("AB OctaPro BLE   -58 dBm");
    expect(q(m, "conn_row_2").textContent).toBe("AB OctaPro BLE   -81 dBm  last used");
    expect(q(m, "conn_row_3").textContent).toBe("Other device   -70 dBm");
    expect(q(m, "conn_row_4").style.visibility).toBe("hidden");
    expect(val(m, "conn_msg")).toBe("Found 3 devices");
    expect(m.store.state.dialog).toMatchObject({ selected: 1 }); // the remembered one is preselected
  });
  it("the row tooltip shows only the last two octets, the full address appears nowhere", async () => {
    const { m } = rig();
    await scan(m);
    expect(q(m, "conn_row_1").title).toBe("...:53:01");
    expect(shortAddress("00:00:5E:00:53:01")).toBe("...:53:01");
    expect(m.root.innerHTML).not.toContain("00:00:5E:00:53:01");
    expect(rowText(DEVICES[0], null)).toBe("AB OctaPro BLE   -58 dBm");
  });
  it("says No amplifier found when no OctaPro is in the list", async () => {
    const { m } = rig({ "ble.scan": { devices: [DEVICES[2]] } });
    await scan(m);
    expect(val(m, "conn_msg")).toBe("No amplifier found");
  });
  it("clicking a row selects it; arrow keys move the selection", async () => {
    const { m } = rig();
    await scan(m);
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
  it("Bluetooth Connect without a row asks to scan first", async () => {
    const { m, connects } = rig({ "settings.get": { ble: { address: null } } });
    q(m, "conn_ble").click();
    q(m, "conn_connect").click();
    await tick();
    expect(connects).toEqual([]);
    expect(val(m, "conn_msg")).toBe("Scan and select an amplifier first.");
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
    expect(val(m, "conn_stats")).toBe("No link statistics yet");
    m.store.dispatch({ type: "link", at: 1, stats: { transport: "ble-sim", level: "good", rtt_ms: 300,
      conn: { disconnects: 3, reconnects: 3, avg_reconnect_s: 1.25, longest_outage_s: 4, uptime_s: 12, last: null } } as never });
    expect(val(m, "conn_stats")).toBe("Drops 3  Reconnects 3  Avg 1.3 s  Longest 4.0 s");
  });
  it("formats the counters", () => {
    const base = { disconnects: 0, reconnects: 0, avg_reconnect_s: null, longest_outage_s: null, uptime_s: 5, last: null };
    expect(connStatsText(base)).toBe("Drops 0  Reconnects 0  Avg -  Longest -");
    expect(connStatsText({ ...base, disconnects: 1, longest_outage_s: 0.04 })).toBe("Drops 1  Reconnects 0  Avg -  Longest 0.0 s");
    expect(connStatsText(undefined)).toBe("No link statistics yet");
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
    [-32011, "Bluetooth is off or no adapter was found."],
    [-32012, "Bluetooth access was denied. Allow OctaPro in the system privacy settings."],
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
    expect(val(m, "conn_msg")).toBe("Bluetooth is off or no adapter was found.");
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
