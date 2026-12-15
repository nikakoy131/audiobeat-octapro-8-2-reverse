// Maps store actions to engine calls (data-model.md "Actions"): pure `plan` + a sequential `Writer`.
import { isLinked } from "./store";
import type { Action } from "./store";
import { routeName } from "./route";
import { isBluetooth } from "./link";
import type { ChannelState, ChannelView, MasterState, MixerState } from "./types";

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
      return [{ method: "channel.set_mute", params: { ch: a.ch, on: chOf(after, a.ch).muted }, key: `mute:${a.ch}` }];
    case "toggle_solo":
      return [{ method: "channel.solo", params: { ch: a.ch, on: after.solo === a.ch }, key: "solo" }];
    case "toggle_phase":
      return [{ method: "channel.set_phase", params: { ch: a.ch, inverted: chOf(after, a.ch).phase_inverted }, key: `phase:${a.ch}` }];
    case "set_speaker":
      return [{ method: "channel.set_speaker_type", params: { ch: a.ch, type: a.speaker }, key: `spk:${a.ch}` }];
    case "set_master":
      return [{ method: "master.set_volume", params: { db: after.master.volume_db }, key: "master" }];
    case "toggle_master_mute":
      return [{ method: "master.set_mute", params: { on: after.master.muted }, key: "master_mute" }];
    case "set_band": {
      const b = chOf(after, a.ch).eq[a.band - 1];
      return [{ method: "eq.set_band", params: { ch: a.ch, band: a.band, freq_hz: b.freq_hz, gain_db: b.gain_db, q: b.q }, key: `eq:${a.ch}:${a.band}` }];
    }
    case "toggle_pass":
      return [{ method: "eq.set_bypass", params: { ch: a.ch, on: chOf(after, a.ch).eq_bypass }, key: `pass:${a.ch}` }];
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
      return [{ method: "source.set_low", params: { source: a.source }, key: "src_low" }];
    case "set_high_source":
      return [{ method: "source.set_high", params: { source: a.source }, key: "src_high" }];
    case "set_delay":
      return [{ method: "channel.set_delay", params: { ch: a.ch, ms: chOf(after, a.ch).delay_ms }, key: `delay:${a.ch}` }];
    case "set_delay_unit":
      return [{ method: "delay.set_unit", params: { unit: after.delay_unit }, key: "delay_unit" }];
    case "toggle_link": {
      const sel = before.selected_ch;
      const ticked = a.ch !== sel && after.groups.some((g) => g.includes(sel) && g.includes(a.ch));
      const out: WritePlan[] = [];
      // the EQ-pass state is copied only to a newly ticked channel that differs
      if (ticked && chOf(before, a.ch).eq_bypass !== chOf(before, sel).eq_bypass) {
        out.push({ method: "eq.set_bypass", params: { ch: a.ch, on: chOf(before, sel).eq_bypass }, key: `pass:${a.ch}` });
      }
      out.push({ method: "link.set", params: { groups: after.groups, leaders: after.leaders }, key: "link" });
      return out;
    }
    case "set_route": {
      const name = routeName(a.col, after.master.low_source);
      const level = name ? after.channels[a.ch - 1].routing?.levels[name] : undefined;
      return name && level != null ? [{ method: "routing.set", params: { ch: a.ch, changes: { [name]: level } }, key: `route:${a.ch}:${name}` }] : [];
    }
    case "set_sensitivity":
      return [{ method: "sensitivity.set", params: { level: after.session.sensitivity }, key: "sens" }];
    case "noise_gate_get":
      return [{ method: "noise_gate.measure", params: {} }];
    case "noise_gate_set":
      return [{ method: "noise_gate.set_threshold", params: { db: after.master.noise_gate_db }, key: "gate_db" }];
    case "toggle_gate":
      return [{ method: "noise_gate.set_enabled", params: { on: after.session.gate_on }, key: "gate_on" }];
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
  /** Re-read master (optional) and all channels progressively (after recall / import). */
  reload?(withMaster: boolean): Promise<void>;
  coalesced(method: string, key: string, params: object): Promise<void>;
  flush(key: string): Promise<unknown>;
  /** System file dialogs (feature 003); null = cancelled. Absent in tests that do not need them. */
  pickSave?(): Promise<string | null>;
  pickOpen?(): Promise<string | null>;
}

function errText(e: unknown): string {
  const raw = e && typeof e === "object" && "message" in e ? String((e as { message: unknown }).message) : String(e);
  return raw.includes("NOT_CONNECTED") ? "Link lost" : raw;
}

/** Text for the dialog line: the engine's own message, plus how many packets went out. */
function fileErrText(e: unknown): string {
  const data = e && typeof e === "object" && "data" in e ? (e as { data?: { message?: unknown; sent_count?: unknown } }).data : undefined;
  const base = typeof data?.message === "string" ? data.message : errText(e);
  return typeof data?.sent_count === "number" ? `${base} (${data.sent_count} packets sent)` : base;
}


// ---- keys, labels and verify (feature 007) -------------------------------------------------------

/** Channel number of a write key (`gain:2`, `eq:1:12`, `route:3:LL-1`, ...), `"master"` or null. */
export function scopeOf(key: string): number | "master" | null {
  const [kind, ch] = key.split(":");
  if (["gain", "eq", "hpf", "lpf", "delay", "mute", "phase", "spk", "pass", "route"].includes(kind)) {
    const n = Number(ch);
    return Number.isInteger(n) ? n : null;
  }
  return kind === "master" ? "master" : null;
}

/** Human name of a key for the status line (`CH2 gain`, `master volume`). */
export function keyLabel(key: string): string {
  const [kind, a, b] = key.split(":");
  switch (kind) {
    case "gain": return `CH${a} gain`;
    case "eq": return `CH${a} EQ band ${b}`;
    case "hpf": return `CH${a} high-pass`;
    case "lpf": return `CH${a} low-pass`;
    case "delay": return `CH${a} delay`;
    case "mute": return `CH${a} mute`;
    case "phase": return `CH${a} phase`;
    case "spk": return `CH${a} speaker type`;
    case "pass": return `CH${a} EQ pass`;
    case "route": return `CH${a} route ${b}`;
    case "master": return "master volume";
    case "master_mute": return "master mute";
    case "src_low": case "src_high": return "input source";
    case "delay_unit": return "delay unit";
    case "link": return "channel link";
    case "solo": return "solo";
    case "gains": return "linked gains";
    case "sens": return "input sensitivity";
    case "gate_db": case "gate_on": return "noise gate";
    default: return key;
  }
}

/** `timeout`, `no connection`, `out of range`, `error` from the engine's error text. */
export function reasonText(error: string | null | undefined): string {
  const e = (error ?? "").toUpperCase();
  if (e.includes("TIMEOUT")) return "timeout";
  if (e.includes("NOT_CONNECTED") || e.includes("NO CONNECTION") || e.includes("ENGINE")) return "no connection";
  if (e.includes("OUT_OF_RANGE")) return "out of range";
  return "error";
}

/** The channel fields a verify read compares, with the write key of each and its display tolerance. */
function channelFields(ch: number, amp: ChannelState, shown: ChannelView): Array<{ key: string; differs: boolean; label: string; patch: Partial<ChannelView>; text: string }> {
  const near = (a: number, b: number, tol: number): boolean => Math.abs(a - b) <= tol;
  const rel = (a: number, b: number): boolean => Math.abs(a - b) <= Math.max(0.5, Math.abs(b) * 0.01);
  const out: Array<{ key: string; differs: boolean; label: string; patch: Partial<ChannelView>; text: string }> = [];
  out.push({ key: `gain:${ch}`, differs: !near(amp.gain_db, shown.gain_db, 0.05), label: `CH${ch} gain`, patch: { gain_db: amp.gain_db }, text: `${amp.gain_db.toFixed(1)} dB` });
  out.push({ key: `delay:${ch}`, differs: !near(amp.delay_ms, shown.delay_ms, 0.011), label: `CH${ch} delay`, patch: { delay_ms: amp.delay_ms }, text: `${amp.delay_ms.toFixed(2)} ms` });
  out.push({ key: `mute:${ch}`, differs: amp.muted !== shown.muted, label: `CH${ch} mute`, patch: { muted: amp.muted }, text: amp.muted ? "on" : "off" });
  out.push({ key: `phase:${ch}`, differs: amp.phase_inverted !== shown.phase_inverted, label: `CH${ch} phase`, patch: { phase_inverted: amp.phase_inverted }, text: amp.phase_inverted ? "inverted" : "normal" });
  out.push({ key: `spk:${ch}`, differs: amp.speaker_type !== shown.speaker_type, label: `CH${ch} speaker type`, patch: { speaker_type: amp.speaker_type }, text: String(amp.speaker_type) });
  if (amp.eq_bypass !== null) {
    out.push({ key: `pass:${ch}`, differs: amp.eq_bypass !== shown.eq_bypass, label: `CH${ch} EQ pass`, patch: { eq_bypass: amp.eq_bypass }, text: amp.eq_bypass ? "on" : "off" });
  }
  for (const k of ["hpf", "lpf"] as const) {
    const d = !rel(amp[k].freq_hz, shown[k].freq_hz) || amp[k].slope_db_oct !== shown[k].slope_db_oct || amp[k].type !== shown[k].type;
    out.push({ key: `${k}:${ch}`, differs: d, label: `CH${ch} ${k === "hpf" ? "high-pass" : "low-pass"}`, patch: { [k]: amp[k] }, text: `${Math.round(amp[k].freq_hz)} Hz` });
  }
  amp.eq.forEach((b, i) => {
    const sh = shown.eq[i];
    if (!sh) return;
    const d = !near(b.gain_db, sh.gain_db, 0.05) || !near(b.q, sh.q, 0.05) || !rel(b.freq_hz, sh.freq_hz);
    const eq = shown.eq.map((x, j) => (j === i ? b : x));
    out.push({ key: `eq:${ch}:${b.band}`, differs: d, label: `CH${ch} EQ band ${b.band}`, patch: { eq }, text: `${b.gain_db.toFixed(1)} dB` });
  });
  return out;
}

export interface WriterEnv {
  getState: () => MixerState;
  verifyDelayMs?: number;
}

const VERIFY_DELAY_MS = 1000;
const FAILED_SHOWN_MS = 2000;

export class Writer {
  private chain: Promise<void> = Promise.resolve();
  /** Latest user action per key, replayed over freshly read values while the key is unapplied. */
  private readonly edits = new Map<string, Action>();
  private readonly version = new Map<string, number>();
  private readonly verifyTimers = new Map<number | "master", ReturnType<typeof setTimeout>>();
  private dropped = 0;
  private droppedTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private readonly io: WriterIo,
    private readonly dispatch: (a: Action) => void,
    private readonly onError: (msg: string) => void,
    private readonly env?: WriterEnv,
  ) {}

  /** Reaction to engine write-state events and to freshly read values. */
  private observe(a: Action, after: MixerState): void {
    switch (a.type) {
      case "write_state": return this.onWriteState(a.key, a.state, a.error ?? null, after);
      case "channel_loaded": case "loaded": case "refreshed": case "master_loaded": return this.reapply(a, after);
      default: return;
    }
  }

  private onWriteState(key: string, state: string, error: string | null, after: MixerState): void {
    if (state === "applied") {
      this.edits.delete(key);
      this.scheduleVerify(key, after);
    } else if (state === "failed") {
      this.edits.delete(key);
      this.dispatch({ type: "status", text: `Not applied: ${keyLabel(key)} (${reasonText(error)})` });
      setTimeout(() => this.dispatch({ type: "write_clear", key }), FAILED_SHOWN_MS);
      void this.rollback(key);
    } else if (state === "dropped") {
      this.edits.delete(key);
      this.dropped += 1;
      this.droppedTimer ??= setTimeout(() => {
        const n = this.dropped;
        this.dropped = 0;
        this.droppedTimer = null;
        this.dispatch({ type: "status", text: `${n} ${n === 1 ? "change" : "changes"} discarded (link was down for more than 60 s)` });
      }, 50);
    }
  }

  /** One read of the affected channel (or master) puts the amp's truth on screen. */
  private async rollback(key: string): Promise<void> {
    const scope = scopeOf(key);
    try {
      if (typeof scope === "number") {
        this.dispatch({ type: "channel_loaded", state: (await this.io.call("channel.read", { ch: scope })) as ChannelState });
      } else {
        await this.readMaster();
      }
    } catch (e) {
      this.onError(errText(e));
    }
  }

  /** Waiting / pending edits stay visible on top of values read after a reconnect (FR-014). */
  private reapply(a: Action, after: MixerState): void {
    const actions: Action[] = [];
    for (const [key, edit] of this.edits) {
      if (!(key in after.pending)) continue;
      const scope = scopeOf(key);
      const touched = a.type === "channel_loaded" ? scope === a.state.ch
        : a.type === "master_loaded" ? scope === "master" || scope === null : true;
      if (touched) actions.push(edit);
    }
    if (actions.length) this.dispatch({ type: "reapply", actions });
  }

  // ---- BLE verify by read-back (FR-018a) ----

  private scheduleVerify(key: string, after: MixerState): void {
    const scope = scopeOf(key);
    if (scope === null || !this.env || !isBluetooth(after.transport)) return;
    if (Object.keys(after.pending).some((k) => scopeOf(k) === scope)) return; // its own applied comes later
    const old = this.verifyTimers.get(scope);
    if (old) clearTimeout(old);
    this.verifyTimers.set(scope, setTimeout(() => {
      this.verifyTimers.delete(scope);
      void this.verify(scope);
    }, this.env.verifyDelayMs ?? VERIFY_DELAY_MS));
  }

  private keysOfScope(scope: number | "master"): string[] {
    return [...this.version.keys()].filter((k) => scopeOf(k) === scope);
  }

  private async verify(scope: number | "master"): Promise<void> {
    const env = this.env;
    if (!env) return;
    const stillPending = (): boolean => Object.keys(env.getState().pending).some((k) => scopeOf(k) === scope);
    if (stillPending() || env.getState().connection !== "connected") return;
    const seen = new Map(this.keysOfScope(scope).map((k) => [k, this.version.get(k) ?? 0]));
    const unchanged = (k: string): boolean => (this.version.get(k) ?? 0) === (seen.get(k) ?? 0) && !(k in env.getState().pending);
    try {
      if (scope === "master") {
        const m = (await this.io.call("master.read", {})) as MasterState;
        const shown = env.getState().master.volume_db;
        if (unchanged("master") && Math.abs(m.volume_db - shown) > 0.05) {
          this.dispatch({ type: "amp_master", patch: { volume_db: m.volume_db } });
          this.dispatch({ type: "status", text: `Amp shows master volume ${m.volume_db.toFixed(1)} dB` });
        }
        return;
      }
      const amp = (await this.io.call("channel.read", { ch: scope })) as ChannelState;
      const shown = env.getState().channels[scope - 1];
      const bad = channelFields(scope, amp, shown).filter((f) => f.differs && unchanged(f.key));
      if (bad.length === 0) return;
      const patch = Object.assign({}, ...bad.map((f) => f.patch)) as Partial<ChannelView>;
      this.dispatch({ type: "amp_channel", ch: scope, patch });
      this.dispatch({ type: "status", text: `Amp shows ${bad[0].label} ${bad[0].text}` });
    } catch (e) {
      this.onError(errText(e));
    }
  }

  /** Run the writes of one action in order; resolves when they are done (errors are reported). */
  handle(a: Action, before: MixerState, after: MixerState): Promise<void> {
    this.observe(a, after);
    if (a.type === "preset_export" || a.type === "preset_import") return this.files(a, before, after);
    const steps = plan(a, before, after);
    if (steps.length === 0) return this.chain;
    for (const w of steps) {
      if (!w.key) continue;
      this.edits.set(w.key, a);
      this.version.set(w.key, (this.version.get(w.key) ?? 0) + 1);
    }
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
    if (this.io.reload) {
      await this.io.reload(withMaster);
      return;
    }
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
