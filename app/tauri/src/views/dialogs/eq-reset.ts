// EQ reset choice (research.md C5): the original asks whether to reset all channels' EQ or only
// the current one; Cancel and the close button send nothing.
import { el } from "../../dom";
import { element } from "../../layout";
import type { MixerState } from "../../types";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

export function buildEqReset(ctx: Ctx): DialogView {
  const close = (): void => ctx.dispatch({ type: "close_dialog" });
  const modal = createModal({ kind: "eq_reset", title: "EQ reset", onClose: close });
  const f = element("dlg_eq_reset");
  let latest: MixerState | null = null;
  modal.add(dlgText({ x: f.x + 20, y: f.y + 62, w: f.w - 40, h: 40 }, "Reset the EQ of all channels or only the current one?", "dlg-text center"));
  const mk = (id: string, text: string, onClick: () => void, needsAmp: boolean): HTMLElement => {
    const b = el("div", { id, cls: "dlg-btn", rect: element(id), text });
    b.style.lineHeight = `${element(id).h}px`;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!needsAmp || latest?.connection === "connected") onClick();
    });
    return b;
  };
  const status = el("div", { id: "dlg_status", cls: "dlg-text status center" });
  Object.assign(status.style, { position: "absolute", left: `${f.x}px`, top: `${f.y + f.h - 22}px`, width: `${f.w}px`, height: "18px" });
  modal.add(
    mk("rst_all", "All", () => ctx.dispatch({ type: "eq_reset", scope: "all" }), true),
    mk("rst_current", "Current", () => ctx.dispatch({ type: "eq_reset", scope: "current" }), true),
    mk("rst_cancel", "Cancel", close, false),
    status,
  );
  return {
    el: modal.el,
    update(s: MixerState): void {
      latest = s;
      status.textContent = s.connection === "connected" ? "" : "Not connected";
    },
  };
}
