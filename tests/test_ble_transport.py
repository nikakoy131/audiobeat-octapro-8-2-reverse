"""BleTransport against a stub `bleak` (no radio): pacing, write semantics, stale frames, errors.

The stub is injected into `sys.modules`; its fake client delivers notifications on the transport's
event-loop thread, as bleak does. Time is a `VirtualClock`; the only real waiting is the few
tens of milliseconds of the asyncio reply timeout in the timeout tests.
"""

import logging
import sys
from typing import Any

import pytest
from stub_bleak import ADDR, StubWorld, make_stub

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
from octapro.transport.linksim import VirtualClock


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

    @pytest.mark.parametrize(
        "reason,cls,expected",
        [
            ("DENIED_BY_USER", PermissionDenied, "denied"),
            ("DENIED_BY_SYSTEM", PermissionDenied, "restricted"),
            ("DENIED_BY_UNKNOWN", PermissionDenied, "unknown"),
            ("POWERED_OFF", AdapterOff, "powered_off"),
            ("NO_BLUETOOTH", AdapterOff, "no_adapter"),
            ("NO_BLE_CENTRAL_ROLE", AdapterOff, "no_central"),
            ("UNKNOWN", AdapterOff, "unknown"),
        ],
    )
    def test_by_bleak_reason(self, reason, cls, expected):
        import enum

        class BleakBluetoothNotAvailableReason(enum.Enum):
            DENIED_BY_USER = 1
            DENIED_BY_SYSTEM = 2
            DENIED_BY_UNKNOWN = 3
            POWERED_OFF = 4
            NO_BLUETOOTH = 5
            NO_BLE_CENTRAL_ROLE = 6
            UNKNOWN = 7

        class BleakBluetoothNotAvailableError(Exception):
            def __init__(self, msg, reason):
                super().__init__(msg)
                self.reason = reason

        exc = BleakBluetoothNotAvailableError(
            "Bluetooth is not available", BleakBluetoothNotAvailableReason[reason]
        )
        err = map_bleak_error(exc)
        assert type(err) is cls
        assert err.reason == expected

    @pytest.mark.parametrize(
        "msg,cls,reason",
        [
            ("org.bluez.Error.NotReady", AdapterOff, "powered_off"),
            ("org.freedesktop.DBus.Error.ServiceUnknown", AdapterOff, "no_adapter"),
            ("No Bluetooth adapters found.", AdapterOff, "no_adapter"),
            ("org.bluez.Error.NotPermitted", PermissionDenied, "denied"),
        ],
    )
    def test_message_fallback_reasons(self, msg, cls, reason):
        err = map_bleak_error(RuntimeError(msg))
        assert type(err) is cls
        assert err.reason == reason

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


@pytest.mark.parametrize(
    "exc",
    [
        FileNotFoundError(2, "No such file or directory", "/var/run/dbus/system_bus_socket"),
        ConnectionRefusedError(111, "Connection refused"),
        RuntimeError("org.freedesktop.DBus.Error.ServiceUnknown: org.bluez was not provided"),
        RuntimeError("Could not find the D-Bus system bus"),
    ],
)
def test_a_host_without_bluez_is_reported_as_no_adapter(exc):
    assert isinstance(map_bleak_error(exc), AdapterOff)
