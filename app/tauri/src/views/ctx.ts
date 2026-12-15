// What every view receives and offers (store dispatch + connection toggle + the window root).
import type { Action } from "../store";
import type { MixerState } from "../types";

/** What the Connection dialog needs from the app (feature 007). */
export interface ConnApi {
  call(method: string, params?: Record<string, unknown>): Promise<unknown>;
  connectTo(target: { transport: string; address?: string }): Promise<void>;
  disconnect(): Promise<void>;
  copy(text: string): Promise<void>;
  /** Engine transport kind for the ticked box: "usb" (or the configured hid/fake) / "ble" (or "ble-sim"). */
  kind(tick: "usb" | "ble"): string;
}

export interface Ctx {
  dispatch: (a: Action) => void;
  toggleConnection: () => void;
  root: HTMLElement;
  api?: ConnApi;
}

export interface View {
  update(s: MixerState): void;
}
