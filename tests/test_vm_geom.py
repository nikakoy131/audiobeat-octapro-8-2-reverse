"""Offline tests for app/vm/geom.py (pixel coordinates from app/shared/layout.json)."""

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import geom  # noqa: E402

LAYOUT = json.loads((ROOT / "app" / "shared" / "layout.json").read_text())
PLOT = LAYOUT["plot"]


AXIS = LAYOUT["axis"]


def test_axis_matches_original_proportions():
    # the original shows ~10.6 Hz .. ~28.5 kHz; 20 Hz sits inside the left edge, 20 kHz inside
    # the right edge, about 290 px per decade at the prototype scale
    px_per_decade = PLOT["w"] / math.log10(AXIS["freq_max_hz"] / AXIS["freq_min_hz"])
    assert px_per_decade == pytest.approx(290, rel=0.02)
    assert geom.freq_to_x(20) - PLOT["x0"] == pytest.approx(80, abs=4)
    assert PLOT["x0"] + PLOT["w"] - geom.freq_to_x(20000) == pytest.approx(45, abs=4)


def test_freq_axis_ends_and_decades():
    x20, x200 = geom.freq_to_x(20), geom.freq_to_x(200)
    assert x200 - x20 == pytest.approx(PLOT["w"] / math.log10(AXIS["freq_max_hz"]
                                       / AXIS["freq_min_hz"]), rel=1e-6)
    assert geom.freq_to_x(1000) == pytest.approx(x20 + 1.69897 * (x200 - x20), abs=0.5)


def test_freq_clamps_to_parameter_range():
    assert geom.freq_to_x(20600) == geom.freq_to_x(99999)
    assert geom.freq_to_x(5) == geom.freq_to_x(20)


def test_gain_rows():
    assert geom.gain_to_y(12) == pytest.approx(PLOT["y0"])
    assert geom.gain_to_y(0) == pytest.approx(PLOT["y0"] + PLOT["h"] / 2)
    assert geom.gain_to_y(-12) == pytest.approx(PLOT["y0"] + PLOT["h"])


@pytest.mark.parametrize("freq", [20, 63, 400, 1000, 4321, 16000, 20000])
@pytest.mark.parametrize("gain", [-12, -4.5, 0, 3.3, 12])
def test_inverse_roundtrip(freq, gain):
    x, y = geom.point(freq, gain)
    f2, g2 = geom.inverse(x, y)
    assert f2 == pytest.approx(freq, rel=0.005)
    assert g2 == pytest.approx(gain, abs=0.05)


def test_channel_button_centres():
    b = LAYOUT["channel_buttons"]
    x1, y1 = geom.channel(1)
    assert (x1, y1) == (b["x0"] + b["w"] // 2, b["y"] + b["h"] // 2)
    x10, _ = geom.channel(10)
    assert x10 == b["x0"] + 9 * (b["w"] + b["gap"]) + b["w"] // 2
    with pytest.raises(ValueError):
        geom.channel(0)
    with pytest.raises(ValueError):
        geom.channel(11)


def test_badge_centre():
    r = LAYOUT["regions"]["badge"]
    assert geom.badge() == (r["x"] + r["w"] // 2, r["y"] + r["h"] // 2)


def test_band_selector_and_fields():
    ro = LAYOUT["readout_fields"]
    px, py = geom.band_prev()
    nx, ny = geom.band_next()
    assert px == ro["band_prev"]["x"] + ro["band_prev"]["w"] // 2
    assert nx == ro["band_next"]["x"] + ro["band_next"]["w"] // 2
    assert py == ny
    assert geom.field("freq")[0] == ro["freq_field"]["x"] + ro["freq_field"]["w"] // 2
    assert geom.field("band")[0] == ro["band_field"]["x"] + ro["band_field"]["w"] // 2
    with pytest.raises(ValueError):
        geom.field("nope")


def test_cli_prints_point(capsys):
    assert geom.main(["point", "--freq", "1000", "--gain", "0"]) == 0
    x, y = map(int, capsys.readouterr().out.split())
    assert (x, y) == tuple(round(v) for v in geom.point(1000, 0))
