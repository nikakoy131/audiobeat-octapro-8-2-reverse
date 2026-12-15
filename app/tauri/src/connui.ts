// Connection UX tables (feature 009, contracts/connection-ux.md): every state, label, colour,
// status text and device-menu entry of the connection controls lives here as pure functions; the
// views only render their output. All user-visible strings of that contract are in this file.
import { isBluetooth } from "./link";
import type { ConnStats } from "./types";

/** The part of `MixerState` these tables read (so this module does not import the store). */
export interface ConnInput {
  connection: "disconnected" | "connecting" | "connected";
  user_disconnected: boolean;
  reconnecting: number | null;
  transport: string | null;
  device_index: number;
  conn_error: ConnError | null;
  conn_quiet: boolean;
  conn_blocked: boolean;
  usb_devices: UsbDevices;
  ble_device: BleDevice | null;
}

export interface ConnError {
  code: number;
  name: string;
  reason: string | null;
  detail: string;
  at: number;
}

export interface UsbDevices {
  count: number | null; // null = not asked yet or the engine cannot tell
  missing: boolean; // the USB library could not be loaded (-32014)
}

export interface BleDevice {
  name: string;
  address: string;
}

/** Engine error codes (contracts/engine-api.md). */
export const CODE = {
  NOT_CONNECTED: -32001,
  DEVICE_NOT_FOUND: -32002,
  TIMEOUT: -32003,
  FORBIDDEN: -32005,
  TRANSPORT_ERROR: -32006,
  UNSUPPORTED_TRANSPORT: -32007,
  BUSY: -32008,
  BLE_UNAVAILABLE: -32010,
  ADAPTER_OFF: -32011,
  PERMISSION_DENIED: -32012,
  CANCELLED: -32013,
  USB_LIBRARY_MISSING: -32014,
} as const;

/** The status box is 96 px wide: at most this many characters (research R7). */
export const STATUS_MAX = 16;

// status texts shared with feature 008 (its rows 1-2)
export const STATUS_NO_AMP = "No amp found";
export const STATUS_NO_USB_LIBRARY = "No USB library";

const FINAL_CODES: ReadonlySet<number> = new Set([
  CODE.USB_LIBRARY_MISSING, CODE.ADAPTER_OFF, CODE.PERMISSION_DENIED, CODE.BLE_UNAVAILABLE,
  CODE.UNSUPPORTED_TRANSPORT, CODE.FORBIDDEN,
]);

/** Codes after which retrying cannot help (section 3 column "Retry after it": no). */
export const isFinal = (code: number | null | undefined): boolean => code !== null && code !== undefined && FINAL_CODES.has(code);

/** Status box text of an engine error (section 3). Empty for a cancelled request. */
export function statusFor(code: number | null | undefined, reason?: string | null): string {
  switch (code) {
    case CODE.DEVICE_NOT_FOUND: return STATUS_NO_AMP;
    case CODE.USB_LIBRARY_MISSING: return STATUS_NO_USB_LIBRARY;
    case CODE.ADAPTER_OFF: return reason === "no_adapter" ? "No BT adapter" : "Bluetooth off";
    case CODE.PERMISSION_DENIED: return "BT not allowed";
    case CODE.BLE_UNAVAILABLE: return "No BT support";
    case CODE.NOT_CONNECTED: return "Link lost";
    case CODE.TIMEOUT: return "No reply";
    case CODE.BUSY: return "Busy";
    case CODE.TRANSPORT_ERROR: return "Connect failed";
    case CODE.UNSUPPORTED_TRANSPORT: return "Not supported";
    case CODE.FORBIDDEN: return "Not allowed";
    case CODE.CANCELLED: return "";
    default: return "Connect failed";
  }
}

/** Longer sentence for the status box tooltip (a full sentence for every status text). */
export function statusTitle(code: number | null | undefined, reason?: string | null): string {
  switch (code) {
    case CODE.DEVICE_NOT_FOUND: return "No amplifier found. Is it plugged in and switched on?";
    case CODE.USB_LIBRARY_MISSING: return USB_LIBRARY_SENTENCE;
    case CODE.ADAPTER_OFF: return reason === "no_adapter" ? "No Bluetooth adapter found." : "Bluetooth is off.";
    case CODE.PERMISSION_DENIED: return "Bluetooth access is not allowed.";
    case CODE.BLE_UNAVAILABLE: return "Bluetooth support is not available in this build.";
    case CODE.NOT_CONNECTED: return "The link to the amplifier was lost.";
    case CODE.TIMEOUT: return "The amplifier did not answer in time.";
    case CODE.BUSY: return "The engine is busy. Disconnect first.";
    case CODE.UNSUPPORTED_TRANSPORT: return "This connection type is not supported here.";
    case CODE.FORBIDDEN: return "The engine refused this connection.";
    case CODE.CANCELLED: return "";
    default: return "Connecting to the amplifier failed.";
  }
}

export const USB_LIBRARY_SENTENCE =
  "USB library missing: the app could not load libusb, so it cannot reach the amplifier over USB.";

// --- 1 connection UI state -------------------------------------------------------------------

export type ConnUi = "blocked" | "connected" | "searching" | "connecting" | "retrying" | "idle";

export const isUsbKind = (transport: string | null | undefined): boolean => !isBluetooth(transport);

export function connUi(s: ConnInput): ConnUi {
  if (s.conn_blocked) return "blocked";
  if (s.connection === "connected") return "connected";
  if (isUsbKind(s.transport) && !s.user_disconnected) {
    if (s.conn_quiet && s.connection === "connecting") return "searching";
    if (s.connection === "disconnected" && s.conn_error?.code === CODE.DEVICE_NOT_FOUND) return "searching";
  }
  if (s.connection === "connecting") return "connecting";
  if (s.connection === "disconnected" && s.reconnecting !== null && !s.user_disconnected) return "retrying";
  return "idle";
}

// --- 2 top button ----------------------------------------------------------------------------

export type ButtonAction = "connect" | "stop" | "disconnect" | "none";

export interface ConnectButton {
  label: string;
  cls: "connected" | "connecting" | "disconnected";
  title: string;
  action: ButtonAction;
  disabled: boolean;
}

export function connectButton(s: ConnInput): ConnectButton {
  switch (connUi(s)) {
    case "connected":
      return { label: "Connected", cls: "connected", title: "Click to disconnect", action: "disconnect", disabled: false };
    case "connecting":
      return { label: "Connecting...", cls: "connecting", title: "Click to stop connecting", action: "stop", disabled: false };
    case "retrying": {
      const n = (s.reconnecting ?? 1) + 1;
      return { label: `Connecting (${n})`, cls: "connecting", title: `Retrying, attempt ${n}. Click to stop.`, action: "stop", disabled: false };
    }
    case "searching":
      return {
        label: "Connect", cls: "disconnected", action: "connect", disabled: false,
        title: "No amp found. Looking for a USB amp every 2 s. Click to try now.",
      };
    case "blocked":
      return { label: "Connect", cls: "disconnected", title: "Engine version mismatch: reinstall the app", action: "none", disabled: true };
    default:
      return { label: "Connect", cls: "disconnected", title: "Connect to the amplifier", action: "connect", disabled: false };
  }
}

// --- 4 device combo --------------------------------------------------------------------------

export interface MenuItem {
  value: string;
  label: string;
  disabled?: boolean;
  title?: string;
  action?: boolean; // opens something instead of choosing a device
}

export interface DeviceMenu {
  head: string;
  items: MenuItem[];
}

/** `AB OctaPro BLE` -> `OctaPro`; `BT` when the name is empty or longer than 10 characters. */
export function shortBtName(name: string | null | undefined): string {
  const short = (name ?? "").trim().replace(/^AB\s+/, "").replace(/\s+BLE$/, "").trim();
  return short === "" || short.length > 10 ? "BT" : short;
}

const btLabel = (name: string | null | undefined): string => {
  const short = shortBtName(name);
  return short === "BT" ? "BT" : `BT ${short}`;
};

export const USB_NONE_TITLE = "No USB amplifier found. Plug it in and switch it on.";

export function deviceMenu(s: ConnInput): DeviceMenu {
  const usb = s.usb_devices;
  const items: MenuItem[] = [];
  if (usb.missing) {
    items.push({ value: "usb:none", label: "USB (library missing)", disabled: true, title: USB_LIBRARY_SENTENCE });
  } else if (usb.count === null) {
    items.push({ value: "usb:0", label: "USB" });
  } else if (usb.count === 0) {
    items.push({ value: "usb:none", label: "USB (none found)", disabled: true, title: USB_NONE_TITLE });
  } else {
    for (let k = 0; k < usb.count; k++) items.push({ value: `usb:${k}`, label: `USB${k + 1}` });
  }
  if (s.ble_device) items.push({ value: "ble:saved", label: btLabel(s.ble_device.name) });
  items.push({ value: "ble:pick", label: "Bluetooth...", action: true });

  let head: string;
  if (isBluetooth(s.transport)) head = s.ble_device ? btLabel(s.ble_device.name) : "BT";
  else if (usb.missing || usb.count === 0) head = "No USB";
  else if (usb.count === null) head = "USB";
  else head = `USB${s.device_index + 1}`;
  return { head, items };
}

/** The menu value that is currently in use (for the list's "current" entry). */
export function currentDeviceValue(s: ConnInput): string {
  if (isBluetooth(s.transport)) return s.ble_device ? "ble:saved" : "";
  const usb = s.usb_devices;
  if (usb.missing || usb.count === 0) return "usb:none";
  return `usb:${usb.count === null ? 0 : s.device_index}`;
}

// --- 5 retry and start-up policy -------------------------------------------------------------

export interface StartPolicy {
  /** Try to connect when the app starts. */
  auto: boolean;
  /** Attempts before giving up (idle); null = keep trying. */
  maxAttempts: number | null;
}

export type TransportSource = "env" | "settings" | "default";

export const BLE_START_ATTEMPTS = 3;

/** Start-up policy (section 5). `kind` is the transport name of the start-up connection. */
export function startPolicy(source: TransportSource | undefined, kind: string, savedAddress: string | null): StartPolicy {
  if (source === "env") return { auto: true, maxAttempts: null };
  if (!isBluetooth(kind)) return { auto: true, maxAttempts: null };
  if (savedAddress) return { auto: true, maxAttempts: BLE_START_ATTEMPTS };
  return { auto: false, maxAttempts: 0 };
}

/** Policy of the top button's `connect` (section 5, "User connect"). */
export function userPolicy(kind: string, savedAddress: string | null): StartPolicy {
  if (!isBluetooth(kind)) return { auto: true, maxAttempts: null };
  if (savedAddress) return { auto: true, maxAttempts: BLE_START_ATTEMPTS };
  return { auto: false, maxAttempts: 0 };
}

// --- 6 connection dialog, scan view ----------------------------------------------------------


export interface ScanDev {
  address: string;
  name: string;
  rssi: number | null;
  is_octapro: boolean;
}

export const SCAN_SECONDS = 6;
export const MAX_SCAN_DEVICES = 30;
export const VISIBLE_ROWS = 6;

/** Bars 0..3 of the 007 link glyph for a signal strength. */
export function signalBars(rssi: number | null | undefined): number {
  if (rssi === null || rssi === undefined) return 0;
  if (rssi >= -60) return 3;
  if (rssi >= -75) return 2;
  if (rssi >= -90) return 1;
  return 0;
}

/** `...:53:01`: the last two octets only, so no full address ever shows in the UI. */
export const shortAddress = (a: string): string => `...:${a.split(":").slice(-2).join(":")}`;

const group = (d: ScanDev): number => (d.is_octapro ? 0 : d.name.trim() !== "" ? 1 : 2);

/** Dedupe by address (strongest rssi, first non-empty name), stable order, cap 30 (section 6). */
export function normalizeScan(devices: readonly ScanDev[]): ScanDev[] {
  const byAddr = new Map<string, ScanDev>();
  for (const d of devices) {
    const prev = byAddr.get(d.address);
    if (!prev) {
      byAddr.set(d.address, { ...d });
      continue;
    }
    const name = prev.name.trim() !== "" ? prev.name : d.name;
    const rssi = prev.rssi === null ? d.rssi : d.rssi === null ? prev.rssi : Math.max(prev.rssi, d.rssi);
    byAddr.set(d.address, { address: d.address, name, rssi, is_octapro: prev.is_octapro || d.is_octapro });
  }
  return [...byAddr.values()]
    .sort((a, b) =>
      group(a) - group(b) || (b.rssi ?? -999) - (a.rssi ?? -999) || (a.address < b.address ? -1 : a.address > b.address ? 1 : 0))
    .slice(0, MAX_SCAN_DEVICES);
}

export interface ScanRow {
  index: number; // position in the normalized list
  address: string;
  label: string;
  bars: number;
  right: string; // `-58 dBm` plus `  last used`
  text: string; // label + right (the bars glyph is drawn between them by the view)
  cls: "amp" | "other";
  title: string;
}

const isShown = (d: ScanDev, showAll: boolean): boolean => d.is_octapro || showAll;

export const unnamedLabel = (address: string): string => `Unnamed device ${address.replace(/[^0-9a-fA-F]/g, "").slice(-4).toUpperCase()}`;

/** Rows to list (all of them: the view windows them by scroll offset). */
export function scanRows(devices: readonly ScanDev[], showAll: boolean, saved: string | null): { rows: ScanRow[]; others: number } {
  const rows: ScanRow[] = [];
  devices.forEach((d, index) => {
    if (!isShown(d, showAll)) return;
    const label = d.name.trim() !== "" ? d.name : unnamedLabel(d.address);
    const right = `${d.rssi === null ? "-" : d.rssi} dBm${saved && d.address === saved ? "  last used" : ""}`;
    rows.push({ index, address: d.address, label, bars: signalBars(d.rssi), right, text: `${label}   ${right}`, cls: d.is_octapro ? "amp" : "other", title: shortAddress(d.address) });
  });
  return { rows, others: devices.filter((d) => !d.is_octapro).length };
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

/** The message line after a finished scan, with the ` (1-6 of N)` range beyond six rows. */
export function scanSummary(devices: readonly ScanDev[], showAll: boolean, offset: number): string {
  if (devices.length === 0) return "No devices found";
  const amps = devices.filter((d) => d.is_octapro).length;
  const others = devices.length - amps;
  let text: string;
  if (amps === 0) text = `No OctaPro found, ${plural(others, "other device", "other devices")} nearby`;
  else {
    text = `Found ${plural(amps, "amplifier", "amplifiers")}`;
    if (others > 0) text += `, ${plural(others, "other device", "other devices")} nearby`;
  }
  const shown = devices.filter((d) => isShown(d, showAll)).length;
  if (shown > VISIBLE_ROWS) text += ` (${offset + 1}-${Math.min(shown, offset + VISIBLE_ROWS)} of ${shown})`;
  return text;
}

/** Selected index after a scan or a Show all toggle: keep by address, else saved, else first amp. */
export function pickSelection(prev: string | null, devices: readonly ScanDev[], saved: string | null, showAll: boolean): number | null {
  const at = (addr: string | null): number => (addr === null ? -1 : devices.findIndex((d) => d.address === addr && isShown(d, showAll)));
  let i = at(prev);
  if (i < 0) i = at(saved);
  if (i < 0) i = devices.findIndex((d) => d.is_octapro);
  return i < 0 ? null : i;
}

export interface EngineErrorInfo {
  code: number;
  name: string;
  reason: string | null;
  detail: string;
}

/** Code, reason and detail of whatever the engine client threw. */
export function errorInfo(e: unknown): EngineErrorInfo {
  const o = (e && typeof e === "object" ? e : {}) as { code?: unknown; message?: unknown; data?: unknown };
  const data = (o.data && typeof o.data === "object" ? o.data : {}) as { reason?: unknown; detail?: unknown };
  const code = typeof o.code === "number" ? o.code : Number(o.code ?? 0) || 0;
  const name = typeof o.message === "string" ? o.message : String(e);
  return {
    code, name, reason: typeof data.reason === "string" ? data.reason : null,
    detail: typeof data.detail === "string" ? data.detail : name,
  };
}

/** The UI sentence of an engine error (section 6 error table). */
export function errorSentence(e: unknown): string {
  const { code, reason } = errorInfo(e);
  switch (code) {
    case CODE.PERMISSION_DENIED: return reason === "restricted" ? "Bluetooth access is restricted." : "Bluetooth access is not allowed.";
    case CODE.ADAPTER_OFF: return reason === "no_adapter" || reason === "no_central" ? "No Bluetooth adapter found." : "Bluetooth is off.";
    case CODE.BLE_UNAVAILABLE: return "Bluetooth support is not available in this build.";
    case CODE.DEVICE_NOT_FOUND: return "Amplifier not found. Is it switched on and in range?";
    case CODE.TIMEOUT: return "The amplifier did not answer in time.";
    case CODE.USB_LIBRARY_MISSING: return USB_LIBRARY_SENTENCE;
    case CODE.BUSY: return "Disconnect first, then scan again.";
    default: return "Connection failed.";
  }
}

/** Tooltip of the message line: the raw name, code and detail are one hover away. */
export const errorTooltip = (e: { code: number; name: string; detail: string; reason?: string | null }): string => `${e.name} (${e.code}): ${e.detail}`;

const BLUEZ_DENIED = "BlueZ refused access. Check that bluetoothd is running (systemctl status bluetooth) and that your user may use Bluetooth (bluetooth group or polkit rules).";

/** Help text under the rows for an error; empty when there is none (section 6). */
export function errorHelp(code: number, reason: string | null | undefined, platform: string | null | undefined): string {
  const os = platform === "darwin" ? "darwin" : platform === "win32" || platform === "windows" ? "win32" : "linux";
  switch (code) {
    case CODE.PERMISSION_DENIED:
      if (reason === "restricted" && os === "darwin") {
        return "Bluetooth is restricted on this Mac (for example by a management profile or Screen Time). Ask the administrator to allow it.";
      }
      if (os === "darwin") return "Open System Settings > Privacy & Security > Bluetooth and turn on OctaPro. Then press Scan again; if it still fails, quit and reopen OctaPro.";
      if (os === "win32") return "Open Settings > Privacy & security > Radios and allow apps to control device radios. Then press Scan again.";
      return BLUEZ_DENIED;
    case CODE.ADAPTER_OFF:
      if (reason === "no_adapter" || reason === "no_central") {
        if (os === "darwin") return "This Mac reports no Bluetooth hardware.";
        if (os === "win32") return "No Bluetooth LE adapter found. Check Device Manager > Bluetooth.";
        return "No Bluetooth adapter found. Plug in a Bluetooth LE adapter and check that bluetoothd is running (systemctl status bluetooth).";
      }
      if (os === "darwin") return "Turn Bluetooth on in Control Center or System Settings > Bluetooth, then press Scan.";
      if (os === "win32") return "Turn Bluetooth on in Settings > Bluetooth & devices, then press Scan.";
      return "Turn Bluetooth on (bluetoothctl power on, or your desktop's Bluetooth switch) and check that bluetoothd is running (systemctl status bluetooth).";
    case CODE.BLE_UNAVAILABLE: return "Bluetooth support is not available in this build. Use USB instead.";
    default: return "";
  }
}

/** The part of the connection dialog `scanView` reads. */
export interface ScanInput {
  transport: "usb" | "ble";
  devices: ScanDev[]; // normalized
  scanning: boolean;
  scanned: boolean;
  scan_started: number | null; // epoch ms
  show_all: boolean;
  error: EngineErrorInfo | null;
  message: string | null; // an explicit message (connecting, connected, ...) wins over the summary
  scroll: number;
  remembered: string | null;
}

export interface ScanView {
  help: string;
  message: string;
  scanLabel: string;
}

export function scanView(d: ScanInput, platform: string | null | undefined, now: number): ScanView {
  if (d.scanning) {
    const t = Math.max(0, now - (d.scan_started ?? now)) / 1000;
    let help: string;
    if (t >= SCAN_SECONDS + 3) {
      help = platform === "darwin"
        ? "Waiting for Bluetooth permission. If macOS asks whether OctaPro may use Bluetooth, choose Allow."
        : "The scan is taking longer than expected...";
    } else help = `Scanning for Bluetooth devices... ${Math.floor(t)} s`;
    return { help, message: d.message ?? "", scanLabel: "Scanning..." };
  }
  if (d.error) {
    return { help: errorHelp(d.error.code, d.error.reason, platform), message: errorSentence(d.error), scanLabel: "Scan" };
  }
  if (!d.scanned) {
    return { help: d.message ? "" : "Press Scan to look for the amplifier.", message: d.message ?? "", scanLabel: "Scan" };
  }
  const rows = scanRows(d.devices, d.show_all, d.remembered).rows;
  const message = d.message ?? scanSummary(d.devices, d.show_all, d.scroll);
  let help = "";
  if (rows.length === 0) {
    help = d.devices.length === 0
      ? "No Bluetooth devices found. Is the amp powered and in range?"
      : "No OctaPro found. Is the amp powered and in range? Tick Show all to list the other devices.";
  }
  return { help, message, scanLabel: "Scan" };
}

/** The counters line next to Copy log; empty until the first `event.link` of this session. */
export function connStatsText(c: ConnStats | undefined): string {
  if (!c) return "";
  const t = (v: number | null): string => (v === null ? "-" : `${v.toFixed(1)} s`);
  return `Drops ${c.disconnects}  Reconnects ${c.reconnects}  Avg ${t(c.avg_reconnect_s)}  Longest ${t(c.longest_outage_s)}`;
}
