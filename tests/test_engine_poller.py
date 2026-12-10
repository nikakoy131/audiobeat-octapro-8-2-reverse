"""Poller: keepalive + knob events, timeout handling, no interleaving with requests."""

import io
import json
import struct
import threading
import time

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.engine.poller import Poller, source_name
from octapro.errors import TransportTimeout
from octapro.protocol.packet import build_keepalive
from octapro.transport.fake import FakeTransport


def keepalive_reply(db: float, source: int = 0) -> bytes:
    r = bytearray(256)
    r[11] = source
    struct.pack_into("<f", r, 12, db)
    r[16] = (sum(r[8:16]) - 0x70) & 0xFF
    return bytes(r)


class Script:
    """Scripted transact(): a list of replies or exceptions, one per call."""

    def __init__(self, items):
        self.items = list(items)
        self.calls: list[bytes] = []

    def __call__(self, pkt: bytes) -> bytes:
        self.calls.append(pkt)
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(item, Exception):
            raise item
        return item


def make(items, topics=("knob", "connection")):
    events: list[tuple[str, dict]] = []
    lost: list[str] = []
    s = Script(items)
    p = Poller(s, lambda m, prm: events.append((m, prm)), 0.45, lambda: set(topics), lost.append)
    return p, s, events, lost


def test_source_names():
    assert [source_name(i) for i in range(5)] == [
        "high_level", "low_level", "optical", "usb_audio", "unknown"]


def test_tick_sends_keepalive_packet():
    p, s, _, _ = make([keepalive_reply(-10.0)])
    p.tick()
    assert s.calls == [bytes(build_keepalive())]


def test_knob_event_once_then_only_on_change():
    p, _, events, _ = make([keepalive_reply(-10.0, 3), keepalive_reply(-10.0, 3),
                            keepalive_reply(-10.004, 3), keepalive_reply(-9.0, 3),
                            keepalive_reply(-9.0, 1)])
    for _ in range(5):
        p.tick()
    knobs = [prm for m, prm in events if m == "event.knob"]
    assert [k["volume_db"] for k in knobs] == [-10.0, -9.0, -9.0]
    assert knobs[0] == {"volume_db": -10.0, "knob_step": 18, "knob_exact": True,
                        "source": 3, "source_name": "usb_audio"}
    assert knobs[2]["source_name"] == "low_level"


def test_no_knob_event_without_topic():
    p, _, events, _ = make([keepalive_reply(-10.0)], topics=("connection",))
    p.tick()
    assert events == []


def test_reset_forces_reemit():
    p, _, events, _ = make([keepalive_reply(-10.0)])
    p.tick()
    p.tick()
    p.reset()
    p.tick()
    assert len([e for e in events if e[0] == "event.knob"]) == 2


def test_three_timeouts_in_a_row_report_lost():
    p, _, _, lost = make([TransportTimeout("t")])
    p.tick()
    p.tick()
    assert lost == []
    p.tick()
    assert lost == ["timeout"]


def test_success_resets_timeout_counter():
    p, _, _, lost = make([TransportTimeout("t"), TransportTimeout("t"), keepalive_reply(-1.0),
                          TransportTimeout("t"), TransportTimeout("t")])
    for _ in range(5):
        p.tick()
    assert lost == []


def test_other_transport_error_is_not_a_timeout():
    p, _, _, lost = make([OSError("boom")])
    for _ in range(5):
        p.tick()
    assert lost == []  # logged, not counted as timeout


# --- integrated with the engine ------------------------------------------------------------


class Rig:
    def __init__(self, interval=0.01, factory=None):
        self.out = io.StringIO()
        self.fake: FakeTransport | None = None

        def fac(kind, index):
            self.fake = factory() if factory else FakeTransport(index)
            return self.fake

        self.core = EngineCore(rpc.MessageWriter(self.out), fac, poll_interval_s=interval)

    def events(self, method=None):
        evs = [json.loads(x) for x in self.out.getvalue().splitlines()]
        return [e for e in evs if method is None or e.get("method") == method]


def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


def test_engine_emits_knob_on_subscribe_and_keeps_alive():
    r = Rig()
    r.core.call("device.connect", {"transport": "fake"})
    r.core.call("events.subscribe", {"topics": ["knob"]})
    assert len(r.events("event.knob")) == 1
    n = len(r.fake.sent)
    assert wait_for(lambda: len(r.fake.sent) > n + 3)
    assert len(r.events("event.knob")) == 1  # unchanged volume: no more events
    r.core.call("master.set_volume", {"db": -20.0})
    assert wait_for(lambda: len(r.events("event.knob")) == 2)
    assert r.events("event.knob")[-1]["params"]["volume_db"] == -20.0
    r.core.close()


def test_engine_disconnects_after_three_timeouts():
    class Dying(FakeTransport):
        dead = False

        def transact(self, payload):
            if self.dead and payload[2] == 0x04:
                raise TransportTimeout("no answer")
            return super().transact(payload)

    r = Rig(factory=Dying)
    r.core.call("device.connect", {"transport": "fake"})
    r.fake.dead = True
    assert wait_for(lambda: r.core.call("device.status", {})["state"] == "disconnected")
    last = r.events("event.connection")[-1]["params"]
    assert last["state"] == "disconnected" and last["reason"] == "timeout"
    with pytest.raises(rpc.RpcError) as ei:
        r.core.call("channel.read", {"ch": 1})
    assert ei.value.code == rpc.NOT_CONNECTED


def test_requests_never_interleave_with_keepalive():
    state = {"in": 0, "max": 0}
    guard = threading.Lock()

    class Probe(FakeTransport):
        def _respond(self, pkt):
            with guard:
                state["in"] += 1
                state["max"] = max(state["max"], state["in"])
            time.sleep(0.002)
            try:
                return super()._respond(pkt)
            finally:
                with guard:
                    state["in"] -= 1

    r = Rig(interval=0.001, factory=Probe)
    r.core.call("device.connect", {"transport": "fake"})
    for _ in range(30):
        r.core.call("channel.read", {"ch": 1})
    r.core.close()
    assert state["max"] == 1
