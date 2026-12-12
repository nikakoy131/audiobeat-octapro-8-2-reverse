// MixerStore: pure reducer over MixerState (data-model.md "UI-side state" and "Actions").
// Values are clamped here, before any write; every UI action is ignored unless connected.
import {
  clamp, DELAY_MAX_MS, FILTER_MAX_HZ, FILTER_MIN_HZ, GAIN_MAX, GAIN_MIN, MASTER_MAX, MASTER_MIN,
  snap01,
} from "./format";
import { SPEAKER_NAMES } from "./types";
import type {
  ChannelState, ChannelView, Connection, Crossover, DelayUnit, HighSource, LowSource,
  MasterState, MixerState, SpeakerName,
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
  | { type: "reset_eq"; ch: number }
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
  | { type: "select_marker"; k: number };

const LOW_BY_NAME: Record<string, LowSource> = {
  high_level: "high_level", low_level: "low_level", optical: "optical", usb_audio: "usb_audio",
};

export function initialState(): MixerState {
  const blank = (ch: number): ChannelView => ({
    ch, gain_db: 0, delay_ms: 0, muted: false, phase_inverted: false, speaker_type: 6,
    hpf: { freq_hz: FILTER_MIN_HZ, slope_db_oct: 24, type: "lr" },
    lpf: { freq_hz: FILTER_MAX_HZ, slope_db_oct: 24, type: "lr" },
    eq: [], eq_bypass: false,
  });
  return {
    connection: "disconnected", user_disconnected: false, device_index: 0, device_count: 1,
    master: { volume_db: 0, muted: false, low_source: "high_level", high_source: "bluetooth" },
    delay_unit: "ms", channels: Array.from({ length: 10 }, (_, i) => blank(i + 1)),
    groups: [], solo: null, selected_ch: 1, selected_band: 1, overlay: [], selected_marker: null,
    status_text: "", firmware: null,
  };
}

const view = (c: ChannelState): ChannelView => ({ ...c, eq_bypass: c.eq_bypass === true });

function patch(s: MixerState, ch: number, f: (c: ChannelView) => ChannelView): MixerState {
  if (!Number.isInteger(ch) || ch < 1 || ch > 10) return s;
  const channels = s.channels.map((c) => (c.ch === ch ? f(c) : c));
  return { ...s, channels };
}

function groupOf(groups: number[][], ch: number): number[] | undefined {
  return groups.find((g) => g.includes(ch));
}

export function linkChecked(s: MixerState, ch: number): boolean {
  return ch === s.selected_ch || (groupOf(s.groups, s.selected_ch)?.includes(ch) ?? false);
}

function toggleLink(s: MixerState, m: number): MixerState {
  const sel = s.selected_ch;
  if (m === sel || m < 1 || m > 10) return s;
  const own = groupOf(s.groups, sel);
  let groups: number[][];
  if (own?.includes(m)) {
    groups = s.groups.map((g) => (g === own ? g.filter((c) => c !== m) : g));
  } else {
    const without = s.groups.map((g) => g.filter((c) => c !== m));
    const ownNow = groupOf(without, sel);
    groups = ownNow
      ? without.map((g) => (g === ownNow ? [...g, m] : g))
      : [...without, [sel, m]];
  }
  groups = groups.filter((g) => g.length >= 2).map((g) => [...g].sort((a, b) => a - b));
  groups.sort((a, b) => a[0] - b[0]);
  return { ...s, groups };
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

export function reduce(s: MixerState, a: Action): MixerState {
  switch (a.type) {
    case "connection":
      return {
        ...s, connection: a.state, firmware: a.firmware !== undefined ? a.firmware : s.firmware,
        device_count: a.device_count ?? s.device_count,
      };
    case "user_disconnect": return { ...s, connection: "disconnected", user_disconnected: true };
    case "user_connect": return { ...s, user_disconnected: false };
    case "set_device": return { ...s, device_index: Math.max(0, a.index) };
    case "status": return { ...s, status_text: a.text };
    case "loaded":
      return {
        ...s, channels: a.channels.map(view),
        master: { volume_db: a.master.volume_db, muted: false, low_source: s.master.low_source, high_source: "bluetooth" },
        delay_unit: "ms", groups: [], solo: null, selected_marker: null,
      };
    case "channel_loaded": return patch(s, a.state.ch, () => view(a.state));
    case "knob": {
      const low = LOW_BY_NAME[a.source_name];
      return { ...s, master: { ...s.master, volume_db: a.volume_db, low_source: low ?? s.master.low_source } };
    }
    default:
      break;
  }
  if (s.connection !== "connected") return s;
  switch (a.type) {
    case "set_gain": return patch(s, a.ch, (c) => ({ ...c, gain_db: clamp(snap01(a.db), GAIN_MIN, GAIN_MAX) }));
    case "toggle_mute": return patch(s, a.ch, (c) => ({ ...c, muted: !c.muted }));
    case "toggle_solo": return solo(s, a.ch);
    case "toggle_phase": return patch(s, a.ch, (c) => ({ ...c, phase_inverted: !c.phase_inverted }));
    case "set_speaker": return patch(s, a.ch, (c) => ({ ...c, speaker_type: SPEAKER_NAMES.indexOf(a.speaker) + 1 }));
    case "set_master": return { ...s, master: { ...s.master, volume_db: clamp(snap01(a.db), MASTER_MIN, MASTER_MAX) } };
    case "toggle_master_mute": return { ...s, master: { ...s.master, muted: !s.master.muted } };
    case "set_band":
      return patch(s, a.ch, (c) => ({
        ...c,
        eq: c.eq.map((b) => b.band !== a.band ? b : {
          band: b.band,
          freq_hz: clamp(a.freq_hz, FILTER_MIN_HZ, FILTER_MAX_HZ),
          gain_db: clamp(snap01(a.gain_db), -12, 12),
          q: clamp(snap01(a.q), 0.4, 20),
        }),
      }));
    case "toggle_pass": return patch(s, a.ch, (c) => ({ ...c, eq_bypass: !c.eq_bypass }));
    case "reset_eq": return { ...s }; // new object so it is not "ignored"; the writer re-reads the channel
    case "set_hpf": return patch(s, a.ch, (c) => ({ ...c, hpf: crossover(c.hpf, a.change) }));
    case "set_lpf": return patch(s, a.ch, (c) => ({ ...c, lpf: crossover(c.lpf, a.change) }));
    case "set_low_source": return { ...s, master: { ...s.master, low_source: a.source } };
    case "set_high_source": return { ...s, master: { ...s.master, high_source: a.source } };
    case "set_delay": return patch(s, a.ch, (c) => ({ ...c, delay_ms: clamp(a.ms, 0, DELAY_MAX_MS) }));
    case "set_delay_unit": return { ...s, delay_unit: a.unit };
    case "toggle_link": return toggleLink(s, a.ch);
    case "select_ch": return a.ch >= 1 && a.ch <= 10 ? { ...s, selected_ch: a.ch } : s;
    case "select_band": return a.band >= 1 && a.band <= 31 ? { ...s, selected_band: a.band } : s;
    case "toggle_overlay": {
      const has = s.overlay.includes(a.ch);
      const overlay = has ? s.overlay.filter((c) => c !== a.ch) : [...s.overlay, a.ch].sort((x, y) => x - y);
      return { ...s, overlay };
    }
    case "select_marker": return a.k >= 1 && a.k <= 10 ? { ...s, selected_marker: a.k, selected_ch: a.k } : s;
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
