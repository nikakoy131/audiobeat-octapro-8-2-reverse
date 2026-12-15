// HPF and LPF panels: type and slope drop-downs with step arrows, frequency slider and box.
import { el } from "../dom";
import { clamp, FILTER_MAX_HZ, FILTER_MIN_HZ, fmtFilterFreq, fmtSlope, fmtType, parseFilterFreq, SLOPES, TYPES } from "../format";
import { element } from "../layout";
import { xoverHzToX, xoverXToHz } from "../scales";
import type { Crossover, MixerState } from "../types";
import { triangleLeft, triangleRight } from "./assets";
import type { Ctx, View } from "./ctx";
import { Dropdown } from "./dropdown";
import { inputBox, slider } from "./widgets";

type Kind = "hpf" | "lpf";

function panel(ctx: Ctx, kind: Kind): View {
  const send = (change: Partial<Crossover>, commit = true): void => {
    const ch = latest?.selected_ch ?? 1;
    ctx.dispatch(kind === "hpf" ? { type: "set_hpf", ch, change, commit } : { type: "set_lpf", ch, change, commit });
  };
  let latest: MixerState | null = null;
  const cur = (): Crossover | null => (latest ? latest.channels[latest.selected_ch - 1][kind] : null);
  const pr = element(`${kind}_panel`);
  const lbl = (text: string, dx: number, dy: number, w = 40, right = false): HTMLElement =>
    el("div", { cls: right ? "lbl r" : "lbl", rect: { x: pr.x + dx, y: pr.y + dy, w, h: 16 }, text });

  const type = new Dropdown({ id: `${kind}_type`, rect: element(`${kind}_type`),
    items: TYPES.map((t) => ({ value: t, label: fmtType(t) })), onPick: (v) => send({ type: v as Crossover["type"] }) });
  const slope = new Dropdown({ id: `${kind}_slope`, rect: element(`${kind}_slope`),
    items: SLOPES.map((v) => ({ value: String(v), label: fmtSlope(v) })), onPick: (v) => send({ slope_db_oct: Number(v) }) });
  const arrow = (id: string, svg: string, onClick: () => void): HTMLElement => {
    const b = el("div", { id, cls: "btn arrow", rect: element(id), html: svg });
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      onClick();
    });
    return b;
  };
  const stepType = (d: number) => (): void => {
    const c = cur();
    if (c) send({ type: TYPES[Math.max(0, Math.min(TYPES.length - 1, TYPES.indexOf(c.type) + d))] });
  };
  const stepSlope = (d: number) => (): void => {
    const c = cur();
    if (!c) return;
    const i = Math.max(0, Math.min(SLOPES.length - 1, SLOPES.indexOf(c.slope_db_oct as (typeof SLOPES)[number]) + d));
    send({ slope_db_oct: SLOPES[i] });
  };

  const sr = element(`${kind}_freq_slider`);
  const sliderEl = el("div", { id: `${kind}_freq_slider`, cls: "hslider", rect: sr });
  const knob = el("div", { cls: "knob" });
  sliderEl.append(el("div", { cls: "track" }), knob);
  const stepFreq = (dir: 1 | -1): void => {
    const c = cur();
    if (c) send({ freq_hz: clamp(Math.round((c.freq_hz + dir * 0.1) * 100) / 100, FILTER_MIN_HZ, FILTER_MAX_HZ) });
  };
  const box = inputBox(`${kind}_freq_box`, element(`${kind}_freq_box`), (t) => {
    const hz = parseFilterFreq(t, kind);
    if (hz !== null) send({ freq_hz: hz });
  }, "box gain", { step: stepFreq, nav: () => undefined });
  slider(sliderEl, ctx.root, {
    axis: "x", sign: 1, halfHit: 8, box: box.el, focusBox: box.focus, step: stepFreq,
    handlePos: () => xoverHzToX(kind, cur()?.freq_hz ?? FILTER_MIN_HZ),
    onMove: (p, commit) => send({ freq_hz: xoverXToHz(kind, p.x) }, commit),
  });

  ctx.root.append(
    el("div", { cls: "phead", rect: { x: pr.x, y: pr.y, w: pr.w, h: 22 } }),
    lbl(kind === "hpf" ? "HPF:" : "LPF:", 10, 24), lbl("Type", 95, 32, 46, true), lbl("Freq", 95, 84, 46, true),
    lbl("Slope:", 95, 138, 46, true),
    type.el, slope.el, sliderEl, box.el,
    arrow(`${kind}_type_prev`, triangleLeft(), stepType(-1)), arrow(`${kind}_type_next`, triangleRight(), stepType(1)),
    arrow(`${kind}_slope_prev`, triangleLeft(), stepSlope(-1)), arrow(`${kind}_slope_next`, triangleRight(), stepSlope(1)),
  );
  return {
    update(s: MixerState): void {
      latest = s;
      const c = s.channels[s.selected_ch - 1][kind];
      const on = s.connection === "connected";
      type.setEnabled(on);
      slope.setEnabled(on);
      type.setValue(c.type);
      slope.setValue(String(c.slope_db_oct));
      knob.style.left = `${xoverHzToX(kind, c.freq_hz) - sr.x - 4}px`;
      box.set(s.loaded[s.selected_ch - 1] === false ? "--" : fmtFilterFreq(c.freq_hz, kind));
    },
  };
}

export function mountXover(ctx: Ctx): View {
  const views = [panel(ctx, "hpf"), panel(ctx, "lpf")];
  return { update: (s) => views.forEach((v) => v.update(s)) };
}
