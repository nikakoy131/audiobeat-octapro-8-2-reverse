import { describe, expect, it } from "vitest";
import { initialState, linkMembers, reduce } from "../src/store";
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
  it("set_band clamps gain +-12, Q 0.4..15, frequency 19.7..20600", () => {
    const s = reduce(loaded(), { type: "set_band", ch: 1, band: 5, freq_hz: 99999, gain_db: 15, q: 0.1 });
    expect(s.channels[0].eq[4]).toEqual({ band: 5, freq_hz: 20600, gain_db: 12, q: 0.4 });
    const t = reduce(loaded(), { type: "set_band", ch: 1, band: 5, freq_hz: 1, gain_db: -15, q: 99 });
    expect(t.channels[0].eq[4]).toEqual({ band: 5, freq_hz: 19.7, gain_db: -12, q: 15 });
  });
  it("set_hpf/set_lpf merge a partial change and clamp", () => {
    let s = reduce(loaded(), { type: "set_hpf", ch: 1, change: { freq_hz: 5 } });
    expect(s.channels[0].hpf).toEqual({ freq_hz: 19.6, slope_db_oct: 24, type: "lr" });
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
  it("set_speaker shows the original's table frequencies and keeps each filter's slope and type", () => {
    const table: [string, number, number][] = [
      ["hf", 2200, 20600], ["mf", 300, 2200], ["lf", 19.6, 300],
      ["mhf", 600, 20600], ["mlf", 19.6, 1600], ["ff", 19.6, 20600],
    ];
    let s = loaded();
    s = reduce(s, { type: "set_hpf", ch: 3, change: { freq_hz: 123, slope_db_oct: 48, type: "butterworth" } });
    s = reduce(s, { type: "set_lpf", ch: 3, change: { freq_hz: 4567, slope_db_oct: 6, type: "bessel" } });
    for (const [name, hpf, lpf] of table) {
      s = reduce(s, { type: "set_speaker", ch: 3, speaker: name as never });
      expect(s.channels[2].hpf).toEqual({ freq_hz: hpf, slope_db_oct: 48, type: "butterworth" });
      expect(s.channels[2].lpf).toEqual({ freq_hz: lpf, slope_db_oct: 6, type: "bessel" });
    }
  });
  it("the next filter edit after a speaker type starts from the table value", () => {
    let s = reduce(loaded(), { type: "set_speaker", ch: 2, speaker: "mf" });
    s = reduce(s, { type: "set_hpf", ch: 2, change: { slope_db_oct: 36 } });
    expect(s.channels[1].hpf.freq_hz).toBe(300);
    expect(s.channels[1].hpf.slope_db_oct).toBe(36);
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
  it("unticking the selected channel's own box dissolves its whole group", () => {
    let s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "toggle_link", ch: 3 });
    s = reduce(s, { type: "toggle_link", ch: 1 });
    expect(s.groups).toEqual([]);
    expect(reduce(loaded(), { type: "toggle_link", ch: 1 })).toEqual(loaded()); // not in a group: nothing
  });
  it("ticking a channel of another group dissolves that old group (leader = selected channel)", () => {
    let s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "select_ch", ch: 4 }, { type: "toggle_link", ch: 5 });
    expect(s.groups).toEqual([[1, 2], [4, 5]]);
    expect(s.leaders).toEqual([1, 4]);
    s = reduce(s, { type: "toggle_link", ch: 1 });
    expect(s.groups).toEqual([[1, 4, 5]]);
    expect(s.leaders).toEqual([4]); // entry4 = 0x0019, CH2 is free again
  });
  it("editing a group from another selected channel moves the mask to that channel's entry", () => {
    let s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "select_ch", ch: 2 }, { type: "toggle_link", ch: 3 });
    expect(s.groups).toEqual([[1, 2, 3]]);
    expect(s.leaders).toEqual([2]);
    s = reduce(s, { type: "toggle_link", ch: 1 });
    expect(s.groups).toEqual([[2, 3]]);
    expect(s.leaders).toEqual([2]); // entry2 = 0x0006
  });
  it("ticking copies the EQ-pass state only when it differs", () => {
    let s = apply(loaded(), { type: "toggle_pass", ch: 1 }, { type: "toggle_link", ch: 2 });
    expect(s.channels[1].eq_bypass).toBe(true);
    s = apply(loaded(), { type: "toggle_link", ch: 2 });
    expect(s.channels[1].eq_bypass).toBe(false);
  });
  it("members: link row group of the selected channel only", () => {
    const s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "select_ch", ch: 4 });
    expect(linkMembers(s)).toEqual([]);
    expect(linkMembers(reduce(s, { type: "select_ch", ch: 2 }))).toEqual([1]);
  });
});

describe("linked edits are mirrored in the UI (research section 5)", () => {
  const linked = () => apply(loaded(), { type: "toggle_link", ch: 2 });
  it("a gain edit moves the other members by the same delta", () => {
    let s = apply(linked(), { type: "set_gain", ch: 1, db: -3 }); // CH1 was -7 (+4), CH2 -7 -> -3
    expect(s.channels[0].gain_db).toBe(-3);
    expect(s.channels[1].gain_db).toBe(-3);
    s = reduce(s, { type: "set_gain", ch: 2, db: -10 });
    expect(s.channels.map((c) => c.gain_db).slice(0, 3)).toEqual([-10, -10, -7]);
  });
  it("the delta is clamped per channel and unlinked channels never move", () => {
    const s = apply(linked(), { type: "set_gain", ch: 1, db: 0 }, { type: "set_gain", ch: 3, db: -20 });
    expect(s.channels[1].gain_db).toBe(0);
    expect(s.channels[2].gain_db).toBe(-20);
    expect(s.channels[3].gain_db).toBe(-7);
  });
  it("EQ band edits mirror only the changed field; mute, phase and delay are not mirrored", () => {
    let s = apply(loaded(), { type: "set_band", ch: 2, band: 3, freq_hz: 31.5, gain_db: 0, q: 4.2 }, { type: "toggle_link", ch: 2 });
    s = apply(s, { type: "set_band", ch: 1, band: 3, freq_hz: 31.5, gain_db: 2.5, q: 1 });
    expect(s.channels[1].eq[2]).toMatchObject({ gain_db: 2.5, q: 4.2 });
    s = apply(s, { type: "toggle_mute", ch: 1 }, { type: "toggle_phase", ch: 1 }, { type: "set_delay", ch: 1, ms: 1 });
    expect(s.channels[1]).toMatchObject({ muted: false, phase_inverted: false, delay_ms: 0 });
  });
  it("HPF and LPF edits are mirrored", () => {
    const s = apply(linked(), { type: "set_hpf", ch: 1, change: { freq_hz: 80, slope_db_oct: 48 } },
      { type: "set_lpf", ch: 2, change: { freq_hz: 3000 } });
    expect(s.channels[1].hpf).toMatchObject({ freq_hz: 80, slope_db_oct: 48 });
    expect(s.channels[0].lpf.freq_hz).toBe(3000);
  });
});

describe("HPF / LPF mutual clamp (research section 3)", () => {
  it("the HPF stops at the LPF and the LPF at the HPF", () => {
    let s = apply(loaded(), { type: "set_lpf", ch: 1, change: { freq_hz: 12345.67 } });
    s = reduce(s, { type: "set_hpf", ch: 1, change: { freq_hz: 15000 } });
    expect(s.channels[0].hpf.freq_hz).toBe(12345.67);
    s = apply(loaded(), { type: "set_hpf", ch: 1, change: { freq_hz: 3999.9 } }, { type: "set_lpf", ch: 1, change: { freq_hz: 1000 } });
    expect(s.channels[0].lpf.freq_hz).toBe(3999.9);
  });
  it("OFF values: HPF 19.6, LPF 20600", () => {
    const s = apply(loaded(), { type: "set_hpf", ch: 1, change: { freq_hz: 5 } });
    expect(s.channels[0].hpf.freq_hz).toBe(19.6);
    expect(s.channels[0].lpf.freq_hz).toBe(20600);
  });
});

describe("CH button", () => {
  it("select_ch resets the selected band to 1", () => {
    const s = apply(loaded(), { type: "select_band", band: 9 }, { type: "select_ch", ch: 3 });
    expect(s.selected_band).toBe(1);
  });
});

describe("dialogs, route view and session state (feature 003)", () => {
  it("starts with the EQ view, no dialog and the session defaults", () => {
    const s = initialState();
    expect(s.view).toBe("eq");
    expect(s.route_sel).toBeNull();
    expect(s.dialog).toBeNull();
    expect(s.session).toEqual({ bridged: false, sensitivity: "6v", gate_on: true });
    expect(s.engine_version).toBe("");
    expect(s.app_version).toBe("");
    expect(s.master.preset_slot).toBeNull();
  });
  it("the session defaults are restored on every connect", () => {
    let s = apply(loaded(), { type: "set_sensitivity", level: "36v" }, { type: "toggle_gate" });
    expect(s.session).toMatchObject({ sensitivity: "36v", gate_on: false });
    s = apply(s, { type: "connection", state: "disconnected" }, { type: "connection", state: "connected" });
    expect(s.session).toEqual({ bridged: false, sensitivity: "6v", gate_on: true });
  });
  it("Route view toggles by itself, also while disconnected", () => {
    let s = reduce(initialState(), { type: "toggle_route_view" });
    expect(s.view).toBe("route");
    s = reduce(s, { type: "toggle_route_view" });
    expect(s.view).toBe("eq");
  });
  it("select_route_cell needs a connection; null clears it", () => {
    expect(reduce(initialState(), { type: "select_route_cell", sel: { ch: 1, col: 2 } }).route_sel).toBeNull();
    let s = apply(loaded(), { type: "select_route_cell", sel: { ch: 3, col: 5 } });
    expect(s.route_sel).toEqual({ ch: 3, col: 5 });
    s = reduce(s, { type: "select_route_cell", sel: null });
    expect(s.route_sel).toBeNull();
    expect(reduce(loaded(), { type: "select_route_cell", sel: { ch: 0, col: 1 } }).route_sel).toBeNull();
    expect(reduce(loaded(), { type: "select_route_cell", sel: { ch: 1, col: 15 } }).route_sel).toBeNull();
  });
  it("set_route clamps 0..100 and names the crosspoint from the low source and the bank", () => {
    let s = apply(loaded(), { type: "set_route", ch: 3, col: 3, pct: 150 });
    expect(s.channels[2].routing?.levels["HL-3"]).toBe(100);
    s = apply(s, { type: "set_route", ch: 3, col: 3, pct: -4 });
    expect(s.channels[2].routing?.levels["HL-3"]).toBe(0);
    s = apply(s, { type: "set_route", ch: 2, col: 8, pct: 40 });
    expect(s.channels[1].routing?.levels["BT-R"]).toBe(40);
    s = apply(s, { type: "set_low_source", source: "low_level" }, { type: "set_route", ch: 9, col: 1, pct: 25 });
    expect(s.channels[8].routing?.levels["LL-1"]).toBe(25);
    expect(s.channels[8].routing?.levels["HL-1"]).toBe(0);
    // optical and usb audio use the low bank as captured
    s = apply(s, { type: "set_low_source", source: "optical" }, { type: "set_route", ch: 9, col: 2, pct: 5 });
    expect(s.channels[8].routing?.levels["LL-2"]).toBe(5);
  });
  it("set_route is ignored while disconnected and for bad cells", () => {
    const dis = initialState();
    expect(reduce(dis, { type: "set_route", ch: 1, col: 1, pct: 5 })).toBe(dis);
    const s = loaded();
    expect(reduce(s, { type: "set_route", ch: 0, col: 1, pct: 5 })).toBe(s);
    expect(reduce(s, { type: "set_route", ch: 1, col: 15, pct: 5 })).toBe(s);
  });
  it("open_dialog / close_dialog / dialog_update", () => {
    let s = apply(initialState(), { type: "open_dialog", kind: "bridge" });
    expect(s.dialog).toEqual({ kind: "bridge", pending: false });
    s = reduce(s, { type: "dialog_update", patch: { pending: true } });
    expect(s.dialog).toEqual({ kind: "bridge", pending: true });
    s = reduce(s, { type: "close_dialog" });
    expect(s.dialog).toBeNull();
    s = reduce(loaded(), { type: "open_dialog", kind: "save" });
    expect(s.dialog).toEqual({ kind: "save", message: null, busy: false });
    s = apply(loaded(), { type: "set_sensitivity", level: "20v" }, { type: "open_dialog", kind: "bridge" });
    expect(s.dialog).toEqual({ kind: "bridge", pending: false });
    s = apply(loaded(), { type: "open_dialog", kind: "option_menu" });
    expect(s.dialog).toEqual({ kind: "option_menu", sub: null });
  });
  it("noise gate dialog starts with the last read threshold as one decimal", () => {
    let s = apply(loaded(), { type: "master_loaded", master: { volume_db: 0, noise_gate_db: -88 } });
    s = reduce(s, { type: "open_dialog", kind: "noise_gate" });
    expect(s.dialog).toEqual({ kind: "noise_gate", text: "-88.0", message: null });
  });
  it("sensitivity, gate on/off and noise gate set change the session / master", () => {
    let s = apply(loaded(), { type: "set_sensitivity", level: "20v" }, { type: "toggle_gate" });
    expect(s.session).toMatchObject({ sensitivity: "20v", gate_on: false });
    s = apply(s, { type: "open_dialog", kind: "noise_gate" }, { type: "noise_gate_set", text: "-80" });
    expect(s.master.noise_gate_db).toBe(-80);
    expect(s.dialog).toMatchObject({ kind: "noise_gate", text: "-80.0" });
    s = reduce(s, { type: "noise_gate_set", text: "5" });
    expect(s.master.noise_gate_db).toBe(0); // clamped
    const same = reduce(s, { type: "noise_gate_set", text: "x" });
    expect(same).toBe(s); // invalid: nothing changes
    expect(reduce(initialState(), { type: "set_sensitivity", level: "36v" }).session.sensitivity).toBe("6v");
  });
  it("bridge_ok applies the pending box, clears links and closes; unchanged only closes", () => {
    let s = apply(loaded(), { type: "toggle_link", ch: 2 }, { type: "open_dialog", kind: "bridge" },
      { type: "dialog_update", patch: { pending: true } });
    expect(s.groups).toEqual([[1, 2]]);
    s = reduce(s, { type: "bridge_ok" });
    expect(s.session.bridged).toBe(true);
    expect(s.groups).toEqual([]);
    expect(s.dialog).toBeNull();
    const t = apply(s, { type: "open_dialog", kind: "bridge" }, { type: "bridge_ok" });
    expect(t.session.bridged).toBe(true);
    expect(t.dialog).toBeNull();
  });
  it("preset save sets the active slot, recall clears the links, both close the dialog", () => {
    let s = apply(loaded(), { type: "open_dialog", kind: "save" }, { type: "preset_save", slot: 3 });
    expect(s.master.preset_slot).toBe(3);
    expect(s.dialog).toBeNull();
    s = apply(s, { type: "toggle_link", ch: 2 }, { type: "open_dialog", kind: "load" }, { type: "preset_recall", slot: 2 });
    expect(s.groups).toEqual([]);
    expect(s.dialog).toBeNull();
    expect(reduce(initialState(), { type: "preset_save", slot: 1 }).master.preset_slot).toBeNull();
  });
  it("export and import mark the dialog busy; progress and results are shown", () => {
    let s = apply(loaded(), { type: "open_dialog", kind: "save" }, { type: "preset_export" });
    expect(s.dialog).toEqual({ kind: "save", message: null, busy: true });
    s = reduce(s, { type: "progress", done: 30, total: 358 });
    expect(s.dialog).toMatchObject({ message: "30 / 358" });
    s = reduce(s, { type: "dialog_update", patch: { message: "Exported 2387 bytes", busy: false } });
    expect(s.dialog).toEqual({ kind: "save", message: "Exported 2387 bytes", busy: false });
  });
  it("eq_reset closes the dialog", () => {
    const s = apply(loaded(), { type: "open_dialog", kind: "eq_reset" }, { type: "eq_reset", scope: "all" });
    expect(s.dialog).toBeNull();
  });
  it("engine-calling actions are ignored while disconnected; an open dialog survives a reconnect", () => {
    let s = apply(loaded(), { type: "open_dialog", kind: "bridge" }, { type: "connection", state: "disconnected" });
    expect(s.dialog).toEqual({ kind: "bridge", pending: false });
    const dis = s;
    for (const a of [
      { type: "bridge_ok" }, { type: "preset_save", slot: 1 }, { type: "preset_recall", slot: 1 },
      { type: "toggle_gate" }, { type: "eq_reset", scope: "all" }, { type: "preset_export" },
    ] as const) expect(reduce(dis, a)).toBe(dis);
    s = apply(s, { type: "connection", state: "connected" });
    expect(s.dialog).toMatchObject({ kind: "bridge" });
    expect(reduce(s, { type: "toggle_gate" }).session.gate_on).toBe(false);
  });
  it("engine and app versions are stored", () => {
    const s = apply(initialState(), { type: "engine_info", engine_version: "1.2" }, { type: "app_info", app_version: "0.1.0" });
    expect(s.engine_version).toBe("1.2");
    expect(s.app_version).toBe("0.1.0");
  });
  it("master_loaded and refreshed update preset slot, noise gate and channels", () => {
    let s = apply(loaded(), { type: "master_loaded", master: { volume_db: -3, preset_slot: 4, noise_gate_db: -70 } });
    expect(s.master).toMatchObject({ volume_db: -3, preset_slot: 4, noise_gate_db: -70 });
    s = reduce(s, { type: "refreshed", master: { volume_db: -3, preset_slot: 2 },
      channels: Array.from({ length: 10 }, (_, i) => makeChannel(i + 1, { gain_db: -9 })) });
    expect(s.channels[0].gain_db).toBe(-9);
    expect(s.master.preset_slot).toBe(2);
    expect(s.delay_unit).toBe("ms");
  });
  it("loaded carries the routing rows", () => {
    expect(loaded().channels[2].routing?.levels["HL-3"]).toBe(100);
  });
});

describe("feature 007: link, pending writes and progressive loading", () => {
  it("write_state tracks pending / waiting / failed keys and drops applied ones", () => {
    let s = loaded();
    s = reduce(s, { type: "write_state", key: "gain:2", state: "pending", pending_count: 1 });
    s = reduce(s, { type: "write_state", key: "master", state: "waiting", pending_count: 2 });
    expect(s.pending).toEqual({ "gain:2": "pending", master: "waiting" });
    expect(s.pending_count).toBe(2);
    s = reduce(s, { type: "write_state", key: "gain:2", state: "failed", pending_count: 1, error: "TIMEOUT" });
    expect(s.pending["gain:2"]).toBe("failed");
    s = reduce(s, { type: "write_clear", key: "gain:2" });
    s = reduce(s, { type: "write_state", key: "master", state: "applied", pending_count: 0 });
    expect(s.pending).toEqual({});
    expect(s.pending_count).toBe(0);
  });
  it("write_clear only clears failed keys", () => {
    let s = reduce(loaded(), { type: "write_state", key: "gain:2", state: "pending", pending_count: 1 });
    s = reduce(s, { type: "write_clear", key: "gain:2" });
    expect(s.pending["gain:2"]).toBe("pending");
  });
  it("edits on a channel that is not read yet are ignored", () => {
    let s = reduce(loaded(), { type: "load_begin" });
    expect(s.loaded.every((l) => !l)).toBe(true);
    const before = s;
    for (const a of [{ type: "set_gain", ch: 3, db: -1 }, { type: "toggle_mute", ch: 3 }, { type: "toggle_pass", ch: 3 },
      { type: "set_band", ch: 3, band: 1, freq_hz: 20, gain_db: 1, q: 1 }, { type: "set_route", ch: 3, col: 3, pct: 4 }] as const) {
      expect(reduce(s, a)).toBe(before);
    }
    s = reduce(s, { type: "channel_loaded", state: makeChannel(3) });
    expect(s.loaded[2]).toBe(true);
    expect(reduce(s, { type: "set_gain", ch: 3, db: -1 }).channels[2].gain_db).toBe(-1);
    expect(reduce(s, { type: "set_gain", ch: 4, db: -1 })).toBe(s);
  });
  it("the master and the link row are not blocked while channels load", () => {
    const s = reduce(loaded(), { type: "load_begin" });
    expect(reduce(s, { type: "set_master", db: -3 }).master.volume_db).toBe(-3);
  });
  it("loaded, refreshed and a new connect set the loaded flags", () => {
    let s = loaded();
    expect(s.loaded.every(Boolean)).toBe(true);
    s = reduce(s, { type: "connection", state: "disconnected" });
    s = reduce(s, { type: "connection", state: "connected" });
    expect(s.loaded.some(Boolean)).toBe(false);
    s = reduce(s, { type: "refreshed", channels: Array.from({ length: 10 }, (_, i) => makeChannel(i + 1)) });
    expect(s.loaded.every(Boolean)).toBe(true);
  });
  it("link stats, reconnecting and transport are stored; reapply replays edits", () => {
    let s = loaded();
    s = reduce(s, { type: "transport", name: "ble" });
    s = reduce(s, { type: "reconnecting", attempt: 3 });
    expect(s).toMatchObject({ transport: "ble", reconnecting: 3 });
    s = reduce(s, { type: "connection", state: "connected" });
    expect(s.reconnecting).toBeNull();
    s = reduce(s, { type: "reapply", actions: [{ type: "set_gain", ch: 2, db: -12 }] });
    expect(s.channels[1].gain_db).toBe(-12);
  });
  it("amp values patch a channel or the master without a write", () => {
    let s = reduce(loaded(), { type: "amp_channel", ch: 2, patch: { gain_db: -3 } });
    expect(s.channels[1].gain_db).toBe(-3);
    s = reduce(s, { type: "amp_master", patch: { volume_db: -9 } });
    expect(s.master.volume_db).toBe(-9);
  });
});

describe("stale values after a lost link (FR-029)", () => {
  it("a drop marks every channel unloaded until it is read again", () => {
    let s = loaded();
    expect(s.loaded.every(Boolean)).toBe(true);
    s = reduce(s, { type: "connection", state: "disconnected" });
    expect(s.loaded.some(Boolean)).toBe(false);
    expect(s.channels[0].gain_db).toBe(loaded().channels[0].gain_db); // values stay, but are marked
    s = reduce(s, { type: "connection", state: "connected" });
    s = reduce(s, { type: "channel_loaded", state: makeChannel(2) });
    expect(s.loaded.filter(Boolean)).toHaveLength(1);
    expect(s.loaded[1]).toBe(true);
  });
  it("a repeated disconnected event keeps the marks and ignores edits", () => {
    let s = reduce(loaded(), { type: "connection", state: "disconnected" });
    const before = s.channels[2].gain_db;
    s = reduce(s, { type: "set_gain", ch: 3, db: -30 });
    expect(s.channels[2].gain_db).toBe(before);
  });
});

describe("connection UX state (feature 009)", () => {
  const err = { code: -32002, name: "DEVICE_NOT_FOUND", reason: null, detail: "none", at: 5 };
  it("defaults", () => {
    const s = initialState();
    expect(s.usb_devices).toEqual({ count: null, missing: false });
    expect(s.conn_log).toEqual([]);
    expect(s.platform).toBeNull();
    expect(s.conn_error).toBeNull();
    expect(s.conn_quiet).toBe(false);
    expect(s.conn_blocked).toBe(false);
    expect(s.ble_device).toBeNull();
  });
  it("conn_error is set by its action and cleared on connect success", () => {
    let s = reduce(initialState(), { type: "conn_error", error: err });
    expect(s.conn_error).toEqual(err);
    s = reduce(s, { type: "conn_quiet", quiet: true });
    expect(s.conn_quiet).toBe(true);
    s = reduce(s, { type: "connection", state: "connected" });
    expect(s.conn_error).toBeNull();
    expect(s.conn_quiet).toBe(false);
  });
  it("simple setters", () => {
    let s = reduce(initialState(), { type: "usb_devices", count: 2, missing: false });
    s = reduce(s, { type: "ble_device", device: { name: "AB OctaPro BLE", address: "00:00:5E:00:53:01" } });
    s = reduce(s, { type: "platform", name: "linux" });
    s = reduce(s, { type: "conn_blocked", blocked: true });
    expect(s).toMatchObject({ usb_devices: { count: 2, missing: false }, platform: "linux", conn_blocked: true });
    expect(s.ble_device?.name).toBe("AB OctaPro BLE");
  });
  it("conn_log keeps the last 50 lines", () => {
    let s = initialState();
    for (let i = 0; i < 60; i++) s = reduce(s, { type: "conn_log", line: { at: i, kind: "usb", name: "X", detail: String(i) } });
    expect(s.conn_log).toHaveLength(50);
    expect(s.conn_log[0].detail).toBe("10");
    expect(s.conn_log[49].detail).toBe("59");
  });
  it("open_dialog connection with auto_scan ticks Bluetooth and starts a scan", () => {
    const s = reduce(initialState(), { type: "open_dialog", kind: "connection", auto_scan: true });
    expect(s.dialog).toMatchObject({ kind: "connection", transport: "ble", auto_scan: true, show_all: false, scanned: false });
    const plain = reduce(initialState(), { type: "open_dialog", kind: "connection" });
    expect(plain.dialog).toMatchObject({ auto_scan: false });
  });
  it("dialog_update of show_all keeps the selection", () => {
    let s = reduce(initialState(), { type: "open_dialog", kind: "connection" });
    s = reduce(s, { type: "dialog_update", patch: { selected: 2 } });
    s = reduce(s, { type: "dialog_update", patch: { show_all: true } });
    expect(s.dialog).toMatchObject({ show_all: true, selected: 2 });
  });
});
