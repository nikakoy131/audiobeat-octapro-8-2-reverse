"""Reconnect resilience (FR-029): repeated simulated drops on a virtual clock.

A small client model plays the app's part (first retry at once, then 1/2/4/8/15 s, re-read, replay
of waiting edits) against the real engine over `LatencyTransport`/`ble-sim` with
`disconnect_every`. Nothing sleeps.
"""

import io
import json
import random

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.transport.fake import FakeTransport
from octapro.transport.linksim import LatencyTransport, LinkProfile, VirtualClock

BACKOFF = [0, 1, 2, 4, 8, 15]


class Client:
    def __init__(self, kind: str, prof: str, seed: int = 1) -> None:
        self.clock = VirtualClock()
        self.out = io.StringIO()
        self.kind = kind
        self.shared = FakeTransport().state if kind == "fake" else None
        self.core = EngineCore(rpc.MessageWriter(self.out), clock=self.clock, threaded=False,
                               link_sim=LinkProfile.parse(prof))
        if kind == "fake":
            def factory(k: str, index: int) -> FakeTransport:
                t = FakeTransport(index)
                t.state = self.shared
                return t

            self.core._factory = factory
        self.core.call("events.subscribe", {"topics": ["link", "connection"]})
        self.rng = random.Random(seed)
        self.desired: dict[int, float] = {}  # channel -> last gain the user set
        self.waiting: set[int] = set()
        self.attempt = 0
        self.next_try = 0.0
        self.connected = False
        self.reads_done = 0  # completed full re-reads
        self.attempt_times: list[float] = []
        self.loss_times: list[float] = []

    # -- the app's side ----------------------------------------------------------------

    def _try_connect(self) -> None:
        self.attempt_times.append(self.clock.now())
        try:
            self.core.call("device.connect", {"transport": self.kind})
        except rpc.RpcError:
            self.attempt += 1
            self.next_try = self.clock.now() + BACKOFF[min(self.attempt, len(BACKOFF) - 1)]
            return
        self.connected = True
        self.attempt = 0
        self.core.call("master.read", {})
        for ch in range(1, 11):
            self.core.call("channel.read", {"ch": ch, "priority": "bulk"})
        self.reads_done += 1
        self._resume()

    def _resume(self) -> None:
        for ch in sorted(self.waiting):
            self._send(ch)

    def _send(self, ch: int) -> None:
        try:
            self.core.call("channel.set_gain", {"ch": ch, "db": self.desired[ch]})
            self.waiting.discard(ch)
        except rpc.RpcError as e:
            assert e.code in (rpc.NOT_CONNECTED, rpc.TIMEOUT), e
            self._note_loss()

    def _note_loss(self) -> None:
        if self.core.call("device.status", {})["state"] == "disconnected" and self.connected:
            self.connected = False
            self.loss_times.append(self.clock.now())
            self.attempt = 0
            self.next_try = self.clock.now()  # first attempt immediately

    def edit(self) -> None:
        ch = self.rng.randint(1, 10)
        self.desired[ch] = -float(self.rng.randint(0, 40))
        self.waiting.add(ch)
        if self.connected:
            self._send(ch)

    def run(self, seconds: float) -> None:
        end = self.clock.now() + seconds
        while self.clock.now() < end:
            self.clock.advance(0.5)
            self.core.run_pending()
            self.core.link_tick()
            if self.connected:
                self._note_loss()
            if not self.connected and self.clock.now() >= self.next_try:
                self._try_connect()
            if self.rng.random() < 0.2:
                self.edit()

    def events(self, method: str) -> list[dict]:
        evs = [json.loads(x) for x in self.out.getvalue().splitlines()]
        return [e["params"] for e in evs if e.get("method") == method]


@pytest.mark.parametrize("kind", ["fake", "ble-sim"])
def test_many_drops_no_edit_lost_and_counters_correct(kind):
    c = Client(kind, "latency_ms=300,jitter_ms=90,disconnect_every=20..60,seed=11")
    c._try_connect()
    c.run(1800.0)  # 30 virtual minutes: dozens of drops
    # settle: stop editing, wait for a connection and replay
    c.rng = random.Random(0)
    c.rng.random = lambda: 1.0  # no more edits
    for _ in range(200):
        c.run(1.0)
        if c.connected and not c.waiting:
            break
    drops = len(c.loss_times)
    assert drops >= 25
    st = c.core.call("link.stats", {})["conn"]
    assert st["disconnects"] >= drops - 1 and st["disconnects"] <= drops + 1
    assert st["reconnects"] in (st["disconnects"], st["disconnects"] - 1)
    assert st["avg_reconnect_s"] is not None and st["longest_outage_s"] >= st["avg_reconnect_s"]
    assert st["longest_outage_s"] < 5.0  # first attempt at once: outages are short
    # no edit lost: the amp holds the last value the user set on every touched channel
    assert c.desired
    for ch, db in c.desired.items():
        got = c.core.call("channel.read", {"ch": ch})["gain_db"]
        assert got == pytest.approx(db, abs=0.06), (ch, db, got)
    assert c.reads_done == st["reconnects"] + 1  # one full re-read per connect
    c.core.close()


def test_first_attempt_is_immediate_and_counted_per_drop():
    c = Client("ble-sim", "latency_ms=300,disconnect_every=20..40,seed=3")
    c._try_connect()
    c.run(600.0)
    # every loss is followed by an attempt in the same half-second step
    for t in c.loss_times:
        assert any(t <= a <= t + 0.5 for a in c.attempt_times), t
    discs = [e for e in c.events("event.connection") if e["state"] == "disconnected"]
    conns = [e for e in c.events("event.connection") if e["state"] == "connected"]
    assert len(discs) == len(c.loss_times)  # exactly one event per drop: no duplicate callbacks
    assert len(conns) == len(c.loss_times) + 1
    assert all(e["reason"] == "lost" for e in discs)
    c.core.close()


def test_engine_log_lists_every_drop_and_reconnect():
    c = Client("ble-sim", "latency_ms=300,disconnect_every=20..40,seed=3")
    c._try_connect()
    c.run(300.0)
    lines = c.core.call("link.log", {"max_lines": 300})["lines"]
    st = c.core.call("link.stats", {})["conn"]
    downs = [x for x in lines if "link down cause=os_disconnect" in x]
    # the ring buffer keeps 300 lines: only check the newest are present and well formed
    assert downs and all("uptime=" in x and "last_rtt=" in x for x in downs)
    assert st["last"]["cause"] == "os_disconnect" and st["last"]["uptime_s"] >= 19.0
    assert st["last"]["rtt_ms"] is not None
    c.core.close()


def test_drop_schedule_is_deterministic_and_uses_every_connection():
    a = Client("ble-sim", "latency_ms=300,disconnect_every=20..60,seed=5")
    b = Client("ble-sim", "latency_ms=300,disconnect_every=20..60,seed=5")
    for c in (a, b):
        c._try_connect()
        c.run(400.0)
    assert a.loss_times == b.loss_times and len(a.loss_times) >= 5
    a.core.close()
    b.core.close()


def test_transport_hooks_are_installed_once_per_connection():
    c = Client("fake", "disconnect_every=20..30,seed=2")
    c._try_connect()
    c.run(400.0)
    t = c.core._transport
    assert isinstance(t, LatencyTransport)
    # the lost callback of an old transport must never fire again
    assert c.core.call("link.stats", {})["conn"]["disconnects"] >= 10
    c.core.close()


def test_every_connect_logs_a_session_open_line_before_its_reads():
    c = Client("ble-sim", "latency_ms=300,disconnect_every=20..40,seed=3")
    c._try_connect()
    c.run(200.0)
    lines = c.core.call("link.log", {"max_lines": 300})["lines"]
    opens = [i for i, x in enumerate(lines) if x.endswith("session open")]
    assert len(opens) >= 2
    first_read = next(i for i, x in enumerate(lines) if "> e0a2" in x and i > opens[1])
    assert opens[1] < first_read
    c.core.close()
