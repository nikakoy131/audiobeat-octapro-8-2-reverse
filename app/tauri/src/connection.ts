// Connection manager (research.md C7, feature 007 R5/R6): auto-connect, retry with a per-transport
// backoff unless the user disconnected, progressive read after every connect (master, then the ten
// channels with bulk priority, each shown on arrival), replay of waiting writes after the reads.
import { CODE, errorInfo, isFinal, statusFor } from "./connui";
import type { ButtonAction, StartPolicy } from "./connui";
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
  /** transport name to use for a USB connection list / connect (`usb`, `hid`, `fake`) */
  usbKind?: () => string;
  now?: () => number;
  retryMs?: number;
}

export interface ConnectTarget {
  transport: string;
  address?: string;
  device_index?: number;
}

/** Raised inside `open` when the user stopped while `device.connect` was in flight. */
class Stopped extends Error {}

/** Short UI text of an engine error (contracts/connection-ux.md section 3); never raw text. */
export function statusText(e: unknown): string {
  const i = errorInfo(e);
  return statusFor(i.code, i.reason);
}

export class Connection {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private busy = false;
  private blocked = false; // engine API mismatch
  private attempts = 0; // consecutive failed or lost attempts since the last success
  private readTags = new Set<string>();
  private readGen = 0;
  private override: ConnectTarget | null = null;
  private afterLoss = false; // the first retry of a lost link goes out at once (FR-029)
  private maxAttempts: number | null = null; // start-up limit; null = keep trying
  private cancelPending = false; // stop() while a connect is in flight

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
  private async open(target?: ConnectTarget, quiet = false): Promise<void> {
    const s = this.d.getState();
    const t = target ?? this.override ?? { transport: this.d.transport() };
    this.cancelPending = false;
    this.d.dispatch({ type: "transport", name: t.transport });
    this.d.dispatch({ type: "conn_quiet", quiet });
    if (!quiet) this.d.dispatch({ type: "connection", state: "connecting" });
    const params: Record<string, unknown> = { transport: t.transport, device_index: t.device_index ?? s.device_index };
    const address = t.address ?? (isBluetooth(t.transport) ? s.ble_device?.address : undefined);
    if (address) params.address = address;
    const r = (await this.d.call("device.connect", params)) as {
      firmware: string | null; device_count: number | null;
    };
    if (this.cancelPending) {
      // the user stopped while this was in flight: undo it, stay idle
      this.cancelPending = false;
      await this.d.call("device.disconnect", {}).catch(() => undefined);
      this.d.dispatch({ type: "conn_quiet", quiet: false });
      this.d.dispatch({ type: "connection", state: "disconnected" });
      throw new Stopped();
    }
    this.d.dispatch({ type: "connection", state: "connected", firmware: r.firmware, device_count: r.device_count ?? 1 });
    if (!isBluetooth(t.transport)) this.d.dispatch({ type: "usb_devices", count: r.device_count ?? 1, missing: false });
    this.d.dispatch({ type: "link_seen", at: this.now() });
    this.d.dispatch({ type: "status", text: "" });
    await this.d.call("events.subscribe", { topics: ["knob", "connection", "progress", "link"] });
    await this.readAll();
  }

  /** Record a failed connect or scan: error state, log line and the short status text. */
  private fail(e: unknown, kind: string): ReturnType<typeof errorInfo> {
    const i = errorInfo(e);
    this.d.dispatch({ type: "conn_error", error: { code: i.code, name: i.name, reason: i.reason, detail: i.detail, at: this.now() } });
    this.d.dispatch({ type: "conn_log", line: { at: this.now(), kind, name: i.name, detail: i.detail } });
    if (i.code === CODE.DEVICE_NOT_FOUND && !isBluetooth(kind)) this.d.dispatch({ type: "usb_devices", count: 0, missing: false });
    if (i.code === CODE.USB_LIBRARY_MISSING) this.d.dispatch({ type: "usb_devices", count: null, missing: true });
    const text = statusFor(i.code, i.reason);
    if (text) this.d.dispatch({ type: "status", text });
    return i;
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

  /** Apply a start-up policy (contracts/connection-ux.md section 5) and connect when it says so. */
  async start(p: StartPolicy): Promise<void> {
    this.maxAttempts = p.maxAttempts;
    if (p.auto) await this.attempt();
  }

  /** Bluetooth selected but no saved amp: the top button should open the scan view instead. */
  needsScan(): boolean {
    const s = this.d.getState();
    return isBluetooth(this.activeTransport()) && !(this.override?.address ?? s.ble_device?.address);
  }

  async attempt(): Promise<void> {
    const s = this.d.getState();
    if (this.busy || this.blocked || s.connection !== "disconnected" || s.user_disconnected) return;
    this.busy = true;
    this.cancelTimer();
    const kind = this.activeTransport();
    // an earlier "no amp" over USB keeps the search quiet: the button stays `Connect`
    const quiet = !isBluetooth(kind) && s.conn_error?.code === CODE.DEVICE_NOT_FOUND;
    try {
      await this.open(undefined, quiet);
      // the link dropped while the reads were running and nothing rejected: try again
      const after = this.d.getState();
      if (after.connection === "disconnected" && !after.user_disconnected) this.schedule();
    } catch (e) {
      if (e instanceof Stopped) return;
      this.d.dispatch({ type: "conn_quiet", quiet: false });
      this.d.dispatch({ type: "connection", state: "disconnected" });
      if (this.d.getState().user_disconnected) return;
      const i = this.fail(e, kind);
      const failed = this.attempts + 1;
      if (isFinal(i.code) || (this.maxAttempts !== null && failed >= this.maxAttempts)) {
        this.attempts = 0;
        this.d.dispatch({ type: "reconnecting", attempt: null });
      } else {
        this.schedule();
      }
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
      this.maxAttempts = 0;
      if (target.device_index !== undefined) this.d.dispatch({ type: "set_device", index: target.device_index });
      this.d.dispatch({ type: "reconnecting", attempt: null });
      await this.open(target);
    } catch (e) {
      this.d.dispatch({ type: "conn_quiet", quiet: false });
      this.d.dispatch({ type: "connection", state: "disconnected" });
      if (!(e instanceof Stopped)) this.fail(e, target.transport);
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
    this.d.dispatch({ type: "status", text: "Disconnected" });
    await this.d.dropUser();
  }

  /** The top button's `stop`: no more retries; an in-flight connect is undone when it answers. */
  async stop(): Promise<void> {
    this.cancelTimer();
    if (this.busy) this.cancelPending = true;
    await this.cancelReads();
    this.attempts = 0;
    this.d.dispatch({ type: "conn_quiet", quiet: false });
    this.d.dispatch({ type: "reconnecting", attempt: null });
    this.d.dispatch({ type: "user_disconnect" });
    this.d.dispatch({ type: "status", text: "Stopped" });
  }

  /** What the top button's click does (`connectButton(s).action`). */
  async userAction(action: ButtonAction): Promise<void> {
    if (action === "disconnect") await this.userDisconnect();
    else if (action === "stop") await this.stop();
    else if (action === "connect") {
      const s = this.d.getState();
      if (s.connection === "connected") return;
      this.d.dispatch({ type: "user_connect" });
      if (this.needsScan()) return;
      this.attempts = 0;
      this.afterLoss = false;
      this.maxAttempts = isBluetooth(this.activeTransport()) ? 3 : null;
      await this.attempt();
    }
  }

  async userToggle(): Promise<void> {
    const s = this.d.getState();
    if (s.connection === "connected") await this.userAction("disconnect");
    else if (s.connection === "disconnected") await this.userAction("connect");
  }

  /** Ask the engine how many USB amplifiers are plugged in (never connects). */
  async refreshUsb(): Promise<void> {
    try {
      const r = (await this.d.call("device.list", { transport: this.d.usbKind?.() ?? "usb" })) as { count?: number };
      this.d.dispatch({ type: "usb_devices", count: typeof r.count === "number" ? r.count : null, missing: false });
    } catch (e) {
      const code = errorInfo(e).code;
      this.d.dispatch({ type: "usb_devices", count: null, missing: code === CODE.USB_LIBRARY_MISSING });
    }
  }

  private async lost(): Promise<void> {
    await this.cancelReads();
    this.d.dispatch({ type: "connection", state: "disconnected" });
    if (this.d.getState().user_disconnected) return;
    this.maxAttempts = null; // a lost link retries without limit (FR-029)
    if (!this.timer && !this.busy) {
      this.attempts = 0;
      this.afterLoss = true;
    }
    this.schedule();
  }

  private engineLog(name: string, detail: string): void {
    this.d.dispatch({ type: "conn_log", line: { at: this.now(), kind: "engine", name, detail } });
    this.d.dispatch({ type: "status", text: "Engine error" });
  }

  async onEvent(e: EngineEvent): Promise<void> {
    switch (e.kind) {
      case "hello":
        this.d.dispatch({ type: "engine_info", engine_version: e.hello.engine_version });
        this.d.dispatch({ type: "platform", name: e.hello.platform ?? null });
        if (e.hello.api_version !== 2) {
          this.blocked = true;
          this.d.dispatch({ type: "conn_blocked", blocked: true });
          this.d.dispatch({ type: "status", text: "Engine mismatch" });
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
        if (!e.restarting) this.d.dispatch({ type: "status", text: "Engine stopped" });
        await this.lost();
        break;
      case "restarted":
        this.cancelTimer();
        this.attempts = 0;
        await this.attempt();
        break;
      case "fatal":
        this.engineLog("fatal", e.message);
        break;
      case "log":
        if (e.level === "error") this.engineLog("error", e.message);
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
