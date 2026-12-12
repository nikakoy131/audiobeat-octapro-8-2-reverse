// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { connected, mount, q, val } from "./views-helpers";

describe("version dialogs", () => {
  it("Firmware Version shows the amp's banner and closes with the close button", () => {
    const m = mount(mountDialogs);
    connected(m, { type: "connection", state: "connected", firmware: "A239-A-DP603-U5.6" });
    m.store.dispatch({ type: "open_dialog", kind: "fw_version" });
    expect(val(m, "fw_text")).toBe("A239-A-DP603-U5.6");
    q(m, "dlg_fw_version_close").click();
    expect(m.store.state.dialog).toBeNull();
  });
  it("Firmware Version has a placeholder while the amp is not connected", () => {
    const m = mount(mountDialogs);
    m.store.dispatch({ type: "open_dialog", kind: "fw_version" });
    expect(val(m, "fw_text")).toBe("Not connected");
  });
  it("Software Version shows the app and engine versions", () => {
    const m = mount(mountDialogs);
    connected(m, { type: "app_info", app_version: "0.3.0" }, { type: "engine_info", engine_version: "1.2.3" });
    m.store.dispatch({ type: "open_dialog", kind: "sw_version" });
    expect(val(m, "sw_text")).toBe("0.3.0 (engine 1.2.3)");
  });
});
