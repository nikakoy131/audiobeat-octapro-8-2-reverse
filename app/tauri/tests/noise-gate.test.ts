// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { connected, mount, q, typeInto, val } from "./views-helpers";

const open = () => {
  const m = mount(mountDialogs);
  connected(m, { type: "master_loaded", master: { volume_db: 0, noise_gate_db: -88 } });
  m.store.dispatch({ type: "open_dialog", kind: "noise_gate" });
  return m;
};
const field = (m: ReturnType<typeof mount>): HTMLInputElement => q(m, "ng_field") as HTMLInputElement;
const clickSet = (m: ReturnType<typeof mount>): void => q(m, "ng_set").click();

describe("noise gate dialog", () => {
  it("shows the last threshold with one decimal, the caution line and ON by default", () => {
    const m = open();
    expect(val(m, "ng_field")).toBe("-88.0");
    expect(q(m, "ng_onoff").textContent).toBe("ON");
    expect(m.root.textContent).toContain("Keep the volume at minimum while measuring");
  });
  it("Get dispatches noise_gate_get and the field follows the measured value", () => {
    const m = open();
    q(m, "ng_get").click();
    expect(m.sent.at(-1)).toEqual({ type: "noise_gate_get" });
    m.store.dispatch({ type: "master_loaded", master: { volume_db: 0, noise_gate_db: -72.5 } });
    expect(val(m, "ng_field")).toBe("-72.5");
  });
  it("Set parses the field, clamps to -100..0 and shows the accepted value", () => {
    const m = open();
    field(m).value = "-80";
    clickSet(m);
    expect(m.sent.at(-1)).toEqual({ type: "noise_gate_set", text: "-80" });
    expect(val(m, "ng_field")).toBe("-80.0");
    field(m).value = "-130";
    clickSet(m);
    expect(val(m, "ng_field")).toBe("-100.0");
    field(m).value = "12";
    clickSet(m);
    expect(val(m, "ng_field")).toBe("0.0");
  });
  it("invalid text reverts the field without a call", () => {
    const m = open();
    field(m).value = "x";
    const n = m.sent.length;
    clickSet(m);
    expect(m.sent.length).toBe(n);
    expect(val(m, "ng_field")).toBe("-88.0");
  });
  it("Enter in the field acts like Set", () => {
    const m = open();
    typeInto(field(m), "-60");
    expect(m.sent.at(-1)).toEqual({ type: "noise_gate_set", text: "-60" });
  });
  it("ON/OFF toggles the session state", () => {
    const m = open();
    q(m, "ng_onoff").click();
    expect(m.sent.at(-1)).toEqual({ type: "toggle_gate" });
    expect(q(m, "ng_onoff").textContent).toBe("OFF");
  });
  it("is ignored while disconnected", () => {
    const m = mount(mountDialogs);
    m.store.dispatch({ type: "open_dialog", kind: "noise_gate" });
    q(m, "ng_get").click();
    q(m, "ng_onoff").click();
    expect(m.sent.some((a) => a.type === "noise_gate_get" || a.type === "toggle_gate")).toBe(false);
  });
});
