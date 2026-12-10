import "./theme.css";
import { badgeFor } from "./badge";
import { call, onEvent, type EngineEvent } from "./engine";
import { channelButtonRect, layout, type Rect } from "./layout";
import { GraphView } from "./graph-view";

const L = layout();

function place(el: HTMLElement, r: Rect): HTMLElement {
  el.classList.add("abs");
  el.style.left = `${r.x}px`;
  el.style.top = `${r.y}px`;
  el.style.width = `${r.w}px`;
  el.style.height = `${r.h}px`;
  return el;
}

function div(id: string, r: Rect, parent: HTMLElement): HTMLElement {
  const el = document.createElement("div");
  el.id = id;
  parent.appendChild(el);
  return place(el, r);
}

export const state = { channel: 1, connected: false };

const app = document.getElementById("app")!;
const topBar = div("top-bar", L.regions.top_bar, app);
const title = document.createElement("div");
title.id = "title";
title.className = "abs";
title.textContent = "OctaPro";
topBar.appendChild(title);
const badge = div("badge", L.regions.badge, app);
const row = div("channel-row", L.regions.channel_row, app);
const status = div("status", L.regions.status_line, app);

const buttons: HTMLButtonElement[] = [];
for (let ch = 1; ch <= L.channel_buttons.count; ch++) {
  const r = channelButtonRect(ch);
  const b = document.createElement("button");
  b.textContent = `CH${ch}`;
  b.dataset.ch = String(ch);
  b.style.left = `${r.x - L.regions.channel_row.x}px`;
  b.style.top = `${r.y - L.regions.channel_row.y}px`;
  b.style.width = `${r.w}px`;
  b.style.height = `${r.h}px`;
  b.addEventListener("click", () => selectChannel(ch));
  row.appendChild(b);
  buttons.push(b);
}

export function setStatus(text: string): void {
  status.textContent = text;
}

export function setBadge(connectionState: string): void {
  const b = badgeFor(connectionState);
  badge.textContent = b.text;
  badge.style.background = b.color;
  state.connected = connectionState === "connected";
}

const view = new GraphView(app, { setStatus });

export function selectChannel(ch: number): void {
  state.channel = ch;
  buttons.forEach((b, i) => b.classList.toggle("selected", i + 1 === ch));
  void view.loadChannel(ch);
}

let engineLine = "engine: starting";
function handle(e: EngineEvent): void {
  switch (e.kind) {
    case "hello":
      if (e.hello.api_version !== 1) {
        engineLine = `engine API mismatch (engine ${e.hello.api_version}, app 1)`;
      } else {
        engineLine = `engine ${e.hello.engine_version}, api ${e.hello.api_version}`;
      }
      break;
    case "connection":
      setBadge(e.state);
      if (e.state === "connected") void view.reload(); // re-read, never replay writes
      else view.clear();
      break;
    case "engine_exited":
      setBadge("disconnected");
      view.clear();
      engineLine = e.restarting ? "engine stopped, restarting" : "engine stopped";
      break;
    case "restarted":
      engineLine = "engine restarted";
      break;
    case "fatal":
      engineLine = `engine failed to start: ${e.message}`;
      break;
    case "log":
      engineLine = `${e.level}: ${e.message}`;
      break;
    default:
      return;
  }
  setStatus(engineLine);
}

setBadge("disconnected");
buttons[0].classList.add("selected");
setStatus(engineLine);
void onEvent(handle);
void call("device.status").then(
  (s) => {
    const st = (s as { state: string }).state;
    setBadge(st);
    if (st === "connected") void view.loadChannel(state.channel);
  },
  () => undefined,
);
