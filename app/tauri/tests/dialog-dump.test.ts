// @vitest-environment happy-dom
// While a dialog or the matrix is open the layout dump carries its element ids, positioned at the
// layout rectangles, and the value texts named in data-model.md "LayoutDump".
import { describe, expect, it } from "vitest";
import { element } from "../src/layout";
import { collectDump } from "../src/layout-dump";
import { mountDialogs } from "../src/views/dialogs/host";
import { mountRouteMatrix } from "../src/views/route-matrix";
import type { DialogKind } from "../src/types";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q } from "./views-helpers";

const ids = (m: ReturnType<typeof mount>): Set<string> =>
  new Set(Array.from(m.root.querySelectorAll("[data-layout]")).map((e) => e.getAttribute("data-layout") as string));
const vals = (m: ReturnType<typeof mount>): Set<string> =>
  new Set(Array.from(m.root.querySelectorAll("[data-val]")).map((e) => e.getAttribute("data-layout") as string));

const DIALOGS: Array<[DialogKind, string[], string[]]> = [
  ["sensitivity", ["dlg_sensitivity", "dlg_sensitivity_title", "dlg_sensitivity_close", "sens_box_1", "sens_box_2", "sens_box_3"], ["sens_active"]],
  ["noise_gate", ["dlg_noise_gate", "ng_onoff", "ng_field", "ng_get", "ng_set"], ["ng_field"]],
  ["fw_version", ["dlg_fw_version", "fw_text"], ["fw_text"]],
  ["sw_version", ["dlg_sw_version", "sw_text"], ["sw_text"]],
  ["bridge", ["dlg_bridge", "br_box", "br_ok", "br_cancel"], ["br_box"]],
  ["save", ["dlg_save", "ps_m1", "ps_m6", "ps_export"], ["ps_active"]],
  ["load", ["dlg_load", "ps_m1", "ps_m6", "ps_import"], ["ps_active"]],
  ["eq_reset", ["dlg_eq_reset", "rst_all", "rst_current", "rst_cancel"], []],
  ["connection", ["dlg_connection", "dlg_connection_title", "dlg_connection_close", "conn_usb", "conn_ble", "conn_scan", "conn_row_1", "conn_row_6",
    "conn_connect", "conn_disconnect", "conn_forget", "conn_copy_log", "conn_stats", "conn_msg", "conn_show_all", "conn_show_all_label", "conn_help"],
    ["conn_msg", "conn_stats", "conn_help"]],
];

describe("dialog elements in the layout dump", () => {
  for (const [kind, want, vwant] of DIALOGS) {
    it(`${kind}: ids at the layout rectangles and value ids`, () => {
      const m = mount(mountDialogs);
      connected(m);
      m.store.dispatch({ type: "open_dialog", kind });
      for (const id of want) {
        expect(ids(m).has(id), id).toBe(true);
        const r = element(id);
        const e = q(m, id);
        expect([e.style.left, e.style.top, e.style.width, e.style.height]).toEqual([`${r.x}px`, `${r.y}px`, `${r.w}px`, `${r.h}px`]);
      }
      for (const id of vwant) expect(vals(m).has(id), id).toBe(true);
      m.store.dispatch({ type: "close_dialog" });
      expect(ids(m).has(want[0])).toBe(false);
    });
  }
  it("option menu: panel and six entries, the language sub-menu while hovered", () => {
    const m = mount(mountDialogs);
    connected(m);
    m.store.dispatch({ type: "open_dialog", kind: "option_menu" });
    for (const id of ["opt_menu", ...[1, 2, 3, 4, 5, 6].map((n) => `opt_item_${n}`)]) expect(ids(m).has(id), id).toBe(true);
    expect(ids(m).has("opt_lang_menu")).toBe(false);
    m.store.dispatch({ type: "dialog_update", patch: { sub: "language" } });
    expect(ids(m).has("opt_lang_1") && ids(m).has("opt_lang_2")).toBe(true);
  });
});

describe("route matrix in the layout dump", () => {
  it("carries the panel, 14 headers, 10 rows, 140 cells with texts and the rst button", () => {
    const m = mount(mountRouteMatrix);
    connected(m);
    m.store.dispatch({ type: "toggle_route_view" });
    const all = ids(m);
    for (const id of ["route_panel", "rt_rst", "rt_hdr_1", "rt_hdr_14", "rt_row_1", "rt_row_10", "rt_cell_1_1", "rt_cell_10_14"]) expect(all.has(id), id).toBe(true);
    expect([...vals(m)].filter((v) => v.startsWith("rt_cell_")).length).toBe(140);
    const c = q(m, "rt_cell_10_14");
    const r = element("rt_cell_10_14");
    expect([c.style.left, c.style.top]).toEqual([`${r.x}px`, `${r.y}px`]);
  });
});

describe("connection UX fields of the layout dump (feature 009)", () => {
  it("carries the connection state, device items, status title, row classes and help visibility", () => {
    const m = mount(mountTopbar, mountDialogs);
    m.store.dispatch({ type: "usb_devices", count: 0, missing: false });
    m.store.dispatch({ type: "conn_error", error: { code: -32002, name: "DEVICE_NOT_FOUND", reason: null, detail: "", at: 1 } });
    m.store.dispatch({ type: "status", text: "No amp found" });
    m.store.dispatch({ type: "open_dialog", kind: "connection" });
    m.store.dispatch({ type: "dialog_update", patch: {
      transport: "ble", scanned: true, selected: 0,
      devices: [{ address: "A", name: "AB OctaPro BLE", rssi: -50, is_octapro: true }, { address: "B", name: "Hed", rssi: -60, is_octapro: false }],
    } });
    m.store.dispatch({ type: "dialog_update", patch: { show_all: true } });
    const d = collectDump(m.root as never, {}, 1);
    expect(d.values.connect).toBe("Connect");
    expect(d.states?.connect).toBe("searching");
    expect(d.values.device).toBe("No USB");
    expect(d.items?.device).toEqual([{ label: "USB (none found)", disabled: true }, { label: "Bluetooth...", disabled: false }]);
    expect(d.titles?.status).toBe("No amplifier found. Is it plugged in and switched on?");
    expect(d.classes?.conn_row_1).toEqual(["amp", "sel"]);
    expect(d.classes?.conn_row_2).toEqual(["other"]);
    expect(d.hidden).toContain("conn_help");
  });
  it("conn_help carries its text and is not hidden when there are no rows", () => {
    const m = mount(mountDialogs);
    m.store.dispatch({ type: "open_dialog", kind: "connection" });
    m.store.dispatch({ type: "dialog_update", patch: { transport: "ble" } });
    const d = collectDump(m.root as never, {}, 1);
    expect(d.values.conn_help).toBe("Press Scan to look for the amplifier.");
    expect(d.hidden ?? []).not.toContain("conn_help");
  });
});
