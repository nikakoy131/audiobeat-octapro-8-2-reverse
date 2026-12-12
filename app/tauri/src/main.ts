// Entry point: builds the 1200 x 700 window from the layout, connects the store, writer and the
// connection manager to the shell, and (when asked) writes metrics and the layout dump.
import "./theme.css";
import { Connection } from "./connection";
import { appConfig, call, layoutDump, onEvent, writeCoalesced, writeDrop, writeFlush } from "./engine";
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
  const cfg = await appConfig().catch(() => ({ transport: "usb" } as { transport: string; version?: string }));
  const conn = new Connection({
    call: (m, p) => call(m, p), drop: writeDrop, dispatch: store.dispatch, getState: () => store.state,
    transport: () => cfg.transport,
  });
  const writer = new Writer(
    { call: (m, p) => call(m, p), coalesced: writeCoalesced, flush: writeFlush, pickSave, pickOpen },
    store.dispatch, (text) => store.dispatch({ type: "status", text }),
  );
  const ctx: Ctx = { dispatch: store.dispatch, toggleConnection: () => void conn.userToggle(), root };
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
    mountTopbar(ctx), ...eqViews, mountRouteMatrix(ctx),
    mountMainStrip(ctx), mountStrips(ctx), mountLinkRow(ctx), mountCar(ctx),
    mountDialogs(ctx),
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
  });
  if (cfg.version) store.dispatch({ type: "app_info", app_version: cfg.version });
  await onEvent((e) => void conn.onEvent(e));
  // The shell starts the engine on a thread: ask until it answers, then check the API version.
  for (;;) {
    try {
      const hello = await call<{ api_version: number; engine_version: string; platform: string }>("engine.hello");
      await conn.onEvent({ kind: "hello", hello });
      break;
    } catch {
      await new Promise((r) => setTimeout(r, 300));
    }
  }
  await conn.attempt();
}

void start();
