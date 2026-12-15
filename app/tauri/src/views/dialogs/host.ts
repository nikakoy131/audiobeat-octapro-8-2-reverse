// Dialog host: builds the view of the open dialog (MixerState.dialog.kind) on a layer above the
// window, rebuilds it when the kind changes and removes it when the dialog closes.
import { el } from "../../dom";
import type { DialogKind, MixerState } from "../../types";
import type { Ctx, View } from "../ctx";
import { buildBridge } from "./bridge";
import { buildConnection } from "./connection";
import { buildEqReset } from "./eq-reset";
import { buildNoiseGate } from "./noise-gate";
import { buildOptionMenu } from "./option-menu";
import { buildSensitivity } from "./sensitivity";
import { buildFirmware, buildSoftware } from "./versions";
import { buildPresets } from "./presets";

export interface DialogView {
  el: HTMLElement;
  update(s: MixerState): void;
  destroy?(): void;
}
export type DialogBuilder = (ctx: Ctx) => DialogView;

const BUILDERS: Partial<Record<DialogKind, DialogBuilder>> = {
  bridge: buildBridge,
  connection: buildConnection,
  eq_reset: buildEqReset,
  option_menu: buildOptionMenu,
  sensitivity: buildSensitivity,
  noise_gate: buildNoiseGate,
  fw_version: buildFirmware,
  sw_version: buildSoftware,
  save: (ctx) => buildPresets(ctx, "save"),
  load: (ctx) => buildPresets(ctx, "load"),
};

export function mountDialogs(ctx: Ctx): View {
  const layer = el("div", { cls: "dialog-layer" });
  layer.style.cssText = "position:absolute;left:0;top:0;width:0;height:0";
  ctx.root.append(layer);
  let kind: DialogKind | null = null;
  let current: DialogView | null = null;
  return {
    update(s: MixerState): void {
      const want = s.dialog?.kind ?? null;
      if (want !== kind) {
        current?.destroy?.();
        layer.replaceChildren();
        current = null;
        kind = want;
        const b = want ? BUILDERS[want] : undefined;
        if (b) {
          current = b(ctx);
          layer.append(current.el);
        }
      }
      current?.update(s);
    },
  };
}
