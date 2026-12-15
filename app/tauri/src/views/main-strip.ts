// The Main column: label, master fader, master mute, dB box.
import { el } from "../dom";
import { clamp, fmtMaster, MASTER_MAX, MASTER_MIN, parseMaster, snap01 } from "../format";
import { element } from "../layout";
import { mainDbToY, mainYToDb } from "../scales";
import type { MixerState } from "../types";
import { speaker, speakerMuted } from "./assets";
import type { Ctx, View } from "./ctx";
import { inputBox, slider, tickLabels, tickMarks } from "./widgets";

export function mountMainStrip(ctx: Ctx): View {
  const label = el("div", { id: "main_label", cls: "lbl", rect: element("main_label"), text: "Main" });
  const fr = element("main_fader");
  tickMarks(ctx.root, fr.x + fr.w / 2, mainDbToY, [6, 0, -20, -40, -60], -60, 5, 5);
  tickLabels(ctx.root, fr.x + fr.w / 2, [["6", mainDbToY(6)], ["0", mainDbToY(0)], ["-20", mainDbToY(-20)], ["-40", mainDbToY(-40)], ["OFF", mainDbToY(-60)]]);
  const fader = el("div", { id: "main_fader", cls: "fader", rect: fr });
  const knob = el("div", { cls: "knob" });
  fader.append(el("div", { cls: "track" }), knob);
  let latest: MixerState | null = null;
  const mute = el("div", { id: "main_mute", cls: "icon", rect: element("main_mute"), title: "Master mute (the amp does not report this state back)" });
  mute.addEventListener("click", () => ctx.dispatch({ type: "toggle_master_mute" }));
  const stepMaster = (dir: 1 | -1): void => {
    if (!latest) return;
    const db = clamp(snap01(latest.master.volume_db + dir * 0.1), MASTER_MIN, MASTER_MAX);
    ctx.dispatch({ type: "set_master", db, commit: true });
  };
  const box = inputBox("main_box", element("main_box"), (t) => {
    const db = parseMaster(t);
    if (db !== null) ctx.dispatch({ type: "set_master", db, commit: true });
  }, "box gain", { step: stepMaster, nav: () => undefined });
  slider(fader, ctx.root, {
    axis: "y", sign: -1, halfHit: 7, box: box.el, focusBox: box.focus, step: stepMaster,
    handlePos: () => mainDbToY(latest?.master.volume_db ?? 0),
    onMove: (p, commit) => ctx.dispatch({ type: "set_master", db: mainYToDb(p.y), commit }),
  });
  ctx.root.append(label, fader, mute, box.el);
  return {
    update(s: MixerState): void {
      latest = s;
      for (const e of [fader, box.el]) e.classList.toggle("unloaded", s.connection !== "connected");
      knob.style.top = `${mainDbToY(s.master.volume_db) - fr.y - 4}px`;
      mute.innerHTML = s.master.muted ? speakerMuted() : speaker();
      box.set(fmtMaster(s.master.volume_db));
    },
  };
}
