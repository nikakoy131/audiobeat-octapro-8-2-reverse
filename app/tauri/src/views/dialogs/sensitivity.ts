// Input sensitivity dialog: three exclusive boxes (6 V / 20 V / 36 V). The amp does not report the
// setting back, so the ticked box is the session state.
import { el } from "../../dom";
import { element } from "../../layout";
import type { MixerState, SensitivityName } from "../../types";
import { check } from "../assets";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

const LEVELS: Array<{ level: SensitivityName; text: string }> = [
  { level: "6v", text: "6V" }, { level: "20v", text: "20V" }, { level: "36v", text: "36V" },
];

export function buildSensitivity(ctx: Ctx): DialogView {
  const modal = createModal({ kind: "sensitivity", title: "Input sensitivity", onClose: () => ctx.dispatch({ type: "close_dialog" }) });
  let latest: MixerState | null = null;
  const boxes = LEVELS.map((l, i) => {
    const r = element(`sens_box_${i + 1}`);
    const b = el("div", { id: `sens_box_${i + 1}`, cls: "dlg-box", rect: r, title: "Not read back from the amp" });
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (latest?.connection === "connected") ctx.dispatch({ type: "set_sensitivity", level: l.level });
    });
    modal.add(b, dlgText({ x: r.x + 28, y: r.y - 2, w: 160, h: 18 }, `Sensitivity ${l.text}`));
    return b;
  });
  const active = el("div", { id: "sens_active", cls: "dlg-meta", val: true });
  active.style.display = "none";
  const f = element("dlg_sensitivity");
  const status = el("div", { id: "dlg_status", cls: "dlg-text status center" });
  Object.assign(status.style, { position: "absolute", left: `${f.x}px`, top: `${f.y + f.h - 22}px`, width: `${f.w}px`, height: "18px" });
  modal.add(active, status);
  return {
    el: modal.el,
    update(s: MixerState): void {
      latest = s;
      LEVELS.forEach((l, i) => {
        const on = s.session.sensitivity === l.level;
        boxes[i].classList.toggle("on", on);
        boxes[i].innerHTML = on ? check() : "";
        if (on) active.textContent = l.text;
      });
      status.textContent = s.connection === "connected" ? "" : "Not connected";
    },
  };
}
