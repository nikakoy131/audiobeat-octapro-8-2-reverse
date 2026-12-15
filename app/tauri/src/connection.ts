// Connection manager (research.md C7, feature 007 R5/R6): auto-connect, retry with a per-transport
// backoff unless the user disconnected, progressive read after every connect (master, then the ten
// channels with bulk priority, each shown on arrival), replay of waiting writes after the reads.
import { isBluetooth } from "./link";
import type { EngineEvent } from "./engine";
import type { Action } from "./store";
import type { ChannelState, MasterState, MixerState } from "./types";

/**
 * BLE retry delays in seconds; the last one repeats. USB / hid / fake retry every `retryMs`.
 * After a lost link (FR-029) the first attempt is immediate: 0, then these.
 */
export const BLE_BACKOFF_S = [1, 2, 4, 8, 15];

export interface ConnectionDeps {
  /** `tag` registers the request for `cancel` while it is queued. */
  call: (method: string, params: Record<string, unknown>, tag?: string) => Promise<unknown>;
  cancel: (tags: string[]) => Promise<void>;
  resume: () => Promise<void>; // send the waiting writes once
  dropUser: () => Promise<void>; // user disconnect: forget pending and waiting writes
  dispatch: (a: Action) => void;
  getState: () => MixerState;
  transport: () => string;
  now?: () => number;
  retryMs?: number;
}

export interface ConnectTarget {
  transport: string;
  address?: string;
}

/** The status box is 96 px wide (about 16 characters at 11 px). */
export const STATUS_MAX_CHARS = 16;

/** Short UI text of an engine error; the full detail is in the link log (Connection > Copy log). */
export function statusText(e: unknown): string {
  const raw = e && typeof e === "object" && "message" in e ? String((e as { message: unknown }).message) : String(e);
  const code = e && typeof e === "object" ? (e as { code?: unknown }).code : undefined;
  if (code === -32001 || raw.includes("NOT_CONNECTED")) return "Link lost";
  if (code === -32002 || raw.includes("DEVICE_NOT_FOUND")) return "No amp found";
  if (code === -32003 || raw.includes("TIMEOUT")) return "No reply";
  if (code === -32014 || raw.includes("USB_LIBRARY_MISSING")) return "No USB library";
  if (/^[A-Z0-9_]+$/.test(raw.trim())) return "Connection error";
  const text = raw.trim();
  return text.length <= STATUS_MAX_CHARS ? text : `${text.slice(0, STATUS_MAX_CHARS - 1)}\u2026`;
}

const errMsg = statusText;

export class Connection {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private busy = false;
  private blocked = false; // engine API mismatch
  private attempts = 0; // consecutive failed or lost attempts since the last success
  private readTags = new Set<string>();
  private readGen = 0;
  private override: ConnectTarget | null = null;
  private afterLoss = false; // the first retry of a lost link goes out at once (FR-029)

  constructor(private readonly d: ConnectionDeps) {}

  private now(): number {
    return (this.d.now ?? Date.now)();
  }

  private activeTransport(): string {
    return this.override?.transport ?? this.d.transport();
  }

  /** Retry delay before attempt number `n` (1-based) on `transport`. */
  backoffMs(transport: string, n: number): number {
    if (this.afterLoss && n === 1) return 0;
    const k = this.afterLoss ? n - 1 : n;
    if (!isBluetooth(transport)) return this.d.retryMs ?? 2000;
    return BLE_BACKOFF_S[Math.min(k, BLE_BACKOFF_S.length) - 1] * 1000;
  }

  private schedule(): void {
    if (this.timer || this.blocked) return;
    this.attempts += 1;
    this.d.dispatch({ type: "reconnecting", attempt: this.attempts });
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.attempt();
    }, this.backoffMs(this.activeTransport(), this.attempts));
  }

  private cancelTimer(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  private async cancelReads(): Promise<void> {
    this.readGen += 1;
    const tags = [...this.readTags];
    this.readTags.clear();
    if (tags.length) await this.d.cancel(tags).catch(() => undefined);
  }

  /** Connect and read; throws on failure. `target` overrides the configured transport/device. */
  private async open(target?: ConnectTarget): Promise<void> {
    const s = this.d.getState();
    const t = target ?? this.override ?? { transport: this.d.transport() };
    this.d.dispatch({ type: "transport", name: t.transport });
    this.d.dispatch({ type: "connection", state: "connecting" });
    const params: Record<string, unknown> = { transport: t.transport, device_index: s.device_index };
    if (t.address) params.address = t.address;
    const r = (await this.d.call("device.connect", params)) as {
      firmware: string | null; device_count: number | null;
    };
    this.d.dispatch({ type: "connection", state: "connected", firmware: r.firmware, device_count: r.device_count ?? 1 });
    this.d.dispatch({ type: "link_seen", at: this.now() });
    this.d.dispatch({ type: "status", text: "" });
    await this.d.call("events.subscribe", { topics: ["knob", "connection", "progress", "link"] });
    await this.readAll();
  }

  /** Master, then channels 1..10 (bulk, queued at once, each shown on arrival). */
  private async readAll(): Promise<void> {
    const gen = ++this.readGen;
    this.d.dispatch({ type: "load_begin" });
    const master = (await this.d.call("master.read", {})) as MasterState;
    this.d.dispatch({ type: "master_loaded", master });
    let done = 0;
    const status = (): void => this.d.dispatch({ type: "status", text: done < 10 ? `Reading ${done}/10` : "" });
    status();
    const reads = Array.from({ length: 10 }, (_, i) => {
      const tag = `read:${i + 1}`;
      this.readTags.add(tag);
      return this.d.call("channel.read", { ch: i + 1, priority: "bulk" }, tag).then((state) => {
        this.readTags.delete(tag);
        if (gen !== this.readGen) return;
        this.d.dispatch({ type: "channel_loaded", state: state as ChannelState });
        done += 1;
        status();
      });
    });
    try {
      await Promise.all(reads);
    } catch (e) {
      await this.cancelReads();
      throw e;
    }
    if (gen === this.readGen) {
      this.attempts = 0;
      this.afterLoss = false;
      this.d.dispatch({ type: "reconnecting", attempt: null });
      await this.d.resume();
    }
  }

  /** Read a channel the user selected before its bulk read arrived (normal priority). */
  async ensureLoaded(ch: number): Promise<void> {
    const s = this.d.getState();
    if (s.connection !== "connected" || s.loaded[ch - 1] || this.readTags.has(`sel:${ch}`)) return;
    const tag = `sel:${ch}`;
    this.readTags.add(tag);
    try {
      const state = (await this.d.call("channel.read", { ch }, tag)) as ChannelState;
      this.d.dispatch({ type: "channel_loaded", state });
    } catch {
      /* lost or cancelled: the reconnect reads it again */
    } finally {
      this.readTags.delete(tag);
    }
  }

  /** Re-read after recall / import: the same progressive path. */
  async reload(withMaster: boolean): Promise<void> {
    if (withMaster) {
      await this.readAll();
      return;
    }
    const gen = ++this.readGen;
    this.d.dispatch({ type: "load_begin" });
    await Promise.all(Array.from({ length: 10 }, (_, i) =>
      this.d.call("channel.read", { ch: i + 1, priority: "bulk" }, `read:${i + 1}`).then((state) => {
        if (gen === this.readGen) this.d.dispatch({ type: "channel_loaded", state: state as ChannelState });
      })));
  }

  async attempt(): Promise<void> {
    const s = this.d.getState();
    if (this.busy || this.blocked || s.connection !== "disconnected" || s.user_disconnected) return;
    this.busy = true;
    this.cancelTimer();
    try {
      await this.open();
      // the link dropped while the reads were running and nothing rejected: try again
      const after = this.d.getState();
      if (after.connection === "disconnected" && !after.user_disconnected) this.schedule();
    } catch (e) {
      this.d.dispatch({ type: "connection", state: "disconnected" });
      this.d.dispatch({ type: "status", text: errMsg(e) });
      this.schedule();
    } finally {
      this.busy = false;
    }
  }

  /** The dialog's Connect: no automatic retry, errors go back to the caller. */
  async connectTo(target: ConnectTarget): Promise<void> {
    if (this.busy) throw { code: -32008, message: "BUSY" };
    this.busy = true;
    this.cancelTimer();
    try {
      if (this.d.getState().connection === "connected") await this.d.call("device.disconnect", {}).catch(() => undefined);
      await this.cancelReads();
      this.d.dispatch({ type: "user_connect" });
      this.override = target;
      this.attempts = 0;
      this.afterLoss = false;
      this.d.dispatch({ type: "reconnecting", attempt: null });
      await this.open(target);
    } catch (e) {
      this.d.dispatch({ type: "connection", state: "disconnected" });
      throw e;
    } finally {
      this.busy = false;
    }
  }

  /** The dialog's Disconnect (and the top button while connected). */
  async userDisconnect(): Promise<void> {
    this.cancelTimer();
    await this.cancelReads();
    try {
      await this.d.call("device.disconnect", {});
    } catch {
      /* the engine is gone anyway */
    }
    this.d.dispatch({ type: "reconnecting", attempt: null });
    this.d.dispatch({ type: "user_disconnect" });
    await this.d.dropUser();
  }

  async userToggle(): Promise<void> {
    const s = this.d.getState();
    if (s.connection === "connected") {
      await this.userDisconnect();
    } else if (s.connection === "disconnected") {
      this.d.dispatch({ type: "user_connect" });
      this.attempts = 0;
      this.afterLoss = false;
      await this.attempt();
    }
  }

  private async lost(): Promise<void> {
    await this.cancelReads();
    this.d.dispatch({ type: "connection", state: "disconnected" });
    if (this.d.getState().user_disconnected) return;
    if (!this.timer && !this.busy) {
      this.attempts = 0;
      this.afterLoss = true;
    }
    this.schedule();
  }

  async onEvent(e: EngineEvent): Promise<void> {
    switch (e.kind) {
      case "hello":
        this.d.dispatch({ type: "engine_info", engine_version: e.hello.engine_version });
        if (e.hello.api_version !== 2) {
          this.blocked = true;
          this.d.dispatch({ type: "status", text: `engine API mismatch (${e.hello.api_version})` });
        }
        break;
      case "connection":
        if (e.state === "disconnected" && this.d.getState().connection === "connected") await this.lost();
        break;
      case "link":
        this.d.dispatch({ type: "link", stats: e.link, at: this.now() });
        break;
      case "write_state":
        this.d.dispatch({ type: "write_state", key: e.key, state: e.state, pending_count: e.pending_count, error: e.error });
        break;
      case "knob":
        this.d.dispatch({ type: "knob", volume_db: e.knob.volume_db, source_name: e.knob.source_name });
        break;
      case "engine_exited":
        await this.lost();
        break;
      case "restarted":
        this.cancelTimer();
        this.attempts = 0;
        await this.attempt();
        break;
      case "fatal":
        this.d.dispatch({ type: "status", text: e.message });
        break;
      case "log":
        if (e.level === "error") this.d.dispatch({ type: "status", text: e.message });
        break;
      case "other":
        if (e.method === "event.progress") {
          const p = e.params as { done?: number; total?: number };
          if (typeof p.done === "number" && typeof p.total === "number") {
            this.d.dispatch({ type: "progress", done: p.done, total: p.total });
          }
        }
        break;
      default:
        break;
    }
  }
}
