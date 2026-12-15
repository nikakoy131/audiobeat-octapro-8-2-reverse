// Top bar: logo, status, connection button, device and source selectors, inactive buttons.
import { el } from "../dom";
import { element } from "../layout";
import { isBluetooth } from "../link";
import type { HighSource, LowSource, MixerState } from "../types";
import { logo } from "./assets";
import type { Ctx, View } from "./ctx";
import { Dropdown } from "./dropdown";
import { button } from "./widgets";

const HIGH: Array<{ value: HighSource; label: string }> = [
  { value: "bluetooth", label: "Bluetooth" }, { value: "usb_disk", label: "USB disk" },
];
const LOW: Array<{ value: LowSource; label: string }> = [
  { value: "high_level", label: "High Level" }, { value: "low_level", label: "Low Level" },
  { value: "optical", label: "Opt" }, { value: "usb_audio", label: "USB" },
];

export function mountTopbar(ctx: Ctx): View {
  const root = ctx.root;
  const mark = el("div", { id: "logo", cls: "logo", rect: element("logo"), html: logo() },
    el("span", { cls: "logo-text", text: "OctaPro 8.2" }));
  const status = el("div", { id: "status", cls: "status", rect: element("status"), val: true });
  const connect = el("div", { id: "connect", cls: "btn disconnected", rect: element("connect"), val: true });
  connect.setAttribute("data-layout", "connect");
  connect.addEventListener("click", (e) => {
    e.stopPropagation();
    ctx.toggleConnection();
  });
  const device = new Dropdown({ id: "device", rect: element("device"), items: [{ value: "0", label: "USB1" }],
    onPick: (v) => ctx.dispatch({ type: "set_device", index: Number(v) }) });
  const hiInd = el("div", { id: "hi_ind", cls: "ind", rect: element("hi_ind") });
  const loInd = el("div", { id: "lo_ind", cls: "ind", rect: element("lo_ind") });
  const hiLabel = el("div", { id: "hi_label", cls: "lbl", rect: element("hi_label"), text: "High Source" });
  const loLabel = el("div", { id: "lo_label", cls: "lbl", rect: element("lo_label"), text: "Low Source" });
  const hi = new Dropdown({ id: "hi_select", rect: element("hi_select"), items: HIGH,
    onPick: (v) => ctx.dispatch({ type: "set_high_source", source: v as HighSource }) });
  const lo = new Dropdown({ id: "lo_select", rect: element("lo_select"), items: LOW,
    onPick: (v) => ctx.dispatch({ type: "set_low_source", source: v as LowSource }) });
  const routeBtn = button("route", element("route"), "Route", () => ctx.dispatch({ type: "toggle_route_view" }), "pill");
  const optionBtn = button("option", element("option"), "Option", () =>
    ctx.dispatch(menuOpen ? { type: "close_dialog" } : { type: "open_dialog", kind: "option_menu" }));
  let menuOpen = false;
  root.append(
    mark, status, connect, device.el, hiInd, hiLabel, hi.el, loInd, loLabel, lo.el,
    routeBtn,
    optionBtn,
    button("bridge", element("bridge"), "Bridge", () => ctx.dispatch({ type: "open_dialog", kind: "bridge" })),
    button("save", element("save"), "Save", () => ctx.dispatch({ type: "open_dialog", kind: "save" })),
    button("call", element("call"), "Call", () => ctx.dispatch({ type: "open_dialog", kind: "load" })),
  );

  return {
    update(s: MixerState): void {
      const on = s.connection === "connected";
      connect.textContent = on ? "Connected" : "Disconnect";
      connect.classList.toggle("connected", on);
      connect.classList.toggle("disconnected", !on);
      status.textContent = s.status_text;
      // over Bluetooth there is exactly one device and it is not a USB port
      const bt = isBluetooth(s.transport);
      device.setItems(bt ? [{ value: "0", label: "BT" }]
        : Array.from({ length: Math.max(1, s.device_count) }, (_, i) => ({ value: String(i), label: `USB${i + 1}` })));
      device.setValue(String(s.device_index));
      menuOpen = s.dialog?.kind === "option_menu";
      optionBtn.classList.toggle("lit", menuOpen);
      routeBtn.classList.toggle("lit", s.view === "route");
      hi.setEnabled(on);
      lo.setEnabled(on);
      hi.setValue(s.master.high_source);
      lo.setValue(s.master.low_source);
      // The amp reports the low-tier source, so that indicator is the lit one while connected.
      loInd.classList.toggle("on", on);
      hiInd.classList.remove("on");
    },
  };
}
