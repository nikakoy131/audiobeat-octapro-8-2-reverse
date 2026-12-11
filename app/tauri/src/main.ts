// Entry point: builds the 1200 x 700 window from the layout, connects the store, writer and the
// connection manager to the shell, and (when asked) writes metrics and the layout dump.
import "./theme.css";
import { Connection } from "./connection";
import { appConfig, call, onEvent, writeCoalesced, writeDrop, writeFlush } from "./engine";
import { el } from "./dom";
import { element } from "./layout";
import { Store } from "./store";
import { Writer } from "./writer";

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
  build();
  const store = new Store();
  const cfg = await appConfig().catch(() => ({ transport: "usb" }));
  const conn = new Connection({
    call: (m, p) => call(m, p), drop: writeDrop, dispatch: store.dispatch, getState: () => store.state,
    transport: () => cfg.transport,
  });
  const writer = new Writer(
    { call: (m, p) => call(m, p), coalesced: writeCoalesced, flush: writeFlush },
    store.dispatch, (text) => store.dispatch({ type: "status", text }),
  );
  store.subscribe((after, a, before) => void writer.handle(a, before, after));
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
