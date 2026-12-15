// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { mountTopbar } from "../src/views/topbar";
import { connected, mount, q } from "./views-helpers";

export const openMenu = () => {
  const m = mount(mountTopbar, mountDialogs);
  connected(m);
  q(m, "option").click();
  return m;
};

describe("option menu", () => {
  it("opens from the Option button with seven entries in the original's order and lights the button", () => {
    const m = openMenu();
    expect(m.store.state.dialog).toEqual({ kind: "option_menu", sub: null });
    const labels = [1, 2, 3, 4, 5, 6, 7].map((n) => q(m, `opt_item_${n}`).textContent);
    expect(labels).toEqual(["Language", "Factory Reset", "Sensitivity", "Noise gate threshold", "Firmware Version", "Software Version", "Connection..."]);
    expect(q(m, "option").classList.contains("lit")).toBe(true);
  });
  it("the Option button, an outside click and Escape close it without a call", () => {
    let m = openMenu();
    q(m, "option").click();
    expect(m.store.state.dialog).toBeNull();
    m = openMenu();
    (m.root.querySelector(".menu-overlay") as HTMLElement).click();
    expect(m.store.state.dialog).toBeNull();
    m = openMenu();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(m.store.state.dialog).toBeNull();
    expect(m.sent.every((a) => a.type === "open_dialog" || a.type === "close_dialog")).toBe(true);
  });
  it("hovering Language opens the sub-menu with English active and Ukrainian disabled", () => {
    const m = openMenu();
    expect(m.root.querySelector('[data-layout="opt_lang_menu"]')).toBeNull();
    q(m, "opt_item_1").dispatchEvent(new MouseEvent("mouseenter"));
    expect(m.store.state.dialog).toEqual({ kind: "option_menu", sub: "language" });
    expect(q(m, "opt_lang_1").textContent).toBe("English");
    expect(q(m, "opt_lang_1").querySelector("svg")).not.toBeNull();
    expect(q(m, "opt_lang_2").classList.contains("disabled")).toBe(true);
    const n = m.sent.length;
    q(m, "opt_lang_2").click();
    q(m, "opt_lang_1").click();
    expect(m.sent.length).toBe(n);
    expect(m.store.state.dialog?.kind).toBe("option_menu");
    q(m, "opt_item_3").dispatchEvent(new MouseEvent("mouseenter"));
    expect(m.store.state.dialog).toEqual({ kind: "option_menu", sub: null });
  });
  it("Factory Reset is disabled with a tooltip and does nothing at all", () => {
    const m = openMenu();
    const before = m.store.state;
    const n = m.sent.length;
    const item = q(m, "opt_item_2");
    expect(item.classList.contains("disabled")).toBe(true);
    expect(item.title).toContain("not available");
    item.click();
    expect(m.sent.length).toBe(n);
    expect(m.store.state).toBe(before);
  });
  it("Sensitivity, Noise gate, Firmware and Software Version open their dialogs", () => {
    const kinds = ["sensitivity", "noise_gate", "fw_version", "sw_version"];
    [3, 4, 5, 6].forEach((item, i) => {
      const m = openMenu();
      q(m, `opt_item_${item}`).click();
      expect(m.store.state.dialog?.kind).toBe(kinds[i]);
      expect(q(m, `dlg_${kinds[i]}`)).toBeTruthy();
    });
  });
});

describe("option menu item 7 (feature 007)", () => {
  it("Connection... opens the Connection dialog", () => {
    const m = openMenu();
    q(m, "opt_item_7").click();
    expect(m.store.state.dialog?.kind).toBe("connection");
    expect(m.root.querySelector('[data-layout="dlg_connection"]')).not.toBeNull();
  });
  it("the menu panel is 154 px high at its layout rectangle", () => {
    const m = openMenu();
    expect(q(m, "opt_menu").style.height).toBe("154px");
    expect(q(m, "opt_item_7").style.top).toBe("185px");
  });
});
