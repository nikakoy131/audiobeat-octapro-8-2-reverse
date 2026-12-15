// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { mountDialogs } from "../src/views/dialogs/host";
import { mountLinkStatus, tooltip } from "../src/views/link-status";
import type { LinkStats } from "../src/types";
import { collectDump } from "../src/layout-dump";
import { mount, q } from "./views-helpers";

const stats = (over: Partial<LinkStats> = {}): LinkStats => ({
  transport: "ble", level: "good", level_class: "op", rtt_ms: 180, in_flight_ms: null, queue_depth: 0, timeout_ms: 8000,
  heartbeat_interval_ms: 3000, timeouts_total: 1, stale_frames: 2, reconnects: 0, mtu: 247, mtu_low: false, simulated: false,
  op: { last_ms: 150, ewma_ms: 180, p95_ms: 400, max_ms: 500, samples: 9 }, block: null, ...over,
});

const up = (m: ReturnType<typeof mount>, transport: string, s: LinkStats | null, at = Date.now()) => {
  m.store.dispatch({ type: "transport", name: transport });
  m.store.dispatch({ type: "connection", state: "connected" });
  if (s) m.store.dispatch({ type: "link", stats: s, at });
};

afterEach(() => vi.useRealTimers());

describe("link indicator view", () => {
  it("is hidden while disconnected", () => {
    const m = mount(mountLinkStatus);
    expect(q(m, "link").style.display).toBe("none");
  });
  it("shows the text and the level class per level over Bluetooth", () => {
    const m = mount(mountLinkStatus);
    up(m, "ble", stats());
    expect(q(m, "link").textContent).toBe("Bluetooth: good link 180 ms");
    expect(q(m, "link").classList.contains("link-good")).toBe(true);
    expect(q(m, "link").querySelectorAll("rect")).toHaveLength(4);
    for (const [level, cls] of [["slow", "link-slow"], ["very_slow", "link-very-slow"], ["stalled", "link-alert"]] as const) {
      m.store.dispatch({ type: "link", stats: stats({ level, rtt_ms: 2300, in_flight_ms: 12000 }), at: Date.now() });
      expect(q(m, "link").classList.contains(cls), level).toBe(true);
      expect(q(m, "link").getAttribute("data-level")).toBe(level);
    }
    expect(q(m, "link").textContent).toBe("Bluetooth: no reply for 12 s");
  });
  it("lit bars follow the level", () => {
    const m = mount(mountLinkStatus);
    up(m, "ble", stats({ level: "slow", rtt_ms: 700 }));
    const lit = () => [...q(m, "link").querySelectorAll("rect")].filter((r) => r.getAttribute("opacity") === "1").length;
    expect(lit()).toBe(2);
  });
  it("includes the pending count", () => {
    const m = mount(mountLinkStatus);
    up(m, "ble", stats({ level: "slow", rtt_ms: 2300 }));
    m.store.dispatch({ type: "write_state", key: "gain:2", state: "pending", pending_count: 4 });
    expect(q(m, "link").textContent).toBe("Bluetooth: slow link 2.3 s, 4 changes pending");
  });
  it("USB stays hidden at good and appears at slow", () => {
    const m = mount(mountLinkStatus);
    up(m, "usb", stats({ transport: "usb" }));
    expect(q(m, "link").style.display).toBe("none");
    m.store.dispatch({ type: "link", stats: stats({ transport: "usb", level: "slow", rtt_ms: 650 }), at: Date.now() });
    expect(q(m, "link").style.display).toBe("");
    expect(q(m, "link").textContent).toBe("USB: slow link 650 ms");
  });
  it("shows reconnecting with the attempt number", () => {
    const m = mount(mountLinkStatus);
    up(m, "ble", stats());
    m.store.dispatch({ type: "connection", state: "disconnected" });
    m.store.dispatch({ type: "reconnecting", attempt: 3 });
    expect(q(m, "link").textContent).toBe("Bluetooth: reconnecting (attempt 3)");
    expect(q(m, "link").classList.contains("link-alert")).toBe(true);
  });
  it("turns stalled by itself when no event.link arrives for 5 s", () => {
    vi.useFakeTimers();
    const m = mount(mountLinkStatus);
    up(m, "ble", stats(), Date.now());
    expect(q(m, "link").getAttribute("data-level")).toBe("good");
    vi.advanceTimersByTime(7000);
    expect(q(m, "link").getAttribute("data-level")).toBe("stalled");
    expect(q(m, "link").textContent).toMatch(/^Bluetooth: no reply for [6-8]\.\d s$/);
  });
  it("a click opens the Connection dialog", () => {
    const m = mount(mountLinkStatus, mountDialogs);
    up(m, "ble", stats());
    q(m, "link").click();
    expect(m.store.state.dialog?.kind).toBe("connection");
  });
  it("the tooltip lists round trips, timeout, MTU warning", () => {
    const t = tooltip(stats({ mtu: 23, mtu_low: true }), 1500);
    expect(t).toContain("Writes and short replies: last 150 ms, p95 400 ms, max 500 ms");
    expect(t).toContain("Block reads: no samples");
    expect(t).toContain("Timeout 8.0 s");
    expect(t).toContain("MTU 23 (below 185, the amp may not answer reliably)");
    expect(t).toContain("Last link update 1.5 s ago");
  });
  it("the layout dump carries the link text and level", () => {
    const m = mount(mountLinkStatus);
    up(m, "ble", stats({ level: "slow", rtt_ms: 2300 }));
    const d = collectDump(m.root as never, {}, 1);
    expect(d.link).toEqual({ visible: true, text: "Bluetooth: slow link 2.3 s", level: "slow" });
    expect(d.values.link).toBe("Bluetooth: slow link 2.3 s");
  });
  it("the layout dump lists the controls marked unloaded", () => {
    const root = document.createElement("div");
    root.innerHTML = '<div data-layout="fader_1" class="unloaded"></div><div data-layout="fader_2"></div>';
    const d = collectDump(root as never, {}, 1);
    expect(d.unloaded).toEqual(["fader_1"]);
  });
});
