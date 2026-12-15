"""Engine api 2: scheduler wiring, out-of-order replies, cancel, heartbeat, loss, link stats."""

import io
import json
import threading
import time

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.errors import LinkLost, TransportTimeout
from octapro.transport.fake import FakeTransport
from octapro.transport.linksim import VirtualClock


class Gated(FakeTransport):
    """A fake whose READ_BLOCK of one channel blocks until the test releases it."""

    def __init__(self, index: int = 0) -> None:
        super().__init__(index)
        self.gate = threading.Event()
        self.gate.set()
        self.gated_ch: int | None = None
        self.entered = threading.Event()

    def transact(self, payload: bytes) -> bytes:
        if (self.gated_ch is not None and payload[2] == 0x05 and payload[6] == 0x04
                and payload[7] == self.gated_ch):
            self.entered.set()
            assert self.gate.wait(10)
        return super().transact(payload)


def make_core(factory=None, **kw):
    out = io.StringIO()
    holder: dict = {}

    def fac(kind, index):
        holder["t"] = factory() if factory else FakeTransport(index)
        return holder["t"]

    core = EngineCore(rpc.MessageWriter(out), fac, **kw)
    return core, holder, out


def run_serve(core: EngineCore, lines: str) -> list[dict]:
    out = io.StringIO()
    rpc.serve(io.StringIO(lines), rpc.MessageWriter(out), core)
    return [json.loads(x) for x in out.getvalue().splitlines()]


def req(i, method, params=None):
    return json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}) + "\n"


def collect():
    box: dict[int, tuple] = {}
    ev = threading.Event()

    def make(i):
        def done(result, err):
            box[i] = (result, err)
            ev.set()

        return done

    return box, ev, make


def wait(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.002)
    return False


# --- out-of-order replies ---------------------------------------------------------------


def test_write_overtakes_a_queued_bulk_read_and_replies_come_out_of_order():
    core, h, _ = make_core(lambda: Gated(), poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    t = h["t"]
    t.gated_ch = 1
    t.gate.clear()
    box, _, make = collect()
    # CH1 read blocks in flight; id 7 (bulk read of CH4) and id 8 (a write) queue behind it
    core.dispatch(6, "channel.read", {"ch": 1}, make(6))
    assert t.entered.wait(5)
    core.dispatch(7, "channel.read", {"ch": 4, "priority": "bulk"}, make(7))
    core.dispatch(8, "channel.set_gain", {"ch": 2, "db": -6.0}, make(8))
    t.gate.set()
    assert wait(lambda: len(box) == 3)
    sent = [(p[2], p[7]) for p in t.sent[-3:]]
    assert sent[0] == (0x05, 1)  # the in-flight read
    assert sent[1][0] == 0x08  # the write went before the bulk read
    assert sent[2] == (0x05, 4)
    assert box[8][1] is None and box[7][1] is None
    core.close()


def test_serve_pairs_replies_by_id_when_they_arrive_out_of_order():
    core, h, _ = make_core(lambda: Gated(), poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    t = h["t"]
    t.gated_ch = 4
    t.gate.clear()
    out = io.StringIO()
    writer = rpc.MessageWriter(out)

    def feed():
        rpc.serve(io.StringIO(
            req(7, "channel.read", {"ch": 4, "priority": "bulk"})
            + req(8, "channel.set_gain", {"ch": 2, "db": -6.0})), writer, core)

    th = threading.Thread(target=feed)
    th.start()
    assert wait(lambda: '"id":8' in out.getvalue())  # the write answers while id 7 is stuck
    assert '"id":7' not in out.getvalue()
    t.gate.set()
    th.join(5)
    ids = [json.loads(x)["id"] for x in out.getvalue().splitlines() if '"id"' in x]
    assert ids == [8, 7]
    core.close()


def test_device_status_is_answered_while_a_slow_read_runs():
    core, h, _ = make_core(lambda: Gated(), poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    t = h["t"]
    t.gated_ch = 1
    t.gate.clear()
    box, _, make = collect()
    core.dispatch(1, "channel.read", {"ch": 1}, make(1))
    assert t.entered.wait(5)
    t0 = time.monotonic()
    assert core.call("device.status", {})["state"] == "connected"
    assert core.call("link.stats", {})["in_flight_ms"] is not None
    assert time.monotonic() - t0 < 1.0
    assert 1 not in box
    t.gate.set()
    assert wait(lambda: 1 in box)
    core.close()


def test_cancel_removes_queued_requests_only():
    core, h, _ = make_core(lambda: Gated(), poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    t = h["t"]
    t.gated_ch = 1
    t.gate.clear()
    box, _, make = collect()
    core.dispatch(1, "channel.read", {"ch": 1}, make(1))  # in flight
    assert t.entered.wait(5)
    core.dispatch(2, "channel.read", {"ch": 2, "priority": "bulk"}, make(2))
    core.dispatch(3, "channel.read", {"ch": 3, "priority": "bulk"}, make(3))
    res = core.call("requests.cancel", {"ids": [1, 3, 99]})
    assert res == {"cancelled": [3]}
    assert box[3][1].code == rpc.CANCELLED
    t.gate.set()
    assert wait(lambda: 1 in box and 2 in box)
    assert box[1][1] is None and box[2][1] is None
    core.close()


def test_cancel_validates_params():
    core, _, _ = make_core()
    with pytest.raises(rpc.RpcError) as ei:
        core.call("requests.cancel", {"ids": "x"})
    assert ei.value.code == rpc.INVALID_PARAMS


def test_read_all_is_ten_bulk_jobs_and_a_write_interleaves():
    core, h, _ = make_core(poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    t = h["t"]
    n0 = len(t.sent)
    box, _, make = collect()
    core.dispatch(1, "channel.read_all", {}, make(1))
    core.dispatch(2, "channel.set_gain", {"ch": 2, "db": -3.0}, make(2))
    assert wait(lambda: len(box) == 2)
    chans = [c["ch"] for c in box[1][0]["channels"]]
    assert chans == list(range(1, 11))
    cmds = [p[2] for p in t.sent[n0:]]
    assert cmds.count(0x05) == 10 and cmds.count(0x08) == 1
    core.close()


def test_failure_in_read_all_replies_once():
    class Flaky(FakeTransport):
        def transact(self, payload):
            if payload[2] == 0x05 and payload[7] == 5:
                raise TransportTimeout("nope")
            return super().transact(payload)

    core, _, _ = make_core(Flaky, poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    box, _, make = collect()
    core.dispatch(1, "channel.read_all", {}, make(1))
    assert wait(lambda: 1 in box)
    time.sleep(0.05)
    assert box[1][1].code == rpc.TIMEOUT
    core.close()


# --- loss ------------------------------------------------------------------------------------


class Dead(FakeTransport):
    """Answers the connect-time reads, then times out on everything."""

    dead = False

    def transact(self, payload):
        if self.dead:
            raise TransportTimeout("no answer")
        return super().transact(payload)


def inline_core(factory, clock):
    core, h, out = make_core(factory, clock=clock, threaded=False)
    return core, h, out


def events(out, method=None):
    evs = [json.loads(x) for x in out.getvalue().splitlines()]
    return [e for e in evs if method is None or e.get("method") == method]


def test_usb_three_timeouts_lose_the_link_and_queued_requests_fail():
    clock = VirtualClock()
    core, h, out = inline_core(Dead, clock)
    core.call("device.connect", {"transport": "usb"})
    h["t"].dead = True
    for _ in range(2):
        with pytest.raises(rpc.RpcError):
            core.call("channel.read", {"ch": 1})
        assert core.call("device.status", {})["state"] == "connected"
    with pytest.raises(rpc.RpcError):
        core.call("channel.read", {"ch": 1})
    assert core.call("device.status", {})["state"] == "disconnected"
    last = events(out, "event.connection")[-1]["params"]
    assert last["state"] == "disconnected" and last["reason"] == "timeout"
    with pytest.raises(rpc.RpcError) as ei:
        core.call("channel.read", {"ch": 1})
    assert ei.value.code == rpc.NOT_CONNECTED


def test_a_link_lost_error_marks_the_engine_disconnected():
    class Lossy(FakeTransport):
        lose = False

        def transact(self, payload):
            if self.lose:
                raise LinkLost("gone")
            return super().transact(payload)

    clock = VirtualClock()
    core, h, out = inline_core(Lossy, clock)
    core.call("device.connect", {"transport": "fake"})
    h["t"].lose = True
    with pytest.raises(rpc.RpcError) as ei:
        core.call("channel.read", {"ch": 1})
    assert ei.value.code == rpc.NOT_CONNECTED
    assert events(out, "event.connection")[-1]["params"]["reason"] == "lost"


def test_a_transport_callback_loss_fails_every_queued_job():
    core, h, out = make_core(lambda: Gated(), poll_interval_s=1000.0)
    core.call("device.connect", {"transport": "fake"})
    t = h["t"]
    t.gated_ch = 1
    t.gate.clear()
    box, _, make = collect()
    core.dispatch(1, "channel.read", {"ch": 1}, make(1))
    assert t.entered.wait(5)
    core.dispatch(2, "channel.set_gain", {"ch": 2, "db": -3.0}, make(2))
    core._lost("lost", from_callback=True)
    assert wait(lambda: 2 in box)
    assert box[2][1].code == rpc.NOT_CONNECTED
    assert events(out, "event.connection")[-1]["params"]["reason"] == "lost"
    t.gate.set()
    core.close()


# --- heartbeat -------------------------------------------------------------------------------


def _hb_core(kind, factory=FakeTransport):
    clock = VirtualClock()
    core, h, out = inline_core(factory, clock)
    core.call("device.connect", {"transport": kind})
    return core, h, clock, out


def test_usb_heartbeat_is_the_a515_keepalive():
    core, h, clock, _ = _hb_core("fake")
    n = len(h["t"].sent)
    clock.advance(0.5)
    core.run_pending()
    new = h["t"].sent[n:]
    assert len(new) == 1 and new[0][2] == 0x04 and new[0][6:8] == b"\x15\xa5"


def test_heartbeat_is_skipped_after_recent_traffic():
    core, h, clock, _ = _hb_core("fake")
    core.call("master.read", {})
    n = len(h["t"].sent)
    clock.advance(0.2)  # < 0.45 s since the master read
    core.run_pending()
    assert len(h["t"].sent) == n


def test_heartbeat_interval_scales_with_measured_latency():
    clock = VirtualClock()
    from octapro.transport.linksim import LatencyTransport, LinkProfile

    def fac():
        return LatencyTransport(FakeTransport(), LinkProfile.parse("latency_ms=3000"), clock)

    core, h, out = inline_core(fac, clock)
    core.call("device.connect", {"transport": "fake"})
    for _ in range(3):
        core.call("master.set_volume", {"db": -20.0})  # op samples of ~3 s each
    st = core.call("link.stats", {})
    assert st["heartbeat_interval_ms"] == pytest.approx(6000, rel=0.05)  # 2 x op EWMA
    assert st["simulated"] is True


# --- link stats / log / events -----------------------------------------------------------


def test_link_stats_and_log_after_traffic():
    clock = VirtualClock()
    core, h, out = inline_core(FakeTransport, clock)
    core.call("device.connect", {"transport": "usb"})
    core.call("channel.read", {"ch": 3})
    st = core.call("link.stats", {})
    assert st["transport"] == "usb" and st["level"] == "good"
    assert st["block"]["samples"] >= 2 and st["queue_depth"] == 0
    lines = core.call("link.log", {"max_lines": 5})["lines"]
    assert len(lines) == 5 and all(":" in ln for ln in lines)
    assert any("> e0a2" in ln for ln in core.call("link.log", {})["lines"])


def test_link_stats_require_a_connection():
    core, _, _ = make_core()
    with pytest.raises(rpc.RpcError) as ei:
        core.call("link.stats", {})
    assert ei.value.code == rpc.NOT_CONNECTED


def test_event_link_on_change_and_once_per_second():
    clock = VirtualClock()
    core, h, out = inline_core(FakeTransport, clock)
    core.call("device.connect", {"transport": "fake"})
    core.call("events.subscribe", {"topics": ["link", "connection"]})
    core.link_tick()
    assert len(events(out, "event.link")) == 1
    clock.advance(0.4)
    core.link_tick()
    assert len(events(out, "event.link")) == 1
    clock.advance(0.7)
    core.link_tick()
    assert len(events(out, "event.link")) == 2
    ev = events(out, "event.link")[-1]["params"]
    assert ev["level"] == "good" and ev["transport"] == "fake"


def test_event_link_not_sent_when_disconnected_or_unsubscribed():
    clock = VirtualClock()
    core, h, out = inline_core(FakeTransport, clock)
    core.link_tick()
    core.call("device.connect", {"transport": "fake"})
    core.link_tick()
    assert events(out, "event.link") == []


def test_knob_event_comes_from_the_heartbeat_over_usb():
    core, h, clock, out = _hb_core("fake")
    core.call("events.subscribe", {"topics": ["knob"]})
    core.run_pending()
    assert len(events(out, "event.knob")) == 1
    core.call("master.set_volume", {"db": -20.0})
    clock.advance(1.0)
    core.run_pending()
    assert events(out, "event.knob")[-1]["params"]["volume_db"] == -20.0
