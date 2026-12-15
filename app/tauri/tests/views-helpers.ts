// Mounts the views on a fresh root with a real Store, for the DOM tests.
import { Store } from "../src/store";
import type { Action } from "../src/store";
import type { ButtonAction } from "../src/connui";
import type { ConnApi, Ctx, View } from "../src/views/ctx";
import { apply, loaded } from "./helpers";

export interface Mounted {
  root: HTMLElement;
  store: Store;
  sent: Action[];
  actions: ButtonAction[];
  picked: string[];
  usbRefreshes: number;
}

export function mount(...makers: Array<(ctx: Ctx) => View>): Mounted {
  return mountApi(undefined, ...makers);
}

export function mountApi(api: ConnApi | undefined, ...makers: Array<(ctx: Ctx) => View>): Mounted {
  document.body.innerHTML = "";
  const root = document.createElement("div");
  document.body.appendChild(root);
  const m: Mounted = { root, store: new Store(), sent: [], actions: [], picked: [], usbRefreshes: 0 };
  const ctx: Ctx = {
    root,
    dispatch: (a) => {
      m.sent.push(a);
      m.store.dispatch(a);
    },
    connAction: (a) => { m.actions.push(a); },
    pickDevice: (v) => { m.picked.push(v); },
    refreshUsb: () => { m.usbRefreshes++; },
    api,
  };
  const views = makers.map((f) => f(ctx));
  const render = (): void => views.forEach((v) => v.update(m.store.state));
  m.store.subscribe(render);
  render();
  return m;
}

export const connected = (m: Mounted, ...more: Action[]): void => {
  m.store.state = apply(loaded(), ...more);
  m.store.dispatch({ type: "status", text: "" });
};

export const q = (m: Mounted, id: string): HTMLElement => {
  const e = m.root.querySelector(`[data-layout="${id}"]`);
  if (!e) throw new Error(`no element ${id}`);
  return e as HTMLElement;
};

export const val = (m: Mounted, id: string): string => {
  const e = q(m, id) as HTMLElement & { value?: string };
  return typeof e.value === "string" ? e.value : (e.textContent ?? "");
};

export function pointer(type: "pointerdown" | "pointermove" | "pointerup", x: number, y: number, target: EventTarget): void {
  const ev = new MouseEvent(type, { clientX: x, clientY: y, button: 0, bubbles: true, cancelable: true });
  target.dispatchEvent(ev);
}

/** press on `el` at (x0,y0), move through the points, release at the last one */
export function dragThrough(el: HTMLElement, from: [number, number], ...to: Array<[number, number]>): void {
  pointer("pointerdown", from[0], from[1], el);
  for (const [x, y] of to.slice(0, -1)) pointer("pointermove", x, y, window);
  const last = to[to.length - 1];
  pointer("pointerup", last[0], last[1], window);
}

export function typeInto(el: HTMLElement, text: string, key: "Enter" | "blur" = "Enter"): void {
  const input = el as HTMLInputElement;
  input.focus();
  input.value = text;
  if (key === "Enter") input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  else input.blur();
}
