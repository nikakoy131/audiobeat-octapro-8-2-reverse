#!/usr/bin/env python3
"""Pixel coordinates for the VM scenarios, computed from app/shared/layout.json.

Stdlib only. CLI (prints "x y"):
    geom.py point --freq F --gain G | channel N | badge | field freq|gain|q|band
    geom.py band-prev | band-next
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

LAYOUT_PATH = Path(__file__).resolve().parents[1] / "shared" / "layout.json"


def _layout() -> dict:
    return json.loads(LAYOUT_PATH.read_text())


def _centre(rect: dict) -> tuple[int, int]:
    return rect["x"] + rect["w"] // 2, rect["y"] + rect["h"] // 2


def freq_to_x(freq: float) -> float:
    lay = _layout()
    p, a = lay["plot"], lay["axis"]
    f = min(max(freq, a["param_min_hz"]), a["param_max_hz"])
    frac = math.log10(f / a["freq_min_hz"]) / math.log10(a["freq_max_hz"] / a["freq_min_hz"])
    return p["x0"] + p["w"] * frac


def gain_to_y(gain: float) -> float:
    lay = _layout()
    p, a = lay["plot"], lay["axis"]
    span = a["gain_max_db"] - a["gain_min_db"]
    return p["y0"] + p["h"] * (a["gain_max_db"] - gain) / span


def point(freq: float, gain: float) -> tuple[float, float]:
    return freq_to_x(freq), gain_to_y(gain)


def inverse(x: float, y: float) -> tuple[float, float]:
    lay = _layout()
    p, a = lay["plot"], lay["axis"]
    frac = (x - p["x0"]) / p["w"]
    freq = a["freq_min_hz"] * (a["freq_max_hz"] / a["freq_min_hz"]) ** frac
    span = a["gain_max_db"] - a["gain_min_db"]
    gain = a["gain_max_db"] - span * (y - p["y0"]) / p["h"]
    return freq, gain


def channel(n: int) -> tuple[int, int]:
    b = _layout()["channel_buttons"]
    if not 1 <= n <= b["count"]:
        raise ValueError(f"channel must be 1..{b['count']}")
    return _centre({"x": b["x0"] + (n - 1) * (b["w"] + b["gap"]), "y": b["y"],
                    "w": b["w"], "h": b["h"]})


def badge() -> tuple[int, int]:
    return _centre(_layout()["regions"]["badge"])


def field(name: str) -> tuple[int, int]:
    ro = _layout()["readout_fields"]
    key = f"{name}_field"
    if key not in ro:
        raise ValueError(f"unknown field {name!r}")
    return _centre(ro[key])


def band_prev() -> tuple[int, int]:
    return _centre(_layout()["readout_fields"]["band_prev"])


def band_next() -> tuple[int, int]:
    return _centre(_layout()["readout_fields"]["band_next"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pt = sub.add_parser("point")
    pt.add_argument("--freq", type=float, required=True)
    pt.add_argument("--gain", type=float, required=True)
    ch = sub.add_parser("channel")
    ch.add_argument("n", type=int)
    sub.add_parser("badge")
    fd = sub.add_parser("field")
    fd.add_argument("name", choices=["freq", "gain", "q", "band"])
    sub.add_parser("band-prev")
    sub.add_parser("band-next")
    args = ap.parse_args(argv)
    if args.cmd == "point":
        xy = point(args.freq, args.gain)
    elif args.cmd == "channel":
        xy = channel(args.n)
    elif args.cmd == "badge":
        xy = badge()
    elif args.cmd == "field":
        xy = field(args.name)
    elif args.cmd == "band-prev":
        xy = band_prev()
    else:
        xy = band_next()
    print(round(xy[0]), round(xy[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
