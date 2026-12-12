// What every view receives and offers (store dispatch + connection toggle + the window root).
import type { Action } from "../store";
import type { MixerState } from "../types";

export interface Ctx {
  dispatch: (a: Action) => void;
  toggleConnection: () => void;
  root: HTMLElement;
}

export interface View {
  update(s: MixerState): void;
}
