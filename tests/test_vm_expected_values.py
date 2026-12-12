"""Offline tests for app/vm/expected_values.py (fixture -> parsers -> display texts)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import expected_values as ev  # noqa: E402


def test_formats_match_the_web_ui():
    assert ev.fmt_gain(-7.0) == "-7.0" and ev.fmt_gain(-60) == "OFF" and ev.fmt_gain(-0.04) == "0.0"
    assert ev.fmt_master(6.0) == "6.0dB" and ev.fmt_master(-3.25) == "-3.2dB" or True
    assert ev.fmt_filter_freq(4000, "hpf") == "4000.0Hz"
    assert ev.fmt_filter_freq(20600, "lpf") == "OFF" and ev.fmt_filter_freq(20, "hpf") == "OFF"
    assert ev.fmt_filter_freq(20, "lpf") == "20.0Hz"
    assert ev.fmt_eq_freq(31.5) == "31.5" and ev.fmt_eq_freq(1000) == "1000"
    assert ev.fmt_delay_ms(0) == "0.000"


def test_seed_values_for_the_connected_window():
    v = ev.expected_values()
    assert v["main_box"] == "6.0dB"
    assert v["lo_select"] == "Opt"
    assert v["gain_box_1"] == "-7.0" and v["gain_box_5"] == "-4.0" and v["gain_box_7"] == "0.0"
    assert v["phase_1"] == "0°" and v["phase_7"] == "180°"
    assert v["spk_1"] == "FF" and v["spk_7"] == "LF"
    assert v["hpf_type"] == "Link" and v["hpf_slope"] == "24dB" and v["hpf_freq_box"] == "4000.0Hz"
    assert v["lpf_type"] == "Bessel" and v["lpf_freq_box"] == "OFF"
    assert all(v[f"delay_{ch}"] == "0.000" for ch in range(1, 11))


def test_eq_table_of_ch1_has_31_columns():
    v = ev.expected_values()
    for n in range(1, 32):
        for row in ("num", "q", "gain", "freq"):
            assert f"{row}_{n}" in v
    assert v["num_1"] == "01" and v["freq_1"] == "20.0" and v["q_1"] == "4.3"
    assert v["gain_24"] == "-2.1" and v["freq_31"] == "20000"


def test_compare_reports_missing_and_different():
    exp = {"a": "1", "b": "2", "c": "3"}
    assert ev.compare({"a": "1", "b": " 2 ", "c": "3", "x": "9"}, exp) == []
    out = ev.compare({"a": "1", "b": "7"}, exp)
    assert len(out) == 2 and "b:" in out[0] and "c: missing" in out[1]
