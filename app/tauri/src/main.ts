// Entry point: builds the 1200 x 700 window from the layout, connects the store, writer and the
// connection manager to the shell, and (when asked) writes metrics and the layout dump.
import "./theme.css";
import { Connection } from "./connection";
import { appConfig, call, cancelTags, layoutDump, onEvent, writeCoalesced, writeDropUser, writeFlush, writeResume } from "./engine";
import type { AppConfig } from "./engine";
import { el } from "./dom";
import { pickOpen, pickSave } from "./files";
import { collectDump } from "./layout-dump";
import { element } from "./layout";
import { metrics } from "./metrics";
import { Store } from "./store";
import { Writer } from "./writer";
import { mountCar } from "./views/car";
import type { Ctx, View } from "./views/ctx";
import { mountDialogs } from "./views/dialogs/host";
import { mountLinkStatus } from "./views/link-status";
import { mountPending } from "./views/pending";
import { mountEqGraph } from "./views/eq-graph";
import { mountEqSliders } from "./views/eq-sliders";
import { mountEqTable } from "./views/eq-table";
import { mountLinkRow } from "./views/link-row";
import { mountRouteMatrix } from "./views/route-matrix";
import { mountMainStrip } from "./views/main-strip";
import { mountStrips } from "./views/strips";
import { mountTopbar } from "./views/topbar";
import { mountXover } from "./views/xover";

const PANELS: Array<[string, string]> = [
  ["eq_panel", "panel eq"], ["hpf_panel", "panel"], ["lpf_panel", "panel"],
  ["strip_panel", "panel"], ["car_panel", "panel"],
];

function build(): HTMLElement {
  const root = document.getElementById("app") as HTMLElement;
  for (const [id, cls] of PANELS) root.appendChild(el("div", { id, cls, rect: element(id) }));
  return root;
}

async function start(): Promise<void> {
  const root = build();
  const store = new Store();
  // the shell starts the engine on a thread: wait for it before reading the saved settings
  let cfg: AppConfig = { transport: "usb" };
  const conn = new Connection({
    call: (m, p, tag) => call(m, p, tag), cancel: cancelTags, resume: writeResume, dropUser: writeDropUser,
    dispatch: store.dispatch, getState: () => store.state, transport: () => cfg.transport,
  });
  const writer = new Writer(
    { call: (m, p) => call(m, p), coalesced: writeCoalesced, flush: writeFlush, reload: (withMaster) => conn.reload(withMaster), pickSave, pickOpen },
    store.dispatch, (text) => store.dispatch({ type: "status", text }), { getState: () => store.state },
  );
  const ctx: Ctx = {
    dispatch: store.dispatch, toggleConnection: () => void conn.userToggle(), root,
    api: {
      call: (m, p) => call(m, p ?? {}),
      connectTo: async (t) => {
        await conn.connectTo(t);
        cfg = { ...cfg, transport: t.transport };
      },
      disconnect: () => conn.userDisconnect(),
      copy: async (text) => {
        try {
          await navigator.clipboard.writeText(text);
        } catch {
          const ta = document.createElement("textarea");
          ta.value = text;
          document.body.append(ta);
          ta.select();
          document.execCommand("copy");
          ta.remove();
        }
      },
      kind: (tick) => (tick === "ble" ? (cfg.transport === "ble-sim" ? "ble-sim" : "ble") : (cfg.transport === "ble" || cfg.transport === "ble-sim" ? "usb" : cfg.transport)),
    },
  };
  // the matrix replaces the EQ graph, table, sliders and filter panels while the Route view shows
  const eqSide: Element[] = ["eq_panel", "hpf_panel", "lpf_panel"]
    .map((id) => root.querySelector(`[data-layout="${id}"]`)).filter((e): e is Element => e !== null);
  const collect = (mk: (c: Ctx) => View): View => {
    const before = new Set(Array.from(root.children));
    const v = mk(ctx);
    for (const c of Array.from(root.children)) if (!before.has(c)) eqSide.push(c);
    return v;
  };
  const eqViews = [mountEqGraph, mountEqTable, mountEqSliders, mountXover].map(collect);
  const views: View[] = [
    mountTopbar(ctx), mountLinkStatus(ctx), ...eqViews, mountRouteMatrix(ctx),
    mountMainStrip(ctx), mountStrips(ctx), mountLinkRow(ctx), mountCar(ctx),
    mountDialogs(ctx), mountPending(ctx),
    { update: (s) => eqSide.forEach((e) => e.classList.toggle("hidden-view", s.view === "route")) },
  ];
  let dumpTimer: ReturnType<typeof setTimeout> | null = null;
  const scheduleDump = (): void => {
    if (dumpTimer) clearTimeout(dumpTimer);
    dumpTimer = setTimeout(() => {
      dumpTimer = null;
      void layoutDump(collectDump(root, {}, window.devicePixelRatio || 1)).catch(() => undefined);
    }, 150);
  };
  let populated = false;
  const render = (s: typeof store.state): void => {
    for (const v of views) v.update(s);
    metrics.frame();
    if (s.connection === "connected" && s.channels[0].eq.length > 0 && !populated) {
      populated = true;
      metrics.ready();
    }
    scheduleDump();
  };
  render(store.state);
  store.subscribe((after, a, before) => {
    render(after);
    void writer.handle(a, before, after);
    // a channel selected before its bulk read arrived is read at once
    if (a.type === "select_ch") void conn.ensureLoaded(a.ch);
  });
  await onEvent((e) => void conn.onEvent(e));
  // The shell starts the engine on a thread: ask until it answers, then check the API version.
  for (;;) {
    try {
      const hello = await call<{ api_version: number; engine_version: string; platform: string }>("engine.hello");
      await conn.onEvent({ kind: "hello", hello });
      cfg = await appConfig().catch(() => cfg);
      if (cfg.version) store.dispatch({ type: "app_info", app_version: cfg.version });
      break;
    } catch {
      await new Promise((r) => setTimeout(r, 300));
    }
  }
  await conn.attempt();
}

void start();
