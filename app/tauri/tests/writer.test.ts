import { describe, expect, it } from "vitest";
import { reduce } from "../src/store";
import type { Action } from "../src/store";
import { plan, Writer } from "../src/writer";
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
      { method: "xover.set_hpf", params: { ch: 1, freq_hz: 20, slope_db_oct: 36, type: "lr" }, key: "hpf:1" }]);
    expect(planFor({ type: "set_lpf", ch: 3, change: { freq_hz: 3500, type: "bessel" } })).toEqual([
      { method: "xover.set_lpf", params: { ch: 3, freq_hz: 3500, slope_db_oct: 24, type: "bessel" }, key: "lpf:3" }]);
  });
  it("flags and enums go directly", () => {
    expect(planFor({ type: "toggle_mute", ch: 3 })).toEqual([{ method: "channel.set_mute", params: { ch: 3, on: true } }]);
    expect(planFor({ type: "toggle_phase", ch: 6 })).toEqual([{ method: "channel.set_phase", params: { ch: 6, inverted: true } }]);
    expect(planFor({ type: "set_speaker", ch: 5, speaker: "mhf" })).toEqual([
      { method: "channel.set_speaker_type", params: { ch: 5, type: "mhf" } }]);
    expect(planFor({ type: "toggle_master_mute" })).toEqual([{ method: "master.set_mute", params: { on: true } }]);
    expect(planFor({ type: "toggle_pass", ch: 1 })).toEqual([{ method: "eq.set_bypass", params: { ch: 1, on: true } }]);
    expect(planFor({ type: "reset_eq", ch: 1 })).toEqual([{ method: "eq.reset", params: { ch: 1 } }]);
    expect(planFor({ type: "set_low_source", source: "optical" })).toEqual([{ method: "source.set_low", params: { source: "optical" } }]);
    expect(planFor({ type: "set_high_source", source: "usb_disk" })).toEqual([{ method: "source.set_high", params: { source: "usb_disk" } }]);
    expect(planFor({ type: "set_delay_unit", unit: "cm" })).toEqual([{ method: "delay.set_unit", params: { unit: "cm" } }]);
  });
  it("solo sends one channel.solo with the new state", () => {
    const on = loaded();
    expect(planFor({ type: "toggle_solo", ch: 3 }, on)).toEqual([{ method: "channel.solo", params: { ch: 3, on: true } }]);
    const s = reduce(on, { type: "toggle_solo", ch: 3 });
    expect(planFor({ type: "toggle_solo", ch: 3 }, s)).toEqual([{ method: "channel.solo", params: { ch: 3, on: false } }]);
  });
  it("link tick: pass copy first, then the table; untick: table only", () => {
    let s = apply(loaded(), { type: "toggle_pass", ch: 1 });
    expect(planFor({ type: "toggle_link", ch: 2 }, s)).toEqual([
      { method: "eq.set_bypass", params: { ch: 2, on: true } },
      { method: "link.set", params: { groups: [[1, 2]] } }]);
    s = apply(s, { type: "toggle_link", ch: 2 });
    expect(planFor({ type: "toggle_link", ch: 2 }, s)).toEqual([{ method: "link.set", params: { groups: [] } }]);
  });
  it("selection and ignored input plan nothing", () => {
    expect(planFor({ type: "select_ch", ch: 4 })).toEqual([]);
    expect(planFor({ type: "toggle_overlay", ch: 4 })).toEqual([]);
    const dis = reduce(loaded(), { type: "connection", state: "disconnected" });
    expect(plan({ type: "set_gain", ch: 1, db: -3 }, dis, reduce(dis, { type: "set_gain", ch: 1, db: -3 }))).toEqual([]);
  });
});

function fakeIo() {
  const log: string[] = [];
  return {
    log,
    io: {
      call: async (m: string, p: object) => { log.push(`call ${m} ${JSON.stringify(p)}`); return m === "channel.read" ? makeChannel(1) : {}; },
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
    expect(log).toEqual(['call eq.set_bypass {"ch":2,"on":false}', 'call link.set {"groups":[[1,2]]}']);
  });
  it("RST sends eq.reset then re-reads the channel", async () => {
    const { io, log } = fakeIo();
    const got: Action[] = [];
    const w = new Writer(io, (a) => got.push(a), () => undefined);
    const s = loaded();
    const a: Action = { type: "reset_eq", ch: 1 };
    await w.handle(a, s, reduce(s, a));
    expect(log).toEqual(['call eq.reset {"ch":1}', 'call channel.read {"ch":1}']);
    expect(got[0]).toMatchObject({ type: "channel_loaded" });
  });
  it("reports engine errors without throwing", async () => {
    const errors: string[] = [];
    const io = { call: async () => { throw { code: -32004, message: "OUT_OF_RANGE" }; }, coalesced: async () => undefined, flush: async () => null };
    const w = new Writer(io, () => undefined, (m) => errors.push(m));
    const s = loaded();
    const a: Action = { type: "toggle_mute", ch: 1 };
    await w.handle(a, s, reduce(s, a));
    expect(errors[0]).toContain("OUT_OF_RANGE");
  });
});
