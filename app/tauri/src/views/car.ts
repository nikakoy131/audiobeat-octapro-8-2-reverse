// Car panel: unit boxes, our own car drawing, ten markers with editable delay values.
import { el } from "../dom";
import { DELAY_STEP_MS, fmtDelay, parseDelay } from "../format";
import { element, layout } from "../layout";
import type { DelayUnit, MixerState } from "../types";
import { car, check, marker } from "./assets";
import type { Ctx, View } from "./ctx";
import { inputBox } from "./widgets";

const UNITS: Array<[string, DelayUnit, string]> = [["unit_ms", "ms", "MS"], ["unit_cm", "cm", "CM"], ["unit_in", "inch", "IN"]];

export function mountCar(ctx: Ctx): View {
  const parts: Array<(s: MixerState) => void> = [];
  ctx.root.append(el("div", { id: "car", cls: "car", rect: element("car"), html: car() }));
  for (const [id, unit, text] of UNITS) {
    const r = element(id);
    const box = el("div", { id, cls: "chk", rect: r });
    box.addEventListener("click", () => ctx.dispatch({ type: "set_delay_unit", unit }));
    ctx.root.append(box, el("div", { cls: "lbl", rect: { x: r.x + 18, y: r.y, w: 30, h: r.h }, text }));
    parts.push((s) => {
      box.classList.toggle("on", s.delay_unit === unit);
      box.innerHTML = s.delay_unit === unit ? check() : "";
    });
  }
  for (const m of layout().car.markers) {
    const k = m.k;
    const mk = el("div", { id: `marker_${k}`, cls: "marker", rect: m.marker });
    mk.addEventListener("click", () => ctx.dispatch({ type: "select_marker", k }));
    const val = inputBox(`delay_${k}`, m.value, (t) => {
      const s = latest;
      const ms = s ? parseDelay(t, s.delay_unit) : null;
      if (ms !== null) ctx.dispatch({ type: "set_delay", ch: m.ch, ms, commit: true });
    }, "box delay", { step: (dir) => {
      const cur = latest?.channels[m.ch - 1].delay_ms;
      if (cur !== undefined) ctx.dispatch({ type: "set_delay", ch: m.ch, ms: cur + dir * DELAY_STEP_MS, commit: true });
    } });
    ctx.root.append(mk, val.el);
    parts.push((s) => {
      mk.innerHTML = marker(s.selected_marker === k);
      val.set(fmtDelay(s.channels[m.ch - 1].delay_ms, s.delay_unit));
      val.el.classList.toggle("sel", s.selected_marker === k);
    });
  }
  let latest: MixerState | null = null;
  return {
    update(s: MixerState): void {
      latest = s;
      parts.forEach((f) => f(s));
    },
  };
}
