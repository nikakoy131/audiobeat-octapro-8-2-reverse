import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { channelButtonRect, layout } from "../src/layout";
import { badgeFor } from "../src/badge";

const json = JSON.parse(readFileSync(new URL("../../shared/layout.json", import.meta.url), "utf8"));

describe("layout", () => {
  it("returns the contract rectangles from app/shared/layout.json", () => {
    const l = layout();
    expect(l.window).toEqual({ w: 1280, h: 800 });
    expect(l.regions.badge).toEqual(json.regions.badge);
    expect(l.regions.top_bar).toEqual(json.regions.top_bar);
    expect(l.regions.graph).toEqual(json.regions.graph);
    expect(l.regions.status_line).toEqual(json.regions.status_line);
    expect(l.plot).toEqual(json.plot);
  });

  it("places the ten channel buttons at the contract pitch", () => {
    const r1 = channelButtonRect(1);
    expect(r1).toEqual({ x: 101, y: 501, w: 70, h: 26 });
    expect(channelButtonRect(10)).toEqual({ x: 101 + 9 * 94, y: 501, w: 70, h: 26 });
    expect(() => channelButtonRect(0)).toThrow();
    expect(() => channelButtonRect(11)).toThrow();
  });
});

describe("badge", () => {
  it("is green Connected only when connected", () => {
    expect(badgeFor("connected")).toEqual({ text: "Connected", color: json.colors.badge_connected });
  });
  it("is red Disconnect otherwise", () => {
    for (const s of ["disconnected", "connecting", "unknown"]) {
      expect(badgeFor(s)).toEqual({ text: "Disconnect", color: json.colors.badge_disconnected });
    }
  });
});
