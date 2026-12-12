import { describe, expect, it, vi } from "vitest";
import { Connection } from "../src/connection";
import { Store } from "../src/store";
import { makeChannel } from "./helpers";

function setup(opts: { failConnect?: () => boolean } = {}) {
  vi.useFakeTimers();
  const calls: string[] = [];
  const store = new Store();
  let drops = 0;
  const call = vi.fn(async (method: string, params: Record<string, unknown>) => {
    calls.push(method);
    if (method === "device.connect") {
      if (opts.failConnect?.()) throw { code: -32002, message: "DEVICE_NOT_FOUND" };
      return { state: "connected", transport: String(params.transport), firmware: "FW1", device_count: 2 };
    }
    if (method === "master.read") return { volume_db: -4 };
    if (method === "channel.read_all") return { channels: Array.from({ length: 10 }, (_, i) => makeChannel(i + 1)) };
    return {};
  });
  const conn = new Connection({
    call, drop: async () => { drops++; }, dispatch: store.dispatch, getState: () => store.state,
    transport: () => "fake", retryMs: 2000,
  });
  return { calls, store, conn, call, drops: () => drops };
}

describe("connection manager (research C7)", () => {
  it("connects by itself, subscribes, reads master and all channels", async () => {
    const { conn, calls, store } = setup();
    await conn.attempt();
    expect(calls).toEqual(["device.connect", "events.subscribe", "master.read", "channel.read_all"]);
    expect(store.state.connection).toBe("connected");
    expect(store.state.firmware).toBe("FW1");
    expect(store.state.master.volume_db).toBe(-4);
    expect(store.state.channels[9].ch).toBe(10);
    vi.useRealTimers();
  });
  it("sends the chosen device index and the configured transport", async () => {
    const { conn, store, call } = setup();
    store.dispatch({ type: "set_device", index: 1 });
    await conn.attempt();
    expect(call).toHaveBeenCalledWith("device.connect", { transport: "fake", device_index: 1 });
    vi.useRealTimers();
  });
  it("retries every 2 s while the device is missing", async () => {
    let n = 0;
    const { conn, calls, store } = setup({ failConnect: () => ++n < 3 });
    await conn.attempt();
    expect(store.state.connection).toBe("disconnected");
    await vi.advanceTimersByTimeAsync(1999);
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(2000);
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  it("a lost connection drops pending writes and retries", async () => {
    const { conn, store, calls, drops } = setup();
    await conn.attempt();
    calls.length = 0;
    await conn.onEvent({ kind: "connection", state: "disconnected", transport: "fake", reason: "timeouts" });
    expect(store.state.connection).toBe("disconnected");
    expect(drops()).toBe(1);
    await vi.advanceTimersByTimeAsync(2000);
    expect(calls[0]).toBe("device.connect");
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  it("user disconnect: no retry until the user clicks again", async () => {
    const { conn, store, calls } = setup();
    await conn.attempt();
    await conn.userToggle();
    expect(calls).toContain("device.disconnect");
    expect(store.state).toMatchObject({ connection: "disconnected", user_disconnected: true });
    calls.length = 0;
    await vi.advanceTimersByTimeAsync(6000);
    expect(calls).toEqual([]);
    await conn.userToggle();
    expect(calls[0]).toBe("device.connect");
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  it("knob events feed the store; engine restart reconnects", async () => {
    const { conn, store, calls } = setup();
    await conn.attempt();
    await conn.onEvent({ kind: "knob", knob: { volume_db: -9, knob_step: 10, source_name: "low_level" } });
    expect(store.state.master).toMatchObject({ volume_db: -9, low_source: "low_level" });
    await conn.onEvent({ kind: "engine_exited", restarting: true });
    expect(store.state.connection).toBe("disconnected");
    calls.length = 0;
    await conn.onEvent({ kind: "restarted" });
    expect(calls[0]).toBe("device.connect");
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  it("hello with a wrong API version stops with a status text", async () => {
    const { conn, store, calls } = setup();
    await conn.onEvent({ kind: "hello", hello: { api_version: 2, engine_version: "x", platform: "linux" } });
    expect(store.state.status_text).toContain("engine API mismatch");
    await conn.attempt();
    expect(calls).toEqual([]);
    vi.useRealTimers();
  });
  it("subscribes to knob, connection and progress events", async () => {
    const { conn, call } = setup();
    await conn.attempt();
    expect(call).toHaveBeenCalledWith("events.subscribe", { topics: ["knob", "connection", "progress"] });
    vi.useRealTimers();
  });
  it("stores the engine version from hello and forwards progress events", async () => {
    const { conn, store } = setup();
    await conn.onEvent({ kind: "hello", hello: { api_version: 1, engine_version: "9.9", platform: "linux" } });
    expect(store.state.engine_version).toBe("9.9");
    store.dispatch({ type: "connection", state: "connected" });
    store.dispatch({ type: "open_dialog", kind: "load" });
    await conn.onEvent({ kind: "other", method: "event.progress", params: { op: "preset.import", done: 10, total: 358 } });
    expect(store.state.dialog).toMatchObject({ kind: "load", message: "10 / 358" });
    vi.useRealTimers();
  });
});
