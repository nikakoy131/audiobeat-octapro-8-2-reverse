// Shapes shared by the store, writer, connection and views (data-model.md).
export interface Crossover {
  freq_hz: number;
  slope_db_oct: number;
  type: "lr" | "bessel" | "butterworth";
}

export interface EqBand {
  band: number; // 1..31
  freq_hz: number;
  gain_db: number;
  q: number;
}

/** RoutingState of a channel read (data-model.md): the CMD 0x20 row and its decoded levels. */
export interface RoutingState {
  row_hex: string;
  levels: Record<string, number | null>;
}

/** Reply of `channel.read` (engine ChannelState). */
export interface ChannelState {
  routing?: RoutingState;
  ch: number;
  gain_db: number;
  delay_ms: number;
  muted: boolean;
  phase_inverted: boolean;
  speaker_type: number; // 1..6 = HF, MF, LF, MHF, MLF, FF
  hpf: Crossover;
  lpf: Crossover;
  eq: EqBand[];
  eq_bypass: boolean | null;
}

export interface ChannelView extends Omit<ChannelState, "eq_bypass"> {
  eq_bypass: boolean;
}

export interface MasterState {
  volume_db: number;
  preset_slot?: number | null;
  noise_gate_db?: number;
  firmware?: string;
}

export type SensitivityName = "6v" | "20v" | "36v";

/** The open dialog or menu (data-model.md DialogState), discriminated on `kind`. */
export type DialogState =
  | { kind: "option_menu"; sub: null | "language" }
  | { kind: "sensitivity" }
  | { kind: "noise_gate"; text: string; message: string | null }
  | { kind: "fw_version" }
  | { kind: "sw_version" }
  | { kind: "bridge"; pending: boolean }
  | { kind: "save" | "load"; message: string | null; busy: boolean }
  | { kind: "eq_reset" }
  | ConnectionDialog;

export interface ScanDevice {
  address: string;
  name: string;
  rssi: number | null;
  is_octapro: boolean;
}

/** Connection dialog state (feature 007): transport choice, scan results, selected row, messages. */
export interface ConnectionDialog {
  kind: "connection";
  transport: "usb" | "ble";
  devices: ScanDevice[];
  selected: number | null;
  scanning: boolean;
  busy: boolean;
  message: string | null;
  remembered: string | null; // saved BLE address (shown only as "last used")
  // feature 009
  show_all: boolean; // also list the non-OctaPro devices
  scanned: boolean; // a scan has finished since the dialog opened
  scan_started: number | null; // epoch ms while scanning
  scroll: number; // first visible row
  auto_scan: boolean; // the scan was started by opening the dialog from the device box
  error: { code: number; name: string; reason: string | null; detail: string } | null;
}

/** Last connect / scan error of the connection manager (feature 009). */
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

export interface ConnLogLine {
  at: number; // epoch ms
  kind: string; // transport kind
  name: string; // error name
  detail: string;
}
export type DialogKind = DialogState["kind"];

export interface SessionState {
  bridged: boolean;
  sensitivity: SensitivityName;
  gate_on: boolean;
}

/** One RTT class of `link.stats` (op / block); null before the first sample. */
export interface RttClass {
  last_ms: number | null; ewma_ms: number | null; p95_ms: number | null; max_ms: number | null; samples: number;
}

/** `link.stats` / `event.link` (contracts/engine-api.md). */
/** Outage counters of the engine (FR-029); `last` describes the latest disconnect. */
export interface ConnStats {
  disconnects: number;
  reconnects: number;
  avg_reconnect_s: number | null;
  longest_outage_s: number | null;
  uptime_s: number | null;
  last: { cause: string; uptime_s: number; rtt_ms: number | null; reconnect_s: number | null } | null;
}

export interface LinkStats {
  transport: string | null;
  level: "good" | "slow" | "very_slow" | "stalled";
  level_class: "op" | "block" | null;
  rtt_ms: number | null;
  op: RttClass | null;
  block: RttClass | null;
  in_flight_ms: number | null;
  queue_depth: number;
  timeout_ms: number | null;
  heartbeat_interval_ms: number | null;
  timeouts_total: number;
  stale_frames: number;
  reconnects: number;
  mtu: number | null;
  mtu_low: boolean;
  simulated: boolean;
  conn?: ConnStats;
}

/** What `linkView` needs to know about the connection. */
export interface LinkConn {
  state: "disconnected" | "connecting" | "connected";
  transport: string | null;
  reconnecting: number | null; // attempt number while retrying
  stats_at: number | null; // epoch ms of the last event.link (or of the connect)
}

export interface LinkView {
  visible: boolean;
  text: string;
  level: "good" | "slow" | "very_slow" | "stalled";
  bars: 0 | 1 | 2 | 3;
  cls: "link-good" | "link-slow" | "link-very-slow" | "link-alert";
}

export type WriteStateName = "pending" | "waiting" | "failed";

export type Connection = "disconnected" | "connecting" | "connected";
export type LowSource = "high_level" | "low_level" | "optical" | "usb_audio";
export type HighSource = "bluetooth" | "usb_disk";
export type DelayUnit = "ms" | "cm" | "inch";
export const SPEAKER_NAMES = ["hf", "mf", "lf", "mhf", "mlf", "ff"] as const;
export type SpeakerName = (typeof SPEAKER_NAMES)[number];

export interface MixerState {
  connection: Connection;
  user_disconnected: boolean;
  device_index: number;
  device_count: number;
  master: {
    volume_db: number; muted: boolean; low_source: LowSource; high_source: HighSource;
    preset_slot: number | null; noise_gate_db: number;
  };
  delay_unit: DelayUnit;
  channels: ChannelView[]; // index 0 = CH1
  groups: number[][]; // sorted channel lists
  leaders: number[]; // per group: the channel whose table entry holds the mask (selected at edit)
  solo: number | null;
  selected_ch: number;
  selected_band: number;
  overlay: number[]; // sorted channel numbers whose curve is also shown
  selected_marker: number | null;
  status_text: string;
  firmware: string | null;
  // feature 003
  view: "eq" | "route";
  route_sel: { ch: number; col: number } | null;
  dialog: DialogState | null;
  session: SessionState; // not read back from the amp; defaults restored on every connect
  engine_version: string;
  app_version: string;
  // feature 007: link quality, pending writes, progressive read
  transport: string | null; // transport of the current / last connect attempt
  reconnecting: number | null; // attempt number while retrying, else null
  link: LinkStats | null;
  link_at: number | null; // epoch ms of the last event.link (or of the connect)
  pending: Record<string, WriteStateName>; // coalescing key -> state (applied keys are removed)
  pending_count: number;
  loaded: boolean[]; // per channel (index 0 = CH1): its block has been read since the connect
  // feature 009: connection UX
  conn_error: ConnError | null;
  conn_quiet: boolean; // the current attempt is a quiet USB search (never shows Connecting...)
  conn_blocked: boolean; // engine API mismatch
  usb_devices: UsbDevices;
  ble_device: BleDevice | null; // saved or connected Bluetooth amp
  platform: string | null; // from engine.hello
  conn_log: ConnLogLine[]; // last 50 connection events
}

/**
 * Crossover frequencies the original app shows after a speaker-type change (HPF, LPF in Hz;
 * 19.6 and 20600 are the OFF end stops). Only the speaker-type packet is sent: whether the amp
 * itself applies this table is unverified without hardware (research.md section 8).
 */
export const SPEAKER_FILTERS: Record<SpeakerName, readonly [number, number]> = {
  hf: [2200, 20600], mf: [300, 2200], lf: [19.6, 300], mhf: [600, 20600], mlf: [19.6, 1600], ff: [19.6, 20600],
};
