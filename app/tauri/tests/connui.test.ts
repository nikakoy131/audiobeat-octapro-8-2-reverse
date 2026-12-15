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
