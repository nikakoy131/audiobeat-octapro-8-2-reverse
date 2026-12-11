#!/usr/bin/env python3
"""Zoomed crops of a PNG for measuring the reference (stdlib only).

CLI: crop.py <png> x y w h [--scale N] --out <png>
Output files may only be written under app/vm/out/ (git-ignored, local-only).
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pixel  # noqa: E402

OUT_ROOT = Path(__file__).resolve().parent / "out"
Rows = list[list[tuple[int, int, int]]]


def read_rows(path: Path) -> Rows:
    w, h, bpp, raw = pixel._decode(Path(path))
    return [[(r[x * bpp], r[x * bpp + 1], r[x * bpp + 2]) for x in range(w)] for r in raw]


def write_png(path: Path, rows: Rows) -> None:
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + bytes(c for px in row for c in px) for row in rows)

    def chunk(typ: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(typ + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", crc)

    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    Path(path).write_bytes(data)


def crop_rows(rows: Rows, x: int, y: int, w: int, h: int) -> Rows:
    ih, iw = len(rows), len(rows[0])
    x1, y1 = min(x + w, iw), min(y + h, ih)
    if x < 0 or y < 0 or x >= x1 or y >= y1:
        raise ValueError(f"crop ({x},{y},{w},{h}) outside {iw}x{ih}")
    return [row[x:x1] for row in rows[y:y1]]


def zoom_rows(rows: Rows, scale: int) -> Rows:
    out: Rows = []
    for row in rows:
        wide = [px for px in row for _ in range(scale)]
        out.extend([list(wide) for _ in range(scale)])
    return out


def check_out_path(path: Path) -> Path:
    p = Path(path).resolve()
    if OUT_ROOT.resolve() not in p.parents:
        raise ValueError(f"output must be under {OUT_ROOT} (git-ignored), got {p}")
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("png")
    ap.add_argument("x", type=int)
    ap.add_argument("y", type=int)
    ap.add_argument("w", type=int)
    ap.add_argument("h", type=int)
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = check_out_path(Path(a.out))
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = crop_rows(read_rows(Path(a.png)), a.x, a.y, a.w, a.h)
    if a.scale > 1:
        rows = zoom_rows(rows, a.scale)
    write_png(out, rows)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
