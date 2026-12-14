// Route matrix model (data-model.md "Matrix column model"): which crosspoint a matrix cell edits.
import { layout } from "./layout";
import type { ChannelView, LowSource } from "./types";

export const ROUTE_COLS = 14;
export const ROUTE_ROWS = 10;
/** Column labels: IN-1..IN-6 then the fixed inputs. */
export const COL_LABELS = ["IN-1", "IN-2", "IN-3", "IN-4", "IN-5", "IN-6", "BT-L", "BT-R", "UDISK-L",
  "UDISK-R", "OPT-L", "OPT-R", "USB-L", "USB-R"];

/** Crosspoint name of matrix column `col` (1..14) for the current low source; null if out of range. */
export function routeName(col: number, low: LowSource): string | null {
  if (!Number.isInteger(col) || col < 1 || col > ROUTE_COLS) return null;
  if (col > 6) return COL_LABELS[col - 1];
  const bank = layout().route.in_bank[low];
  return `${bank}-${col}`;
}

/** Level (0..100) shown in a cell, or null when the row has no flagged value there. */
export function routeLevel(c: ChannelView, col: number, low: LowSource): number | null {
  const name = routeName(col, low);
  if (!name || !c.routing) return null;
  return c.routing.levels[name] ?? null;
}

/** Parse what the user typed into a cell: a number, rounded and clamped to 0..100; null = invalid. */
export function parseRouteText(text: string): number | null {
  const t = text.trim();
  if (!/^-?\d+(\.\d+)?$/.test(t)) return null;
  return Math.min(100, Math.max(0, Math.round(Number(t))));
}
