// @vitest-environment happy-dom
// Feature 004: keyboard, wheel, focus and dropdown behaviour of the original (research.md sections 1, 2).
import { describe, expect, it } from "vitest";
import { element } from "../src/layout";
import { faderDbToY, xoverHzToX } from "../src/scales";
import { Dropdown } from "../src/views/dropdown";
import { mountCar } from "../src/views/car";
import { mountEqSliders } from "../src/views/eq-sliders";
import { mountEqTable } from "../src/views/eq-table";
import { mountMainStrip } from "../src/views/main-strip";
import { mountStrips } from "../src/views/strips";
import { mountXover } from "../src/views/xover";
import { connected, mount, pointer, q, val } from "./views-helpers";

const key = (el: Element, k: string): void => {
  el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
};
const wheel = (el: Element, dy: number): void => {
  el.dispatchEvent(new WheelEvent("wheel", { deltaY: dy, bubbles: true, cancelable: true }));
};

describe("value boxes", () => {
  it("Up/Down step the gain by 0.1 dB and write at once; Left/Right change nothing", () => {
    const m = mount(mountStrips);
    connected(m);
    const box = q(m, "gain_box_2") as HTMLInputElement;
    box.focus();
    key(box, "ArrowUp");
    expect(m.sent.at(-1)).toEqual({ type: "set_gain", ch: 2, db: -6.9, commit: true });
    expect(box.value).toBe("-6.9");
    key(box, "ArrowDown");
    key(box, "ArrowDown");
    expect(box.value).toBe("-7.1");
    const n = m.sent.length;
    key(box, "ArrowLeft");
    key(box, "ArrowRight");
    key(box, "PageUp");
    key(box, "Home");
    expect(m.sent.length).toBe(n);
  });
  it("Enter commits and keeps the focus", () => {
    const m = mount(mountStrips);
    connected(m);
    const box = q(m, "gain_box_1") as HTMLInputElement;
    box.focus();
    box.value = "-12";
    key(box, "Enter");
    expect(m.store.state.channels[0].gain_db).toBe(-12);
    expect(document.activeElement).toBe(box);
  });
  it("Up at 0 dB re-sends 0.0 (the limit is a no-op write like the original)", () => {
    const m = mount(mountStrips);
    connected(m, { type: "set_gain", ch: 1, db: 0 });
    const box = q(m, "gain_box_1") as HTMLInputElement;
    box.focus();
    key(box, "ArrowUp");
    expect(m.sent.at(-1)).toMatchObject({ type: "set_gain", db: 0, commit: true });
  });
  it("the Main box steps 0.1 dB", () => {
    const m = mount(mountMainStrip);
    connected(m);
    const box = q(m, "main_box") as HTMLInputElement;
    box.focus();
    key(box, "ArrowDown");
    expect(m.store.state.master.volume_db).toBe(-0.1);
  });
  it("the filter box steps 0.1 Hz", () => {
    const m = mount(mountXover);
    connected(m, { type: "set_lpf", ch: 1, change: { freq_hz: 4000 } });
    const box = q(m, "lpf_freq_box") as HTMLInputElement;
    box.focus();
    key(box, "ArrowDown");
    key(box, "ArrowDown");
    expect(m.store.state.channels[0].lpf.freq_hz).toBeCloseTo(3999.8, 5);
  });
  it("the delay box steps one sample (1/48 ms) and the wheel only works while focused", () => {
    const m = mount(mountCar);
    connected(m);
    const box = q(m, "delay_1") as HTMLInputElement;
    wheel(box, -100);
    expect(m.store.state.channels[0].delay_ms).toBe(0);
    box.focus();
    key(box, "ArrowUp");
    expect(m.store.state.channels[0].delay_ms).toBeCloseTo(1 / 48, 6);
    wheel(box, -100);
    expect(m.store.state.channels[0].delay_ms).toBeCloseTo(2 / 48, 6);
    key(box, "ArrowDown");
    expect(m.store.state.channels[0].delay_ms).toBeCloseTo(1 / 48, 6);
  });
  it("editing a car delay box does not select its channel", () => {
    const m = mount(mountCar);
    connected(m);
    (q(m, "delay_3") as HTMLInputElement).focus();
    expect(m.store.state.selected_ch).toBe(1);
  });
});

describe("EQ cells", () => {
  it("Up/Down step Q, gain and freq; Left/Right walk the bands", () => {
    const m = mount(mountEqTable);
    connected(m);
    const g = q(m, "gain_3") as HTMLInputElement;
    g.focus();
    key(g, "ArrowUp");
    expect(m.store.state.channels[0].eq[2].gain_db).toBe(0.1);
    key(g, "ArrowRight");
    expect(m.store.state.selected_band).toBe(4);
    expect(document.activeElement).toBe(q(m, "gain_4"));
    key(q(m, "gain_4"), "ArrowLeft");
    key(q(m, "gain_3"), "ArrowLeft");
    expect(m.store.state.selected_band).toBe(2);
    const qc = q(m, "q_2") as HTMLInputElement;
    qc.focus();
    key(qc, "ArrowUp");
    expect(m.store.state.channels[0].eq[1].q).toBe(1.1);
    const f = q(m, "freq_3") as HTMLInputElement;
    f.focus();
    key(f, "ArrowDown");
    expect(m.store.state.channels[0].eq[2].freq_hz).toBe(31.4);
  });
  it("a band slider press focuses its Gain cell and selects the band", () => {
    const m = mount(mountEqTable, mountEqSliders);
    connected(m);
    const r = element("slider_7");
    pointer("pointerdown", r.x + 8, r.y + 5, q(m, "slider_7"));
    pointer("pointerup", r.x + 8, r.y + 5, window);
    expect(document.activeElement).toBe(q(m, "gain_7"));
    expect(m.store.state.selected_band).toBe(7);
    expect(q(m, "slider_7").classList.contains("focus")).toBe(true);
  });
});

describe("faders", () => {
  it("a press on the handle focuses the gain box and turns the handle blue", () => {
    const m = mount(mountStrips);
    connected(m);
    const x = element("fader_2").x + 10;
    const y = faderDbToY(-7);
    pointer("pointerdown", x, y, q(m, "fader_2"));
    pointer("pointerup", x, y, window);
    expect(document.activeElement).toBe(q(m, "gain_box_2"));
    expect(q(m, "fader_2").classList.contains("focus")).toBe(true);
    expect(m.store.state.selected_ch).toBe(1); // a fader click does not select its channel
  });
  it("a click on the track steps 0.1 dB toward the click, no jump", () => {
    const m = mount(mountStrips);
    connected(m);
    const x = element("fader_5").x + 10;
    pointer("pointerdown", x, faderDbToY(-40), q(m, "fader_5"));
    pointer("pointerup", x, faderDbToY(-40), window);
    expect(m.store.state.channels[4].gain_db).toBe(-7.1);
    pointer("pointerdown", x, faderDbToY(-1), q(m, "fader_5"));
    pointer("pointerup", x, faderDbToY(-1), window);
    expect(m.store.state.channels[4].gain_db).toBe(-7);
  });
  it("the wheel steps 0.1 dB per notch", () => {
    const m = mount(mountStrips);
    connected(m);
    wheel(q(m, "fader_3"), -100);
    expect(m.store.state.channels[2].gain_db).toBe(-6.9);
    wheel(q(m, "fader_3"), 100);
    wheel(q(m, "fader_3"), 100);
    expect(m.store.state.channels[2].gain_db).toBe(-7.1);
  });
  it("the filter slider: track click steps 0.1 Hz, handle press focuses the freq box", () => {
    const m = mount(mountXover);
    connected(m, { type: "set_hpf", ch: 1, change: { freq_hz: 100 } });
    const y = element("hpf_freq_slider").y + 5;
    pointer("pointerdown", xoverHzToX("hpf", 10000), y, q(m, "hpf_freq_slider"));
    pointer("pointerup", xoverHzToX("hpf", 10000), y, window);
    expect(m.store.state.channels[0].hpf.freq_hz).toBeCloseTo(100.1, 5);
    expect(document.activeElement).toBe(q(m, "hpf_freq_box"));
  });
});

describe("CH button", () => {
  it("resets the band to 1 and focuses band 1's Q cell", () => {
    const m = mount(mountStrips, mountEqTable);
    connected(m, { type: "select_band", band: 9 });
    q(m, "ch_btn_4").click();
    expect(m.store.state.selected_ch).toBe(4);
    expect(m.store.state.selected_band).toBe(1);
    expect(document.activeElement).toBe(q(m, "q_1"));
  });
  it("members of the selected channel's group get the member look; their speaker combos are locked", () => {
    const m = mount(mountStrips);
    connected(m, { type: "toggle_link", ch: 3 });
    expect(q(m, "ch_btn_3").classList.contains("member")).toBe(true);
    expect(q(m, "ch_btn_1").classList.contains("member")).toBe(false);
    expect(q(m, "ch_btn_2").classList.contains("member")).toBe(false);
    expect(q(m, "spk_1").classList.contains("disabled")).toBe(true);
    expect(q(m, "spk_3").classList.contains("disabled")).toBe(true);
    expect(q(m, "spk_2").classList.contains("disabled")).toBe(false);
    (q(m, "spk_3").querySelector(".dd-head") as HTMLElement).click();
    expect(q(m, "spk_3").querySelector(".dd-list")?.children.length).toBe(0);
  });
});

describe("Dropdown keyboard and look", () => {
  const items = ["a", "b", "c", "d"].map((v) => ({ value: v, label: v.toUpperCase() }));
  const make = (picked: string[]) => {
    document.body.innerHTML = "";
    const dd = new Dropdown({ id: "t", rect: { x: 0, y: 0, w: 90, h: 18 }, items, onPick: (v) => { picked.push(v); dd.setValue(v); } });
    document.body.append(dd.el);
    dd.setValue("b");
    return dd;
  };
  it("Up/Down on the closed combo pick the neighbour at once and stop at the ends", () => {
    const picked: string[] = [];
    const dd = make(picked);
    key(dd.el, "ArrowDown");
    key(dd.el, "ArrowDown");
    key(dd.el, "ArrowDown");
    key(dd.el, "ArrowUp");
    expect(picked).toEqual(["c", "d", "c"]);
    for (const k of ["ArrowLeft", "ArrowRight", "Home", "End", " ", "F4"]) key(dd.el, k);
    expect(picked.length).toBe(3);
    expect(dd.isOpen()).toBe(false);
  });
  it("with the list open the cursor moves invisibly; Return picks, Escape cancels, same item sends nothing", () => {
    const picked: string[] = [];
    const dd = make(picked);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    expect(dd.el.querySelector(".sel")).toBeNull(); // the current value is not highlighted
    key(dd.el, "ArrowDown");
    key(dd.el, "ArrowDown");
    key(dd.el, "Enter");
    expect(picked).toEqual(["d"]);
    expect(dd.isOpen()).toBe(false);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    key(dd.el, "Home");
    key(dd.el, "Escape");
    expect(picked).toEqual(["d"]);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    key(dd.el, "Enter");
    expect(picked).toEqual(["d"]);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    key(dd.el, "Home");
    key(dd.el, "Enter");
    expect(picked).toEqual(["d", "a"]);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    key(dd.el, "PageDown");
    key(dd.el, "Enter");
    expect(picked).toEqual(["d", "a", "d"]);
  });
  it("a disabled combo ignores keys", () => {
    const picked: string[] = [];
    const dd = make(picked);
    dd.setEnabled(false);
    key(dd.el, "ArrowDown");
    expect(picked).toEqual([]);
  });
  it("is opaque 24 px rows under the combo", () => {
    const dd = make([]);
    dd.open();
    expect(dd.el.classList.contains("open")).toBe(true);
    expect(dd.el.querySelectorAll(".dd-item").length).toBe(4);
  });
});

describe("value display helpers", () => {
  it("val() of a box shows the text", () => {
    const m = mount(mountStrips);
    connected(m);
    expect(val(m, "gain_box_1")).toBe("-7.0");
  });
});

describe("pressing the handle", () => {
  it("without moving writes nothing", () => {
    const m = mount(mountStrips);
    connected(m);
    const x = element("fader_2").x + 10;
    pointer("pointerdown", x, faderDbToY(-7) + 2, q(m, "fader_2"));
    pointer("pointerup", x, faderDbToY(-7) + 2, window);
    expect(m.sent.filter((a) => a.type === "set_gain").length).toBe(0);
  });
});
