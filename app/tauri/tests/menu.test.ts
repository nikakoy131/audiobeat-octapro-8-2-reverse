// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { menuOverlay, menuPanel } from "../src/views/dialogs/menu";
import type { MenuItem } from "../src/views/dialogs/menu";

function build(items: MenuItem[] = [{ label: "A" }, { label: "B", disabled: true }, { label: "C", arrow: true }], hooks: { pick?: (i: number) => void; dismiss?: () => void; hover?: (i: number) => void } = {}) {
  document.body.innerHTML = "";
  const root = document.createElement("div");
  document.body.appendChild(root);
  const overlay = menuOverlay(hooks.dismiss ?? (() => undefined));
  const panel = menuPanel({ id: "opt_menu", itemPrefix: "opt_item", rect: { x: 936, y: 53, w: 178, h: 66 }, items,
    onPick: hooks.pick ?? (() => undefined), onHover: hooks.hover });
  overlay.el.appendChild(panel);
  root.appendChild(overlay.el);
  return { root, overlay, panel };
}
const q = (root: HTMLElement, id: string) => root.querySelector(`[data-layout="${id}"]`) as HTMLElement;

describe("menu", () => {
  it("opens below its button at the layout rectangle with 22 px entries", () => {
    const { root } = build();
    const p = q(root, "opt_menu");
    expect([p.style.left, p.style.top, p.style.width]).toEqual(["936px", "53px", "178px"]);
    expect(q(root, "opt_item_2").style.top).toBe("75px");
    expect(q(root, "opt_item_3").style.height).toBe("22px");
    expect(q(root, "opt_item_1").textContent).toContain("A");
  });
  it("hover highlights the entry and reports it", () => {
    const hover = vi.fn();
    const { root } = build(undefined, { hover });
    const it1 = q(root, "opt_item_1");
    it1.dispatchEvent(new MouseEvent("mouseenter", { bubbles: false }));
    expect(it1.classList.contains("hover")).toBe(true);
    expect(hover).toHaveBeenCalledWith(0);
    q(root, "opt_item_3").dispatchEvent(new MouseEvent("mouseenter"));
    expect(it1.classList.contains("hover")).toBe(false);
  });
  it("a pick reports the index; disabled entries do nothing and keep the menu open", () => {
    const pick = vi.fn();
    const dismiss = vi.fn();
    const { root } = build(undefined, { pick, dismiss });
    q(root, "opt_item_2").click();
    expect(pick).not.toHaveBeenCalled();
    expect(dismiss).not.toHaveBeenCalled();
    q(root, "opt_item_1").click();
    expect(pick).toHaveBeenCalledWith(0);
    expect(q(root, "opt_item_2").classList.contains("disabled")).toBe(true);
  });
  it("Escape and a click outside the panel dismiss; clicks inside do not", () => {
    const dismiss = vi.fn();
    const { overlay, panel } = build(undefined, { dismiss });
    panel.click();
    expect(dismiss).not.toHaveBeenCalled();
    overlay.el.click();
    expect(dismiss).toHaveBeenCalledTimes(1);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(dismiss).toHaveBeenCalledTimes(2);
    overlay.destroy();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(dismiss).toHaveBeenCalledTimes(2);
  });
  it("shows a tick, an arrow and a tooltip on request", () => {
    const { root } = build([{ label: "X", checked: true }, { label: "Y", arrow: true, title: "why" }]);
    expect(q(root, "opt_item_1").querySelector("svg")).not.toBeNull();
    expect(q(root, "opt_item_2").title).toBe("why");
    expect(q(root, "opt_item_2").querySelector("svg")).not.toBeNull();
  });
});
