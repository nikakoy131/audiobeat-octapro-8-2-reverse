// Thin wrapper over the Tauri commands/events exposed by src-tauri/src/main.rs.
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

export interface EngineError {
  code: number;
  message: string;
  data?: unknown;
}

export type EngineEvent =
  | { kind: "hello"; hello: { api_version: number; engine_version: string; platform: string } }
  | { kind: "connection"; state: string; transport: string | null; reason: string | null }
  | { kind: "knob"; knob: { volume_db: number; knob_step: number; source_name: string } }
  | { kind: "log"; level: string; message: string }
  | { kind: "engine_exited"; restarting: boolean }
  | { kind: "restarted" }
  | { kind: "fatal"; message: string }
  | { kind: "diag"; line: string }
  | { kind: "other"; method: string; params: unknown };

function parseError(e: unknown): EngineError {
  if (typeof e === "string") {
    try {
      return JSON.parse(e) as EngineError;
    } catch {
      return { code: -1, message: e };
    }
  }
  return { code: -1, message: String(e) };
}

export async function call<T>(method: string, params: object = {}): Promise<T> {
  try {
    return (await invoke("engine_call", { method, params })) as T;
  } catch (e) {
    throw parseError(e);
  }
}

export async function eqSetBandCoalesced(
  ch: number,
  band: number,
  freqHz: number,
  gainDb: number,
  q: number,
): Promise<void> {
  await invoke("eq_set_band_coalesced", { ch, band, freqHz, gainDb, q });
}

export async function eqFlush(ch: number, band: number): Promise<unknown | null> {
  try {
    return await invoke("eq_flush", { ch, band });
  } catch (e) {
    throw parseError(e);
  }
}

export function onEvent(cb: (e: EngineEvent) => void): Promise<() => void> {
  return listen<EngineEvent>("engine-event", (ev) => cb(ev.payload));
}
