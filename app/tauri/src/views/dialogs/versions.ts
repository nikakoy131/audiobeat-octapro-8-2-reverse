// Firmware and Software Version dialogs: one centred text each, in our own wording (research.md D6/D7).
import { el } from "../../dom";
import { element } from "../../layout";
import type { MixerState } from "../../types";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal } from "./modal";

function build(ctx: Ctx, kind: "fw_version" | "sw_version", title: string, textId: string, text: (s: MixerState) => string): DialogView {
  const modal = createModal({ kind, title, onClose: () => ctx.dispatch({ type: "close_dialog" }) });
  const t = el("div", { id: textId, cls: "dlg-text center big", rect: element(textId), val: true });
  modal.add(t);
  return { el: modal.el, update: (s) => { t.textContent = text(s); } };
}

export const buildFirmware = (ctx: Ctx): DialogView =>
  build(ctx, "fw_version", "Firmware Version", "fw_text", (s) => (s.connection === "connected" ? (s.firmware ?? "unknown") : "Not connected"));

export const buildSoftware = (ctx: Ctx): DialogView =>
  build(ctx, "sw_version", "Software Version", "sw_text", (s) => `${s.app_version || "unknown"} (engine ${s.engine_version || "unknown"})`);
