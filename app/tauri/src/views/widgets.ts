// Small interactive building blocks: inactive buttons, editable boxes, pointer drags.
import { el } from "../dom";
import type { Rect } from "../layout";
import { metrics } from "../metrics";

export function localPoint(e: MouseEvent, root: HTMLElement): { x: number; y: number } {
  const r = root.getBoundingClientRect();
  return { x: e.clientX - r.left, y: e.clientY - r.top };
}

/** A button that does nothing (Route, Option, Bridge, Save, Call, PEQ, "Link>>"). */
export function inactiveButton(id: string, rect: Rect, text: string, cls = ""): HTMLElement {
  const b = el("div", { id, rect, text, cls: `btn inactive ${cls}`.trim() });
  b.setAttribute("aria-disabled", "true");
  return b;
}

export function button(id: string, rect: Rect, text: string, onClick: () => void, cls = ""): HTMLElement {
  const b = el("div", { id, rect, text, cls: `btn ${cls}`.trim() });
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    onClick();
  });
  return b;
}

export interface InputBox {
  el: HTMLInputElement;
  /** Show `text` (not while the user is typing into the box). */
  set(text: string): void;
}

/** Editable value box: Enter or focus-out commits, Escape reverts; the owner decides validity. */
export function inputBox(id: string, rect: Rect, commit: (text: string) => void, cls = "box"): InputBox {
  const input = el("input", { id, rect, cls, val: true });
  input.type = "text";
  input.spellcheck = false;
  let last = "";
  const finish = (): void => {
    const typed = input.value;
    if (typed !== last) commit(typed);
    input.value = last; // the store update (set) replaces it with the accepted value
  };
  input.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") input.blur();
    else if (e.key === "Escape") {
      input.value = last;
      input.blur();
    }
  });
  input.addEventListener("blur", finish);
  input.addEventListener("focus", () => input.select());
  return {
    el: input,
    set(text: string): void {
      last = text;
      if (document.activeElement !== input) input.value = text;
    },
  };
}

/** Pointer drag started on `target`; `onMove` gets root-relative points, `commit` true on release. */
export function dragOn(
  target: HTMLElement,
  root: HTMLElement,
  onMove: (p: { x: number; y: number }, commit: boolean) => void,
): void {
  target.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    metrics.dragStart();
    onMove(localPoint(e, root), false);
    const move = (ev: PointerEvent): void => onMove(localPoint(ev, root), false);
    const up = (ev: PointerEvent): void => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      onMove(localPoint(ev, root), true);
      metrics.dragEnd();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
}

/** Small scale labels left and right of a fader: [text, y] pairs at x = centre -/+ offsets. */
export function tickLabels(root: HTMLElement, xc: number, ticks: Array<[string, number]>): void {
  for (const [text, y] of ticks) {
    for (const [dx, cls] of [[-27, "tick r"], [9, "tick"]] as const) {
      const t = el("div", { cls, rect: { x: xc + dx, y: y - 6, w: 18, h: 12 }, text });
      root.append(t);
    }
  }
}

/**
 * Dark scale lines either side of a fader track like the original: a long line at each labelled
 * value and short ones every `step` dB between them. `dbToY` maps dB to window y.
 */
export function tickMarks(
  root: HTMLElement, xc: number, dbToY: (db: number) => number, majors: number[], lo: number, hi: number, step = 5,
): void {
  for (let db = lo; db <= hi; db += step) {
    const major = majors.includes(db);
    const w = major ? 7 : 4;
    const y = Math.round(dbToY(db));
    for (const x of [xc - 3 - w, xc + 3]) {
      root.append(el("div", { cls: major ? "tickline major" : "tickline", rect: { x, y, w, h: 1 } }));
    }
  }
}
