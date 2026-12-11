#!/usr/bin/env python3
"""Read a pixel from a PNG with the stdlib only (8-bit RGB/RGBA, non-interlaced).

CLI: pixel.py <png> <x> <y> [--expect '#rrggbb' --tol N]  (prints r g b; exit 1 if far)
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _decode(path: Path) -> tuple[int, int, int, list[bytearray]]:
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w = 8, b"", 0
    h = bpp = 0
    while pos < len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        typ, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + n]
        pos += 12 + n
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError("unsupported PNG (need 8-bit RGB/RGBA, non-interlaced)")
            bpp = 3 if ctype == 2 else 4
        elif typ == b"IDAT":
            idat += body
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows: list[bytearray] = []
    prev = bytearray(stride)
    for y in range(h):
        base = y * (stride + 1)
        ft = raw[base]
        line = bytearray(raw[base + 1 : base + 1 + stride])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 1:
                line[i] = (line[i] + a) & 0xFF
            elif ft == 2:
                line[i] = (line[i] + b) & 0xFF
            elif ft == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 0xFF
            elif ft == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 0xFF
        rows.append(line)
        prev = line
    return w, h, bpp, rows


def pixel(path: Path, x: int, y: int) -> tuple[int, int, int]:
    w, h, bpp, rows = _decode(path)
    if not (0 <= x < w and 0 <= y < h):
        raise IndexError(f"({x},{y}) outside {w}x{h}")
    r = rows[y]
    return r[x * bpp], r[x * bpp + 1], r[x * bpp + 2]


def is_close(rgb: tuple[int, int, int], hexcolor: str, tol: int) -> bool:
    h = hexcolor.lstrip("#")
    want = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return all(abs(a - b) <= tol for a, b in zip(rgb, want, strict=True))


def column_hits(path: Path, x: int, y0: int, y1: int, hexcolor: str, tol: int) -> list[int]:
    """Rows y0..y1 (inclusive) of column x whose pixel is within `tol` of `hexcolor`."""
    _, _, bpp, rows = _decode(path)
    out = []
    for y in range(y0, y1 + 1):
        r = rows[y]
        if is_close((r[x * bpp], r[x * bpp + 1], r[x * bpp + 2]), hexcolor, tol):
            out.append(y)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("png")
    ap.add_argument("x", type=int)
    ap.add_argument("y", type=int)
    ap.add_argument("--expect")
    ap.add_argument("--tol", type=int, default=24)
    a = ap.parse_args(argv)
    rgb = pixel(Path(a.png), a.x, a.y)
    print(*rgb)
    return 0 if a.expect is None or is_close(rgb, a.expect, a.tol) else 1


if __name__ == "__main__":
    sys.exit(main())
