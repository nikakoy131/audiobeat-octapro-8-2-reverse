"""A stub `bleak` module (no radio) shared by the BLE transport and engine tests.

`make_stub(world)` returns a module with `BleakClient` and `BleakScanner`; the fake client
delivers notifications on the transport's event-loop thread, like bleak, from an in-memory amp.
"""

import types
from typing import Any

from octapro.transport.ble_frame import usb_response_to_frame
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
        self.discovered: dict[str, Any] = {}
        self.scan_error: Exception | None = None
        self.scan_threads: list[str] = []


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
        async def discover(timeout: float = 5.0, return_adv: bool = False) -> Any:
            import threading

            world.scan_threads.append(threading.current_thread().name)
            if world.scan_error is not None:
                raise world.scan_error
            return world.discovered

        @staticmethod
        async def find_device_by_name(name: str, timeout: float = 10.0) -> Any:
            return world.find_result

    mod.BleakClient = StubClient  # type: ignore[attr-defined]
    mod.BleakScanner = StubScanner  # type: ignore[attr-defined]
    return mod
