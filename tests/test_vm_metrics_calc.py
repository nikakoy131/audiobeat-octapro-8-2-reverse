"""app/vm/metrics_calc.py: numbers from a prototype's metric lines and the shim log."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import metrics_calc as mc  # noqa: E402


def test_start_to_ready_is_ready_minus_launch():
    lines = [{"t_ms": 1_000_500, "event": "ready"}]
    assert mc.start_to_ready_ms(1_000_000, lines) == 500


def test_start_to_ready_none_without_ready_line():
    assert mc.start_to_ready_ms(1, [{"t_ms": 5, "event": "frames", "count": 3}]) is None


def test_fps_is_total_frames_over_total_window():
    lines = [
        {"t_ms": 1, "event": "frames", "count": 60, "window_ms": 1000},
        {"t_ms": 2, "event": "frames", "count": 30, "window_ms": 1000},
        {"t_ms": 3, "event": "ready"},
    ]
    assert mc.fps(lines) == 45.0
    assert mc.fps([]) is None


def test_release_to_packet_uses_the_last_packet_near_the_release():
    # release at 12:00:00.100 local; packets at .090 (before), .130, .500
    day = 12 * 3600 * 1000
    releases = [day + 100]
    packets = [day + 90, day + 130, day + 500]
    assert mc.release_to_packet_ms(releases, packets) == [30]


def test_release_to_packet_is_zero_when_the_final_value_was_already_sent():
    # last drag packet 20 ms before the release; the next drag's first packet (400 ms later)
    # must not be taken for the flush
    assert mc.release_to_packet_ms([1000], [800, 980, 1400]) == [0]


def test_release_with_no_following_packet_is_dropped():
    assert mc.release_to_packet_ms([1000], [500]) == []


def test_median():
    assert mc.median([3, 1, 2]) == 2
    assert mc.median([1, 2, 3, 4]) == 2.5


def test_epoch_to_ms_of_day_applies_the_utc_offset():
    ts = 1_796_904_000_250  # 2026-12-10 12:00:00.250 UTC
    assert mc.epoch_to_ms_of_day(ts, utc_offset_s=0) == 12 * 3600 * 1000 + 250
    assert mc.epoch_to_ms_of_day(ts, utc_offset_s=3600) == 13 * 3600 * 1000 + 250


def test_input_to_display_is_the_wait_for_the_first_display_after_each_input():
    # inputs at 100/400/900 ms, displays at 120/150/430/1500 ms
    d = mc.input_to_display_ms([100, 400, 900], [120, 150, 430, 1500])
    assert d == [20, 30, 600]
    assert mc.input_to_display_ms([100], []) == []
    assert mc.input_to_display_ms([], [1]) == []


def test_input_to_display_ignores_inputs_after_the_last_display():
    assert mc.input_to_display_ms([10, 5000], [20]) == [10]
