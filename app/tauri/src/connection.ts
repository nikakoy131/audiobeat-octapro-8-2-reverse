// Connection manager (research.md C7): auto-connect, retry every 2 s unless the user
// disconnected, subscribe + master.read + channel.read_all after every connect.
import type { EngineEvent } from "./engine";
import type { Action } from "./store";
import type { ChannelState, MasterState, MixerState } from "./types";

export interface ConnectionDeps {
  call: (method: string, params: Record<string, unknown>) => Promise<unknown>;
  drop: () => Promise<void>; // forget held coalesced writes
  dispatch: (a: Action) => void;
  getState: () => MixerState;
  transport: () => string;
  retryMs?: number;
}

export class Connection {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private busy = false;
  private blocked = false; // engine API mismatch

  constructor(private readonly d: ConnectionDeps) {}

  private schedule(): void {
    if (this.timer || this.blocked) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.attempt();
    }, this.d.retryMs ?? 2000);
  }

  private cancel(): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  async attempt(): Promise<void> {
    const s = this.d.getState();
    if (this.busy || this.blocked || s.connection !== "disconnected" || s.user_disconnected) return;
    this.busy = true;
    this.cancel();
    this.d.dispatch({ type: "connection", state: "connecting" });
    try {
      const r = (await this.d.call("device.connect", { transport: this.d.transport(), device_index: s.device_index })) as {
        firmware: string | null; device_count: number | null;
      };
      this.d.dispatch({ type: "connection", state: "connected", firmware: r.firmware, device_count: r.device_count ?? 1 });
      this.d.dispatch({ type: "status", text: "" });
      await this.d.call("events.subscribe", { topics: ["knob", "connection", "progress"] });
      const master = (await this.d.call("master.read", {})) as MasterState;
      const all = (await this.d.call("channel.read_all", {})) as { channels: ChannelState[] };
      this.d.dispatch({ type: "loaded", master, channels: all.channels });
    } catch (e) {
      const msg = e && typeof e === "object" && "message" in e ? String((e as { message: unknown }).message) : String(e);
      this.d.dispatch({ type: "connection", state: "disconnected" });
      this.d.dispatch({ type: "status", text: msg });
      await this.d.drop();
      this.schedule();
    } finally {
      this.busy = false;
    }
  }

  async userToggle(): Promise<void> {
    const s = this.d.getState();
    if (s.connection === "connected") {
      this.cancel();
      try {
        await this.d.call("device.disconnect", {});
      } catch {
        /* the engine is gone anyway */
      }
      this.d.dispatch({ type: "user_disconnect" });
      await this.d.drop();
    } else if (s.connection === "disconnected") {
      this.d.dispatch({ type: "user_connect" });
      await this.attempt();
    }
  }

  private async lost(): Promise<void> {
    this.d.dispatch({ type: "connection", state: "disconnected" });
    await this.d.drop();
    if (!this.d.getState().user_disconnected) this.schedule();
  }

  async onEvent(e: EngineEvent): Promise<void> {
    switch (e.kind) {
      case "hello":
        this.d.dispatch({ type: "engine_info", engine_version: e.hello.engine_version });
        if (e.hello.api_version !== 1) {
          this.blocked = true;
          this.d.dispatch({ type: "status", text: `engine API mismatch (${e.hello.api_version})` });
        }
        break;
      case "connection":
        if (e.state === "disconnected" && this.d.getState().connection === "connected") await this.lost();
        break;
      case "knob":
        this.d.dispatch({ type: "knob", volume_db: e.knob.volume_db, source_name: e.knob.source_name });
        break;
      case "engine_exited":
        await this.lost();
        break;
      case "restarted":
        this.cancel();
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
