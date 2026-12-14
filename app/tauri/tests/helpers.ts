// Test fixtures: a populated MixerState like the emulator's (bands at 50/100/250/1600 Hz).
import { initialState, reduce } from "../src/store";
import type { Action } from "../src/store";
import type { ChannelState, EqBand, MixerState, RoutingState } from "../src/types";

export function makeBands(): EqBand[] {
  const freqs = [20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800,
    1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000];
  return freqs.map((f, i) => ({ band: i + 1, freq_hz: f, gain_db: 0, q: 1 }));
}

const LEVEL_NAMES = [...[1, 2, 3, 4, 5, 6].map((n) => `HL-${n}`), ...[1, 2, 3, 4, 5, 6].map((n) => `LL-${n}`),
  "BT-L", "BT-R", "UDISK-L", "UDISK-R", "OPT-L", "OPT-R", "USB-L", "USB-R"];

/** Routing state like the emulator's: output n gets HL-n and LL-n at 100 %, the rest 0. */
export function makeRouting(ch: number): RoutingState {
  const levels: Record<string, number | null> = {};
  for (const n of LEVEL_NAMES) levels[n] = n === `HL-${ch}` || n === `LL-${ch}` ? 100 : 0;
  return { row_hex: "00".repeat(29), levels };
}

export function makeChannel(ch: number, over: Partial<ChannelState> = {}): ChannelState {
  return {
    routing: makeRouting(ch),
    ch, gain_db: -7, delay_ms: 0, muted: false, phase_inverted: false, speaker_type: 6,
    hpf: { freq_hz: 19.6, slope_db_oct: 24, type: "lr" },
    lpf: { freq_hz: 20600, slope_db_oct: 24, type: "lr" },
    eq: makeBands(), eq_bypass: null, ...over,
  };
}

export function loaded(over: { volume_db?: number } = {}): MixerState {
  let s = initialState();
  s = reduce(s, { type: "connection", state: "connected", firmware: "FW", device_count: 2 });
  const channels = Array.from({ length: 10 }, (_, i) => makeChannel(i + 1));
  return reduce(s, { type: "loaded", master: { volume_db: over.volume_db ?? 0 }, channels });
}

export function apply(s: MixerState, ...actions: Action[]): MixerState {
  return actions.reduce(reduce, s);
}
