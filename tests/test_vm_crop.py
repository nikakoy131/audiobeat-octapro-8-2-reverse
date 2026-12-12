"""Offline tests for app/vm/crop.py (stdlib PNG round trip, crop rectangle, zoom)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import crop  # noqa: E402
import pixel  # noqa: E402


def make(tmp_path: Path, w: int = 6, h: int = 5) -> Path:
    rows = [[(x * 10, y * 20, 7) for x in range(w)] for y in range(h)]
    p = tmp_path / "src.png"
    crop.write_png(p, rows)
    return p


def test_png_round_trip(tmp_path: Path):
    p = make(tmp_path)
    assert pixel.pixel(p, 3, 2) == (30, 40, 7)
    assert crop.read_rows(p)[4][5] == (50, 80, 7)


def test_crop_rectangle(tmp_path: Path):
    rows = crop.read_rows(make(tmp_path))
    out = crop.crop_rows(rows, 1, 2, 3, 2)
    assert len(out) == 2 and len(out[0]) == 3
    assert out[0][0] == (10, 40, 7) and out[1][2] == (30, 60, 7)


def test_crop_clamps_to_image(tmp_path: Path):
    rows = crop.read_rows(make(tmp_path))
    out = crop.crop_rows(rows, 4, 3, 10, 10)
    assert len(out) == 2 and len(out[0]) == 2


def test_crop_outside_is_error(tmp_path: Path):
    rows = crop.read_rows(make(tmp_path))
    with pytest.raises(ValueError):
        crop.crop_rows(rows, 50, 50, 3, 3)


def test_zoom_nearest_neighbour(tmp_path: Path):
    rows = crop.read_rows(make(tmp_path, 2, 2))
    z = crop.zoom_rows(rows, 3)
    assert len(z) == 6 and len(z[0]) == 6
    assert z[0][0] == z[2][2] == rows[0][0]
    assert z[3][3] == rows[1][1]


def test_output_only_under_out_dir(tmp_path: Path):
    with pytest.raises(ValueError):
        crop.check_out_path(ROOT / "docs" / "x.png")
    assert crop.check_out_path(ROOT / "app" / "vm" / "out" / "measure" / "x.png")
