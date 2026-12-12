// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest";
import { element } from "../src/layout";
import { createModal } from "../src/views/dialogs/modal";

function open(onClose = () => undefined) {
  document.body.innerHTML = "";
  const root = document.createElement("div");
  document.body.appendChild(root);
  const m = createModal({ kind: "bridge", title: "Bridge", onClose });
  root.appendChild(m.el);
  return { root, m };
}
const q = (root: HTMLElement, id: string) => root.querySelector(`[data-layout="${id}"]`) as HTMLElement;

describe("modal frame", () => {
  it("places the frame, title bar and close button at the layout rectangles", () => {
    const { root } = open();
    for (const id of ["dlg_bridge", "dlg_bridge_title", "dlg_bridge_close"]) {
      const r = element(id);
      const e = q(root, id);
      expect([e.style.left, e.style.top, e.style.width, e.style.height]).toEqual([`${r.x}px`, `${r.y}px`, `${r.w}px`, `${r.h}px`]);
    }
    expect(q(root, "dlg_bridge_title").textContent).toBe("Bridge");
  });
  it("the x button closes", () => {
    const onClose = vi.fn();
    const { root } = open(onClose);
    q(root, "dlg_bridge_close").click();
    expect(onClose).toHaveBeenCalledTimes(1);
  });
  it("the blocker swallows clicks outside the frame and covers the whole window", () => {
    const onClose = vi.fn();
    const { root, m } = open(onClose);
    expect(m.el.style.left).toBe("0px");
    expect(m.el.style.width).toBe("1200px");
    const seen = vi.fn();
    root.addEventListener("click", seen);
    m.el.click();
    m.el.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
    expect(seen).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });
  it("Escape does nothing", () => {
    const onClose = vi.fn();
    open(onClose);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(onClose).not.toHaveBeenCalled();
    expect(document.querySelector('[data-layout="dlg_bridge"]')).not.toBeNull();
  });
  it("content added to the modal lives in window coordinates", () => {
    const { root, m } = open();
    const x = document.createElement("div");
    m.add(x);
    expect(root.contains(x)).toBe(true);
  });
});
