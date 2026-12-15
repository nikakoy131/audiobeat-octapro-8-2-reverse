// Connection UX tables (feature 009, contracts/connection-ux.md): every state, label, colour,
// status text and device-menu entry of the connection controls lives here as pure functions; the
// views only render their output. All user-visible strings of that contract are in this file.
import { isBluetooth } from "./link";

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
