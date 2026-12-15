// Top bar: logo, status, connection button, device and source selectors, inactive buttons.
import { connectButton, connUi as connUiOf, currentDeviceValue, deviceMenu, statusFor, statusTitle } from "../connui";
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
  let latest: MixerState | null = null;
  connect.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!latest) return;
    const b = connectButton(latest);
    if (b.disabled) return;
    if (b.action === "connect" && isBluetooth(latest.transport) && !latest.ble_device) {
      ctx.dispatch({ type: "open_dialog", kind: "connection", auto_scan: true }); // no saved amp: scan first
    } else if (b.action !== "none") ctx.connAction(b.action);
  });
  const scanView = (): void => ctx.dispatch({ type: "open_dialog", kind: "connection", auto_scan: true });
  const device = new Dropdown({ id: "device", rect: element("device"), items: [{ value: "usb:0", label: "USB" }],
    minListW: 150, onOpen: () => ctx.refreshUsb(),
    onPick: (v) => (v === "ble:pick" ? scanView() : ctx.pickDevice(v)) });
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
      latest = s;
      const on = s.connection === "connected";
      const b = connectButton(s);
      connect.textContent = b.label;
      connect.title = b.title;
      for (const c of ["connected", "connecting", "disconnected"]) connect.classList.toggle(c, c === b.cls);
      connect.classList.toggle("disabled", b.disabled);
      connect.setAttribute("data-state", connUiOf(s));
      status.textContent = s.status_text;
      const e = s.conn_error;
      status.title = e && s.status_text !== "" && s.status_text === statusFor(e.code, e.reason)
        ? statusTitle(e.code, e.reason) : s.status_text;
      const menu = deviceMenu(s);
      device.setItems(menu.items);
      device.setValue(currentDeviceValue(s), menu.head);
      device.setEnabled(connUiOf(s) !== "connecting");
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
