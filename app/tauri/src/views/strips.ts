// The ten channel columns: CH button, speaker type, fader, mute, solo, gain box, phase box.
import { el } from "../dom";
import { fmtGain, fmtPhase, GAIN_MAX, GAIN_MIN, parseGain, snap01 } from "../format";
import { clamp } from "../format";
import { element } from "../layout";
import { faderDbToY, faderYToDb } from "../scales";
import { SPEAKER_NAMES, type MixerState, type SpeakerName } from "../types";
import { speaker, speakerMuted } from "./assets";
import type { Ctx, View } from "./ctx";
import { Dropdown } from "./dropdown";
import { isLinked, linkMembers as linkMembersOf } from "../store";
import { button, inputBox, slider, tickLabels, tickMarks } from "./widgets";

const SPEAKER_ITEMS = SPEAKER_NAMES.map((n) => ({ value: n, label: n.toUpperCase() }));

export function mountStrips(ctx: Ctx): View {
  const parts: Array<(s: MixerState) => void> = [];
  let latest: MixerState | null = null;
  for (let n = 1; n <= 10; n++) {
    const ch = n;
    const chBtn = button(`ch_btn_${n}`, element(`ch_btn_${n}`), `CH${n}`, () => {
      ctx.dispatch({ type: "select_ch", ch });
      // the original puts the keyboard focus on band 1's Q cell
      (ctx.root.querySelector('[data-layout="q_1"]') as HTMLElement | null)?.focus();
    }, "chbtn");
    const spk = new Dropdown({ id: `spk_${n}`, rect: element(`spk_${n}`), items: SPEAKER_ITEMS,
      onPick: (v) => ctx.dispatch({ type: "set_speaker", ch, speaker: v as SpeakerName }) });
    const fr = element(`fader_${n}`);
    tickMarks(ctx.root, fr.x + fr.w / 2, faderDbToY, [0, -20, -40, -60], -60, 0);
    tickLabels(ctx.root, fr.x + fr.w / 2, [["0", faderDbToY(0)], ["-20", faderDbToY(-20)], ["-40", faderDbToY(-40)], ["OFF", faderDbToY(-60)]]);
    const fader = el("div", { id: `fader_${n}`, cls: "fader", rect: fr });
    const knob = el("div", { cls: "knob" });
    fader.append(el("div", { cls: "track" }), knob);
    const mute = el("div", { id: `mute_${n}`, cls: "icon", rect: element(`mute_${n}`) });
    mute.addEventListener("click", () => ctx.dispatch({ type: "toggle_mute", ch }));
    const solo = button(`solo_${n}`, element(`solo_${n}`), "S", () => ctx.dispatch({ type: "toggle_solo", ch }), "solo");
    const stepGain = (dir: 1 | -1): void => {
      if (!latest) return;
      const db = clamp(snap01(latest.channels[n - 1].gain_db + dir * 0.1), GAIN_MIN, GAIN_MAX);
      ctx.dispatch({ type: "set_gain", ch, db, commit: true });
    };
    const gain = inputBox(`gain_box_${n}`, element(`gain_box_${n}`), (t) => {
      const db = parseGain(t);
      if (db !== null) ctx.dispatch({ type: "set_gain", ch, db, commit: true });
    }, "box gain", { step: stepGain, nav: () => undefined });
    slider(fader, ctx.root, {
      axis: "y", sign: -1, halfHit: 7, box: gain.el, focusBox: gain.focus, step: stepGain,
      handlePos: () => faderDbToY(latest?.channels[n - 1].gain_db ?? 0),
      onMove: (p, commit) => ctx.dispatch({ type: "set_gain", ch, db: faderYToDb(p.y), commit }),
    });
    const phase = el("div", { id: `phase_${n}`, cls: "box phase", rect: element(`phase_${n}`), val: true });
    phase.addEventListener("click", () => ctx.dispatch({ type: "toggle_phase", ch }));
    ctx.root.append(chBtn, spk.el, fader, mute, solo, gain.el, phase);

    parts.push((s) => {
      const c = s.channels[n - 1];
      const on = s.connection === "connected";
      chBtn.classList.toggle("member", s.selected_ch !== n && linkMembersOf(s).includes(n));
      chBtn.classList.toggle("on", s.selected_ch === n);
      spk.setEnabled(on && !isLinked(s, n)); // speaker types of linked channels are locked
      spk.setValue(SPEAKER_NAMES[c.speaker_type - 1] ?? "ff");
      // a channel that is not read yet: `--`, fader at the bottom, drawn at half strength
      const ld = s.loaded[n - 1] !== false;
      for (const e of [fader, mute, spk.el, gain.el, phase, solo]) e.classList.toggle("unloaded", !ld);
      knob.style.top = `${faderDbToY(ld ? c.gain_db : GAIN_MIN) - fr.y - 4}px`;
      mute.innerHTML = c.muted ? speakerMuted() : speaker();
      solo.classList.toggle("on", s.solo === n);
      gain.set(ld ? fmtGain(c.gain_db) : "--");
      phase.textContent = ld ? fmtPhase(c.phase_inverted) : "--";
      phase.classList.toggle("blue", c.phase_inverted);
    });
  }
  return { update: (s) => { latest = s; parts.forEach((f) => f(s)); } };
}
