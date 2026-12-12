// Modal dialog frame (contracts/dialogs-ui.md "Common frame"): a full-window blocker that swallows
// every click and key aimed at the main window, the frame at its layout rectangle, a title bar and
// the x button. Escape does nothing (as in the original); the frame closes on x or a completed
// action. Content is added in window coordinates.
import { el, place } from "../../dom";
import { element } from "../../layout";
import { closeX } from "../assets";

export interface ModalOpts {
  kind: string; // layout ids dlg_<kind>, dlg_<kind>_title, dlg_<kind>_close
  title: string;
  onClose: () => void;
}

export interface Modal {
  el: HTMLElement; // the blocker; append it to the window root
  add(...nodes: Node[]): void;
  setTitle(text: string): void;
}

export function createModal(o: ModalOpts): Modal {
  const blocker = el("div", { cls: "modal-blocker", rect: { x: 0, y: 0, w: 1200, h: 700 } });
  for (const t of ["click", "pointerdown", "mousedown", "mouseup", "wheel", "contextmenu"]) {
    blocker.addEventListener(t, (e) => {
      e.stopPropagation();
      if (e.target === blocker) e.preventDefault();
    });
  }
  const frame = el("div", { id: `dlg_${o.kind}`, cls: "dlg", rect: element(`dlg_${o.kind}`) });
  const title = el("div", { id: `dlg_${o.kind}_title`, cls: "dlg-title", rect: element(`dlg_${o.kind}_title`), text: o.title });
  const close = el("div", { id: `dlg_${o.kind}_close`, cls: "dlg-close", rect: element(`dlg_${o.kind}_close`),
    html: closeX(), title: "Close" });
  close.addEventListener("click", (e) => {
    e.stopPropagation();
    o.onClose();
  });
  blocker.append(frame, title, close);
  return {
    el: blocker,
    add: (...nodes) => blocker.append(...nodes),
    setTitle: (text) => {
      title.textContent = text;
    },
  };
}

/** Body text line at a window-relative rectangle. */
export function dlgText(rect: { x: number; y: number; w: number; h: number }, text: string, cls = "dlg-text"): HTMLElement {
  const t = el("div", { cls, text });
  place(t, rect);
  return t;
}
