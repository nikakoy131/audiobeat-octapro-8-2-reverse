import { describe, expect, it } from "vitest";
import { buildDump, collectDump } from "../src/layout-dump";
import { element, elementIds, layout, stripRect } from "../src/layout";

describe("layout v3", () => {
  it("is version 3 with the 1200 x 700 window", () => {
    expect(layout().version).toBe(3);
    expect(layout().window).toEqual({ w: 1200, h: 700 });
  });
  it("stored n=1 / n=10 elements are returned as is", () => {
    expect(element("ch_btn_1")).toEqual({ x: 95, y: 470, w: 66, h: 23 });
    expect(element("ch_btn_10")).toEqual({ x: 95 + 9 * 88, y: 470, w: 66, h: 23 });
  });
  it("repeated ids follow the pitches for n = 1..10 (strips), 1..31 (EQ columns), 1..10 (list)", () => {
    for (let n = 1; n <= 10; n++) {
      expect(element(`fader_${n}`).x).toBe(119 + 88 * (n - 1));
      expect(element(`ch_list_${n}`).y).toBe(67 + 16 * (n - 1));
      expect(stripRect("link", n).x).toBe(98 + 88 * (n - 1));
    }
    for (let b = 1; b <= 31; b++) expect(element(`num_${b}`).x).toBe(48 + 31 * (b - 1));
    expect(() => element("ch_btn_11")).toThrow(RangeError);
    expect(() => element("num_32")).toThrow(RangeError);
    expect(() => element("nope")).toThrow();
  });
  it("lists every id of the layout, including all ten markers", () => {
    const ids = elementIds();
    for (let k = 1; k <= 10; k++) {
      expect(ids).toContain(`marker_${k}`);
      expect(ids).toContain(`delay_${k}`);
    }
    expect(ids).toContain("connect");
  });
});

describe("layout dump", () => {
  it("has the LayoutDump shape", () => {
    const d = buildDump(
      [{ id: "connect", rect: { x: 210.4, y: 26, w: 127, h: 24 }, value: "Connected" }, { id: "plot", rect: { x: 47, y: 69, w: 934, h: 155 } }],
      { num_1: { x: 48, y: 284, w: 29, h: 16 } }, { w: 1200, h: 700 }, 1,
    );
    expect(d.window).toEqual({ w: 1200, h: 700 });
    expect(d.dpr).toBe(1);
    expect(d.elements.connect).toEqual({ x: 210.4, y: 26, w: 127, h: 24 });
    expect(d.elements.num_1).toEqual({ x: 48, y: 284, w: 29, h: 16 });
    expect(d.values).toEqual({ connect: "Connected" });
  });
  it("collects data-layout elements from a DOM-like root, window-relative", () => {
    const el = (id: string, x: number, y: number, text: string, val?: string) => ({
      getAttribute: (n: string) => (n === "data-layout" ? id : null),
      hasAttribute: (n: string) => n === "data-val" && val !== undefined,
      getBoundingClientRect: () => ({ x, y, width: 10, height: 5 }),
      textContent: text,
      ...(val !== undefined ? { value: val } : {}),
    });
    const root = {
      querySelectorAll: () => [el("a", 5, 6, "txt"), el("gain_1", 1, 2, "ignored", "-7.0")],
      getBoundingClientRect: () => ({ x: 0, y: 0, width: 1200, height: 700 }),
    };
    const d = collectDump(root as never, {}, 2);
    expect(d.elements.a).toEqual({ x: 5, y: 6, w: 10, h: 5 });
    expect(d.values).toEqual({ gain_1: "-7.0" });
    expect(d.dpr).toBe(2);
  });
});

describe("layout feature 007 additions", () => {
  it("has the link indicator and the connection dialog elements", () => {
    expect(element("link")).toEqual({ x: 210, y: 2, w: 700, h: 22 });
    expect(element("opt_menu").h).toBe(154);
    expect(element("opt_item_7").y).toBe(element("opt_item_6").y + 22);
    expect(element("dlg_connection")).toEqual({ x: 400, y: 200, w: 400, h: 324 });
    for (const id of ["conn_usb", "conn_ble", "conn_scan", "conn_connect", "conn_disconnect", "conn_forget", "conn_copy_log", "conn_stats", "conn_msg", "dlg_connection_close"]) {
      expect(elementIds()).toContain(id);
    }
    for (let i = 1; i <= 6; i++) expect(elementIds()).toContain(`conn_row_${i}`);
  });
  it("has the feature 009 connection elements and colours", () => {
    expect(element("conn_show_all")).toEqual({ x: 592, y: 250, w: 14, h: 14 });
    expect(element("conn_show_all_label")).toEqual({ x: 614, y: 248, w: 60, h: 18 });
    expect(element("conn_help")).toEqual({ x: 416, y: 282, w: 368, h: 142 });
    const c = layout().colors as unknown as Record<string, string>;
    expect(c.connecting).toBe("#8a6a12");
    expect(c.connecting_border).toBe("#b08a2a");
  });
  it("defines the link colours", () => {
    const c = layout().colors as unknown as Record<string, string>;
    for (const k of ["link_good", "link_slow", "link_very_slow", "link_alert_bg", "link_alert_text", "pending_outline", "failed_outline"]) {
      expect(c[k]).toMatch(/^#[0-9a-f]{6}$/);
    }
  });
});
