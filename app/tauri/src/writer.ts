// Maps store actions to engine calls (data-model.md "Actions"): pure `plan` + a sequential `Writer`.
import type { Action } from "./store";
import type { ChannelState, MixerState } from "./types";

export interface WritePlan {
  method: string;
  params: object;
  key?: string; // coalescing key (drags, typing); absent = direct call
}

const chOf = (s: MixerState, ch: number) => s.channels[ch - 1];

export function plan(a: Action, before: MixerState, after: MixerState): WritePlan[] {
  if (before === after) return []; // ignored (not connected / out of range)
  switch (a.type) {
    case "set_gain":
      return [{ method: "channel.set_gain", params: { ch: a.ch, db: chOf(after, a.ch).gain_db }, key: `gain:${a.ch}` }];
    case "toggle_mute":
      return [{ method: "channel.set_mute", params: { ch: a.ch, on: chOf(after, a.ch).muted } }];
    case "toggle_solo":
      return [{ method: "channel.solo", params: { ch: a.ch, on: after.solo === a.ch } }];
    case "toggle_phase":
      return [{ method: "channel.set_phase", params: { ch: a.ch, inverted: chOf(after, a.ch).phase_inverted } }];
    case "set_speaker":
      return [{ method: "channel.set_speaker_type", params: { ch: a.ch, type: a.speaker } }];
    case "set_master":
      return [{ method: "master.set_volume", params: { db: after.master.volume_db }, key: "master" }];
    case "toggle_master_mute":
      return [{ method: "master.set_mute", params: { on: after.master.muted } }];
    case "set_band": {
      const b = chOf(after, a.ch).eq[a.band - 1];
      return [{ method: "eq.set_band", params: { ch: a.ch, band: a.band, freq_hz: b.freq_hz, gain_db: b.gain_db, q: b.q }, key: `eq:${a.ch}:${a.band}` }];
    }
    case "toggle_pass":
      return [{ method: "eq.set_bypass", params: { ch: a.ch, on: chOf(after, a.ch).eq_bypass } }];
    case "reset_eq":
      return [{ method: "eq.reset", params: { ch: a.ch } }];
    case "set_hpf":
    case "set_lpf": {
      const kind = a.type === "set_hpf" ? "hpf" : "lpf";
      const x = chOf(after, a.ch)[kind];
      return [{ method: `xover.set_${kind}`, params: { ch: a.ch, freq_hz: x.freq_hz, slope_db_oct: x.slope_db_oct, type: x.type }, key: `${kind}:${a.ch}` }];
    }
    case "set_low_source":
      return [{ method: "source.set_low", params: { source: a.source } }];
    case "set_high_source":
      return [{ method: "source.set_high", params: { source: a.source } }];
    case "set_delay":
      return [{ method: "channel.set_delay", params: { ch: a.ch, ms: chOf(after, a.ch).delay_ms }, key: `delay:${a.ch}` }];
    case "set_delay_unit":
      return [{ method: "delay.set_unit", params: { unit: after.delay_unit } }];
    case "toggle_link": {
      const sel = before.selected_ch;
      const ticked = after.groups.some((g) => g.includes(sel) && g.includes(a.ch));
      const out: WritePlan[] = [];
      if (ticked) out.push({ method: "eq.set_bypass", params: { ch: a.ch, on: chOf(before, sel).eq_bypass } });
      out.push({ method: "link.set", params: { groups: after.groups } });
      return out;
    }
    default:
      return [];
  }
}

export interface WriterIo {
  call(method: string, params: object): Promise<unknown>;
  coalesced(method: string, key: string, params: object): Promise<void>;
  flush(key: string): Promise<unknown>;
}

function errText(e: unknown): string {
  if (e && typeof e === "object" && "message" in e) return String((e as { message: unknown }).message);
  return String(e);
}

export class Writer {
  private chain: Promise<void> = Promise.resolve();

  constructor(
    private readonly io: WriterIo,
    private readonly dispatch: (a: Action) => void,
    private readonly onError: (msg: string) => void,
  ) {}

  /** Run the writes of one action in order; resolves when they are done (errors are reported). */
  handle(a: Action, before: MixerState, after: MixerState): Promise<void> {
    const steps = plan(a, before, after);
    if (steps.length === 0) return this.chain;
    const commit = "commit" in a && a.commit === true;
    this.chain = this.chain.then(async () => {
      try {
        for (const w of steps) {
          if (w.key) {
            await this.io.coalesced(w.method, w.key, w.params);
            if (commit) await this.io.flush(w.key);
          } else {
            await this.io.call(w.method, w.params);
          }
        }
        if (a.type === "reset_eq") {
          const state = (await this.io.call("channel.read", { ch: a.ch })) as ChannelState;
          this.dispatch({ type: "channel_loaded", state });
        }
      } catch (e) {
        this.onError(errText(e));
      }
    });
    return this.chain;
  }

  idle(): Promise<void> {
    return this.chain;
  }
}
