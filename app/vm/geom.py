#!/usr/bin/env python3
"""Pixel coordinates for the VM scenarios, computed from app/shared/layout.json.

Stdlib only. CLI (prints "x y"):
    geom.py element <id>            centre of an element (ids of layout.json; repeated ids with
                                    their number, e.g. ch_btn_3, fader_7, num_12, ch_list_4)
    geom.py point --freq F --gain G   point of a band numeral in the plot
    geom.py fader --ch N --db X       point on a channel fader (--ch 0 = Main fader)
    geom.py slider --band N --db X    point on an EQ band slider
    geom.py xslider --kind hpf|lpf --hz F   point on a filter frequency slider (linear scale)
    geom.py cell --row q|gain|freq|num --band N
    geom.py bottom <id>               centre x and bottom edge y of an element (drop-down lists start there)
    geom.py corner <id>               left edge x and bottom edge y of an element (where a popup's frame starts)
    geom.py arrow --freq F --gain G --q Q --side left|right   arrow handle of a band numeral
    geom.py marker --k K              centre of car marker K (delay value: --value)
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


def _pitch(base: str, n: int) -> tuple[int, int]:
    """Offset (dx, dy) of repeated element number n relative to the stored base (n=1)."""
    rep = _layout()["repeat"]
    if base in ("ch_list",):
        return 0, (n - 1) * rep["ch_list_pitch"]
    if base in ("num", "q", "gain", "freq", "slider"):
        return (n - 1) * rep["eq_col_pitch"], 0
    return (n - 1) * rep["strip_pitch"], 0


def element_rect(eid: str) -> dict:
    """Rectangle of an element id; ids of repeated controls may use any n of their range."""
    els = _layout()["elements"]
    if eid in els:
        return els[eid]
    base, _, num = eid.rpartition("_")
    if base and num.isdigit() and f"{base}_1" in els:
        n = int(num)
        top = 31 if base in ("num", "q", "gain", "freq", "slider") else (
            10 if base != "marker" and base != "delay" else 10)
        if not 1 <= n <= top:
            raise ValueError(f"{eid}: n must be 1..{top}")
        r = els[f"{base}_1"]
        dx, dy = _pitch(base, n)
        return {"x": r["x"] + dx, "y": r["y"] + dy, "w": r["w"], "h": r["h"]}
    raise ValueError(f"unknown element {eid!r}")


def element(eid: str) -> tuple[int, int]:
    return _centre(element_rect(eid))


def rtcell(ch: int, col: int) -> tuple[int, int]:
    """Centre of routing-matrix cell (output ch 1..10, column 1..14)."""
    if not (1 <= ch <= 10 and 1 <= col <= 14):
        raise ValueError("rtcell: ch must be 1..10 and col 1..14")
    rep = _layout()["repeat"]
    r = element_rect("rt_cell_1_1")
    return _centre({"x": r["x"] + (col - 1) * rep["rt_col_pitch"],
                    "y": r["y"] + (ch - 1) * rep["rt_row_pitch"], "w": r["w"], "h": r["h"]})


def psbtn(slot: int) -> tuple[int, int]:
    """Centre of preset slot button M<slot> (1..6) in the save/load dialog."""
    if not 1 <= slot <= 6:
        raise ValueError("psbtn: slot must be 1..6")
    return element(f"ps_m{slot}")


def fader(ch: int, db: float) -> tuple[int, int]:
    """Point on the fader of channel ch (1..10) or of Main (ch 0) for a level in dB."""
    sc = _layout()["scales"]
    if ch == 0:
        s = sc["main_fader"]
        x = s["x_center"]
    elif 1 <= ch <= 10:
        s = sc["fader"]
        x = s["x_center0"] + (ch - 1) * _layout()["repeat"]["strip_pitch"]
    else:
        raise ValueError("ch must be 0 (Main) or 1..10")
    lo, hi = s["db_bottom"], s["db_top"]
    d = min(max(db, lo), hi)
    y = s["y_top"] + (s["y_bottom"] - s["y_top"]) * (hi - d) / (hi - lo)
    return x, round(y)


def slider(band: int, db: float) -> tuple[int, int]:
    if not 1 <= band <= 31:
        raise ValueError("band must be 1..31")
    s = _layout()["scales"]["eq_slider"]
    d = min(max(db, s["db_bottom"]), s["db_top"])
    x = s["x_center0"] + (band - 1) * _layout()["repeat"]["eq_col_pitch"]
    y = s["y_top"] + (s["y_bottom"] - s["y_top"]) * (s["db_top"] - d) / (s["db_top"] - s["db_bottom"])
    return x, round(y)


def xslider(kind: str, hz: float) -> tuple[int, int]:
    sc = _layout()["scales"]["xover_slider"]
    if kind not in ("hpf", "lpf"):
        raise ValueError("kind must be hpf or lpf")
    s = sc[kind]
    f = min(max(hz, sc["hz_min"]), sc["hz_max"])
    frac = (f - sc["hz_min"]) / (sc["hz_max"] - sc["hz_min"])  # linear, like the original
    return round(s["x0"] + (s["x1"] - s["x0"]) * frac), s["y"]


def cell(row: str, band: int) -> tuple[int, int]:
    if row not in ("num", "q", "gain", "freq"):
        raise ValueError("row must be num|q|gain|freq")
    return element(f"{row}_{band}")


def marker(k: int, value: bool = False) -> tuple[int, int]:
    for m in _layout()["car"]["markers"]:
        if m["k"] == k:
            return _centre(m["value"] if value else m["marker"])
    raise ValueError("marker must be 1..10")


def bottom(eid: str) -> tuple[int, int]:
    r = element_rect(eid)
    return r["x"] + r["w"] // 2, r["y"] + r["h"]


def corner(eid: str) -> tuple[int, int]:
    r = element_rect(eid)
    return r["x"], r["y"] + r["h"]


def arrow(freq: float, gain: float, q: float, side: str) -> tuple[float, float]:
    """Arrow handle at the band's -3 dB end, at least 12 px from the numeral (UI contract)."""
    half = (2 / math.log(2)) * math.asinh(1 / (2 * q)) / 2
    cx, y = point(freq, gain)
    if side == "left":
        return min(freq_to_x(freq / 2**half), cx - 12), y
    return max(freq_to_x(freq * 2**half), cx + 12), y


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pt = sub.add_parser("point")
    pt.add_argument("--freq", type=float, required=True)
    pt.add_argument("--gain", type=float, required=True)
    el = sub.add_parser("element")
    el.add_argument("id")
    fd = sub.add_parser("fader")
    fd.add_argument("--ch", type=int, required=True)
    fd.add_argument("--db", type=float, required=True)
    sl = sub.add_parser("slider")
    sl.add_argument("--band", type=int, required=True)
    sl.add_argument("--db", type=float, required=True)
    xs = sub.add_parser("xslider")
    xs.add_argument("--kind", choices=["hpf", "lpf"], required=True)
    xs.add_argument("--hz", type=float, required=True)
    ce = sub.add_parser("cell")
    ce.add_argument("--row", choices=["num", "q", "gain", "freq"], required=True)
    ce.add_argument("--band", type=int, required=True)
    bt = sub.add_parser("bottom")
    bt.add_argument("id")
    co = sub.add_parser("corner")
    co.add_argument("id")
    ar = sub.add_parser("arrow")
    ar.add_argument("--freq", type=float, required=True)
    ar.add_argument("--gain", type=float, required=True)
    ar.add_argument("--q", type=float, required=True)
    ar.add_argument("--side", choices=["left", "right"], required=True)
    rc = sub.add_parser("rtcell")
    rc.add_argument("--ch", type=int, required=True)
    rc.add_argument("--col", type=int, required=True)
    pb = sub.add_parser("psbtn")
    pb.add_argument("--slot", type=int, required=True)
    mk = sub.add_parser("marker")
    mk.add_argument("--k", type=int, required=True)
    mk.add_argument("--value", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "point":
            xy = point(a.freq, a.gain)
        elif a.cmd == "element":
            xy = element(a.id)
        elif a.cmd == "fader":
            xy = fader(a.ch, a.db)
        elif a.cmd == "slider":
            xy = slider(a.band, a.db)
        elif a.cmd == "xslider":
            xy = xslider(a.kind, a.hz)
        elif a.cmd == "cell":
            xy = cell(a.row, a.band)
        elif a.cmd == "bottom":
            xy = bottom(a.id)
        elif a.cmd == "corner":
            xy = corner(a.id)
        elif a.cmd == "rtcell":
            xy = rtcell(a.ch, a.col)
        elif a.cmd == "psbtn":
            xy = psbtn(a.slot)
        elif a.cmd == "arrow":
            xy = arrow(a.freq, a.gain, a.q, a.side)
        else:
            xy = marker(a.k, a.value)
    except ValueError as e:
        print(f"geom: {e}", file=sys.stderr)
        return 2
    print(round(xy[0]), round(xy[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
