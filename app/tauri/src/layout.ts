// The geometry and colours come from the shared contract file (single source for both
// prototypes and the VM harness).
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

export function channelButtonRect(ch: number): Rect {
  const b = contract.channel_buttons;
  if (!Number.isInteger(ch) || ch < 1 || ch > b.count) {
    throw new RangeError(`channel must be 1..${b.count}`);
  }
  return { x: b.x0 + (ch - 1) * (b.w + b.gap), y: b.y, w: b.w, h: b.h };
}
