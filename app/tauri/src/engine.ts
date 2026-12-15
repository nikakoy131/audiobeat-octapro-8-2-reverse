// Thin wrapper over the Tauri commands/events exposed by src-tauri/src/main.rs.
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { LinkStats } from "./types";

export interface EngineError {
  code: number;
  message: string;
  data?: unknown;
}

export type EngineEvent =
  | { kind: "hello"; hello: { api_version: number; engine_version: string; platform: string } }
  | { kind: "connection"; state: string; transport: string | null; reason: string | null }
  | { kind: "knob"; knob: { volume_db: number; knob_step?: number; source_name: string } }
  | { kind: "log"; level: string; message: string }
  | { kind: "link"; link: LinkStats }
  | { kind: "write_state"; key: string; state: string; pending_count: number; error: string | null }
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

export async function call<T>(method: string, params: object = {}, tag?: string): Promise<T> {
  try {
    return (await invoke("engine_call", { method, params, tag: tag ?? null })) as T;
  } catch (e) {
    throw parseError(e);
  }
}

export async function writeCoalesced(method: string, key: string, params: object): Promise<void> {
  await invoke("write_coalesced", { method, key, params });
}

export async function writeFlush(key: string): Promise<unknown | null> {
  try {
    return await invoke("write_flush", { key });
  } catch (e) {
    throw parseError(e);
  }
}

/** Cancel queued requests registered under `tags`. */
export async function cancelTags(tags: string[]): Promise<void> {
  await invoke("engine_cancel", { tags });
}

/** After a reconnect and its reads: send each waiting write once. */
export async function writeResume(): Promise<void> {
  await invoke("write_resume");
}

/** User disconnect: forget pending and waiting writes. */
export async function writeDropUser(): Promise<void> {
  await invoke("write_drop_user");
}

export interface AppConfig {
  transport: string;
  /** where `transport` came from: the OCTAPRO_TRANSPORT variable, saved settings, or default */
  transport_source?: "env" | "settings" | "default";
  /** transport kind used for Bluetooth: `ble-sim` lets the VM scan the simulator */
  ble_kind?: "ble" | "ble-sim";
  version?: string;
  ble?: { address: string | null; name: string } | null;
}

export async function appConfig(): Promise<AppConfig> {
  return (await invoke("app_config")) as AppConfig;
}

export async function layoutDump(dump: object): Promise<void> {
  await invoke("layout_dump", { dump });
}

export function onEvent(cb: (e: EngineEvent) => void): Promise<() => void> {
  return listen<EngineEvent>("engine-event", (ev) => cb(ev.payload));
}
