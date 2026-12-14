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
  focus(): void;
}

export interface InputBoxOpts {
  /** Up / Down (and the wheel while focused): step the value by one unit and write at once. */
  step?: (dir: 1 | -1) => void;
  /** Left / Right: move to the previous / next widget (never changes a value). */
  nav?: (dir: 1 | -1) => void;
  /** Wheel steps even when the box is not focused (faders and EQ cells; the delay box needs focus). */
  wheelAlways?: boolean;
}

/**
 * Editable value box like the original's: Enter or focus-out commits (Enter keeps the focus), Escape
 * reverts; Up/Down step the value and write at once; Left/Right and the page keys never change it.
 * The owner decides validity: invalid text is reverted and nothing is written (deliberate difference).
 */
export function inputBox(
  id: string, rect: Rect, commit: (text: string) => void, cls = "box", opts: InputBoxOpts = {},
): InputBox {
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
    switch (e.key) {
      case "Enter":
        finish();
        input.select();
        break;
      case "Escape":
        input.value = last;
        input.blur();
        break;
      case "ArrowUp":
      case "ArrowDown":
        e.preventDefault();
        finish();
        opts.step?.(e.key === "ArrowUp" ? 1 : -1);
        break;
      case "ArrowLeft":
      case "ArrowRight":
        e.preventDefault();
        opts.nav?.(e.key === "ArrowRight" ? 1 : -1);
        break;
      case "PageUp":
      case "PageDown":
      case "Home":
      case "End":
        e.preventDefault();
        break;
      default:
    }
  });
  input.addEventListener("wheel", (e) => {
    if (!opts.step || (!opts.wheelAlways && document.activeElement !== input)) return;
    e.preventDefault();
    opts.step(e.deltaY < 0 ? 1 : -1);
  }, { passive: false });
  input.addEventListener("blur", finish);
  input.addEventListener("focus", () => input.select());
  return {
    el: input,
    focus: () => input.focus(),
    set(text: string): void {
      const typing = input.value !== last;
      last = text;
      if (typing) return;
      input.value = text;
      if (document.activeElement === input) input.select();
    },
  };
}

export interface SliderOpts {
  axis: "x" | "y";
  /** Root-relative position of the handle centre along the axis. */
  handlePos: () => number;
  /** Half the handle length: a press within it grabs the handle. */
  halfHit?: number;
  /** +1 when a larger pixel position means a larger value (x), -1 for faders (y grows downwards). */
  sign: 1 | -1;
  /** Handle drag: pointer position; `commit` is true on release. */
  onMove: (p: { x: number; y: number }, commit: boolean) => void;
  /** One step toward the click (track press) or one wheel notch: +1 = larger value. */
  step: (dir: 1 | -1) => void;
  /** Move the keyboard focus to the value box. */
  focusBox: () => void;
  /** Toggled while the value box has the focus (the handle turns blue). */
  box: HTMLInputElement;
}

/**
 * Fader / slider behaviour of the original: pressing the handle drags it, pressing the track steps
 * one unit toward the click, the wheel steps one unit, and any press moves the keyboard focus to the
 * slider's value box (whose focus turns the handle blue).
 */
export function slider(target: HTMLElement, root: HTMLElement, o: SliderOpts): void {
  const half = o.halfHit ?? 8;
  o.box.addEventListener("focus", () => target.classList.add("focus"));
  o.box.addEventListener("blur", () => target.classList.remove("focus"));
  target.addEventListener("wheel", (e) => {
    e.preventDefault();
    o.step(e.deltaY < 0 ? 1 : -1);
  }, { passive: false });
  target.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const p = localPoint(e, root);
    const rel = (o.axis === "x" ? p.x : p.y) - o.handlePos();
    o.focusBox();
    if (Math.abs(rel) > half) {
      o.step(rel * o.sign > 0 ? 1 : -1);
      return;
    }
    metrics.dragStart();
    let moved = false; // a press on the handle without movement writes nothing
    const move = (ev: PointerEvent): void => {
      moved = true;
      o.onMove(localPoint(ev, root), false);
    };
    const up = (ev: PointerEvent): void => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (moved) o.onMove(localPoint(ev, root), true);
      metrics.dragEnd();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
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
