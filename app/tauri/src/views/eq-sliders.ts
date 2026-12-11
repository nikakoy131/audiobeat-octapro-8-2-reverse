// 31 vertical band-gain sliders under the table; dragging acts like a vertical numeral drag.
import { el } from "../dom";
import { element } from "../layout";
import { eqSliderDbToY, eqSliderYToDb } from "../scales";
import type { MixerState } from "../types";
import type { Ctx, View } from "./ctx";
import { dragOn } from "./widgets";

export function mountEqSliders(ctx: Ctx): View {
  let latest: MixerState | null = null;
  const knobs: HTMLElement[] = [];
  for (let n = 1; n <= 31; n++) {
    const band = n;
    const r = element(`slider_${n}`);
    const slider = el("div", { id: `slider_${n}`, cls: "vslider", rect: r });
    const knob = el("div", { cls: "knob" });
    slider.append(el("div", { cls: "track" }), knob);
    dragOn(slider, ctx.root, (p, commit) => {
      const s = latest;
      if (!s) return;
      const b = s.channels[s.selected_ch - 1].eq.find((x) => x.band === band);
      if (!b) return;
      if (s.selected_band !== band) ctx.dispatch({ type: "select_band", band });
      ctx.dispatch({ type: "set_band", ch: s.selected_ch, band, freq_hz: b.freq_hz, q: b.q, gain_db: eqSliderYToDb(p.y), commit });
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
