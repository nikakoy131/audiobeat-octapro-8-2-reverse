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
    assert px_per_decade == pytest.approx(272, rel=0.02)
    assert geom.freq_to_x(20) - PLOT["x0"] == pytest.approx(75, abs=4)
    assert PLOT["x0"] + PLOT["w"] - geom.freq_to_x(20000) == pytest.approx(42, abs=4)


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


def test_element_centres_and_repeated_ids():
    el = LAYOUT["elements"]
    r = el["connect"]
    assert geom.element("connect") == (r["x"] + r["w"] // 2, r["y"] + r["h"] // 2)
    # n = 1 and n = 10 are stored; the others follow the pitch
    assert geom.element("ch_btn_1")[0] + 88 * 2 == geom.element("ch_btn_3")[0]
    assert geom.element("ch_btn_10")[0] == geom.element("ch_btn_3")[0] + 88 * 7
    assert geom.element("num_12")[0] - geom.element("num_1")[0] == 11 * 31
    assert geom.element("ch_list_4")[1] - geom.element("ch_list_1")[1] == 3 * 16
    with pytest.raises(ValueError):
        geom.element("nope")
    with pytest.raises(ValueError):
        geom.element("ch_btn_11")


def test_fader_points():
    s = LAYOUT["scales"]["fader"]
    assert geom.fader(2, 0) == (s["x_center0"] + 88, s["y_top"])
    assert geom.fader(2, -60) == (s["x_center0"] + 88, s["y_bottom"])
    assert geom.fader(2, -30)[1] == round((s["y_top"] + s["y_bottom"]) / 2)
    m = LAYOUT["scales"]["main_fader"]
    assert geom.fader(0, 6) == (m["x_center"], m["y_top"])
    assert geom.fader(0, -99)[1] == m["y_bottom"]
    with pytest.raises(ValueError):
        geom.fader(11, 0)


def test_slider_and_xslider_and_cell_and_marker():
    s = LAYOUT["scales"]["eq_slider"]
    assert geom.slider(1, 12) == (s["x_center0"], s["y_top"])
    assert geom.slider(8, -12) == (s["x_center0"] + 7 * 31, s["y_bottom"])
    assert geom.slider(8, 0)[1] == round((s["y_top"] + s["y_bottom"]) / 2)
    x = LAYOUT["scales"]["xover_slider"]
    assert geom.xslider("hpf", 20)[0] == x["hpf"]["x0"]
    assert geom.xslider("lpf", 20600) == (x["lpf"]["x1"], x["lpf"]["y"])
    mid = geom.xslider("hpf", math.sqrt(20 * 20600))[0]
    assert mid == pytest.approx((x["hpf"]["x0"] + x["hpf"]["x1"]) / 2, abs=1)
    assert geom.cell("gain", 5) == geom.element("gain_5")
    mk = LAYOUT["car"]["markers"][3]
    assert geom.marker(mk["k"])[0] == mk["marker"]["x"] + mk["marker"]["w"] // 2
    assert geom.marker(mk["k"], value=True)[0] == mk["value"]["x"] + mk["value"]["w"] // 2
    with pytest.raises(ValueError):
        geom.marker(11)


def test_cli_prints_point(capsys):
    assert geom.main(["point", "--freq", "1000", "--gain", "0"]) == 0
    x, y = map(int, capsys.readouterr().out.split())
    assert (x, y) == tuple(round(v) for v in geom.point(1000, 0))


def test_bottom_and_arrow_commands():
    import geom

    x, y = geom.bottom("spk_5")
    r = geom.element_rect("spk_5")
    assert (x, y) == (r["x"] + r["w"] // 2, r["y"] + r["h"])
    cx, cy = geom.point(250, 3)
    lx, ly = geom.arrow(250, 3, 1.0, "left")
    rx, ry = geom.arrow(250, 3, 1.0, "right")
    assert ly == ry == cy
    assert cx - lx > 12 and rx - cx > 12
    lx2, _ = geom.arrow(250, 3, 20.0, "left")  # very narrow band: clamped to 12 px
    assert cx - lx2 == 12


def _mid(r):
    return r["x"] + r["w"] // 2, r["y"] + r["h"] // 2


def test_dialog_ids_resolve_to_layout_rects():
    els = LAYOUT["elements"]
    for eid in ("dlg_sensitivity", "dlg_save_close", "ps_m3", "rt_rst"):
        assert geom.element(eid) == _mid(els[eid])


def test_rtcell_centres_follow_pitch():
    els = LAYOUT["elements"]
    assert geom.rtcell(1, 1) == _mid(els["rt_cell_1_1"])
    assert geom.rtcell(10, 14) == _mid(els["rt_cell_10_14"])
    x, y = geom.rtcell(4, 6)
    rep = LAYOUT["repeat"]
    x1, y1 = geom.rtcell(1, 1)
    assert (x - x1, y - y1) == (5 * rep["rt_col_pitch"], 3 * rep["rt_row_pitch"])


@pytest.mark.parametrize("ch,col", [(0, 1), (11, 1), (1, 0), (1, 15)])
def test_rtcell_range(ch, col):
    with pytest.raises(ValueError):
        geom.rtcell(ch, col)


def test_psbtn_slots():
    els = LAYOUT["elements"]
    assert geom.psbtn(1) == _mid(els["ps_m1"])
    assert geom.psbtn(6) == _mid(els["ps_m6"])
    with pytest.raises(ValueError):
        geom.psbtn(7)


def test_cli_rtcell_psbtn(capsys):
    assert geom.main(["rtcell", "--ch", "1", "--col", "1"]) == 0
    assert capsys.readouterr().out.split() == [str(v) for v in geom.rtcell(1, 1)]
    assert geom.main(["psbtn", "--slot", "2"]) == 0
    assert geom.main(["psbtn", "--slot", "9"]) == 2
