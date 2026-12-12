// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { mountEqTable } from "../src/views/eq-table";
import { connected, mount, q } from "./views-helpers";

const open = (ch = 3) => {
  const m = mount(mountEqTable, mountDialogs);
  connected(m, { type: "select_ch", ch });
  q(m, "rst").click();
  return m;
};

describe("EQ reset choice", () => {
  it("RST opens the dialog with All, Current and Cancel", () => {
    const m = open();
    expect(m.store.state.dialog).toEqual({ kind: "eq_reset" });
    expect(q(m, "dlg_eq_reset")).toBeTruthy();
    expect(q(m, "rst_all").textContent).toBe("All");
    expect(q(m, "rst_current").textContent).toBe("Current");
    expect(q(m, "rst_cancel").textContent).toBe("Cancel");
    expect(m.root.textContent).toContain("Reset the EQ of all channels or only the current one?");
  });
  it("Current dispatches eq_reset current and closes; All dispatches all", () => {
    let m = open();
    q(m, "rst_current").click();
    expect(m.sent.at(-1)).toEqual({ type: "eq_reset", scope: "current" });
    expect(m.store.state.dialog).toBeNull();
    m = open();
    q(m, "rst_all").click();
    expect(m.sent.at(-1)).toEqual({ type: "eq_reset", scope: "all" });
    expect(m.store.state.dialog).toBeNull();
  });
  it("Cancel and the close button send nothing", () => {
    const m = open();
    q(m, "rst_cancel").click();
    expect(m.store.state.dialog).toBeNull();
    q(m, "rst").click();
    q(m, "dlg_eq_reset_close").click();
    expect(m.store.state.dialog).toBeNull();
    expect(m.sent.some((a) => a.type === "eq_reset")).toBe(false);
  });
  it("the choice is ignored while disconnected", () => {
    const m = mount(mountEqTable, mountDialogs);
    q(m, "rst").click();
    q(m, "rst_all").click();
    expect(m.sent.some((a) => a.type === "eq_reset")).toBe(false);
    expect(q(m, "dlg_status").textContent).toBe("Not connected");
  });
});
