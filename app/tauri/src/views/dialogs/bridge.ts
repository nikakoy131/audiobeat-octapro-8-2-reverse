// Bridge dialog: CH7 and CH8 into one bridged output. The amp does not report the state back, so
// the box shows the session state (MixerState.session.bridged); OK applies a change, Cancel and
// the close button send nothing.
import { el } from "../../dom";
import { element } from "../../layout";
import type { MixerState } from "../../types";
import { check } from "../assets";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

export function buildBridge(ctx: Ctx): DialogView {
  const close = (): void => ctx.dispatch({ type: "close_dialog" });
  const modal = createModal({ kind: "bridge", title: "Bridge", onClose: close });
  const f = element("dlg_bridge");
  let latest: MixerState | null = null;
  const online = (): boolean => latest?.connection === "connected";
  modal.add(
    dlgText({ x: f.x + 26, y: f.y + 52, w: f.w - 52, h: 40 }, "Bridging joins two outputs into one output with double the power. Check the speaker wiring first, a wrong connection can damage the amp.", "dlg-text wrap"),
    dlgText({ x: element("br_box").x + 28, y: element("br_box").y + 1, w: 220, h: 18 }, "CH7 Bridges with CH8"),
  );
  const box = el("div", { id: "br_box", cls: "dlg-box", rect: element("br_box"), val: true, title: "Bridge state is not read back from the amp" });
  box.addEventListener("click", (e) => {
    e.stopPropagation();
    const d = latest?.dialog;
    if (!online() || d?.kind !== "bridge") return;
    ctx.dispatch({ type: "dialog_update", patch: { pending: !d.pending } });
  });
  const mk = (id: string, text: string, onClick: () => void): HTMLElement => {
    const b = el("div", { id, cls: "dlg-btn", rect: element(id), text });
    b.style.lineHeight = `${element(id).h}px`;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      onClick();
    });
    return b;
  };
  const ok = mk("br_ok", "OK", () => {
    if (online()) ctx.dispatch({ type: "bridge_ok" });
  });
  const cancel = mk("br_cancel", "Cancel", close);
  const status = el("div", { id: "dlg_status", cls: "dlg-text status center" });
  Object.assign(status.style, { position: "absolute", left: `${f.x}px`, top: `${f.y + f.h - 22}px`, width: `${f.w}px`, height: "18px" });
  modal.add(box, ok, cancel, status);
  return {
    el: modal.el,
    update(s: MixerState): void {
      latest = s;
      const on = s.dialog?.kind === "bridge" && s.dialog.pending;
      box.classList.toggle("on", on);
      box.innerHTML = on ? check() : "";
      box.append(el("span", { cls: "sr", text: on ? "on" : "off" }));
      status.textContent = s.connection === "connected" ? "" : "Not connected";
    },
  };
}
