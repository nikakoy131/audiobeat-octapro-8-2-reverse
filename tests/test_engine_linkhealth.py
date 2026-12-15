"""Link health: RTT classes, levels with hysteresis, timeouts, heartbeat, loss, link log."""

import pytest

from octapro.engine.linkhealth import (
    BLOCK,
    OP,
    ClassStats,
    LinkHealth,
    LinkLog,
    class_of_request,
    level_for,
)
from octapro.protocol import packet as pk


def feed(h: LinkHealth, cls: str, ms: float, n: int = 1, t: float = 0.0) -> None:
    for _ in range(n):
        h.begin(t, cls)
        h.end(t + ms / 1000.0, ok=True)


# --- statistics -------------------------------------------------------------------------


def test_ewma_p95_max_over_64_samples():
    s = ClassStats()
    for i in range(1, 101):
        s.add(float(i))
    assert s.last_ms == 100
    assert s.max_ms == 100
    # window is the last 64: 37..100; nearest-rank p95 of 64 values = 61st = 97
    assert s.p95_ms == 97
    assert s.samples == 100
    e = 1.0
    for i in range(2, 101):
        e = 0.3 * i + 0.7 * e
    assert s.ewma_ms == pytest.approx(e)


def test_first_sample_seeds_the_ewma():
    s = ClassStats()
    s.add(250.0)
    assert s.ewma_ms == 250.0 and s.p95_ms == 250.0


@pytest.mark.parametrize(
    "cls,ms,want",
    [
        (OP, 599, "good"), (OP, 600, "slow"), (OP, 1999, "slow"), (OP, 2000, "very_slow"),
        (BLOCK, 1199, "good"), (BLOCK, 1200, "slow"), (BLOCK, 3999, "slow"),
        (BLOCK, 4000, "very_slow"),
    ],
)
def test_level_boundaries(cls, ms, want):
    assert level_for(cls, ms) == want


def test_request_classes():
    assert class_of_request(bytes(pk.build_read_channel(3))) == BLOCK
    assert class_of_request(bytes(pk.build_read_channel(0))) == BLOCK
    assert class_of_request(bytes(pk.build_keepalive())) == OP
    assert class_of_request(bytes(pk.build_mute(1, True))) == OP


# --- levels -----------------------------------------------------------------------------


def test_level_is_the_worse_class_and_rtt_follows_it():
    h = LinkHealth("ble")
    feed(h, OP, 300, 5)
    feed(h, BLOCK, 1500, 5)  # slow for the block class
    st = h.stats(10.0)
    assert st["level"] == "slow" and st["level_class"] == BLOCK
    assert st["rtt_ms"] == round(h.block.ewma_ms)
    feed(h, OP, 2500, 8)
    st = h.stats(10.0)
    assert st["level"] == "very_slow" and st["level_class"] == OP
    assert st["rtt_ms"] == round(h.op.ewma_ms)


def test_good_when_idle_and_for_usb():
    h = LinkHealth("usb")
    assert h.stats(0.0)["level"] == "good"
    feed(h, OP, 7, 20)
    feed(h, BLOCK, 7, 20)
    assert h.stats(1.0)["level"] == "good"


def test_hysteresis_falls_only_after_three_low_samples():
    h = LinkHealth("ble")
    feed(h, OP, 700, 12)  # EWMA ~700 -> slow
    assert h.level(0.0) == "slow"
    # EWMA must be below 0.8 x 600 = 480 for three consecutive samples to fall
    seq = []
    for _ in range(8):
        feed(h, OP, 100)
        seq.append((round(h.op.ewma_ms), h.level(0.0)))
    levels = [lv for _, lv in seq]
    first_good = levels.index("good")
    assert all(lv == "slow" for lv in levels[:first_good])
    ewmas = [e for e, _ in seq]
    # the three samples before the fall were all below 480
    assert all(e < 480 for e in ewmas[first_good - 2 : first_good + 1])
    assert ewmas[first_good - 3] >= 480


def test_single_spike_on_a_150ms_link_is_slow_not_very_slow_and_decays():
    h = LinkHealth("ble")
    feed(h, OP, 150, 20)
    feed(h, OP, 5000)
    assert h.level(0.0) == "slow"
    assert h.op.ewma_ms < 2000
    for _ in range(10):
        feed(h, OP, 150)
    assert h.level(0.0) == "good"


def test_rises_immediately():
    h = LinkHealth("ble")
    feed(h, OP, 100, 10)
    feed(h, OP, 20000, 1)
    assert h.level(0.0) in ("slow", "very_slow")
    feed(h, OP, 20000, 3)
    assert h.level(0.0) == "very_slow"


def test_stalled_after_max_5s_or_twice_ewma_and_cleared_by_a_reply():
    h = LinkHealth("ble")
    feed(h, OP, 150, 10)
    h.begin(100.0, OP)
    assert h.level(104.9) != "stalled"
    assert h.level(105.1) == "stalled"
    h.end(105.5, ok=True)
    assert h.level(105.6) != "stalled"
    # on a link that learned ~10 s the threshold is 2 x ewma = 20 s
    h2 = LinkHealth("ble")
    feed(h2, OP, 10000, 15)
    h2.begin(0.0, OP)
    assert h2.level(19.0) != "stalled"
    assert h2.level(21.0) == "stalled"


def test_stalled_stays_after_a_timeout_until_the_next_reply():
    h = LinkHealth("ble")
    feed(h, OP, 150, 10)
    h.begin(0.0, OP)
    h.end(8.0, ok=False)
    assert h.level(8.1) == "stalled"
    feed(h, OP, 200, 1, t=9.0)
    assert h.level(9.5) != "stalled"


# --- timeouts / heartbeat ------------------------------------------------------------------


@pytest.mark.parametrize(
    "p95,want",
    [(100, 8.0), (1750, 8.0), (2000, 9.0), (3000, 13.0), (4750, 20.0), (9000, 20.0)],
)
def test_timeout_clamp(p95, want):
    h = LinkHealth("ble")
    for _ in range(6):
        h.op.add(float(p95))
        h.block.add(float(p95))
    assert h.timeout_s(OP) == pytest.approx(want)
    assert h.timeout_s(BLOCK) == pytest.approx(want)


def test_timeout_is_20s_until_five_samples_and_per_class():
    h = LinkHealth("ble")
    assert h.timeout_s(OP) == 20.0
    for _ in range(4):
        h.op.add(100.0)
    assert h.timeout_s(OP) == 20.0
    h.op.add(100.0)
    assert h.timeout_s(OP) == 8.0
    assert h.timeout_s(BLOCK) == 20.0


def test_usb_has_no_adaptive_timeout_unless_simulated():
    assert LinkHealth("usb").timeout_s(OP) is None
    assert LinkHealth("hid").timeout_s(OP) is None
    assert LinkHealth("hid", simulated=True).timeout_s(OP) == 20.0
    assert LinkHealth("ble-sim").timeout_s(OP) == 20.0


def test_heartbeat_intervals():
    usb = LinkHealth("usb")
    assert usb.heartbeat_interval_s() == 0.45
    for _ in range(5):
        usb.op.add(500.0)
    assert usb.heartbeat_interval_s() == pytest.approx(1.0)
    for _ in range(50):
        usb.op.add(9000.0)
    assert usb.heartbeat_interval_s() == 10.0  # cap

    ble = LinkHealth("ble")
    assert ble.heartbeat_interval_s() == 3.0
    for _ in range(30):
        ble.block.add(400.0)
    assert ble.heartbeat_interval_s() == 3.0  # 3 x 0.4 = 1.2 < 3
    for _ in range(30):
        ble.block.add(2000.0)
    assert ble.heartbeat_interval_s() == pytest.approx(6.0, rel=0.01)
    for _ in range(60):
        ble.block.add(9000.0)
    assert ble.heartbeat_interval_s() == 15.0


# --- loss ----------------------------------------------------------------------------------


def test_ble_single_timeout_never_loses_the_link():
    h = LinkHealth("ble", now=0.0)
    h.begin(0.0, OP)
    h.end(8.0, ok=False)
    assert h.lost(100.0) is None


def test_ble_needs_two_failures_and_30s_without_a_valid_reply():
    h = LinkHealth("ble", now=0.0)
    for t in (10.0, 20.0):
        h.begin(t, OP)
        h.end(t + 8.0, ok=False)
    assert h.lost(29.0) is None  # < 30 s since the last valid reply (connect at 0)
    assert h.lost(31.0) == "no_reply"


def test_ble_a_success_resets_the_failure_streak():
    h = LinkHealth("ble", now=0.0)
    h.begin(10.0, OP)
    h.end(18.0, ok=False)
    feed(h, OP, 200, 1, t=19.0)
    h.begin(40.0, OP)
    h.end(48.0, ok=False)
    assert h.lost(60.0) is None  # only one failure since the last reply


def test_ble_slow_but_replying_link_is_never_lost():
    h = LinkHealth("ble", now=0.0)
    t = 0.0
    for _ in range(20):
        feed(h, OP, 10000, 1, t=t)
        t += 10.0
        assert h.lost(t) is None


def test_usb_three_timeouts_in_a_row_lose_the_link():
    h = LinkHealth("usb", now=0.0)
    for i in range(2):
        h.begin(i, OP)
        h.end(i + 0.5, ok=False)
        assert h.lost(i + 0.5) is None
    h.begin(2.0, OP)
    h.end(2.5, ok=False)
    assert h.lost(2.5) == "timeout"
    h2 = LinkHealth("usb", now=0.0)
    for i in range(2):
        h2.begin(i, OP)
        h2.end(i + 0.5, ok=False)
    feed(h2, OP, 7, 1, t=3.0)
    h2.begin(4.0, OP)
    h2.end(4.5, ok=False)
    assert h2.lost(5.0) is None


# --- stats shape ---------------------------------------------------------------------------


def test_stats_shape_matches_the_contract():
    h = LinkHealth("ble-sim")
    feed(h, OP, 150, 6)
    feed(h, BLOCK, 400, 6)
    h.begin(5.0, BLOCK)
    st = h.stats(5.5, queue_depth=3, stale_frames=2, mtu=23, reconnects=1)
    assert set(st) == {
        "transport", "level", "level_class", "rtt_ms", "op", "block", "in_flight_ms",
        "queue_depth", "timeout_ms", "heartbeat_interval_ms", "timeouts_total",
        "stale_frames", "reconnects", "mtu", "mtu_low", "simulated",
    }
    assert set(st["op"]) == {"last_ms", "ewma_ms", "p95_ms", "max_ms", "samples"}
    assert st["in_flight_ms"] == 500 and st["queue_depth"] == 3
    assert st["mtu_low"] is True and st["simulated"] is True
    assert st["timeout_ms"] == 8000 and st["heartbeat_interval_ms"] == 3000
    assert LinkHealth("usb").stats(0.0)["op"]["last_ms"] is None


def test_timeouts_total_counts():
    h = LinkHealth("ble")
    h.begin(0.0, OP)
    h.end(1.0, ok=False)
    assert h.stats(1.0)["timeouts_total"] == 1


# --- link log ------------------------------------------------------------------------------


def test_link_log_keeps_300_lines_newest_last():
    log = LinkLog(clock=lambda: 0.0)
    for i in range(350):
        log.add(f"line {i}")
    lines = log.lines()
    assert len(lines) == 300
    assert lines[-1].endswith("line 349") and lines[0].endswith("line 50")
    assert len(log.lines(5)) == 5 and log.lines(5)[-1].endswith("line 349")


def test_link_log_shortens_addresses():
    log = LinkLog(clock=lambda: 0.0)
    log.add("connect 00:00:5E:00:53:01 ok")
    log.add("connect 6F1B2C3D-0000-1111-2222-ABCDEF012345 ok")
    text = "\n".join(log.lines())
    assert "00:00:5E:00:53:01" not in text and "53:01" in text
    assert "6F1B2C3D-0000-1111-2222-ABCDEF012345" not in text and "2345" in text


def test_link_log_timestamps():
    log = LinkLog(clock=lambda: 3661.5)
    log.add("x")
    assert log.lines()[0].startswith("01:01:01.500 ")


# --- connection events (FR-029) --------------------------------------------------------------


class TestConnectionEvents:
    def make(self):
        from octapro.engine.linkhealth import ConnectionEvents

        lines: list[str] = []
        return ConnectionEvents(lines.append), lines

    def test_first_connect_is_not_a_reconnect(self):
        ev, _ = self.make()
        ev.connected(0.0)
        s = ev.snapshot(5.0)
        assert s["disconnects"] == 0 and s["reconnects"] == 0
        assert s["uptime_s"] == 5.0 and s["last"] is None
        assert s["avg_reconnect_s"] is None and s["longest_outage_s"] is None

    @pytest.mark.parametrize(
        ("reason", "cause"),
        [("lost", "os_disconnect"), ("timeout", "failure_count"),
         ("no_reply", "silence_watchdog"), ("requested", "user")],
    )
    def test_reason_to_cause(self, reason, cause):
        ev, _ = self.make()
        ev.connected(0.0)
        ev.disconnected(10.0, reason, 123.4)
        assert ev.snapshot(10.0)["last"]["cause"] == cause

    def test_outage_cycle_counters(self):
        ev, lines = self.make()
        ev.connected(0.0)
        ev.disconnected(30.0, "lost", 412.0)
        assert ev.snapshot(31.0)["uptime_s"] is None
        ev.connected(32.0)  # 2 s outage
        ev.disconnected(62.0, "no_reply", None)
        ev.connected(68.0)  # 6 s outage
        s = ev.snapshot(70.0)
        assert s["disconnects"] == 2 and s["reconnects"] == 2
        assert s["avg_reconnect_s"] == 4.0 and s["longest_outage_s"] == 6.0
        assert s["uptime_s"] == 2.0
        assert s["last"] == {"cause": "silence_watchdog", "uptime_s": 30.0, "rtt_ms": None,
                             "reconnect_s": 6.0}
        text = "\n".join(lines)
        assert "link down cause=os_disconnect uptime=30.0s last_rtt=412ms" in text
        assert "link up after 2.0s" in text and "link up after 6.0s" in text

    def test_user_disconnect_is_logged_but_not_counted(self):
        ev, lines = self.make()
        ev.connected(0.0)
        ev.disconnected(10.0, "requested", 50.0)
        ev.connected(500.0)
        s = ev.snapshot(500.0)
        assert s["disconnects"] == 0 and s["reconnects"] == 0
        assert s["longest_outage_s"] is None
        assert any("cause=user" in x for x in lines)

    def test_open_outage_counts_in_longest(self):
        ev, _ = self.make()
        ev.connected(0.0)
        ev.disconnected(10.0, "lost", 1.0)
        s = ev.snapshot(25.0)
        assert s["disconnects"] == 1 and s["reconnects"] == 0
        assert s["longest_outage_s"] == 15.0

    def test_repeated_disconnected_without_connect_counts_once(self):
        ev, _ = self.make()
        ev.connected(0.0)
        ev.disconnected(10.0, "lost", 1.0)
        ev.disconnected(11.0, "lost", 1.0)
        assert ev.snapshot(12.0)["disconnects"] == 1

    def test_summary_lines(self):
        ev, _ = self.make()
        ev.connected(0.0)
        ev.disconnected(10.0, "lost", 1.0)
        ev.connected(12.0)
        out = ev.summary_lines(12.0)
        assert out[0].startswith("connection summary:")
        assert any("disconnects 1" in x and "reconnects 1" in x for x in out)
        assert any("avg reconnect 2.0 s" in x and "longest outage 2.0 s" in x for x in out)


def test_link_log_file_sink_gets_every_line_with_short_addresses(tmp_path):
    f = tmp_path / "link.log"
    log = LinkLog(clock=lambda: 0.0)
    log.set_sink(f)
    log.add("connect 00:00:5E:00:53:01")
    log.add("> e0a2")
    text = f.read_text().splitlines()
    assert len(text) == 2 and "53:01" in text[0] and "00:00:5E:00:53:01" not in text[0]
    assert text[1].endswith("> e0a2")
