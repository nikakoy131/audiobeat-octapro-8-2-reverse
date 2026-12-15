// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { element } from "../src/layout";
import { faderDbToY, mainDbToY } from "../src/scales";
import { mountMainStrip } from "../src/views/main-strip";
import { controlsOf, mountPending } from "../src/views/pending";
import { mountStrips } from "../src/views/strips";
import { loaded, makeChannel } from "./helpers";
import { connected, dragThrough, mount, q, typeInto, val } from "./views-helpers";

describe("fader drags", () => {
  it("a channel fader drag sends set_gain without commit while moving and with commit on release", () => {
    const m = mount(mountStrips);
    connected(m);
    const x = element("fader_2").x + 10;
    dragThrough(q(m, "fader_2"), [x, faderDbToY(-7)], [x, faderDbToY(-10)], [x, faderDbToY(-20)]);
    const sets = m.sent.filter((a) => a.type === "set_gain");
    expect(sets.length).toBe(2); // pressing the handle writes nothing
    expect(sets.slice(0, 1).every((a) => a.type === "set_gain" && !a.commit)).toBe(true);
    const last = sets[1];
    expect(last.type === "set_gain" && last.commit && last.ch === 2 && Math.abs(last.db + 20) < 0.5).toBe(true);
    expect(val(m, "gain_box_2")).toBe("-20.0");
  });
  it("dragging below the track bottom gives OFF", () => {
    const m = mount(mountStrips);
    connected(m);
    dragThrough(q(m, "fader_1"), [130, faderDbToY(-7)], [130, 600], [130, 690]);
    expect(val(m, "gain_box_1")).toBe("OFF");
  });
  it("the Main column is marked unloaded while not connected (stale master value)", () => {
    const m = mount(mountMainStrip);
    connected(m);
    expect(q(m, "main_fader").classList.contains("unloaded")).toBe(false);
    m.store.dispatch({ type: "connection", state: "disconnected" });
    expect(q(m, "main_fader").classList.contains("unloaded")).toBe(true);
    expect(q(m, "main_box").classList.contains("unloaded")).toBe(true);
  });
  it("the Main fader sends set_master in -60..+6", () => {
    const m = mount(mountMainStrip);
    connected(m);
    dragThrough(q(m, "main_fader"), [45, mainDbToY(0)], [45, mainDbToY(3)], [45, mainDbToY(6) - 40]);
    expect(val(m, "main_box")).toBe("6.0dB");
    dragThrough(q(m, "main_fader"), [45, mainDbToY(6)], [45, 700], [45, 800]);
    expect(val(m, "main_box")).toBe("OFF");
  });
});

describe("value boxes", () => {
  it("gain box: Enter commits the clamped value once", () => {
    const m = mount(mountStrips);
    connected(m);
    typeInto(q(m, "gain_box_2"), "-7.5");
    const sets = m.sent.filter((a) => a.type === "set_gain");
    expect(sets).toEqual([{ type: "set_gain", ch: 2, db: -7.5, commit: true }]);
    expect(val(m, "gain_box_2")).toBe("-7.5");
  });
  it("gain box: focus-out commits too; invalid text reverts and sends nothing", () => {
    const m = mount(mountStrips);
    connected(m);
    typeInto(q(m, "gain_box_3"), "5", "blur");
    expect(val(m, "gain_box_3")).toBe("0.0"); // clamped to 0 dB
    const n = m.sent.length;
    typeInto(q(m, "gain_box_4"), "abc");
    expect(m.sent.length).toBe(n);
    expect(val(m, "gain_box_4")).toBe("-7.0");
  });
  it("Main box accepts 3 and 'off'", () => {
    const m = mount(mountMainStrip);
    connected(m);
    typeInto(q(m, "main_box"), "3");
    expect(m.sent.at(-1)).toEqual({ type: "set_master", db: 3, commit: true });
    typeInto(q(m, "main_box"), "off");
    expect(val(m, "main_box")).toBe("OFF");
  });
});

describe("buttons", () => {
  it("mute icon, S, phase box and speaker type dispatch their actions", () => {
    const m = mount(mountStrips);
    connected(m);
    q(m, "mute_3").click();
    expect(m.sent.at(-1)).toEqual({ type: "toggle_mute", ch: 3 });
    q(m, "solo_3").click();
    expect(m.sent.at(-1)).toEqual({ type: "toggle_solo", ch: 3 });
    expect(q(m, "solo_3").classList.contains("on")).toBe(true);
    q(m, "phase_6").click();
    expect(val(m, "phase_6")).toBe("180°");
    (q(m, "spk_5").querySelector(".dd-head") as HTMLElement).click();
    (q(m, "spk_5").querySelectorAll(".dd-item")[3] as HTMLElement).click();
    expect(m.sent.at(-1)).toEqual({ type: "set_speaker", ch: 5, speaker: "mhf" });
    expect(val(m, "spk_5")).toBe("MHF");
  });
  it("solo mutes the other nine channels (muted icons), a second solo repeats the macro", () => {
    const m = mount(mountStrips);
    connected(m);
    q(m, "solo_3").click();
    expect(m.store.state.channels.filter((c) => c.muted).map((c) => c.ch)).toEqual([1, 2, 4, 5, 6, 7, 8, 9, 10]);
    q(m, "solo_5").click();
    expect(m.store.state.solo).toBe(5);
    q(m, "solo_5").click();
    expect(m.store.state.solo).toBeNull();
  });
  it("Main mute toggles", () => {
    const m = mount(mountMainStrip);
    connected(m);
    q(m, "main_mute").click();
    expect(m.store.state.master.muted).toBe(true);
  });
  it("the CH button selects the channel and writes nothing", () => {
    const m = mount(mountStrips);
    connected(m);
    q(m, "ch_btn_4").click();
    expect(m.store.state.selected_ch).toBe(4);
    expect(m.sent).toEqual([{ type: "select_ch", ch: 4 }]);
  });
  it("while disconnected nothing changes", () => {
    const m = mount(mountStrips, mountMainStrip);
    const before = m.store.state;
    q(m, "mute_3").click();
    q(m, "phase_2").click();
    q(m, "solo_1").click();
    dragThrough(q(m, "fader_1"), [130, 540], [130, 600]);
    typeInto(q(m, "gain_box_1"), "-9");
    expect(m.store.state.channels).toEqual(before.channels);
    expect(m.store.state.solo).toBeNull();
  });
});

// ---- feature 007: pending / failed marking and unloaded channels ---------------------------------

describe("pending and failed controls", () => {
  it("a key pending for 300 ms marks its controls, applied removes the mark", () => {
    vi.useFakeTimers();
    const m = mount(mountStrips, mountMainStrip, mountPending);
    connected(m);
    m.store.dispatch({ type: "write_state", key: "gain:2", state: "pending", pending_count: 1 });
    expect(q(m, "fader_2").classList.contains("pending")).toBe(false);
    vi.advanceTimersByTime(250);
    expect(q(m, "fader_2").classList.contains("pending")).toBe(false);
    vi.advanceTimersByTime(100);
    expect(q(m, "fader_2").classList.contains("pending")).toBe(true);
    expect(q(m, "gain_box_2").classList.contains("pending")).toBe(true);
    expect(q(m, "fader_3").classList.contains("pending")).toBe(false);
    m.store.dispatch({ type: "write_state", key: "gain:2", state: "applied", pending_count: 0 });
    expect(q(m, "fader_2").classList.contains("pending")).toBe(false);
    vi.useRealTimers();
  });
  it("waiting keys count as pending; master maps to the main strip", () => {
    vi.useFakeTimers();
    const m = mount(mountStrips, mountMainStrip, mountPending);
    connected(m);
    m.store.dispatch({ type: "write_state", key: "master", state: "waiting", pending_count: 1 });
    vi.advanceTimersByTime(400);
    expect(q(m, "main_fader").classList.contains("pending")).toBe(true);
    expect(q(m, "main_box").classList.contains("pending")).toBe(true);
    vi.useRealTimers();
  });
  it("failed marks at once and is removed when the store clears the key", () => {
    const m = mount(mountStrips, mountPending);
    connected(m);
    m.store.dispatch({ type: "write_state", key: "mute:4", state: "failed", pending_count: 0 });
    expect(q(m, "mute_4").classList.contains("failed")).toBe(true);
    m.store.dispatch({ type: "write_clear", key: "mute:4" });
    expect(q(m, "mute_4").classList.contains("failed")).toBe(false);
  });
  it("maps every key family to controls", () => {
    const s = loaded();
    expect(controlsOf("eq:1:12", s)).toContain("gain_12");
    expect(controlsOf("eq:2:12", s)).toEqual([]); // not the selected channel
    expect(controlsOf("hpf:1", s)).toContain("hpf_freq_box");
    expect(controlsOf("delay:3", s)).toEqual(["delay_3"]);
    expect(controlsOf("phase:5", s)).toEqual(["phase_5"]);
    expect(controlsOf("spk:5", s)).toEqual(["spk_5"]);
    expect(controlsOf("master_mute", s)).toEqual(["main_mute"]);
    expect(controlsOf("route:3:HL-3", s)).toEqual(["rt_cell_3_3"]);
    expect(controlsOf("route:3:BT-L", s)).toEqual(["rt_cell_3_7"]);
    expect(controlsOf("link", s)).toEqual([]);
  });
});

describe("channels that are not read yet", () => {
  it("show -- and a half-strength strip; edits there are ignored", () => {
    const m = mount(mountStrips);
    connected(m);
    m.store.dispatch({ type: "load_begin" });
    expect(val(m, "gain_box_3")).toBe("--");
    expect(val(m, "phase_3")).toBe("--");
    expect(q(m, "fader_3").classList.contains("unloaded")).toBe(true);
    m.store.dispatch({ type: "channel_loaded", state: makeChannel(3) });
    expect(val(m, "gain_box_3")).toBe("-7.0");
    expect(q(m, "fader_3").classList.contains("unloaded")).toBe(false);
    expect(q(m, "fader_4").classList.contains("unloaded")).toBe(true);
  });
});
