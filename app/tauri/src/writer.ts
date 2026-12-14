// Maps store actions to engine calls (data-model.md "Actions"): pure `plan` + a sequential `Writer`.
import { isLinked } from "./store";
import type { Action } from "./store";
import { routeName } from "./route";
import type { ChannelState, MasterState, MixerState } from "./types";

export interface WritePlan {
  method: string;
  params: object;
  key?: string; // coalescing key (drags, typing); absent = direct call
}

const chOf = (s: MixerState, ch: number) => s.channels[ch - 1];

export function plan(a: Action, before: MixerState, after: MixerState): WritePlan[] {
  if (before === after) return []; // ignored (not connected / out of range)
  switch (a.type) {
    case "set_gain": {
      const out: WritePlan[] = [{ method: "channel.set_gain", params: { ch: a.ch, db: chOf(after, a.ch).gain_db }, key: `gain:${a.ch}` }];
      // while links exist the original also pushes the (mirrored) gains of all ten channels (CMD 0x2c)
      if (isLinked(after, a.ch)) out.push({ method: "channel.set_gains", params: { gains_db: after.channels.map((c) => c.gain_db) }, key: "gains" });
      return out;
    }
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
    case "set_hpf":
    case "set_lpf": {
      const kind = a.type === "set_hpf" ? "hpf" : "lpf";
      const send = (k: "hpf" | "lpf"): WritePlan => {
        const x = chOf(after, a.ch)[k];
        return { method: `xover.set_${k}`, params: { ch: a.ch, freq_hz: x.freq_hz, slope_db_oct: x.slope_db_oct, type: x.type }, key: `${k}:${a.ch}` };
      };
      const out = [send(kind)];
      // an HPF pushed into the LPF re-sends the LPF as well (research.md section 3)
      if (a.type === "set_hpf" && a.change.freq_hz !== undefined && a.change.freq_hz > chOf(before, a.ch).lpf.freq_hz) out.push(send("lpf"));
      return out;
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
      const ticked = a.ch !== sel && after.groups.some((g) => g.includes(sel) && g.includes(a.ch));
      const out: WritePlan[] = [];
      // the EQ-pass state is copied only to a newly ticked channel that differs
      if (ticked && chOf(before, a.ch).eq_bypass !== chOf(before, sel).eq_bypass) {
        out.push({ method: "eq.set_bypass", params: { ch: a.ch, on: chOf(before, sel).eq_bypass } });
      }
      out.push({ method: "link.set", params: { groups: after.groups, leaders: after.leaders } });
      return out;
    }
    case "set_route": {
      const name = routeName(a.col, after.master.low_source);
      const level = name ? after.channels[a.ch - 1].routing?.levels[name] : undefined;
      return name && level != null ? [{ method: "routing.set", params: { ch: a.ch, changes: { [name]: level } } }] : [];
    }
    case "set_sensitivity":
      return [{ method: "sensitivity.set", params: { level: after.session.sensitivity } }];
    case "noise_gate_get":
      return [{ method: "noise_gate.measure", params: {} }];
    case "noise_gate_set":
      return [{ method: "noise_gate.set_threshold", params: { db: after.master.noise_gate_db } }];
    case "toggle_gate":
      return [{ method: "noise_gate.set_enabled", params: { on: after.session.gate_on } }];
    case "bridge_ok":
      return before.session.bridged === after.session.bridged ? []
        : [{ method: "bridge.set", params: { on: after.session.bridged } }];
    case "preset_save":
      return [{ method: "preset.save", params: { slot: a.slot } }];
    case "preset_recall":
      return [{ method: "preset.recall", params: { slot: a.slot } }];
    case "eq_reset":
      return [{ method: "eq.reset", params: a.scope === "all" ? { all: true } : { ch: before.selected_ch } }];
    default:
      return [];
  }
}

export interface WriterIo {
  call(method: string, params: object): Promise<unknown>;
  coalesced(method: string, key: string, params: object): Promise<void>;
  flush(key: string): Promise<unknown>;
  /** System file dialogs (feature 003); null = cancelled. Absent in tests that do not need them. */
  pickSave?(): Promise<string | null>;
  pickOpen?(): Promise<string | null>;
}

function errText(e: unknown): string {
  if (e && typeof e === "object" && "message" in e) return String((e as { message: unknown }).message);
  return String(e);
}

/** Text for the dialog line: the engine's own message, plus how many packets went out. */
function fileErrText(e: unknown): string {
  const data = e && typeof e === "object" && "data" in e ? (e as { data?: { message?: unknown; sent_count?: unknown } }).data : undefined;
  const base = typeof data?.message === "string" ? data.message : errText(e);
  return typeof data?.sent_count === "number" ? `${base} (${data.sent_count} packets sent)` : base;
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
    if (a.type === "preset_export" || a.type === "preset_import") return this.files(a, before, after);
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
        if (a.type === "eq_reset") {
          if (a.scope === "all") await this.refresh(false);
          else {
            const ch = before.selected_ch;
            this.dispatch({ type: "channel_loaded", state: (await this.io.call("channel.read", { ch })) as ChannelState });
          }
        } else if (a.type === "noise_gate_get" || a.type === "preset_save") {
          await this.readMaster();
        } else if (a.type === "preset_recall") {
          await this.refresh(true);
        }
      } catch (e) {
        this.onError(errText(e));
      }
    });
    return this.chain;
  }

  private async readMaster(): Promise<MasterState> {
    const master = (await this.io.call("master.read", {})) as MasterState;
    this.dispatch({ type: "master_loaded", master });
    return master;
  }

  /** Re-read everything the dialogs can change (after recall, import, EQ reset of all). */
  private async refresh(withMaster: boolean): Promise<void> {
    const master = withMaster ? ((await this.io.call("master.read", {})) as MasterState) : undefined;
    const all = (await this.io.call("channel.read_all", {})) as { channels: ChannelState[] };
    this.dispatch({ type: "refreshed", ...(master ? { master } : {}), channels: all.channels });
  }

  /** Export / import: system file dialog first, then the engine call; results go to the dialog. */
  private files(a: Action, before: MixerState, after: MixerState): Promise<void> {
    if (before === after) return this.chain;
    const exporting = a.type === "preset_export";
    this.chain = this.chain.then(async () => {
      try {
        const path = await (exporting ? this.io.pickSave?.() : this.io.pickOpen?.());
        if (!path) {
          this.dispatch({ type: "dialog_update", patch: { busy: false } });
          return;
        }
        if (exporting) {
          const r = (await this.io.call("preset.export", { path })) as { bytes: number };
          this.dispatch({ type: "dialog_update", patch: { message: `Exported ${r.bytes} bytes`, busy: false } });
        } else {
          const r = (await this.io.call("preset.import", { path })) as { packet_count: number };
          await this.refresh(true);
          this.dispatch({ type: "dialog_update", patch: { message: `Imported ${r.packet_count} packets`, busy: false } });
        }
      } catch (e) {
        this.dispatch({ type: "dialog_update", patch: { message: fileErrText(e), busy: false } });
      }
    });
    return this.chain;
  }

  idle(): Promise<void> {
    return this.chain;
  }
}
