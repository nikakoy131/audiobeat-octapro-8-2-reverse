"""Offline tests for octapro.transport.oshid.HidLayerTransport with a fake HidBackend."""

import sys
import threading

import pytest

from octapro.errors import DeviceNotFound, TransportTimeout, UnsupportedTransport
from octapro.protocol.constants import KEEPALIVE_INTERVAL_S
from octapro.protocol.packet import build_keepalive, build_session_open
from octapro.transport import oshid
from octapro.transport.oshid import HidLayerTransport


class FakeBackend:
    def __init__(self, paths=("/dev/hidraw7",), reply=b"\xaa" * 256, fail=None):
        self.paths = list(paths)
        self.reply = reply
        self.fail = fail
        self.opened = None
        self.writes: list[bytes] = []
        self.closed = False
        self.lock_probe = None

    def enumerate(self):
        return list(self.paths)

    def open(self, path):
        self.opened = path

    def write_output(self, report):
        self.writes.append(bytes(report))

    def get_input(self, length):
        if self.lock_probe is not None:
            self.lock_probe()
        if self.fail is not None:
            raise self.fail
        assert length == 257
        return b"\x00" + self.reply

    def close(self):
        self.closed = True


def test_open_sends_session_open_and_reports_count():
    be = FakeBackend(paths=["/dev/hidraw3", "/dev/hidraw9"])
    t = HidLayerTransport(device_index=1, backend=be)
    t.open()
    assert be.opened == "/dev/hidraw9"
    assert t.device_count == 2
    assert be.writes[0] == b"\x00" + bytes(build_session_open())
    t.close()
    assert be.closed


def test_transact_frames_257_out_and_strips_report_id():
    be = FakeBackend()
    t = HidLayerTransport(backend=be)
    t.open()
    pkt = bytes(build_keepalive())
    out = t.transact(pkt)
    assert be.writes[-1] == b"\x00" + pkt and len(be.writes[-1]) == 257
    assert out == be.reply and len(out) == 256


def test_wrong_payload_length_asserts():
    t = HidLayerTransport(backend=FakeBackend())
    t.open()
    with pytest.raises(AssertionError):
        t.transact(b"\x00" * 255)


def test_backend_timeout_propagates():
    be = FakeBackend()
    t = HidLayerTransport(backend=be)
    t.open()
    be.fail = TransportTimeout("slow")
    with pytest.raises(TransportTimeout):
        t.transact(bytes(build_keepalive()))


def test_no_device():
    with pytest.raises(DeviceNotFound):
        HidLayerTransport(backend=FakeBackend(paths=[])).open()


def test_device_index_out_of_range():
    with pytest.raises(DeviceNotFound, match="out of range"):
        HidLayerTransport(device_index=2, backend=FakeBackend()).open()


def test_keepalive_interval_equals_usb():
    assert HidLayerTransport(backend=FakeBackend()).keepalive_interval_s == KEEPALIVE_INTERVAL_S


def test_lock_held_during_transact():
    be = FakeBackend()
    t = HidLayerTransport(backend=be)
    t.open()
    seen = []
    be.lock_probe = lambda: seen.append(t._lock.locked())
    t.transact(bytes(build_keepalive()))
    assert seen == [True]


def test_context_manager():
    be = FakeBackend()
    with HidLayerTransport(backend=be) as t:
        assert isinstance(t, HidLayerTransport)
    assert be.closed


def test_default_backend_off_linux_says_use_usb(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(UnsupportedTransport, match="--transport usb"):
        oshid.default_backend()


def test_keepalive_thread_uses_transact():
    be = FakeBackend()
    t = HidLayerTransport(backend=be)
    t.open()
    t.keepalive_interval_s = 0.01
    ev = threading.Event()
    be.lock_probe = ev.set
    t.start_keepalive()
    assert ev.wait(1.0)
    t.close()
