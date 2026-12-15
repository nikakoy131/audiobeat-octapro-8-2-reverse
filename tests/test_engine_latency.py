"""Latency acceptance: the whole engine (scheduler + link health) on a virtual clock.

Every test drives `EngineCore(threaded=False)` over `LatencyTransport` (fake) or `ble-sim`
at the owner's test latencies (0.4 s, 3 s, 10 s, +-30 % jitter, 5 % drops, fixed seeds). No test
sleeps: `VirtualClock.sleep` only advances time.
"""

import io
import json
import math
from collections.abc import Callable

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.protocol import packet as P
from octapro.transport.fake import FakeTransport
from octapro.transport.linksim import LatencyTransport, LinkProfile, VirtualClock

LATENCIES = [0.4, 3.0, 10.0]


class TickingClock(VirtualClock):
    """A virtual clock that lets the engine's link ticker run every 0.5 s of sleeping."""

    def __init__(self) -> None:
        super().__init__()
        self.on_tick: Callable[[], None] | None = None

    def sleep(self, seconds: float) -> None:
        left = seconds
        while left > 1e-12:
            step = min(0.5, left)
            super().sleep(step)
            left -= step
            if self.on_tick is not None:
                self.on_tick()

    advance = sleep


def profile(latency_s: float, drop: float = 0.05, seed: int = 7, extra: str = "") -> str:
    text = f"latency_ms={latency_s * 1000:g},jitter_ms={0.3 * latency_s * 1000:g},seed={seed}"
    if drop:
        text += f",drop={drop}"
    return text + (f",{extra}" if extra else "")


class Rig:
    def __init__(self, kind: str, prof: str = "", **kw) -> None:
        self.clock = TickingClock()
        self.out = io.StringIO()
        self.kind = kind
        sim = LinkProfile.parse(prof) if prof else None
        self.core = EngineCore(rpc.MessageWriter(self.out), clock=self.clock, threaded=False,
                               link_sim=sim, **kw)
        self.clock.on_tick = self.core.link_tick
        self.core.call("events.subscribe", {"topics": ["link", "connection"]})

    def connect(self) -> dict:
        return self.core.call("device.connect", {"transport": self.kind})

    def events(self, method: str) -> list[dict]:
        evs = [json.loads(x) for x in self.out.getvalue().splitlines()]
        return [e["params"] for e in evs if e.get("method") == method]

    def levels(self) -> list[str]:
        seq: list[str] = []
        for p in self.events("event.link"):
            if not seq or seq[-1] != p["level"]:
                seq.append(p["level"])
        return seq

    @property
    def inner(self):
        t = self.core._transport
        return t._inner if isinstance(t, LatencyTransport) else t

    def call_retry(self, method: str, params: dict, tries: int = 4):
        for _ in range(tries):
            try:
                return self.core.call(method, params)
            except rpc.RpcError as e:
                if e.code != rpc.TIMEOUT:
                    raise
        raise AssertionError(f"{method} kept timing out")


def progressive_read(r: Rig) -> list[tuple[str, float]]:
    """Master then CH1..10, as the app does; returns (what, virtual time) per reply, in order."""
    got: list[tuple[str, float]] = []

    def submit(what: str, method: str, params: dict) -> None:
        def done(res, err):
            if err is not None and err.code == rpc.TIMEOUT:
                # the app retries a timed-out read at normal priority: it goes before the rest
                submit(what, method, {k: v for k, v in params.items() if k != "priority"})
                return
            assert err is None, (what, err)
            got.append((what, r.clock.now()))

        r.core.dispatch(None, method, params, done)

    submit("master", "master.read", {})
    for ch in range(1, 11):
        submit(f"ch{ch}", "channel.read", {"ch": ch, "priority": "bulk"})
    r.core.run_pending()
    return got


# --- progressive read ---------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["fake", "ble-sim"])
@pytest.mark.parametrize("latency", LATENCIES)
def test_progressive_read_completes_in_order_with_timestamps(kind, latency):
    r = Rig(kind, profile(latency))
    r.connect()
    t0 = r.clock.now()
    got = progressive_read(r)
    assert [w for w, _ in got] == ["master"] + [f"ch{c}" for c in range(1, 11)]
    times = [t for _, t in got]
    assert times == sorted(times) and times[0] > t0
    # each reply took about one round trip (+-30 %), never less than a jittered half of it
    assert times[-1] - t0 >= 11 * latency * 0.5
    r.core.close()


@pytest.mark.parametrize("latency", LATENCIES)
def test_ble_operations_are_at_least_80ms_apart(latency):
    r = Rig("ble-sim", profile(latency, extra="gap_stall=1"))
    r.connect()
    progressive_read(r)
    for ch in (1, 2, 3):
        r.call_retry("channel.set_mute", {"ch": ch, "on": True})
    assert r.inner.min_gap_s >= 0.08 - 1e-9
    assert r.inner.faults["gap_stall"] == 0
    r.core.close()


def test_gap_stall_fires_only_when_pacing_is_off():
    def run(pacing: bool) -> int:
        clock = VirtualClock()
        from octapro.transport.linksim import BleSimTransport

        sim = BleSimTransport(LinkProfile.parse("gap_stall=1"), clock, pacing=pacing)
        sim.timeout_provider = lambda pkt: 8.0
        sim.open()
        from octapro.errors import TransportTimeout

        for ch in (0, 1, 2, 3):
            try:
                sim.transact(bytes(P.build_read_channel(ch)))
            except TransportTimeout:
                pass
        return int(sim.faults["gap_stall"])

    assert run(pacing=True) == 0
    assert run(pacing=False) >= 1


# --- indicator levels (research R3) ---------------------------------------------------------


def test_level_sequence_good_link():
    r = Rig("ble-sim", profile(0.4, drop=0.0))
    r.connect()
    progressive_read(r)
    for _ in range(5):
        r.call_retry("master.set_volume", {"db": -20.0})
    assert set(r.levels()) == {"good"}


def test_level_sequence_3s_is_very_slow_and_never_stalled():
    r = Rig("ble-sim", profile(3.0, drop=0.0))
    r.connect()
    progressive_read(r)
    for _ in range(4):
        r.call_retry("master.set_volume", {"db": -20.0})
    seq = r.levels()
    assert "stalled" not in seq and seq[-1] == "very_slow"


def test_level_sequence_10s_stalls_first_then_settles_on_very_slow():
    r = Rig("ble-sim", profile(10.0))
    r.connect()
    progressive_read(r)
    for _ in range(4):
        r.call_retry("master.set_volume", {"db": -20.0})
    seq = r.levels()
    assert "stalled" in seq and "very_slow" in seq
    assert seq.index("stalled") < seq.index("very_slow")
    assert seq[-1] == "very_slow"
    r.core.close()


@pytest.mark.parametrize("latency", LATENCIES)
@pytest.mark.parametrize("seed", [3, 7, 11])
def test_a_slow_link_is_never_reported_lost(latency, seed):
    r = Rig("ble-sim", profile(latency, seed=seed))
    r.connect()
    progressive_read(r)
    for _ in range(6):
        r.call_retry("channel.set_gain", {"ch": 1, "db": -6.0})
    r.clock.advance(60.0)
    r.core.run_pending()
    states = [e["state"] for e in r.events("event.connection")]
    assert "disconnected" not in states
    assert r.core.call("device.status", {})["state"] == "connected"


# --- writes over ble-sim ------------------------------------------------------------------------


def test_every_write_completes_on_the_acknowledgement_and_no_a515_is_sent():
    r = Rig("ble-sim", profile(3.0, drop=0.0))
    r.connect()
    for i in range(8):
        t0 = r.clock.now()
        res = r.core.call("channel.set_gain", {"ch": 2, "db": -10.0 + i})
        assert res["sent"] is True
        assert r.clock.now() - t0 < 6.0  # one 3 s round trip, never an 8 s reply wait
    r.clock.advance(120.0)
    r.core.run_pending()  # heartbeats fire (master reads)
    sent = r.inner.sent
    assert not any(p[2] == 0x04 and p[6:8] == b"\x15\xa5" for p in sent)
    assert any(p[2] == 0x05 and p[6] == 0x04 and p[7] == 0 for p in sent[3:])  # master heartbeat


def test_stale_frames_are_counted_and_never_decoded():
    r = Rig("ble-sim", "echo=1,latency_ms=400,seed=2")
    r.connect()
    for ch in range(1, 11):
        r.core.call("channel.set_mute", {"ch": ch, "on": ch % 2 == 0})
        st = r.core.call("channel.read", {"ch": ch})
        assert st["muted"] is (ch % 2 == 0)  # the echo of the write was not taken for the block
    assert r.core.call("link.stats", {})["stale_frames"] >= 10


def test_a_late_reply_after_a_drop_is_counted_and_discarded():
    r = Rig("fake", "latency_ms=400,drop=0.15,late=1,seed=5")
    r.connect()
    for ch in range(1, 11):
        st = r.call_retry("channel.read", {"ch": ch})
        assert st["ch"] == ch  # never another channel's late reply
    assert r.core.call("link.stats", {})["stale_frames"] >= 1


# --- drag (the Rust-equivalent coalescing rule) ------------------------------------------------


def drag(r: Rig, ch: int, seconds: float = 2.0, every: float = 0.033) -> tuple[list[float], float]:
    """Offer a gain value every 33 ms; send at most one in flight, newest value only."""
    n_offers = int(seconds / every)
    offers = [(i * every, -60.0 + 60.0 * i / (n_offers - 1)) for i in range(n_offers)]
    t0 = r.clock.now()
    sent: list[float] = []
    last_send = -1e9
    i = 0
    held: float | None = None
    while i < len(offers) or held is not None:
        now = r.clock.now() - t0
        while i < len(offers) and offers[i][0] <= now:
            held = offers[i][1]
            i += 1
        if held is None:
            r.clock.sleep(offers[i][0] - now)
            continue
        if now - last_send < every:
            r.clock.sleep(every - (now - last_send))
            continue
        value, held = held, None
        last_send = now
        r.core.call("channel.set_gain", {"ch": ch, "db": round(value, 2)})  # blocks one RTT
        sent.append(round(value, 2))
    return sent, offers[-1][1]


@pytest.mark.parametrize("latency", [0.4, 3.0])
def test_a_two_second_drag_sends_few_packets_and_the_final_value_last(latency):
    r = Rig("ble-sim", profile(latency, drop=0.0))
    r.connect()
    r.core.call("channel.read", {"ch": 3})
    n0 = len(r.inner.sent)
    rtt = (r.core.call("link.stats", {})["op"]["ewma_ms"] or latency * 1000.0) / 1000.0
    sent, final = drag(r, 3)
    gains = [p for p in r.inner.sent[n0:] if p[2] == 0x08 and p[6] == 0x03]
    assert len(gains) == len(sent)
    assert len(gains) <= math.ceil(2.0 / max(rtt, 0.033)) + 2
    assert sent[-1] == round(final, 2)
    from octapro.protocol.gain import db_to_byte  # noqa: F401  (final packet carries the value)

    assert bytes(gains[-1][:12]) == bytes(P.build_channel_gain(3, round(final, 2)))[:12]


# --- loss ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["fake", "ble-sim"])
def test_a_simulated_disconnect_is_reported_quickly(kind):
    r = Rig(kind, "latency_ms=400,disconnect_at=40,seed=4")
    r.connect()
    interval = r.core.call("link.stats", {})["heartbeat_interval_ms"] / 1000.0
    while r.clock.now() < 200.0:
        r.clock.advance(1.0)
        r.core.run_pending()
        if r.core.call("device.status", {})["state"] == "disconnected":
            break
    assert r.core.call("device.status", {})["state"] == "disconnected"
    assert r.clock.now() <= 40.0 + 30.0 + interval
    ev = r.events("event.connection")[-1]
    assert ev["state"] == "disconnected" and ev["reason"] == "lost"


# --- USB regression ---------------------------------------------------------------------------


def test_usb_without_a_profile_sends_exactly_the_packets_it_sent_before():
    r = Rig("fake")
    fake: dict = {}
    r.core._factory = lambda kind, index: fake.setdefault("t", FakeTransport(index))
    r.connect()
    r.core.call("channel.read_all", {})
    r.core.call("master.set_volume", {"db": -20.0})
    sent = [bytes(p) for p in fake["t"].sent]
    expected = [bytes(P.build_session_open()), bytes(P.build_read_channel(0))]
    expected += [bytes(P.build_read_channel(ch)) for ch in range(1, 11)]
    expected += [bytes(P.build_write_master_volume(-20.0))]
    assert sent == expected
    assert not r.events("event.link") or r.core.call("link.stats", {})["simulated"] is False
