// Small DOM helpers: absolutely positioned elements from layout rectangles.
import type { Rect } from "./layout";

export interface ElOpts {
  cls?: string;
  id?: string; // data-layout id
  rect?: Rect;
  text?: string;
  html?: string;
  title?: string;
  val?: boolean; // report the displayed text in the layout dump
}

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, o: ElOpts = {}, ...kids: Node[]): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (o.cls) e.className = o.cls;
  if (o.id) e.setAttribute("data-layout", o.id);
  if (o.val) e.setAttribute("data-val", "");
  if (o.rect) place(e, o.rect);
  if (o.text !== undefined) e.textContent = o.text;
  if (o.html !== undefined) e.innerHTML = o.html;
  if (o.title) e.title = o.title;
  e.append(...kids);
  return e;
}

export function place(e: HTMLElement, r: Rect): void {
  e.style.position = "absolute";
  e.style.left = `${r.x}px`;
  e.style.top = `${r.y}px`;
  e.style.width = `${r.w}px`;
  e.style.height = `${r.h}px`;
}
