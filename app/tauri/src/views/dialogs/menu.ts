// Pop-up menu pieces (contracts/dialogs-ui.md "Interaction rules"): a panel of 22 px entries at a
// layout rectangle, and a full-window transparent overlay that dismisses on Escape or an outside
// click. Disabled entries do nothing and keep the menu open.
import { el } from "../../dom";
import type { Rect } from "../../layout";
import { submenuArrow, tick } from "../assets";

export const MENU_ITEM_H = 22;

export interface MenuItem {
  label: string;
  disabled?: boolean;
  arrow?: boolean; // sub-menu marker
  checked?: boolean;
  title?: string; // tooltip
}

export interface PanelOpts {
  id: string; // data-layout of the panel
  itemPrefix: string; // entries are <prefix>_1..n
  rect: Rect;
  items: MenuItem[];
  onPick: (index: number) => void;
  onHover?: (index: number) => void;
}

export function menuPanel(o: PanelOpts): HTMLElement {
  const panel = el("div", { id: o.id, cls: "menu", rect: o.rect });
  const rows: HTMLElement[] = [];
  o.items.forEach((it, i) => {
    const row = el("div", {
      id: `${o.itemPrefix}_${i + 1}`, cls: `menu-item${it.disabled ? " disabled" : ""}`, title: it.title,
      rect: { x: o.rect.x, y: o.rect.y + i * MENU_ITEM_H, w: o.rect.w, h: MENU_ITEM_H },
    });
    row.append(el("span", { cls: "menu-check", html: it.checked ? tick() : "" }), el("span", { cls: "menu-label", text: it.label }));
    if (it.arrow) row.append(el("span", { cls: "menu-arrow", html: submenuArrow() }));
    row.addEventListener("mouseenter", () => {
      rows.forEach((r) => r.classList.remove("hover"));
      row.classList.add("hover");
      o.onHover?.(i);
    });
    row.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!it.disabled) o.onPick(i);
    });
    rows.push(row);
  });
  // panel background and entries are siblings, all in window coordinates
  const wrap = el("div", { cls: "menu-wrap" });
  wrap.addEventListener("click", (e) => e.stopPropagation());
  wrap.append(panel, ...rows);
  return wrap;
}

export interface MenuOverlay {
  el: HTMLElement;
  destroy(): void;
}

/** Full-window transparent layer: outside click and Escape dismiss; nothing reaches the window. */
export function menuOverlay(onDismiss: () => void): MenuOverlay {
  const layer = el("div", { cls: "menu-overlay", rect: { x: 0, y: 0, w: 1200, h: 700 } });
  for (const t of ["pointerdown", "mousedown", "mouseup", "contextmenu"]) layer.addEventListener(t, (e) => e.stopPropagation());
  layer.addEventListener("click", (e) => {
    e.stopPropagation();
    onDismiss();
  });
  const key = (e: KeyboardEvent): void => {
    if (e.key === "Escape") onDismiss();
  };
  document.addEventListener("keydown", key);
  return { el: layer, destroy: () => document.removeEventListener("keydown", key) };
}
