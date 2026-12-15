// Connection dialog (contracts/link-ui.md, connection-ux.md section 6): transport tick boxes,
// Bluetooth scan with up to six visible rows (scrollable, Show all), a help block, Connect /
// Disconnect / Forget / Copy log and one message line. Our own addition (the original app is
// USB-only); it reuses the common dialog frame. All wording comes from the pure tables in connui.
import {
  VISIBLE_ROWS, SCAN_SECONDS, connStatsText, errorInfo, errorSentence, errorTooltip, normalizeScan, pickSelection,
  scanRows, scanView, shortAddress,
} from "../../connui";
import type { ScanInput } from "../../connui";
import { el } from "../../dom";
import { element } from "../../layout";
import type { ConnectionDialog, MixerState } from "../../types";
import { barsSvg, check } from "../assets";
import type { Ctx } from "../ctx";
import type { DialogView } from "./host";
import { createModal, dlgText } from "./modal";

export { errorSentence, connStatsText, shortAddress };

export function buildConnection(ctx: Ctx): DialogView {
  const modal = createModal({ kind: "connection", title: "Connection", onClose: () => ctx.dispatch({ type: "close_dialog" }) });
  let latest: MixerState | null = null;
  const dlg = (): ConnectionDialog | null => (latest?.dialog?.kind === "connection" ? latest.dialog : null);
  const patch = (p: Partial<ConnectionDialog>): void => ctx.dispatch({ type: "dialog_update", patch: p });
  const api = ctx.api;
  let scanSeq = 0; // a scan answer for an older scan (or after close) is dropped
  let ticker: ReturnType<typeof setInterval> | null = null;
  let autoDone = false;

  const box = (id: string, label: string, tick: "usb" | "ble"): HTMLElement => {
    const r = element(id);
    const b = el("div", { id, cls: "dlg-box", rect: r });
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      patch({ transport: tick, message: null, selected: null, error: null });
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

  const savedAddress = (d: ConnectionDialog): string | null => d.remembered ?? latest?.ble_device?.address ?? null;
  const logError = (kind: string, e: unknown): void => {
    const i = errorInfo(e);
    ctx.dispatch({ type: "conn_log", line: { at: Date.now(), kind, name: i.name, detail: i.detail } });
  };

  const scan = async (): Promise<void> => {
    const d = dlg();
    if (!d || d.scanning || d.transport !== "ble" || !api) return;
    const seq = ++scanSeq;
    const prev = d.selected === null ? null : d.devices[d.selected]?.address ?? null;
    patch({ scanning: true, scanned: false, scan_started: Date.now(), message: null, error: null, devices: [], selected: null, scroll: 0 });
    try {
      const kind = api.kind("ble");
      const r = (await api.call("ble.scan", { seconds: SCAN_SECONDS, transport: kind === "ble-sim" ? "ble-sim" : "ble" })) as { devices: ScanInput["devices"] };
      if (seq !== scanSeq || !dlg()) return;
      const devices = normalizeScan(r.devices);
      const now = dlg();
      patch({
        scanning: false, scanned: true, scan_started: null, devices, scroll: 0,
        selected: pickSelection(prev, devices, now ? savedAddress(now) : null, now?.show_all ?? false),
      });
    } catch (e) {
      if (seq !== scanSeq || !dlg()) return;
      logError("ble", e);
      patch({ scanning: false, scanned: true, scan_started: null, error: errorInfo(e) });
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
        name = row.name.trim() !== "" ? row.name : "amplifier";
      } else if (!savedAddress(d)) {
        patch({ message: "Select an amplifier first.", error: null });
        return;
      } else {
        name = latest?.ble_device?.name ?? name;
      }
    }
    patch({ busy: true, message: d.transport === "ble" ? `Connecting to ${name}...` : null, error: null });
    try {
      await api.connectTo(target);
      const settings: Record<string, unknown> = { transport: d.transport };
      if (d.transport === "ble" && target.address) settings.ble = { address: target.address, name };
      await api.call("settings.set", settings).catch(() => undefined);
      if (d.transport === "ble" && target.address) ctx.dispatch({ type: "ble_device", device: { name, address: target.address } });
      patch({ busy: false, message: `Connected to ${name}`, remembered: target.address ?? d.remembered });
    } catch (e) {
      logError(target.transport, e);
      patch({ busy: false, message: null, error: errorInfo(e) });
    }
  };

  const forget = async (): Promise<void> => {
    if (!api) return;
    try {
      await api.call("settings.set", { ble: { address: null } });
      ctx.dispatch({ type: "ble_device", device: null });
      patch({ remembered: null, message: "Saved amplifier forgotten", error: null });
    } catch (e) {
      patch({ message: null, error: errorInfo(e) });
    }
  };

  const copyLog = async (): Promise<void> => {
    if (!api) return;
    try {
      const r = (await api.call("link.log", { max_lines: 300 })) as { lines: string[]; summary?: string[] };
      const app = (latest?.conn_log ?? []).map((l) => `app ${new Date(l.at).toISOString()} ${l.kind} ${l.name}: ${l.detail}`);
      await api.copy([...app, ...(r.summary ?? []), ...r.lines].join("\n"));
      patch({ message: `Log copied (${r.lines.length} lines)`, error: null });
    } catch (e) {
      patch({ message: null, error: errorInfo(e) });
    }
  };

  const bScan = button("conn_scan", "Scan", () => void scan());
  const visibleRows = (d: ConnectionDialog) => scanRows(d.devices, d.show_all, savedAddress(d)).rows;
  const scrollTo = (d: ConnectionDialog, pos: number): void => {
    const n = visibleRows(d).length;
    patch({ scroll: Math.max(0, Math.min(Math.max(0, n - VISIBLE_ROWS), pos)) });
  };
  const rows = Array.from({ length: VISIBLE_ROWS }, (_, i) => {
    const row = el("div", { id: `conn_row_${i + 1}`, cls: "conn-row empty", rect: element(`conn_row_${i + 1}`), val: true });
    row.addEventListener("click", (e) => {
      e.stopPropagation();
      const d = dlg();
      const r = d ? visibleRows(d)[d.scroll + i] : undefined;
      if (d && r) patch({ selected: r.index });
    });
    row.addEventListener("wheel", (e) => {
      const d = dlg();
      if (!d) return;
      e.preventDefault();
      scrollTo(d, d.scroll + (e.deltaY > 0 ? 1 : -1));
    });
    modal.add(row);
    return row;
  });
  const help = el("div", { id: "conn_help", cls: "dlg-text wrap conn-help", rect: element("conn_help"), val: true });
  modal.add(help);
  const showBox = el("div", { id: "conn_show_all", cls: "dlg-box", rect: element("conn_show_all") });
  showBox.addEventListener("click", (e) => {
    e.stopPropagation();
    const d = dlg();
    if (!d || d.transport !== "ble") return;
    const cur = d.selected === null ? null : d.devices[d.selected]?.address ?? null;
    const show = !d.show_all;
    patch({ show_all: show, selected: pickSelection(cur, d.devices, savedAddress(d), show), scroll: 0 });
  });
  const showLabel = dlgText(element("conn_show_all_label"), "Show all");
  showLabel.setAttribute("data-layout", "conn_show_all_label");
  modal.add(showBox, showLabel);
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
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const vis = visibleRows(d);
      if (vis.length === 0) return;
      const step = e.key === "ArrowDown" ? 1 : -1;
      const at = vis.findIndex((r) => r.index === d.selected);
      const to = Math.max(0, Math.min(vis.length - 1, at < 0 ? (step === 1 ? 0 : vis.length - 1) : at + step));
      // the selection follows the keys and stays visible
      const scroll = to < d.scroll ? to : to >= d.scroll + VISIBLE_ROWS ? to - VISIBLE_ROWS + 1 : d.scroll;
      patch({ selected: vis[to].index, scroll });
      e.preventDefault();
    }
  };
  document.addEventListener("keydown", onKey);

  // the remembered device is shown as "last used" after the first scan
  void api?.call("settings.get", {}).then((r) => {
    const addr = (r as { ble?: { address?: string | null } }).ble?.address ?? null;
    if (addr && dlg()) patch({ remembered: addr });
  }).catch(() => undefined);

  const render = (): void => {
    const s = latest;
    const d = dlg();
    if (!s || !d) return;
    const isBle = d.transport === "ble";
    usb.classList.toggle("on", !isBle);
    usb.innerHTML = isBle ? "" : check();
    ble.classList.toggle("on", isBle);
    ble.innerHTML = isBle ? check() : "";
    showBox.classList.toggle("on", d.show_all);
    showBox.classList.toggle("disabled", !isBle);
    showBox.innerHTML = d.show_all ? check() : "";
    showLabel.classList.toggle("disabled", !isBle);
    const saved = savedAddress(d);
    const input: ScanInput = {
      transport: d.transport, devices: d.devices, scanning: d.scanning, scanned: d.scanned, scan_started: d.scan_started,
      show_all: d.show_all, error: d.error, message: d.message, scroll: d.scroll, remembered: saved,
    };
    const v = isBle ? scanView(input, s.platform, Date.now()) : { help: "", message: d.error ? errorSentence(d.error) : d.message ?? "", scanLabel: "Scan" };
    bScan.textContent = v.scanLabel;
    bScan.classList.toggle("disabled", !isBle || d.scanning);
    bConnect.textContent = d.busy ? "Connecting..." : "Connect";
    bConnect.classList.toggle("disabled", d.busy);
    bDisconnect.classList.toggle("disabled", s.connection === "disconnected");
    bForget.classList.toggle("disabled", !isBle || saved === null);
    bCopy.classList.toggle("disabled", false);
    const vis = isBle ? visibleRows(d) : [];
    rows.forEach((row, i) => {
      const r = vis[d.scroll + i];
      row.replaceChildren();
      if (r) {
        row.append(el("span", { cls: "conn-name", text: r.label }), el("span", { cls: "conn-bars", html: barsSvg(r.bars) }),
          el("span", { cls: "conn-right", text: r.right }));
      }
      row.title = r ? r.title : "";
      row.classList.toggle("empty", !r);
      row.classList.toggle("amp", r?.cls === "amp");
      row.classList.toggle("other", r?.cls === "other");
      row.classList.toggle("sel", r !== undefined && d.selected === r.index);
      row.style.visibility = r ? "visible" : "hidden";
    });
    help.textContent = vis.length === 0 ? v.help : "";
    help.style.display = vis.length === 0 && v.help !== "" ? "block" : "none";
    stats.textContent = connStatsText(s.link?.conn);
    msg.textContent = v.message;
    msg.title = d.error ? errorTooltip(d.error) : "";
    // the elapsed seconds tick once a second while scanning
    if (d.scanning && !ticker) ticker = setInterval(render, 1000);
    else if (!d.scanning && ticker) {
      clearInterval(ticker);
      ticker = null;
    }
  };

  return {
    el: modal.el,
    destroy: () => {
      document.removeEventListener("keydown", onKey);
      if (ticker) clearInterval(ticker);
      ticker = null;
      scanSeq += 1;
    },
    update(s: MixerState): void {
      latest = s;
      const d = dlg();
      if (!d) return;
      render();
      if (d.auto_scan && !autoDone) {
        autoDone = true;
        const over = s.connection === "connected" && s.transport !== null && (s.transport === "ble" || s.transport === "ble-sim");
        if (over) patch({ message: `Connected to ${s.ble_device?.name ?? "the amplifier"}. Disconnect to scan again.` });
        else queueMicrotask(() => void scan());
      }
    },
  };
}
