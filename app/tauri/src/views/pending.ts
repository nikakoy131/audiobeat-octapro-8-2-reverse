// Pending / failed marking of the controls behind unapplied writes (contracts/link-ui.md): a key
// that stays pending or waiting for 300 ms dims its controls and outlines them dotted; a failed key
// gets a solid outline until the store clears it.
import { COL_LABELS } from "../route";
import type { MixerState } from "../types";
import type { Ctx, View } from "./ctx";

export const PENDING_AFTER_MS = 300;

/** data-layout ids of the controls a write key stands for, given the selected channel. */
export function controlsOf(key: string, s: MixerState): string[] {
  const [kind, a, b] = key.split(":");
  const n = Number(a);
  const sel = s.selected_ch === n;
  switch (kind) {
    case "gain": return [`fader_${n}`, `gain_box_${n}`];
    case "master": return ["main_fader", "main_box"];
    case "mute": return [`mute_${n}`];
    case "phase": return [`phase_${n}`];
    case "spk": return [`spk_${n}`];
    case "pass": return sel ? ["pass"] : [];
    case "master_mute": return ["main_mute"];
    case "src_low": return ["lo_select"];
    case "src_high": return ["hi_select"];
    case "delay": return [`delay_${n}`];
    case "hpf": case "lpf": return sel ? [`${kind}_freq_box`, `${kind}_freq_slider`, `${kind}_type`, `${kind}_slope`] : [];
    case "eq": return sel ? [`q_${b}`, `gain_${b}`, `freq_${b}`, `num_${b}`, `slider_${b}`] : [];
    case "route": {
      const m = /^(?:HL|LL)-(\d)$/.exec(b ?? "");
      const col = m ? Number(m[1]) : COL_LABELS.indexOf(b ?? "") + 1;
      return col > 0 ? [`rt_cell_${n}_${col}`] : [];
    }
    default: return [];
  }
}

export function mountPending(ctx: Ctx, now: () => number = Date.now): View {
  const since = new Map<string, number>();
  let marked: Array<{ el: Element; cls: string }> = [];
  let latest: MixerState | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const apply = (): void => {
    const s = latest;
    if (!s) return;
    for (const m of marked) m.el.classList.remove(m.cls);
    marked = [];
    let next = Infinity;
    for (const [key, state] of Object.entries(s.pending)) {
      const t0 = since.get(key) ?? now();
      since.set(key, t0);
      const age = now() - t0;
      let cls: string | null = null;
      if (state === "failed") cls = "failed";
      else if (age >= PENDING_AFTER_MS) cls = "pending";
      else next = Math.min(next, PENDING_AFTER_MS - age);
      if (!cls) continue;
      for (const id of controlsOf(key, s)) {
        const e = ctx.root.querySelector(`[data-layout="${id}"]`);
        if (e) {
          e.classList.add(cls);
          marked.push({ el: e, cls });
        }
      }
    }
    for (const k of [...since.keys()]) if (!(k in s.pending)) since.delete(k);
    if (timer) clearTimeout(timer);
    timer = next === Infinity ? null : setTimeout(apply, next + 1);
  };
  return {
    update(s: MixerState): void {
      latest = s;
      apply();
    },
  };
}
