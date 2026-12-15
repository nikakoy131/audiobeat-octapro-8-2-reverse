"""BleTransport against a stub `bleak` (no radio): pacing, write semantics, stale frames, errors.

The stub is injected into `sys.modules`; its fake client delivers notifications on the transport's
event-loop thread, as bleak does. Time is a `VirtualClock`; the only real waiting is the few
tens of milliseconds of the asyncio reply timeout in the timeout tests.
"""

import logging
import sys
import types
from typing import Any

import pytest

from octapro.errors import (
    AdapterOff,
    BleUnavailable,
    DeviceNotFound,
    LinkLost,
    ParseError,
    PermissionDenied,
    TransportTimeout,
)
from octapro.protocol import packet as pk
from octapro.protocol.channel import parse_channel_block
from octapro.protocol.packet import InPacket
from octapro.transport.ble import BleTransport, map_bleak_error, short_address
from octapro.transport.ble_frame import channel_trailer_ok, usb_response_to_frame
from octapro.transport.fake import FakeTransport
from octapro.transport.linksim import VirtualClock

ADDR = "00:00:5E:00:53:01"


class StubWorld:
    """Shared state of the stub: the amp behind the client and what the test wants it to do."""

    def __init__(self) -> None:
        self.amp = FakeTransport()
        self.amp.open()
        self.mtu = 185
        self.clients: list[Any] = []
        self.writes: list[tuple[float, bytes]] = []
        self.clock: VirtualClock | None = None
        self.echo_writes = False
        self.extra_before_reply: list[bytes] = []
        self.drop_replies = False
        self.late_frames: list[bytes] = []
        self.connect_error: Exception | None = None
        self.find_result: Any = types.SimpleNamespace(address=ADDR)
        self.duplicate_chunk = False


def make_stub(world: StubWorld) -> types.ModuleType:
    mod = types.ModuleType("bleak")

    class StubClient:
        def __init__(self, address: str, timeout: float = 10.0, **kw: Any) -> None:
            self.address = address
            self.disconnected_callback = kw.get("disconnected_callback")
            self.mtu_size = world.mtu
            self.cb: Any = None
            self.subscriptions = 0
            self.connected = False
            world.clients.append(self)

        async def connect(self) -> None:
            if world.connect_error is not None:
                raise world.connect_error
            self.connected = True

        async def start_notify(self, char: str, cb: Any) -> None:
            self.subscriptions += 1
            self.cb = cb

        async def stop_notify(self, char: str) -> None:
            self.subscriptions -= 1
            self.cb = None

        async def disconnect(self) -> None:
            self.connected = False

        def _notify(self, data: bytes) -> None:
            if self.cb is not None:
                self.cb(None, bytearray(data))

        async def write_gatt_char(self, char: str, data: bytes, response: bool = True) -> None:
            assert response is True
            now = world.clock.now() if world.clock else 0.0
            world.writes.append((now, bytes(data)))
            pkt = bytes(data).ljust(256, b"\x00")
            for f in world.late_frames:
                self._notify(f)
            world.late_frames = []
            for extra in world.extra_before_reply:
                self._notify(extra)
            raw = world.amp.transact(pkt)
            if world.echo_writes:
                self._notify(bytes(data))
            if raw[2:4] == b"\xee\xbb" or raw[2:4] != b"\xe0\xa2":
                self._notify(b"\xee\xbb")
                return
            if pkt[2] == 0x05 and pkt[4] == 0xB0 and pkt[5] == 0x00:
                if world.drop_replies:
                    self._notify(b"\xee\xbb")
                    return
                frame = usb_response_to_frame(raw)
                size = world.mtu - 3
                chunks = [frame[i : i + size] for i in range(0, len(frame), size)]
                if world.duplicate_chunk:
                    chunks.insert(1, chunks[0])
                for c in chunks:
                    self._notify(c)
            else:
                self._notify(b"\xee\xbb")

    class StubScanner:
        @staticmethod
        async def find_device_by_name(name: str, timeout: float = 10.0) -> Any:
            return world.find_result

    mod.BleakClient = StubClient  # type: ignore[attr-defined]
    mod.BleakScanner = StubScanner  # type: ignore[attr-defined]
    return mod


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> StubWorld:
    w = StubWorld()
    monkeypatch.setitem(sys.modules, "bleak", make_stub(w))
    return w


def make(world: StubWorld, **kw: Any) -> tuple[BleTransport, VirtualClock]:
    clock = VirtualClock()
    world.clock = clock
    t = BleTransport(address=ADDR, clock=clock, **kw)
    t.timeout_provider = lambda pkt: 0.05  # real seconds spent only when a test times out
    t.open()
    return t, clock


def pad(b: bytes) -> bytes:
    return bytes(b).ljust(256, b"\x00")


def test_read_returns_a_decodable_block(world):
    t, _ = make(world)
    resp = t.transact(pad(pk.build_read_channel(3)))
    ip = InPacket(resp)
    assert ip.addr == 0x03B0
    assert parse_channel_block(ip.data, 3).muted is False
    t.close()


def test_session_open_is_sent_first_and_not_waited_for(world):
    t, clock = make(world)
    assert world.writes[0][1] == bytes(pk.build_session_open())[:9]
    t.close()


def test_write_completes_on_the_acknowledgement_without_any_frame(world):
    t, clock = make(world)
    t.timeout_provider = lambda pkt: 0.05
    resp = t.transact(pad(pk.build_mute(2, True)))
    assert resp[2:4] == b"\xee\xbb" and len(resp) == 256
    # the write really reached the amp
    blk = t.transact(pad(pk.build_read_channel(2)))
    assert parse_channel_block(InPacket(blk).data, 2).muted
    t.close()


def test_a_stray_echo_during_a_write_is_ignored(world):
    t, _ = make(world)
    world.echo_writes = True
    before = t.stale_frames
    resp = t.transact(pad(pk.build_mute(2, True)))
    assert resp[2:4] == b"\xee\xbb"
    assert t.stale_frames == before + 1
    # and does not poison the following read
    blk = t.transact(pad(pk.build_read_channel(2)))
    assert InPacket(blk).addr == 0x02B0
    t.close()


def test_trailing_zero_bytes_of_a_packet_are_kept(world):
    t, _ = make(world)
    pkt = pad(pk.build_eq_band(1, 5, 0.0, 1000.0, 1.0))
    t.transact(pkt)
    sent = world.writes[-1][1]
    assert len(sent) == int.from_bytes(pkt[2:4], "little") + 4 == 14
    t.close()


def test_back_to_back_operations_start_at_least_80ms_apart(world):
    t, clock = make(world)
    n0 = len(world.writes)
    for ch in (1, 2, 3):
        t.transact(pad(pk.build_read_channel(ch)))
    t.transact(pad(pk.build_mute(1, False)))
    times = [w[0] for w in world.writes[n0:]]
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    assert gaps and all(g >= 0.08 - 1e-9 for g in gaps)
    t.close()


def test_stale_late_frame_after_a_timeout_is_not_returned_to_the_next_request(world):
    t, clock = make(world)
    world.drop_replies = True
    with pytest.raises(TransportTimeout):
        t.transact(pad(pk.build_read_channel(1)))
    world.drop_replies = False
    # the late CH1 reply shows up while CH2 is being read
    served = world.amp.state.serve(bytes(pk.build_read_channel(1)))
    assert served is not None
    world.late_frames = [usb_response_to_frame(served)]
    resp = t.transact(pad(pk.build_read_channel(2)))
    assert InPacket(resp).addr == 0x02B0
    assert t.stale_frames == 1
    t.close()


def test_timeout_drains_for_300ms(world):
    t, clock = make(world)
    world.drop_replies = True
    t0 = clock.now()
    with pytest.raises(TransportTimeout):
        t.transact(pad(pk.build_read_channel(1)))
    assert clock.now() - t0 >= 0.3 - 1e-9
    t.close()


def test_duplicated_chunk_is_retried_once(world):
    t, _ = make(world)
    world.duplicate_chunk = True
    with pytest.raises(ParseError):
        t.transact(pad(pk.build_read_channel(1)))  # duplicates on the retry too
    assert t.retries == 1
    world.duplicate_chunk = False
    resp = t.transact(pad(pk.build_read_channel(1)))
    assert channel_trailer_ok(resp[2:])
    t.close()


def test_mtu_23_warns_and_works(world, caplog):
    world.mtu = 23
    caplog.set_level(logging.WARNING)
    t, _ = make(world)
    assert t.mtu == 23
    assert any("mtu" in r.message.lower() for r in caplog.records)
    resp = t.transact(pad(pk.build_read_channel(1)))
    assert channel_trailer_ok(resp[2:])
    t.close()


def test_timeout_detail_names_a_low_mtu(world):
    world.mtu = 23
    t, _ = make(world)
    world.drop_replies = True
    with pytest.raises(TransportTimeout, match="MTU 23"):
        t.transact(pad(pk.build_read_channel(1)))
    t.close()


def test_close_unsubscribes_so_a_reconnect_has_one_callback(world):
    t, _ = make(world)
    c1 = world.clients[0]
    assert c1.subscriptions == 1
    t.close()
    assert c1.subscriptions == 0
    t2, _ = make(world)
    assert world.clients[1].subscriptions == 1
    t2.close()


def test_disconnect_callback_marks_lost_and_calls_on_lost(world):
    t, _ = make(world)
    lost: list[str] = []
    t.on_lost = lost.append
    world.clients[0].disconnected_callback(world.clients[0])
    assert lost == ["lost"]
    with pytest.raises(LinkLost):
        t.transact(pad(pk.build_read_channel(1)))
    t.close()


def test_open_without_address_uses_name_lookup(world):
    clock = VirtualClock()
    t = BleTransport(address=None, clock=clock)
    t.open()
    assert world.clients[0].address == ADDR
    t.close()


def test_name_lookup_miss_is_device_not_found(world):
    world.find_result = None
    t = BleTransport(address=None, clock=VirtualClock())
    with pytest.raises(DeviceNotFound):
        t.open()


def test_connect_errors_are_mapped(world):
    world.connect_error = RuntimeError("Bluetooth adapter is powered off")
    with pytest.raises(AdapterOff):
        BleTransport(address=ADDR, clock=VirtualClock()).open()
    world.connect_error = RuntimeError("access denied: not authorized")
    with pytest.raises(PermissionDenied):
        BleTransport(address=ADDR, clock=VirtualClock()).open()
    world.connect_error = RuntimeError("device went away")
    with pytest.raises(DeviceNotFound):
        BleTransport(address=ADDR, clock=VirtualClock()).open()


def test_missing_bleak_is_ble_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "bleak", None)  # import raises ImportError
    with pytest.raises(BleUnavailable):
        BleTransport(address=ADDR, clock=VirtualClock()).open()


class TestMapBleakError:
    def test_by_class_name(self):
        class BleakBluetoothNotAvailableError(Exception): ...

        assert isinstance(map_bleak_error(BleakBluetoothNotAvailableError("x")), AdapterOff)

    @pytest.mark.parametrize(
        "msg,cls",
        [
            ("No Bluetooth adapters found.", AdapterOff),
            ("org.bluez.Error.NotReady", AdapterOff),
            ("Bluetooth is turned off", AdapterOff),
            ("Bluetooth device is turned off", AdapterOff),
            ("The user denied permission", PermissionDenied),
            ("Access denied by TCC", PermissionDenied),
            ("org.bluez.Error.NotPermitted", PermissionDenied),
            ("Device with address XX was not found", DeviceNotFound),
            ("something unexpected", DeviceNotFound),
        ],
    )
    def test_by_message(self, msg, cls):
        assert isinstance(map_bleak_error(RuntimeError(msg)), cls)

    def test_passthrough_of_our_own_errors(self):
        e = TransportTimeout("x")
        assert map_bleak_error(e) is e


def test_address_is_shortened_in_logs(world, caplog):
    caplog.set_level(logging.DEBUG, logger="octapro.transport")
    t, _ = make(world)
    t.close()
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert ADDR not in text
    assert "53:01" in text
    assert short_address(ADDR) == "…:53:01"
    assert short_address("6F1B2C3D-0000-1111-2222-ABCDEF012345").endswith("2345")
