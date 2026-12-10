"""OS HID-layer transport (`hid` kind).

Unlike `HidTransport` (libusb control transfers on USB interface 4), this transport talks
to the amplifier through the operating system's HID stack: on Linux a `/dev/hidrawN` node,
which is what the emulated amplifier (`scripts/uhid_shim.py`) exposes. The exchange is the
same pair as on USB — an output report (SET_REPORT) followed by an input report
(GET_REPORT) — framed as a 257-byte buffer: report ID `0x00` followed by the 256-byte
payload.

The OS-specific part sits behind the small `HidBackend` protocol. Only the Linux backend
(`oshid_linux`) exists; a Windows `hid.dll` backend is a planned follow-up and can be added
without changing `HidLayerTransport`.
"""

import logging
import sys
from typing import Protocol

from octapro.errors import DeviceNotFound, UnsupportedTransport
from octapro.protocol.packet import build_session_open
from octapro.transport.base import KeepaliveMixin

log = logging.getLogger("octapro.transport")

REPORT_LEN = 257  # report ID byte + 256-byte payload


class HidBackend(Protocol):
    """OS-level access to the amplifier's vendor HID interface."""

    def enumerate(self) -> list[str]:
        """Device paths of every matching amplifier (empty when none)."""

    def open(self, path: str) -> None: ...

    def write_output(self, report: bytes) -> None:
        """Send a 257-byte output report (report ID first)."""

    def get_input(self, length: int) -> bytes:
        """Fetch the answering input report (`length` bytes, report ID first).

        Raises `TransportTimeout` when the device does not answer.
        """

    def close(self) -> None: ...


def default_backend() -> HidBackend:
    """The HID backend for this platform (Linux only for now)."""
    if sys.platform.startswith("linux"):
        from octapro.transport.oshid_linux import LinuxHidrawBackend

        return LinuxHidrawBackend()
    raise UnsupportedTransport(
        f"the 'hid' transport is only implemented on Linux (this is {sys.platform}); "
        "use --transport usb"
    )


class HidLayerTransport(KeepaliveMixin):
    def __init__(self, device_index: int = 0, backend: HidBackend | None = None) -> None:
        super().__init__()
        self._device_index = device_index
        self._backend = backend
        self._open = False
        # Number of matching amplifiers seen on the last open (None before the first).
        self.device_count: int | None = None

    def open(self) -> None:
        if self._backend is None:
            self._backend = default_backend()
        paths = self._backend.enumerate()
        self.device_count = len(paths)
        if not paths:
            raise DeviceNotFound(
                "No amplifier found on the OS HID layer. Is it connected (or the "
                "emulator running) and is the device node readable by this user?"
            )
        if self._device_index >= len(paths):
            raise DeviceNotFound(
                f"Device index {self._device_index} out of range "
                f"(found {len(paths)} matching device(s))"
            )
        self._backend.open(paths[self._device_index])
        self._open = True
        log.debug("Opened HID node %s (index %d)", paths[self._device_index], self._device_index)
        # The device refuses READ_BLOCK until the session-open packet has been sent.
        resp = self.transact(bytes(build_session_open()))
        log.debug("Session open ack: %s", resp[:4].hex(" "))

    def close(self) -> None:
        self._stop_keepalive()
        if self._backend is not None and self._open:
            self._backend.close()
            self._open = False
            log.debug("HID node closed")

    def __enter__(self) -> "HidLayerTransport":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def transact(self, payload: bytes) -> bytes:
        """Atomic output report + input report, protected by the lock (keepalive-safe)."""
        assert len(payload) == 256, f"payload must be 256 bytes, got {len(payload)}"
        assert self._backend is not None
        with self._lock:
            self._backend.write_output(b"\x00" + bytes(payload))
            data = self._backend.get_input(REPORT_LEN)
        return bytes(data[1:REPORT_LEN])
