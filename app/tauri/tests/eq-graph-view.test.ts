// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { makeAxis } from "../src/eq-math";
import { layout } from "../src/layout";
import { arrowXs, badgeTop, BADGE, bandwidthOctaves, mountEqGraph } from "../src/views/eq-graph";
import { mountEqTable } from "../src/views/eq-table";
import { connected, dragThrough, mount, pointer, q } from "./views-helpers";

const ax = makeAxis(layout());
const sets = (m: ReturnType<typeof mount>) => m.sent.filter((a) => a.type === "set_band");

describe("graph interaction", () => {
  it("dragging a numeral writes gain and frequency, final value committed", () => {
    const m = mount(mountEqGraph);
    connected(m);
    const band12 = { x: ax.freqToX(250), y: ax.gainToY(0) };
    dragThrough(q(m, "plot"), [band12.x, band12.y], [band12.x, ax.gainToY(1.5)], [band12.x, ax.gainToY(3)]);
    const s = sets(m);
    expect(s.length).toBe(2);
    expect(m.store.state.selected_band).toBe(12);
    const last = s[1];
    expect(last.type === "set_band" && last.commit && last.band === 12 && Math.abs(last.gain_db - 3) < 0.1).toBe(true);
  });
  it("a click without movement only selects the band and writes nothing", () => {
    const m = mount(mountEqGraph);
    connected(m);
    dragThrough(q(m, "plot"), [ax.freqToX(1000), ax.gainToY(0)], [ax.freqToX(1000), ax.gainToY(0)]);
    expect(m.store.state.selected_band).toBe(18);
    expect(sets(m).length).toBe(0);
  });
  it("arrow handles sit at the bandwidth ends, at least 12 px from the numeral", () => {
    const b = { band: 12, freq_hz: 250, gain_db: 0, q: 1 };
    const [l, r] = arrowXs(b, ax);
    const cx = ax.freqToX(250);
    expect(cx - l).toBeCloseTo(ax.freqToX(250) - ax.freqToX(250 / 2 ** (bandwidthOctaves(1) / 2)), 5);
    expect(r - cx).toBeGreaterThan(12);
    const [l2, r2] = arrowXs({ ...b, q: 20 }, ax);
    expect(cx - l2).toBeGreaterThanOrEqual(12);
    expect(r2 - cx).toBeGreaterThanOrEqual(12);
    expect(bandwidthOctaves(1)).toBeCloseTo(1.3885, 3);
  });
  it("clicking an arrow handle changes Q by 0.1; the wheel over the plot does nothing", () => {
    const m = mount(mountEqGraph);
    connected(m, { type: "select_band", band: 12 });
    const b = m.store.state.channels[0].eq[11];
    const [, rx] = arrowXs(b, ax);
    pointer("pointerdown", rx, ax.gainToY(0), q(m, "plot"));
    pointer("pointerup", rx, ax.gainToY(0), window);
    expect(m.store.state.channels[0].eq[11].q).toBeCloseTo(1.1, 5);
    q(m, "plot").dispatchEvent(new WheelEvent("wheel", { deltaY: -100, bubbles: true, cancelable: true }));
    expect(m.store.state.channels[0].eq[11].q).toBeCloseTo(1.1, 5);
  });
  it("keyboard arrows nudge the selected band", () => {
    const m = mount(mountEqGraph);
    connected(m, { type: "select_band", band: 5 });
    q(m, "plot").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true }));
    expect(m.store.state.channels[0].eq[4].gain_db).toBeCloseTo(0.1, 5);
  });
  it("Left/Right walk the bands, the page keys do nothing", () => {
    const m = mount(mountEqGraph);
    connected(m, { type: "select_band", band: 5 });
    q(m, "plot").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    expect(m.store.state.selected_band).toBe(6);
    q(m, "plot").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    q(m, "plot").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    expect(m.store.state.selected_band).toBe(4);
    q(m, "plot").dispatchEvent(new KeyboardEvent("keydown", { key: "PageUp", bubbles: true }));
    expect(m.store.state.channels[0].eq[3].q).toBe(1);
    expect(m.store.state.channels[0].eq[3].freq_hz).toBe(40);
  });
  it("a click on a numeral focuses that band's Gain cell", () => {
    const m = mount(mountEqGraph, mountEqTable);
    connected(m);
    const b = m.store.state.channels[0].eq[11];
    pointer("pointerdown", ax.freqToX(b.freq_hz), ax.gainToY(b.gain_db), q(m, "plot"));
    pointer("pointerup", ax.freqToX(b.freq_hz), ax.gainToY(b.gain_db), window);
    expect(document.activeElement).toBe(q(m, "gain_12"));
  });
  it("the channel list toggles overlays and writes nothing", () => {
    const m = mount(mountEqGraph);
    connected(m);
    q(m, "ch_list_3").click();
    expect(m.store.state.overlay).toEqual([3]);
    q(m, "ch_list_3").click();
    expect(m.store.state.overlay).toEqual([]);
    expect(sets(m).length).toBe(0);
  });
  it("ignores input while disconnected", () => {
    const m = mount(mountEqGraph);
    dragThrough(q(m, "plot"), [ax.freqToX(250), ax.gainToY(0)], [ax.freqToX(250), ax.gainToY(5)]);
    expect(m.store.state.channels[0].eq).toEqual([]);
  });
});

describe("H/L badge position", () => {
  it("sits in the bottom strip of the plot, below the numerals' 0 dB band", () => {
    const L = layout();
    const ax2 = makeAxis(L);
    const top = badgeTop(ax2.y0, ax2.h);
    expect(top).toBeGreaterThan(ax2.gainToY(-6));
    expect(top + BADGE).toBeLessThanOrEqual(ax2.y0 + ax2.h);
  });
});
