// MixerStore: pure reducer over MixerState (data-model.md "UI-side state" and "Actions").
// Values are clamped here, before any write; every UI action is ignored unless connected.
import {
  clamp, DELAY_MAX_MS, EQ_FREQ_MAX_HZ, EQ_FREQ_MIN_HZ, EQ_Q_MAX, EQ_Q_MIN, FILTER_MAX_HZ, FILTER_MIN_HZ,
  GAIN_MAX, GAIN_MIN, MASTER_MAX, MASTER_MIN, snap01,
} from "./format";
import { isBluetooth } from "./link";
import { routeName } from "./route";
import { SPEAKER_FILTERS, SPEAKER_NAMES } from "./types";
import type {
  BleDevice, ChannelState, ChannelView, Connection, ConnError, ConnLogLine, Crossover, DelayUnit, DialogKind, DialogState, HighSource,
  LinkStats, LowSource, MasterState, MixerState, SensitivityName, SpeakerName,
} from "./types";

export type Action =
  // connection and engine events
  | { type: "connection"; state: Connection; firmware?: string | null; device_count?: number }
  | { type: "user_disconnect" }
  | { type: "user_connect" }
  | { type: "set_device"; index: number }
  | { type: "loaded"; master: MasterState; channels: ChannelState[] }
  | { type: "channel_loaded"; state: ChannelState }
  | { type: "knob"; volume_db: number; source_name: string }
  | { type: "status"; text: string }
  // user actions
  | { type: "set_gain"; commit?: boolean; ch: number; db: number }
  | { type: "toggle_mute"; ch: number }
  | { type: "toggle_solo"; ch: number }
  | { type: "toggle_phase"; ch: number }
  | { type: "set_speaker"; ch: number; speaker: SpeakerName }
  | { type: "set_master"; commit?: boolean; db: number }
  | { type: "toggle_master_mute" }
  | { type: "set_band"; commit?: boolean; ch: number; band: number; freq_hz: number; gain_db: number; q: number }
  | { type: "toggle_pass"; ch: number }
  | { type: "set_hpf"; commit?: boolean; ch: number; change: Partial<Crossover> }
  | { type: "set_lpf"; commit?: boolean; ch: number; change: Partial<Crossover> }
  | { type: "set_low_source"; source: LowSource }
  | { type: "set_high_source"; source: HighSource }
  | { type: "set_delay"; commit?: boolean; ch: number; ms: number }
  | { type: "set_delay_unit"; unit: DelayUnit }
  | { type: "toggle_link"; ch: number }
  | { type: "select_ch"; ch: number }
  | { type: "select_band"; band: number }
  | { type: "toggle_overlay"; ch: number }
  | { type: "select_marker"; k: number }
  // feature 003: route matrix, dialogs, presets, option settings
  | { type: "toggle_route_view" }
  | { type: "select_route_cell"; sel: { ch: number; col: number } | null }
  | { type: "set_route"; ch: number; col: number; pct: number }
  | { type: "open_dialog"; kind: DialogKind; auto_scan?: boolean }
  // feature 009: connection UX
  | { type: "conn_error"; error: ConnError | null }
  | { type: "conn_quiet"; quiet: boolean }
  | { type: "conn_blocked"; blocked: boolean }
  | { type: "usb_devices"; count: number | null; missing: boolean }
  | { type: "ble_device"; device: BleDevice | null }
  | { type: "platform"; name: string | null }
  | { type: "conn_log"; line: ConnLogLine }
  | { type: "close_dialog" }
  | { type: "dialog_update"; patch: Record<string, unknown> }
  | { type: "set_sensitivity"; level: SensitivityName }
  | { type: "noise_gate_get" }
  | { type: "noise_gate_set"; text: string }
  | { type: "toggle_gate" }
  | { type: "bridge_ok" }
  | { type: "preset_save"; slot: number }
  | { type: "preset_recall"; slot: number }
  | { type: "preset_export" }
  | { type: "preset_import" }
  | { type: "eq_reset"; scope: "current" | "all" }
  // results of engine calls and engine info
  | { type: "master_loaded"; master: MasterState }
  | { type: "refreshed"; master?: MasterState; channels: ChannelState[] }
  | { type: "progress"; done: number; total: number }
  | { type: "engine_info"; engine_version: string }
  | { type: "app_info"; app_version: string }
  // feature 007: link, pending writes, progressive read
  | { type: "transport"; name: string | null }
  | { type: "reconnecting"; attempt: number | null }
  | { type: "link"; stats: LinkStats; at: number }
  | { type: "link_seen"; at: number }
  | { type: "write_state"; key: string; state: string; pending_count: number; error?: string | null }
  | { type: "write_clear"; key: string }
  | { type: "load_begin" }
  | { type: "reapply"; actions: Action[] }
  | { type: "amp_channel"; ch: number; patch: Partial<ChannelView> }
  | { type: "amp_master"; patch: Partial<MixerState["master"]> };

export const NOISE_GATE_MIN = -100;
export const NOISE_GATE_MAX = 0;
const SESSION_DEFAULTS = { bridged: false, sensitivity: "6v", gate_on: true } as const;

const LOW_BY_NAME: Record<string, LowSource> = {
  high_level: "high_level", low_level: "low_level", optical: "optical", usb_audio: "usb_audio",
};

export function initialState(): MixerState {
  const blank = (ch: number): ChannelView => ({
    ch, gain_db: 0, delay_ms: 0, muted: false, phase_inverted: false, speaker_type: 6,
    hpf: { freq_hz: FILTER_MIN_HZ, slope_db_oct: 24, type: "lr" },
    lpf: { freq_hz: FILTER_MAX_HZ, slope_db_oct: 24, type: "lr" },
    eq: [], eq_bypass: false, routing: { row_hex: "", levels: {} },
  });
  return {
    connection: "disconnected", user_disconnected: false, device_index: 0, device_count: 1,
    master: { volume_db: 0, muted: false, low_source: "high_level", high_source: "bluetooth",
      preset_slot: null, noise_gate_db: -88 },
    delay_unit: "ms", channels: Array.from({ length: 10 }, (_, i) => blank(i + 1)),
    groups: [], leaders: [], solo: null, selected_ch: 1, selected_band: 1, overlay: [], selected_marker: null,
    status_text: "", firmware: null,
    view: "eq", route_sel: null, dialog: null, session: { ...SESSION_DEFAULTS },
    engine_version: "", app_version: "",
    transport: null, reconnecting: null, link: null, link_at: null, pending: {}, pending_count: 0,
    loaded: Array.from({ length: 10 }, () => false),
    conn_error: null, conn_quiet: false, conn_blocked: false, usb_devices: { count: null, missing: false },
    ble_device: null, platform: null, conn_log: [],
  };
}

const ALL_LOADED = (v: boolean): boolean[] => Array.from({ length: 10 }, () => v);

/** Actions that edit one channel; they are ignored while that channel is not read yet (FR-019). */
function targetsUnloaded(s: MixerState, a: Action): boolean {
  switch (a.type) {
    case "set_gain": case "toggle_mute": case "toggle_solo": case "toggle_phase": case "set_speaker":
    case "set_band": case "toggle_pass": case "set_hpf": case "set_lpf": case "set_delay":
    case "toggle_link": case "set_route":
      return Number.isInteger(a.ch) && a.ch >= 1 && a.ch <= 10 && !s.loaded[a.ch - 1];
    default:
      return false;
  }
}

const view = (c: ChannelState): ChannelView => ({
  ...c, eq_bypass: c.eq_bypass === true, routing: c.routing ?? { row_hex: "", levels: {} },
});

const fmtGate = (db: number): string => db.toFixed(1);

function newDialog(s: MixerState, kind: DialogKind, autoScan = false): DialogState {
  switch (kind) {
    case "option_menu": return { kind, sub: null };
    case "noise_gate": return { kind, text: fmtGate(s.master.noise_gate_db), message: null };
    case "bridge": return { kind, pending: s.session.bridged };
    case "save": case "load": return { kind, message: null, busy: false };
    case "connection":
      return { kind, transport: autoScan || isBluetooth(s.transport) ? "ble" : "usb", devices: [], selected: null,
        scanning: false, busy: false, message: null, remembered: null,
        show_all: false, scanned: false, scan_started: null, scroll: 0, auto_scan: autoScan, error: null };
    default: return { kind } as DialogState;
  }
}

const masterOf = (s: MixerState, m: MasterState): MixerState["master"] => ({
  ...s.master, volume_db: m.volume_db,
  preset_slot: m.preset_slot !== undefined ? m.preset_slot : s.master.preset_slot,
  noise_gate_db: m.noise_gate_db !== undefined ? m.noise_gate_db : s.master.noise_gate_db,
});

function setRoute(s: MixerState, ch: number, col: number, pct: number): MixerState {
  const name = routeName(col, s.master.low_source);
  if (!name || !Number.isInteger(ch) || ch < 1 || ch > 10 || !Number.isFinite(pct)) return s;
  const level = clamp(Math.round(pct), 0, 100);
  return patch(s, ch, (c) => ({
    ...c, routing: { row_hex: c.routing?.row_hex ?? "", levels: { ...(c.routing?.levels ?? {}), [name]: level } },
  }));
}

function patch(s: MixerState, ch: number, f: (c: ChannelView) => ChannelView): MixerState {
  if (!Number.isInteger(ch) || ch < 1 || ch > 10) return s;
  const channels = s.channels.map((c) => (c.ch === ch ? f(c) : c));
  return { ...s, channels };
}

function groupOf(groups: number[][], ch: number): number[] | undefined {
  return groups.find((g) => g.includes(ch));
}

/** The channels linked to `ch` (including itself), or just `[ch]`. */
export function linkedWith(s: MixerState, ch: number): number[] {
  return groupOf(s.groups, ch) ?? [ch];
}

export function isLinked(s: MixerState, ch: number): boolean {
  return groupOf(s.groups, ch) !== undefined;
}

export function linkChecked(s: MixerState, ch: number): boolean {
  return ch === s.selected_ch || (groupOf(s.groups, s.selected_ch)?.includes(ch) ?? false);
}

/** Members of the selected channel's group other than itself (their CH buttons get the member look). */
export function linkMembers(s: MixerState): number[] {
  return (groupOf(s.groups, s.selected_ch) ?? []).filter((c) => c !== s.selected_ch);
}

/**
 * Link checkbox of the original (research.md section 5): the group that was edited moves to the
 * SELECTED channel's table entry (its leader); unticking the selected channel's own box dissolves the
 * whole group; ticking a channel of another group dissolves that old group; the EQ-pass state of the
 * selected channel is copied to a newly ticked channel.
 */
function toggleLink(s: MixerState, m: number): MixerState {
  const sel = s.selected_ch;
  if (m < 1 || m > 10) return s;
  const own = groupOf(s.groups, sel);
  const keep = (g: number[]): boolean => g !== own;
  const entries = s.groups.map((g, i) => ({ g, leader: s.leaders[i] ?? g[0] }));
  let next: Array<{ g: number[]; leader: number }>;
  let channels = s.channels;
  if (m === sel) {
    if (!own) return s;
    next = entries.filter((e) => keep(e.g)); // dissolve the whole group
  } else if (own?.includes(m)) {
    const rest = own.filter((c) => c !== m);
    next = entries.filter((e) => keep(e.g));
    if (rest.length >= 2) next.push({ g: rest, leader: sel });
  } else {
    const other = groupOf(s.groups, m);
    next = entries.filter((e) => e.g !== other && keep(e.g)); // the old group of m is dissolved
    next.push({ g: [...(own ?? [sel]), m].sort((a, b) => a - b), leader: sel });
    const pass = s.channels[sel - 1].eq_bypass;
    if (s.channels[m - 1].eq_bypass !== pass) {
      channels = s.channels.map((c) => (c.ch === m ? { ...c, eq_bypass: pass } : c));
    }
  }
  next.sort((a, b) => a.g[0] - b.g[0]);
  return { ...s, channels, groups: next.map((e) => e.g), leaders: next.map((e) => e.leader) };
}

function solo(s: MixerState, ch: number): MixerState {
  if (ch < 1 || ch > 10) return s;
  if (s.solo === ch) {
    return { ...s, solo: null, channels: s.channels.map((c) => (c.ch === ch ? c : { ...c, muted: false })) };
  }
  return { ...s, solo: ch, channels: s.channels.map((c) => (c.ch === ch ? c : { ...c, muted: true })) };
}

const crossover = (cur: Crossover, ch: Partial<Crossover>): Crossover => ({
  freq_hz: clamp(ch.freq_hz ?? cur.freq_hz, FILTER_MIN_HZ, FILTER_MAX_HZ),
  slope_db_oct: clamp(Math.round((ch.slope_db_oct ?? cur.slope_db_oct) / 6) * 6, 6, 48),
  type: ch.type ?? cur.type,
});

/** Set a filter with the original's mutual clamp: HPF never above the LPF, LPF never below the HPF. */
function setFilter(s: MixerState, ch: number, kind: "hpf" | "lpf", change: Partial<Crossover>): MixerState {
  const members = linkedWith(s, ch);
  const channels = s.channels.map((c) => {
    if (!members.includes(c.ch)) return c;
    const x = crossover(c[kind], change); // linked members copy the edit (UI only, no packets)
    if (c.ch !== ch) return { ...c, [kind]: x };
    const other = c[kind === "hpf" ? "lpf" : "hpf"].freq_hz;
    const freq = kind === "hpf" ? Math.min(x.freq_hz, other) : Math.max(x.freq_hz, other);
    return { ...c, [kind]: { ...x, freq_hz: freq } };
  });
  return { ...s, channels };
}

function setBand(s: MixerState, a: { ch: number; band: number; freq_hz: number; gain_db: number; q: number }): MixerState {
  const members = linkedWith(s, a.ch);
  const old = s.channels[a.ch - 1].eq.find((b) => b.band === a.band);
  if (!old) return s;
  const want = {
    freq_hz: clamp(a.freq_hz, EQ_FREQ_MIN_HZ, EQ_FREQ_MAX_HZ),
    gain_db: clamp(snap01(a.gain_db), -12, 12),
    q: clamp(snap01(a.q), EQ_Q_MIN, EQ_Q_MAX),
  };
  const changed = (["freq_hz", "gain_db", "q"] as const).filter((k) => want[k] !== old[k]);
  return patchMany(s, members, (c) => ({
    ...c,
    eq: c.eq.map((b) => {
      if (b.band !== a.band) return b;
      if (c.ch === a.ch) return { band: b.band, ...want };
      const r = { ...b };
      for (const k of changed) r[k] = want[k];
      return r;
    }),
  }));
}

/** A linked gain change moves the other members by the same amount (research.md section 5). */
function setGain(s: MixerState, ch: number, db: number): MixerState {
  if (!Number.isInteger(ch) || ch < 1 || ch > 10) return s;
  const members = linkedWith(s, ch);
  const next = clamp(snap01(db), GAIN_MIN, GAIN_MAX);
  const delta = next - s.channels[ch - 1].gain_db;
  return patchMany(s, members, (c) => ({
    ...c, gain_db: c.ch === ch ? next : clamp(snap01(c.gain_db + delta), GAIN_MIN, GAIN_MAX),
  }));
}

function patchMany(s: MixerState, chs: number[], f: (c: ChannelView) => ChannelView): MixerState {
  return { ...s, channels: s.channels.map((c) => (chs.includes(c.ch) ? f(c) : c)) };
}

export function reduce(s: MixerState, a: Action): MixerState {
  switch (a.type) {
    case "connection":
      return {
        ...s, connection: a.state, reconnecting: a.state === "connected" ? null : s.reconnecting,
        conn_error: a.state === "connected" ? null : s.conn_error,
        conn_quiet: a.state === "connected" ? false : s.conn_quiet,
        usb_devices: a.state === "connected" && a.device_count !== undefined && !isBluetooth(s.transport)
          ? { count: a.device_count, missing: false } : s.usb_devices,
        // values read before a drop are not current any more: marked unloaded until re-read
        loaded: (a.state === "connected" && s.connection !== "connected")
          || (a.state === "disconnected" && s.connection === "connected") ? ALL_LOADED(false) : s.loaded,
        link_at: a.state === "connected" && s.connection !== "connected" ? null : s.link_at,
        firmware: a.firmware !== undefined ? a.firmware : s.firmware,
        device_count: a.device_count ?? s.device_count,
        session: a.state === "connected" && s.connection !== "connected" ? { ...SESSION_DEFAULTS } : s.session,
      };
    case "user_disconnect": return { ...s, connection: "disconnected", user_disconnected: true };
    case "user_connect": return { ...s, user_disconnected: false };
    case "set_device": return { ...s, device_index: Math.max(0, a.index) };
    case "status": return { ...s, status_text: a.text };
    case "load_begin":
      return {
        ...s, loaded: ALL_LOADED(false), master: { ...s.master, muted: false, high_source: "bluetooth" },
        delay_unit: "ms", groups: [], leaders: [], solo: null, selected_marker: null, route_sel: null,
      };
    case "transport": return { ...s, transport: a.name };
    case "reconnecting": return { ...s, reconnecting: a.attempt };
    case "link": return { ...s, link: a.stats, link_at: a.at };
    case "link_seen": return s.link_at === null ? { ...s, link_at: a.at } : s;
    case "write_state": {
      const pending = { ...s.pending };
      if (a.state === "pending" || a.state === "waiting" || a.state === "failed") pending[a.key] = a.state;
      else delete pending[a.key];
      return { ...s, pending, pending_count: a.pending_count };
    }
    case "write_clear": {
      if (s.pending[a.key] !== "failed") return s;
      const pending = { ...s.pending };
      delete pending[a.key];
      return { ...s, pending };
    }
    case "reapply": return a.actions.reduce(reduce, s);
    case "amp_channel": return patch(s, a.ch, (c) => ({ ...c, ...a.patch }));
    case "amp_master": return { ...s, master: { ...s.master, ...a.patch } };
    case "loaded":
      return {
        ...s, loaded: ALL_LOADED(true), channels: a.channels.map(view),
        master: { ...masterOf(s, a.master), muted: false, high_source: "bluetooth" },
        delay_unit: "ms", groups: [], leaders: [], solo: null, selected_marker: null, route_sel: null,
      };
    case "refreshed":
      return { ...s, loaded: ALL_LOADED(true), channels: a.channels.map(view), master: a.master ? masterOf(s, a.master) : s.master, route_sel: null };
    case "master_loaded": {
      const master = masterOf(s, a.master);
      const d = s.dialog;
      const dialog = d?.kind === "noise_gate" ? { ...d, text: fmtGate(master.noise_gate_db) } : d;
      return { ...s, master, dialog };
    }
    case "toggle_route_view": return { ...s, view: s.view === "eq" ? "route" : "eq", route_sel: null };
    case "open_dialog": return { ...s, dialog: newDialog(s, a.kind, a.auto_scan === true) };
    case "conn_error": return { ...s, conn_error: a.error };
    case "conn_quiet": return { ...s, conn_quiet: a.quiet };
    case "conn_blocked": return { ...s, conn_blocked: a.blocked };
    case "usb_devices": return { ...s, usb_devices: { count: a.count, missing: a.missing } };
    case "ble_device": return { ...s, ble_device: a.device };
    case "platform": return { ...s, platform: a.name };
    case "conn_log": return { ...s, conn_log: [...s.conn_log, a.line].slice(-50) };
    case "close_dialog": return { ...s, dialog: null };
    case "dialog_update": return s.dialog ? { ...s, dialog: { ...s.dialog, ...a.patch } as DialogState } : s;
    case "progress": {
      const d = s.dialog;
      return d && (d.kind === "save" || d.kind === "load")
        ? { ...s, dialog: { ...d, message: `${a.done} / ${a.total}` } } : s;
    }
    case "engine_info": return { ...s, engine_version: a.engine_version };
    case "app_info": return { ...s, app_version: a.app_version };
    case "channel_loaded": {
      const ch = a.state.ch;
      const next = patch(s, ch, () => view(a.state));
      return next === s || ch < 1 || ch > 10 ? next : { ...next, loaded: s.loaded.map((l, i) => (i === ch - 1 ? true : l)) };
    }
    case "knob": {
      const low = LOW_BY_NAME[a.source_name];
      return { ...s, master: { ...s.master, volume_db: a.volume_db, low_source: low ?? s.master.low_source } };
    }
    default:
      break;
  }
  if (s.connection !== "connected" || targetsUnloaded(s, a)) return s;
  switch (a.type) {
    case "set_gain": return setGain(s, a.ch, a.db);
    case "toggle_mute": return patch(s, a.ch, (c) => ({ ...c, muted: !c.muted }));
    case "toggle_solo": return solo(s, a.ch);
    case "toggle_phase": return patch(s, a.ch, (c) => ({ ...c, phase_inverted: !c.phase_inverted }));
    case "set_speaker": {
      // as the original: the table frequencies replace the filter frequencies, slope and type stay
      const [hp, lp] = SPEAKER_FILTERS[a.speaker];
      return patch(s, a.ch, (c) => ({
        ...c, speaker_type: SPEAKER_NAMES.indexOf(a.speaker) + 1,
        hpf: { ...c.hpf, freq_hz: hp }, lpf: { ...c.lpf, freq_hz: lp },
      }));
    }
    case "set_master": return { ...s, master: { ...s.master, volume_db: clamp(snap01(a.db), MASTER_MIN, MASTER_MAX) } };
    case "toggle_master_mute": return { ...s, master: { ...s.master, muted: !s.master.muted } };
    case "set_band": return setBand(s, a);
    case "toggle_pass": return patch(s, a.ch, (c) => ({ ...c, eq_bypass: !c.eq_bypass }));
    case "set_hpf": return setFilter(s, a.ch, "hpf", a.change);
    case "set_lpf": return setFilter(s, a.ch, "lpf", a.change);
    case "set_low_source": return { ...s, master: { ...s.master, low_source: a.source } };
    case "set_high_source": return { ...s, master: { ...s.master, high_source: a.source } };
    case "set_delay": return patch(s, a.ch, (c) => ({ ...c, delay_ms: clamp(a.ms, 0, DELAY_MAX_MS) }));
    case "set_delay_unit": return { ...s, delay_unit: a.unit };
    case "toggle_link": return toggleLink(s, a.ch);
    case "select_ch": return a.ch >= 1 && a.ch <= 10 ? { ...s, selected_ch: a.ch, selected_band: 1 } : s;
    case "select_band": return a.band >= 1 && a.band <= 31 ? { ...s, selected_band: a.band } : s;
    case "toggle_overlay": {
      const has = s.overlay.includes(a.ch);
      const overlay = has ? s.overlay.filter((c) => c !== a.ch) : [...s.overlay, a.ch].sort((x, y) => x - y);
      return { ...s, overlay };
    }
    case "select_marker": return a.k >= 1 && a.k <= 10 ? { ...s, selected_marker: a.k, selected_ch: a.k } : s;
    case "select_route_cell": {
      const c = a.sel;
      if (c === null) return s.route_sel === null ? s : { ...s, route_sel: null };
      return c.ch >= 1 && c.ch <= 10 && c.col >= 1 && c.col <= 14 ? { ...s, route_sel: { ch: c.ch, col: c.col } } : s;
    }
    case "set_route": return setRoute(s, a.ch, a.col, a.pct);
    case "set_sensitivity": return { ...s, session: { ...s.session, sensitivity: a.level } };
    case "noise_gate_get": return { ...s };
    case "noise_gate_set": {
      const d = s.dialog;
      if (!/^-?\d+(\.\d+)?$/.test(a.text.trim())) return s;
      const db = clamp(Math.round(Number(a.text) * 10) / 10, NOISE_GATE_MIN, NOISE_GATE_MAX);
      return {
        ...s, master: { ...s.master, noise_gate_db: db },
        dialog: d?.kind === "noise_gate" ? { ...d, text: fmtGate(db), message: null } : d,
      };
    }
    case "toggle_gate": return { ...s, session: { ...s.session, gate_on: !s.session.gate_on } };
    case "bridge_ok": {
      const d = s.dialog;
      if (d?.kind !== "bridge") return s;
      return d.pending === s.session.bridged
        ? { ...s, dialog: null }
        : { ...s, dialog: null, groups: [], leaders: [], session: { ...s.session, bridged: d.pending } };
    }
    case "preset_save":
      return a.slot >= 1 && a.slot <= 6 ? { ...s, dialog: null, master: { ...s.master, preset_slot: a.slot } } : s;
    case "preset_recall": return a.slot >= 1 && a.slot <= 6 ? { ...s, dialog: null, groups: [], leaders: [] } : s;
    case "preset_export":
    case "preset_import": {
      const d = s.dialog;
      return d && (d.kind === "save" || d.kind === "load") ? { ...s, dialog: { ...d, busy: true, message: null } } : s;
    }
    case "eq_reset": return { ...s, dialog: null };
    default: return s;
  }
}

export class Store {
  private listeners = new Set<(s: MixerState, a: Action, before: MixerState) => void>();
  constructor(public state: MixerState = initialState()) {}
  subscribe(fn: (s: MixerState, a: Action, before: MixerState) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }
  dispatch = (a: Action): void => {
    const before = this.state;
    this.state = reduce(before, a);
    for (const l of this.listeners) l(this.state, a, before);
  };
}
