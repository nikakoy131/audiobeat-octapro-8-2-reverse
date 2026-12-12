// Noise gate threshold dialog (research.md C8): Get measures the amp's current threshold, Set
// writes the typed one (clamped -100..0 dB, invalid text reverts), ON/OFF is the session switch.
import { el } from "../../dom";
import { element } from "../../layout";
import type { MixerState } from "../../types";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

export function buildNoiseGate(ctx: Ctx): DialogView {
  const modal = createModal({ kind: "noise_gate", title: "Noise gate threshold", onClose: () => ctx.dispatch({ type: "close_dialog" }) });
  let latest: MixerState | null = null;
  const online = (): boolean => latest?.connection === "connected";
  const f = element("dlg_noise_gate");
  modal.add(dlgText({ x: f.x + 20, y: f.y + 48, w: f.w - 40, h: 34 }, "Caution. Keep the volume at minimum while measuring.", "dlg-text wrap"));
  const field = el("input", { id: "ng_field", cls: "dlg-field", rect: element("ng_field"), val: true });
  field.type = "text";
  field.spellcheck = false;
  const shown = (): string => (latest?.dialog?.kind === "noise_gate" ? latest.dialog.text : "");
  const set = (): void => {
    const t = field.value.trim();
    if (!online() || !/^-?\d+(\.\d+)?$/.test(t)) {
      field.value = shown();
      return;
    }
    ctx.dispatch({ type: "noise_gate_set", text: t });
    field.value = shown();
  };
  field.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") set();
    else if (e.key === "Escape") field.value = shown();
  });
  const mk = (id: string, text: string, onClick: () => void): HTMLElement => {
    const b = el("div", { id, cls: "dlg-btn", rect: element(id), text });
    b.style.lineHeight = `${element(id).h}px`;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (online()) onClick();
    });
    return b;
  };
  const get = mk("ng_get", "Get", () => ctx.dispatch({ type: "noise_gate_get" }));
  const setBtn = mk("ng_set", "Set", set);
  const onoff = el("div", { id: "ng_onoff", cls: "dlg-onoff", rect: element("ng_onoff"), title: "Not read back from the amp" });
  onoff.addEventListener("click", (e) => {
    e.stopPropagation();
    if (online()) ctx.dispatch({ type: "toggle_gate" });
  });
  const msg = dlgText({ x: f.x + 20, y: f.y + 148, w: f.w - 40, h: 14 }, "", "dlg-text status center");
  const status = el("div", { id: "dlg_status", cls: "dlg-text status center" });
  Object.assign(status.style, { position: "absolute", left: `${f.x}px`, top: `${f.y + f.h - 22}px`, width: `${f.w}px`, height: "18px" });
  modal.add(field, get, setBtn, onoff, msg, status);
  return {
    el: modal.el,
    update(s: MixerState): void {
      latest = s;
      if (document.activeElement !== field) field.value = shown();
      onoff.textContent = s.session.gate_on ? "ON" : "OFF";
      const d = s.dialog;
      msg.textContent = d?.kind === "noise_gate" && d.message ? d.message : "";
      status.textContent = s.connection === "connected" ? "" : "Not connected";
    },
  };
}
