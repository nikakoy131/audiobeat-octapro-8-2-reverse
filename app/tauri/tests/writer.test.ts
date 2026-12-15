import { describe, expect, it, vi } from "vitest";
import { reduce } from "../src/store";
import type { Action } from "../src/store";
import { keyLabel, plan, reasonText, scopeOf, Writer } from "../src/writer";
import { Store } from "../src/store";
import { apply, loaded, makeChannel } from "./helpers";

function planFor(a: Action, s = loaded()) {
  return plan(a, s, reduce(s, a));
}

describe("action -> engine call", () => {
  it("level writes are coalesced under their key", () => {
    expect(planFor({ type: "set_gain", ch: 2, db: -20 })).toEqual([
      { method: "channel.set_gain", params: { ch: 2, db: -20 }, key: "gain:2" }]);
    expect(planFor({ type: "set_master", db: 3 })).toEqual([
      { method: "master.set_volume", params: { db: 3 }, key: "master" }]);
    expect(planFor({ type: "set_delay", ch: 4, ms: 1.5 })).toEqual([
      { method: "channel.set_delay", params: { ch: 4, ms: 1.5 }, key: "delay:4" }]);
    expect(planFor({ type: "set_band", ch: 1, band: 12, freq_hz: 400, gain_db: 3, q: 2 })).toEqual([
      { method: "eq.set_band", params: { ch: 1, band: 12, freq_hz: 400, gain_db: 3, q: 2 }, key: "eq:1:12" }]);
  });
  it("filters send all three values", () => {
    expect(planFor({ type: "set_hpf", ch: 1, change: { slope_db_oct: 36 } })).toEqual([
      { method: "xover.set_hpf", params: { ch: 1, freq_hz: 19.6, slope_db_oct: 36, type: "lr" }, key: "hpf:1" }]);
    expect(planFor({ type: "set_lpf", ch: 3, change: { freq_hz: 3500, type: "bessel" } })).toEqual([
      { method: "xover.set_lpf", params: { ch: 3, freq_hz: 3500, slope_db_oct: 24, type: "bessel" }, key: "lpf:3" }]);
  });
  it("flags and enums go directly", () => {
    expect(planFor({ type: "toggle_mute", ch: 3 })).toEqual([{ method: "channel.set_mute", params: { ch: 3, on: true }, key: "mute:3" }]);
    expect(planFor({ type: "toggle_phase", ch: 6 })).toEqual([{ method: "channel.set_phase", params: { ch: 6, inverted: true }, key: "phase:6" }]);
    expect(planFor({ type: "set_speaker", ch: 5, speaker: "mhf" })).toEqual([
      { method: "channel.set_speaker_type", params: { ch: 5, type: "mhf" }, key: "spk:5" }]);
    expect(planFor({ type: "toggle_master_mute" })).toEqual([{ method: "master.set_mute", params: { on: true }, key: "master_mute" }]);
    expect(planFor({ type: "toggle_pass", ch: 1 })).toEqual([{ method: "eq.set_bypass", params: { ch: 1, on: true }, key: "pass:1" }]);
    expect(planFor({ type: "set_low_source", source: "optical" })).toEqual([{ method: "source.set_low", params: { source: "optical" }, key: "src_low" }]);
    expect(planFor({ type: "set_high_source", source: "usb_disk" })).toEqual([{ method: "source.set_high", params: { source: "usb_disk" }, key: "src_high" }]);
    expect(planFor({ type: "set_delay_unit", unit: "cm" })).toEqual([{ method: "delay.set_unit", params: { unit: "cm" }, key: "delay_unit" }]);
  });
  it("solo sends one channel.solo with the new state", () => {
    const on = loaded();
    expect(planFor({ type: "toggle_solo", ch: 3 }, on)).toEqual([{ method: "channel.solo", params: { ch: 3, on: true }, key: "solo" }]);
    const s = reduce(on, { type: "toggle_solo", ch: 3 });
    expect(planFor({ type: "toggle_solo", ch: 3 }, s)).toEqual([{ method: "channel.solo", params: { ch: 3, on: false }, key: "solo" }]);
  });
  it("link tick: pass copy first, then the table; untick: table only", () => {
    let s = apply(loaded(), { type: "toggle_pass", ch: 1 });
    expect(planFor({ type: "toggle_link", ch: 2 }, s)).toEqual([
      { method: "eq.set_bypass", params: { ch: 2, on: true }, key: "pass:2" },
      { method: "link.set", params: { groups: [[1, 2]], leaders: [1] }, key: "link" }]);
    s = apply(s, { type: "toggle_link", ch: 2 });
    expect(planFor({ type: "toggle_link", ch: 2 }, s)).toEqual([{ method: "link.set", params: { groups: [], leaders: [] }, key: "link" }]);
  });
  it("selection and ignored input plan nothing", () => {
    expect(planFor({ type: "select_ch", ch: 4 })).toEqual([]);
    expect(planFor({ type: "toggle_overlay", ch: 4 })).toEqual([]);
    const dis = reduce(loaded(), { type: "connection", state: "disconnected" });
    expect(plan({ type: "set_gain", ch: 1, db: -3 }, dis, reduce(dis, { type: "set_gain", ch: 1, db: -3 }))).toEqual([]);
  });
});

function fakeIo(over: Record<string, unknown> = {}) {
  const log: string[] = [];
  return {
    log,
    io: {
      call: async (m: string, p: object) => {
        log.push(`call ${m} ${JSON.stringify(p)}`);
        if (over[m] !== undefined) return typeof over[m] === "function" ? (over[m] as () => unknown)() : over[m];
        if (m === "channel.read") return makeChannel(1);
        if (m === "channel.read_all") return { channels: Array.from({ length: 10 }, (_, i) => makeChannel(i + 1)) };
        if (m === "master.read") return { volume_db: 0, preset_slot: 3, noise_gate_db: -88 };
        return {};
      },
      pickSave: async () => ("pickSave" in over ? (over.pickSave as string | null) : "/tmp/x.dat"),
      pickOpen: async () => ("pickOpen" in over ? (over.pickOpen as string | null) : "/tmp/x.dat"),
      coalesced: async (m: string, k: string, p: object) => { log.push(`coalesced ${m} ${k} ${JSON.stringify(p)}`); },
      flush: async (k: string) => { log.push(`flush ${k}`); return null; },
    },
  };
}

describe("Writer", () => {
  it("coalesces drags and flushes on commit", async () => {
    const { io, log } = fakeIo();
    const w = new Writer(io, () => undefined, () => undefined);
    const s = loaded();
    const a: Action = { type: "set_gain", ch: 2, db: -20 };
    await w.handle(a, s, reduce(s, a));
    const c: Action = { type: "set_gain", ch: 2, db: -21, commit: true };
    await w.handle(c, s, reduce(s, c));
    expect(log).toEqual([
      'coalesced channel.set_gain gain:2 {"ch":2,"db":-20}',
      'coalesced channel.set_gain gain:2 {"ch":2,"db":-21}',
      "flush gain:2",
    ]);
  });
  it("runs a link tick in order", async () => {
    const { io, log } = fakeIo();
    const w = new Writer(io, () => undefined, () => undefined);
    const s = loaded();
    const a: Action = { type: "toggle_link", ch: 2 };
    await w.handle(a, s, reduce(s, a));
    expect(log).toEqual(['coalesced link.set link {"groups":[[1,2]],"leaders":[1]}']); // pass states already equal
  });
  it("reports engine errors without throwing", async () => {
    const errors: string[] = [];
    const io = { call: async () => { throw { code: -32004, message: "OUT_OF_RANGE" }; }, coalesced: async () => undefined, flush: async () => null };
    const w = new Writer(io, () => undefined, (m) => errors.push(m));
    const s = loaded();
    const a: Action = { type: "preset_save", slot: 1 };
    await w.handle(a, s, reduce(s, a));
    expect(errors[0]).toContain("OUT_OF_RANGE");
  });
});


describe("dialog actions -> engine calls (feature 003)", () => {
  const run = async (a: Action, s = loaded(), over: Record<string, unknown> = {}) => {
    const { io, log } = fakeIo(over);
    const got: Action[] = [];
    const errors: string[] = [];
    const w = new Writer(io, (x) => got.push(x), (m) => errors.push(m));
    await w.handle(a, s, reduce(s, a));
    return { log, got, errors };
  };

  it("set_route sends the clamped crosspoint", async () => {
    expect((await run({ type: "set_route", ch: 3, col: 3, pct: 140 })).log).toEqual([
      'coalesced routing.set route:3:HL-3 {"ch":3,"changes":{"HL-3":100}}']);
    const s = apply(loaded(), { type: "set_low_source", source: "low_level" });
    expect((await run({ type: "set_route", ch: 9, col: 1, pct: 25 }, s)).log).toEqual([
      'coalesced routing.set route:9:LL-1 {"ch":9,"changes":{"LL-1":25}}']);
    expect((await run({ type: "set_route", ch: 2, col: 8, pct: 0 })).log).toEqual([
      'coalesced routing.set route:2:BT-R {"ch":2,"changes":{"BT-R":0}}']);
  });
  it("sensitivity and noise gate", async () => {
    expect((await run({ type: "set_sensitivity", level: "36v" })).log).toEqual(['coalesced sensitivity.set sens {"level":"36v"}']);
    const get = await run({ type: "noise_gate_get" });
    expect(get.log).toEqual(["call noise_gate.measure {}", "call master.read {}"]);
    expect(get.got[0]).toMatchObject({ type: "master_loaded" });
    const s = apply(loaded(), { type: "open_dialog", kind: "noise_gate" });
    expect((await run({ type: "noise_gate_set", text: "-80" }, s)).log).toEqual(['coalesced noise_gate.set_threshold gate_db {"db":-80}']);
    expect((await run({ type: "noise_gate_set", text: "zzz" }, s)).log).toEqual([]);
    expect((await run({ type: "toggle_gate" })).log).toEqual(['coalesced noise_gate.set_enabled gate_on {"on":false}']);
  });
  it("bridge_ok calls bridge.set only when the box changed", async () => {
    let s = apply(loaded(), { type: "open_dialog", kind: "bridge" }, { type: "dialog_update", patch: { pending: true } });
    expect((await run({ type: "bridge_ok" }, s)).log).toEqual(['call bridge.set {"on":true}']);
    s = apply(loaded(), { type: "open_dialog", kind: "bridge" });
    expect((await run({ type: "bridge_ok" }, s)).log).toEqual([]);
  });
  it("preset save re-reads the master; recall re-reads master and all channels", async () => {
    const save = await run({ type: "preset_save", slot: 3 });
    expect(save.log).toEqual(['call preset.save {"slot":3}', "call master.read {}"]);
    expect(save.got[0]).toMatchObject({ type: "master_loaded" });
    const rec = await run({ type: "preset_recall", slot: 3 });
    expect(rec.log).toEqual(['call preset.recall {"slot":3}', "call master.read {}", "call channel.read_all {}"]);
    expect(rec.got[0]).toMatchObject({ type: "refreshed" });
  });
  it("eq_reset current re-reads the channel, all re-reads everything", async () => {
    const cur = await run({ type: "eq_reset", scope: "current" }, apply(loaded(), { type: "select_ch", ch: 4 }));
    expect(cur.log).toEqual(['call eq.reset {"ch":4}', 'call channel.read {"ch":4}']);
    expect(cur.got[0]).toMatchObject({ type: "channel_loaded" });
    const all = await run({ type: "eq_reset", scope: "all" });
    expect(all.log).toEqual(['call eq.reset {"all":true}', "call channel.read_all {}"]);
    expect(all.got[0]).toMatchObject({ type: "refreshed" });
  });
  it("export asks for a file, calls preset.export and reports the size; cancel calls nothing", async () => {
    const r = await run({ type: "preset_export" }, apply(loaded(), { type: "open_dialog", kind: "save" }),
      { "preset.export": { path: "/tmp/x.dat", bytes: 2387, channels: 10 } });
    expect(r.log).toEqual(['call preset.export {"path":"/tmp/x.dat"}']);
    expect(r.got.at(-1)).toEqual({ type: "dialog_update", patch: { message: "Exported 2387 bytes", busy: false } });
    const c = await run({ type: "preset_export" }, apply(loaded(), { type: "open_dialog", kind: "save" }), { pickSave: null });
    expect(c.log).toEqual([]);
  });
  it("import calls preset.import, shows the packet count and re-reads everything", async () => {
    const r = await run({ type: "preset_import" }, apply(loaded(), { type: "open_dialog", kind: "load" }),
      { "preset.import": { sent: true, packet_count: 358, digest: "d", channels: [], skipped: [] } });
    expect(r.log).toEqual(['call preset.import {"path":"/tmp/x.dat"}', "call master.read {}", "call channel.read_all {}"]);
    expect(r.got.map((g) => g.type)).toEqual(["refreshed", "dialog_update"]);
    expect(r.got.at(-1)).toEqual({ type: "dialog_update", patch: { message: "Imported 358 packets", busy: false } });
  });
  it("a failed import shows the engine message and the sent count in the dialog", async () => {
    const err = { code: -32006, message: "TRANSPORT_ERROR", data: { sent_count: 12 } };
    const r = await run({ type: "preset_import" }, apply(loaded(), { type: "open_dialog", kind: "load" }),
      { "preset.import": () => { throw err; } });
    expect(r.errors).toEqual([]);
    expect(r.got.at(-1)).toEqual({ type: "dialog_update", patch: { message: "TRANSPORT_ERROR (12 packets sent)", busy: false } });
    const file = { code: -32009, message: "FILE_ERROR", data: { message: "short.dat: file too short" } };
    const f = await run({ type: "preset_import" }, apply(loaded(), { type: "open_dialog", kind: "load" }),
      { "preset.import": () => { throw file; } });
    expect(f.got.at(-1)).toEqual({ type: "dialog_update", patch: { message: "short.dat: file too short", busy: false } });
  });
  it("no dialog action can target channel 0 or a factory reset", async () => {
    const all: Action[] = [
      { type: "set_route", ch: 3, col: 3, pct: 1 }, { type: "preset_save", slot: 1 }, { type: "bridge_ok" },
      { type: "eq_reset", scope: "all" }, { type: "noise_gate_get" }, { type: "toggle_gate" },
    ];
    for (const a of all) {
      const r = await run(a);
      for (const line of r.log) {
        expect(line).not.toMatch(/"ch":0/);
        expect(line).not.toMatch(/factory|firmware|probe/);
      }
    }
  });
});

describe("feature 004 plans", () => {
  it("a linked gain change adds the bulk CMD 0x2c call with all ten mirrored gains", () => {
    const s = apply(loaded(), { type: "toggle_link", ch: 2 });
    const a: Action = { type: "set_gain", ch: 1, db: -10 };
    expect(plan(a, s, reduce(s, a))).toEqual([
      { method: "channel.set_gain", params: { ch: 1, db: -10 }, key: "gain:1" },
      { method: "channel.set_gains", params: { gains_db: [-10, -10, -7, -7, -7, -7, -7, -7, -7, -7] }, key: "gains" }]);
  });
  it("an unlinked gain change never sends the bulk packet", () => {
    expect(planFor({ type: "set_gain", ch: 3, db: -9 }).map((p) => p.method)).toEqual(["channel.set_gain"]);
  });
  it("mute, phase and delay of a linked channel send the edited channel only", () => {
    const s = apply(loaded(), { type: "toggle_link", ch: 2 });
    for (const a of [{ type: "toggle_mute", ch: 1 }, { type: "toggle_phase", ch: 1 }, { type: "set_delay", ch: 1, ms: 1 }] as Action[]) {
      expect(plan(a, s, reduce(s, a)).length).toBe(1);
    }
  });
  it("an HPF pushed into the LPF re-sends the LPF; a plain HPF edit does not", () => {
    const s = apply(loaded(), { type: "set_lpf", ch: 1, change: { freq_hz: 12345.67 } });
    const a: Action = { type: "set_hpf", ch: 1, change: { freq_hz: 15000 } };
    expect(plan(a, s, reduce(s, a))).toEqual([
      { method: "xover.set_hpf", params: { ch: 1, freq_hz: 12345.67, slope_db_oct: 24, type: "lr" }, key: "hpf:1" },
      { method: "xover.set_lpf", params: { ch: 1, freq_hz: 12345.67, slope_db_oct: 24, type: "lr" }, key: "lpf:1" }]);
    expect(planFor({ type: "set_hpf", ch: 1, change: { freq_hz: 80 } }).length).toBe(1);
  });
  it("link groups carry the leader (the selected channel)", () => {
    let s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "select_ch", ch: 4 }, { type: "toggle_link", ch: 5 });
    const a: Action = { type: "toggle_link", ch: 1 };
    const p = plan(a, s, reduce(s, a));
    expect(p.at(-1)).toEqual({ method: "link.set", params: { groups: [[1, 4, 5]], leaders: [4] }, key: "link" });
    s = reduce(s, a);
    expect(s.groups).toEqual([[1, 4, 5]]);
  });
  it("the EQ-pass copy is sent only to a newly ticked channel that differs", () => {
    const s = apply(loaded(), { type: "toggle_pass", ch: 1 });
    expect(planFor({ type: "toggle_link", ch: 2 }, s).map((p) => p.method)).toEqual(["eq.set_bypass", "link.set"]);
    expect(planFor({ type: "toggle_link", ch: 2 }).map((p) => p.method)).toEqual(["link.set"]);
  });
});

// ---- feature 007: keys, failed rollback, BLE verify, overlay, dropped ---------------------------

describe("every absolute write is keyed (FR-017)", () => {
  const keyed: Array<[Action, string]> = [
    [{ type: "set_gain", ch: 2, db: -3 }, "gain:2"], [{ type: "toggle_mute", ch: 4 }, "mute:4"],
    [{ type: "toggle_solo", ch: 4 }, "solo"], [{ type: "toggle_phase", ch: 5 }, "phase:5"],
    [{ type: "set_speaker", ch: 6, speaker: "hf" }, "spk:6"], [{ type: "set_master", db: -2 }, "master"],
    [{ type: "toggle_master_mute" }, "master_mute"],
    [{ type: "set_band", ch: 1, band: 3, freq_hz: 50, gain_db: 1, q: 1 }, "eq:1:3"],
    [{ type: "toggle_pass", ch: 7 }, "pass:7"], [{ type: "set_hpf", ch: 1, change: { slope_db_oct: 12 } }, "hpf:1"],
    [{ type: "set_lpf", ch: 1, change: { slope_db_oct: 12 } }, "lpf:1"],
    [{ type: "set_low_source", source: "optical" }, "src_low"], [{ type: "set_high_source", source: "usb_disk" }, "src_high"],
    [{ type: "set_delay", ch: 3, ms: 1 }, "delay:3"], [{ type: "set_delay_unit", unit: "cm" }, "delay_unit"],
    [{ type: "toggle_link", ch: 2 }, "link"], [{ type: "set_route", ch: 3, col: 3, pct: 5 }, "route:3:HL-3"],
    [{ type: "set_sensitivity", level: "20v" }, "sens"],
    [{ type: "toggle_gate" }, "gate_on"],
  ];
  it.each(keyed)("%j uses key %s", (a, key) => {
    expect(planFor(a).map((p) => p.key)).toContain(key);
  });
  it("operations stay direct calls", () => {
    for (const a of [{ type: "preset_save", slot: 1 }, { type: "preset_recall", slot: 1 }, { type: "eq_reset", scope: "all" },
      { type: "noise_gate_get" }] as Action[]) {
      for (const p of planFor(a)) expect(p.key).toBeUndefined();
    }
  });
  it("noise gate threshold is keyed", () => {
    const s = apply(loaded(), { type: "open_dialog", kind: "noise_gate" });
    const a: Action = { type: "noise_gate_set", text: "-80" };
    expect(plan(a, s, reduce(s, a)).map((p) => p.key)).toEqual(["gate_db"]);
  });
  it("labels, scopes and reasons", () => {
    expect(keyLabel("gain:2")).toBe("CH2 gain");
    expect(keyLabel("eq:1:12")).toBe("CH1 EQ band 12");
    expect(keyLabel("master")).toBe("master volume");
    expect(keyLabel("mute:3")).toBe("CH3 mute");
    expect(scopeOf("eq:1:12")).toBe(1);
    expect(scopeOf("master")).toBe("master");
    expect(scopeOf("link")).toBeNull();
    expect(reasonText("TIMEOUT")).toBe("timeout");
    expect(reasonText("NOT_CONNECTED")).toBe("no connection");
    expect(reasonText("OUT_OF_RANGE")).toBe("out of range");
    expect(reasonText("weird")).toBe("error");
  });
});

function rig(over: Record<string, unknown> = {}, transport = "ble") {
  const store = new Store(apply(loaded(), { type: "transport", name: transport }));
  const { io, log } = fakeIo(over);
  const w = new Writer(io, store.dispatch, (m) => store.dispatch({ type: "status", text: m }), { getState: () => store.state });
  store.subscribe((after, a, before) => void w.handle(a, before, after));
  const ws = (key: string, state: string, error: string | null = null) =>
    store.dispatch({ type: "write_state", key, state, pending_count: state === "pending" ? 1 : 0, error });
  return { store, log, ws, w };
}

describe("failed write: one rollback read and the status text", () => {
  it("re-reads the channel exactly once", async () => {
    vi.useFakeTimers();
    const { store, log, ws } = rig({ "channel.read": () => makeChannel(2, { gain_db: -9 }) });
    ws("gain:2", "pending");
    ws("gain:2", "failed", "TIMEOUT");
    await vi.advanceTimersByTimeAsync(10);
    expect(log.filter((l) => l.startsWith("call channel.read "))).toEqual(['call channel.read {"ch":2}']);
    expect(store.state.status_text).toBe("Not applied: CH2 gain (timeout)");
    expect(store.state.channels[1].gain_db).toBe(-9);
    expect(store.state.pending["gain:2"]).toBe("failed");
    await vi.advanceTimersByTimeAsync(2000);
    expect(store.state.pending["gain:2"]).toBeUndefined(); // failed style lasts 2 s
    vi.useRealTimers();
  });
  it("a rollback read that hits a lost link shows a sentence, not NOT_CONNECTED", async () => {
    vi.useFakeTimers();
    const { store, ws } = rig({ "channel.read": () => { throw { code: -32001, message: "NOT_CONNECTED" }; } });
    ws("gain:2", "pending");
    ws("gain:2", "failed", "NOT_CONNECTED");
    await vi.advanceTimersByTimeAsync(10);
    expect(store.state.status_text).toBe("Link lost");
    vi.useRealTimers();
  });
  it("master keys re-read the master", async () => {
    vi.useFakeTimers();
    const { log, ws } = rig();
    ws("master", "failed", "OUT_OF_RANGE");
    await vi.advanceTimersByTimeAsync(10);
    expect(log).toContain("call master.read {}");
    vi.useRealTimers();
  });
});

describe("dropped writes are announced once", () => {
  it("counts them in one message", async () => {
    vi.useFakeTimers();
    const { store, ws } = rig();
    ws("gain:1", "dropped");
    ws("gain:2", "dropped");
    await vi.advanceTimersByTimeAsync(100);
    expect(store.state.status_text).toBe("2 changes discarded (link was down for more than 60 s)");
    vi.useRealTimers();
  });
});

describe("BLE verify read-back (FR-018a)", () => {
  const edit = (store: Store, db: number) => store.dispatch({ type: "set_gain", ch: 2, db });

  it("one channel.read per channel, 1 s after its keys are all applied", async () => {
    vi.useFakeTimers();
    const { store, log, ws } = rig({ "channel.read": () => makeChannel(2, { gain_db: -20 }) });
    edit(store, -20);
    ws("gain:2", "pending");
    store.dispatch({ type: "set_band", ch: 2, band: 3, freq_hz: 50, gain_db: 1, q: 1 });
    ws("eq:2:3", "pending");
    ws("gain:2", "applied");
    await vi.advanceTimersByTimeAsync(1500);
    expect(log.filter((l) => l.startsWith("call channel.read"))).toEqual([]); // eq key still pending
    ws("eq:2:3", "applied");
    await vi.advanceTimersByTimeAsync(900);
    expect(log.filter((l) => l.startsWith("call channel.read"))).toEqual([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(log.filter((l) => l.startsWith("call channel.read"))).toEqual(['call channel.read {"ch":2}']);
    vi.useRealTimers();
  });
  it("a burst of edits on one channel gives one verify read", async () => {
    vi.useFakeTimers();
    const { store, log, ws } = rig({ "channel.read": () => makeChannel(2, { gain_db: -20 }) });
    for (let i = 0; i < 5; i++) {
      edit(store, -10 - i);
      ws("gain:2", "pending");
      ws("gain:2", "applied");
      await vi.advanceTimersByTimeAsync(300);
    }
    await vi.advanceTimersByTimeAsync(1500);
    expect(log.filter((l) => l.startsWith("call channel.read"))).toHaveLength(1);
    vi.useRealTimers();
  });
  it("none over USB", async () => {
    vi.useFakeTimers();
    const { store, log, ws } = rig({}, "usb");
    edit(store, -20);
    ws("gain:2", "pending");
    ws("gain:2", "applied");
    await vi.advanceTimersByTimeAsync(3000);
    expect(log.filter((l) => l.startsWith("call channel.read"))).toEqual([]);
    vi.useRealTimers();
  });
  it("a mismatch takes the amp's value and says so", async () => {
    vi.useFakeTimers();
    const { store, ws } = rig({ "channel.read": () => makeChannel(2, { gain_db: -7 }) });
    edit(store, -20);
    ws("gain:2", "pending");
    ws("gain:2", "applied");
    await vi.advanceTimersByTimeAsync(1200);
    expect(store.state.channels[1].gain_db).toBe(-7);
    expect(store.state.status_text).toBe("Amp shows CH2 gain -7.0 dB");
    expect(store.state.pending["gain:2"]).toBeUndefined(); // no failed style
    vi.useRealTimers();
  });
  it("a field edited again meanwhile keeps its displayed value", async () => {
    vi.useFakeTimers();
    let n = 0;
    const { store, ws } = rig({ "channel.read": () => { if (n++ === 0) edit(store, -30); return makeChannel(2, { gain_db: -7 }); } });
    edit(store, -20);
    ws("gain:2", "pending");
    ws("gain:2", "applied");
    await vi.advanceTimersByTimeAsync(1200);
    expect(store.state.channels[1].gain_db).toBe(-30);
    vi.useRealTimers();
  });
  it("matching values change nothing", async () => {
    vi.useFakeTimers();
    const { store, ws } = rig({ "channel.read": () => makeChannel(2, { gain_db: -20.04 }) });
    edit(store, -20);
    ws("gain:2", "pending");
    ws("gain:2", "applied");
    await vi.advanceTimersByTimeAsync(1200);
    expect(store.state.channels[1].gain_db).toBe(-20);
    expect(store.state.status_text).toBe("");
    vi.useRealTimers();
  });
});

describe("waiting values overlay freshly read channels", () => {
  it("a waiting gain edit survives a channel read", async () => {
    const { store, ws } = rig();
    store.dispatch({ type: "set_gain", ch: 2, db: -25 });
    ws("gain:2", "pending");
    ws("gain:2", "waiting");
    store.dispatch({ type: "channel_loaded", state: makeChannel(2, { gain_db: -7 }) });
    expect(store.state.channels[1].gain_db).toBe(-25);
    ws("gain:2", "applied");
    store.dispatch({ type: "channel_loaded", state: makeChannel(2, { gain_db: -7 }) });
    expect(store.state.channels[1].gain_db).toBe(-7);
  });
});
