// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { connected, mount, q, val } from "./views-helpers";
import { mountDialogs } from "../src/views/dialogs/host";

const open = () => {
  const m = mount(mountDialogs);
  connected(m);
  m.store.dispatch({ type: "open_dialog", kind: "sensitivity" });
  return m;
};

describe("sensitivity dialog", () => {
  it("shows three exclusive boxes with the session level ticked", () => {
    const m = open();
    expect([1, 2, 3].map((n) => q(m, `sens_box_${n}`).classList.contains("on"))).toEqual([true, false, false]);
    expect(m.root.textContent).toContain("Sensitivity 6V");
    expect(m.root.textContent).toContain("Sensitivity 20V");
    expect(m.root.textContent).toContain("Sensitivity 36V");
    expect(val(m, "sens_active")).toBe("6V");
  });
  it("ticking a box dispatches set_sensitivity and only that box stays ticked", () => {
    const m = open();
    q(m, "sens_box_2").click();
    expect(m.sent.at(-1)).toEqual({ type: "set_sensitivity", level: "20v" });
    q(m, "sens_box_3").click();
    expect(m.sent.at(-1)).toEqual({ type: "set_sensitivity", level: "36v" });
    expect([1, 2, 3].map((n) => q(m, `sens_box_${n}`).classList.contains("on"))).toEqual([false, false, true]);
    expect(val(m, "sens_active")).toBe("36V");
  });
  it("the close button closes without a call; boxes are ignored while disconnected", () => {
    const m = mount(mountDialogs);
    m.store.dispatch({ type: "open_dialog", kind: "sensitivity" });
    q(m, "sens_box_2").click();
    expect(m.sent.some((a) => a.type === "set_sensitivity")).toBe(false);
    q(m, "dlg_sensitivity_close").click();
    expect(m.store.state.dialog).toBeNull();
  });
});
