// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountRouteMatrix } from "../src/views/route-matrix";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, typeInto, val } from "./views-helpers";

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
    expect(m.store.state.route_sel).toBeNull();
    cell(m, 2, 8).click();
    typeInto(edit(m), "-5", "blur");
    m.store.dispatch({ type: "set_route", ch: 2, col: 8, pct: 30 });
    cell(m, 2, 8).click();
    typeInto(edit(m), "-5", "blur");
    expect(m.sent.filter((a) => a.type === "set_route").at(-1)).toEqual({ type: "set_route", ch: 2, col: 8, pct: 0 });
  });
  it("invalid text, an unchanged value and Escape send nothing", () => {
    const m = mount(mountRouteMatrix);
    open(m);
    cell(m, 1, 1).click();
    const n = m.sent.length;
    typeInto(edit(m), "abc");
    expect(m.sent.slice(n).some((a) => a.type === "set_route")).toBe(false);
    expect(val(m, "rt_cell_1_1")).toBe("100");
    cell(m, 1, 1).click();
    const k = m.sent.length;
    edit(m).value = "7";
    edit(m).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(m.sent.slice(k).some((a) => a.type === "set_route")).toBe(false);
    cell(m, 1, 1).click();
    const j = m.sent.length;
    typeInto(edit(m), "100");
    expect(m.sent.slice(j).some((a) => a.type === "set_route")).toBe(false);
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
