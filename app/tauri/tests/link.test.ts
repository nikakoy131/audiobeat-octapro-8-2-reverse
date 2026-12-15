import { describe, expect, it } from "vitest";
import { fmtDuration, isBluetooth, linkView, STUCK_AFTER_MS } from "../src/link";
import type { LinkConn, LinkStats } from "../src/types";

const stats = (over: Partial<LinkStats> = {}): LinkStats => ({
  transport: "ble", level: "good", level_class: "op", rtt_ms: 180, in_flight_ms: null, queue_depth: 0,
  timeout_ms: 8000, heartbeat_interval_ms: 3000, timeouts_total: 0, stale_frames: 0, reconnects: 0,
  mtu: 247, mtu_low: false, simulated: false, op: null, block: null, ...over,
});
const conn = (over: Partial<LinkConn> = {}): LinkConn => ({
  state: "connected", transport: "ble", reconnecting: null, stats_at: 1000, ...over,
});
const NOW = 1500;

describe("duration formatting", () => {
  it("ms below a second, one decimal below ten seconds, whole seconds above", () => {
    expect(fmtDuration(999)).toBe("999 ms");
    expect(fmtDuration(180)).toBe("180 ms");
    expect(fmtDuration(1000)).toBe("1.0 s");
    expect(fmtDuration(2340)).toBe("2.3 s");
    expect(fmtDuration(12000)).toBe("12 s");
    expect(fmtDuration(12400)).toBe("12 s");
  });
  it("knows the Bluetooth transports", () => {
    expect(isBluetooth("ble")).toBe(true);
    expect(isBluetooth("ble-sim")).toBe(true);
    for (const t of ["usb", "hid", "fake", null]) expect(isBluetooth(t)).toBe(false);
  });
});

describe("linkView state table", () => {
  it("good link over Bluetooth", () => {
    const v = linkView(conn(), stats(), 0, false, NOW);
    expect(v).toMatchObject({ visible: true, text: "Bluetooth: good link 180 ms", level: "good", bars: 3, cls: "link-good" });
  });
  it("slow with pending changes, plural and singular", () => {
    const s = stats({ level: "slow", rtt_ms: 2300 });
    expect(linkView(conn(), s, 4, false, NOW).text).toBe("Bluetooth: slow link 2.3 s, 4 changes pending");
    expect(linkView(conn(), s, 1, false, NOW).text).toBe("Bluetooth: slow link 2.3 s, 1 change pending");
    expect(linkView(conn(), s, 1, false, NOW)).toMatchObject({ bars: 2, cls: "link-slow", level: "slow" });
  });
  it("very slow is bold-class with one bar", () => {
    const v = linkView(conn(), stats({ level: "very_slow", rtt_ms: 3000 }), 0, false, NOW);
    expect(v).toMatchObject({ text: "Bluetooth: very slow link 3.0 s", bars: 1, cls: "link-very-slow" });
  });
  it("stalled shows how long the transaction is in flight, on the alert pill", () => {
    const v = linkView(conn(), stats({ level: "stalled", in_flight_ms: 12000 }), 2, false, NOW);
    expect(v).toMatchObject({ text: "Bluetooth: no reply for 12 s, 2 changes pending", bars: 0, cls: "link-alert", level: "stalled" });
  });
  it("reconnecting with the attempt number", () => {
    const v = linkView(conn({ state: "disconnected", reconnecting: 3 }), null, 1, false, NOW);
    expect(v).toMatchObject({ visible: true, text: "Bluetooth: reconnecting (attempt 3), 1 change pending", bars: 0, cls: "link-alert" });
  });
  it("connecting", () => {
    const v = linkView(conn({ state: "connecting", stats_at: null }), null, 0, false, NOW);
    expect(v).toMatchObject({ visible: true, text: "Bluetooth: connecting...", cls: "link-good", bars: 0 });
  });
  it("hidden while disconnected", () => {
    expect(linkView(conn({ state: "disconnected" }), null, 0, false, NOW).visible).toBe(false);
  });
  it("simulated suffix", () => {
    expect(linkView(conn({ transport: "ble-sim" }), stats({ simulated: true }), 0, false, NOW).text).toBe("Bluetooth: good link 180 ms (simulated)");
    expect(linkView(conn(), stats(), 2, true, NOW).text).toBe("Bluetooth: good link 180 ms, 2 changes pending (simulated)");
  });
  it("without a round trip yet it says only good link", () => {
    expect(linkView(conn(), stats({ rtt_ms: null }), 0, false, NOW).text).toBe("Bluetooth: good link");
  });
});

describe("USB visibility", () => {
  it("is hidden at good and shown at slow or worse", () => {
    const c = conn({ transport: "usb" });
    expect(linkView(c, stats({ transport: "usb" }), 0, false, NOW).visible).toBe(false);
    expect(linkView(c, stats({ transport: "usb" }), 3, false, NOW).visible).toBe(false);
    const slow = linkView(c, stats({ transport: "usb", level: "slow", rtt_ms: 650 }), 0, true, NOW);
    expect(slow).toMatchObject({ visible: true, text: "USB: slow link 650 ms (simulated)" });
    expect(linkView(c, stats({ transport: "usb", level: "stalled", in_flight_ms: 6000 }), 0, false, NOW).visible).toBe(true);
  });
  it("a USB reconnect stays hidden (the connect button says it)", () => {
    expect(linkView(conn({ transport: "usb", state: "disconnected", reconnecting: 2 }), null, 0, false, NOW).visible).toBe(false);
  });
});

describe("engine-stuck watchdog", () => {
  it("shows stalled after 5 s without event.link while connected", () => {
    expect(STUCK_AFTER_MS).toBe(5000);
    const c = conn({ stats_at: 1000 });
    expect(linkView(c, stats(), 0, false, 5999).level).toBe("good");
    const v = linkView(c, stats(), 0, false, 8000);
    expect(v).toMatchObject({ level: "stalled", cls: "link-alert", bars: 0, text: "Bluetooth: no reply for 7.0 s" });
  });
  it("applies to USB too (visible then)", () => {
    const v = linkView(conn({ transport: "usb", stats_at: 0 }), stats({ transport: "usb" }), 0, false, 9000);
    expect(v).toMatchObject({ visible: true, level: "stalled", text: "USB: no reply for 9.0 s" });
  });
});
