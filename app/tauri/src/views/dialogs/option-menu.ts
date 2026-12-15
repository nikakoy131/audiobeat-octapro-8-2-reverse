// Option menu (contracts/dialogs-ui.md): Language (sub-menu, English only), Factory Reset (shown but
// permanently disabled: the app never sends it), Sensitivity, Noise gate threshold, Firmware and
// Software Version, Connection... (feature 007). Escape or a click outside closes it; disabled entries keep it open.
import { element } from "../../layout";
import type { DialogKind, MixerState } from "../../types";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { type MenuItem, menuOverlay, menuPanel } from "./menu";
import { el } from "../../dom";

const ITEMS: MenuItem[] = [
  { label: "Language", arrow: true },
  { label: "Factory Reset", disabled: true, title: "Factory reset is not available in this app" },
  { label: "Sensitivity" },
  { label: "Noise gate threshold" },
  { label: "Firmware Version" },
  { label: "Software Version" },
  { label: "Connection..." },
];
const TARGET: Record<number, DialogKind> = { 2: "sensitivity", 3: "noise_gate", 4: "fw_version", 5: "sw_version", 6: "connection" };

export function buildOptionMenu(ctx: Ctx): DialogView {
  const root = el("div", { cls: "option-menu" });
  const overlay = menuOverlay(() => ctx.dispatch({ type: "close_dialog" }));
  const setSub = (sub: null | "language"): void => ctx.dispatch({ type: "dialog_update", patch: { sub } });
  let sub: HTMLElement | null = null;
  const main = menuPanel({
    id: "opt_menu", itemPrefix: "opt_item", rect: element("opt_menu"), items: ITEMS,
    onHover: (i) => setSub(i === 0 ? "language" : null),
    onPick: (i) => {
      if (i === 0) setSub("language");
      else if (TARGET[i]) ctx.dispatch({ type: "open_dialog", kind: TARGET[i] });
    },
  });
  root.append(overlay.el, main);
  return {
    el: root,
    destroy: () => overlay.destroy(),
    update(s: MixerState): void {
      const want = s.dialog?.kind === "option_menu" && s.dialog.sub === "language";
      if (want && !sub) {
        sub = menuPanel({
          id: "opt_lang_menu", itemPrefix: "opt_lang", rect: element("opt_lang_menu"),
          items: [{ label: "English", checked: true }, { label: "Ukrainian", disabled: true, title: "Not available yet" }],
          onPick: () => undefined,
        });
        root.append(sub);
      } else if (!want && sub) {
        sub.remove();
        sub = null;
      }
    },
  };
}
