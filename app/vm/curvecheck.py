#!/usr/bin/env python3
"""Is the response curve at <freq> Hz near <db> dB in a screenshot? (stdlib + geom/pixel)

CLI: curvecheck.py <png> --freq F --db D [--tol-db 1.0] [--color '#d8c050']
Prints the gains (dB) of every curve-coloured pixel in that column of the plot; exit 0 when one
is within --tol-db of D. The 0 dB line has the curve colour too, so use it only for D that is
not within the tolerance of 0 (or to check "no bump").
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import geom  # noqa: E402
import pixel  # noqa: E402


def curve_gains(png: Path, freq: float, color: str = "#d8c050", tol: int = 40) -> list[float]:
    lay = geom._layout()["plot"]
    x = round(geom.freq_to_x(freq))
    y0, y1 = int(lay["y0"]), int(lay["y0"] + lay["h"])
    ys = pixel.column_hits(png, x, y0, y1, color, tol)
    return [round(geom.inverse(x, y)[1], 1) for y in ys]


def _level(gains: list[float]) -> float:
    """The curve level in a column: hits on the 0 dB line (same colour) are ignored."""
    off = [g for g in gains if abs(g) >= 0.5]
    return max(off, key=abs) if off else 0.0


def curve_delta(before: Path, after: Path, freq: float, color: str = "#d8c050") -> float:
    return _level(curve_gains(after, freq, color)) - _level(curve_gains(before, freq, color))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("png")
    ap.add_argument("--before", help="with --by: png taken before the change")
    ap.add_argument("--by", type=float, help="expected change in dB between --before and png")
    ap.add_argument("--freq", type=float, required=True)
    ap.add_argument("--db", type=float)
    ap.add_argument("--tol-db", type=float, default=1.0)
    ap.add_argument("--color", default="#d8c050")
    a = ap.parse_args(argv)
    if a.before:
        d = curve_delta(Path(a.before), Path(a.png), a.freq, a.color)
        print(round(d, 1))
        return 0 if a.by is not None and abs(d - a.by) <= a.tol_db else 1
    gains = curve_gains(Path(a.png), a.freq, a.color)
    print(*gains)
    return 0 if any(abs(g - a.db) <= a.tol_db for g in gains) else 1


if __name__ == "__main__":
    sys.exit(main())
