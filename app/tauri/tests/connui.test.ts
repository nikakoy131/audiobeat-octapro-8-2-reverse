// Tables of contracts/connection-ux.md sections 1-5, one case per row.
import { describe, expect, it } from "vitest";
import {
  CODE, STATUS_MAX, connUi, connectButton, deviceMenu, isFinal, shortBtName, startPolicy, statusFor,
  statusTitle, userPolicy,
} from "../src/connui";
import type { ConnInput } from "../src/connui";

const err = (code: number, reason: string | null = null) => ({ code, name: "X", reason, detail: "", at: 0 });

function input(p: Partial<ConnInput> = {}): ConnInput {
  return {
    connection: "disconnected", user_disconnected: false, reconnecting: null, transport: "usb", device_index: 0,
    conn_error: null, conn_quiet: false, conn_blocked: false,
    usb_devices: { count: null, missing: false }, ble_device: null, ...p,
  };
}

describe("connUi (section 1)", () => {
  it("blocked wins over everything", () => {
    expect(connUi(input({ conn_blocked: true, connection: "connected" }))).toBe("blocked");
  });
  it("connected", () => expect(connUi(input({ connection: "connected" }))).toBe("connected"));
  it("searching after DEVICE_NOT_FOUND on USB kinds", () => {
    for (const t of ["usb", "hid", "fake"]) {
      expect(connUi(input({ transport: t, conn_error: err(CODE.DEVICE_NOT_FOUND) }))).toBe("searching");
    }
  });
  it("searching while a quiet attempt is in flight", () => {
    expect(connUi(input({ connection: "connecting", conn_quiet: true }))).toBe("searching");
  });
  it("not searching when the user stopped", () => {
    expect(connUi(input({ user_disconnected: true, conn_error: err(CODE.DEVICE_NOT_FOUND) }))).toBe("idle");
  });
  it("Bluetooth never searches", () => {
    expect(connUi(input({ transport: "ble", conn_error: err(CODE.DEVICE_NOT_FOUND) }))).toBe("idle");
  });
  it("connecting", () => expect(connUi(input({ connection: "connecting" }))).toBe("connecting"));
  it("retrying", () => expect(connUi(input({ reconnecting: 1, conn_error: err(CODE.TIMEOUT) }))).toBe("retrying"));
  it("idle in every other case", () => {
    expect(connUi(input())).toBe("idle");
    expect(connUi(input({ conn_error: err(CODE.ADAPTER_OFF), transport: "ble" }))).toBe("idle");
    expect(connUi(input({ reconnecting: 2, user_disconnected: true }))).toBe("idle");
  });
});

describe("connectButton (section 2)", () => {
  it("idle", () => {
    expect(connectButton(input())).toEqual({
      label: "Connect", cls: "disconnected", title: "Connect to the amplifier", action: "connect", disabled: false,
    });
  });
  it("searching", () => {
    const b = connectButton(input({ conn_error: err(CODE.DEVICE_NOT_FOUND) }));
    expect(b.label).toBe("Connect");
    expect(b.cls).toBe("disconnected");
    expect(b.title).toBe("No amp found. Looking for a USB amp every 2 s. Click to try now.");
    expect(b.action).toBe("connect");
  });
  it("quiet searching never yields Connecting...", () => {
    const b = connectButton(input({ connection: "connecting", conn_quiet: true }));
    expect(b.label).toBe("Connect");
  });
  it("connecting", () => {
    expect(connectButton(input({ connection: "connecting" }))).toEqual({
      label: "Connecting...", cls: "connecting", title: "Click to stop connecting", action: "stop", disabled: false,
    });
  });
  it("retrying shows the attempt number from 2", () => {
    const b = connectButton(input({ reconnecting: 1, conn_error: err(CODE.TIMEOUT) }));
    expect(b.label).toBe("Connecting (2)");
    expect(b.cls).toBe("connecting");
    expect(b.title).toBe("Retrying, attempt 2. Click to stop.");
    expect(b.action).toBe("stop");
  });
  it("the longest label fits (15 characters)", () => {
    const b = connectButton(input({ reconnecting: 11, conn_error: err(CODE.TIMEOUT) }));
    expect(b.label).toBe("Connecting (12)");
    expect(b.label.length).toBeLessThanOrEqual(15);
  });
  it("connected", () => {
    expect(connectButton(input({ connection: "connected" }))).toEqual({
      label: "Connected", cls: "connected", title: "Click to disconnect", action: "disconnect", disabled: false,
    });
  });
  it("blocked", () => {
    expect(connectButton(input({ conn_blocked: true }))).toEqual({
      label: "Connect", cls: "disconnected", title: "Engine version mismatch: reinstall the app", action: "none", disabled: true,
    });
  });
});

describe("statusFor (section 3)", () => {
  const rows: Array<[number, string | null, string, boolean]> = [
    [-32002, null, "No amp found", false],
    [-32014, null, "No USB library", true],
    [-32011, null, "Bluetooth off", true],
    [-32011, "powered_off", "Bluetooth off", true],
    [-32011, "no_adapter", "No BT adapter", true],
    [-32012, "denied", "BT not allowed", true],
    [-32010, null, "No BT support", true],
    [-32001, null, "Link lost", false],
    [-32003, null, "No reply", false],
    [-32008, null, "Busy", false],
    [-32006, null, "Connect failed", false],
    [-32007, null, "Not supported", true],
    [-32005, null, "Not allowed", true],
    [-32013, null, "", false],
    [-32099, null, "Connect failed", false],
  ];
  it.each(rows)("code %i reason %s -> %s (final %s)", (code, reason, text, final) => {
    expect(statusFor(code, reason)).toBe(text);
    expect(isFinal(code)).toBe(final);
  });
  it("no code at all", () => {
    expect(statusFor(undefined)).toBe("Connect failed");
    expect(isFinal(undefined)).toBe(false);
    expect(isFinal(null)).toBe(false);
  });
  it("every text fits the box and never shows internals", () => {
    for (const [code, reason] of rows) {
      const t = statusFor(code, reason);
      expect(t.length).toBeLessThanOrEqual(STATUS_MAX);
      expect(t).not.toMatch(/-320|Error|_/);
    }
    expect("Connecting (12)".length).toBeLessThanOrEqual(15);
  });
  it("rows 1-2 are feature 008's subset", () => {
    expect(statusFor(CODE.DEVICE_NOT_FOUND)).toBe("No amp found");
    expect(statusFor(CODE.USB_LIBRARY_MISSING)).toBe("No USB library");
  });
  it("every code has a tooltip sentence", () => {
    for (const [code, reason] of rows) {
      if (code !== -32013) expect(statusTitle(code, reason).length).toBeGreaterThan(statusFor(code, reason).length);
    }
  });
  it("the final set is exactly the contract's", () => {
    const finals = rows.map(([c]) => c).filter(isFinal).sort();
    expect([...new Set(finals)]).toEqual([-32014, -32012, -32011, -32010, -32007, -32005].sort());
  });
});

describe("shortBtName", () => {
  it("strips the vendor prefix and suffix", () => expect(shortBtName("AB OctaPro BLE")).toBe("OctaPro"));
  it("falls back to BT for empty and long names", () => {
    expect(shortBtName("")).toBe("BT");
    expect(shortBtName(null)).toBe("BT");
    expect(shortBtName("Some Very Long Name")).toBe("BT");
  });
  it("keeps a short plain name", () => expect(shortBtName("Amp")).toBe("Amp"));
});

describe("deviceMenu (section 4)", () => {
  const BT_ITEM = { value: "ble:pick", label: "Bluetooth...", action: true };
  it("USB, count unknown", () => {
    const m = deviceMenu(input());
    expect(m.head).toBe("USB");
    expect(m.items).toEqual([{ value: "usb:0", label: "USB" }, BT_ITEM]);
  });
  it("USB, none found", () => {
    const m = deviceMenu(input({ usb_devices: { count: 0, missing: false } }));
    expect(m.head).toBe("No USB");
    expect(m.items[0]).toEqual({
      value: "usb:none", label: "USB (none found)", disabled: true,
      title: "No USB amplifier found. Plug it in and switch it on.",
    });
    expect(m.items[1]).toEqual(BT_ITEM);
  });
  it("USB, library missing", () => {
    const m = deviceMenu(input({ usb_devices: { count: null, missing: true } }));
    expect(m.head).toBe("No USB");
    expect(m.items[0].label).toBe("USB (library missing)");
    expect(m.items[0].disabled).toBe(true);
    expect(m.items[0].title).toContain("USB library missing");
  });
  it("USB, one and three devices", () => {
    expect(deviceMenu(input({ usb_devices: { count: 1, missing: false } })).head).toBe("USB1");
    const m = deviceMenu(input({ usb_devices: { count: 3, missing: false }, device_index: 1 }));
    expect(m.head).toBe("USB2");
    expect(m.items.map((i) => i.label)).toEqual(["USB1", "USB2", "USB3", "Bluetooth..."]);
    expect(m.items.map((i) => i.value)).toEqual(["usb:0", "usb:1", "usb:2", "ble:pick"]);
  });
  it("Bluetooth connected or saved", () => {
    const m = deviceMenu(input({
      transport: "ble", ble_device: { name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" },
      usb_devices: { count: 0, missing: false },
    }));
    expect(m.head).toBe("BT OctaPro");
    expect(m.items.map((i) => i.label)).toEqual(["USB (none found)", "BT OctaPro", "Bluetooth..."]);
    expect(m.items[1].value).toBe("ble:saved");
  });
  it("Bluetooth saved without a name", () => {
    const m = deviceMenu(input({ transport: "ble-sim", ble_device: { name: "", address: "x" } }));
    expect(m.head).toBe("BT");
    expect(m.items.find((i) => i.value === "ble:saved")?.label).toBe("BT");
  });
  it("Bluetooth without a device yet", () => {
    const m = deviceMenu(input({ transport: "ble" }));
    expect(m.head).toBe("BT");
    expect(m.items.some((i) => i.value === "ble:saved")).toBe(false);
  });
  it("a saved Bluetooth amp is listed even while on USB", () => {
    const m = deviceMenu(input({ ble_device: { name: "AB OctaPro BLE", address: "x" }, usb_devices: { count: 1, missing: false } }));
    expect(m.head).toBe("USB1");
    expect(m.items.map((i) => i.label)).toEqual(["USB1", "BT OctaPro", "Bluetooth..."]);
  });
});

describe("startPolicy / userPolicy (section 5)", () => {
  it("env source: always auto, unbounded, any kind", () => {
    for (const k of ["usb", "hid", "ble", "ble-sim", "fake"]) {
      expect(startPolicy("env", k, null)).toEqual({ auto: true, maxAttempts: null });
    }
  });
  it("USB from settings or default", () => {
    expect(startPolicy("settings", "usb", null)).toEqual({ auto: true, maxAttempts: null });
    expect(startPolicy("default", "usb", null)).toEqual({ auto: true, maxAttempts: null });
  });
  it("Bluetooth with a saved address: three attempts", () => {
    expect(startPolicy("settings", "ble", "00:00:5E:00:53:01")).toEqual({ auto: true, maxAttempts: 3 });
  });
  it("Bluetooth without a saved address: no attempt", () => {
    expect(startPolicy("settings", "ble", null)).toEqual({ auto: false, maxAttempts: 0 });
  });
  it("user connect", () => {
    expect(userPolicy("usb", null)).toEqual({ auto: true, maxAttempts: null });
    expect(userPolicy("ble", "x")).toEqual({ auto: true, maxAttempts: 3 });
    expect(userPolicy("ble", null)).toEqual({ auto: false, maxAttempts: 0 });
  });
});

// ---- scan view (section 6) ------------------------------------------------------------------
import {
  SCAN_SECONDS, connStatsText, errorHelp, errorSentence, errorTooltip, normalizeScan, pickSelection,
  scanRows, scanSummary, scanView, signalBars,
} from "../src/connui";
import type { ScanInput } from "../src/connui";

const dev = (address: string, name: string, rssi: number | null, is_octapro = false) => ({ address, name, rssi, is_octapro });
const AMP = dev("00:00:5E:00:53:01", "AB OctaPro BLE", -58, true);

describe("signalBars", () => {
  it.each([[-40, 3], [-60, 3], [-61, 2], [-75, 2], [-76, 1], [-90, 1], [-91, 0], [null, 0]])("%s -> %s", (r, b) => {
    expect(signalBars(r)).toBe(b);
  });
});

describe("normalizeScan / scanRows", () => {
  it("dedupes by address: strongest rssi, first non-empty name", () => {
    const out = normalizeScan([dev("A1", "", -70), dev("A1", "Pods", -50), dev("A1", "Other", -60)]);
    expect(out).toEqual([dev("A1", "Pods", -50)]);
  });
  it("orders OctaPro, named others, unnamed; rssi desc; ties by address; stable for any input order", () => {
    const list = [dev("U2", "", -40), dev("N2", "Pods", -80), dev("N1", "Hed", -80), AMP, dev("U1", "", -50)];
    const want = normalizeScan(list).map((d) => d.address);
    expect(want).toEqual(["00:00:5E:00:53:01", "N1", "N2", "U2", "U1"]);
    expect(normalizeScan([...list].reverse()).map((d) => d.address)).toEqual(want);
  });
  it("caps at 30 devices", () => {
    const many = Array.from({ length: 40 }, (_, i) => dev(`X${String(i).padStart(2, "0")}`, "N", -50 - i));
    expect(normalizeScan(many)).toHaveLength(30);
  });
  it("row text, classes and unnamed labels", () => {
    const list = normalizeScan([AMP, dev("AA:BB:CC:DD:53:20", "", -53), dev("H", "Headphones", null)]);
    const { rows } = scanRows(list, true, "00:00:5E:00:53:01");
    expect(rows.map((r) => r.cls)).toEqual(["amp", "other", "other"]);
    expect(rows[0].text).toBe("AB OctaPro BLE   -58 dBm  last used");
    expect(rows[0].bars).toBe(3);
    expect(rows[1].text).toBe("Headphones   - dBm");
    expect(rows[2].label).toBe("Unnamed device 5320");
    expect(rows[2].title).toBe("...:53:20");
  });
  it("hides others and unnamed without Show all; the owner report fixture", () => {
    const owner = normalizeScan([
      dev("H", "Headphones", -60), dev("a1", "", -53), dev("a2", "", -54), dev("a3", "", -70), dev("a4", "", -80), dev("a5", "", -90),
    ]);
    const off = scanRows(owner, false, null);
    expect(off.rows).toEqual([]);
    expect(off.others).toBe(6);
    expect(scanSummary(owner, false, 0)).toBe("No OctaPro found, 6 other devices nearby");
    const on = scanRows(owner, true, null);
    expect(on.rows.map((r) => r.label)).toEqual(["Headphones", "Unnamed device A1", "Unnamed device A2", "Unnamed device A3", "Unnamed device A4", "Unnamed device A5"]);
  });
});

describe("scanSummary", () => {
  it("counts amplifiers and others", () => {
    expect(scanSummary([AMP], false, 0)).toBe("Found 1 amplifier");
    expect(scanSummary(normalizeScan([AMP, dev("B", "AB OctaPro BLE", -70, true), dev("H", "Hed", -50)]), false, 0)).toBe("Found 2 amplifiers, 1 other device nearby");
    expect(scanSummary([], false, 0)).toBe("No devices found");
  });
  it("adds the visible range beyond six rows", () => {
    const list = normalizeScan([AMP, ...Array.from({ length: 9 }, (_, i) => dev(`o${i}`, "", -60 - i))]);
    expect(scanSummary(list, true, 0)).toBe("Found 1 amplifier, 9 other devices nearby (1-6 of 10)");
    expect(scanSummary(list, true, 4)).toBe("Found 1 amplifier, 9 other devices nearby (5-10 of 10)");
    expect(scanSummary(list, false, 0)).toBe("Found 1 amplifier, 9 other devices nearby");
  });
});

describe("pickSelection", () => {
  const list = normalizeScan([dev("H", "Hed", -40), AMP, dev("B", "AB OctaPro BLE", -70, true)]);
  it("keeps the previous address when still present and visible", () => {
    expect(pickSelection("B", list, null, false)).toBe(list.findIndex((d) => d.address === "B"));
  });
  it("falls back to the saved address, then the first amp, never an other row", () => {
    expect(pickSelection("gone", list, "B", false)).toBe(2 - 1);
    expect(pickSelection(null, list, null, false)).toBe(0);
    expect(pickSelection("H", list, null, false)).toBe(0);
    expect(pickSelection(null, normalizeScan([dev("H", "Hed", -40)]), null, true)).toBeNull();
  });
  it("keeps an other row when Show all is on", () => {
    expect(pickSelection("H", list, null, true)).toBe(list.findIndex((d) => d.address === "H"));
  });
});

const sv = (p: Partial<ScanInput> = {}): ScanInput => ({
  transport: "ble", devices: [], scanning: false, scanned: false, scan_started: null, show_all: false,
  error: null, message: null, scroll: 0, remembered: null, ...p,
});

describe("scanView", () => {
  it("not scanned yet", () => {
    const v = scanView(sv(), "linux", 0);
    expect(v.scanLabel).toBe("Scan");
    expect(v.help).toBe("Press Scan to look for the amplifier.");
    expect(v.message).toBe("");
  });
  it("scanning shows whole elapsed seconds, then the permission wait per platform", () => {
    const d = sv({ scanning: true, scan_started: 1000 });
    expect(scanView(d, "linux", 1000).help).toBe("Scanning for Bluetooth devices... 0 s");
    expect(scanView(d, "linux", 3400).help).toBe("Scanning for Bluetooth devices... 2 s");
    expect(scanView(d, "linux", 3400).scanLabel).toBe("Scanning...");
    const late = 1000 + (SCAN_SECONDS + 3) * 1000;
    expect(scanView(d, "darwin", late).help).toBe("Waiting for Bluetooth permission. If macOS asks whether OctaPro may use Bluetooth, choose Allow.");
    expect(scanView(d, "linux", late).help).toBe("The scan is taking longer than expected...");
    expect(scanView(d, "darwin", late - 1).help).toMatch(/^Scanning for/);
  });
  it("results with amps hide the help; only others: help unless Show all", () => {
    const withAmp = sv({ scanned: true, devices: normalizeScan([AMP]) });
    expect(scanView(withAmp, "linux", 0)).toMatchObject({ help: "", message: "Found 1 amplifier" });
    const others = sv({ scanned: true, devices: normalizeScan([dev("H", "Hed", -50)]) });
    expect(scanView(others, "linux", 0)).toMatchObject({
      help: "No OctaPro found. Is the amp powered and in range? Tick Show all to list the other devices.",
      message: "No OctaPro found, 1 other device nearby",
    });
    expect(scanView({ ...others, show_all: true }, "linux", 0).help).toBe("");
  });
  it("no devices at all", () => {
    expect(scanView(sv({ scanned: true }), "linux", 0)).toMatchObject({
      help: "No Bluetooth devices found. Is the amp powered and in range?", message: "No devices found",
    });
  });
  it("error: sentence and help; an explicit message wins over the summary", () => {
    const e = { code: CODE.ADAPTER_OFF, name: "ADAPTER_OFF", reason: "powered_off", detail: "x" };
    const v = scanView(sv({ scanned: true, error: e }), "darwin", 0);
    expect(v.message).toBe("Bluetooth is off.");
    expect(v.help).toBe("Turn Bluetooth on in Control Center or System Settings > Bluetooth, then press Scan.");
    const m = scanView(sv({ scanned: true, devices: normalizeScan([AMP]), message: "Connecting to AB OctaPro BLE..." }), "linux", 0);
    expect(m.message).toBe("Connecting to AB OctaPro BLE...");
    expect(m.help).toBe("");
  });
});

describe("errors", () => {
  const e = (code: number, reason?: string) => ({ code, message: "X", data: reason ? { reason } : undefined });
  it("sentences", () => {
    expect(errorSentence(e(CODE.PERMISSION_DENIED, "denied"))).toBe("Bluetooth access is not allowed.");
    expect(errorSentence(e(CODE.PERMISSION_DENIED, "unknown"))).toBe("Bluetooth access is not allowed.");
    expect(errorSentence(e(CODE.PERMISSION_DENIED, "restricted"))).toBe("Bluetooth access is restricted.");
    expect(errorSentence(e(CODE.ADAPTER_OFF))).toBe("Bluetooth is off.");
    expect(errorSentence(e(CODE.ADAPTER_OFF, "no_adapter"))).toBe("No Bluetooth adapter found.");
    expect(errorSentence(e(CODE.ADAPTER_OFF, "no_central"))).toBe("No Bluetooth adapter found.");
    expect(errorSentence(e(CODE.BLE_UNAVAILABLE))).toBe("Bluetooth support is not available in this build.");
    expect(errorSentence(e(CODE.DEVICE_NOT_FOUND))).toBe("Amplifier not found. Is it switched on and in range?");
    expect(errorSentence(e(CODE.TIMEOUT))).toBe("The amplifier did not answer in time.");
    expect(errorSentence(e(CODE.BUSY))).toBe("Disconnect first, then scan again.");
    expect(errorSentence(e(CODE.USB_LIBRARY_MISSING))).toBe(statusTitle(CODE.USB_LIBRARY_MISSING));
    expect(errorSentence({ code: -1, message: "weird" })).toBe("Connection failed.");
  });
  it("help per platform", () => {
    expect(errorHelp(CODE.PERMISSION_DENIED, "denied", "darwin")).toMatch(/^Open System Settings > Privacy & Security > Bluetooth/);
    expect(errorHelp(CODE.PERMISSION_DENIED, "denied", "linux")).toMatch(/^BlueZ refused access/);
    expect(errorHelp(CODE.PERMISSION_DENIED, "denied", "win32")).toMatch(/^Open Settings > Privacy & security > Radios/);
    expect(errorHelp(CODE.PERMISSION_DENIED, "restricted", "darwin")).toMatch(/^Bluetooth is restricted on this Mac/);
    expect(errorHelp(CODE.PERMISSION_DENIED, "restricted", "linux")).toMatch(/^BlueZ refused access/);
    expect(errorHelp(CODE.ADAPTER_OFF, null, "darwin")).toMatch(/^Turn Bluetooth on in Control Center/);
    expect(errorHelp(CODE.ADAPTER_OFF, "powered_off", "linux")).toMatch(/^Turn Bluetooth on \(bluetoothctl power on/);
    expect(errorHelp(CODE.ADAPTER_OFF, null, "win32")).toBe("Turn Bluetooth on in Settings > Bluetooth & devices, then press Scan.");
    expect(errorHelp(CODE.ADAPTER_OFF, "no_adapter", "darwin")).toBe("This Mac reports no Bluetooth hardware.");
    expect(errorHelp(CODE.ADAPTER_OFF, "no_central", "win32")).toBe("No Bluetooth LE adapter found. Check Device Manager > Bluetooth.");
    expect(errorHelp(CODE.BLE_UNAVAILABLE, null, "linux")).toBe("Bluetooth support is not available in this build. Use USB instead.");
    expect(errorHelp(CODE.TIMEOUT, null, "linux")).toBe("");
  });
  it("tooltip carries name, code and detail", () => {
    expect(errorTooltip({ code: -32012, name: "PERMISSION_DENIED", reason: "denied", detail: "bleak said no" })).toBe("PERMISSION_DENIED (-32012): bleak said no");
  });
});

describe("connStatsText", () => {
  it("is empty before the first link event", () => expect(connStatsText(undefined)).toBe(""));
  it("formats counters", () => {
    expect(connStatsText({ disconnects: 1, reconnects: 1, avg_reconnect_s: 1.25, longest_outage_s: null, uptime_s: 1, last: null }))
      .toBe("Drops 1  Reconnects 1  Avg 1.3 s  Longest -");
  });
});
