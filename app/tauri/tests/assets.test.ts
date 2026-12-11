import { describe, expect, it } from "vitest";
import * as assets from "../src/views/assets";

describe("assets (research C16)", () => {
  const all = Object.entries(assets).filter(([, v]) => typeof v === "function") as [string, () => string][];
  it("exports the drawings we need", () => {
    for (const n of ["logo", "car", "speaker", "speakerMuted", "triangleLeft", "triangleRight", "marker", "check"]) {
      expect(Object.keys(assets)).toContain(n);
    }
  });
  it("every asset is an inline SVG string without external references", () => {
    for (const [name, fn] of all) {
      const svg = fn();
      expect(svg.startsWith("<svg"), name).toBe(true);
      expect(svg.trim().endsWith("</svg>"), name).toBe(true);
      expect(svg.replace(/xmlns="[^"]*"/, ""), name).not.toMatch(/https?:|href=|src=|url\((?!#)|@import|<image|<script/i);
    }
  });
});
