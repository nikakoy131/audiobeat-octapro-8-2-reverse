// Link indicator formatter (contracts/link-ui.md): one pure function, the view only renders it.
import type { LinkConn, LinkStats, LinkView } from "./types";

/** No `event.link` for this long while connected = the engine is stuck (shown as stalled). */
export const STUCK_AFTER_MS = 5000;

export const isBluetooth = (transport: string | null | undefined): boolean => transport === "ble" || transport === "ble-sim";

/** `999 ms`, `1.0 s`, `2.3 s`, `12 s`. */
export function fmtDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const s = ms / 1000;
  return s < 9.95 ? `${s.toFixed(1)} s` : `${Math.round(s)} s`;
}

const BARS = { good: 3, slow: 2, very_slow: 1, stalled: 0 } as const;
const CLS = { good: "link-good", slow: "link-slow", very_slow: "link-very-slow", stalled: "link-alert" } as const;
const HIDDEN: LinkView = { visible: false, text: "", level: "good", bars: 0, cls: "link-good" };

function pendingText(n: number): string {
  return n <= 0 ? "" : `, ${n} ${n === 1 ? "change" : "changes"} pending`;
}

export function linkView(conn: LinkConn, stats: LinkStats | null, pending: number, simulated: boolean, now: number): LinkView {
  const bt = isBluetooth(conn.transport);
  const name = bt ? "Bluetooth" : "USB";
  const tail = `${pendingText(pending)}${simulated || stats?.simulated ? " (simulated)" : ""}`;
  const view = (level: LinkView["level"], words: string, visible = true): LinkView => ({
    visible, text: `${name}: ${words}${tail}`, level, bars: BARS[level], cls: CLS[level],
  });
  if (conn.reconnecting !== null) {
    return bt ? view("stalled", `reconnecting (attempt ${conn.reconnecting})`) : HIDDEN;
  }
  if (conn.state === "disconnected") return HIDDEN;
  if (conn.state === "connecting") return bt ? { ...view("good", "connecting..."), bars: 0 } : HIDDEN;
  // connected: the engine's own level, unless it has gone quiet
  const quiet = conn.stats_at === null ? 0 : now - conn.stats_at;
  let v: LinkView;
  if (quiet > STUCK_AFTER_MS) {
    v = view("stalled", `no reply for ${fmtDuration(quiet)}`);
  } else {
    const level = stats?.level ?? "good";
    const lv = (["good", "slow", "very_slow", "stalled"] as const).includes(level) ? level : "good";
    if (lv === "stalled") {
      v = view("stalled", `no reply for ${fmtDuration(stats?.in_flight_ms ?? stats?.rtt_ms ?? 0)}`);
    } else {
      const label = lv === "good" ? "good link" : lv === "slow" ? "slow link" : "very slow link";
      v = view(lv, stats?.rtt_ms != null ? `${label} ${fmtDuration(stats.rtt_ms)}` : label);
    }
  }
  // over USB the indicator appears only at slow or worse, so the USB window looks as before
  return bt || v.level !== "good" ? v : { ...v, visible: false };
}
