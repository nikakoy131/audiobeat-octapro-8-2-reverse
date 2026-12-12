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
  | { kind: "knob"; knob: { volume_db: number; knob_step?: number; source_name: string } }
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

export async function writeDrop(): Promise<void> {
  await invoke("write_drop");
}

export async function appConfig(): Promise<{ transport: string; version?: string }> {
  return (await invoke("app_config")) as { transport: string; version?: string };
}

export async function layoutDump(dump: object): Promise<void> {
  await invoke("layout_dump", { dump });
}

export function onEvent(cb: (e: EngineEvent) => void): Promise<() => void> {
  return listen<EngineEvent>("engine-event", (ev) => cb(ev.payload));
}
