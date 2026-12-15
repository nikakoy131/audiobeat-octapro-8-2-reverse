// What every view receives and offers (store dispatch + connection toggle + the window root).
import type { ButtonAction } from "../connui";
import type { Action } from "../store";
import type { MixerState } from "../types";

/** What the Connection dialog needs from the app (feature 007). */
export interface ConnApi {
  call(method: string, params?: Record<string, unknown>): Promise<unknown>;
  connectTo(target: { transport: string; address?: string; device_index?: number }): Promise<void>;
  disconnect(): Promise<void>;
  copy(text: string): Promise<void>;
  /** Engine transport kind for the ticked box: "usb" (or the configured hid/fake) / "ble" (or "ble-sim"). */
  kind(tick: "usb" | "ble"): string;
}

export interface Ctx {
  dispatch: (a: Action) => void;
  /** The top button's click (`connectButton(s).action`). */
  connAction: (action: ButtonAction) => void;
  /** A device-box pick (`usb:<k>` or `ble:saved`; `ble:pick` opens the scan view in the view). */
  pickDevice: (value: string) => void;
  /** Ask the engine for the USB device count (device box opened, start, after a disconnect). */
  refreshUsb: () => void;
  root: HTMLElement;
  api?: ConnApi;
}

export interface View {
  update(s: MixerState): void;
}
