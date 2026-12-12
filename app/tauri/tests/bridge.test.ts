// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { mountLinkRow } from "../src/views/link-row";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, val } from "./views-helpers";

const open = () => {
  const m = mount(mountTopbar, mountLinkRow, mountDialogs);
  connected(m);
  q(m, "bridge").click();
  return m;
};

describe("bridge dialog", () => {
  it("the Bridge button opens it with the warning, an unticked box and OK / Cancel", () => {
    const m = open();
    expect(m.store.state.dialog).toEqual({ kind: "bridge", pending: false });
    expect(q(m, "dlg_bridge")).toBeTruthy();
    expect(m.root.textContent).toContain("CH7 Bridges with CH8");
    expect(q(m, "br_box").title).toContain("not read back");
    expect(val(m, "br_box")).toBe("off");
    expect(q(m, "br_ok").textContent).toBe("OK");
    expect(q(m, "br_cancel").textContent).toBe("Cancel");
  });
  it("ticking the box only changes the dialog; OK with a change dispatches bridge_ok and clears the links", () => {
    const m = open();
    q(m, "br_box").click();
    expect(val(m, "br_box")).toBe("on");
    m.store.dispatch({ type: "toggle_link", ch: 2 });
    q(m, "br_ok").click();
    expect(m.sent.at(-1)).toEqual({ type: "bridge_ok" });
    expect(m.store.state.groups).toEqual([]);
    expect(m.store.state.session.bridged).toBe(true);
    expect(m.store.state.dialog).toBeNull();
  });
  it("shows the session state when reopened and OK unchanged only closes", () => {
    const m = open();
    q(m, "br_box").click();
    q(m, "br_ok").click();
    q(m, "bridge").click();
    expect(val(m, "br_box")).toBe("on");
    q(m, "br_ok").click();
    expect(m.sent.at(-1)).toEqual({ type: "bridge_ok" });
    expect(m.store.state.session.bridged).toBe(true);
  });
  it("Cancel and the close button send nothing and keep the session state", () => {
    const m = open();
    q(m, "br_box").click();
    q(m, "br_cancel").click();
    expect(m.store.state.session.bridged).toBe(false);
    expect(m.store.state.dialog).toBeNull();
    expect(m.sent.some((a) => a.type === "bridge_ok")).toBe(false);
    q(m, "bridge").click();
    q(m, "dlg_bridge_close").click();
    expect(m.store.state.dialog).toBeNull();
    expect(m.sent.some((a) => a.type === "bridge_ok")).toBe(false);
  });
  it("OK and the box are ignored while disconnected", () => {
    const m = mount(mountTopbar, mountDialogs);
    m.store.dispatch({ type: "open_dialog", kind: "bridge" });
    q(m, "br_box").click();
    q(m, "br_ok").click();
    expect(m.sent.some((a) => a.type === "dialog_update" || a.type === "bridge_ok")).toBe(false);
    expect(q(m, "dlg_status").textContent).toBe("Not connected");
  });
});
