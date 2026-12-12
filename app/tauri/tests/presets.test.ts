// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q, val } from "./views-helpers";

const setup = (kind: "save" | "load") => {
  const m = mount(mountTopbar, mountDialogs);
  connected(m, { type: "master_loaded", master: { volume_db: 0, preset_slot: 2 } });
  q(m, kind === "save" ? "save" : "call").click();
  return m;
};

describe("save and load dialogs", () => {
  it("Save and Call open the matching dialog with six slots and the active one highlighted", () => {
    for (const kind of ["save", "load"] as const) {
      const m = setup(kind);
      expect(m.store.state.dialog?.kind).toBe(kind);
      expect(q(m, `dlg_${kind}`)).toBeTruthy();
      expect(q(m, "dlg_" + kind + "_title").textContent).toBe(kind === "save" ? "Save preset" : "Load preset");
      for (let n = 1; n <= 6; n++) expect(q(m, `ps_m${n}`).textContent).toBe(`M${n}`);
      expect(q(m, "ps_m2").classList.contains("sel")).toBe(true);
      expect(q(m, "ps_m3").classList.contains("sel")).toBe(false);
      expect(val(m, "ps_active")).toBe("M2");
      expect(q(m, kind === "save" ? "ps_export" : "ps_import")).toBeTruthy();
    }
  });
  it("shows no highlight while the amp reports no active slot", () => {
    const m = mount(mountTopbar, mountDialogs);
    connected(m);
    q(m, "save").click();
    expect(m.root.querySelectorAll(".dlg-btn.sel").length).toBe(0);
    expect(val(m, "ps_active")).toBe("");
  });
  it("Mn in Save dispatches preset_save and closes", () => {
    const m = setup("save");
    q(m, "ps_m3").click();
    expect(m.sent.at(-1)).toEqual({ type: "preset_save", slot: 3 });
    expect(m.store.state.dialog).toBeNull();
    expect(m.root.querySelector('[data-layout="dlg_save"]')).toBeNull();
  });
  it("Mn in Load dispatches preset_recall, clears the link groups and closes", () => {
    const m = setup("load");
    m.store.dispatch({ type: "toggle_link", ch: 2 });
    q(m, "ps_m4").click();
    expect(m.sent.at(-1)).toEqual({ type: "preset_recall", slot: 4 });
    expect(m.store.state.groups).toEqual([]);
    expect(m.store.state.dialog).toBeNull();
  });
  it("the close button closes without a call; the blocker and Escape do nothing", () => {
    const m = setup("save");
    const n = m.sent.length;
    (m.root.querySelector(".modal-blocker") as HTMLElement).click();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(m.store.state.dialog?.kind).toBe("save");
    q(m, "dlg_save_close").click();
    expect(m.store.state.dialog).toBeNull();
    expect(m.sent.slice(n)).toEqual([{ type: "close_dialog" }]);
  });
  it("Export and Import dispatch their actions (file picking is the writer's job)", () => {
    const m = setup("save");
    q(m, "ps_export").click();
    expect(m.sent.at(-1)).toEqual({ type: "preset_export" });
    q(m, "dlg_save_close").click();
    q(m, "call").click();
    q(m, "ps_import").click();
    expect(m.sent.at(-1)).toEqual({ type: "preset_import" });
  });
  it("shows the progress / result message and disables the buttons while busy", () => {
    const m = setup("load");
    q(m, "ps_import").click();
    m.store.dispatch({ type: "progress", done: 3, total: 12 });
    expect(q(m, "ps_msg").textContent).toBe("3 / 12");
    expect(q(m, "ps_import").classList.contains("disabled")).toBe(true);
    const n = m.sent.length;
    q(m, "ps_m1").click();
    expect(m.sent.length).toBe(n);
  });
  it("ignores slot clicks while disconnected and says so", () => {
    const m = mount(mountTopbar, mountDialogs);
    m.store.dispatch({ type: "open_dialog", kind: "save" });
    q(m, "ps_m1").click();
    expect(m.sent.some((a) => a.type === "preset_save")).toBe(false);
    expect(q(m, "dlg_status").textContent).toBe("Not connected");
  });
});
