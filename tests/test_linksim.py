"""Link simulator: clocks, LinkProfile, LatencyTransport, BleSimTransport (all virtual time)."""

import threading

import pytest

from octapro.errors import LinkLost, ParseError, TransportTimeout
from octapro.protocol import packet as pk
from octapro.protocol.channel import parse_channel_block
from octapro.protocol.packet import InPacket
from octapro.transport.ble_frame import channel_trailer_ok, expected_len
from octapro.transport.fake import FakeTransport
from octapro.transport.linksim import (
    SIM_SCAN,
    BleSimTransport,
    LatencyTransport,
    LinkProfile,
    RealClock,
    VirtualClock,
)

READ1 = bytes(pk.build_read_channel(1))
READ0 = bytes(pk.build_read_channel(0))


# --- clocks ---------------------------------------------------------------------------


def test_virtual_clock_advances_without_sleeping():
    c = VirtualClock()
    assert c.now() == 0.0
    c.sleep(2.5)
    c.sleep(0.5)
    assert c.now() == 3.0
    c.advance(1.0)
    assert c.now() == 4.0


def test_virtual_clock_is_thread_safe():
    c = VirtualClock()

    def work() -> None:
        for _ in range(1000):
            c.sleep(0.001)

    ts = [threading.Thread(target=work) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert abs(c.now() - 4.0) < 1e-6


def test_real_clock_is_monotonic():
    c = RealClock()
    a = c.now()
    assert c.now() >= a


# --- profile --------------------------------------------------------------------------


class TestLinkProfile:
    def test_defaults(self):
        p = LinkProfile.parse("")
        assert p.latency_ms == 0 and p.drop == 0 and p.mtu == 185 and p.seed == 0
        assert str(p) == ""

    def test_all_fields(self):
        text = (
            "latency_ms=3000,jitter_ms=500,drop=0.05,late=1,dup=0.1,drop_chunk=0.02,echo=1,"
            "gap_stall=1,slow_ack_ms=250,mtu=23,stall_at=12,stall_ms=4000,disconnect_at=90,seed=7"
        )
        p = LinkProfile.parse(text)
        assert p.latency_ms == 3000 and p.jitter_ms == 500 and p.drop == 0.05
        assert p.late and p.echo and p.gap_stall
        assert p.dup == 0.1 and p.drop_chunk == 0.02 and p.slow_ack_ms == 250
        assert p.mtu == 23 and p.stall_at == 12 and p.stall_ms == 4000
        assert p.disconnect_at == 90 and p.seed == 7

    def test_str_round_trip(self):
        for text in (
            "latency_ms=400,jitter_ms=120,drop=0.05,seed=3",
            "echo=1,gap_stall=1,mtu=247",
            "stall_at=5,stall_ms=2500,disconnect_at=60.5,seed=9",
            "",
        ):
            p = LinkProfile.parse(text)
            assert LinkProfile.parse(str(p)) == p

    def test_whitespace_and_booleans(self):
        p = LinkProfile.parse(" latency_ms = 100 , echo = true ")
        assert p.latency_ms == 100 and p.echo

    @pytest.mark.parametrize(
        "bad",
        [
            "bogus=1", "latency_ms", "latency_ms=abc", "drop=1.5", "mtu=10", "latency_ms=-1",
            "seed=x",
        ],
    )
    def test_errors(self, bad):
        with pytest.raises(ValueError):
            LinkProfile.parse(bad)


# --- LatencyTransport -------------------------------------------------------------------


def make_latency(profile: str, clock: VirtualClock | None = None, timeout: float = 5.0):
    clock = clock or VirtualClock()
    inner = FakeTransport()
    inner.open()
    t = LatencyTransport(inner, LinkProfile.parse(profile), clock, timeout_s=timeout)
    return t, inner, clock


def pad(b: bytes) -> bytes:
    return b.ljust(256, b"\x00")


class TestLatencyTransport:
    def test_latency_advances_virtual_time_only(self):
        t, inner, clock = make_latency("latency_ms=400")
        t0 = clock.now()
        resp = t.transact(READ1)
        assert abs((clock.now() - t0) - 0.4) < 1e-9
        assert resp == inner.state.serve(READ1)

    def test_same_seed_same_timings(self):
        def run(seed: int) -> list[float]:
            t, _, clock = make_latency(f"latency_ms=1000,jitter_ms=300,seed={seed}")
            out = []
            for _ in range(20):
                a = clock.now()
                t.transact(READ1)
                out.append(clock.now() - a)
            return out

        assert run(5) == run(5)
        assert run(5) != run(6)
        assert all(0.7 <= x <= 1.3 for x in run(5))

    def test_drop_raises_timeout_after_the_timeout_and_inner_saw_the_packet(self):
        t, inner, clock = make_latency("latency_ms=100,drop=1.0,seed=1", timeout=8.0)
        sent_before = len(inner.sent)
        with pytest.raises(TransportTimeout):
            t.transact(pad(READ1))
        assert abs(clock.now() - 8.0) < 1e-9
        assert len(inner.sent) == sent_before + 1
        assert t.stats["dropped"] == 1

    def test_timeout_provider_is_used(self):
        t, _, clock = make_latency("drop=1.0")
        t.timeout_provider = lambda pkt: 12.0
        with pytest.raises(TransportTimeout):
            t.transact(pad(READ1))
        assert abs(clock.now() - 12.0) < 1e-9

    def test_dropped_write_still_applies(self):
        t, inner, _ = make_latency("drop=1.0")
        with pytest.raises(TransportTimeout):
            t.transact(bytes(pk.build_mute(2, True)))
        resp = inner.state.serve(bytes(pk.build_read_channel(2)))
        assert resp is not None and parse_channel_block(resp[8:], 2).muted

    def test_late_reply_is_delivered_next_transaction_and_discarded_as_stale(self):
        t, _, _ = make_latency("drop=1.0,late=1,seed=2")
        with pytest.raises(TransportTimeout):
            t.transact(pad(READ1))
        # next request is for another channel; the late CH1 reply is stale, not returned
        t._profile = LinkProfile.parse("late=1")  # no more drops
        resp = t.transact(pad(bytes(pk.build_read_channel(2))))
        assert InPacket(resp).addr == 0x02B0
        assert t.stale_frames == 1 and t.stats["late_delivered"] == 1

    def test_stall_window_delays_the_reply(self):
        t, _, clock = make_latency("stall_at=10,stall_ms=3000")
        clock.advance(10.5)
        t0 = clock.now()
        t.transact(pad(READ1))
        assert abs((clock.now() - t0) - 2.5) < 1e-9
        assert t.stats["stalls"] == 1

    def test_disconnect_at_raises_lost_and_calls_on_lost(self):
        t, _, clock = make_latency("disconnect_at=20")
        lost: list[str] = []
        t.on_lost = lost.append
        t.transact(pad(READ1))
        clock.advance(20.0)
        with pytest.raises(LinkLost):
            t.transact(pad(READ1))
        assert lost == ["lost"]
        with pytest.raises(LinkLost):
            t.transact(pad(READ1))
        assert lost == ["lost"]  # reported once

    def test_passthrough_attributes(self):
        t, inner, _ = make_latency("latency_ms=1")
        assert t.sent is inner.sent
        assert t.simulated is True


# --- BleSimTransport --------------------------------------------------------------------


def make_sim(profile: str = "", clock: VirtualClock | None = None, pacing: bool = True):
    clock = clock or VirtualClock()
    sim = BleSimTransport(LinkProfile.parse(profile), clock, pacing=pacing)
    sim.open()
    return sim, clock


class TestBleSim:
    def test_scan_list_is_fixed_and_in_documentation_range(self):
        scan = BleSimTransport.scan()
        assert scan == SIM_SCAN
        assert [d["address"] for d in scan] == [
            "00:00:5E:00:53:01",
            "00:00:5E:00:53:02",
            "00:00:5E:00:53:10",
        ]
        assert [d["is_octapro"] for d in scan] == [True, True, False]

    @pytest.mark.parametrize("mtu", [23, 185, 247])
    def test_read_equals_fake_after_normalisation(self, mtu):
        sim, _ = make_sim(f"mtu={mtu}")
        fake = FakeTransport()
        fake.open()
        for ch in range(11):
            pkt = pad(bytes(pk.build_read_channel(ch)))
            got = sim.transact(pkt)
            want = fake.transact(pkt)
            n = expected_len(got[2:]) or 0
            assert got[2 : 2 + n] == want[2 : 2 + n]
            if ch:
                assert channel_trailer_ok(got[2:])

    def test_write_returns_synthetic_ack_and_applies(self):
        sim, _ = make_sim()
        resp = sim.transact(pad(bytes(pk.build_mute(3, True))))
        assert resp[2:4] == b"\xee\xbb"
        blk = sim.transact(pad(bytes(pk.build_read_channel(3))))
        assert parse_channel_block(InPacket(blk).data, 3).muted

    def test_write_completes_on_acknowledgement_without_a_frame(self):
        sim, clock = make_sim("slow_ack_ms=250")
        t0 = clock.now()
        sim.transact(pad(bytes(pk.build_write_master_volume(-10.0))))
        assert clock.now() - t0 < 1.0  # far below any 8 s reply wait

    def test_echo_fault_is_tolerated_and_counted_stale_on_the_next_read(self):
        sim, _ = make_sim("echo=1")
        before = sim.faults["echo"]  # session open at connect is echoed too
        sim.transact(pad(bytes(pk.build_mute(3, True))))
        resp = sim.transact(pad(bytes(pk.build_read_channel(3))))
        assert InPacket(resp).addr == 0x03B0
        assert sim.faults["echo"] == before + 1
        assert sim.stale_frames >= 1

    def test_dup_fault_is_observable_and_recovered_by_retry(self):
        sim, _ = make_sim("dup=0.03,seed=4")
        ok = failed = 0
        for _ in range(30):
            try:
                resp = sim.transact(pad(READ1))
            except ParseError:  # duplicated again on the retry: surfaced, never decoded
                failed += 1
                continue
            assert channel_trailer_ok(resp[2:])
            ok += 1
        assert sim.faults["dup"] > 0 and sim.retries > 0
        assert ok > failed

    def test_drop_chunk_times_out(self):
        sim, clock = make_sim("drop_chunk=1.0")
        sim.timeout_provider = lambda pkt: 8.0
        t0 = clock.now()
        with pytest.raises(TransportTimeout):
            sim.transact(pad(READ1))
        assert abs((clock.now() - t0) - 8.0) < 0.5
        assert sim.faults["drop_chunk"] >= 1

    def test_persistent_corruption_raises_parse_error(self):
        sim, _ = make_sim("dup=1.0,seed=1")
        with pytest.raises((ParseError, TransportTimeout)):
            sim.transact(pad(READ1))

    def test_gap_stall_fires_without_pacing_and_not_with_pacing(self):
        control, _ = make_sim("gap_stall=1", pacing=False)
        control.timeout_provider = lambda pkt: 8.0
        control.transact(pad(READ0))  # first op: no previous operation
        with pytest.raises(TransportTimeout):
            control.transact(pad(READ1))  # started < 80 ms after the previous one
        assert control.faults["gap_stall"] == 1

        paced, clock = make_sim("gap_stall=1", pacing=True)
        for _ in range(5):
            paced.transact(pad(READ0))
            paced.transact(pad(READ1))
        assert paced.faults["gap_stall"] == 0
        assert paced.min_gap_s >= 0.08 - 1e-9

    def test_pacing_enforces_80ms_between_operations(self):
        sim, clock = make_sim()
        starts = []
        orig = sim._exchange

        def spy(pkt):
            starts.append(clock.now())
            return orig(pkt)

        sim._exchange = spy  # type: ignore[method-assign]
        for _ in range(4):
            sim.transact(pad(bytes(pk.build_mute(1, True))))
        ends_gap = [b - a for a, b in zip(starts, starts[1:], strict=False)]
        assert all(g >= 0.08 - 1e-9 for g in ends_gap)

    def test_every_write_guard_still_applies_over_ble_sim(self):
        # the builders refuse the dangerous packets before any transport sees them
        with pytest.raises(ValueError):
            pk.build_channel_flag(0, 0x01, True)


class TestDisconnectEvery:
    def test_parse_range_single_and_round_trip(self):
        p = LinkProfile.parse("disconnect_every=20..60,seed=3")
        assert (p.disconnect_every_min, p.disconnect_every_max) == (20.0, 60.0)
        assert str(p) == "seed=3,disconnect_every=20..60"
        assert LinkProfile.parse(str(p)) == p
        q = LinkProfile.parse("disconnect_every=30")
        assert (q.disconnect_every_min, q.disconnect_every_max) == (30.0, 30.0)
        assert str(q) == "disconnect_every=30"

    @pytest.mark.parametrize("bad", ["disconnect_every=60..20", "disconnect_every=x",
                                     "disconnect_every=-1", "disconnect_every=1..x"])
    def test_bad_values(self, bad):
        with pytest.raises(ValueError):
            LinkProfile.parse(bad)

    def _lives(self, text: str, n: int) -> list[float]:
        p = LinkProfile.parse(text)
        out = []
        for _ in range(n):
            clock = VirtualClock()
            t = LatencyTransport(FakeTransport(), p, clock)
            t.open()
            lost: list[str] = []
            t.on_lost = lost.append
            while not lost:
                clock.advance(1.0)
                try:
                    t.transact(pad(READ1))
                except LinkLost:
                    pass
            out.append(clock.now())
        return out

    def test_each_connection_draws_in_range_and_is_deterministic(self):
        a = self._lives("disconnect_every=20..60,seed=5", 8)
        b = self._lives("disconnect_every=20..60,seed=5", 8)
        c = self._lives("disconnect_every=20..60,seed=6", 8)
        assert a == b and a != c
        assert all(20 <= x <= 61 for x in a)
        assert len(set(a)) > 1  # jitter: not the same life every time


class TestConnectMs:
    def test_parse_and_round_trip(self):
        p = LinkProfile.parse("connect_ms=1500,disconnect_every=10..20")
        assert p.connect_ms == 1500
        assert LinkProfile.parse(str(p)) == p

    def test_open_takes_connect_ms_on_the_clock(self):
        clock = VirtualClock()
        t = LatencyTransport(FakeTransport(), LinkProfile.parse("connect_ms=1500"), clock)
        t.open()
        assert abs(clock.now() - 1.5) < 1e-9

    def test_ble_sim_open_also_takes_connect_ms(self):
        clock = VirtualClock()
        t = LatencyTransport(
            BleSimTransport(LinkProfile.parse("connect_ms=800"), clock),
            LinkProfile.parse("connect_ms=800"), clock)
        t.open()
        assert clock.now() >= 0.8


class TestBleSimScan:
    def test_default_is_list(self):
        from octapro.transport.linksim import BleSimScan

        scan = BleSimScan.parse("")
        assert scan.mode == "list" and scan.prompt_ms == 0
        assert scan.devices() == SIM_SCAN

    @pytest.mark.parametrize(
        "mode",
        ["list", "crowded", "others", "empty", "adapter_off", "no_adapter",
         "permission_denied", "restricted", "unavailable"],
    )
    def test_parse_every_mode(self, mode):
        from octapro.transport.linksim import BleSimScan

        assert BleSimScan.parse(mode).mode == mode

    def test_parse_prompt_ms(self):
        from octapro.transport.linksim import BleSimScan

        scan = BleSimScan.parse("permission_denied,prompt_ms=12000")
        assert (scan.mode, scan.prompt_ms) == ("permission_denied", 12000)

    @pytest.mark.parametrize("text", ["bogus", "list,foo=1", "list,prompt_ms=x", "prompt_ms=-1"])
    def test_parse_refuses(self, text):
        from octapro.transport.linksim import BleSimScan

        with pytest.raises(ValueError):
            BleSimScan.parse(text)

    def test_crowded_uses_documentation_addresses(self):
        from octapro.transport.linksim import SIM_SCAN_CROWDED, SIM_SCAN_OTHERS

        for d in SIM_SCAN_CROWDED + SIM_SCAN_OTHERS:
            assert d["address"].startswith("00:00:5E:00:53:")
