import { describe, expect, it } from "vitest";
import { FrameCounter } from "../src/metrics";

describe("FrameCounter", () => {
  it("counts frames and reports one line per elapsed second", () => {
    const fc = new FrameCounter(1000);
    fc.start(0);
    for (let t = 10; t < 1000; t += 10) fc.frame(t);
    expect(fc.due(999)).toBeNull();
    fc.frame(1000);
    const line = fc.due(1000);
    expect(line).toEqual({ count: 100, window_ms: 1000 });
    expect(fc.due(1001)).toBeNull();
  });

  it("flushes the partial window on stop", () => {
    const fc = new FrameCounter(1000);
    fc.start(0);
    fc.frame(100);
    fc.frame(200);
    expect(fc.stop(500)).toEqual({ count: 2, window_ms: 500 });
    expect(fc.stop(600)).toBeNull();
  });

  it("starts a new window after a report", () => {
    const fc = new FrameCounter(1000);
    fc.start(0);
    fc.frame(500);
    expect(fc.due(1000)).toEqual({ count: 1, window_ms: 1000 });
    fc.frame(1500);
    fc.frame(1600);
    expect(fc.due(2000)).toEqual({ count: 2, window_ms: 1000 });
  });
});
