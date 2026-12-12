// Save and Load dialogs (contracts/dialogs-ui.md): six built-in slots M1..M6 and the computer-file
// button (Export in Save, Import in Load). The active slot comes from MixerState.master.
import { el } from "../../dom";
import { element } from "../../layout";
import type { MixerState } from "../../types";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

export function buildPresets(ctx: Ctx, kind: "save" | "load"): DialogView {
  const save = kind === "save";
  const modal = createModal({ kind, title: save ? "Save preset" : "Load preset", onClose: () => ctx.dispatch({ type: "close_dialog" }) });
  const f = element(`dlg_${kind}`);
  let latest: MixerState | null = null;
  modal.add(dlgText({ x: f.x + 26, y: f.y + 46, w: 320, h: 18 }, save ? "Save as built-in sound effects:" : "Load built-in sound:"));
  const slots: HTMLElement[] = [];
  for (let n = 1; n <= 6; n++) {
    const b = el("div", { id: `ps_m${n}`, cls: "dlg-btn", rect: element(`ps_m${n}`), text: `M${n}` });
    b.style.lineHeight = `${element(`ps_m${n}`).h}px`;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!latest || latest.connection !== "connected" || (latest.dialog && "busy" in latest.dialog && latest.dialog.busy)) return;
      ctx.dispatch(save ? { type: "preset_save", slot: n } : { type: "preset_recall", slot: n });
    });
    slots.push(b);
  }
  modal.add(...slots);
  modal.add(dlgText({ x: f.x + 26, y: f.y + 152, w: 320, h: 18 }, save ? "Save as a computer file:" : "Load the computer file:"));
  const fileId = save ? "ps_export" : "ps_import";
  const fr = element(fileId);
  const file = el("div", { id: fileId, cls: "dlg-btn round", rect: fr, text: save ? "Export" : "Import" });
  file.style.lineHeight = `${fr.h}px`;
  file.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!latest || latest.connection !== "connected" || file.classList.contains("disabled")) return;
    ctx.dispatch(save ? { type: "preset_export" } : { type: "preset_import" });
  });
  const active = el("div", { id: "ps_active", cls: "dlg-meta", val: true });
  active.style.display = "none";
  const msg = el("div", { id: "ps_msg", cls: "dlg-text center", val: true });
  Object.assign(msg.style, { position: "absolute", left: `${f.x + 20}px`, top: `${fr.y + 8}px`, width: `${fr.x - f.x - 30}px`, height: "20px" });
  const status = el("div", { id: "dlg_status", cls: "dlg-text status center" });
  Object.assign(status.style, { position: "absolute", left: `${f.x}px`, top: `${f.y + f.h - 22}px`, width: `${f.w}px`, height: "18px" });
  modal.add(file, active, msg, status);
  return {
    el: modal.el,
    update(s: MixerState): void {
      latest = s;
      const d = s.dialog;
      const busy = !!d && "busy" in d && d.busy;
      const slot = s.master.preset_slot;
      slots.forEach((b, i) => {
        b.classList.toggle("sel", slot === i + 1);
        b.classList.toggle("disabled", busy);
      });
      active.textContent = slot && slot >= 1 && slot <= 6 ? `M${slot}` : "";
      file.classList.toggle("disabled", busy);
      msg.textContent = d && "message" in d && d.message ? d.message : "";
      status.textContent = s.connection === "connected" ? "" : "Not connected";
    },
  };
}
