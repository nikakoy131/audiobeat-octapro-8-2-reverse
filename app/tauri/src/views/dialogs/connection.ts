// Connection dialog (contracts/link-ui.md): transport tick boxes, Bluetooth scan with up to six
// rows, Connect / Disconnect / Forget / Copy log and one message line. Our own addition (the
// original app is USB-only); it reuses the common dialog frame.
import { el } from "../../dom";
import { element } from "../../layout";
import type { ConnectionDialog, ConnStats, MixerState, ScanDevice } from "../../types";
import { check } from "../assets";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

const MAX_ROWS = 6;

/** The UI sentence of an engine error (contracts/engine-api.md error table). */
export function errorSentence(e: unknown): string {
  const code = e && typeof e === "object" && "code" in e ? Number((e as { code: unknown }).code) : 0;
  switch (code) {
    case -32010: return "Bluetooth support is not available in this build.";
    case -32011: return "Bluetooth is off or no adapter was found.";
    case -32012: return "Bluetooth access was denied. Allow OctaPro in the system privacy settings.";
    case -32002: return "Amplifier not found. Is it switched on and in range?";
    case -32003: return "The amplifier did not answer in time.";
    case -32014: return "USB library missing: the app could not load libusb, so it cannot reach the amplifier over USB.";
    case -32008: return "Disconnect first, then scan again.";
    default: {
      const m = e && typeof e === "object" && "message" in e ? String((e as { message: unknown }).message) : String(e);
      return m;
    }
  }
}

/** `...:53:01`: the last two octets only, so no full address ever shows in the UI. */
export const shortAddress = (a: string): string => `...:${a.split(":").slice(-2).join(":")}`;

export const rowText = (d: ScanDevice, remembered: string | null): string =>
  `${d.name}   ${d.rssi === null ? "" : `${d.rssi} dBm`}${remembered && d.address === remembered ? "  last used" : ""}`;

/** The counters line next to Copy log (FR-029). */
export function connStatsText(c: ConnStats | undefined): string {
  if (!c) return "No link statistics yet";
  const t = (v: number | null): string => (v === null ? "-" : `${v.toFixed(1)} s`);
  return `Drops ${c.disconnects}  Reconnects ${c.reconnects}  Avg ${t(c.avg_reconnect_s)}  Longest ${t(c.longest_outage_s)}`;
}

export function buildConnection(ctx: Ctx): DialogView {
  const modal = createModal({ kind: "connection", title: "Connection", onClose: () => ctx.dispatch({ type: "close_dialog" }) });
  let latest: MixerState | null = null;
  const dlg = (): ConnectionDialog | null => (latest?.dialog?.kind === "connection" ? latest.dialog : null);
  const patch = (p: Partial<ConnectionDialog>): void => ctx.dispatch({ type: "dialog_update", patch: p });
  const api = ctx.api;

  const box = (id: string, label: string, tick: "usb" | "ble"): HTMLElement => {
    const r = element(id);
    const b = el("div", { id, cls: "dlg-box", rect: r });
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      patch({ transport: tick, message: null, selected: null });
    });
    modal.add(b, dlgText({ x: r.x + 22, y: r.y - 2, w: 80, h: 18 }, label));
    return b;
  };
  const usb = box("conn_usb", "USB", "usb");
  const ble = box("conn_ble", "Bluetooth", "ble");

  const button = (id: string, label: string, onClick: () => void): HTMLElement => {
    const b = el("div", { id, cls: "dlg-btn", rect: element(id), text: label });
    b.style.lineHeight = `${element(id).h}px`;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!b.classList.contains("disabled")) onClick();
    });
    modal.add(b);
    return b;
  };

  const scan = async (): Promise<void> => {
    const d = dlg();
    if (!d || d.scanning || d.transport !== "ble" || !api) return;
    patch({ scanning: true, message: null, devices: [], selected: null });
    try {
      const kind = api.kind("ble");
      const r = (await api.call("ble.scan", { seconds: 6, transport: kind === "ble-sim" ? "ble-sim" : "ble" })) as { devices: ScanDevice[] };
      const devices = r.devices.slice(0, MAX_ROWS);
      const found = devices.filter((x) => x.is_octapro).length;
      const rem = dlg()?.remembered ?? null;
      const pre = devices.findIndex((x) => x.address === rem);
      patch({
        scanning: false, devices, selected: pre >= 0 ? pre : devices.findIndex((x) => x.is_octapro) >= 0 ? devices.findIndex((x) => x.is_octapro) : null,
        message: found === 0 ? "No amplifier found" : `Found ${devices.length} ${devices.length === 1 ? "device" : "devices"}`,
      });
    } catch (e) {
      patch({ scanning: false, message: errorSentence(e) });
    }
  };

  const connect = async (): Promise<void> => {
    const d = dlg();
    if (!d || d.busy || !api) return;
    const target: { transport: string; address?: string } = { transport: api.kind(d.transport) };
    let name = "amplifier";
    if (d.transport === "ble") {
      const row = d.selected === null ? undefined : d.devices[d.selected];
      if (row) {
        target.address = row.address;
        name = row.name;
      } else if (!d.remembered) {
        patch({ message: "Scan and select an amplifier first." });
        return;
      }
    }
    patch({ busy: true, message: null });
    try {
      await api.connectTo(target);
      const settings: Record<string, unknown> = { transport: d.transport };
      if (d.transport === "ble" && target.address) settings.ble = { address: target.address, name };
      await api.call("settings.set", settings).catch(() => undefined);
      patch({ busy: false, message: `Connected to ${name}`, remembered: target.address ?? d.remembered });
    } catch (e) {
      patch({ busy: false, message: errorSentence(e) });
    }
  };

  const forget = async (): Promise<void> => {
    if (!api) return;
    try {
      await api.call("settings.set", { ble: { address: null } });
      patch({ remembered: null, message: "Saved amplifier forgotten" });
    } catch (e) {
      patch({ message: errorSentence(e) });
    }
  };

  const copyLog = async (): Promise<void> => {
    if (!api) return;
    try {
      const r = (await api.call("link.log", { max_lines: 300 })) as { lines: string[]; summary?: string[] };
      await api.copy([...(r.summary ?? []), ...r.lines].join("\n"));
      patch({ message: `Log copied (${r.lines.length} lines)` });
    } catch (e) {
      patch({ message: errorSentence(e) });
    }
  };

  const bScan = button("conn_scan", "Scan", () => void scan());
  const rows = Array.from({ length: MAX_ROWS }, (_, i) => {
    const row = el("div", { id: `conn_row_${i + 1}`, cls: "conn-row empty", rect: element(`conn_row_${i + 1}`) });
    row.addEventListener("click", (e) => {
      e.stopPropagation();
      const d = dlg();
      if (d && i < d.devices.length) patch({ selected: i });
    });
    modal.add(row);
    return row;
  });
  const bConnect = button("conn_connect", "Connect", () => void connect());
  const bDisconnect = button("conn_disconnect", "Disconnect", () => void api?.disconnect());
  const bForget = button("conn_forget", "Forget", () => void forget());
  const bCopy = button("conn_copy_log", "Copy log", () => void copyLog());
  const stats = el("div", { id: "conn_stats", cls: "dlg-text status", rect: element("conn_stats"), val: true });
  modal.add(stats);
  const msg = el("div", { id: "conn_msg", cls: "dlg-text status", rect: element("conn_msg"), val: true });
  modal.add(msg);

  const onKey = (e: KeyboardEvent): void => {
    const d = dlg();
    if (!d) return;
    if (e.key === "Escape") ctx.dispatch({ type: "close_dialog" });
    else if (e.key === "Enter") void connect();
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && d.devices.length > 0) {
      const step = e.key === "ArrowDown" ? 1 : -1;
      const cur = d.selected ?? (step === 1 ? -1 : d.devices.length);
      patch({ selected: Math.max(0, Math.min(d.devices.length - 1, cur + step)) });
      e.preventDefault();
    }
  };
  document.addEventListener("keydown", onKey);

  // the remembered device is shown as "last used" after the first scan
  void api?.call("settings.get", {}).then((r) => {
    const addr = (r as { ble?: { address?: string | null } }).ble?.address ?? null;
    if (addr && dlg()) patch({ remembered: addr });
  }).catch(() => undefined);

  return {
    el: modal.el,
    destroy: () => document.removeEventListener("keydown", onKey),
    update(s: MixerState): void {
      latest = s;
      const d = dlg();
      if (!d) return;
      const isBle = d.transport === "ble";
      usb.classList.toggle("on", !isBle);
      usb.innerHTML = isBle ? "" : check();
      ble.classList.toggle("on", isBle);
      ble.innerHTML = isBle ? check() : "";
      bScan.textContent = d.scanning ? "Scanning..." : "Scan";
      bScan.classList.toggle("disabled", !isBle || d.scanning);
      bConnect.classList.toggle("disabled", d.busy);
      bDisconnect.classList.toggle("disabled", s.connection === "disconnected");
      bForget.classList.toggle("disabled", !isBle || d.remembered === null);
      bCopy.classList.toggle("disabled", false);
      rows.forEach((row, i) => {
        const dev = isBle ? d.devices[i] : undefined;
        row.textContent = dev ? rowText(dev, d.remembered) : "";
        row.title = dev ? shortAddress(dev.address) : "";
        row.classList.toggle("empty", !dev);
        row.classList.toggle("sel", dev !== undefined && d.selected === i);
        row.style.visibility = dev ? "visible" : "hidden";
      });
      stats.textContent = connStatsText(s.link?.conn);
      msg.textContent = d.message ?? "";
    },
  };
}
