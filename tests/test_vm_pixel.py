"""Offline tests for app/vm/pixel.py (PNG pixel sampling with the stdlib only)."""

import struct
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import pixel  # noqa: E402


def _png(path: Path, rows, color_type=2, filt=0):
    """rows: list of rows of (r,g,b[,a]) tuples; filter type applied is `filt` (0 or 1)."""
    ch = 3 if color_type == 2 else 4
    raw = b""
    for row in rows:
        line = bytes(v for px in row for v in px)
        if filt == 1:
            line = bytes((line[i] - (line[i - ch] if i >= ch else 0)) & 0xFF
                         for i in range(len(line)))
        raw += bytes([filt]) + line

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d))

    w, h = len(rows[0]), len(rows)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_pixel_values(tmp_path):
    f = tmp_path / "a.png"
    _png(f, [[(255, 0, 0), (0, 255, 0)], [(0, 0, 255), (10, 20, 30)]])
    assert pixel.pixel(f, 0, 0) == (255, 0, 0)
    assert pixel.pixel(f, 1, 0) == (0, 255, 0)
    assert pixel.pixel(f, 0, 1) == (0, 0, 255)
    assert pixel.pixel(f, 1, 1) == (10, 20, 30)


def test_sub_filter_and_rgba(tmp_path):
    f = tmp_path / "b.png"
    _png(f, [[(1, 2, 3), (100, 110, 120), (5, 6, 7)]], filt=1)
    assert pixel.pixel(f, 1, 0) == (100, 110, 120)
    assert pixel.pixel(f, 2, 0) == (5, 6, 7)
    g = tmp_path / "c.png"
    _png(g, [[(9, 8, 7, 255)]], color_type=6)
    assert pixel.pixel(g, 0, 0) == (9, 8, 7)


def test_out_of_range(tmp_path):
    f = tmp_path / "a.png"
    _png(f, [[(1, 2, 3)]])
    with pytest.raises(IndexError):
        pixel.pixel(f, 5, 0)


def test_is_close():
    assert pixel.is_close((47, 191, 74), "#2fbf4a", 4)
    assert pixel.is_close((50, 190, 70), "#2fbf4a", 8)
    assert not pixel.is_close((208, 58, 47), "#2fbf4a", 30)
