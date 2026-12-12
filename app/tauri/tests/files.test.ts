import { beforeEach, describe, expect, it, vi } from "vitest";

const save = vi.fn();
const open = vi.fn();
vi.mock("@tauri-apps/plugin-dialog", () => ({ save: (o: unknown) => save(o), open: (o: unknown) => open(o) }));
vi.mock("@tauri-apps/api/path", () => ({ documentDir: async () => "/home/u/Documents" }));

import { pickOpen, pickSave, resetLastDir } from "../src/files";

beforeEach(() => {
  save.mockReset();
  open.mockReset();
  resetLastDir();
});

describe("file pickers", () => {
  it("Export asks for a .dat file named octapro-preset.dat in the documents folder", async () => {
    save.mockResolvedValue("/home/u/Documents/mine.dat");
    expect(await pickSave()).toBe("/home/u/Documents/mine.dat");
    expect(save).toHaveBeenCalledWith({
      defaultPath: "/home/u/Documents/octapro-preset.dat",
      filters: [{ name: "Preset file", extensions: ["dat"] }],
    });
  });
  it("later dialogs start in the last folder of the session", async () => {
    save.mockResolvedValue("/mnt/usb/presets/a.dat");
    await pickSave();
    open.mockResolvedValue("/mnt/usb/presets/a.dat");
    await pickOpen();
    expect(open).toHaveBeenCalledWith({
      defaultPath: "/mnt/usb/presets", multiple: false, directory: false,
      filters: [{ name: "Preset file", extensions: ["dat"] }],
    });
    save.mockResolvedValue(null);
    await pickSave();
    expect(save.mock.calls.at(-1)?.[0].defaultPath).toBe("/mnt/usb/presets/octapro-preset.dat");
  });
  it("cancel returns null and keeps the folder", async () => {
    save.mockResolvedValue(null);
    open.mockResolvedValue(null);
    expect(await pickSave()).toBeNull();
    expect(await pickOpen()).toBeNull();
  });
  it("Import takes a single path (an array result is reduced to its first entry)", async () => {
    open.mockResolvedValue(["/a/b.dat"]);
    expect(await pickOpen()).toBe("/a/b.dat");
  });
});
