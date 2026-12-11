// Geometry and colours come from the shared contract file app/shared/layout.json (version 3,
// single source for the web UI and the VM harness). Our rectangle per element is stored for
// n = 1 and n = 10 of repeated controls; the others follow the pitches.
import contract from "../../shared/layout.json";

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export type Layout = typeof contract;

export function layout(): Layout {
  return contract;
}

const els = contract.elements as Record<string, Rect & { ref: Rect }>;
const COLUMN_BASES = new Set(["num", "q", "gain", "freq", "slider"]);

function rectOf(id: string): Rect {
  const e = els[id];
  return { x: e.x, y: e.y, w: e.w, h: e.h };
}

/** Rectangle of an element id; repeated ids (`fader_7`, `num_12`, `ch_list_4`) follow the pitch. */
export function element(id: string): Rect {
  if (els[id]) return rectOf(id);
  const m = /^(.*)_(\d+)$/.exec(id);
  if (m && els[`${m[1]}_1`]) {
    const base = m[1];
    const n = Number(m[2]);
    const top = COLUMN_BASES.has(base) ? 31 : 10;
    if (n < 1 || n > top) throw new RangeError(`${id}: n must be 1..${top}`);
    const r = rectOf(`${base}_1`);
    const rep = contract.repeat;
    if (base === "ch_list") return { ...r, y: r.y + (n - 1) * rep.ch_list_pitch };
    if (COLUMN_BASES.has(base)) return { ...r, x: r.x + (n - 1) * rep.eq_col_pitch };
    return { ...r, x: r.x + (n - 1) * rep.strip_pitch };
  }
  throw new Error(`unknown layout element ${id}`);
}

/** Strip control `kind` (ch_btn, spk, fader, mute, solo, gain_box, phase, link) of channel n. */
export function stripRect(kind: string, n: number): Rect {
  return element(`${kind}_${n}`);
}

export function elementIds(): string[] {
  return Object.keys(els);
}

export function channelColor(ch: number): string {
  return contract.colors.ch_colors[ch - 1];
}
