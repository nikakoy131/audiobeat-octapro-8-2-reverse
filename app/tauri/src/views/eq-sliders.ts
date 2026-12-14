// 31 vertical band-gain sliders under the table; dragging acts like a vertical numeral drag.
import { el } from "../dom";
import { element } from "../layout";
import { eqSliderDbToY, eqSliderYToDb } from "../scales";
import type { MixerState } from "../types";
import type { Ctx, View } from "./ctx";
import { slider as bindSlider } from "./widgets";
import { clampGain } from "./eq-graph";
import { snap01 } from "../format";

export function mountEqSliders(ctx: Ctx): View {
  let latest: MixerState | null = null;
  const knobs: HTMLElement[] = [];
  for (let n = 1; n <= 31; n++) {
    const band = n;
    const r = element(`slider_${n}`);
    const slider = el("div", { id: `slider_${n}`, cls: "vslider", rect: r });
    const knob = el("div", { cls: "knob" });
    slider.append(el("div", { cls: "track" }), knob);
    const gainBox = (): HTMLInputElement =>
      (ctx.root.querySelector(`[data-layout="gain_${band}"]`) as HTMLInputElement | null) ?? document.createElement("input");
    const bandOf = (): { s: MixerState; b: { freq_hz: number; gain_db: number; q: number } } | null => {
      const s = latest;
      const b = s?.channels[s.selected_ch - 1].eq.find((x) => x.band === band);
      return s && b ? { s, b } : null;
    };
    const write = (gain_db: number, commit: boolean): void => {
      const c = bandOf();
      if (!c) return;
      if (c.s.selected_band !== band) ctx.dispatch({ type: "select_band", band });
      ctx.dispatch({ type: "set_band", ch: c.s.selected_ch, band, freq_hz: c.b.freq_hz, q: c.b.q, gain_db, commit });
    };
    bindSlider(slider, ctx.root, {
      axis: "y", sign: -1, halfHit: 8, box: gainBox(),
      focusBox: () => { ctx.dispatch({ type: "select_band", band }); gainBox().focus(); },
      handlePos: () => eqSliderDbToY(bandOf()?.b.gain_db ?? 0),
      step: (dir) => { const c = bandOf(); if (c) write(clampGain(snap01(c.b.gain_db + dir * 0.1)), true); },
      onMove: (p, commit) => write(eqSliderYToDb(p.y), commit),
    });
    ctx.root.append(slider);
    knobs.push(knob);
  }
  return {
    update(s: MixerState): void {
      latest = s;
      const eq = s.channels[s.selected_ch - 1].eq;
      knobs.forEach((k, i) => {
        const b = eq[i];
        const top = element(`slider_${i + 1}`).y;
        k.style.top = `${eqSliderDbToY(b ? b.gain_db : 0) - top - 4}px`;
        k.classList.toggle("sel", s.selected_band === i + 1);
      });
    },
  };
}
