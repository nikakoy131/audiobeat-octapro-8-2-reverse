// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseRouteText } from "../src/route";
import { mountRouteMatrix } from "../src/views/route-matrix";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, typeInto, val } from "./views-helpers";

const key = (m: ReturnType<typeof mount>, k: string, shift = false): boolean =>
  edit(m).dispatchEvent(new KeyboardEvent("keydown", { key: k, shiftKey: shift, bubbles: true, cancelable: true }));
const open = (m: ReturnType<typeof mount>): void => {
  connected(m);
  m.store.dispatch({ type: "toggle_route_view" });
};
const cell = (m: ReturnType<typeof mount>, r: number, c: number): HTMLElement => q(m, `rt_cell_${r}_${c}`);
const edit = (m: ReturnType<typeof mount>): HTMLInputElement => q(m, "rt_edit") as HTMLInputElement;

describe("route matrix", () => {
  it("is hidden until the Route view is on, then shows labels and 140 cells", () => {
    const m = mount(mountRouteMatrix);
    connected(m);
    expect(q(m, "route_panel").parentElement?.classList.contains("hidden-view")).toBe(true);
    m.store.dispatch({ type: "toggle_route_view" });
    expect(q(m, "route_panel").parentElement?.classList.contains("hidden-view")).toBe(false);
    expect(m.root.querySelectorAll('[data-layout^="rt_cell_"]').length).toBe(140);
    expect(q(m, "rt_hdr_1").textContent).toContain("IN-1");
    expect(q(m, "rt_hdr_8").textContent).toContain("BT-R");
    expect(q(m, "rt_hdr_14").textContent).toContain("USB-R");
    expect(q(m, "rt_row_10").textContent).toContain("CH10");
  });
  it("shows the crosspoint levels of channels[*].routing, odd columns left colour", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    // seed: output n has HL-n and LL-n at 100; the default low source is High Level -> HL bank
    expect(val(m, "rt_cell_3_3")).toBe("100");
    expect(val(m, "rt_cell_3_4")).toBe("0");
    expect(cell(m, 1, 1).classList.contains("right")).toBe(false);
    expect(cell(m, 1, 2).classList.contains("right")).toBe(true);
  });
  it("IN columns follow the low source (LL bank for Low Level)", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    m.store.dispatch({ type: "set_low_source", source: "low_level" });
    m.store.dispatch({ type: "set_route", ch: 3, col: 3, pct: 55 });
    expect(val(m, "rt_cell_3_3")).toBe("55");
    m.store.dispatch({ type: "set_low_source", source: "high_level" });
    expect(val(m, "rt_cell_3_3")).toBe("100");
  });
  it("a click opens the cell with its value selected; Enter confirms with clamp", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 3, 4).click();
    expect(m.sent.at(-1)).toEqual({ type: "select_route_cell", sel: { ch: 3, col: 4 } });
    expect(edit(m).value).toBe("0");
    typeInto(edit(m), "150");
    expect(m.sent.filter((a) => a.type === "set_route").at(-1)).toEqual({ type: "set_route", ch: 3, col: 4, pct: 100 });
    expect(m.store.state.route_sel).toEqual({ ch: 3, col: 4 }); // Return keeps the cell focused
    expect(edit(m).classList.contains("hidden-view")).toBe(false);
    cell(m, 2, 8).click();
    typeInto(edit(m), "-5", "blur");
    expect(m.store.state.route_sel).toBeNull(); // focus-out ends the editing
    m.store.dispatch({ type: "set_route", ch: 2, col: 8, pct: 30 });
    cell(m, 2, 8).click();
    typeInto(edit(m), "-5", "blur");
    expect(m.sent.filter((a) => a.type === "set_route").at(-1)).toEqual({ type: "set_route", ch: 2, col: 8, pct: 0 });
  });
  it("invalid text and Escape send nothing (deliberate difference: the original writes 0)", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 1, 1).click();
    const n = m.sent.length;
    typeInto(edit(m), "abc");
    expect(m.sent.slice(n).some((a) => a.type === "set_route")).toBe(false);
    expect(val(m, "rt_cell_1_1")).toBe("100");
    expect(edit(m).value).toBe("100"); // the text reverts
    const k = m.sent.length;
    edit(m).value = "7";
    key(m, "Escape");
    expect(m.sent.slice(k).some((a) => a.type === "set_route")).toBe(false);
  });
  it("Return and focus-out re-send even an unchanged value, the whole row at once", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 1, 1).click();
    const j = m.sent.length;
    typeInto(edit(m), "100"); // unchanged
    expect(m.sent.slice(j).filter((a) => a.type === "set_route")).toEqual([{ type: "set_route", ch: 1, col: 1, pct: 100 }]);
    typeInto(edit(m), "100", "blur");
    expect(m.sent.slice(j).filter((a) => a.type === "set_route").length).toBe(2);
  });
  it("clicking another cell re-sends the focused one even without a blur event", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 2, 3).click();
    const n = m.sent.length;
    cell(m, 5, 1).click();
    expect(m.sent.slice(n).filter((a) => a.type === "set_route")).toEqual([{ type: "set_route", ch: 2, col: 3, pct: 0 }]);
    expect(m.store.state.route_sel).toEqual({ ch: 5, col: 1 });
  });
  it("typed decimals are rounded and values above 100 clamp", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 2, 3).click();
    typeInto(edit(m), "33.7");
    expect(m.sent.filter((a) => a.type === "set_route").at(-1)).toEqual({ type: "set_route", ch: 2, col: 3, pct: 34 });
    typeInto(edit(m), "150");
    expect(m.sent.filter((a) => a.type === "set_route").at(-1)).toEqual({ type: "set_route", ch: 2, col: 3, pct: 100 });
    expect(edit(m).value).toBe("100");
  });
  it("Up/Down step 1, clamp 0..100 and re-send at the limits", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 3, 4).click(); // value 0
    const sets = (): unknown[] => m.sent.filter((a) => a.type === "set_route");
    key(m, "ArrowDown");
    expect(sets().at(-1)).toEqual({ type: "set_route", ch: 3, col: 4, pct: 0 });
    key(m, "ArrowUp");
    key(m, "ArrowUp");
    expect(sets().slice(-2)).toEqual([{ type: "set_route", ch: 3, col: 4, pct: 1 }, { type: "set_route", ch: 3, col: 4, pct: 2 }]);
    expect(val(m, "rt_cell_3_4")).toBe("2");
    expect(edit(m).value).toBe("2");
    key(m, "ArrowDown");
    expect(sets().at(-1)).toEqual({ type: "set_route", ch: 3, col: 4, pct: 1 });
    cell(m, 3, 3).click(); // 100
    expect(m.store.state.route_sel).toEqual({ ch: 3, col: 3 });
    key(m, "ArrowUp");
    expect(sets().at(-1)).toEqual({ type: "set_route", ch: 3, col: 3, pct: 100 });
    expect(m.store.state.route_sel).toEqual({ ch: 3, col: 3 });
  });
  it("the wheel steps the hovered cell by 1, focused or not", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    const wheel = (c: HTMLElement, dy: number): boolean =>
      c.dispatchEvent(new WheelEvent("wheel", { deltaY: dy, bubbles: true, cancelable: true }));
    expect(wheel(cell(m, 7, 4), -100)).toBe(false); // default prevented
    expect(m.sent.at(-1)).toEqual({ type: "set_route", ch: 7, col: 4, pct: 1 });
    wheel(cell(m, 7, 4), -100);
    wheel(cell(m, 7, 4), 100);
    expect(m.sent.at(-1)).toEqual({ type: "set_route", ch: 7, col: 4, pct: 1 });
    expect(val(m, "rt_cell_7_4")).toBe("1");
    expect(m.store.state.route_sel).toBeNull(); // hovering does not focus
    wheel(cell(m, 1, 1), -100); // already 100
    expect(m.sent.at(-1)).toEqual({ type: "set_route", ch: 1, col: 1, pct: 100 });
  });
  it("Tab and Shift+Tab move to the next/previous cell row-major, wrapping, after committing", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 1, 14).click();
    edit(m).value = "7";
    expect(key(m, "Tab")).toBe(false); // default prevented: no browser focus move
    expect(m.sent.filter((a) => a.type === "set_route").at(-1)).toEqual({ type: "set_route", ch: 1, col: 14, pct: 7 });
    expect(m.store.state.route_sel).toEqual({ ch: 2, col: 1 });
    expect(edit(m).value).toBe("0"); // CH2 IN-1
    key(m, "Tab", true);
    expect(m.store.state.route_sel).toEqual({ ch: 1, col: 14 });
    cell(m, 1, 1).click();
    key(m, "Tab", true);
    expect(m.store.state.route_sel).toEqual({ ch: 10, col: 14 }); // wraps backwards
    key(m, "Tab");
    expect(m.store.state.route_sel).toEqual({ ch: 1, col: 1 }); // and forwards
    key(m, "ArrowDown"); // edits the newly focused cell
    expect(m.sent.at(-1)).toEqual({ type: "set_route", ch: 1, col: 1, pct: 99 });
  });
  it("a reverse Tab reported as ISO_Left_Tab (some webviews) also goes back", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 2, 3).click();
    expect(key(m, "ISO_Left_Tab")).toBe(false);
    expect(m.store.state.route_sel).toEqual({ ch: 2, col: 2 });
  });
  it("Left, Right, PageUp, PageDown, Home and End do nothing", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 4, 5).click();
    const n = m.sent.length;
    for (const k of ["ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End"]) {
      expect(key(m, k), k).toBe(false);
    }
    expect(m.sent.length).toBe(n);
    expect(m.store.state.route_sel).toEqual({ ch: 4, col: 5 });
  });
  it("the focused cell is grey #616161 and keeps the column colour class", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 2, 8).click();
    expect(edit(m).classList.contains("right")).toBe(true);
    cell(m, 2, 7).click();
    expect(edit(m).classList.contains("right")).toBe(false);
    const css = readFileSync(join(process.cwd(), "src/theme.css"), "utf8");
    expect(css).toMatch(/\.rt-edit \{[^}]*background: #616161/);
    expect(css).toMatch(/\.rt-cell\.sel \{[^}]*background: #616161/);
  });
  it("ignores clicks while disconnected", () => {
    const m = mount(mountRouteMatrix);
    m.store.dispatch({ type: "toggle_route_view" });
    cell(m, 1, 1).click();
    expect(m.sent.some((a) => a.type === "select_route_cell")).toBe(false);
  });
  it("RST is the inactive look and does nothing", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    const n = m.sent.length;
    q(m, "rt_rst").click();
    expect(q(m, "rt_rst").classList.contains("inactive")).toBe(true);
    expect(m.sent.length).toBe(n);
  });
  it("a reconnect closes an open cell and redraws from the fresh rows", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 1, 1).click();
    expect(m.store.state.route_sel).not.toBeNull();
    m.store.dispatch({ type: "connection", state: "disconnected" });
    expect(edit(m).classList.contains("hidden-view")).toBe(true);
  });
});

describe("parseRouteText", () => {
  it("rounds decimals, clamps, and rejects text", () => {
    expect(parseRouteText("33.7")).toBe(34);
    expect(parseRouteText("150")).toBe(100);
    expect(parseRouteText("-5")).toBe(0);
    expect(parseRouteText(" 12 ")).toBe(12);
    expect(parseRouteText("abc")).toBeNull();
    expect(parseRouteText("")).toBeNull();
    expect(parseRouteText("1e3")).toBeNull();
  });
});

describe("Route pill", () => {
  it("toggles the view and lights while the matrix shows", () => {
    const m = mount(mountTopbar);
    connected(m);
    q(m, "route").click();
    expect(m.sent.at(-1)).toEqual({ type: "toggle_route_view" });
    expect(m.store.state.view).toBe("route");
    expect(q(m, "route").classList.contains("lit")).toBe(true);
    q(m, "route").click();
    expect(m.store.state.view).toBe("eq");
    expect(q(m, "route").classList.contains("lit")).toBe(false);
  });
});
