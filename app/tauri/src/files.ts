// System file dialogs for preset export / import (tauri-plugin-dialog). Both start in the last folder
// used in this session, the first one in the user's documents folder.
import { documentDir } from "@tauri-apps/api/path";
import { open, save } from "@tauri-apps/plugin-dialog";

export const DEFAULT_NAME = "octapro-preset.dat";
const FILTERS = [{ name: "Preset file", extensions: ["dat"] }];
let lastDir: string | null = null;

export function resetLastDir(): void {
  lastDir = null;
}

const dirOf = (p: string): string => p.replace(/[\\/][^\\/]*$/, "");
const sepOf = (p: string): string => (p.includes("\\") && !p.includes("/") ? "\\" : "/");

async function startDir(): Promise<string | null> {
  return lastDir ?? (await documentDir().catch(() => null));
}

export async function pickSave(): Promise<string | null> {
  const dir = await startDir();
  const defaultPath = dir ? `${dir}${sepOf(dir)}${DEFAULT_NAME}` : DEFAULT_NAME;
  const p = await save({ defaultPath, filters: FILTERS });
  if (p) lastDir = dirOf(p);
  return p ?? null;
}

export async function pickOpen(): Promise<string | null> {
  const dir = await startDir();
  const r = await open({ ...(dir ? { defaultPath: dir } : {}), multiple: false, directory: false, filters: FILTERS });
  const p = Array.isArray(r) ? (r[0] ?? null) : r;
  if (p) lastDir = dirOf(p);
  return p ?? null;
}
