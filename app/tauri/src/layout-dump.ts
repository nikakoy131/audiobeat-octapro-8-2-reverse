// Layout dump for the VM fidelity check (data-model.md LayoutDump): window-relative rectangles of
// every element that carries data-layout="<id>", rectangles of canvas-drawn items, and the
// displayed text of value elements (those with a data-val attribute).
import type { Rect } from "./layout";

export interface LayoutDump {
  window: { w: number; h: number };
  dpr: number;
  elements: Record<string, Rect>;
  values: Record<string, string>;
  /** Link indicator and the controls marked pending / failed (feature 007 VM checks). */
  link?: { visible: boolean; text: string; level: string };
  pending?: string[];
  failed?: string[];
  /** Controls dimmed because their values were not read since the last reconnect (FR-029). */
  unloaded?: string[];
  /** feature 009 (contracts/connection-ux.md section 8) */
  states?: Record<string, string>; // `data-state` (connect: the connection UI state)
  items?: Record<string, Array<{ label: string; disabled: boolean }>>; // `data-items` of drop-downs
  titles?: Record<string, string>; // tooltip of value elements (status: the full sentence)
  classes?: Record<string, string[]>; // conn_row_n: amp / other / sel
  hidden?: string[]; // value elements that are not displayed (conn_help without help text)
}

export interface DumpItem {
  id: string;
  rect: Rect;
  value?: string;
}

export function buildDump(
  items: DumpItem[],
  extra: Record<string, Rect>,
  win: { w: number; h: number },
  dpr: number,
): LayoutDump {
  const elements: Record<string, Rect> = { ...extra };
  const values: Record<string, string> = {};
  for (const it of items) {
    elements[it.id] = it.rect;
    if (it.value !== undefined) values[it.id] = it.value;
  }
  return { window: win, dpr, elements, values };
}

interface DomLike {
  getAttribute(n: string): string | null;
  hasAttribute(n: string): boolean;
  getBoundingClientRect(): { x: number; y: number; width: number; height: number };
  textContent: string | null;
  value?: string;
  classList?: { contains(c: string): boolean };
  title?: string;
  style?: { display?: string };
}
interface RootLike {
  querySelectorAll(sel: string): ArrayLike<DomLike>;
  getBoundingClientRect(): { x: number; y: number; width: number; height: number };
}

export function collectDump(root: RootLike, extra: Record<string, Rect>, dpr: number): LayoutDump {
  const origin = root.getBoundingClientRect();
  const items: DumpItem[] = [];
  const pending: string[] = [];
  const failed: string[] = [];
  const unloaded: string[] = [];
  const states: Record<string, string> = {};
  const itemsOf: NonNullable<LayoutDump["items"]> = {};
  const titles: Record<string, string> = {};
  const classes: Record<string, string[]> = {};
  const hidden: string[] = [];
  let link: LayoutDump["link"];
  const nodes = root.querySelectorAll("[data-layout]");
  for (let i = 0; i < nodes.length; i++) {
    const el = nodes[i];
    const id = el.getAttribute("data-layout");
    if (!id) continue;
    const r = el.getBoundingClientRect();
    const item: DumpItem = { id, rect: { x: r.x - origin.x, y: r.y - origin.y, w: r.width, h: r.height } };
    if (el.hasAttribute("data-val")) item.value = typeof el.value === "string" ? el.value : (el.textContent ?? "");
    items.push(item);
    if (el.classList?.contains("pending")) pending.push(id);
    if (el.classList?.contains("failed")) failed.push(id);
    if (el.classList?.contains("unloaded")) unloaded.push(id);
    const st = el.getAttribute("data-state");
    if (st) states[id] = st;
    const it = el.getAttribute("data-items");
    if (it) itemsOf[id] = JSON.parse(it) as Array<{ label: string; disabled: boolean }>;
    if (item.value !== undefined && el.title) titles[id] = el.title;
    if (id.startsWith("conn_row_")) classes[id] = ["amp", "other", "sel"].filter((c) => el.classList?.contains(c));
    if (item.value !== undefined && el.style?.display === "none") hidden.push(id);
    if (id === "link") link = { visible: el.style?.display !== "none", text: el.textContent ?? "", level: el.getAttribute("data-level") ?? "" };
  }
  const dump = buildDump(items, extra, { w: origin.width, h: origin.height }, dpr);
  dump.pending = pending;
  dump.failed = failed;
  dump.unloaded = unloaded;
  dump.states = states;
  dump.items = itemsOf;
  dump.titles = titles;
  dump.classes = classes;
  dump.hidden = hidden;
  if (link) dump.link = link;
  return dump;
}
