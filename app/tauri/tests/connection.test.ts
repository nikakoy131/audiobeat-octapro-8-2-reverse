import { describe, expect, it, vi } from "vitest";
import { BLE_BACKOFF_S, Connection, statusText } from "../src/connection";
import type { StartPolicy } from "../src/connui";
import { Store } from "../src/store";
import { makeChannel } from "./helpers";

interface SetupOpts {
  failConnect?: () => boolean;
  transport?: string;
  latency?: number;
  /** replaces the whole `device.connect` handler (feature 009 tests) */
  connect?: (params: Record<string, unknown>) => unknown;
  list?: (params: Record<string, unknown>) => unknown;
}

function setup(opts: SetupOpts = {}) {
  vi.useFakeTimers();
  const calls: string[] = [];
  const tagged: string[] = [];
  const log: Array<{ method: string; params: Record<string, unknown> }> = [];
  const store = new Store();
  let dropUser = 0;
  let resumes = 0;
  const cancelled: string[][] = [];
  const call = vi.fn(async (method: string, params: Record<string, unknown>, tag?: string) => {
    calls.push(method);
    log.push({ method, params });
    if (tag) tagged.push(tag);
    if (method === "device.list" && opts.list) return opts.list(params);
    if (method === "device.connect" && opts.connect) return opts.connect(params);
    if (method === "device.connect") {
      if (opts.failConnect?.()) throw { code: -32002, message: "DEVICE_NOT_FOUND" };
      return { state: "connected", transport: String(params.transport), firmware: "FW1", device_count: 2 };
    }
    if (opts.latency && (method === "channel.read" || method === "master.read")) {
      await new Promise((r) => setTimeout(r, opts.latency));
    }
    if (method === "master.read") return { volume_db: -4 };
    if (method === "channel.read") return makeChannel(Number(params.ch));
    return {};
  });
  const conn = new Connection({
    call, cancel: async (t) => { cancelled.push(t); }, resume: async () => { resumes++; },
    dropUser: async () => { dropUser++; }, dispatch: store.dispatch, getState: () => store.state,
    transport: () => opts.transport ?? "fake", retryMs: 2000, now: () => Date.now(),
  });
  return { calls, log, tagged, store, conn, call, cancelled, dropUser: () => dropUser, resumes: () => resumes };
}

describe("connection manager (research C7, feature 007)", () => {
  it("connects by itself, subscribes, then reads master and the ten channels progressively", async () => {
    const { conn, calls, store, log, tagged } = setup();
    await conn.attempt();
    expect(calls.slice(0, 3)).toEqual(["device.connect", "events.subscribe", "master.read"]);
    expect(calls.slice(3)).toEqual(Array(10).fill("channel.read"));
    expect(log.filter((l) => l.method === "channel.read").map((l) => l.params)).toEqual(
      Array.from({ length: 10 }, (_, i) => ({ ch: i + 1, priority: "bulk" })));
    expect(tagged).toEqual(Array.from({ length: 10 }, (_, i) => `read:${i + 1}`));
    expect(store.state.connection).toBe("connected");
    expect(store.state.firmware).toBe("FW1");
    expect(store.state.master.volume_db).toBe(-4);
    expect(store.state.channels[9].ch).toBe(10);
    expect(store.state.loaded.every(Boolean)).toBe(true);
    expect(store.state.status_text).toBe("");
    vi.useRealTimers();
  });
  it("shows Reading n/10 and dispatches each channel on arrival", async () => {
    const { conn, store } = setup({ latency: 100 });
    const texts: string[] = [];
    store.subscribe((s) => { if (s.status_text && texts.at(-1) !== s.status_text) texts.push(s.status_text); });
    const p = conn.attempt();
    await vi.advanceTimersByTimeAsync(150);
    expect(store.state.loaded.some(Boolean)).toBe(false);
    expect(texts).toContain("Reading 0/10");
    await vi.advanceTimersByTimeAsync(300);
    await p;
    expect(texts).toContain("Reading 10/10".replace("10/10", "9/10"));
    expect(store.state.status_text).toBe("");
    vi.useRealTimers();
  });
  it("write_resume runs only after the reads finished", async () => {
    const { conn, resumes } = setup({ latency: 100 });
    const p = conn.attempt();
    await vi.advanceTimersByTimeAsync(150);
    expect(resumes()).toBe(0);
    await vi.advanceTimersByTimeAsync(300);
    await p;
    expect(resumes()).toBe(1);
    vi.useRealTimers();
  });
  it("selecting an unloaded channel reads it with normal priority", async () => {
    const { conn, store, log } = setup({ latency: 1000 });
    const p = conn.attempt();
    await vi.advanceTimersByTimeAsync(10);
    store.dispatch({ type: "select_ch", ch: 7 });
    void conn.ensureLoaded(7);
    await vi.advanceTimersByTimeAsync(1100);
    const sel = log.filter((l) => l.method === "channel.read" && l.params.priority === undefined);
    expect(sel.map((l) => l.params)).toEqual([{ ch: 7 }]);
    expect(store.state.loaded[6]).toBe(true);
    await vi.advanceTimersByTimeAsync(2000);
    await p;
    vi.useRealTimers();
  });
  it("sends the chosen device index and the configured transport", async () => {
    const { conn, store, call } = setup();
    store.dispatch({ type: "set_device", index: 1 });
    await conn.attempt();
    expect(call).toHaveBeenCalledWith("device.connect", { transport: "fake", device_index: 1 });
    expect(store.state.transport).toBe("fake");
    vi.useRealTimers();
  });
  it("retries every 2 s over USB while the device is missing", async () => {
    let n = 0;
    const { conn, calls, store } = setup({ failConnect: () => ++n < 3 });
    await conn.attempt();
    expect(store.state.connection).toBe("disconnected");
    expect(store.state.reconnecting).toBe(1);
    await vi.advanceTimersByTimeAsync(1999);
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(2);
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(2100);
    expect(store.state.connection).toBe("connected");
    expect(store.state.reconnecting).toBeNull();
    vi.useRealTimers();
  });
  it("backs off 1, 2, 4, 8, 15, 15 s over Bluetooth and shows the attempt number", async () => {
    expect(BLE_BACKOFF_S).toEqual([1, 2, 4, 8, 15]);
    const { conn, calls, store } = setup({ failConnect: () => true, transport: "ble" });
    await conn.attempt();
    const connects = () => calls.filter((c) => c === "device.connect").length;
    let t = 0;
    for (const [i, wait] of [1, 2, 4, 8, 15, 15].entries()) {
      expect(store.state.reconnecting).toBe(i + 1);
      await vi.advanceTimersByTimeAsync(wait * 1000 - 1);
      expect(connects()).toBe(i + 1);
      await vi.advanceTimersByTimeAsync(1);
      expect(connects()).toBe(i + 2);
      t += wait;
    }
    expect(t).toBe(45);
    store.dispatch({ type: "user_disconnect" });
    vi.useRealTimers();
  });
  it("a lost connection keeps pending writes (no drop) and retries", async () => {
    const { conn, store, dropUser, calls } = setup();
    await conn.attempt();
    expect(store.state.connection).toBe("connected");
    await conn.onEvent({ kind: "connection", state: "disconnected", transport: "fake", reason: "lost" });
    expect(store.state.connection).toBe("disconnected");
    expect(dropUser()).toBe(0);
    await vi.advanceTimersByTimeAsync(2100);
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(2);
    vi.useRealTimers();
  });
  it("a loss during the read cancels the reads that are still queued", async () => {
    const { conn, cancelled, store } = setup({ latency: 1000 });
    const p = conn.attempt();
    await vi.advanceTimersByTimeAsync(1010);
    await conn.onEvent({ kind: "connection", state: "disconnected", transport: "fake", reason: "lost" });
    expect(cancelled[0]).toEqual(Array.from({ length: 10 }, (_, i) => `read:${i + 1}`));
    expect(store.state.connection).toBe("disconnected");
    await vi.advanceTimersByTimeAsync(2000);
    await p;
    vi.useRealTimers();
  });
  it("user disconnect: cancel, no retry, writes dropped, until the user clicks again", async () => {
    const { conn, calls, store, dropUser } = setup();
    await conn.attempt();
    await conn.userToggle();
    expect(calls).toContain("device.disconnect");
    expect(store.state.user_disconnected).toBe(true);
    expect(dropUser()).toBe(1);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(1);
    await conn.userToggle();
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  it("knob events feed the store; engine restart reconnects; link and write-state events are stored", async () => {
    const { conn, store, calls } = setup();
    await conn.attempt();
    await conn.onEvent({ kind: "knob", knob: { volume_db: -12, source_name: "optical" } });
    expect(store.state.master.volume_db).toBe(-12);
    expect(store.state.master.low_source).toBe("optical");
    await conn.onEvent({ kind: "link", link: { transport: "ble", level: "slow", rtt_ms: 2000 } as never });
    expect(store.state.link?.level).toBe("slow");
    expect(store.state.link_at).not.toBeNull();
    await conn.onEvent({ kind: "write_state", key: "gain:2", state: "pending", pending_count: 1, error: null });
    expect(store.state.pending["gain:2"]).toBe("pending");
    await conn.onEvent({ kind: "engine_exited", restarting: true });
    expect(store.state.connection).toBe("disconnected");
    await conn.onEvent({ kind: "restarted" });
    expect(store.state.connection).toBe("connected");
    expect(calls.filter((c) => c === "device.connect")).toHaveLength(2);
    vi.useRealTimers();
  });
  it("subscribes to knob, connection, progress and link events", async () => {
    const { conn, call } = setup();
    await conn.attempt();
    expect(call).toHaveBeenCalledWith("events.subscribe", { topics: ["knob", "connection", "progress", "link"] });
    vi.useRealTimers();
  });
  it("connectTo uses the chosen address, saves nothing itself and reports errors without retrying", async () => {
    let fail = true;
    const { conn, call, store } = setup({ failConnect: () => fail, transport: "ble" });
    await expect(conn.connectTo({ transport: "ble", address: "00:00:5E:00:53:01" })).rejects.toMatchObject({ code: -32002 });
    expect(call).toHaveBeenCalledWith("device.connect", { transport: "ble", device_index: 0, address: "00:00:5E:00:53:01" });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(call.mock.calls.filter((c) => c[0] === "device.connect")).toHaveLength(1); // no retry
    fail = false;
    await conn.connectTo({ transport: "ble", address: "00:00:5E:00:53:01" });
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  describe("reconnect resilience (FR-029)", () => {
    it("a drop during the re-read shows a sentence, not the engine's NOT_CONNECTED", async () => {
      const { conn, store, call } = setup({ transport: "ble", latency: 1000 });
      const orig = call.getMockImplementation()!;
      call.mockImplementation(async (m, p, t) => {
        if (m === "channel.read") { await new Promise((r) => setTimeout(r, 500)); throw { code: -32001, message: "NOT_CONNECTED" }; }
        return orig(m, p, t);
      });
      const p = conn.attempt();
      await vi.advanceTimersByTimeAsync(1600);
      await p;
      expect(store.state.status_text).toBe("Link lost");
      store.dispatch({ type: "user_disconnect" });
      vi.useRealTimers();
    });
    it("a plain-string NOT_CONNECTED error is shown as the same sentence", async () => {
      const { conn, store, call } = setup({ transport: "ble", latency: 1000 });
      const orig = call.getMockImplementation()!;
      call.mockImplementation(async (m, p, t) => {
        if (m === "channel.read") throw "NOT_CONNECTED";
        return orig(m, p, t);
      });
      const p = conn.attempt();
      await vi.advanceTimersByTimeAsync(1600);
      await p;
      expect(store.state.status_text).toBe("Link lost");
      store.dispatch({ type: "user_disconnect" });
      vi.useRealTimers();
    });
    const lost = (conn: Connection) =>
      conn.onEvent({ kind: "connection", state: "disconnected", transport: "ble", reason: "lost" });
    const connects = (calls: string[]) => calls.filter((c) => c === "device.connect").length;

    it("the first attempt after a lost link is immediate, then 1, 2, 4, 8, 15, 15 s", async () => {
      let fail = false;
      const { conn, calls, store } = setup({ failConnect: () => fail, transport: "ble" });
      await conn.attempt();
      expect(connects(calls)).toBe(1);
      fail = true;
      await lost(conn);
      expect(store.state.reconnecting).toBe(1);
      await vi.advanceTimersByTimeAsync(0);
      expect(connects(calls)).toBe(2);
      for (const [i, wait] of [1, 2, 4, 8, 15, 15].entries()) {
        expect(store.state.reconnecting).toBe(i + 2);
        await vi.advanceTimersByTimeAsync(wait * 1000 - 1);
        expect(connects(calls)).toBe(i + 2);
        await vi.advanceTimersByTimeAsync(1);
        expect(connects(calls)).toBe(i + 3);
      }
      store.dispatch({ type: "user_disconnect" });
      vi.useRealTimers();
    });

    it("USB: immediate first retry, then every 2 s", async () => {
      let fail = false;
      const { conn, calls } = setup({ failConnect: () => fail, transport: "usb" });
      await conn.attempt();
      fail = true;
      await conn.onEvent({ kind: "connection", state: "disconnected", transport: "usb", reason: "timeout" });
      await vi.advanceTimersByTimeAsync(0);
      expect(connects(calls)).toBe(2);
      await vi.advanceTimersByTimeAsync(1999);
      expect(connects(calls)).toBe(2);
      await vi.advanceTimersByTimeAsync(1);
      expect(connects(calls)).toBe(3);
      vi.useRealTimers();
    });

    it("a startup failure keeps the old schedule (no immediate retry)", async () => {
      const { conn, calls } = setup({ failConnect: () => true, transport: "ble" });
      await conn.attempt();
      await vi.advanceTimersByTimeAsync(999);
      expect(connects(calls)).toBe(1);
      await vi.advanceTimersByTimeAsync(1);
      expect(connects(calls)).toBe(2);
      vi.useRealTimers();
    });

    it("values read before a drop are marked unloaded until they are read again", async () => {
      const { conn, store } = setup({ transport: "ble", latency: 100 });
      const p = conn.attempt();
      await vi.advanceTimersByTimeAsync(2000);
      await p;
      expect(store.state.loaded.every(Boolean)).toBe(true);
      await lost(conn);
      expect(store.state.connection).toBe("disconnected");
      expect(store.state.loaded.some(Boolean)).toBe(false);
      await vi.advanceTimersByTimeAsync(0); // immediate retry; reads in progress
      expect(store.state.connection).toBe("connected");
      expect(store.state.loaded.every(Boolean)).toBe(false);
      await vi.advanceTimersByTimeAsync(2000);
      expect(store.state.loaded.every(Boolean)).toBe(true);
      vi.useRealTimers();
    });

    it("40 drops: every reconnect re-reads all channels and replays waiting edits once", async () => {
      const { conn, calls, store, resumes } = setup({ transport: "ble" });
      await conn.attempt();
      for (let n = 1; n <= 40; n++) {
        await lost(conn);
        await vi.advanceTimersByTimeAsync(0);
        await vi.advanceTimersByTimeAsync(5); // reads finish
        expect(store.state.connection).toBe("connected");
        expect(store.state.reconnecting).toBeNull();
        expect(store.state.loaded.every(Boolean)).toBe(true);
        // the UI stays usable: an edit is accepted and shown right away
        store.dispatch({ type: "set_gain", ch: 3, db: -n / 2, commit: true });
        expect(store.state.channels[2].gain_db).toBe(-n / 2);
        expect(connects(calls)).toBe(n + 1);
        expect(resumes()).toBe(n + 1);
      }
      expect(calls.filter((c) => c === "channel.read")).toHaveLength(410);
      expect(calls.filter((c) => c === "master.read")).toHaveLength(41);
      expect(calls.filter((c) => c === "events.subscribe")).toHaveLength(41);
      vi.useRealTimers();
    });

    it("a drop during the re-read cancels it and the next attempt is immediate again", async () => {
      const { conn, calls, cancelled } = setup({ transport: "ble", latency: 1000 });
      const p = conn.attempt();
      await vi.advanceTimersByTimeAsync(3000);
      await p;
      await lost(conn);
      await vi.advanceTimersByTimeAsync(0);
      await vi.advanceTimersByTimeAsync(1200); // master read, channel reads queued
      await lost(conn);
      expect(cancelled.length).toBeGreaterThan(0);
      await vi.advanceTimersByTimeAsync(1100);
      expect(connects(calls)).toBe(3);
      vi.useRealTimers();
    });
  });
  it("blocks on an engine API mismatch", async () => {
    const { conn, store, calls } = setup();
    await conn.onEvent({ kind: "hello", hello: { api_version: 1, engine_version: "x", platform: "linux" } });
    expect(store.state.status_text).toBe("Engine mismatch");
    expect(store.state.conn_blocked).toBe(true);
    await conn.attempt();
    expect(calls).toEqual([]);
    vi.useRealTimers();
  });
});

describe("status text of engine errors (feature 008)", () => {
  it("maps the engine codes to short sentences", () => {
    expect(statusText({ code: -32001, message: "NOT_CONNECTED" })).toBe("Link lost");
    expect(statusText({ code: -32002, message: "DEVICE_NOT_FOUND" })).toBe("No amp found");
    expect(statusText({ code: -32003, message: "TIMEOUT" })).toBe("No reply");
    expect(statusText({ code: -32014, message: "USB_LIBRARY_MISSING" })).toBe("No USB library");
    expect(statusText("NOT_CONNECTED")).toBe("Link lost");
    expect(statusText("DEVICE_NOT_FOUND")).toBe("No amp found");
  });
  it("never shows a raw code or message (feature 009)", () => {
    expect(statusText({ code: -32099, message: "SOMETHING_ODD" })).toBe("Connect failed");
    expect(statusText("SOMETHING_ODD")).toBe("Connect failed");
    expect(statusText(new Error("Something failed in a very long way indeed"))).toBe("Connect failed");
    expect(statusText({ code: -1, message: "short" })).toBe("Connect failed");
  });
  it("the connect loop shows the friendly text when no amp is found", async () => {
    const { conn, store } = setup({ failConnect: () => true });
    await conn.attempt();
    expect(store.state.status_text).toBe("No amp found");
    store.dispatch({ type: "user_disconnect" });
    vi.useRealTimers();
  });
});

// ---- feature 009: retry policy, stop, final errors, USB list --------------------------------

const DNF = { code: -32002, message: "DEVICE_NOT_FOUND", data: { detail: "no amp" } };
const connects = (calls: string[]) => calls.filter((c) => c === "device.connect").length;
const policy = (p: Partial<StartPolicy>): StartPolicy => ({ auto: true, maxAttempts: null, ...p });

describe("connection manager UX (feature 009)", () => {
  it("USB DEVICE_NOT_FOUND: quiet retries every 2 s, no connecting dispatch while quiet", async () => {
    const states: string[] = [];
    const { conn, calls, store } = setup({ transport: "usb", connect: () => { throw DNF; } });
    store.subscribe((s) => { if (states.at(-1) !== s.connection) states.push(s.connection); });
    await conn.attempt();
    expect(store.state.status_text).toBe("No amp found");
    expect(store.state.usb_devices.count).toBe(0);
    expect(store.state.conn_error?.code).toBe(-32002);
    const before = states.length;
    await vi.advanceTimersByTimeAsync(2000);
    await vi.advanceTimersByTimeAsync(2000);
    expect(connects(calls)).toBe(3);
    expect(states.slice(before)).toEqual([]); // quiet: never `connecting` again
    expect(store.state.conn_quiet).toBe(false);
    store.dispatch({ type: "user_disconnect" });
    vi.useRealTimers();
  });
  it("a found amp that times out is a visible retry", async () => {
    const { conn, store } = setup({ transport: "usb", connect: () => { throw { code: -32003, message: "TIMEOUT" }; } });
    await conn.attempt();
    expect(store.state.status_text).toBe("No reply");
    await vi.advanceTimersByTimeAsync(2000);
    expect(store.state.conn_error?.code).toBe(-32003);
    store.dispatch({ type: "user_disconnect" });
    vi.useRealTimers();
  });
  it.each([-32014, -32011, -32012, -32010, -32007, -32005])("final code %i: no retry, idle", async (code) => {
    const { conn, calls, store } = setup({ transport: "ble", connect: () => { throw { code, message: "X", data: { reason: "powered_off" } }; } });
    await conn.attempt();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(connects(calls)).toBe(1);
    expect(store.state.reconnecting).toBeNull();
    expect(store.state.connection).toBe("disconnected");
    expect(store.state.conn_error?.code).toBe(code);
    vi.useRealTimers();
  });
  it("adapter off with a reason gives the matching status", async () => {
    const { conn, store } = setup({ transport: "ble", connect: () => { throw { code: -32011, message: "ADAPTER_OFF", data: { reason: "no_adapter" } }; } });
    await conn.attempt();
    expect(store.state.status_text).toBe("No BT adapter");
    expect(store.state.conn_log.at(-1)).toMatchObject({ kind: "ble", name: "ADAPTER_OFF" });
    vi.useRealTimers();
  });
  it("BLE start with a saved amp: three attempts, then idle", async () => {
    const { conn, calls, store } = setup({ transport: "ble", connect: () => { throw { code: -32003, message: "TIMEOUT" }; } });
    store.dispatch({ type: "ble_device", device: { name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" } });
    await conn.start(policy({ maxAttempts: 3 }));
    await vi.advanceTimersByTimeAsync(1000);
    await vi.advanceTimersByTimeAsync(2000);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(connects(calls)).toBe(3);
    expect(store.state.reconnecting).toBeNull();
    expect(store.state.status_text).toBe("No reply");
    vi.useRealTimers();
  });
  it("BLE start without an address makes no attempt", async () => {
    const { conn, calls } = setup({ transport: "ble" });
    await conn.start(policy({ auto: false, maxAttempts: 0 }));
    await conn.userAction("connect");
    expect(calls).toEqual([]);
    expect(conn.needsScan()).toBe(true);
    vi.useRealTimers();
  });
  it("a saved Bluetooth address goes with the connect", async () => {
    const { conn, call, store } = setup({ transport: "ble" });
    store.dispatch({ type: "ble_device", device: { name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" } });
    await conn.start(policy({ maxAttempts: 3 }));
    expect(call).toHaveBeenCalledWith("device.connect", { transport: "ble", device_index: 0, address: "00:00:5E:00:53:01" });
    vi.useRealTimers();
  });
  it("an env policy retries without limit", async () => {
    const { conn, calls, store } = setup({ transport: "ble", connect: () => { throw { code: -32003, message: "TIMEOUT" }; } });
    await conn.start(policy({ maxAttempts: null }));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(connects(calls)).toBeGreaterThan(4);
    store.dispatch({ type: "user_disconnect" });
    vi.useRealTimers();
  });
  it("stop while retrying cancels the timer and shows Stopped", async () => {
    const { conn, calls, store } = setup({ transport: "usb", connect: () => { throw DNF; } });
    await conn.attempt();
    await conn.userAction("stop");
    await vi.advanceTimersByTimeAsync(20_000);
    expect(connects(calls)).toBe(1);
    expect(store.state.status_text).toBe("Stopped");
    expect(store.state.user_disconnected).toBe(true);
    expect(store.state.reconnecting).toBeNull();
    vi.useRealTimers();
  });
  it("stop while device.connect is pending: it is disconnected again when it resolves", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => { release = r; });
    const { conn, calls, store } = setup({
      transport: "usb",
      connect: async () => { await gate; return { state: "connected", transport: "usb", firmware: "FW", device_count: 1 }; },
    });
    const p = conn.attempt();
    await vi.advanceTimersByTimeAsync(10);
    await conn.userAction("stop");
    release();
    await vi.advanceTimersByTimeAsync(10);
    await p;
    expect(calls.filter((c) => c === "device.disconnect")).toHaveLength(1);
    expect(store.state.connection).toBe("disconnected");
    expect(calls).not.toContain("master.read");
    expect(store.state.status_text).toBe("Stopped");
    vi.useRealTimers();
  });
  it("clicking Connected disconnects and says Disconnected", async () => {
    const { conn, store, calls } = setup();
    await conn.attempt();
    await conn.userAction("disconnect");
    expect(calls).toContain("device.disconnect");
    expect(store.state.status_text).toBe("Disconnected");
    vi.useRealTimers();
  });
  it("user connect after stop starts again", async () => {
    const { conn, store } = setup();
    await conn.userAction("stop");
    await conn.userAction("connect");
    expect(store.state.connection).toBe("connected");
    vi.useRealTimers();
  });
  it("log errors and fatal events go to the log, never the raw text to the status box", async () => {
    const { conn, store } = setup();
    await conn.onEvent({ kind: "log", level: "error", message: "Traceback: boom" });
    expect(store.state.status_text).toBe("Engine error");
    expect(store.state.conn_log.at(-1)?.detail).toBe("Traceback: boom");
    await conn.onEvent({ kind: "fatal", message: "x" });
    expect(store.state.status_text).toBe("Engine error");
    await conn.onEvent({ kind: "engine_exited", restarting: false });
    expect(store.state.status_text).toBe("Engine stopped");
    vi.useRealTimers();
  });
  it("hello stores the platform", async () => {
    const { conn, store } = setup();
    await conn.onEvent({ kind: "hello", hello: { api_version: 2, engine_version: "x", platform: "darwin" } });
    expect(store.state.platform).toBe("darwin");
    vi.useRealTimers();
  });
  it("refreshUsb maps the answers", async () => {
    let answer: unknown = { count: 2 };
    const { conn, store } = setup({ list: () => { if (answer instanceof Error) throw answer; if (typeof answer === "object" && answer && "code" in answer) throw answer; return answer; } });
    await conn.refreshUsb();
    expect(store.state.usb_devices).toEqual({ count: 2, missing: false });
    answer = { code: -32601, message: "METHOD_NOT_FOUND" };
    await conn.refreshUsb();
    expect(store.state.usb_devices).toEqual({ count: null, missing: false });
    answer = { code: -32014, message: "USB_LIBRARY_MISSING" };
    await conn.refreshUsb();
    expect(store.state.usb_devices).toEqual({ count: null, missing: true });
    vi.useRealTimers();
  });
  it("a USB success stores the device count", async () => {
    const { conn, store } = setup({ transport: "usb" });
    await conn.attempt();
    expect(store.state.usb_devices.count).toBe(2);
    vi.useRealTimers();
  });
  it("connectTo passes device_index and records its error", async () => {
    const { conn, call, store } = setup({ transport: "usb" });
    await conn.connectTo({ transport: "usb", device_index: 1 });
    expect(call).toHaveBeenCalledWith("device.connect", { transport: "usb", device_index: 1 });
    expect(store.state.device_index).toBe(1);
    vi.useRealTimers();
  });
});
