// Metrics hooks (research.md C11): with OCTAPRO_METRICS_FILE set, the shell appends JSON lines
// for `ready`, per-second `frames` while a drag is in progress, and `release` (wall ms).
import { invoke } from "@tauri-apps/api/core";

export interface FrameLine {
  count: number;
  window_ms: number;
}

/** Counts redraws and cuts a report every `windowMs`. Pure: the caller passes the clock. */
export class FrameCounter {
  private count = 0;
  private since: number | null = null;

  constructor(private readonly windowMs = 1000) {}

  start(now: number): void {
    this.count = 0;
    this.since = now;
  }

  frame(_now: number): void {
    if (this.since !== null) this.count++;
  }

  /** A report when a full window has elapsed, else null. */
  due(now: number): FrameLine | null {
    if (this.since === null || now - this.since < this.windowMs) return null;
    const line = { count: this.count, window_ms: now - this.since };
    this.count = 0;
    this.since = now;
    return line;
  }

  /** The partial window on drag end (null when nothing is running). */
  stop(now: number): FrameLine | null {
    if (this.since === null) return null;
    const line = { count: this.count, window_ms: now - this.since };
    this.since = null;
    this.count = 0;
    return line;
  }
}

function send(event: string, extra: object = {}): void {
  void invoke("metrics_line", { event, extra }).catch(() => undefined);
}

const counter = new FrameCounter();
let readySent = false;
let timer: ReturnType<typeof setInterval> | null = null;

export const metrics = {
  ready(): void {
    if (readySent) return;
    readySent = true;
    send("ready");
  },
  dragStart(): void {
    counter.start(performance.now());
    timer = setInterval(() => {
      const l = counter.due(performance.now());
      if (l) send("frames", l);
    }, 250);
  },
  frame(): void {
    counter.frame(performance.now());
  },
  dragEnd(): void {
    if (timer) clearInterval(timer);
    timer = null;
    const l = counter.stop(performance.now());
    if (l && l.count > 0) send("frames", l);
  },
  /** The wall-clock moment of release; the harness subtracts it from the packet timestamp. */
  release(): void {
    send("release");
  },
};
