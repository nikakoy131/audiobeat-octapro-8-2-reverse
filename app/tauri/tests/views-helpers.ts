// Mounts the views on a fresh root with a real Store, for the DOM tests.
import { Store } from "../src/store";
import type { Action } from "../src/store";
import type { Ctx, View } from "../src/views/ctx";
import { apply, loaded } from "./helpers";

export interface Mounted {
  root: HTMLElement;
  store: Store;
  sent: Action[];
  toggled: number;
}

export function mount(...makers: Array<(ctx: Ctx) => View>): Mounted {
  document.body.innerHTML = "";
  const root = document.createElement("div");
  document.body.appendChild(root);
  const m: Mounted = { root, store: new Store(), sent: [], toggled: 0 };
  const ctx: Ctx = {
    root,
    dispatch: (a) => {
      m.sent.push(a);
      m.store.dispatch(a);
    },
    toggleConnection: () => { m.toggled++; },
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
