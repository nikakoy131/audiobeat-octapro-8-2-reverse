#!/usr/bin/env python3
"""Real visual comparison of our window against the original's baseline screenshot.

Unlike the rectangle check (fidelity.py), this looks at pixels: per region, the mean absolute
colour difference (percent of full scale) and where the "ink" (pixels that differ from the
region's background colour) sits, plus an area-weighted overall score. Pure functions on
crop.Rows; the report goes to app/vm/out/ only (never committed). Deliberate differences (logo
artwork, status text, car drawing) are inside the regions; read the numbers with that in mind.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

Rows = list[list[tuple[int, int, int]]]
Rect = tuple[int, int, int, int]

# window-relative regions (x, y, w, h), 1200 x 700 window
REGIONS: dict[str, Rect] = {
    "topbar": (0, 0, 1200, 58),
    "eq_graph": (8, 60, 1018, 186),
    "eq_table": (8, 246, 1018, 212),
    "hpf_panel": (1032, 59, 160, 196),
    "lpf_panel": (1032, 260, 160, 195),
    "main_strip": (8, 462, 80, 233),
    "channel_strips": (88, 462, 867, 233),
    "car_panel": (960, 462, 237, 233),
}
INK_TOL = 40  # summed per-channel distance from the background colour that counts as ink


def _crop(rows: Rows, r: Rect) -> Rows:
    x, y, w, h = r
    return [row[x:x + w] for row in rows[y:y + h]]


def mean_abs_diff(a: Rows, b: Rows) -> float:
    """Mean absolute per-channel difference as a fraction of 255 (0 = identical)."""
    total = n = 0
    for ra, rb in zip(a, b, strict=False):
        for pa, pb in zip(ra, rb, strict=False):
            total += abs(pa[0] - pb[0]) + abs(pa[1] - pb[1]) + abs(pa[2] - pb[2])
            n += 3
    return total / (n * 255) if n else 0.0


def ink_bbox(rows: Rows) -> Rect | None:
    """Bounding box (x, y, w, h) of pixels that differ from the most common colour."""
    if not rows or not rows[0]:
        return None
    bg = Counter(px for row in rows for px in row).most_common(1)[0][0]
    xs: list[int] = []
    ys: list[int] = []
    for y, row in enumerate(rows):
        for x, px in enumerate(row):
            if abs(px[0] - bg[0]) + abs(px[1] - bg[1]) + abs(px[2] - bg[2]) > INK_TOL:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def score_regions(ours: Rows, ref: Rows, regions: dict[str, Rect] | None = None
                  ) -> tuple[list[dict[str, Any]], float]:
    regions = REGIONS if regions is None else regions
    out: list[dict[str, Any]] = []
    weighted = area = 0.0
    for name, rect in regions.items():
        a, b = _crop(ours, rect), _crop(ref, rect)
        mad = mean_abs_diff(a, b) * 100
        ba, bb = ink_bbox(a), ink_bbox(b)
        row: dict[str, Any] = {"name": name, "rect": list(rect), "mad_pct": round(mad, 2)}
        if ba and bb:
            row.update(ink_dx=ba[0] - bb[0], ink_dy=ba[1] - bb[1],
                       ink_dw=ba[2] - bb[2], ink_dh=ba[3] - bb[3])
        else:
            row.update(ink_dx=None, ink_dy=None, ink_dw=None, ink_dh=None)
        out.append(row)
        weighted += mad * rect[2] * rect[3]
        area += rect[2] * rect[3]
    return out, round(weighted / area, 2) if area else 0.0


def to_markdown(baseline: str, rows: list[dict[str, Any]], overall: float) -> str:
    lines = [f"### Visual difference: {baseline} (overall {overall:.2f} %)", "",
             "| region | mean abs colour diff % | ink dx | ink dy | ink dw | ink dh |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        cells = ["-" if r[k] is None else str(r[k])
                 for k in ("ink_dx", "ink_dy", "ink_dw", "ink_dh")]
        lines.append(f"| {r['name']} | {r['mad_pct']} | " + " | ".join(cells) + " |")
    lines += ["", f"Overall (area-weighted mean abs colour difference): {overall:.2f} %", ""]
    return "\n".join(lines)
