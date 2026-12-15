// Band table (Num, Q, Gain, Freq rows x 31 columns) plus the PEQ, Pass and RST buttons.
import { el } from "../dom";
import { fmtEqFreq, fmtOneDecimal, snap01 } from "../format";
import { element } from "../layout";
import type { MixerState } from "../types";
import type { Ctx, View } from "./ctx";
import { clampFreq, clampGain, clampQ, parseField } from "./eq-graph";
import { button, inactiveButton, inputBox } from "./widgets";

export function mountEqTable(ctx: Ctx): View {
  const parts: Array<(s: MixerState) => void> = [];
  const rowLabels: Array<[string, number]> = [["Num", 284], ["Q", 302], ["Gain", 324], ["Freq", 430]];
  for (const [t, y] of rowLabels) ctx.root.append(el("div", { cls: "lbl r", rect: { x: 8, y, w: 38, h: 16 }, text: t }));
  const edit = (band: number, field: "q" | "gain_db" | "freq_hz", kind: "q" | "gain" | "freq") => (text: string): void => {
    const v = parseField(kind, text);
    // read the current band through the last state seen by this table
    const s = latest;
    if (v === null || !s) return;
    const b = s.channels[s.selected_ch - 1].eq.find((x) => x.band === band);
    if (!b) return;
    ctx.dispatch({
      type: "set_band", ch: s.selected_ch, band, commit: true,
      freq_hz: b.freq_hz, gain_db: b.gain_db, q: b.q, [field]: v,
    } as never);
  };
  let latest: MixerState | null = null;
  const stepOf = (band: number, field: "q" | "gain_db" | "freq_hz") => (dir: 1 | -1): void => {
    const s = latest;
    const b = s?.channels[s.selected_ch - 1].eq.find((x) => x.band === band);
    if (!s || !b) return;
    const v = field === "freq_hz" ? clampFreq(Math.round((b.freq_hz + dir * 0.1) * 100) / 100)
      : field === "gain_db" ? clampGain(snap01(b.gain_db + dir * 0.1)) : clampQ(snap01(b.q + dir * 0.1));
    ctx.dispatch({ type: "set_band", ch: s.selected_ch, band, commit: true,
      freq_hz: b.freq_hz, gain_db: b.gain_db, q: b.q, [field]: v } as never);
  };
  // Left / Right walk the bands: select the neighbour and focus the same row there
  const navOf = (band: number, kind: "q" | "gain" | "freq") => (dir: 1 | -1): void => {
    const to = Math.max(1, Math.min(31, band + dir));
    ctx.dispatch({ type: "select_band", band: to });
    (ctx.root.querySelector(`[data-layout="${kind}_${to}"]`) as HTMLElement | null)?.focus();
  };
  for (let n = 1; n <= 31; n++) {
    const band = n;
    const num = el("div", { id: `num_${n}`, cls: "box numcell", rect: element(`num_${n}`), val: true, text: String(n).padStart(2, "0") });
    num.addEventListener("click", () => ctx.dispatch({ type: "select_band", band }));
    const q = inputBox(`q_${n}`, element(`q_${n}`), edit(band, "q", "q"), "box cell", { step: stepOf(band, "q"), nav: navOf(band, "q") });
    const gain = inputBox(`gain_${n}`, element(`gain_${n}`), edit(band, "gain_db", "gain"), "box cell",
      { step: stepOf(band, "gain_db"), nav: navOf(band, "gain"), wheelAlways: true });
    const freq = inputBox(`freq_${n}`, element(`freq_${n}`), edit(band, "freq_hz", "freq"), "box cell", { step: stepOf(band, "freq_hz"), nav: navOf(band, "freq") });
    for (const b of [q, gain, freq]) b.el.addEventListener("focus", () => ctx.dispatch({ type: "select_band", band }));
    ctx.root.append(num, q.el, gain.el, freq.el);
    parts.push((s) => {
      const b = s.channels[s.selected_ch - 1].eq.find((x) => x.band === band);
      const sel = s.selected_band === band;
      for (const e of [num, q.el, gain.el, freq.el]) e.classList.toggle("sel", sel);
      if (s.loaded[s.selected_ch - 1] === false) {
        for (const x of [q, gain, freq]) x.set("--");
      } else if (b) {
        q.set(fmtOneDecimal(b.q));
        gain.set(fmtOneDecimal(b.gain_db));
        const ft = fmtEqFreq(b.freq_hz);
        freq.set(ft);
        // five digits (10000..20000) do not fit the 29 px cell at 10 px: smaller type, no padding
        freq.el.classList.toggle("tight", ft.length >= 5 && !ft.includes("."));
      }
    });
  }
  const pass = button("pass", element("pass"), "Pass", () => ctx.dispatch({ type: "toggle_pass", ch: latest?.selected_ch ?? 1 }), "eqbtn");
  pass.title = "EQ bypass (the amp does not report this state back)";
  const rst = button("rst", element("rst"), "RST", () => ctx.dispatch({ type: "open_dialog", kind: "eq_reset" }), "eqbtn");
  ctx.root.append(inactiveButton("peq", element("peq"), "PEQ", "eqbtn"), pass, rst);
  return {
    update(s: MixerState): void {
      latest = s;
      pass.classList.toggle("on", s.channels[s.selected_ch - 1].eq_bypass);
      parts.forEach((f) => f(s));
    },
  };
}
