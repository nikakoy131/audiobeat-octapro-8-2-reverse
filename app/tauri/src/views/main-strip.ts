// The Main column: label, master fader, master mute, dB box.
import { el } from "../dom";
import { fmtMaster, parseMaster } from "../format";
import { element } from "../layout";
import { mainDbToY, mainYToDb } from "../scales";
import type { MixerState } from "../types";
import { speaker, speakerMuted } from "./assets";
import type { Ctx, View } from "./ctx";
import { dragOn, inputBox, tickLabels, tickMarks } from "./widgets";

export function mountMainStrip(ctx: Ctx): View {
  const label = el("div", { id: "main_label", cls: "lbl", rect: element("main_label"), text: "Main" });
  const fr = element("main_fader");
  tickMarks(ctx.root, fr.x + fr.w / 2, mainDbToY, [6, 0, -20, -40, -60], -60, 5, 5);
  tickLabels(ctx.root, fr.x + fr.w / 2, [["6", mainDbToY(6)], ["0", mainDbToY(0)], ["-20", mainDbToY(-20)], ["-40", mainDbToY(-40)], ["OFF", mainDbToY(-60)]]);
  const fader = el("div", { id: "main_fader", cls: "fader", rect: fr });
  const knob = el("div", { cls: "knob" });
  fader.append(el("div", { cls: "track" }), knob);
  dragOn(fader, ctx.root, (p, commit) => ctx.dispatch({ type: "set_master", db: mainYToDb(p.y), commit }));
  const mute = el("div", { id: "main_mute", cls: "icon", rect: element("main_mute"), title: "Master mute (the amp does not report this state back)" });
  mute.addEventListener("click", () => ctx.dispatch({ type: "toggle_master_mute" }));
  const box = inputBox("main_box", element("main_box"), (t) => {
    const db = parseMaster(t);
    if (db !== null) ctx.dispatch({ type: "set_master", db, commit: true });
  });
  ctx.root.append(label, fader, mute, box.el);
  return {
    update(s: MixerState): void {
      knob.style.top = `${mainDbToY(s.master.volume_db) - fr.y - 4}px`;
      mute.innerHTML = s.master.muted ? speakerMuted() : speaker();
      box.set(fmtMaster(s.master.volume_db));
    },
  };
}
