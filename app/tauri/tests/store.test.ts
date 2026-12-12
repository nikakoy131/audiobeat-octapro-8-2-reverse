import { describe, expect, it } from "vitest";
import { initialState, reduce } from "../src/store";
import { apply, loaded, makeChannel } from "./helpers";

describe("connection and loading", () => {
  it("starts disconnected with defaults", () => {
    const s = initialState();
    expect(s.connection).toBe("disconnected");
    expect(s.user_disconnected).toBe(false);
    expect(s.selected_ch).toBe(1);
    expect(s.selected_band).toBe(1);
    expect(s.master.high_source).toBe("bluetooth");
    expect(s.delay_unit).toBe("ms");
    expect(s.channels).toHaveLength(10);
  });
  it("loaded resets the session-only values (research C8) and maps null bypass to off", () => {
    let s = loaded();
    s = apply(s, { type: "toggle_master_mute" }, { type: "set_delay_unit", unit: "cm" },
      { type: "set_high_source", source: "usb_disk" }, { type: "toggle_pass", ch: 2 },
      { type: "toggle_link", ch: 2 }, { type: "toggle_solo", ch: 3 });
    expect(s.master.muted).toBe(true);
    s = reduce(s, { type: "loaded", master: { volume_db: -5 },
      channels: Array.from({ length: 10 }, (_, i) => makeChannel(i + 1)) });
    expect(s.master).toMatchObject({ muted: false, high_source: "bluetooth", volume_db: -5 });
    expect(s.delay_unit).toBe("ms");
    expect(s.groups).toEqual([]);
    expect(s.solo).toBeNull();
    expect(s.channels.every((c) => c.eq_bypass === false)).toBe(true);
  });
  it("user disconnect stops retries until the user connects again", () => {
    let s = loaded();
    s = reduce(s, { type: "user_disconnect" });
    expect(s).toMatchObject({ connection: "disconnected", user_disconnected: true });
    s = reduce(s, { type: "user_connect" });
    expect(s.user_disconnected).toBe(false);
  });
  it("knob events update the volume and the low source (not unknown)", () => {
    let s = loaded();
    s = reduce(s, { type: "knob", volume_db: -12, source_name: "optical" });
    expect(s.master.volume_db).toBe(-12);
    expect(s.master.low_source).toBe("optical");
    s = reduce(s, { type: "knob", volume_db: -11, source_name: "unknown" });
    expect(s.master.low_source).toBe("optical");
  });
  it("input is ignored unless connected", () => {
    const s = reduce(loaded(), { type: "connection", state: "disconnected" });
    const after = apply(s, { type: "set_gain", ch: 1, db: -20 }, { type: "select_ch", ch: 4 },
      { type: "toggle_mute", ch: 1 }, { type: "set_master", db: 3 });
    expect(after).toEqual(s);
  });
  it("device selection is kept for the next connect", () => {
    const s = reduce(reduce(loaded(), { type: "connection", state: "disconnected" }),
      { type: "set_device", index: 1 });
    expect(s.device_index).toBe(1);
  });
});

describe("level actions clamp and snap", () => {
  it("set_gain clamps to -60..0 and snaps 0.1", () => {
    const g = (db: number) => reduce(loaded(), { type: "set_gain", ch: 2, db }).channels[1].gain_db;
    expect(g(-20.04)).toBe(-20);
    expect(g(4)).toBe(0);
    expect(g(-99)).toBe(-60);
  });
  it("set_master clamps to -60..+6", () => {
    const m = (db: number) => reduce(loaded(), { type: "set_master", db }).master.volume_db;
    expect(m(3.04)).toBe(3);
    expect(m(12)).toBe(6);
    expect(m(-100)).toBe(-60);
  });
  it("set_delay clamps to 0..20.01", () => {
    const d = (ms: number) => reduce(loaded(), { type: "set_delay", ch: 1, ms }).channels[0].delay_ms;
    expect(d(25)).toBe(20.01);
    expect(d(-1)).toBe(0);
    expect(d(1.5)).toBe(1.5);
  });
  it("set_band clamps gain +-12, Q 0.4..20, frequency 20..20600", () => {
    const s = reduce(loaded(), { type: "set_band", ch: 1, band: 5, freq_hz: 99999, gain_db: 15, q: 0.1 });
    expect(s.channels[0].eq[4]).toEqual({ band: 5, freq_hz: 20600, gain_db: 12, q: 0.4 });
    const t = reduce(loaded(), { type: "set_band", ch: 1, band: 5, freq_hz: 1, gain_db: -15, q: 99 });
    expect(t.channels[0].eq[4]).toEqual({ band: 5, freq_hz: 20, gain_db: -12, q: 20 });
  });
  it("set_hpf/set_lpf merge a partial change and clamp", () => {
    let s = reduce(loaded(), { type: "set_hpf", ch: 1, change: { freq_hz: 5 } });
    expect(s.channels[0].hpf).toEqual({ freq_hz: 20, slope_db_oct: 24, type: "lr" });
    s = reduce(s, { type: "set_lpf", ch: 1, change: { freq_hz: 99999, type: "bessel", slope_db_oct: 36 } });
    expect(s.channels[0].lpf).toEqual({ freq_hz: 20600, slope_db_oct: 36, type: "bessel" });
  });
});

describe("flags, speaker, selection", () => {
  it("toggle_mute, toggle_phase, set_speaker, toggle_pass", () => {
    const s = apply(loaded(), { type: "toggle_mute", ch: 3 }, { type: "toggle_phase", ch: 6 },
      { type: "set_speaker", ch: 5, speaker: "mhf" }, { type: "toggle_pass", ch: 1 });
    expect(s.channels[2].muted).toBe(true);
    expect(s.channels[5].phase_inverted).toBe(true);
    expect(s.channels[4].speaker_type).toBe(4);
    expect(s.channels[0].eq_bypass).toBe(true);
    expect(reduce(s, { type: "toggle_mute", ch: 3 }).channels[2].muted).toBe(false);
  });
  it("selection and overlays change no value", () => {
    const s = apply(loaded(), { type: "select_ch", ch: 5 }, { type: "select_band", band: 12 },
      { type: "toggle_overlay", ch: 3 }, { type: "toggle_overlay", ch: 1 });
    expect(s).toMatchObject({ selected_ch: 5, selected_band: 12, overlay: [1, 3] });
    expect(reduce(s, { type: "toggle_overlay", ch: 3 }).overlay).toEqual([1]);
  });
  it("selecting a marker also selects its channel (marker k = CH k)", () => {
    const s = reduce(loaded(), { type: "select_marker", k: 7 });
    expect(s.selected_ch).toBe(7);
  });
  it("master mute and sources are session values", () => {
    const s = apply(loaded(), { type: "toggle_master_mute" }, { type: "set_low_source", source: "usb_audio" },
      { type: "set_high_source", source: "usb_disk" }, { type: "set_delay_unit", unit: "inch" });
    expect(s.master).toMatchObject({ muted: true, low_source: "usb_audio", high_source: "usb_disk" });
    expect(s.delay_unit).toBe("inch");
  });
  it("a re-read replaces one channel", () => {
    const s = reduce(loaded(), { type: "channel_loaded", state: makeChannel(2, { gain_db: -33 }) });
    expect(s.channels[1].gain_db).toBe(-33);
  });
});

describe("solo (macro, spec edge cases)", () => {
  it("solo on mutes every other channel, solo off unmutes them", () => {
    let s = reduce(loaded(), { type: "toggle_solo", ch: 3 });
    expect(s.solo).toBe(3);
    expect(s.channels.map((c) => c.muted)).toEqual([true, true, false, true, true, true, true, true, true, true]);
    s = reduce(s, { type: "toggle_solo", ch: 3 });
    expect(s.solo).toBeNull();
    expect(s.channels.every((c) => !c.muted)).toBe(true);
  });
  it("soloing a second channel repeats the macro for the new channel as is", () => {
    const s = apply(loaded(), { type: "toggle_solo", ch: 3 }, { type: "toggle_solo", ch: 5 });
    expect(s.solo).toBe(5);
    expect(s.channels[2].muted).toBe(true); // CH3 is now muted by the new macro
    expect(s.channels[4].muted).toBe(true); // the macro never touches the soloed channel itself
  });
});

describe("link groups (research C10)", () => {
  it("ticking adds to the selected channel's group; unticking removes", () => {
    let s = reduce(loaded(), { type: "toggle_link", ch: 2 });
    expect(s.groups).toEqual([[1, 2]]);
    s = reduce(s, { type: "toggle_link", ch: 3 });
    expect(s.groups).toEqual([[1, 2, 3]]);
    s = reduce(s, { type: "toggle_link", ch: 3 });
    expect(s.groups).toEqual([[1, 2]]);
    s = reduce(s, { type: "toggle_link", ch: 2 });
    expect(s.groups).toEqual([]);
  });
  it("the selected channel's own box is fixed", () => {
    const s = loaded();
    expect(reduce(s, { type: "toggle_link", ch: 1 })).toEqual(s);
  });
  it("groups never overlap: a channel moves from its old group", () => {
    let s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "select_ch", ch: 5 },
      { type: "toggle_link", ch: 2 });
    expect(s.groups).toEqual([[2, 5]]);
    s = reduce(s, { type: "toggle_link", ch: 6 });
    expect(s.groups).toEqual([[2, 5, 6]]);
  });
});
